# Postmortem: Pembuatan Order Gagal di Staging (Drill, 15 Desember 2026)

> Kejadian ini adalah **simulasi** (fault terkontrol `FAULT_MODE=order_503`) yang sengaja
> dijalankan di staging. Production demo tidak terdampak.

## Ringkasan

Pukul 01:59:18 UTC, rilis kandidat v1.1.0 di staging membawa perubahan konfigurasi yang membuat
semua permintaan buat order (`POST /api/orders`) dijawab 503. Alert menyala 8,7 detik kemudian.
Staging dipulihkan dengan rollback ke v1.0.0 (image dan konfigurasi yang diketahui baik) lewat
workflow GitHub, dan transaksi normal kembali sekitar 75 detik setelah injeksi.

## Dampak

- Environment: staging saja. Production demo tetap v1.0.0 (`bbd0e4a`).
- 41 dari 42 request valid selama gangguan gagal (error rate 97,6%); semuanya pada fitur buat
  order. Halaman daftar, ringkasan, dan API baca tetap berjalan.
- Tidak ada data yang hilang atau rusak.

## Timeline (UTC)

| Waktu | Kejadian |
|---|---|
| 01:59:18 | Deploy #4: kandidat v1.1.0 dengan konfigurasi `FAULT_MODE=order_503` |
| 01:59:22 | Smoke test pasca-deploy gagal di langkah `buat_order` (503); rollback otomatis sengaja dimatikan untuk drill |
| 01:59:26 | Alert `HIGH_ERROR_RATE` FIRING (deteksi, 8,7 detik setelah injeksi) |
| 01:59:29 | Diagnosis dari log dan `/version` |
| 01:59:30 | Tindakan: workflow Rollback (staging, tujuan 1.0.0) dijalankan |
| 02:00:21 | Rollback selesai (deployment #5), smoke test lolos |
| 02:00:33 | Verifikasi: 30 transaksi pemulihan sukses, status metrik OK |

## Deteksi

Ada dua sinyal: smoke test pasca-deploy langsung gagal, lalu aturan alert `HIGH_ERROR_RATE`
(error 5xx / request valid > 5%, minimal 10 request valid) menyala begitu traffic masuk.
Error 4xx tidak ikut dihitung, sehingga alert hanya bereaksi pada gangguan layanan.

## Diagnosis dan penyebab

- `python scripts/ops.py logs staging --errors` menampilkan 41 baris `POST /api/orders 503`
  dengan `fault_mode: order_503`, beserta request ID yang sama dengan tabel "Error 5xx terbaru"
  di dashboard.
- `/version` menunjukkan versi 1.1.0 dengan `fault_mode: order_503`, dan riwayat deploy mencatat
  deployment #4 mengubah konfigurasi `FAULT_MODE`.
- **Penyebab:** perubahan konfigurasi pada rilis terakhir (disimulasikan), bukan kode aplikasi.

## Penanganan

Rollback ke isi deployment #2: image v1.0.0 dengan digest yang sama seperti production dan
salinan konfigurasi yang diketahui baik. Dijalankan oleh job di runner self-hosted lewat workflow
Rollback ([run 49442951294](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49442951294)).
Downtime selama penggantian container (Recreate) 2.041 ms.

## Yang berjalan baik

- Smoke test dan alert sama-sama mendeteksi gangguan dalam hitungan detik.
- Log JSON dengan request ID dan `fault_mode` membuat penyebab langsung terlihat.
- Rollback mengembalikan image **dan** konfigurasi dalam satu langkah, lalu menguji ulang transaksi.

## Yang perlu diperbaiki

- Waktu dari diagnosis ke tindakan (1 detik) terlalu cepat untuk mewakili operasi nyata, karena
  drill dijalankan dengan skrip. Dalam operasi nyata, waktu ini bergantung pada operator.
- Metrik disimpan di memori proses, sehingga hilang saat container diganti. Bukti harus diambil
  sebelum rollback (sudah dilakukan dengan snapshot `/metrics`).
- Alert hanya tampil di dashboard dan log; belum ada notifikasi aktif (misalnya chat atau email).
- Rollback lewat workflow butuh sekitar 50 detik, kebanyakan untuk menyiapkan job
  (checkout, login registry). Dari terminal, `ops.py rollback` hanya butuh beberapa detik.

## Tindak lanjut

1. Pertahankan rollback otomatis pada smoke test gagal untuk semua deploy di pipeline.
2. Pertimbangkan notifikasi alert (webhook) bila waktu proyek memungkinkan.
3. Cantumkan perintah diagnosis dan rollback cepat di runbook troubleshooting.
