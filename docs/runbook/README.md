# Runbook

Prosedur operasional Laundry Kelompok 3. Semua perintah dijalankan dari folder repo di laptop
kelompok (PowerShell), kecuali disebut lain.

| Runbook | Kapan dipakai |
|---|---|
| [rilis.md](rilis.md) | Merilis versi baru ke staging lalu production demo |
| [rollback.md](rollback.md) | Versi atau konfigurasi baru bermasalah |
| [backup-restore.md](backup-restore.md) | Membuat backup, memulihkan data |
| [troubleshooting.md](troubleshooting.md) | Pipeline macet, container gagal start, alert menyala |
| [demo.md](demo.md) | Skrip demo 10 menit |

## Fakta dasar

| | staging | production demo | drill (salinan uji) |
|---|---|---|---|
| URL | http://127.0.0.1:8081 | http://127.0.0.1:8080 | http://127.0.0.1:8082 |
| Project Compose / container | `laundry-staging` / `laundry-staging-app-1` | `laundry-production` / `laundry-production-app-1` | `laundry-drill` / `laundry-drill-app-1` |
| Konfigurasi + secret | `~/.laundry-deploy/staging.env` | `~/.laundry-deploy/production.env` | `~/.laundry-deploy/drill.env` |

- Riwayat deploy per environment: `~/.laundry-deploy/state/<env>/history.json`.
- Jejak waktu semua tindakan: `~/.laundry-deploy/ops-log.jsonl`. Ini bahan timeline postmortem.
- Runner self-hosted: `%USERPROFILE%\actions-runner-laundry`, label `laundry-deploy`.

## Cek kesehatan cepat

```powershell
python scripts/ops.py status                      # versi yang berjalan + 6 deploy terakhir
Invoke-RestMethod http://127.0.0.1:8080/version   # identitas rilis production demo
Invoke-RestMethod http://127.0.0.1:8080/ready     # dependensi (database + seed) siap
python scripts/ops.py dashboard production        # URL dashboard (berisi token, jangan dibagikan)
```
