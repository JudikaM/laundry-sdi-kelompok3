"""Layanan bisnis: menggabungkan aturan (domain) dengan penyimpanan (repository)."""

from __future__ import annotations

import sqlite3

from app import repository as repo
from app.config import Settings
from app.db import utc_now
from app.domain import (
    STATUS_DITERIMA,
    STATUSES,
    BusinessRuleError,
    InvalidInputError,
    NotFoundError,
    SimulatedFaultError,
    check_transition,
    hitung_total,
)
from app.schemas import OrderCreate

RECENT_LIMIT = 100


def create_order(conn: sqlite3.Connection, data: OrderCreate, settings: Settings) -> dict:
    if settings.fault_mode == "order_503":
        # Fault terkontrol untuk drill. Config menolak FAULT_MODE di production.
        raise SimulatedFaultError(
            "SIMULASI gangguan: pembuatan order sengaja digagalkan (FAULT_MODE=order_503)."
        )
    layanan = repo.get_layanan(conn, data.layanan_kode)
    if layanan is None:
        raise InvalidInputError(f"Layanan dengan kode '{data.layanan_kode}' tidak ada.")
    order_id = repo.insert_order(
        conn,
        nama_pelanggan=data.nama_pelanggan,
        layanan_kode=layanan["kode"],
        berat_kg=float(data.berat_kg),
        total_harga=hitung_total(data.berat_kg, layanan["harga_per_kg"]),
        status=STATUS_DITERIMA,
        now=utc_now(),
    )
    return get_order(conn, order_id)


def get_order(conn: sqlite3.Connection, order_id: int) -> dict:
    order = repo.get_order(conn, order_id)
    if order is None:
        raise NotFoundError(f"Order #{order_id} tidak ditemukan.")
    return order


def list_orders(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    return repo.list_recent_orders(conn, RECENT_LIMIT, status)


def change_status(conn: sqlite3.Connection, order_id: int, target: str) -> dict:
    order = get_order(conn, order_id)
    check_transition(order["status"], target)
    if not repo.update_status(conn, order_id, order["status"], target, utc_now()):
        raise BusinessRuleError(
            "Status order baru saja diubah oleh request lain. Muat ulang halaman lalu coba lagi."
        )
    return get_order(conn, order_id)


def summary(conn: sqlite3.Connection) -> dict:
    """Ringkasan jumlah order per status.

    v1.1.0: dihitung di database dengan satu query GROUP BY, jadi Python hanya membaca satu
    baris per status. v1.0.0 membaca semua order ke Python; dengan 5000 order dan 10 request
    paralel, P95-nya sekitar 13,6 detik karena modul sqlite3 berebut GIL di setiap baris.
    """
    per_status = {
        status: {"status": status, "jumlah": 0, "berat_kg": 0.0, "total_harga": 0}
        for status in STATUSES
    }
    for row in repo.summary_by_status(conn):
        per_status[row["status"]].update(
            jumlah=row["jumlah"],
            berat_kg=round(row["berat_kg"], 1),
            total_harga=row["total_harga"],
        )
    items = list(per_status.values())
    return {
        "per_status": items,
        "total_order": sum(item["jumlah"] for item in items),
        "total_berat_kg": round(sum(item["berat_kg"] for item in items), 1),
        "total_harga": sum(item["total_harga"] for item in items),
    }
