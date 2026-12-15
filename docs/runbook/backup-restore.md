# Runbook: Backup dan Restore

Database adalah satu file SQLite di volume Docker `laundry-<env>_data` (`/data/laundry.db`).
Backup memakai SQLite Online Backup API, jadi aman walau aplikasi sedang berjalan. Restore
menghentikan aplikasi sebentar (sekitar 3-5 detik).

## Backup

```powershell
python scripts/ops.py backup production --label sebelum-rilis
```

Hasilnya:
- file di volume `laundry-production_backups` (`/backups/laundry-production-<waktu>-<label>.db`);
- salinan di host: `~/.laundry-deploy/backups/production/`, dicek sha256-nya sama;
- integritas (`PRAGMA integrity_check`) dan jumlah order dicetak.

Disarankan backup sebelum setiap rilis production. Salinan di host bertahan walau volume Docker
terhapus.

## Restore

1. **Uji dulu di salinan uji** bila memungkinkan:
   ```powershell
   python scripts/ops.py drill-restore drill    # backup -> hapus 1 record -> restore -> verifikasi
   ```
2. **Pilih file backup** (nama di volume atau path di host):
   ```powershell
   Get-ChildItem $env:USERPROFILE\.laundry-deploy\backups\production
   ```
3. **Restore:**
   ```powershell
   python scripts/ops.py restore production --file laundry-production-<waktu>-<label>.db
   ```
   Urutannya: aplikasi dihentikan -> kondisi saat ini dibackup dulu (`pre-restore`, supaya restore
   bisa dibatalkan) -> isi database diganti -> aplikasi dinyalakan -> tunggu `/ready`.
4. **Verifikasi:** buka Daftar Order dan Ringkasan; cek record yang dicari dengan
   `Invoke-RestMethod http://127.0.0.1:8080/api/orders/<id>`.

## Membatalkan restore

Restore dari file `...-pre-restore.db` yang dibuat otomatis pada langkah 3.

## Yang tidak boleh

- `docker compose down -v` menghapus volume data. Jangan dipakai di staging atau production.
- Alat `python -m app.drill` (hapus record, seed ulang) hanya jalan di env `drill`; aplikasi
  menolaknya di environment lain.
