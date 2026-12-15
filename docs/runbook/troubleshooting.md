# Runbook: Troubleshooting

Mulai dari gejala, cek penyebab yang paling mungkin, lalu lakukan tindakannya.

| Gejala | Cek | Tindakan |
|---|---|---|
| Job "Deploy ke staging", Promote, atau Rollback tertahan di "Queued" | GitHub > Settings > Actions > Runners: `JUDIKA-laundry` offline | Nyalakan `%USERPROFILE%\actions-runner-laundry\run.cmd` dan biarkan terbuka |
| Job deploy gagal: `docker` tidak ditemukan atau tidak terhubung | Docker Desktop mati | Nyalakan Docker Desktop, tunggu sampai "Engine running", jalankan ulang job |
| `docker pull` ditolak (`denied`/`unauthorized`) saat deploy manual | Package image di GHCR masih private (terpisah dari visibilitas repo) | Deploy lewat workflow (punya token), atau pakai image yang sudah ada di laptop |
| Deploy gagal, container berstatus "restarting" | `python scripts/ops.py logs staging --tail 50` mencari `config_error` | Perbaiki `~/.laundry-deploy/<env>.env` (mis. `APP_ENV` tidak cocok, `OPS_TOKEN` masih placeholder, `FAULT_MODE` di production). Deploy gagal sudah otomatis di-rollback |
| Deploy gagal: port sudah dipakai | `Get-NetTCPConnection -LocalPort 8080 -State Listen` | Hentikan proses yang memakai port, atau ubah `HOST_PORT` di file env lalu deploy ulang |
| Smoke test gagal di langkah `version` | `/version` menunjukkan image atau commit lain | Container lama masih jalan atau deploy belum selesai; cek `python scripts/ops.py status`, deploy ulang |
| Smoke test gagal di `buat_order` dengan 503 `simulasi: true` | `/version` menunjukkan `fault_mode` | Fault terkontrol aktif; rollback ([rollback.md](rollback.md)) atau kosongkan `FAULT_MODE` |
| Alert `HIGH_ERROR_RATE` menyala | Dashboard: tabel "Error 5xx terbaru" berisi request ID; `python scripts/ops.py logs <env> --request-id <id>` | Bila terjadi setelah rilis: rollback. Bila tidak: cek `/ready` dan log `ERROR` |
| Alert `HIGH_LATENCY_P95` menyala | Dashboard "Per route": route mana yang lambat; span `db.*` di log request | Cek beban dan ukuran data; bandingkan dengan [../eksperimen-kinerja.md](../eksperimen-kinerja.md) |
| Dashboard "DATA BASI (STALE)" atau "DATA TIDAK CUKUP" | Tidak ada atau terlalu sedikit request bisnis | Normal setelah container diganti (metrik di memori). Kirim beberapa transaksi |
| `/ready` = 503 | Isi `checks` di respons | Database tidak bisa dibuka atau seed kosong; cek volume, restore bila perlu ([backup-restore.md](backup-restore.md)) |
| Error `database is locked` di log | Banyak penulisan bersamaan | SQLite menunggu sampai 5 detik; bila sering terjadi, kurangi concurrency uji beban |
| Push ditolak: "email privacy restrictions" | Email commit = email pribadi | `git config user.email <id>+<username>@users.noreply.github.com` di repo ini, lalu `git commit --amend --reset-author --no-edit` (sebelum push) |
| `gh`/`git push` minta login | Token kedaluwarsa | `gh auth login --web --scopes workflow`, lalu `gh auth setup-git` |

## Perintah diagnosis yang sering dipakai

```powershell
python scripts/ops.py status                       # versi berjalan + riwayat deploy
python scripts/ops.py logs production --errors      # hanya 5xx, ERROR, perubahan alert
python scripts/ops.py logs production --request-id <id>
python scripts/ops.py logs production --follow      # ikuti log langsung (Ctrl+C untuk berhenti)
docker ps --filter name=laundry-                   # status container dan healthcheck
docker system df -v                                # ukuran image dan volume
```

Log berbentuk JSON per request: `time`, `request_id`, `route`, `status`, `duration_ms`, dan
`spans` (tahap request dan operasi database). Request ID juga ada di header `X-Request-ID`
setiap respons dan di footer setiap halaman.
