"""Operasi penyimpanan (SQL). Setiap operasi dicatat sebagai span 'db.*'."""

from __future__ import annotations

import sqlite3

from app.db import INSERT_ORDER_SQL
from app.observability import span

ORDER_SELECT = """
SELECT o.id, o.nama_pelanggan, o.layanan_kode, l.nama AS layanan_nama, l.harga_per_kg,
       o.berat_kg, o.total_harga, o.status, o.created_at, o.updated_at
FROM orders o
JOIN layanan l ON l.kode = o.layanan_kode
"""


def list_layanan(conn: sqlite3.Connection) -> list[dict]:
    with span("db.list_layanan"):
        rows = conn.execute("SELECT kode, nama, harga_per_kg FROM layanan ORDER BY kode").fetchall()
    return [dict(row) for row in rows]


def get_layanan(conn: sqlite3.Connection, kode: str) -> dict | None:
    with span("db.get_layanan"):
        row = conn.execute(
            "SELECT kode, nama, harga_per_kg FROM layanan WHERE kode = ?", (kode,)
        ).fetchone()
    return dict(row) if row else None


def insert_order(
    conn: sqlite3.Connection,
    *,
    nama_pelanggan: str,
    layanan_kode: str,
    berat_kg: float,
    total_harga: int,
    status: str,
    now: str,
) -> int:
    with span("db.insert_order"), conn:
        cursor = conn.execute(
            INSERT_ORDER_SQL,
            (nama_pelanggan, layanan_kode, berat_kg, total_harga, status, now, now),
        )
    return int(cursor.lastrowid)


def get_order(conn: sqlite3.Connection, order_id: int) -> dict | None:
    with span("db.get_order"):
        row = conn.execute(ORDER_SELECT + " WHERE o.id = ?", (order_id,)).fetchone()
    return dict(row) if row else None


def list_recent_orders(
    conn: sqlite3.Connection, limit: int, status: str | None = None
) -> list[dict]:
    """Order terbaru, bisa difilter per status (memakai index status + id)."""
    with span("db.list_recent_orders", filter=status or "semua"):
        if status is None:
            rows = conn.execute(ORDER_SELECT + " ORDER BY o.id DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute(
                ORDER_SELECT + " WHERE o.status = ? ORDER BY o.id DESC LIMIT ?", (status, limit)
            ).fetchall()
    return [dict(row) for row in rows]


def summary_by_status(conn: sqlite3.Connection) -> list[dict]:
    """Ringkasan dihitung di dalam SQLite; Python hanya menerima satu baris per status."""
    with span("db.summary_by_status"):
        rows = conn.execute(
            "SELECT status, COUNT(*) AS jumlah, COALESCE(SUM(berat_kg), 0) AS berat_kg, "
            "COALESCE(SUM(total_harga), 0) AS total_harga FROM orders GROUP BY status"
        ).fetchall()
    return [dict(row) for row in rows]


def update_status(
    conn: sqlite3.Connection, order_id: int, from_status: str, to_status: str, now: str
) -> bool:
    """Update bersyarat: hanya berhasil bila status di database masih from_status."""
    with span("db.update_status"), conn:
        cursor = conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
            (to_status, now, order_id, from_status),
        )
    return cursor.rowcount == 1
