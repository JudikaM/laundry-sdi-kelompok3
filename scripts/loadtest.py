#!/usr/bin/env python3
"""Eksperimen kinerja sederhana, hanya memakai library standar Python.

Baseline vs sesudah perbaikan, dengan payload, concurrency, mesin, dan kondisi awal sama:
  python scripts/ops.py seed drill --orders 5000
  python scripts/loadtest.py run --base-url http://127.0.0.1:8082 --scenario summary \
      --requests 200 --concurrency 10 --container laundry-drill-app-1 \
      --label baseline --out results/perf-baseline.json
  python scripts/loadtest.py compare results/perf-baseline.json results/perf-sesudah.json

Metode:
- warmup (tidak dihitung), lalu N request oleh C worker paralel (satu koneksi keep-alive per worker)
- latency diukur di sisi klien per request; P95 memakai metode nearest-rank
- throughput = jumlah request / durasi total pengujian
- CPU rata-rata = waktu CPU container selama uji (cgroup `cpu.stat` usage_usec, dibaca sebelum
  dan sesudah uji) / durasi uji. Cara ini tetap akurat walau uji hanya berlangsung sebentar.
- RAM = nilai terbesar dari sampel `docker stats` dan `memory.current` cgroup sesudah uji
- skenario `create` juga dipakai sebagai traffic untuk drill gangguan (error tetap dihitung)
"""

from __future__ import annotations

import argparse
import http.client
import itertools
import json
import math
import os
import platform
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

SCENARIOS = {
    "summary": ("GET", "/api/summary", None),
    "list": ("GET", "/api/orders", None),
    "create": (
        "POST",
        "/api/orders",
        {"nama_pelanggan": "LOADTEST", "layanan_kode": "CS", "berat_kg": 2.0},
    ),
}
UNITS_MIB = {
    "B": 1 / 1048576,
    "KiB": 1 / 1024,
    "MiB": 1,
    "GiB": 1024,
    "kB": 1000 / 1048576,
    "MB": 1e6 / 1048576,
    "GB": 1e9 / 1048576,
}


def nearest_rank(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(pct / 100 * len(ordered))) - 1]


class Worker:
    """Satu koneksi HTTP keep-alive; dibuka ulang bila putus."""

    def __init__(self, host: str, port: int) -> None:
        self.host, self.port = host, port
        self.conn = http.client.HTTPConnection(host, port, timeout=30)

    def request(self, method: str, path: str, body: dict | None) -> tuple[int, float]:
        data = json.dumps(body) if body is not None else None
        headers = {"Content-Type": "application/json"} if data else {}
        start = time.perf_counter()
        try:
            self.conn.request(method, path, body=data, headers=headers)
            response = self.conn.getresponse()
            response.read()
            status = response.status
        except (http.client.HTTPException, OSError):
            self.conn.close()
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=30)
            status = 0
        return status, (time.perf_counter() - start) * 1000


class StatsSampler(threading.Thread):
    """Ambil CPU% dan RAM container berulang selama pengujian berjalan."""

    def __init__(self, container: str) -> None:
        super().__init__(daemon=True)
        self.container = container
        self.samples: list[tuple[float, float]] = []
        self._halt = threading.Event()

    def sample(self) -> tuple[float, float] | None:
        result = subprocess.run(
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{.CPUPerc}}|{{.MemUsage}}",
                self.container,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        match = re.match(r"\s*([\d.]+)%\|\s*([\d.]+)\s*([A-Za-z]+)", result.stdout)
        if result.returncode != 0 or not match:
            return None
        cpu, memory, unit = float(match[1]), float(match[2]), match[3]
        return cpu, memory * UNITS_MIB.get(unit, 1)

    def run(self) -> None:
        while not self._halt.is_set():
            value = self.sample()
            if value:
                self.samples.append(value)

    def stop(self) -> dict:
        self._halt.set()
        self.join()
        if not self.samples:
            return {"samples": 0}
        cpu = [s[0] for s in self.samples]
        memory = [s[1] for s in self.samples]
        return {
            "samples": len(self.samples),
            "cpu_samples_avg_pct": round(sum(cpu) / len(cpu), 2),
            "cpu_samples_max_pct": round(max(cpu), 2),
            "mem_avg_mib": round(sum(memory) / len(memory), 1),
            "mem_max_mib": round(max(memory), 1),
        }


