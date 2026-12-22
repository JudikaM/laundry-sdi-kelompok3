"""Tes tiga layar inti (HTML)."""

from __future__ import annotations

from tests.helpers import change_status, create_order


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
    # Kolom yang salah ditandai untuk pembaca layar, kolom yang benar tidak.
    assert 'aria-describedby="nama_pelanggan-error"' in response.text
    assert 'id="berat_kg-error"' in response.text
    assert 'aria-describedby="layanan_kode-error"' not in response.text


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


# ------------------------------------------------------------------ v1.1.0: filter status
def test_halaman_daftar_bisa_difilter_per_status(client):
    andi = create_order(client, nama_pelanggan="Andi").json()["id"]
    create_order(client, nama_pelanggan="Citra")
    change_status(client, andi, "diproses")

    page = client.get("/orders?status=diproses")

    assert page.status_code == 200
    assert "Andi" in page.text
    assert "Citra" not in page.text
    assert "berstatus diproses" in page.text


def test_filter_halaman_tidak_dikenal_422(client):
    page = client.get("/orders?status=hilang")

    assert page.status_code == 422
    assert "Filter status &#39;hilang&#39; tidak dikenal" in page.text


def test_ubah_status_kembali_ke_filter_yang_sama(client):
    order_id = create_order(client).json()["id"]

    response = client.post(
        f"/orders/{order_id}/status",
        data={"status": "diproses", "filter_status": "diterima"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/orders?updated={order_id}&status=diterima"


# ------------------------------------------------------------------ halaman error
def test_gangguan_503_menyimpan_isian_untuk_dikirim_ulang(make_client):
    client = make_client(app_env="staging", fault_mode="order_503", ops_token="rahasia-staging")

    page = client.post(
        "/orders", data={"nama_pelanggan": "Citra", "layanan_kode": "CS", "berat_kg": "2,5"}
    )

    assert page.status_code == 503
    assert "Order belum tersimpan" in page.text
    assert "Coba simpan lagi" in page.text
    assert 'name="nama_pelanggan" value="Citra"' in page.text
    assert 'name="berat_kg" value="2.5"' in page.text
    assert "2,5 kg" in page.text
    assert "Cuci Setrika" in page.text


def test_dashboard_tanpa_token_menjelaskan_cara_membuka(make_client):
    staging = make_client(app_env="staging", ops_token="rahasia-staging")
    page = staging.get("/dashboard")

    assert page.status_code == 401
    assert "Butuh token monitoring" in page.text
    assert "python scripts/ops.py dashboard staging" in page.text
    assert "rahasia-staging" not in page.text


def test_dashboard_tanpa_token_di_lokal_tanpa_perintah_ops(client):
    page = client.get("/dashboard")

    assert page.status_code == 401
    assert "scripts/ops.py" not in page.text
