#!/usr/bin/env python3
"""Smoke test pasca-deploy: memeriksa versi dan satu transaksi bisnis.

  python scripts/smoke_test.py --base-url http://127.0.0.1:8081 \
      --expect-version 1.0.0 --expect-commit <sha> --expect-image <image@digest>

Langkah: /health -> /ready -> /version (harus cocok dengan yang di-deploy) -> daftar layanan
-> buat order -> baca order -> ubah status. Exit code 0 = lolos, 1 = gagal.
Hanya memakai library standar Python agar bisa jalan di runner mana pun.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

# Tanpa proxy: smoke test selalu menuju aplikasi di mesin/jaringan yang sama.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SMOKE_WEIGHT = Decimal("1.5")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def http(method: str, url: str, body: dict | None = None, timeout: float = 10.0):
    """Kirim request JSON. Hasil: (status, payload, headers dengan nama huruf kecil)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "laundry-smoke-test/1",
        },
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            status, raw, headers = response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        status, raw, headers = error.code, error.read(), error.headers
    except Exception as error:  # koneksi ditolak, timeout, server menutup koneksi, dst.
        return 0, {"error": repr(error)}, {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except ValueError:
        payload = raw.decode("utf-8", errors="replace")
    return status, payload, {key.lower(): value for key, value in headers.items()}


def commit_matches(actual: object, expected: str) -> bool:
    actual, expected = str(actual or ""), expected.strip()
    shortest = min(len(actual), len(expected))
    return shortest >= 7 and actual[:shortest] == expected[:shortest]


def run_smoke(
    base_url: str,
    *,
    expect_version: str | None = None,
    expect_commit: str | None = None,
    expect_image: str | None = None,
    wait_seconds: float = 30.0,
) -> dict:
    base = base_url.rstrip("/")
    steps: list[dict] = []
    result: dict = {"ok": False, "base_url": base, "started_at": now_iso(), "steps": steps}

    def record(name: str, ok: bool, status: int, headers: dict, **detail) -> bool:
        steps.append(
            {
                "step": name,
                "ok": bool(ok),
                "status": status,
                "request_id": headers.get("x-request-id"),
                **detail,
            }
        )
        return bool(ok)

    def finish() -> dict:
        result["ok"] = bool(steps) and all(step["ok"] for step in steps)
        result["finished_at"] = now_iso()
        return result

    # 1. Proses hidup (ditunggu sebentar karena container baru saja diganti).
    deadline = time.monotonic() + wait_seconds
    while True:
        status, body, headers = http("GET", base + "/health", timeout=3)
        if status == 200 or time.monotonic() > deadline:
            break
        time.sleep(1)
    if not record("health", status == 200, status, headers):
        return finish()

    # 2. Dependensi siap.
    status, body, headers = http("GET", base + "/ready")
    if not record("ready", status == 200, status, headers, detail=body):
        return finish()

    # 3. Versi yang berjalan = versi yang di-deploy.
    status, version, headers = http("GET", base + "/version")
    problems: list[str] = []
    if status != 200 or not isinstance(version, dict):
        problems.append(f"/version menjawab HTTP {status}")
        version = {}
    else:
        if expect_version and version.get("version") != expect_version:
            problems.append(f"versi {version.get('version')!r}, seharusnya {expect_version!r}")
        if expect_commit and not commit_matches(version.get("commit"), expect_commit):
            problems.append(f"commit {version.get('commit')!r}, seharusnya {expect_commit!r}")
        if expect_image and version.get("image") != expect_image:
            problems.append(f"image {version.get('image')!r}, seharusnya {expect_image!r}")
    ok = record(
        "version",
        not problems,
        status,
        headers,
        version=version.get("version"),
        commit=version.get("commit"),
        image=version.get("image"),
        env=version.get("env"),
        problems=problems,
    )
    result["running"] = {key: version.get(key) for key in ("version", "commit", "image", "env")}
    if not ok:
        return finish()

    # 4. Satu transaksi bisnis: buat order -> baca -> ubah status.
    status, layanan, headers = http("GET", base + "/api/layanan")
    if not record(
        "layanan", status == 200 and isinstance(layanan, list) and layanan, status, headers
    ):
        return finish()
    item = layanan[0]
    payload = {
        "nama_pelanggan": f"SMOKE-TEST {now_iso()}",
        "layanan_kode": item["kode"],
        "berat_kg": float(SMOKE_WEIGHT),
    }
    expected_total = int(
        (SMOKE_WEIGHT * item["harga_per_kg"]).quantize(Decimal("1"), ROUND_HALF_UP)
    )
    status, order, headers = http("POST", base + "/api/orders", payload)
    created = (
        status == 201
        and isinstance(order, dict)
        and order.get("total_harga") == expected_total
        and order.get("status") == "diterima"
    )
    if not record(
        "buat_order",
        created,
        status,
        headers,
        order_id=order.get("id") if isinstance(order, dict) else None,
        detail=None if created else order,
    ):
        return finish()
    order_id = order["id"]
    result["order_id"] = order_id

    status, stored, headers = http("GET", f"{base}/api/orders/{order_id}")
    record(
        "baca_order",
        status == 200
        and isinstance(stored, dict)
        and stored.get("nama_pelanggan") == payload["nama_pelanggan"],
        status,
        headers,
    )

    status, updated, headers = http(
        "PATCH", f"{base}/api/orders/{order_id}/status", {"status": "diproses"}
    )
    record(
        "ubah_status",
        status == 200 and isinstance(updated, dict) and updated.get("status") == "diproses",
        status,
        headers,
    )
    return finish()


def print_report(result: dict) -> None:
    print(f"Smoke test {result['base_url']}: {'LOLOS' if result['ok'] else 'GAGAL'}")
    for step in result["steps"]:
        mark = "OK   " if step["ok"] else "GAGAL"
        print(
            f"  [{mark}] {step['step']:<11} HTTP {step['status']}  request_id={step['request_id']}"
        )
        for problem in step.get("problems") or []:
            print(f"          - {problem}")
        if not step["ok"] and step.get("detail") is not None:
            print(f"          detail: {json.dumps(step['detail'], ensure_ascii=False)[:300]}")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expect-version")
    parser.add_argument("--expect-commit")
    parser.add_argument("--expect-image")
    parser.add_argument("--wait", type=float, default=30.0, help="detik menunggu /health")
    parser.add_argument("--json", action="store_true", help="cetak hasil lengkap sebagai JSON")
    args = parser.parse_args(argv)

    result = run_smoke(
        args.base_url,
        expect_version=args.expect_version,
        expect_commit=args.expect_commit,
        expect_image=args.expect_image,
        wait_seconds=args.wait,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
