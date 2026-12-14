"""Fungsi bantu untuk tes."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings

DEFAULT_ENV = {
    "APP_ENV": "test",
    "SEED_DEMO_ORDERS": "0",
    "ALERT_EVAL_INTERVAL_SECONDS": "0",
    "APP_VERSION": "9.9.9",
    "GIT_COMMIT": "abc1234def5678",
    "APP_IMAGE": "ghcr.io/contoh/laundry@sha256:" + "0" * 64,
    "OPS_TOKEN": "token-tes",
}


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    env = {
        **DEFAULT_ENV,
        "DATABASE_PATH": str(tmp_path / "laundry.db"),
        "BACKUP_DIR": str(tmp_path / "backups"),
    }
    env.update({key.upper(): str(value) for key, value in overrides.items()})
    return Settings.from_env(env)


def create_order(client: TestClient, **overrides: object):
    payload = {"nama_pelanggan": "Budi", "layanan_kode": "CS", "berat_kg": 3}
    payload.update(overrides)
    return client.post("/api/orders", json=payload)


def change_status(client: TestClient, order_id: int, status: str):
    return client.patch(f"/api/orders/{order_id}/status", json={"status": status})
