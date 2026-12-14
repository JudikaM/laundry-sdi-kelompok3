"""Backup dan restore database SQLite memakai Online Backup API (aman walau mode WAL).

Dijalankan di dalam container (lihat `scripts/ops.py backup` dan `scripts/ops.py restore`):
  python -m app.backup create --label manual
  python -m app.backup restore /backups/<nama-file>.db
  python -m app.backup list
  python -m app.backup inspect
Hasil dicetak sebagai satu baris JSON agar mudah dibaca skrip.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from app.config import Settings


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_db(path: Path) -> dict:
    conn = sqlite3.connect(path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        layanan = conn.execute("SELECT COUNT(*) FROM layanan").fetchone()[0]
        max_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM orders").fetchone()[0]
    finally:
        conn.close()
    return {"integrity": integrity, "orders": orders, "layanan": layanan, "max_order_id": max_id}


def create_backup(settings: Settings, label: str = "manual") -> dict:
    label = re.sub(r"[^a-z0-9-]+", "-", label.lower()).strip("-") or "manual"
    if not settings.database_path.exists():
        raise SystemExit(f"Database {settings.database_path} tidak ditemukan.")
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = settings.backup_dir / f"laundry-{settings.app_env}-{stamp}-{label}.db"
    source = sqlite3.connect(settings.database_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
        # File backup berdiri sendiri (tanpa file -wal/-shm).
        destination.execute("PRAGMA journal_mode = DELETE")
    finally:
        destination.close()
        source.close()
    info = inspect_db(target)
    if info["integrity"] != "ok":
        raise SystemExit(f"Backup {target} gagal cek integritas: {info['integrity']}")
    return {
        "action": "backup",
        "file": target.as_posix(),
        "bytes": target.stat().st_size,
        "sha256": sha256(target),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **info,
    }


def restore_backup(settings: Settings, backup_file: Path) -> dict:
    """Timpa isi database dengan backup. Jalankan saat aplikasi berhenti."""
    if not backup_file.exists():
        raise SystemExit(f"File backup {backup_file} tidak ditemukan.")
    before_restore = inspect_db(backup_file)
    if before_restore["integrity"] != "ok":
        raise SystemExit(f"Backup {backup_file} rusak: {before_restore['integrity']}")
    safety = None
    if settings.database_path.exists():
        # Simpan kondisi sekarang dulu supaya restore pun bisa dibatalkan.
        safety = create_backup(settings, label="pre-restore")
    source = sqlite3.connect(backup_file)
    destination = sqlite3.connect(settings.database_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return {
        "action": "restore",
        "restored_from": backup_file.as_posix(),
        "backup_sha256": sha256(backup_file),
        "safety_backup": safety["file"] if safety else None,
        "after": inspect_db(settings.database_path),
    }


def list_backups(settings: Settings) -> dict:
    files = sorted(settings.backup_dir.glob("*.db")) if settings.backup_dir.exists() else []
    return {
        "action": "list",
        "backups": [{"file": f.as_posix(), "bytes": f.stat().st_size} for f in files],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.backup", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="buat backup database")
    create.add_argument("--label", default="manual")
    restore = sub.add_parser("restore", help="restore database dari file backup")
    restore.add_argument("file", type=Path)
    sub.add_parser("list", help="daftar file backup")
    sub.add_parser("inspect", help="integritas dan jumlah data di database aktif")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.command == "create":
        result = create_backup(settings, args.label)
    elif args.command == "restore":
        result = restore_backup(settings, args.file)
    elif args.command == "list":
        result = list_backups(settings)
    else:
        result = {"action": "inspect", **inspect_db(settings.database_path)}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
