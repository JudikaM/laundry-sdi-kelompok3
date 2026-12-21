# Catatan Penggunaan AI

Dokumen tugas mengizinkan penggunaan AI dengan catatan penggunaan. Anggota tetap bertanggung
jawab menjelaskan, menguji, dan mengubah hasilnya. Catatan ini diperbarui setiap kali AI dipakai.

| Tanggal | Alat | Bagian yang dibantu | Diperiksa oleh |
|---|---|---|---|
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Kerangka v1.0.0: kode aplikasi, tes, Dockerfile, Compose, `scripts/ops.py`, smoke test, skrip benchmark, workflow GitHub Actions, README, dan dokumen arsitektur. Uji lokal deploy, promote, rollback, drill fault, drill data, dan benchmark awal. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Copilot SDK in VS Code | Audit kelengkapan README; panduan awal pipeline/runner GitHub dan instruksi backup, restore, serta benchmark. | _belum diperiksa anggota_ |
| 2026-12-15 | OpenAI Codex | Menambahkan tes batas berat order 0,1 kg dan 49,9 kg sesuai panduan tugas Paulus. | _belum diperiksa Paulus_ |
| 2026-12-22 | Copilot SDK in VS Code | Menambahkan tes regresi untuk order tepat 50,0 kg sebagai batas maksimum inklusif. | _perlu diperiksa Paulus_ |
| 2026-12-22 | Copilot SDK in VS Code | Memeriksa status PR dan hasil validasi, serta memperbarui ringkasan status proyek. | _perlu diperiksa Paulus_ |

## Yang tetap dikerjakan dan dipahami anggota

- Membaca dan bisa menjelaskan setiap file, terutama alur rilis (`release.yml`, `promote.yml`,
  `scripts/ops.py`) dan aturan bisnis (`app/domain.py`).
- Menjalankan sendiri tes, deploy, rollback, backup/restore, dan drill di environment kelompok.
- Bukti (screenshot, log, hasil JSON) diambil dari environment kelompok, bukan dibuat AI.
- Perubahan kecil saat demo dilakukan sendiri tanpa AI.
