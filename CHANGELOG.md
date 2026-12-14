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

## 1.0.0 - 2026-12-15

- Rilis stabil pertama: buat order, daftar order, ubah status
  (`diterima -> diproses -> selesai`), dan ringkasan per status.
- Endpoint operasional `/health`, `/ready`, `/version`, `/metrics`, `/dashboard`; log JSON dengan
  request ID dan span; alert error rate dan P95.
