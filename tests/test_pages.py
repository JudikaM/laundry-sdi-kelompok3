"""Tes tiga layar inti (HTML)."""

from __future__ import annotations

from tests.helpers import create_order


def test_tiga_layar_inti_tampil(client):
    for path in ("/orders/new", "/orders", "/summary"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "text/html" in response.headers["content-type"]


def test_form_buat_order_redirect_ke_daftar(client):
    response = client.post(
        "/orders",
        data={"nama_pelanggan": "Citra", "layanan_kode": "CK", "berat_kg": "2,5"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/orders?created=")
    page = client.get(location)
    assert "Citra" in page.text
    assert "Rp15.000" in page.text


def test_form_input_tidak_valid_menampilkan_pesan(client):
    response = client.post(
        "/orders", data={"nama_pelanggan": "", "layanan_kode": "CK", "berat_kg": "0"}
    )

    assert response.status_code == 422
    assert "Nama pelanggan wajib diisi" in response.text
    assert "Berat harus angka" in response.text


def test_form_ubah_status_mengikuti_aturan(client):
    order_id = create_order(client).json()["id"]

    skipped = client.post(f"/orders/{order_id}/status", data={"status": "selesai"})
    moved = client.post(
        f"/orders/{order_id}/status", data={"status": "diproses"}, follow_redirects=False
    )

    assert skipped.status_code == 409
    assert "hanya bisa diubah ke" in skipped.text
    assert moved.status_code == 303


def test_halaman_ringkasan_menampilkan_jumlah(client):
    create_order(client)
    create_order(client)

    page = client.get("/summary")

    assert "Total order" in page.text
    assert "Rp48.000" in page.text
