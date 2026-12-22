# Status: yang sudah diuji dan yang masih rencana

Dokumen tugas meminta artefak yang belum diuji diberi label **rencana**, dan setiap klaim
deployment, rollback, atau restore punya bukti sebelum dan sesudah.

## Status terbaru (22 Desember 2026)

- Rilis resmi v1.1.0 berjalan di staging dan production demo sejak 15 Desember 2026: PR #1
  di-merge, tag `v1.1.0` (commit `8a653f7`),
  [Release run 49475833082](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49475833082),
  [Promote run 49476194688](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49476194688).
  Keduanya menjalankan digest
  `sha256:5280aea7a2d2e6c69d275eddee6dd00a31b1152d7631682d8a7c8d08ff827e39`; order #13 yang dibuat
  sebelum rilis tetap ada.
- PR #2 (bukti, runbook, laporan), PR #4 (penguatan CI), dan PR #7 (tes batas 50 kg) sudah di-merge.
  Kode aplikasi di `main` tidak berubah sejak tag `v1.1.0`; tambahannya berupa tes, CI,
  bukti pengujian, dan dokumen.
- Tes di `main`: 70 lulus.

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

## Kandidat v1.1.0 (PR #1, sebelum rilis resmi)

[PR #1](https://github.com/JudikaM/laundry-sdi-kelompok3/pull/1) berisi filter status, ringkasan
`GROUP BY`, dan index `(status, id)`; CI lulus. Kandidatnya dibangun pipeline dari branch
`fitur/v1.1.0` ([run 49441307144](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49441307144):
tes 16 s, build 71 s, deploy staging 51 s), menjadi image
`sha256:2d2788a28f25c33c030dfb63db4c43c3b3e18c009d9d14f1cf61c05ceed3b32a` (commit `e1a42e2`).
Image ini dipakai untuk eksperimen kinerja dan drill gangguan. Setelah drill, staging
dikembalikan ke v1.0.0. Rilis resmi v1.1.0 dilakukan sesudahnya (lihat status terbaru di atas).

## Eksperimen kinerja resmi (15 Desember 2026)

Detail: [eksperimen-kinerja.md](eksperimen-kinerja.md). Kondisi sama untuk kedua versi:
5000 order, 200 request, concurrency 10, mesin yang sama.

| Metrik | v1.0.0 | v1.1.0 |
|---|---|---|
| P95 | 23.267 ms | 64 ms |
| Throughput | 0,48 req/s | 213 req/s |
| CPU per request | 3.799 ms | 13,6 ms |
| RAM maksimum | 96 MiB | 59 MiB |

Biaya tunai aktual Rp0 (laptop kelompok + kuota gratis GitHub).

## Empat drill (15 Desember 2026, image dari pipeline)

Detail dan bukti: [drill.md](drill.md); postmortem: [postmortem-drill-gangguan.md](postmortem-drill-gangguan.md).

| Drill | Hasil |
|---|---|
| Pipeline gagal | Release dari branch `uji/pipeline-gagal` berhenti di gerbang tes, build dan deploy dilewati, production tetap `bbd0e4a` |
| Gangguan setelah rilis | Alert menyala 8,7 detik setelah injeksi; rollback lewat workflow ke v1.0.0 (image + konfigurasi); pulih sekitar 75 detik setelah injeksi |
| Pemulihan data | Order yang dihapus di salinan uji kembali setelah restore 4,46 detik |
| Data tetap ada | Order tetap ada setelah container staging dibuat ulang tanpa menghapus volume |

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
| `GROUP BY status` (dipakai v1.1.0) | 0,01 detik |
| v1.0.0 dengan 10 proses (bukan thread) | 0,13 detik |

Temuan ini kemudian diuji ulang secara resmi dengan image dari pipeline (lihat bagian
eksperimen di atas).

## Dokumen operasional

- Runbook rilis, rollback, backup/restore, troubleshooting, dan skrip demo: [runbook/](runbook/README.md).
  Prosedurnya memakai perintah yang sudah dijalankan di drill dan rilis v1.0.0.
- Laporan: [laporan/laporan.md](laporan/laporan.md), dengan dua screenshot dashboard di `laporan/img/`.
- Naskah rekaman cadangan 5-7 menit: [runbook/recording-script.md](runbook/recording-script.md).
- Paulus (`Paulusfiral`) sudah menjadi collaborator repositori. Repositori publik, jadi dosen bisa
  membacanya tanpa undangan.

## Rencana (belum ada buktinya di repositori)

- Rekaman cadangan 5-7 menit. Rekaman diambil anggota dari environment kelompok.
