# Eksperimen Kinerja dan Biaya

Dijalankan 15 Desember 2026 (08:50 sampai 08:58 WIB) di environment `drill` (salinan uji).

## Perbaikan yang diuji

Endpoint ringkasan `GET /api/summary`:

- **v1.0.0** (baseline, commit `bbd0e4a`): membaca semua order ke Python lalu menghitung per status.
- **v1.1.0** (perbaikan, commit `e1a42e2`, kandidat rilis dari PR #1): menghitung di database
  dengan satu query `GROUP BY` plus index `(status, id)`, sehingga Python hanya membaca 3 baris.

Kedua image dibangun oleh pipeline dan dipakai sesuai digest:

| Versi | Image |
|---|---|
| v1.0.0 | `ghcr.io/judikam/laundry-sdi-kelompok3@sha256:e338d22bcd3dbe7d6737938c9146dac80c564381a089f2bfe747f1aa237232b1` |
| v1.1.0 | `ghcr.io/judikam/laundry-sdi-kelompok3@sha256:2d2788a28f25c33c030dfb63db4c43c3b3e18c009d9d14f1cf61c05ceed3b32a` |

## Kondisi uji (sama untuk kedua versi)

| | Nilai |
|---|---|
| Mesin | Laptop AMD Ryzen 7 5800HS (8 core / 16 thread), RAM 15,4 GB, Windows 11, Docker Desktop 29.9.3 (VM 16 CPU, 7,5 GiB) |
| Environment | `laundry-drill`, port 8082; container baru untuk setiap versi (`ops.py deploy drill`) |
| Data awal | Reset lalu 5000 order sintetis deterministik (`ops.py seed drill --orders 5000`, seed 42) |
| Beban | `GET /api/summary`, 200 request, concurrency 10, warmup 10 request (tidak dihitung) |
| Klien | `scripts/loadtest.py` dari laptop yang sama, satu koneksi keep-alive per worker |
| Urutan | Baseline lalu perbaikan, berurutan dalam satu sesi (selisih sekitar 7 menit) |

## Metode pengukuran

- **Latency** diukur di sisi klien per request. **P95** memakai nearest-rank: urutkan durasi,
  ambil elemen ke-`ceil(0.95 x n)`.
- **Throughput** = jumlah request / durasi total pengujian.
- **CPU** dihitung dari cgroup container: selisih `usage_usec` sebelum dan sesudah uji. Dari sini
  didapat CPU per request dan CPU rata-rata. `docker stats` tidak dipakai untuk CPU karena uji
  v1.1.0 selesai dalam kurang dari 1 detik, sehingga hanya sempat menghasilkan satu sampel.
- **RAM** = nilai terbesar dari sampel `docker stats` dan `memory.current` cgroup sesudah uji.

## Hasil

| Metrik | v1.0.0 (baseline) | v1.1.0 (GROUP BY) | Perubahan |
|---|---|---|---|
| Request x concurrency | 200 x 10 | 200 x 10 | |
| Error rate | 0% | 0% | |
| Throughput | 0,48 req/s | 213,18 req/s | 444 kali lebih tinggi |
| P50 | 21.266,9 ms | 45,2 ms | -99,8% |
| P95 | 23.267,5 ms | 64,3 ms | -99,7% |
| CPU per request | 3.798,9 ms | 13,6 ms | -99,6% |
| CPU rata-rata selama uji | 181,6% | 290,1% | tidak dibandingkan (durasi uji berbeda jauh) |
| RAM maksimum | 96,0 MiB | 59,2 MiB | -38,3% |

Data mentah: [results/kinerja/](../results/kinerja/). Tabel perbandingan dibuat dengan
`python scripts/loadtest.py compare`.

## Analisis

1. **Penyebab lambatnya v1.0.0 bukan query-nya, tapi jumlah baris yang masuk ke Python.**
   Uji tambahan di dalam container (dini hari 15 Desember 2026) menunjukkan satu panggilan ringkasan
   v1.0.0 hanya 17 ms. Namun 10 panggilan paralel di 10 thread butuh 13,6 detik, sedangkan
   10 panggilan di 10 proses hanya 0,13 detik. Modul `sqlite3` melepas lalu mengambil ulang GIL
   untuk setiap baris yang dibaca. Dengan 10 thread, setiap baris memicu perpindahan thread
   (context switch), sehingga 5000 baris x 10 request menghabiskan waktu CPU sangat besar
   (3,8 detik CPU per request).
2. **v1.1.0 memindahkan perhitungan ke SQLite** (kode C, tanpa GIL), sehingga Python hanya
   menerima 3 baris. Waktu CPU per request turun dari 3,8 detik ke 13,6 ms.
3. **CPU rata-rata v1.1.0 lebih tinggi (290%)** karena pekerjaan yang sama selesai dalam 0,94
   detik dan query SQLite berjalan paralel di beberapa core. Untuk efisiensi, ukuran yang adil
   adalah CPU per request, bukan persentase rata-rata.
4. **Variasi antarsesi:** uji eksplorasi beberapa jam sebelumnya (dini hari 15 Desember, image
   dibangun lokal) mendapat P95 v1.0.0 sebesar 13,6 detik dan v1.1.0 sebesar 28 ms. Angka resmi di sini lebih besar untuk kedua versi karena beban
   lain di laptop berbeda. Kesimpulannya tetap sama: selisihnya lebih dari dua orde besaran.
5. **Batasan:** klien dan server berjalan di laptop yang sama, sehingga CPU klien ikut bersaing.
   Uji juga hanya satu kali per versi dan memakai satu jenis request.

## Biaya dan sumber daya

| Hal | Nilai |
|---|---|
| Waktu build image (job GitHub Actions) | 53 detik (v1.0.0), 71 detik (v1.1.0) |
| Waktu deploy ke staging (job runner self-hosted) | 31 detik (v1.0.0), 51 detik (v1.1.0) |
| Ukuran image | Sekitar 204 MB (203,6 MB, sama untuk kedua versi; perbaikan tidak mengubah image) |
| Penyimpanan data | Database 5000 order = 580 KB; satu file backup juga 580 KB |
| GitHub Actions | 15 run sampai seluruh drill selesai: 18 menit tertagih di runner GitHub (saat itu repo masih private, kuota gratis 2.000 menit per bulan; sejak repo publik, runner GitHub gratis tanpa batas menit); 3,2 menit di runner self-hosted (gratis) |
| Biaya tunai aktual | **Rp0.** Tidak ada sewa server: semua environment berjalan di laptop kelompok, dan repo, Actions, serta GHCR masih dalam kuota gratis GitHub. |

Kebutuhan perangkat: laptop dengan Docker Desktop. Tiap container aplikasi memakai di bawah
100 MiB RAM, sehingga tiga environment (staging, production demo, drill) muat di laptop dengan
RAM 8 GB ke atas.

## Cara mengulang

```powershell
python scripts/ops.py deploy drill --image <image-v1.0.0@sha256:...>
python scripts/ops.py seed drill --orders 5000
python scripts/loadtest.py run --base-url http://127.0.0.1:8082 --scenario summary --requests 200 --concurrency 10 --warmup 10 --container laundry-drill-app-1 --label "v1.0.0 (baseline)" --out results/kinerja/v1.0.0-summary.json
python scripts/ops.py deploy drill --image <image-v1.1.0@sha256:...>
python scripts/ops.py seed drill --orders 5000
python scripts/loadtest.py run --base-url http://127.0.0.1:8082 --scenario summary --requests 200 --concurrency 10 --warmup 10 --container laundry-drill-app-1 --label "v1.1.0 (GROUP BY)" --out results/kinerja/v1.1.0-summary.json
python scripts/loadtest.py compare results/kinerja/v1.0.0-summary.json results/kinerja/v1.1.0-summary.json
```
