# Status: yang sudah diuji dan yang masih rencana

Dokumen tugas meminta artefak yang belum diuji diberi label **rencana**, dan setiap klaim
deployment, rollback, atau restore punya bukti sebelum dan sesudah.

## Status terbaru (22 Desember 2026)

- Rilis resmi v1.1.0 sudah berjalan. PR #1 di-merge, tag `v1.1.0` menunjuk commit `8a653f7`,
  Release run [49475833082](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49475833082)
  dan Promote run [49476194688](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49476194688).
  Catatan bukti dan digest ada pada PR #2.
- Bukti benchmark, empat drill, runbook, dan draf laporan tersedia pada
  [PR #2](https://github.com/JudikaM/laundry-sdi-kelompok3/pull/2), tetapi PR belum di-merge,
  belum memiliki review, dan GitHub menandainya memiliki konflik (`mergeable_state: dirty`).
  Check run yang tersedia untuk PR tersebut lulus; konflik tetap perlu diselesaikan sebelum
  perubahan dapat masuk ke `main`.
- Perbaikan quality gates CI ada pada
  [PR #4](https://github.com/JudikaM/laundry-sdi-kelompok3/pull/4). Check run lint, tes, dan
  validasi build Docker lulus, tetapi PR masih terbuka dan berkonflik.
- PR #7 untuk tes batas maksimum 50 kg sudah di-merge; PR tersebut dibuat oleh akun Paulusfiral.
- Validasi lokal pada branch `paulus/tes-batas-50kg`: `ruff check .` dan `ruff format --check .`
  lulus; `pytest -q` menghasilkan 70 tes lulus dengan plugin pytest global dinonaktifkan.
  Validasi ini memakai Python 3.12, bukan Python 3.13 yang menjadi target proyek.

## Pipeline rilis v1.0.0 (sudah berjalan, 15 Desember 2026)

Repositori publik: https://github.com/JudikaM/laundry-sdi-kelompok3

| Tahap | Bukti |
|---|---|
| CI pada push (ruff + 57 tes) | [run 49415900410](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49415900410) |
| Release dari tag `v1.0.0` (commit `bbd0e4a`) | [run 49416943964](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49416943964): gerbang tes 11 s, build + push 53 s, deploy staging 31 s |
| Image di GHCR | `ghcr.io/judikam/laundry-sdi-kelompok3@sha256:e338d22bcd3dbe7d6737938c9146dac80c564381a089f2bfe747f1aa237232b1`, tag `1.0.0` dan `sha-bbd0e4a`, ukuran sekitar 204 MB |
| Scan Trivy | Dependensi aplikasi: 0 temuan. Base image Debian: 145 (MEDIUM 89, HIGH 56, CRITICAL 0). Interpreter Python base image: 7 (MEDIUM 2, HIGH 5, CRITICAL 0). |
| SBOM | CycloneDX 1.6, 124 komponen (artefak `release-evidence-1.0.0-bbd0e4a`) |
| Deploy staging (runner self-hosted `JUDIKA-laundry`) | Smoke test lolos, siap 1,05 s, downtime Recreate 1300 ms |
| Promote ke production demo (ketik `PROMOTE`) | [run 49417327105](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49417327105): digest yang sama dengan staging, smoke test lolos |

Uji coba pipeline sebelum tag: [run 49416337834](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49416337834)
(workflow_dispatch dari `main`, image `sha-ced95ce`).

## Skrip operasional (diuji lokal, 15 Desember 2026)

Uji ini memakai image yang dibangun lokal dan project Compose terpisah (`laundryverify-*`) yang
sudah dihapus. Tujuannya memastikan skrip bekerja; bukti penilaian tetap harus diambil ulang
dengan image dari pipeline.

| Hal | Hasil uji lokal |
|---|---|
| Rollback versi (1.0.1 ke 1.0.0) | Lolos; downtime Recreate terukur sekitar 1,2 sampai 1,3 detik |
| Rilis konfigurasi buruk (`FAULT_MODE=order_503`) | Smoke test gagal, lalu rollback otomatis ke konfigurasi baik |
| Fault di production | Ditolak oleh skrip dan oleh aplikasi |
| Drill alert | 40 request 503 memicu `HIGH_ERROR_RATE` FIRING; log memuat request ID dan event alert; setelah rollback dan 30 request pemulihan status kembali OK |
| Data tetap ada | Record tetap ada setelah container dibuat ulang tanpa menghapus volume |
| Pemulihan data (env drill) | Record yang dihapus kembali setelah restore (sekitar 2,8 detik) |

### Temuan awal kinerja (bahan v1.1.0)

Dengan 5000 order, `GET /api/summary` v1.0.0 hanya butuh sekitar 17 ms jika dipanggil sendiri,
tetapi P95-nya sekitar 13,6 detik saat 10 request berjalan paralel. Uji di dalam container
menunjukkan penyebabnya: v1.0.0 membaca semua baris ke Python, dan modul `sqlite3` melepas lalu
mengambil ulang GIL untuk setiap baris. Dengan 10 thread, setiap baris memicu perpindahan thread.

| Kueri (10 thread paralel, 5000 order) | 10 thread |
|---|---|
| Ambil semua baris + join (v1.0.0) | 13,6 detik |
| Ambil semua baris tanpa join | 5,4 detik |
| `GROUP BY status` (rencana v1.1.0) | 0,01 detik |
| v1.0.0 dengan 10 proses (bukan thread) | 0,13 detik |

Eksperimen resmi v1.0.0 vs v1.1.0 dengan image pipeline sudah dijalankan; ringkasan hasilnya
tercatat pada PR #2 dan detailnya ada di `docs/eksperimen-kinerja.md` pada PR tersebut.

## Yang masih perlu dilakukan

- Selesaikan konflik dan minta review manusia untuk PR #2 dan PR #4; jangan menyetujui atau
  menggabungkan PR tanpa membaca perubahan dan memastikan CI terkini lulus.
- Draf laporan dan dua screenshot dashboard tersedia di `docs/laporan/`; naskah rekaman 5-7 menit
  ada di `docs/runbook/recording-script.md`. Pemetaan laporan memakai area SDI umum karena daftar CPMK
  resmi tidak tersedia. Anggota perlu merekam demo dari environment kelompok dan menautkan file
  rekamannya. Bukti
  rekaman dan hasil dari environment kelompok harus dibuat anggota, bukan direka dari dokumentasi.
