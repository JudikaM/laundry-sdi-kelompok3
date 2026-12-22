# Laundry Kelompok 3: Final Project Software Deployment and Implementation

Aplikasi web **Pencatatan Laundry** yang dipakai untuk membuktikan bahwa sebuah aplikasi bisa
dibangun, dirilis, dipantau, dan dipulihkan secara otomatis dan berulang.

**Anggota:** Judika Marpaung dan Paulus Firal Ohoiwutun.

> Hasil pengujian dan bukti rilis ada di [docs/laporan/laporan.md](docs/laporan/laporan.md) dan [docs/drill.md](docs/drill.md).
> Perubahan antarversi ada di [CHANGELOG.md](CHANGELOG.md).
> Penggunaan AI dicatat di [docs/AI_USAGE.md](docs/AI_USAGE.md).

## Fitur bisnis

| Layar | Isi |
|---|---|
| Buat Order (`/orders/new`) | Nama pelanggan, layanan (dari seed), berat. Total harga dihitung server. |
| Daftar Order (`/orders`) | 100 order terbaru, filter per status beserta jumlahnya, dan tombol ubah status. |
| Ringkasan (`/summary`) | Jumlah order, total berat, dan nilai per status. |

- **Entitas:** `layanan` (seed: Cuci Kering Rp6.000/kg, Cuci Setrika Rp8.000/kg, Setrika Saja
  Rp5.000/kg) dan `orders`. Semua data sintetis.
- **Aturan bisnis:** status hanya boleh maju satu langkah, `diterima -> diproses -> selesai`.
  Mundur, melompat, atau mengubah order yang sudah `selesai` ditolak dengan HTTP 409.
- **Validasi input:** nama wajib, layanan harus ada, berat lebih dari 0 sampai 50 kg dengan
  maksimal 1 angka desimal. Input tidak valid ditolak dengan HTTP 422.

## Arsitektur singkat

```mermaid
flowchart LR
  dev[Push / pull request] --> ci[CI<br/>lint + tes + validasi build image]
  tag[Push tag vX.Y.Z] --> release[Release<br/>tes + build image]
  release --> ghcr[(GHCR<br/>image@sha256)]
  ghcr --> runner[Runner self-hosted<br/>di laptop]
  runner --> stg[staging :8081<br/>volume sendiri]
  runner -- persetujuan PROMOTE<br/>digest sama --> prod[production demo :8080<br/>volume sendiri]
```

Detail dan penjelasan ada di [docs/arsitektur.md](docs/arsitektur.md).

| Bagian | Pilihan |
|---|---|
| Aplikasi | Python 3.13, FastAPI, Jinja2 (HTML), SQLite (satu file di volume `/data`) |
| Container | `python:3.13-slim`, user non-root `app` (uid 10001), healthcheck `/health` |
| Registry | GitHub Container Registry (GHCR) |
| CI/CD | GitHub Actions; deploy lewat runner self-hosted di laptop kelompok |
| Strategi rilis | Recreate; downtime saat penggantian container diukur otomatis |

## Prasyarat

- Git, Python 3.13, dan Docker Desktop (Windows/macOS) atau Docker Engine + Compose v2 (Linux).
- Akun GitHub (untuk CI/CD, GHCR, dan runner self-hosted).

## Dari clone sampai berjalan

### 1. Jalankan tes dan aplikasi secara lokal (tanpa Docker)

```powershell
git clone https://github.com/JudikaM/laundry-sdi-kelompok3.git laundry
Set-Location laundry
python -m venv .venv
.\.venv\Scripts\Activate.ps1       # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
pytest -q                         # tes bisnis + operasional
uvicorn app.main:create_app --factory --reload
```

Buka http://127.0.0.1:8000. Tanpa konfigurasi apa pun aplikasi berjalan sebagai `development`
dengan database `data/laundry.db`. Daftar parameter lengkap ada di [.env.example](.env.example).

### 2. Jalankan staging dan production demo dengan Docker

```powershell
docker build -t laundry-app:local --build-arg APP_VERSION=1.0.0 --build-arg GIT_COMMIT=$(git rev-parse HEAD) .
python scripts/ops.py init-env staging       # buat ~/.laundry-deploy/staging.env (token acak)
python scripts/ops.py init-env production
python scripts/ops.py deploy staging --image laundry-app:local
python scripts/ops.py promote --from staging --to production
python scripts/ops.py status
```

Staging berjalan di http://127.0.0.1:8081, production demo di http://127.0.0.1:8080.
Di pipeline, `--image` selalu berupa `ghcr.io/<owner>/<repo>@sha256:...`.

## Environment

| | staging | production demo | drill (salinan uji) |
|---|---|---|---|
| Project Compose | `laundry-staging` | `laundry-production` | `laundry-drill` |
| Port host | 8081 | 8080 | 8082 |
| Volume data | `laundry-staging_data` | `laundry-production_data` | `laundry-drill_data` |
| Konfigurasi + secret | `~/.laundry-deploy/staging.env` | `~/.laundry-deploy/production.env` | `~/.laundry-deploy/drill.env` |
| Fault terkontrol | boleh (drill) | **ditolak** aplikasi dan skrip | boleh |

