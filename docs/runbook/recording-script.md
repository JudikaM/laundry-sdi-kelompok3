# Naskah Rekaman Demo Cadangan (5-7 menit)

Rekaman ini harus diambil anggota dari environment kelompok yang benar-benar berjalan. Jangan
menampilkan token, secret, URL dashboard bertoken, atau data pelanggan nyata. Gunakan order sintetis.

## Sebelum merekam

- Pastikan anggota yang merekam dapat masuk ke staging dan production demo kelompok.
- Pastikan pipeline/runner yang akan ditunjukkan aktif; jangan memicu rilis atau rollback untuk
  rekaman jika belum disepakati dengan anggota lain.
- Buka tab Actions, staging, production demo, dashboard monitoring, dan dokumentasi bukti.
- Siapkan satu order sintetis dan catat nomornya. Sembunyikan nilai token di address bar.
- Rekam layar beserta narasi; sebutkan tanggal dan bahwa ini environment demo kelompok.

## Urutan dan narasi

| Waktu | Tampilkan | Narasi / bukti |
|---|---|---|
| 0:00-0:35 | README dan arsitektur | Perkenalkan aplikasi laundry, dua environment utama dan drill. Jelaskan tujuan pipeline: build sekali, uji di staging, lalu promote digest yang sama. |
| 0:35-1:25 | GitHub Actions release/promote dan `/version` staging + production | Tunjukkan run rilis dan promote yang sudah selesai. Cocokkan versi, commit, dan digest dari `/version`; jangan tampilkan token. |
| 1:25-2:10 | Production demo: buat atau buka order sintetis, daftar dan filter status | Tunjukkan transaksi bisnis dan bahwa data tetap ada. Jika tidak membuat order baru, gunakan nomor sintetis yang sudah ada. |
| 2:10-3:00 | Tab CI drill gagal dan bukti hasil | Tunjukkan CI berhenti di gerbang tes dan build/deploy dilewati. Tegaskan branch drill sengaja gagal dan tidak untuk di-merge. |
| 3:00-4:05 | Screenshot dashboard alert dan pulih, lalu log drill | Terangkan fault `order_503`, alert, rollback dan pemulihan. Hubungkan angka screenshot dengan file hasil drill. Screenshot mendukung rekaman, bukan pengganti demo live bila diminta dosen. |
| 4:05-5:05 | Hasil benchmark v1.0.0 vs v1.1.0 | Tunjukkan P95 23.267 ms menjadi 64 ms dan throughput 0,48 menjadi 213,18 req/s; sebutkan kondisi uji dan keterbatasan satu mesin/satu kali uji per versi. |
| 5:05-5:50 | Runbook rollback dan backup/restore | Jelaskan beda rollback image/config dengan restore database. Tunjukkan bukti restore dan data persistence tanpa menjalankan perubahan pada production. |
| 5:50-6:20 | Ringkasan | Sebutkan batas sistem, hal yang berhasil dibuktikan, dan bahwa tiap anggota siap menjelaskan alur serta kontribusinya. |

## Setelah merekam

- Putar ulang dan pastikan suara, teks, versi, dan digest terbaca.
- Pastikan tidak ada secret/token atau data pribadi yang terlihat.
- Simpan file sesuai batas ukuran dosen; unggah ke lokasi yang disepakati kelompok.
- Tambahkan tautan rekaman pada issue/PR sebagai bukti kontribusi anggota yang merekam. Jangan
  menulis tautan atau hasil rekaman sebelum file benar-benar tersedia.
