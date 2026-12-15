# Changelog

Versi mengikuti tag git `vX.Y.Z`; image di GHCR diberi tag yang sama dan `sha-<commit>`.

## 1.1.0

- **Filter status** di Daftar Order (`/orders?status=diterima|diproses|selesai`) lengkap dengan
  jumlah order per status, juga di API (`GET /api/orders?status=...`). Status yang tidak dikenal
  ditolak dengan HTTP 422. Setelah mengubah status, halaman kembali ke filter yang sama.
- **Ringkasan lebih efisien:** dihitung di database dengan satu query `GROUP BY`. Versi 1.0.0
  membaca semua order ke Python, sehingga dengan 5000 order dan 10 request paralel P95-nya
  sekitar 13,6 detik. Uji lokal 1.1.0 pada kondisi yang sama: P95 sekitar 28 ms.
- **Index baru** `idx_orders_status_id (status, id)` untuk filter dan ringkasan. Perubahan skema
  hanya menambah index (tabel tidak berubah), sehingga rollback ke 1.0.0 tetap aman.
- **Tampilan lebih rapi dan mudah dipakai:**
  - Di layar HP, Daftar Order tampil sebagai kartu, sehingga status dan tombol aksi selalu
    terlihat tanpa geser ke samping.
  - Label aksi diperjelas menjadi "Mulai proses" / "Tandai selesai".
  - Pesan error form tampil di bawah kolom yang salah, dan kursor pindah ke isian pertama yang
    salah.
  - Ringkasan menampilkan porsi tiap status.
  - Waktu di dashboard tampil dalam WIB.
  - Halaman gangguan 503 menyimpan isian form dan menyediakan tombol "Coba simpan lagi".
  - Halaman 401 dashboard menjelaskan cara mendapatkan URL bertoken.
  - Target sentuh di HP minimal 44 px, fokus keyboard terlihat jelas, dan ada dukungan
    *reduced motion*.

## 1.0.0 - 2026-12-15

- Rilis stabil pertama: buat order, daftar order, ubah status
  (`diterima -> diproses -> selesai`), dan ringkasan per status.
- Endpoint operasional `/health`, `/ready`, `/version`, `/metrics`, `/dashboard`; log JSON dengan
  request ID dan span; alert error rate dan P95.