Konfigurasi asli tidak pernah masuk git. Template-nya ada di [deploy/env/](deploy/env/).

## Alur rilis

1. **Push / pull request** menjalankan workflow [CI](.github/workflows/ci.yml): pemeriksaan lint
   dan format dengan `ruff`, tes `pytest`, lalu validasi build image Docker tanpa publish. CI juga
   dapat dijalankan manual dari tab Actions.
2. **Tag `vX.Y.Z`** menjalankan workflow [Release](.github/workflows/release.yml):
   1. tes dijalankan lagi sebagai gerbang (tes gagal menghentikan rilis);
   2. image dibangun lalu di-push ke GHCR dengan tag `X.Y.Z` dan `sha-<commit>`;
   3. digest dicatat di `release-manifest.json`, lalu dibuat hasil scan Trivy dan SBOM CycloneDX;
   4. job di runner self-hosted men-deploy `image@digest` ke staging, menjalankan smoke test,
      dan melakukan rollback otomatis bila gagal.
3. **Persetujuan rilis:** jalankan workflow [Promote](.github/workflows/promote.yml) dan ketik
   `PROMOTE`. Image dengan **digest yang sama** di-deploy ke production demo, diuji, dan
   di-rollback otomatis bila gagal.
4. **Rollback manual** lewat workflow [Rollback](.github/workflows/rollback.yml) atau
   `python scripts/ops.py rollback <env>`.

Smoke test ([scripts/smoke_test.py](scripts/smoke_test.py)) memeriksa `/health`, `/ready`,
`/version` (versi, commit, dan image harus cocok), lalu satu transaksi: buat order, baca, ubah status.

### Runner self-hosted

Job deploy berjalan di laptop kelompok lewat runner self-hosted berlabel `laundry-deploy`, yang
terpasang di `%USERPROFILE%\actions-runner-laundry`. Runner harus menyala saat rilis, promosi,
atau rollback lewat GitHub; tanpa runner, job deploy hanya menunggu di antrean.

```powershell
cd $env:USERPROFILE\actions-runner-laundry
.\run.cmd      # biarkan jendela ini terbuka; berhenti dengan Ctrl+C
```

Runner sengaja dijalankan sebagai user yang sedang login (bukan Windows service) karena butuh
akses ke Docker Desktop dan Python milik user tersebut. Repositori ini publik. Supaya pull request
dari fork tidak bisa menjalankan kode di laptop lewat runner self-hosted, setelan Actions
mewajibkan persetujuan pemilik untuk workflow dari **semua** kontributor luar
(`fork-pr-contributor-approval = all_external_contributors`). Jangan menyetujui run dari PR
orang luar yang mengubah file di `.github/workflows/`.

### Menyiapkan pipeline GitHub

1. Pastikan Actions diizinkan, persetujuan workflow PR fork disetel untuk semua kontributor luar
   (Settings → Actions → General), dan workflow di
   `.github/workflows/` tidak dinonaktifkan. Workflow memakai `GITHUB_TOKEN` bawaan dengan
   permission yang ditentukan di masing-masing workflow; tidak perlu menambahkan token GHCR
   sebagai secret.
2. Pada komputer runner, pasang Git, Python 3.13, dan Docker Desktop dengan Compose v2. Pastikan
   Docker Desktop sedang berjalan dan perintah `docker info` serta `docker compose version`
   berhasil.
3. Di repository GitHub buka **Settings → Actions → Runners → New self-hosted runner**. Ikuti
   instruksi Windows yang dibuat GitHub, gunakan folder
   `%USERPROFILE%\actions-runner-laundry`, dan tambahkan label `laundry-deploy`. Jangan bagikan
   registration token runner; token itu hanya untuk mendaftarkan runner dan akan kedaluwarsa.
4. Jalankan `.\run.cmd` dari folder runner seperti contoh di atas. Biarkan sesi Windows dan
   Docker Desktop tetap aktif selama job deploy berlangsung.
5. Untuk rilis resmi, setelah perubahan siap dan tes lokal lolos, perbarui `VERSION` ke versi
   baru, commit dan push perubahan itu, lalu buat dan push tag yang sama dengan isi `VERSION`.
   Contoh jika versi baru `1.0.1`:

   ```powershell
   git tag v1.0.1
   git push origin v1.0.1
   ```

   Push biasa dan pull request menjalankan CI saja. Tag `vX.Y.Z` menjalankan workflow Release,
   membangun image dan men-deploy staging. Jalankan workflow **Promote ke production demo**
   secara manual, lalu isi konfirmasi persis `PROMOTE`. Workflow **Rollback** juga dijalankan
   manual. Job deploy akan menunggu bila runner sedang mati.

## Endpoint

