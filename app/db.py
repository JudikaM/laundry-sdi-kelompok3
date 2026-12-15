"""Penyimpanan persisten: satu file SQLite (di container berada di volume /data)."""

from __future__ import annotations

import random
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from app.domain import STATUSES, hitung_total

SCHEMA = """
CREATE TABLE IF NOT EXISTS layanan (
    kode          TEXT PRIMARY KEY,
    nama          TEXT NOT NULL,
    harga_per_kg  INTEGER NOT NULL CHECK (harga_per_kg > 0)
);

CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    nama_pelanggan  TEXT    NOT NULL,
    layanan_kode    TEXT    NOT NULL REFERENCES layanan (kode),
    berat_kg        REAL    NOT NULL CHECK (berat_kg > 0),
    total_harga     INTEGER NOT NULL CHECK (total_harga >= 0),
    status          TEXT    NOT NULL CHECK (status IN ('diterima', 'diproses', 'selesai')),
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

-- v1.1.0: index untuk filter status dan ringkasan per status. Perubahan ini hanya MENAMBAH
-- index (tabel tidak berubah), sehingga image v1.0.0 tetap bisa memakai database yang sama
-- saat rollback.
CREATE INDEX IF NOT EXISTS idx_orders_status_id ON orders (status, id);
"""

# Katalog layanan berasal dari seed, jadi tidak ada halaman admin. Harganya sintetis.
LAYANAN_SEED = (
    ("CK", "Cuci Kering", 6000),
    ("CS", "Cuci Setrika", 8000),
    ("SS", "Setrika Saja", 5000),
)

NAMA_SINTETIS = (
    "Andi",
    "Budi",
    "Citra",
    "Dewi",
    "Eka",
    "Fajar",
    "Gita",
    "Hadi",
    "Intan",
    "Joko",
    "Kartika",
    "Lukas",
)

INSERT_ORDER_SQL = (
    "INSERT INTO orders (nama_pelanggan, layanan_kode, berat_kg, total_harga, status, "
    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
)


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    # check_same_thread=False: FastAPI bisa membuka koneksi di satu thread worker lalu
    # memakainya di thread lain. Satu koneksi tetap hanya dipakai oleh satu request.
    conn = sqlite3.connect(path, timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db(path: Path, seed_demo_orders: int = 0) -> None:
    """Buat skema dan seed. Aman dijalankan berulang kali (idempotent)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO layanan (kode, nama, harga_per_kg) VALUES (?, ?, ?)",
                LAYANAN_SEED,
            )
        if seed_demo_orders > 0:
            (count,) = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
            if count == 0:
                insert_generated_orders(conn, seed_demo_orders)
    finally:
        conn.close()


def generate_orders(count: int, seed: int = 42) -> list[tuple]:
    """Order sintetis yang deterministik: seed sama menghasilkan data yang sama."""
    rng = random.Random(seed)
    harga = {kode: harga for kode, _, harga in LAYANAN_SEED}
    kode_list = list(harga)
    start = datetime(2026, 12, 1, 1, 0, tzinfo=UTC)
    rows = []
    for i in range(count):
        kode = rng.choice(kode_list)
        berat = Decimal(rng.randint(5, 100)) / 10
        status = rng.choice(STATUSES)
        created = (start + timedelta(minutes=7 * i)).isoformat(timespec="seconds")
        nama = f"{rng.choice(NAMA_SINTETIS)} {rng.randint(1, 99):02d}"
        total = hitung_total(berat, harga[kode])
        rows.append((nama, kode, float(berat), total, status, created, created))
    return rows


def insert_generated_orders(conn: sqlite3.Connection, count: int, seed: int = 42) -> int:
    rows = generate_orders(count, seed)
    with conn:
        conn.executemany(INSERT_ORDER_SQL, rows)
    return len(rows)


def check_ready(path: Path) -> tuple[bool, dict]:
    """Cek dependensi penting: file database bisa dibuka dan katalog layanan tersedia."""
    if not path.exists():
        return False, {"database": f"file {path} belum ada"}
    try:
        conn = connect(path)
        try:
            (layanan,) = conn.execute("SELECT COUNT(*) FROM layanan").fetchone()
            conn.execute("SELECT id FROM orders LIMIT 1").fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, {"database": f"error: {exc}"}
    if layanan == 0:
        return False, {"database": "ok", "seed_layanan": "kosong"}
    return True, {"database": "ok", "seed_layanan": layanan}
