#!/usr/bin/env python3
"""Skrip operasional deployment Laundry Kelompok 3.

Dipakai oleh job GitHub Actions (runner self-hosted) dan oleh operator lewat terminal.
Strategi rilis: Recreate. Container lama dihentikan, lalu container baru dijalankan;
downtime selama penggantian diukur dan dicatat di riwayat deploy.

Perintah:
  init-env <env>                         buat konfigurasi server dari template (token acak)
  deploy <env> --image REF               tarik image, ganti container, smoke test,
                                         lalu rollback otomatis bila gagal
  promote [--from staging --to production] [--digest sha256:...]
                                         deploy image yang SAMA (digest sama) yang lolos staging
  rollback <env> [--to DIGEST|VERSI|#ID] kembali ke deployment baik terakhir (image + konfigurasi)
  status [env ...]                       versi yang berjalan dan riwayat deploy
  backup <env> | restore <env> --file F  backup / restore database
  drill-persistence <env>                uji "data tetap ada" (container dibuat ulang)
  drill-restore [drill]                  uji pemulihan data di salinan uji
  seed drill --orders N                  kondisi awal benchmark yang selalu sama
  logs <env> [--errors] [--request-id ID]
  dashboard <env>                        cetak URL dashboard monitoring (berisi token)

State disimpan di LAUNDRY_DEPLOY_HOME (bawaan ~/.laundry-deploy), di luar git:
  <env>.env                  konfigurasi + secret server
  state/<env>/history.json   riwayat deploy (image, digest, versi, commit, hasil smoke test)
  state/<env>/configs/       salinan konfigurasi tiap deploy (dipakai rollback konfigurasi)
  state/<env>/compose.env    nilai yang sedang dipakai docker compose
  state/<env>/results/       bukti drill (JSON)
  backups/<env>/             salinan backup database di host
  ops-log.jsonl              jejak waktu semua tindakan (bahan postmortem)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke_test  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = REPO_ROOT / "compose.yaml"
ENV_TEMPLATE_DIR = REPO_ROOT / "deploy" / "env"
ENVIRONMENTS = ("staging", "production", "drill")
DEPLOY_HOME = Path(os.environ.get("LAUNDRY_DEPLOY_HOME") or Path.home() / ".laundry-deploy")
PROJECT_PREFIX = os.environ.get("LAUNDRY_PROJECT_PREFIX") or "laundry"
PLACEHOLDER_PREFIX = "ganti-"
READY_TIMEOUT_SECONDS = 90


class OpsError(RuntimeError):
    """Kegagalan operasional; pesannya ditampilkan ke operator."""


# ============================================================================ util
def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def say(message: str) -> None:
    print(f"[ops {datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def short(value: str | None, size: int = 12) -> str:
    return value.removeprefix("sha256:")[:size] if value else "-"


def ops_log(action: str, env: str, **fields: object) -> None:
    """Jejak waktu semua tindakan, dipakai untuk menyusun timeline postmortem."""
    DEPLOY_HOME.mkdir(parents=True, exist_ok=True)
    entry = {"time": now_iso(), "action": action, "env": env, **fields}
    with (DEPLOY_HOME / "ops-log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run(
    cmd: list[object],
    *,
    check: bool = True,
    capture: bool = False,
    cwd: Path | None = None,
    quiet: bool = False,
) -> subprocess.CompletedProcess:
    parts = [str(part) for part in cmd]
    if not quiet:
        say("$ " + " ".join(parts))
    result = subprocess.run(
        parts,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        check=False,
    )
    if check and result.returncode != 0:
        if capture:
            sys.stdout.write(result.stdout or "")
            sys.stderr.write(result.stderr or "")
        raise OpsError(f"perintah gagal (exit {result.returncode}): {' '.join(parts)}")
    return result


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def http_status(url: str, timeout: float = 1.0) -> int:
    return smoke_test.http("GET", url, timeout=timeout)[0]


# ============================================================================ environment
def check_env(env: str) -> str:
    if env not in ENVIRONMENTS:
        raise OpsError(f"environment '{env}' tidak dikenal (pilihan: {', '.join(ENVIRONMENTS)})")
    return env


def paths(env: str) -> dict[str, Path]:
    state = DEPLOY_HOME / "state" / env
    return {
        "config": DEPLOY_HOME / f"{env}.env",
        "history": state / "history.json",
        "configs": state / "configs",
        "compose_env": state / "compose.env",
        "results": state / "results",
        "backups": DEPLOY_HOME / "backups" / env,
    }


def project(env: str) -> str:
    return f"{PROJECT_PREFIX}-{env}"


def container(env: str) -> str:
    return f"{project(env)}-app-1"


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def validate_config(env: str, values: dict[str, str], source: Path) -> None:
    problems = []
    if values.get("APP_ENV") != env:
        problems.append(f"APP_ENV harus '{env}' (tertulis {values.get('APP_ENV')!r})")
    if not values.get("HOST_PORT", "").isdigit():
        problems.append("HOST_PORT wajib berupa angka")
    token = values.get("OPS_TOKEN", "")
    if not token or token.startswith(PLACEHOLDER_PREFIX):
        problems.append("OPS_TOKEN belum diisi nilai asli")
    if env == "production" and values.get("FAULT_MODE"):
        problems.append("FAULT_MODE tidak boleh aktif di production")
    if problems:
        raise OpsError(f"konfigurasi {source} tidak valid: " + "; ".join(problems))


def base_url(values: dict[str, str]) -> str:
    return f"http://127.0.0.1:{values['HOST_PORT']}"


def current_values(env: str) -> dict[str, str]:
    """Nilai compose yang sedang dipakai (image, port) dari deploy terakhir."""
    compose_env = paths(env)["compose_env"]
    if not compose_env.exists():
        raise OpsError(f"environment {env} belum pernah di-deploy lewat skrip ini")
    return read_env_file(compose_env)


def compose(env: str) -> list[object]:
    return [
        "docker",
        "compose",
        "-p",
        project(env),
        "-f",
        COMPOSE_FILE,
        "--env-file",
        paths(env)["compose_env"],
    ]


def write_compose_env(env: str, image: str, config_file: Path, values: dict[str, str]) -> None:
    target = paths(env)["compose_env"]
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"APP_IMAGE={image}",
        f"APP_ENV_FILE={config_file.resolve().as_posix()}",
        f"HOST_PORT={values['HOST_PORT']}",
        f"HOST_BIND={values.get('HOST_BIND') or '127.0.0.1'}",
    ]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_config_snapshot(env: str, values: dict[str, str]) -> Path:
    folder = paths(env)["configs"]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}.env"
    target.write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )
    if os.name == "posix":
        target.chmod(0o600)
    return target


# ============================================================================ docker
def inspect_image(image: str) -> dict:
    """Identitas image: ID (isi), digest registry, versi, dan commit yang tertanam."""
    command = ["docker", "image", "inspect", image, "--format", "{{json .}}"]
    result = run(command, check=False, capture=True, quiet=True)
    if result.returncode != 0:
        run(["docker", "pull", image])
        result = run(command, capture=True, quiet=True)
    data = json.loads(result.stdout)
    config = data.get("Config") or {}
    env_vars = dict(item.split("=", 1) for item in config.get("Env") or [] if "=" in item)
    labels = config.get("Labels") or {}
    digest = image.split("@", 1)[1] if "@" in image else None
    if digest is None and data.get("RepoDigests"):
        digest = data["RepoDigests"][0].split("@", 1)[1]
    return {
        "image_id": data["Id"],
        "repo_digest": digest,
        "version": env_vars.get("APP_VERSION") or labels.get("org.opencontainers.image.version"),
        "commit": env_vars.get("GIT_COMMIT") or labels.get("org.opencontainers.image.revision"),
        "size_mb": round((data.get("Size") or 0) / 1_000_000, 1),
    }


def container_state(env: str) -> dict | None:
    result = run(
        [
            "docker",
            "inspect",
            container(env),
            "--format",
            "{{.State.Status}}|{{.State.Restarting}}|{{.RestartCount}}|{{.Id}}",
        ],
        check=False,
        capture=True,
        quiet=True,
    )
    if result.returncode != 0:
        return None
    status, restarting, restarts, container_id = result.stdout.strip().split("|")
    return {
        "status": status,
        "restarting": restarting == "true",
        "restarts": int(restarts),
        "id": container_id[:12],
    }


def wait_ready(env: str, url: str, timeout: float = READY_TIMEOUT_SECONDS) -> tuple[bool, float]:
    start = time.monotonic()
    next_check = start + 3
    while time.monotonic() - start < timeout:
        if http_status(url + "/ready", timeout=2) == 200:
            return True, time.monotonic() - start
        if time.monotonic() >= next_check:
            next_check = time.monotonic() + 3
            state = container_state(env)
            if state and (state["restarting"] or state["status"] in ("exited", "dead")):
                say(
                    f"container {state['status']} (restart {state['restarts']}x); berhenti menunggu"
                )
                return False, time.monotonic() - start
        time.sleep(0.5)
    return False, time.monotonic() - start


class DowntimeMonitor(threading.Thread):
    """Memanggil /health tiap 100 ms selama container diganti untuk mengukur downtime."""

    def __init__(self, url: str, interval: float = 0.1) -> None:
        super().__init__(daemon=True)
        self.url = url
        self.interval = interval
        self._halt = threading.Event()
        self._down_since: float | None = None
        self.longest_ms = 0.0

    def run(self) -> None:
        while not self._halt.is_set():
            healthy = http_status(self.url, timeout=0.5) == 200
            now = time.monotonic()
            if not healthy and self._down_since is None:
                self._down_since = now
            elif healthy and self._down_since is not None:
                self.longest_ms = max(self.longest_ms, (now - self._down_since) * 1000)
                self._down_since = None
            self._halt.wait(self.interval)

    def stop(self) -> int:
        self._halt.set()
        self.join()
        if self._down_since is not None:
            self.longest_ms = max(self.longest_ms, (time.monotonic() - self._down_since) * 1000)
        return round(self.longest_ms)


def app_python(env: str, args: list[str], *, one_off: bool = False) -> dict:
    """Jalankan `python -m ...` di container app lalu baca baris JSON terakhir."""
    runner = ["run", "--rm", "--no-deps", "-T", "app"] if one_off else ["exec", "-T", "app"]
    result = run([*compose(env), *runner, "python", "-m", *args], capture=True)
    for line in reversed(result.stdout.strip().splitlines()):
        if line.strip().startswith("{"):
            return json.loads(line)
    raise OpsError(f"tidak ada output JSON dari: python -m {' '.join(args)}")


# ============================================================================ riwayat
def load_history(env: str) -> list[dict]:
    file = paths(env)["history"]
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else []


def save_history(env: str, history: list[dict]) -> None:
    write_json(paths(env)["history"], history)


def same_content(a: dict, b: dict) -> bool:
    return a["image_id"] == b["image_id"] and a["config_sha256"] == b["config_sha256"]


def record_matches(record: dict, wanted: str) -> bool:
    """Cocokkan '#3', '1.0.0' / 'v1.0.0', atau awalan digest/image ID (minimal 7 karakter)."""
    wanted = wanted.strip()
    if wanted.startswith("#") and wanted[1:].isdigit():
        return record.get("id") == int(wanted[1:])
    if record.get("version") and wanted.removeprefix("v") == record["version"]:
        return True
    needle = wanted.removeprefix("sha256:")
    if len(needle) < 7:
        return False
    return any(
        (record.get(key) or "").removeprefix("sha256:").startswith(needle)
        for key in ("repo_digest", "image_id")
    )


def pick_rollback_target(history: list[dict], wanted: str | None = None) -> dict:
    """Pilih deployment BAIK terakhir yang isinya (image atau konfigurasi) berbeda dari sekarang.

    Restart image yang sama dengan konfigurasi yang sama bukan rollback, jadi dilewati.
    """
    if not history:
        raise OpsError("belum ada riwayat deploy, tidak ada yang bisa di-rollback")
    current = history[-1]
    good = [item for item in history[:-1] if item.get("result") == "ok"]
    if wanted:
        matches = [item for item in good if record_matches(item, wanted)]
        if not matches:
            raise OpsError(f"tidak ada deployment baik yang cocok dengan '{wanted}'")
        if same_content(matches[-1], current):
            raise OpsError("tujuan rollback identik dengan yang sedang berjalan (itu restart)")
        return matches[-1]
    for candidate in reversed(good):
        if not same_content(candidate, current):
            return candidate
    raise OpsError(
        "tidak ada deployment baik sebelumnya yang berbeda dari yang sedang berjalan "
        "(restart image yang sama tidak dihitung sebagai rollback)"
    )


def summarize_smoke(smoke: dict | None) -> dict | None:
    if smoke is None:
        return None
    failed = next((step["step"] for step in smoke["steps"] if not step["ok"]), None)
    return {
        "ok": smoke["ok"],
        "failed_step": failed,
        "order_id": smoke.get("order_id"),
        "request_ids": [step["request_id"] for step in smoke["steps"] if step["request_id"]],
    }


def describe(record: dict) -> None:
    downtime = (
        "n/a (deploy pertama)" if record["downtime_ms"] is None else f"{record['downtime_ms']} ms"
    )
    say(
        f"hasil #{record['id']} {record['action']} {record['env']}: {record['result'].upper()} | "
        f"versi {record['version']} | commit {short(record['commit'], 7)} | "
        f"digest {short(record['repo_digest'])} | siap {record['ready_seconds']} s | "
        f"downtime {downtime}"
    )


# ============================================================================ deploy
def deploy(
    env: str,
    image: str,
    *,
    action: str = "deploy",
    config_snapshot: Path | None = None,
    overrides: dict[str, str] | None = None,
    auto_rollback: bool = True,
    expect_version: str | None = None,
    expect_commit: str | None = None,
    source: dict | None = None,
    approved_by: str | None = None,
    note: str | None = None,
) -> dict:
    check_env(env)
    if config_snapshot is None:
        config_file = paths(env)["config"]
        if not config_file.exists():
            raise OpsError(
                f"konfigurasi {config_file} belum ada; jalankan: python scripts/ops.py init-env {env}"
            )
        values = {**read_env_file(config_file), **(overrides or {})}
        validate_config(env, values, config_file)
        config_snapshot = save_config_snapshot(env, values)
    else:
        values = read_env_file(config_snapshot)
        validate_config(env, values, config_snapshot)

    info = inspect_image(image)
    history = load_history(env)
    previous = history[-1] if history else None
    url = base_url(values)
    say(f"deploy {env}: versi {info['version']}, commit {short(info['commit'], 7)}, image {image}")

    write_compose_env(env, image, config_snapshot, values)
    monitor = DowntimeMonitor(url + "/health") if http_status(url + "/health") == 200 else None
    if monitor:
        monitor.start()
    started, started_at = time.monotonic(), now_iso()
    error: str | None = None
    try:
        run([*compose(env), "up", "-d", "--no-build", "--remove-orphans"])
        ready, ready_seconds = wait_ready(env, url)
        if not ready:
            error = "container tidak siap"
    except OpsError as exc:
        ready, ready_seconds, error = False, 0.0, str(exc)
    downtime_ms = monitor.stop() if monitor else None

    smoke = None
    if ready:
        smoke = smoke_test.run_smoke(
            url,
            expect_version=expect_version or info["version"],
            expect_commit=expect_commit or info["commit"],
            expect_image=image,
            wait_seconds=10,
        )
        smoke_test.print_report(smoke)
        if not smoke["ok"]:
            error = "smoke test gagal"
    ok = bool(ready and smoke and smoke["ok"])

    record = {
        "id": history[-1]["id"] + 1 if history else 1,
        "time": started_at,
        "action": action,
        "env": env,
        "image_ref": image,
        "image_id": info["image_id"],
        "repo_digest": info["repo_digest"],
        "version": info["version"],
        "commit": info["commit"],
        "image_size_mb": info["size_mb"],
        "config_snapshot": config_snapshot.resolve().as_posix(),
        "config_sha256": sha256_file(config_snapshot),
        "config_overrides": sorted(overrides) if overrides else [],
        "result": "ok" if ok else "failed",
        "error": error,
        "ready_seconds": round(ready_seconds, 2),
        "downtime_ms": downtime_ms,
        "duration_seconds": round(time.monotonic() - started, 2),
        "smoke": summarize_smoke(smoke),
        "previous_id": previous["id"] if previous else None,
        "source": source,
        "approved_by": approved_by,
        "note": note,
    }
    history.append(record)
    save_history(env, history)
    ops_log(
        action,
        env,
        deployment_id=record["id"],
        image=image,
        version=record["version"],
        commit=record["commit"],
        result=record["result"],
        downtime_ms=downtime_ms,
        error=error,
    )
    describe(record)
    if ok:
        return record

    if not ready:
        run([*compose(env), "logs", "--no-log-prefix", "--tail", "30", "app"], check=False)
    if auto_rollback:
        say("deploy GAGAL -> rollback otomatis ke deployment baik terakhir")
        try:
            rollback(env, action="auto-rollback")
        except OpsError as exc:
            say(f"rollback otomatis tidak bisa dijalankan: {exc}")
    raise OpsError(f"deploy {env} gagal (deployment #{record['id']}: {error})")


def promote(
    source_env: str, target_env: str, digest: str | None = None, approved_by: str | None = None
) -> dict:
    """Promosikan artefak yang sama persis (digest sama) yang sudah lolos di environment asal."""
    check_env(source_env)
    check_env(target_env)
    if source_env == target_env:
        raise OpsError("environment asal dan tujuan sama")
    history = load_history(source_env)
    if not history:
        raise OpsError(f"belum ada deployment di {source_env}")
    if digest:
        candidates = [h for h in history if h.get("result") == "ok" and record_matches(h, digest)]
        if not candidates:
            raise OpsError(
                f"'{digest}' belum pernah lolos smoke test di {source_env}; tidak boleh dipromosikan"
            )
        entry = candidates[-1]
    else:
        entry = history[-1]
        if entry.get("result") != "ok":
            raise OpsError(
                f"deployment {source_env} terakhir (#{entry['id']}) gagal; tidak dipromosikan"
            )
    say(f"promosi {source_env} #{entry['id']} -> {target_env}: {entry['image_ref']}")
    record = deploy(
        target_env,
        entry["image_ref"],
        action="promote",
        expect_version=entry["version"],
        expect_commit=entry["commit"],
        source={"env": source_env, "deployment_id": entry["id"], "image_id": entry["image_id"]},
        approved_by=approved_by,
    )
    if record["image_id"] != entry["image_id"]:
        raise OpsError("image di tujuan berbeda dengan yang lolos di asal")
    say(f"artefak sama: image ID {short(entry['image_id'])} di {source_env} dan {target_env}")
    return record


def rollback(env: str, wanted: str | None = None, action: str = "rollback") -> dict:
    check_env(env)
    history = load_history(env)
    target = pick_rollback_target(history, wanted)
    current = history[-1]
    changes = []
    if target["image_id"] != current["image_id"]:
        changes.append(
            f"image {current.get('version')} ({short(current.get('repo_digest') or current['image_id'])})"
            f" -> {target.get('version')} ({short(target.get('repo_digest') or target['image_id'])})"
        )
    if target["config_sha256"] != current["config_sha256"]:
        changes.append("konfigurasi kembali ke salinan yang diketahui baik")
    say(
        f"rollback {env}: dari #{current['id']} ke isi deployment #{target['id']}; "
        + "; ".join(changes)
    )
    snapshot = Path(target["config_snapshot"])
    if not snapshot.exists():
        raise OpsError(f"salinan konfigurasi {snapshot} tidak ditemukan")
    return deploy(
        env,
        target["image_ref"],
        action=action,
        config_snapshot=snapshot,
        auto_rollback=False,
        expect_version=target["version"],
        expect_commit=target["commit"],
        source={"env": env, "deployment_id": target["id"]},
        note=f"rollback dari #{current['id']} ke isi #{target['id']}",
    )


def status(envs: list[str]) -> None:
    for env in envs:
        history = load_history(env)
        print(f"\n== {env} (project {project(env)}) ==")
        if not history:
            print("  belum pernah di-deploy")
            continue
        port = current_values(env).get("HOST_PORT")
        code, version, _ = smoke_test.http("GET", f"http://127.0.0.1:{port}/version", timeout=2)
        if code == 200:
            print(
                f"  berjalan : versi {version['version']}, commit {short(version['commit'], 7)}, "
                f"port {port}, image {version['image']}"
            )
        else:
            print(f"  berjalan : tidak bisa dihubungi di port {port} (HTTP {code})")
        print("  riwayat  :")
        for item in history[-6:]:
            downtime = "-" if item.get("downtime_ms") is None else f"{item['downtime_ms']}ms"
            print(
                f"    #{item['id']:<3} {item['time']}  {item['action']:<13} v{item.get('version')}"
                f"  {short(item.get('repo_digest') or item['image_id'])}  {item['result']:<6}"
                f"  downtime={downtime}"
            )


# ============================================================================ data
def save_evidence(env: str, name: str, data: dict) -> Path:
    target = paths(env)["results"] / f"{name}-{stamp()}.json"
    write_json(target, data)
    say(f"bukti disimpan: {target}")
    ops_log(name, env, ok=data.get("ok"), evidence=str(target))
    return target


def backup(env: str, label: str = "manual") -> dict:
    check_env(env)
    current_values(env)
    info = app_python(env, ["app.backup", "create", "--label", label])
    name = PurePosixPath(info["file"]).name
    folder = paths(env)["backups"]
    folder.mkdir(parents=True, exist_ok=True)
    run([*compose(env), "cp", f"app:{info['file']}", name], cwd=folder)
    host_copy = folder / name
    if sha256_file(host_copy) != info["sha256"]:
        raise OpsError("checksum salinan backup di host tidak cocok")
    info["host_copy"] = str(host_copy)
    say(
        f"backup {env}: {name} ({info['orders']} order, sha256 {info['sha256'][:12]}), "
        f"salinan host: {host_copy}"
    )
    ops_log("backup", env, file=name, orders=info["orders"], sha256=info["sha256"])
    return info


def restore(env: str, file: str) -> dict:
    check_env(env)
    values = current_values(env)
    candidate = Path(file)
    if candidate.is_file():  # file dari host: salin dulu ke volume backup
        run(
            [*compose(env), "cp", candidate.name, f"app:/backups/{candidate.name}"],
            cwd=candidate.resolve().parent,
        )
    name = PurePosixPath(candidate.as_posix()).name
    started = time.monotonic()
    say(f"restore {env} dari {name}: aplikasi dihentikan sementara")
    run([*compose(env), "stop", "app"])
    try:
        info = app_python(env, ["app.backup", "restore", f"/backups/{name}"], one_off=True)
    finally:
        run([*compose(env), "start", "app"])
    ready, _ = wait_ready(env, base_url(values))
    if not ready:
        raise OpsError("aplikasi tidak siap setelah restore")
    info["duration_seconds"] = round(time.monotonic() - started, 2)
    say(f"restore selesai dalam {info['duration_seconds']} detik: {info['after']['orders']} order")
    ops_log(
        "restore",
        env,
        file=name,
        orders=info["after"]["orders"],
        duration_seconds=info["duration_seconds"],
    )
    return info


def drill_persistence(env: str) -> dict:
    """Uji 'data tetap ada': buat record, buat ulang container tanpa menghapus volume, baca lagi."""
    check_env(env)
    url = base_url(current_values(env))
    timeline: list[dict] = []

    def mark(step: str, **detail: object) -> None:
        timeline.append({"time": now_iso(), "step": step, **detail})
        say(step)

    payload = {"nama_pelanggan": f"UJI-PERSISTEN {now_iso()}", "layanan_kode": "CS", "berat_kg": 2}
    code, order, headers = smoke_test.http("POST", url + "/api/orders", payload)
    if code != 201:
        raise OpsError(f"gagal membuat record uji (HTTP {code}): {order}")
    mark("record dibuat", order_id=order["id"], request_id=headers.get("x-request-id"))
    before = container_state(env)
    run([*compose(env), "up", "-d", "--force-recreate", "--no-build"])
    ready, seconds = wait_ready(env, url)
    after = container_state(env)
    mark(
        "container dibuat ulang tanpa menghapus volume",
        container_lama=before["id"],
        container_baru=after["id"],
        siap_detik=round(seconds, 2),
    )
    code, stored, headers = smoke_test.http("GET", f"{url}/api/orders/{order['id']}")
    ok = (
        ready
        and code == 200
        and stored.get("nama_pelanggan") == order["nama_pelanggan"]
        and before["id"] != after["id"]
    )
    mark("record dibaca ulang", status=code, ok=ok, request_id=headers.get("x-request-id"))
    evidence = {
        "drill": "data-tetap-ada",
        "env": env,
        "ok": ok,
        "volume": f"{project(env)}_data",
        "order": order,
        "timeline": timeline,
    }
    save_evidence(env, "drill-persistence", evidence)
    if not ok:
        raise OpsError("record tidak ditemukan setelah container dibuat ulang")
    return evidence


def drill_restore(env: str) -> dict:
    """Uji pemulihan data di salinan uji: backup -> hapus satu record -> restore -> verifikasi."""
    if env != "drill":
        raise OpsError("uji pemulihan data hanya dijalankan di salinan uji (env drill)")
    url = base_url(current_values(env))
    timeline: list[dict] = []

    def mark(step: str, **detail: object) -> None:
        timeline.append({"time": now_iso(), "step": step, **detail})
        say(step)

    backup_info = backup(env, label="sebelum-drill")
    mark(
        "backup dibuat", file=PurePosixPath(backup_info["file"]).name, orders=backup_info["orders"]
    )
    code, orders, _ = smoke_test.http("GET", url + "/api/orders")
    if code != 200 or not orders:
        raise OpsError("tidak ada record yang bisa dipakai untuk uji")
    target = orders[-1]
    app_python(env, ["app.drill", "delete-order", "--id", str(target["id"])])
    mark("satu record dihapus (simulasi kehilangan data)", order_id=target["id"])
    code, _, _ = smoke_test.http("GET", f"{url}/api/orders/{target['id']}")
    mark("kehilangan terdeteksi", status=code)
    if code != 404:
        raise OpsError(f"record #{target['id']} masih ada (HTTP {code}); drill dibatalkan")
    restore_info = restore(env, PurePosixPath(backup_info["file"]).name)
    mark(
        "restore selesai",
        orders=restore_info["after"]["orders"],
        duration_seconds=restore_info["duration_seconds"],
    )
    code, restored, headers = smoke_test.http("GET", f"{url}/api/orders/{target['id']}")
    fields = (
        "id",
        "nama_pelanggan",
        "layanan_kode",
        "berat_kg",
        "total_harga",
        "status",
        "created_at",
    )
    same = code == 200 and all(restored.get(key) == target.get(key) for key in fields)
    summary_code = http_status(url + "/api/summary", timeout=5)
    ok = same and summary_code == 200
    mark(
        "verifikasi: record kembali dan transaksi bisa dibaca",
        status=code,
        sama=same,
        summary_status=summary_code,
        request_id=headers.get("x-request-id"),
    )
    evidence = {
        "drill": "pemulihan-data",
        "env": env,
        "ok": ok,
        "record": target,
        "backup": {key: backup_info[key] for key in ("file", "sha256", "orders")},
        "restore": restore_info,
        "timeline": timeline,
    }
    save_evidence(env, "drill-restore", evidence)
    if not ok:
        raise OpsError("record tidak kembali setelah restore")
    return evidence


def seed(env: str, orders: int) -> dict:
    if env != "drill":
        raise OpsError("seed data benchmark hanya untuk env drill")
    current_values(env)
    info = app_python(env, ["app.drill", "seed", "--orders", str(orders), "--reset"])
    say(f"seed {env}: {info['orders']} order sintetis (reset, seed {info['seed']})")
    return info


def logs(env: str, tail: int, errors_only: bool, request_id: str | None, follow: bool) -> None:
    current_values(env)
    command = [*compose(env), "logs", "--no-log-prefix", "--tail", str(tail)]
    if follow and not (errors_only or request_id):
        command.append("--follow")
    command.append("app")
    if not (errors_only or request_id):
        run(command, check=False, quiet=True)
        return
    result = run(command, check=False, capture=True, quiet=True)
    for line in result.stdout.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if request_id and entry.get("request_id") != request_id:
            continue
        is_error = (
            int(entry.get("status") or 0) >= 500
            or entry.get("level") == "ERROR"
            or entry.get("event") == "alert_state_change"
        )
        if errors_only and not is_error:
            continue
        print(line)


def init_env(env: str, force: bool) -> None:
    check_env(env)
    target = paths(env)["config"]
    if target.exists() and not force:
        say(f"{target} sudah ada, tidak ditimpa (pakai --force untuk membuat ulang)")
        return
    template = (ENV_TEMPLATE_DIR / f"{env}.env.example").read_text(encoding="utf-8")
    content = template.replace(
        "OPS_TOKEN=ganti-dengan-token-acak", f"OPS_TOKEN={secrets.token_urlsafe(24)}"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    if os.name == "posix":
        target.chmod(0o600)
    say(f"konfigurasi {env} dibuat di {target} (OPS_TOKEN acak, tidak masuk git)")


def dashboard_url(env: str) -> None:
    values = read_env_file(paths(env)["config"])
    print(f"{base_url(values)}/dashboard?token={values['OPS_TOKEN']}")


# ============================================================================ CLI
def parse_overrides(items: list[str]) -> dict[str, str]:
    overrides = {}
    for item in items:
        if "=" not in item:
            raise OpsError(f"--set harus berbentuk KEY=VALUE, bukan '{item}'")
        key, value = item.split("=", 1)
        overrides[key.strip()] = value.strip()
    return overrides


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/ops.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init-env", help="buat konfigurasi server dari template")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("deploy", help="deploy image ke satu environment")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument(
        "--image",
        default=os.environ.get("OPS_IMAGE"),
        help="image@sha256:... (atau 'current' = image yang sedang berjalan)",
    )
    p.add_argument("--expect-version")
    p.add_argument("--expect-commit")
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="ubah konfigurasi untuk deploy ini (mis. FAULT_MODE=order_503)",
    )
    p.add_argument(
        "--no-auto-rollback",
        action="store_true",
        help="biarkan versi gagal tetap berjalan (untuk drill gangguan)",
    )
    p.add_argument("--result-file", type=Path)

    p = sub.add_parser("promote", help="promosikan image yang lolos staging")
    p.add_argument("--from", dest="source", default="staging", choices=ENVIRONMENTS)
    p.add_argument("--to", dest="target", default="production", choices=ENVIRONMENTS)
    p.add_argument("--digest", default=os.environ.get("OPS_DIGEST") or None)
    p.add_argument("--approved-by", default=os.environ.get("OPS_APPROVED_BY") or None)
    p.add_argument("--result-file", type=Path)

    p = sub.add_parser("rollback", help="kembali ke deployment baik terakhir")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--to", dest="wanted", default=os.environ.get("OPS_ROLLBACK_TO") or None)
    p.add_argument("--result-file", type=Path)

    p = sub.add_parser("status", help="versi yang berjalan dan riwayat deploy")
    p.add_argument("envs", nargs="*", metavar="env")

    p = sub.add_parser("backup", help="backup database environment")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--label", default="manual")

    p = sub.add_parser("restore", help="restore database dari backup")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--file", required=True, help="nama file di volume /backups atau path di host")

    p = sub.add_parser(
        "drill-persistence", help="uji data tetap ada setelah container dibuat ulang"
    )
    p.add_argument("env", choices=ENVIRONMENTS)

    p = sub.add_parser("drill-restore", help="uji pemulihan data di salinan uji")
    p.add_argument("env", nargs="?", default="drill", choices=ENVIRONMENTS)

    p = sub.add_parser("seed", help="isi data benchmark deterministik (env drill)")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--orders", type=int, default=5000)

    p = sub.add_parser("logs", help="log aplikasi")
    p.add_argument("env", choices=ENVIRONMENTS)
    p.add_argument("--tail", type=int, default=200)
    p.add_argument("--errors", action="store_true", help="hanya 5xx, ERROR, dan perubahan alert")
    p.add_argument("--request-id")
    p.add_argument("--follow", action="store_true")

    p = sub.add_parser("dashboard", help="cetak URL dashboard monitoring")
    p.add_argument("env", choices=ENVIRONMENTS)
    return parser


def resolve_image(env: str, image: str | None) -> str:
    if not image:
        raise OpsError("--image wajib diisi (atau set OPS_IMAGE)")
    if image == "current":
        history = load_history(env)
        if not history:
            raise OpsError(f"belum ada deployment di {env}")
        return history[-1]["image_ref"]
    return image


def with_result_file(env: str, result_file: Path | None, action) -> dict:
    """Jalankan aksi deploy lalu simpan catatan deployment terakhir (juga saat gagal)."""
    try:
        return action()
    finally:
        history = load_history(env)
        if result_file and history:
            write_json(result_file, history[-1])


def dispatch(args: argparse.Namespace) -> None:
    command = args.command
    if command == "init-env":
        init_env(args.env, args.force)
    elif command == "deploy":
        image = resolve_image(args.env, args.image)
        with_result_file(
            args.env,
            args.result_file,
            lambda: deploy(
                args.env,
                image,
                overrides=parse_overrides(args.set),
                auto_rollback=not args.no_auto_rollback,
                expect_version=args.expect_version,
                expect_commit=args.expect_commit,
            ),
        )
    elif command == "promote":
        with_result_file(
            args.target,
            args.result_file,
            lambda: promote(args.source, args.target, args.digest, args.approved_by),
        )
    elif command == "rollback":
        with_result_file(args.env, args.result_file, lambda: rollback(args.env, args.wanted))
    elif command == "status":
        status([check_env(env) for env in args.envs] or list(ENVIRONMENTS))
    elif command == "backup":
        backup(args.env, args.label)
    elif command == "restore":
        restore(args.env, args.file)
    elif command == "drill-persistence":
        drill_persistence(args.env)
    elif command == "drill-restore":
        drill_restore(args.env)
    elif command == "seed":
        seed(args.env, args.orders)
    elif command == "logs":
        logs(args.env, args.tail, args.errors, args.request_id, args.follow)
    elif command == "dashboard":
        dashboard_url(args.env)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        dispatch(args)
    except OpsError as exc:
        say(f"GAGAL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
