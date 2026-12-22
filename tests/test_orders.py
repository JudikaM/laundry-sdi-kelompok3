"""Tes bisnis wajib: transaksi sukses, input tidak valid, dan aturan bisnis."""

from __future__ import annotations

import json
import sqlite3

import pytest

from tests.helpers import change_status, create_order


def count_orders(client) -> int:
    return len(client.get("/api/orders").json())


# ------------------------------------------------------------------ transaksi sukses
def test_buat_order_sukses_dan_total_dihitung_server(client):
    response = create_order(client, nama_pelanggan="Budi", layanan_kode="CS", berat_kg=3)

    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "diterima"
    assert order["total_harga"] == 24000  # 3 kg x Rp8.000 (Cuci Setrika)
    assert order["layanan_nama"] == "Cuci Setrika"
    stored = client.get(f"/api/orders/{order['id']}").json()
    assert stored["nama_pelanggan"] == "Budi"


def test_total_dibulatkan_ke_rupiah_terdekat(client):
    order = create_order(client, layanan_kode="CK", berat_kg=2.5).json()
    assert order["total_harga"] == 15000  # 2,5 kg x Rp6.000


@pytest.mark.parametrize(
    ("berat_kg", "layanan_kode", "total_harga"),
    [(0.1, "SS", 500), (49.9, "SS", 249500), (50.0, "SS", 250000)],
)
def test_total_order_pada_batas_berat(client, berat_kg, layanan_kode, total_harga):
    order = create_order(client, layanan_kode=layanan_kode, berat_kg=berat_kg).json()

    assert order["total_harga"] == total_harga


# ------------------------------------------------------------------ input tidak valid
@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"berat_kg": 0}, "berat_kg"),
        ({"berat_kg": -2}, "berat_kg"),
        ({"berat_kg": 50.5}, "berat_kg"),
        ({"berat_kg": 2.55}, "berat_kg"),
        ({"berat_kg": "abc"}, "berat_kg"),
        ({"nama_pelanggan": "   "}, "nama_pelanggan"),
        ({"layanan_kode": ""}, "layanan_kode"),
        ({"total_harga": 1}, "total_harga"),  # harga tidak boleh dikirim klien
    ],
)
def test_input_tidak_valid_ditolak_dan_tidak_tersimpan(client, overrides, field):
    before = count_orders(client)

    response = create_order(client, **overrides)

    assert response.status_code == 422
    assert field in json.dumps(response.json())
    assert count_orders(client) == before


def test_layanan_yang_tidak_ada_ditolak(client):
    response = create_order(client, layanan_kode="XX")

    assert response.status_code == 422
    assert "XX" in response.json()["detail"]
    assert count_orders(client) == 0


# ------------------------------------------------------------------ aturan bisnis
def test_status_maju_satu_langkah_sampai_selesai(client):
    order_id = create_order(client).json()["id"]

    first = change_status(client, order_id, "diproses")
    second = change_status(client, order_id, "selesai")

    assert first.status_code == 200
    assert first.json()["status"] == "diproses"
    assert second.status_code == 200
    assert second.json()["status"] == "selesai"


@pytest.mark.parametrize(
    ("steps", "target"),
    [
        ([], "selesai"),  # melompat
        ([], "diterima"),  # tidak berubah
        (["diproses"], "diterima"),  # mundur
        (["diproses", "selesai"], "diproses"),  # mengubah status final
        (["diproses", "selesai"], "selesai"),
    ],
)
def test_aturan_bisnis_perubahan_status_ditolak(client, steps, target):
    order_id = create_order(client).json()["id"]
    for step in steps:
        assert change_status(client, order_id, step).status_code == 200

    response = change_status(client, order_id, target)

    assert response.status_code == 409
    expected = steps[-1] if steps else "diterima"
    assert client.get(f"/api/orders/{order_id}").json()["status"] == expected


def test_status_tidak_dikenal_422(client):
    order_id = create_order(client).json()["id"]
    assert change_status(client, order_id, "hilang").status_code == 422


def test_order_tidak_ada_404(client):
    assert change_status(client, 999, "diproses").status_code == 404
    assert client.get("/api/orders/999").status_code == 404


# ------------------------------------------------------------------ ringkasan
def test_ringkasan_jumlah_per_status(client):
    ids = [create_order(client, berat_kg=berat).json()["id"] for berat in (1, 2, 3)]
    change_status(client, ids[0], "diproses")
    change_status(client, ids[1], "diproses")
    change_status(client, ids[1], "selesai")

    summary = client.get("/api/summary").json()

    counts = {item["status"]: item["jumlah"] for item in summary["per_status"]}
    assert counts == {"diterima": 1, "diproses": 1, "selesai": 1}
    assert summary["total_order"] == 3
    assert summary["total_berat_kg"] == 6.0
    assert summary["total_harga"] == 6 * 8000


def test_ringkasan_tanpa_order_semua_nol(client):
    summary = client.get("/api/summary").json()

    assert [item["status"] for item in summary["per_status"]] == ["diterima", "diproses", "selesai"]
    assert all(item["jumlah"] == 0 and item["total_harga"] == 0 for item in summary["per_status"])
    assert summary["total_order"] == 0


# ------------------------------------------------------------------ v1.1.0: filter status
def test_api_daftar_order_bisa_difilter_per_status(client):
    ids = [create_order(client).json()["id"] for _ in range(3)]
    change_status(client, ids[0], "diproses")
    change_status(client, ids[1], "diproses")
    change_status(client, ids[1], "selesai")

    diproses = client.get("/api/orders", params={"status": "diproses"}).json()
    diterima = client.get("/api/orders", params={"status": "diterima"}).json()

    assert [order["id"] for order in diproses] == [ids[0]]
    assert [order["id"] for order in diterima] == [ids[2]]
    assert len(client.get("/api/orders").json()) == 3


def test_api_filter_status_tidak_dikenal_422(client):
    assert client.get("/api/orders", params={"status": "hilang"}).status_code == 422


def test_index_status_hanya_tambahan_skema(settings, client):
    conn = sqlite3.connect(settings.database_path)
    try:
        indexes = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
        }
        columns = [row[1] for row in conn.execute("PRAGMA table_info(orders)")]
    finally:
        conn.close()

    assert "idx_orders_status_id" in indexes
    # Kolom tabel sama dengan v1.0.0, jadi rollback ke image lama tetap aman.
    assert columns == [
        "id",
        "nama_pelanggan",
        "layanan_kode",
        "berat_kg",
        "total_harga",
        "status",
        "created_at",
        "updated_at",
    ]
