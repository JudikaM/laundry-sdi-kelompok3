# Empat Demonstrasi Gangguan (Drill)

Semua drill dijalankan 15 Desember 2026 dengan image dari pipeline. Waktu dalam UTC
(WIB = UTC+7). Bukti mentah ada di [results/drill/](../results/drill/) dan riwayat deploy di
[results/riwayat/](../results/riwayat/).

| Drill | Environment | Hasil |
|---|---|---|
| 1. Pipeline gagal | GitHub Actions, branch `uji/pipeline-gagal` | Rilis berhenti di gerbang tes; production tidak berubah |
| 2. Gangguan setelah rilis | staging | Alert menyala 8,7 detik setelah injeksi; rollback lewat workflow; pulih dalam sekitar 75 detik |
| 3. Pemulihan data | drill (salinan uji) | Record yang dihapus kembali setelah restore 4,46 detik |
| 4. Data tetap ada | staging | Record tetap ada setelah container dibuat ulang |

## 1. Pipeline gagal

- **Tindakan:** branch `uji/pipeline-gagal` (commit `0d8d43c`) menambah
  `tests/test_simulasi_pipeline_gagal.py`. Tes ini sengaja salah: mengharapkan total 25.000,
  padahal 3 kg x Rp8.000 = 24.000. Branch ini tidak untuk di-merge.
- **Bukti:**
  - CI pada push: [run 49441369416](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49441369416), gagal.
  - Release yang dipicu dari branch itu: [run 49441377103](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49441377103).
    Job "Gerbang tes" gagal di langkah pytest; "Build dan publish image" dan "Deploy ke staging"
    berstatus *skipped* ([drill1-release-jobs.json](../results/drill/drill1-release-jobs.json)).
  - Production sebelum dan sesudah sama persis: v1.0.0, commit `bbd0e4a`, digest
    `sha256:e338d22bcd3d...`
    ([sebelum](../results/drill/drill1-production-sebelum.json),
    [sesudah](../results/drill/drill1-production-sesudah.json)).

## 2. Gangguan setelah rilis (staging)

Kandidat v1.1.0 sudah berjalan di staging (deployment #3). Lalu dirilis konfigurasi baru dengan
fault terkontrol `FAULT_MODE=order_503` (diberi label SIMULASI dan hanya diizinkan di staging
atau drill). Fault ini membuat semua `POST /api/orders` dijawab 503. Rilis memakai
`--no-auto-rollback` supaya gangguannya bisa diamati; di pipeline normal, smoke test yang gagal
langsung memicu rollback otomatis.

| Waktu (UTC) | Kejadian | Bukti |
|---|---|---|
| 01:59:11 | Traffic normal 30 transaksi, status metrik **OK** | [metrik-1-normal](../results/drill/drill2-metrik-1-normal.json) |
| 01:59:18 | Injeksi: deploy #4 (v1.1.0 + `FAULT_MODE`); smoke test gagal di `buat_order` (503) | [deploy-fault](../results/drill/drill2-deploy-fault.txt) |
| 01:59:26 | **Deteksi:** alert `HIGH_ERROR_RATE` FIRING (42 request valid, 41 error 5xx, error rate 97,6%) | [metrik-2-gangguan](../results/drill/drill2-metrik-2-gangguan.json), [log](../results/drill/drill2-log-error.jsonl) |
| 01:59:29 | **Diagnosis:** log error menunjukkan 503 di route `/api/orders` dengan `fault_mode=order_503`; `/version` menunjukkan rilis terakhir membawa `fault_mode` | [version-saat-gangguan](../results/drill/drill2-version-saat-gangguan.json) |
| 01:59:30 | **Tindakan:** workflow Rollback dijalankan (environment staging, tujuan 1.0.0) | [run 49442951294](https://github.com/JudikaM/laundry-sdi-kelompok3/actions/runs/49442951294) |
| 02:00:21 | Rollback selesai: deployment #5 mengembalikan image v1.0.0 (`bbd0e4a`) **dan** konfigurasi deployment #2; downtime 2.041 ms; smoke test lolos | [rollback-hasil](../results/drill/drill2-rollback-hasil.json) |
| 02:00:33 | **Verifikasi:** 30 transaksi pemulihan semuanya 201; status metrik kembali **OK**; `/version` v1.0.0 tanpa fault | [metrik-3-pulih](../results/drill/drill2-metrik-3-pulih.json), [version-sesudah](../results/drill/drill2-version-sesudah.json) |

Dashboard monitoring membaca data yang sama dengan snapshot `/metrics` di atas, jadi tampilannya
berubah dari OK ke ALERT AKTIF lalu kembali ke OK. Postmortem: [postmortem-drill-gangguan.md](postmortem-drill-gangguan.md).

## 3. Pemulihan data (salinan uji)

- **Kondisi awal:** env `drill` berisi 5000 order sintetis.
- **Tindakan:** `python scripts/ops.py drill-restore drill`
  1. 01:58:31: backup `laundry-drill-20261215T015831Z-sebelum-drill.db` (5000 order,
     sha256 `b5bc45d3fbe2...`), salinannya juga disimpan di host;
  2. 01:58:32: order #4901 dihapus dengan alat drill (hanya bisa di env drill);
     kehilangan terdeteksi (`GET /api/orders/4901` = 404);
  3. 01:58:32 sampai 01:58:37: aplikasi dihentikan, database di-restore, aplikasi dinyalakan
     lagi (4,46 detik). Sebelum restore, kondisi saat itu dibackup dulu (`pre-restore`).
- **Hasil:** order #4901 kembali dengan isi yang sama, ringkasan bisa dibaca, total tetap 5000
  order ([drill3-pemulihan-data.json](../results/drill/drill3-pemulihan-data.json)).

## 4. Data tetap ada (staging)

- **Tindakan:** `python scripts/ops.py drill-persistence staging`. Order #73 dibuat, lalu
  container dibuat ulang (`docker compose up -d --force-recreate`) tanpa menghapus volume
  `laundry-staging_data`.
- **Hasil:** container berganti dari `17a0fcdf372f` ke `93b7f9857fd6`, dan order #73 tetap
  terbaca (HTTP 200) ([drill4-data-tetap-ada.json](../results/drill/drill4-data-tetap-ada.json)).

## Mengulang drill

```powershell
# 1. Pipeline gagal: push branch berisi tes yang salah, lalu jalankan Release dari branch itu
gh workflow run release.yml --ref uji/pipeline-gagal -f deploy_staging=true

# 2. Gangguan setelah rilis (hanya staging/drill)
python scripts/ops.py deploy staging --image current --set FAULT_MODE=order_503 --no-auto-rollback
python scripts/loadtest.py run --base-url http://127.0.0.1:8081 --scenario create --requests 40 --concurrency 3 --warmup 0
python scripts/ops.py logs staging --errors
gh workflow run rollback.yml -f environment=staging -f tujuan=1.0.0

# 3. Pemulihan data
python scripts/ops.py drill-restore drill

# 4. Data tetap ada
python scripts/ops.py drill-persistence staging
```
