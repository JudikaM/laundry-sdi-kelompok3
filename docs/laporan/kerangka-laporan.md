# Kerangka Laporan Final Project SDI: Kelompok 3 (Pencatatan Laundry)

> Batas: **maksimal 6 halaman di luar lampiran**. Bagian yang diminta dokumen tugas: pemetaan
> RPS, keputusan desain, bukti pengujian, postmortem, kinerja, biaya, dan kontribusi.
> Tanda **[ISI]** wajib dilengkapi anggota. Angka di bawah diambil dari bukti di repo; cek ulang
> sebelum dikumpulkan. Perkiraan halaman ada di setiap judul.

---

## Halaman judul (tidak dihitung)

- Judul: Pencatatan Laundry: Rilis, Pemantauan, dan Pemulihan Otomatis
- Mata kuliah Software Deployment and Implementation, Kelompok 3
- Judika Marpaung (**[ISI NIM]**), Paulus Firal Ohoiwutun (**[ISI NIM]**). NIM hanya ditulis di
  dokumen laporan yang dikumpulkan, tidak di repo.
- Repositori: https://github.com/JudikaM/laundry-sdi-kelompok3 (publik)
- Tag rilis: `v1.0.0`, `v1.1.0` **[ISI setelah demo]**; commit final **[ISI]**

## 1. Ringkasan dan pemetaan RPS (0,5 halaman)

Satu paragraf: aplikasi kecil (2 entitas, 3 layar), fokus pada pipeline rilis, observability,
dan pemulihan.

| Capaian RPS / CPMK | Bukti di proyek |
|---|---|
| **[ISI: kode dan bunyi CPMK]** pipeline CI/CD | `.github/workflows/`, run Release v1.0.0 |
| **[ISI]** containerization & environment | `Dockerfile`, `compose.yaml`, tiga environment terpisah |
| **[ISI]** monitoring & observability | `/health`, `/ready`, `/version`, `/metrics`, dashboard, log JSON |
| **[ISI]** keandalan & pemulihan | rollback, backup/restore, empat drill |
| **[ISI]** evaluasi kinerja & biaya | `docs/eksperimen-kinerja.md` |

## 2. Arsitektur dan keputusan desain (1 halaman)

- Diagram dari `docs/arsitektur.md` (GitHub -> GHCR -> runner self-hosted -> staging/production/drill).
- Tabel keputusan + alasan (ambil 6-8 baris terpenting dari `docs/arsitektur.md`):
  FastAPI + SQLite satu service; image dibangun sekali dan dipromosikan per digest; runner
  self-hosted karena environment di laptop; repo publik dengan persetujuan wajib untuk workflow PR dari kontributor luar demi keamanan runner; strategi
  Recreate dengan downtime terukur; konfigurasi dan secret di luar git; uvicorn 1 worker.
- Keamanan: non-root uid 10001, `cap_drop: ALL`, port hanya `127.0.0.1`, token ops per
  environment, Trivy (dependensi aplikasi 0 temuan; base image 145 + 7, tidak ada CRITICAL), SBOM
  CycloneDX 124 komponen.

## 3. Pipeline dan bukti pengujian (1 halaman)

- Alur: PR/push -> CI (ruff + pytest) -> tag -> build + GHCR + scan + SBOM -> deploy staging +
  smoke test -> persetujuan `PROMOTE` -> production (digest sama) -> rollback otomatis bila gagal.
- Tes: 57 tes di v1.0.0 (64 di v1.1.0) mencakup transaksi sukses, input tidak valid, aturan
  bisnis status, metrik/alert, backup-restore; smoke test pasca-deploy (versi + satu transaksi).
- Bukti sebelum/sesudah, tabel ringkas:

| Klaim | Sebelum | Sesudah | Bukti |
|---|---|---|---|
| Rilis v1.0.0 ke production | belum ada | v1.0.0 `bbd0e4a`, digest `e338d22b...` di staging dan production | run 49416943964, 49417327105 |
| Rilis v1.1.0 | v1.0.0 | **[ISI setelah demo]** | **[ISI]** |
| Rollback | v1.1.0 + fault | v1.0.0, digest `e338d22b...` | run 49442951294 |
| Restore | order #4901 hilang (404) | order #4901 kembali | `results/drill/drill3-pemulihan-data.json` |

- Downtime Recreate terukur: 1.300 - 2.882 ms (riwayat deploy staging).

## 4. Monitoring, drill, dan postmortem (1,5 halaman)

- Definisi metrik: window 300 detik, denominator = request valid (4xx dipisah), P95
  nearest-rank, alert error rate > 5% dan P95 > 500 ms (minimal 10 request), status
  `INSUFFICIENT_DATA` dan `STALE`. Jelaskan bahwa span adalah tracing di dalam satu aplikasi.
- Tabel empat drill dari `docs/drill.md`.
- Postmortem singkat dari `docs/postmortem-drill-gangguan.md` (ringkasan, timeline, deteksi
  8,7 detik, penyebab, penanganan, pelajaran). Sertakan 2 tangkapan layar dashboard (OK ->
  ALERT AKTIF -> OK) **[ISI: ambil screenshot saat mengulang drill]**.

## 5. Eksperimen kinerja dan biaya (1 halaman)

- Kondisi uji dan tabel hasil dari `docs/eksperimen-kinerja.md`: P95 23.267 ms -> 64 ms,
  throughput 0,48 -> 213 req/s, CPU per request 3.799 -> 13,6 ms, RAM 96 -> 59 MiB.
- Analisis: GIL dan `sqlite3` per baris (uji 10 thread vs 10 proses); variasi antarsesi;
  batasan (klien dan server satu mesin, satu kali uji per versi).
- Biaya: Rp0 tunai; build 53/71 detik; image sekitar 204 MB; data 5000 order 580 KB; GitHub
  Actions 18 menit tertagih dari kuota gratis; spesifikasi laptop (Ryzen 7 5800HS, RAM 15,4 GB).

## 6. Kontribusi dan penggunaan AI (0,5 halaman)

| Anggota | Kontribusi (bukti: issue/PR/commit/artefak) |
|---|---|
| Judika Marpaung | **[ISI: mis. PR #1, tag v1.0.0, pipeline, drill]** |
| Paulus Firal Ohoiwutun | **[ISI: mis. review dan merge PR #2, runbook, rekaman, laporan]** |

- Penggunaan AI: ringkas dari `docs/AI_USAGE.md` (alat, bagian yang dibantu, bagaimana anggota
  memeriksa dan mengujinya). **[ISI: siapa memeriksa bagian mana]**

## Lampiran (tidak dihitung)

A. Daftar link: workflow run, artefak rilis, PR.
B. Runbook (`docs/runbook/`).
C. Data mentah `results/` (benchmark, drill, riwayat deploy).
D. Screenshot pendukung.
