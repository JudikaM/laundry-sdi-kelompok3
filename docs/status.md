# Status: yang sudah diuji dan yang masih rencana

Dokumen tugas meminta artefak yang belum diuji diberi label **rencana**, dan setiap klaim
deployment, rollback, atau restore punya bukti sebelum dan sesudah.

## Pipeline rilis v1.0.0 (sudah berjalan, 15 Desember 2026)

Repositori private: https://github.com/JudikaM/laundry-sdi-kelompok3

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

Eksperimen resmi (baseline v1.0.0 vs v1.1.0 dari image pipeline) belum dijalankan.

## v1.1.0 (disiapkan di pull request, belum dirilis)

Branch `fitur/v1.1.0` berisi filter status, ringkasan `GROUP BY`, dan index `(status, id)`
(lihat [CHANGELOG.md](../CHANGELOG.md)). Rilisnya dilakukan saat demo: merge PR, tag `v1.1.0`,
lalu promote, sesuai urutan demo di dokumen tugas.

Uji lokal endpoint ringkasan dengan kondisi yang sama (5000 order, 200 request, concurrency 10).
Image dibangun lokal, jadi belum dihitung sebagai eksperimen resmi:

| Metrik | v1.0.0 (lokal) | v1.1.0 (lokal) |
|---|---|---|
| P95 | 13.589 ms | 28 ms |
| Throughput | 0,75 req/s | 455 req/s |
| CPU per request | belum diukur dengan metode cgroup | 4,9 ms |

Skrip benchmark sekarang mengukur CPU dari cgroup container (waktu CPU sebelum dan sesudah uji),
karena `docker stats` hanya sempat mengambil satu sampel pada uji v1.1.0 yang selesai dalam
0,4 detik dan angkanya menyesatkan (11%, padahal 223%).

## Rencana (belum diuji)

- Rilis v1.1.0 lewat pipeline saat demo (PR sudah disiapkan).
- Empat drill dengan image dari pipeline, beserta bukti dan postmortem.
- Eksperimen kinerja resmi dan laporan biaya.
- Runbook rilis, rollback, backup/restore, troubleshooting; laporan maksimal 6 halaman; rekaman cadangan.
- Akses dosen ke repositori private (undang sebagai collaborator).
