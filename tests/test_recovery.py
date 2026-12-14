"""Tes pemulihan data: backup/restore, data tetap ada, dan pengaman alat drill."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import backup, drill
from app.db import init_db
from app.main import create_app
from tests.helpers import create_order, make_settings


def order_ids(path) -> set[int]:
    conn = sqlite3.connect(path)
    try:
        return {row[0] for row in conn.execute("SELECT id FROM orders")}
    finally:
        conn.close()


def test_restore_mengembalikan_record_yang_terhapus(tmp_path):
    settings = make_settings(tmp_path)
    init_db(settings.database_path, seed_demo_orders=5)
    info = backup.create_backup(settings, label="uji")
    assert info["orders"] == 5
    assert info["integrity"] == "ok"

    drill.delete_order(settings, 3)
    assert 3 not in order_ids(settings.database_path)

    result = backup.restore_backup(settings, tmp_path / "backups" / info["file"].split("/")[-1])

    assert order_ids(settings.database_path) == {1, 2, 3, 4, 5}
    assert result["after"]["orders"] == 5
    assert result["safety_backup"] is not None


def test_data_tetap_ada_saat_aplikasi_dibuat_ulang(tmp_path):
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings)) as first:
        order_id = create_order(first).json()["id"]
    with TestClient(create_app(settings)) as second:
        response = second.get(f"/api/orders/{order_id}")
    assert response.status_code == 200
    assert response.json()["nama_pelanggan"] == "Budi"


def test_alat_drill_ditolak_di_staging(tmp_path):
    settings = make_settings(tmp_path, app_env="staging", ops_token="rahasia-staging")
    init_db(settings.database_path, seed_demo_orders=2)
    with pytest.raises(SystemExit, match="DITOLAK"):
        drill.delete_order(settings, 1)
    with pytest.raises(SystemExit, match="DITOLAK"):
        drill.seed(settings, orders=10, reset=True, seed_value=42)


def test_seed_deterministik_untuk_benchmark(tmp_path):
    settings = make_settings(tmp_path)
    first = drill.seed(settings, orders=50, reset=True, seed_value=42)
    second = drill.seed(settings, orders=50, reset=True, seed_value=42)
    assert first["orders"] == second["orders"] == 50
