# Status: yang sudah diuji dan yang masih rencana

Dokumen tugas meminta artefak yang belum diuji diberi label **rencana**, dan setiap klaim
deployment, rollback, atau restore punya bukti sebelum dan sesudah.

## Sudah diuji secara lokal (15 Desember 2026, laptop Judika, Docker Desktop)

Uji ini memakai image yang dibangun lokal, bukan image dari pipeline, sehingga belum dihitung
sebagai bukti penilaian. Tujuannya memastikan skrip bekerja sebelum pipeline dipasang.

| Hal | Hasil uji lokal |
|---|---|
| Tes otomatis (`pytest`) | 57 tes lolos; `ruff check` dan `ruff format --check` bersih |
| Build image | Sekitar 25 detik, ukuran sekitar 204 MB, user non-root `app` |
| Deploy staging + smoke test | Lolos, siap dalam sekitar 1 detik |
| Promote ke production | Image ID sama di staging dan production; port dan volume terpisah |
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

## Rencana (belum diuji)

- Repositori GitHub, workflow CI/Release/Promote/Rollback, push ke GHCR, scan Trivy, dan SBOM.
- Runner self-hosted di laptop dan deploy otomatis dari pipeline.
- Rilis resmi v1.0.0 dan v1.1.0 (filter status + ringkasan `GROUP BY` dan index).
- Empat drill dengan image dari pipeline, beserta bukti dan postmortem.
- Eksperimen kinerja resmi dan laporan biaya.
- Runbook rilis, rollback, backup/restore, troubleshooting; laporan maksimal 6 halaman; rekaman cadangan.
