# Catatan Penggunaan AI

Dokumen tugas mengizinkan penggunaan AI dengan catatan penggunaan. Anggota tetap bertanggung
jawab menjelaskan, menguji, dan mengubah hasilnya. Catatan ini diperbarui setiap kali AI dipakai.

| Tanggal | Alat | Bagian yang dibantu | Diperiksa oleh |
|---|---|---|---|
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Kerangka v1.0.0: kode aplikasi, tes, Dockerfile, Compose, `scripts/ops.py`, smoke test, skrip benchmark, workflow GitHub Actions, README, dan dokumen arsitektur. Uji lokal deploy, promote, rollback, drill fault, drill data, dan benchmark awal. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Pembuatan repo GitHub, pemasangan runner self-hosted, pembaruan versi GitHub Actions, rilis dan promote v1.0.0. Persiapan v1.1.0 (PR #1): filter status, ringkasan `GROUP BY`, index, tes, CHANGELOG. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Eksperimen kinerja resmi, empat drill dan pengumpulan buktinya, postmortem drill gangguan, pengukuran CPU benchmark dari cgroup, serta dokumen `eksperimen-kinerja.md`, `drill.md`, dan `status.md`. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Runbook (rilis, rollback, backup/restore, troubleshooting), skrip demo, dan kerangka laporan. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Claude Code (model Claude Opus 5.5) | Draf laporan `docs/laporan/laporan.md` dari bukti di repositori. Bagian bertanda [ISI] (CPMK, NIM, kontribusi, hasil v1.1.0, screenshot) diisi anggota. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | Copilot SDK in VS Code | Audit kelengkapan README; panduan awal pipeline/runner GitHub dan instruksi backup, restore, serta benchmark. | _belum diperiksa anggota_ |
| 2026-12-15 | Claude Code (model Claude Opus 5.5) dengan skill Impeccable v4.13.16 (pbakaus/impeccable, Apache-2.0) dan UI UX Pro Max (nextlevelbuilder/ui-ux-pro-max-skill, MIT) | Polish tampilan v1.1.0 (PR #1): kartu order di HP, label aksi, error per kolom, sebaran ringkasan, waktu WIB di dashboard, fokus keyboard, target sentuh, reduced motion. Rekomendasi skill yang tidak cocok (font gaming, palet oranye, animasi scroll) tidak dipakai. Skill disimpan lokal di `.claude/skills/`, tidak di-commit. | _isi nama anggota yang memeriksa_ |
| 2026-12-15 | OpenAI Codex | Menambahkan tes batas berat order 0,1 kg dan 49,9 kg sesuai panduan tugas Paulus. | _belum diperiksa Paulus_ |
| 2026-12-22 | Copilot SDK in VS Code | Memperbarui workflow CI: job lint/format dan tes paralel, validasi build Docker tanpa publish, pemicu manual, dan concurrency; memperjelas dokumentasi CI di README. | _perlu diperiksa Paulus_ |
| 2026-12-22 | Copilot SDK in VS Code | Menambahkan tes regresi untuk order tepat 50,0 kg sebagai batas maksimum inklusif. | _perlu diperiksa Paulus_ |
| 2026-12-22 | Copilot SDK in VS Code | Memeriksa status PR dan hasil validasi, serta memperbarui ringkasan status proyek. | _perlu diperiksa Paulus_ |
| 2026-12-22 | Claude Code (model Claude Opus 5.5) | Penyelesaian konflik PR #2 dan PR #4, perbaikan syarat job validasi build Docker, penggabungan dokumen, serta pembaruan laporan dan status. | _isi nama anggota yang memeriksa_ |

## Yang tetap dikerjakan dan dipahami anggota

- Membaca dan bisa menjelaskan setiap file, terutama alur rilis (`release.yml`, `promote.yml`,
  `scripts/ops.py`) dan aturan bisnis (`app/domain.py`).
- Menjalankan sendiri tes, deploy, rollback, backup/restore, dan drill di environment kelompok.
- Bukti (screenshot, log, hasil JSON) diambil dari environment kelompok, bukan dibuat AI.
- Perubahan kecil saat demo dilakukan sendiri tanpa AI.
