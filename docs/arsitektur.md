# Arsitektur

## Gambaran besar

```mermaid
flowchart TB
  subgraph GitHub
    repo[Repositori<br/>branch, PR, tag]
    ci[Workflow CI<br/>ruff + pytest]
    rel[Workflow Release<br/>build, push, scan, SBOM]
    prom[Workflow Promote<br/>persetujuan PROMOTE]
    ghcr[(GHCR<br/>ghcr.io/owner/repo@sha256)]
  end

  subgraph Laptop kelompok
    runner[GitHub Actions runner<br/>self-hosted, label laundry-deploy]
    ops[scripts/ops.py<br/>deploy, smoke test, rollback]
    subgraph Docker
      stg[laundry-staging<br/>:8081]
      prod[laundry-production<br/>:8080]
      drill[laundry-drill<br/>:8082 salinan uji]
      vs[(volume staging_data)]
      vp[(volume production_data)]
      vd[(volume drill_data)]
    end
    home[~/.laundry-deploy<br/>konfigurasi + secret, riwayat deploy, backup]
  end

  repo --> ci
  repo -- tag vX.Y.Z --> rel
  rel -- image + digest --> ghcr
  rel -- job deploy-staging --> runner
  prom -- job promote --> runner
  runner --> ops
  ops -- docker pull image@digest --> ghcr
  ops --> stg
  ops --> prod
  ops --> drill
  stg --- vs
  prod --- vp
  drill --- vd
  ops --- home
```

## Alasan desain

| Keputusan | Alasan |
|---|---|
| Satu service FastAPI + HTML server-side | Dokumen tugas mengizinkan frontend dan backend dalam satu layanan; lebih sedikit bagian yang harus di-deploy. |
| SQLite di volume Docker | Satu penyimpanan persisten yang ringan. Volume terpisah per environment membuat data staging dan production tidak tercampur. |
| Uvicorn 1 worker | Metrik disimpan di memori proses dan SQLite paling aman dengan satu proses penulis. |
| Image dibangun sekali di GitHub Actions | Production memakai digest yang sama dengan yang lolos staging, bukan build ulang di server. |
| Runner self-hosted di laptop | Environment ada di laptop yang tidak bisa dijangkau runner cloud. Job deploy jalan di laptop dan memperbarui container di sana. |
| Deploy lewat `scripts/ops.py` | Langkah yang sama dipakai job CI dan operator: pull, recreate, tunggu `/ready`, smoke test, rollback otomatis, dan catat riwayat. |
| Strategi Recreate | Paling sederhana untuk satu container dengan SQLite. Downtime diukur otomatis (polling `/health` tiap 100 ms); tidak ada klaim zero downtime. |
| Konfigurasi di `~/.laundry-deploy` | Secret tidak masuk git. Setiap deploy menyimpan salinan konfigurasi, jadi rollback bisa mengembalikan image **dan** konfigurasi yang diketahui baik. |
| Promosi butuh ketikan `PROMOTE` | Persetujuan manual tetap dicatat (siapa yang menjalankan workflow); langkah sesudahnya otomatis. |

## Keamanan container

- Berjalan sebagai user non-root `app` (uid 10001); kode milik root sehingga tidak bisa diubah
  dari dalam container. Hanya `/data` dan `/backups` yang bisa ditulis.
- `cap_drop: ALL` dan `no-new-privileges`, port hanya di-bind ke `127.0.0.1` secara bawaan.
- `/metrics` dan `/dashboard` butuh `OPS_TOKEN` yang berbeda per environment.
- Scan kerentanan (Trivy) dan SBOM (CycloneDX) dibuat setiap rilis sebagai artefak workflow.