| Endpoint | Fungsi |
|---|---|
| `GET /health` | Proses hidup |
| `GET /ready` | Dependensi siap (database + seed layanan) |
| `GET /version` | Versi, commit, image, environment |
| `GET /metrics` | Metrik + status alert (header `X-Ops-Token`) |
| `GET /dashboard?token=...` | Dashboard monitoring (cetak URL: `python scripts/ops.py dashboard staging`) |
| `/api/layanan`, `/api/orders[?status=...]`, `/api/orders/{id}`, `/api/orders/{id}/status`, `/api/summary` | API JSON |
| `/docs` | Dokumentasi API otomatis (OpenAPI) |

## Observability

- **Log JSON** per request: `time`, `service`, `env`, `version`, `request_id`, `route`, `status`,
  `duration_ms`, dan `spans`. Header `X-Request-ID` dikembalikan di setiap respons.
- **Span:** tahap request (`http.request`) dan setiap operasi database (`db.*`) dicatat dengan
  `span_id` dan `parent_id`. Ini tracing di dalam satu aplikasi, bukan distributed tracing.
- **Metrik** (sliding window 300 detik di memori proses; mulai dari nol lagi saat container diganti):
  - request valid = request bisnis selain 4xx (4xx = salah input, dipisah dari gangguan layanan);
  - success rate = (valid - 5xx) / valid; error rate = 5xx / valid;
  - P95 = nearest-rank, yaitu elemen ke-`ceil(0.95 x n)` dari durasi request valid yang diurutkan.
- **Alert:** `HIGH_ERROR_RATE` bila error rate > 5%, `HIGH_LATENCY_P95` bila P95 > 500 ms,
  keduanya hanya dinilai bila ada minimal 10 request valid. Status lain: `INSUFFICIENT_DATA`
  (request valid < 10) dan `STALE` (tidak ada request bisnis selama 120 detik). Perubahan status
  alert dicatat di log sebagai `event=alert_state_change`.

## Perintah operasional

```powershell
python scripts/ops.py deploy staging --image <image@digest>    # + smoke test + rollback otomatis
python scripts/ops.py promote --from staging --to production    # digest yang sama
python scripts/ops.py rollback production [--to 1.0.0]
python scripts/ops.py status
python scripts/ops.py logs staging --errors                     # 5xx, ERROR, perubahan alert
python scripts/ops.py backup staging
python scripts/ops.py restore drill --file <nama-backup.db>
python scripts/ops.py drill-persistence staging                 # data tetap ada
python scripts/ops.py drill-restore drill                       # pemulihan data
python scripts/ops.py seed drill --orders 5000                  # kondisi awal benchmark
python scripts/loadtest.py run --base-url http://127.0.0.1:8082 --scenario summary --requests 200 --concurrency 10 --container laundry-drill-app-1 --label baseline --out results/perf-baseline.json
python scripts/loadtest.py compare results/perf-baseline.json results/perf-sesudah.json
```

Semua tindakan dicatat dengan waktunya di `~/.laundry-deploy/ops-log.jsonl` (bahan timeline
postmortem).

### Backup, restore, dan benchmark

- `backup <env>` menyimpan salinan di volume `/backups` dan menyalin file beserta checksum ke
  `~/.laundry-deploy/backups/<env>/` pada host.
- `restore <env> --file <path>` menerima nama file yang sudah ada di volume backup atau path
  file di host. Restore menghentikan aplikasi sementara dan **mengganti database aktif**;
  pastikan environment dan file backup benar sebelum menjalankannya. Contoh PowerShell:

  ```powershell
  python scripts/ops.py backup staging
  python scripts/ops.py restore staging --file "$env:USERPROFILE\.laundry-deploy\backups\staging\<nama-backup.db>"
  ```

- `drill-restore` dan `seed` ditujukan untuk environment `drill`, bukan data production.
  `seed drill --orders 5000` mereset data di volume drill sebelum membuat data sintetis baru.
- Untuk eksperimen yang bisa dibandingkan, jalankan `seed` dengan jumlah order yang sama,
  gunakan skenario/request/concurrency yang sama, simpan kedua hasil dengan `--out`, lalu
  bandingkan memakai `loadtest.py compare`. Opsi `--container` mengambil sampel CPU dan RAM
  melalui Docker; tanpa opsi itu metrik resource tidak direkam. Skenario `create` menambahkan
  order uji ke database.

## Struktur repositori

```text
app/                 kode aplikasi (FastAPI), template HTML, alat backup dan drill
tests/               tes bisnis, operasional, alert, recovery, dan logika skrip
scripts/ops.py       deploy, promote, rollback, backup/restore, drill
scripts/smoke_test.py, scripts/loadtest.py
compose.yaml         satu file Compose untuk semua environment
deploy/env/          template konfigurasi server per environment (placeholder)
.github/workflows/   CI, Release, Promote, Rollback
docs/                arsitektur, status, catatan penggunaan AI
```
