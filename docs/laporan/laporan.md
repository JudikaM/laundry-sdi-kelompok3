# Laporan Final Project Software Deployment and Implementation

**Pencatatan Laundry: Rilis, Pemantauan, dan Pemulihan yang Dapat Diulang**

Kelompok 3: Judika Marpaung (2314000021), Paulus Firal Ohoiwutun (2314000004)
Repositori: https://github.com/JudikaM/laundry-sdi-kelompok3 (publik)
Tag rilis: `v1.0.0` (commit `bbd0e4a`), `v1.1.0` (commit `8a653f7`) · Commit final: `8a653f7`

> Ringkasan ini memakai bukti di repositori (folder `results/` dan tautan workflow). Kode dan
> bunyi CPMK perlu dicocokkan dengan RPS resmi sebelum laporan dikumpulkan; panduan lokal yang
> tersedia tidak memuat daftar CPMK.

---

## 1. Ringkasan dan pemetaan RPS

Kelompok 3 membangun aplikasi web Pencatatan Laundry dengan dua entitas (`layanan` dari seed dan
`orders`) dan tiga layar: Buat Order, Daftar Order, dan Ringkasan. Status order hanya boleh maju
satu langkah (`diterima -> diproses -> selesai`); pelanggaran ditolak dengan HTTP 409, dan input
tidak valid ditolak dengan HTTP 422. Fitur bisnis sengaja dibuat kecil. Fokus proyek adalah
membuktikan bahwa aplikasi dapat dibangun, dirilis, dipantau, dan dipulihkan secara otomatis dan
berulang: pipeline GitHub Actions, image container dengan digest yang dipromosikan dari staging
ke production demo, observability, empat drill gangguan, dan eksperimen kinerja.

| Area capaian yang ditunjukkan | Bukti di proyek |
|---|---|
| Otomasi CI/CD | Workflow CI, Release, Promote, Rollback di `.github/workflows/`; run Release v1.0.0 dan v1.1.0 |
| Container dan environment | `Dockerfile` non-root, `compose.yaml`, tiga environment terpisah |
| Monitoring dan observability | `/health`, `/ready`, `/version`, `/metrics`, dashboard, log JSON + span |
| Keandalan dan pemulihan | Rollback image + konfigurasi, backup/restore, empat drill, postmortem |
| Evaluasi kinerja dan biaya | Eksperimen v1.0.0 vs v1.1.0 dan perhitungan biaya |

## 2. Arsitektur dan keputusan desain

Kode ada di GitHub. Workflow Release membangun image sekali di runner GitHub, mempublikasikannya
ke GitHub Container Registry (GHCR), lalu job deploy berjalan di **runner self-hosted** di laptop
kelompok. Job itu memperbarui container lewat `scripts/ops.py`. Ada tiga environment di laptop
yang sama, masing-masing dengan project Compose, port, volume data, dan secret sendiri: staging
(port 8081), production demo (8080), dan drill sebagai salinan uji (8082). Diagram lengkap ada di
`docs/arsitektur.md`.

| Keputusan | Alasan |
|---|---|
| FastAPI + HTML server-side + SQLite dalam satu service | Diizinkan dokumen tugas; satu backend ringan dengan satu penyimpanan persisten |
| Image dibangun sekali, dipromosikan berdasarkan digest | Production menjalankan artefak yang sama persis dengan yang lolos staging, tanpa build ulang |
| Runner self-hosted | Environment berada di laptop yang tidak bisa dijangkau runner cloud |
| Repositori publik dengan persetujuan wajib untuk workflow PR dari kontributor luar | Runner self-hosted bisa dipakai pull request dari fork untuk menjalankan kode di laptop; workflow semacam itu baru jalan setelah disetujui pemilik |
| Strategi Recreate | Paling sederhana untuk satu container dengan SQLite; downtime diukur otomatis, tanpa klaim zero downtime |
| Konfigurasi dan secret di `~/.laundry-deploy`, salinan per deploy | Secret tidak masuk git; rollback bisa mengembalikan image **dan** konfigurasi yang diketahui baik |
| Uvicorn satu worker | Metrik disimpan di memori proses; SQLite paling aman dengan satu proses penulis |
| Perubahan skema hanya menambah | Image lama tetap bisa memakai database yang sama setelah rollback (dijaga oleh tes) |

