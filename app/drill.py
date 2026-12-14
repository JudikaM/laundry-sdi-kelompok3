"""Alat bantu drill dan eksperimen kinerja.

Hanya boleh dipakai di salinan uji (APP_ENV=drill) atau lokal (development/test):
  python -m app.drill seed --orders 5000 --reset   # kondisi awal benchmark yang selalu sama
  python -m app.drill delete-order --id 3          # simulasi kehilangan satu record (uji restore)
Hasil dicetak sebagai satu baris JSON.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.config import Settings
from app.db import connect, init_db, insert_generated_orders

ALLOWED_ENVS = ("drill", "development", "test")


def guard(settings: Settings) -> None:
    if settings.app_env not in ALLOWED_ENVS:
        raise SystemExit(
            f"DITOLAK: perintah drill hanya untuk APP_ENV {', '.join(ALLOWED_ENVS)}; "
            f"sekarang APP_ENV={settings.app_env}."
        )


def seed(settings: Settings, orders: int, reset: bool, seed_value: int) -> dict:
    guard(settings)
    init_db(settings.database_path)
    conn = connect(settings.database_path)
    try:
        if reset:
            with conn:
                conn.execute("DELETE FROM orders")
                conn.execute("DELETE FROM sqlite_sequence WHERE name = 'orders'")
        inserted = insert_generated_orders(conn, orders, seed_value)
        (total,) = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
    finally:
        conn.close()
    return {
        "action": "seed",
        "reset": reset,
        "inserted": inserted,
        "orders": total,
        "seed": seed_value,
    }


def delete_order(settings: Settings, order_id: int) -> dict:
    guard(settings)
    conn = connect(settings.database_path)
    try:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise SystemExit(f"Order #{order_id} tidak ada.")
        with conn:
            conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    finally:
        conn.close()
    return {"action": "delete-order", "deleted": dict(row)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.drill", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    seed_cmd = sub.add_parser("seed", help="isi order sintetis deterministik")
    seed_cmd.add_argument("--orders", type=int, default=5000)
    seed_cmd.add_argument("--reset", action="store_true", help="hapus semua order dulu")
    seed_cmd.add_argument("--seed", type=int, default=42)
    delete_cmd = sub.add_parser("delete-order", help="hapus satu order (simulasi kehilangan data)")
    delete_cmd.add_argument("--id", type=int, required=True)
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.command == "seed":
        result = seed(settings, args.orders, args.reset, args.seed)
    else:
        result = delete_order(settings, args.id)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