def cgroup_stats(container: str) -> dict | None:
    """Waktu CPU kumulatif (mikrodetik) dan memori saat ini dari cgroup v2 container."""
    files = ["/sys/fs/cgroup/cpu.stat", "/sys/fs/cgroup/memory.current"]
    result = subprocess.run(
        ["docker", "exec", container, "cat", *files], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        return None
    stats: dict[str, int] = {}
    for line in result.stdout.splitlines():
        key, _, value = line.strip().partition(" ")
        if key == "usage_usec":
            stats["cpu_usec"] = int(value)
        elif key.isdigit() and not value:
            stats["mem_bytes"] = int(key)
    return stats if {"cpu_usec", "mem_bytes"} <= stats.keys() else None


def fetch_version(base_url: str) -> dict:
    parts = urlsplit(base_url)
    try:
        conn = http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=5)
        conn.request("GET", "/version")
        response = conn.getresponse()
        return json.loads(response.read()) if response.status == 200 else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}


def run_load(args: argparse.Namespace) -> dict:
    method, path, body = SCENARIOS[args.scenario]
    parts = urlsplit(args.base_url)
    host, port = parts.hostname, parts.port or 80

    warm = Worker(host, port)
    for _ in range(args.warmup):
        warm.request(method, path, body)

    sampler = StatsSampler(args.container) if args.container else None
    idle = sampler.sample() if sampler else None
    cgroup_before = cgroup_stats(args.container) if args.container else None
    if sampler:
        sampler.start()

    counter = itertools.count()
    results: list[tuple[int, float]] = []
    lock = threading.Lock()

    def loop() -> None:
        worker = Worker(host, port)
        local = []
        while next(counter) < args.requests:
            local.append(worker.request(method, path, body))
        with lock:
            results.extend(local)

    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    start = time.perf_counter()
    threads = [threading.Thread(target=loop) for _ in range(args.concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed = time.perf_counter() - start
    cgroup_after = cgroup_stats(args.container) if args.container else None
    resources = sampler.stop() if sampler else {"samples": 0}
    if idle:
        resources.update(idle_cpu_pct=idle[0], idle_mem_mib=round(idle[1], 1))
    if cgroup_before and cgroup_after:
        cpu_seconds = (cgroup_after["cpu_usec"] - cgroup_before["cpu_usec"]) / 1_000_000
        mem_after = round(cgroup_after["mem_bytes"] / 1048576, 1)
        resources.update(
            cpu_seconds=round(cpu_seconds, 3),
            cpu_avg_pct=round(cpu_seconds / elapsed * 100, 1),
            cpu_ms_per_request=round(cpu_seconds * 1000 / max(len(results), 1), 2),
            mem_after_mib=mem_after,
            mem_max_mib=max(resources.get("mem_max_mib", 0), mem_after),
        )

    latencies = [duration for _, duration in results]
    statuses = Counter(status for status, _ in results)
    errors = sum(count for status, count in statuses.items() if not 200 <= status < 300)
    return {
        "label": args.label,
        "scenario": args.scenario,
        "request": {"method": method, "path": path, "payload": body},
        "requests": len(results),
        "concurrency": args.concurrency,
        "warmup": args.warmup,
        "started_at": started_at,
        "duration_s": round(elapsed, 3),
        "throughput_rps": round(len(results) / elapsed, 2),
        "status_counts": {str(k): v for k, v in sorted(statuses.items())},
        "errors": errors,
        "error_rate": round(errors / len(results), 4) if results else None,
        "latency_ms": {
            "min": round(min(latencies), 2),
            "mean": round(sum(latencies) / len(latencies), 2),
            "p50": round(nearest_rank(latencies, 50), 2),
            "p95": round(nearest_rank(latencies, 95), 2),
            "p99": round(nearest_rank(latencies, 99), 2),
            "max": round(max(latencies), 2),
        },
        "resources": resources,
        "target": {"base_url": args.base_url, **fetch_version(args.base_url)},
        "machine": {
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
    }


def print_result(result: dict) -> None:
    latency, res = result["latency_ms"], result["resources"]
    target = result["target"]
    print(
        f"[{result['label']}] {result['scenario']} {result['request']['method']} "
        f"{result['request']['path']} | versi {target.get('version')} commit "
        f"{str(target.get('commit'))[:7]}"
    )
    print(
        f"  request {result['requests']} (concurrency {result['concurrency']}) dalam "
        f"{result['duration_s']} s -> throughput {result['throughput_rps']} req/s"
    )
    print(
        f"  error {result['errors']} ({result['error_rate']:.1%}) status {result['status_counts']}"
    )
    print(
        f"  latency ms: p50 {latency['p50']} | p95 {latency['p95']} | p99 {latency['p99']} | "
        f"max {latency['max']}"
    )
    if "cpu_avg_pct" in res:
        print(
            f"  CPU {res['cpu_ms_per_request']} ms per request, rata-rata {res['cpu_avg_pct']}% "
            f"({res['cpu_seconds']} detik CPU dari cgroup), "
            f"RAM maks {res['mem_max_mib']} MiB ({res['samples']} sampel docker stats)"
        )


def compare(first: Path, second: Path) -> None:
    a = json.loads(first.read_text(encoding="utf-8"))
    b = json.loads(second.read_text(encoding="utf-8"))
    rows = [
        (
            "Versi / commit",
            f"{a['target'].get('version')} / {str(a['target'].get('commit'))[:7]}",
            f"{b['target'].get('version')} / {str(b['target'].get('commit'))[:7]}",
            None,
        ),
        (
            "Request x concurrency",
            f"{a['requests']} x {a['concurrency']}",
            f"{b['requests']} x {b['concurrency']}",
            None,
        ),
        ("Throughput (req/s)", a["throughput_rps"], b["throughput_rps"], True),
        ("Error rate", a["error_rate"], b["error_rate"], False),
        ("P50 (ms)", a["latency_ms"]["p50"], b["latency_ms"]["p50"], False),
        ("P95 (ms)", a["latency_ms"]["p95"], b["latency_ms"]["p95"], False),
        (
            "CPU per request (ms)",
            a["resources"].get("cpu_ms_per_request"),
            b["resources"].get("cpu_ms_per_request"),
            False,
        ),
        (
            "CPU rata-rata selama uji (%)",
            a["resources"].get("cpu_avg_pct"),
            b["resources"].get("cpu_avg_pct"),
            None,
        ),
        (
            "RAM maks (MiB)",
            a["resources"].get("mem_max_mib"),
            b["resources"].get("mem_max_mib"),
            False,
        ),
    ]
    print(f"| Metrik | {a['label']} | {b['label']} | Perubahan |")
    print("|---|---|---|---|")
    for name, before, after, higher_is_better in rows:
        change = ""
        if higher_is_better is not None and isinstance(before, int | float) and before:
            delta = (after - before) / before * 100
            better = delta > 0 if higher_is_better else delta < 0
            change = f"{delta:+.1f}% ({'lebih baik' if better else 'lebih buruk'})"
        print(f"| {name} | {before} | {after} | {change} |")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="jalankan pengujian beban")
    run_cmd.add_argument("--base-url", required=True)
    run_cmd.add_argument("--scenario", choices=sorted(SCENARIOS), default="summary")
    run_cmd.add_argument("--requests", type=int, default=200)
    run_cmd.add_argument("--concurrency", type=int, default=10)
    run_cmd.add_argument("--warmup", type=int, default=10)
    run_cmd.add_argument("--container", help="nama container untuk docker stats")
    run_cmd.add_argument("--label", default="run")
    run_cmd.add_argument("--out", type=Path)
    compare_cmd = sub.add_parser("compare", help="bandingkan dua hasil (tabel markdown)")
    compare_cmd.add_argument("first", type=Path)
    compare_cmd.add_argument("second", type=Path)
    args = parser.parse_args(argv)

    if args.command == "compare":
        compare(args.first, args.second)
        return 0
    result = run_load(args)
    print_result(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  hasil disimpan: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