**Keamanan.** Container berjalan sebagai user non-root (uid 10001) dengan `cap_drop: ALL` dan
`no-new-privileges`; port hanya di-bind ke `127.0.0.1`; `/metrics` dan `/dashboard` butuh token
yang berbeda per environment; `.env.example` hanya berisi placeholder. Setiap rilis menghasilkan
scan Trivy dan SBOM CycloneDX. Untuk v1.0.0: dependensi aplikasi 0 temuan, paket OS base image
Debian 145 temuan (MEDIUM 89, HIGH 56), interpreter Python base image 7 temuan (MEDIUM 2,
HIGH 5), dan tidak ada CRITICAL. SBOM berisi 124 komponen.

## 3. Pipeline rilis dan bukti pengujian

Alur yang berjalan:

1. Push atau pull request menjalankan workflow CI: `ruff` (pemeriksaan kode) dan `pytest`.
2. Tag `vX.Y.Z` menjalankan workflow Release. Tes dijalankan lagi sebagai gerbang; bila gagal,
   build dan deploy dilewati.
3. Image dibangun dan dipublikasikan ke GHCR dengan tag versi dan `sha-<commit>`; digest dicatat
   di `release-manifest.json` bersama hasil scan dan SBOM.
4. Job di runner self-hosted men-deploy `image@digest` ke staging, menunggu `/ready`, lalu
   menjalankan smoke test: `/version` harus cocok dengan versi, commit, dan image, lalu satu
   transaksi (buat order, baca, ubah status). Bila gagal, rollback otomatis dijalankan.
5. Persetujuan rilis dilakukan dengan menjalankan workflow Promote dan mengetik `PROMOTE`. Image
   dengan digest yang sama di-deploy ke production demo, diuji, dan di-rollback bila gagal.

**Tes.** v1.0.0 memiliki 57 tes otomatis (v1.1.0: 67). Tes mencakup transaksi sukses, input tidak
valid (berat 0/negatif/lebih dari 50 kg, nama kosong, layanan tidak ada, harga dikirim klien),
aturan bisnis perubahan status, metrik yang memisahkan 4xx dari 5xx, aturan alert,
backup-restore, dan logika pemilihan rollback.

| Klaim | Sebelum | Sesudah | Bukti |
|---|---|---|---|
| Rilis v1.0.0 | Belum ada | Staging dan production menjalankan v1.0.0, commit `bbd0e4a`, digest `sha256:e338d22b...` yang sama | Release run 49416943964 (tes 11 s, build 53 s, deploy 31 s); Promote run 49417327105 |
| Rilis v1.1.0 | v1.0.0; order #13 dibuat sebelum rilis | Staging dan production menjalankan v1.1.0, commit `8a653f7`, digest `sha256:5280aea7...` yang sama; order #13 tetap ada; filter status bekerja | Release run 49475833082 (tes 18 s, build 66 s, deploy 47 s); Promote run 49476194688 |
| Rollback | Staging v1.1.0 + fault | Staging v1.0.0, digest `e338d22b...` | Rollback run 49442951294 |
| Restore | Order #4901 hilang (404) | Order #4901 kembali | `results/drill/drill3-pemulihan-data.json` |

Downtime Recreate yang terukur di staging berkisar 1.300 sampai 2.882 ms per penggantian container.

## 4. Observability, drill, dan postmortem

**Observability.** Setiap request menghasilkan satu log JSON berisi waktu, service, `request_id`,
route, status, durasi, dan span. Request ID dikembalikan di header `X-Request-ID` dan tampil di
footer halaman. Span mencatat tahap request dan setiap operasi database dengan `span_id` dan
`parent_id`; ini tracing di dalam satu aplikasi, bukan distributed tracing. Metrik dihitung dari
sliding window 300 detik:

- **Request valid** = request bisnis selain 4xx. Kesalahan input (4xx) dipisah dari gangguan
  layanan dan tidak masuk denominator.
- **Success rate** = (valid - 5xx) / valid; **error rate** = 5xx / valid.
- **P95** memakai nearest-rank: elemen ke-`ceil(0,95 x n)` dari durasi request valid yang diurutkan.
- **Alert** `HIGH_ERROR_RATE` (error rate > 5%) dan `HIGH_LATENCY_P95` (P95 > 500 ms) hanya
  dinilai bila ada minimal 10 request valid. Selain itu ada status `INSUFFICIENT_DATA` (kurang
  dari 10 request) dan `STALE` (tidak ada request bisnis selama 120 detik).

**Empat drill** (detail di `docs/drill.md`):

| Drill | Tindakan | Hasil |
|---|---|---|
| Pipeline gagal | Branch `uji/pipeline-gagal` berisi tes yang sengaja salah | CI dan Release berhenti di gerbang tes; build dan deploy dilewati; production tetap `bbd0e4a` |
| Gangguan setelah rilis | Konfigurasi `FAULT_MODE=order_503` (simulasi) dirilis ke staging | Alert menyala 8,7 detik setelah injeksi; rollback lewat workflow; pulih sekitar 75 detik |
| Pemulihan data | Backup, hapus order #4901 di salinan uji, restore | Order kembali utuh; restore 4,46 detik |
| Data tetap ada | Buat order #73, container staging dibuat ulang tanpa menghapus volume | Order tetap terbaca |

**Postmortem drill gangguan.** Pukul 01:59:18 UTC, rilis kandidat v1.1.0 di staging membawa
konfigurasi yang membuat semua `POST /api/orders` dijawab 503. Smoke test langsung gagal, dan
rollback otomatis sengaja dimatikan untuk drill. Alert `HIGH_ERROR_RATE` menyala pada 01:59:26
(42 request valid, error rate 97,6%). Log error menunjukkan 41 request 503 pada route
`/api/orders` dengan `fault_mode=order_503`, dan `/version` mengonfirmasi bahwa penyebabnya
konfigurasi rilis terakhir. Workflow Rollback (01:59:30 sampai 02:00:21) mengembalikan image
v1.0.0 beserta salinan konfigurasi yang baik, dengan downtime 2.041 ms dan smoke test lolos.
Tiga puluh transaksi pemulihan sukses, dan status metrik kembali OK pada 02:00:33. Pelajaran yang
dicatat: metrik di memori hilang saat container diganti, sehingga bukti harus diambil sebelum
rollback; belum ada notifikasi alert aktif; dan waktu dari diagnosis ke tindakan pada drill lebih
cepat daripada operasi nyata karena dijalankan dengan skrip.

Dashboard staging saat drill diulang pada 15 Desember 2026 pukul 12.30 WIB dengan kandidat
v1.1.0 (commit `2495fde`). Sebelum gangguan statusnya OK (42 request valid, 0 error).

![Gambar 1. Saat gangguan: HIGH_ERROR_RATE menyala, 41 dari 42 request valid gagal (error rate 97,6%), dengan label fault simulasi.](img/dashboard-alert.png)

![Gambar 2. Setelah rollback dan 30 transaksi pemulihan: semua aturan alert kembali OK, success rate 100%.](img/dashboard-pulih.png)

## 5. Eksperimen kinerja dan biaya

Perbaikan yang diuji adalah endpoint ringkasan. v1.0.0 membaca semua order ke Python lalu
menghitung per status; v1.1.0 menghitung di database dengan `GROUP BY` dan index `(status, id)`.
Kedua image dibangun pipeline dan dijalankan berurutan di environment drill dengan kondisi yang
sama: 5000 order sintetis yang sama (reset + seed 42), `GET /api/summary`, 200 request,
concurrency 10, 10 request pemanasan, di laptop yang sama. CPU dihitung dari cgroup container
(waktu CPU sebelum dan sesudah uji), karena `docker stats` hanya sempat memberi satu sampel pada
uji yang selesai dalam kurang dari satu detik.

| Metrik | v1.0.0 (`bbd0e4a`) | v1.1.0 (`e1a42e2`) |
|---|---|---|
| Error rate | 0% | 0% |
| Throughput | 0,48 req/s | 213,18 req/s |
| P50 / P95 | 21.267 / 23.267 ms | 45 / 64 ms |
| CPU per request | 3.798,9 ms | 13,6 ms |
| RAM maksimum | 96,0 MiB | 59,2 MiB |

**Analisis.** Query v1.0.0 sendiri cepat: satu panggilan hanya 17 ms. Yang mahal adalah
memindahkan 5000 baris ke Python di bawah beban paralel. Modul `sqlite3` melepas dan mengambil
ulang GIL untuk setiap baris, sehingga dengan 10 thread setiap baris memicu perpindahan thread.
Uji di dalam container menguatkan dugaan ini: 10 panggilan paralel di 10 thread butuh 13,6 detik,
sedangkan di 10 proses hanya 0,13 detik. v1.1.0 memindahkan perhitungan ke SQLite, sehingga
Python hanya menerima tiga baris. Angka absolut bervariasi antarsesi; uji eksplorasi beberapa jam
sebelumnya mendapat P95 13,6 detik untuk v1.0.0 dan 28 ms untuk v1.1.0. Kesimpulannya tetap: lebih
dari dua orde besaran lebih baik. Batasannya, klien dan server berada di mesin yang sama dan
setiap versi hanya diuji sekali.

**Biaya dan sumber daya.** Biaya tunai aktual **Rp0**: tidak ada sewa server, karena semua
environment berjalan di laptop kelompok (AMD Ryzen 7 5800HS 8 core/16 thread, RAM 15,4 GB,
Windows 11, Docker Desktop). Repositori, GitHub Actions, dan GHCR masih dalam kuota gratis:
sampai drill selesai terpakai 18 menit runner GitHub dari 2.000 menit per bulan, sedangkan job
deploy di runner self-hosted tidak memakai kuota. Waktu build 53 detik (v1.0.0) dan 71 detik
(v1.1.0); ukuran image sekitar 204 MB; database 5000 order 580 KB, dan satu file backup juga
580 KB. Setiap container memakai kurang dari 100 MiB RAM, jadi tiga environment muat di laptop
dengan RAM 8 GB ke atas.

## 6. Kontribusi dan penggunaan AI

| Anggota | Kontribusi | Bukti |
|---|---|---|
| Judika Marpaung | Aplikasi v1.0.0 dan tes; Dockerfile dan Compose; skrip operasional; workflow CI/Release/Promote/Rollback; pemasangan runner self-hosted; rilis dan promosi v1.0.0; persiapan v1.1.0; eksperimen kinerja dan empat drill; runbook; draf laporan | 19 commit; PR #1 (v1.1.0) dan PR #2 (bukti); tag `v1.0.0`; run Release 49416943964, Promote 49417327105, Rollback 49442951294 |
| Paulus Firal Ohoiwutun | Audit kelengkapan README; panduan pipeline/runner dan backup/restore/benchmark; tes batas berat order hingga 50 kg; pembaruan status kesiapan proyek | Commit `1075edc`, PR #7 (tes 50 kg, merged), branch `paulus/status-rapikan` (`docs/status.md`); lihat riwayat commit GitHub |

**Penggunaan AI.** Kelompok memakai Claude Code untuk membantu membuat kerangka aplikasi, tes,
container, skrip operasional, workflow, dokumen, serta menjalankan pengujian, drill, dan
eksperimen, serta GitHub Copilot di VS Code untuk mengaudit kelengkapan README. Rinciannya per
tanggal ada di `docs/AI_USAGE.md`. Anggota tetap bertanggung jawab menjelaskan, menguji ulang,
dan mengubah hasilnya.

---

## Lampiran (tidak dihitung dalam 6 halaman)

- A. Link: Release v1.0.0 (run 49416943964), Promote (run 49417327105), kandidat v1.1.0 (run
  49441307144), drill pipeline gagal (run 49441369416 dan 49441377103), Rollback (run 49442951294),
  PR #1 dan PR #2.
- B. Runbook: `docs/runbook/` (rilis, rollback, backup/restore, troubleshooting, skrip demo).
- C. Data mentah: `results/kinerja/`, `results/drill/`, `results/riwayat/`.
- D. Screenshot pendukung yang sudah tersedia: `docs/laporan/img/dashboard-alert.png` dan
  `docs/laporan/img/dashboard-pulih.png` (dashboard saat gangguan dan setelah pulih).
- E. Naskah rekaman 5-7 menit: `docs/runbook/recording-script.md`. File video **belum tersedia**;
  anggota perlu merekam dari environment kelompok dan menautkan artefaknya sebelum pengumpulan.
