# Runbook: Rollback

Rollback = kembali ke **deployment baik terakhir yang isinya berbeda** dari yang sedang jalan:
image (versi) dan/atau salinan konfigurasi yang diketahui baik. Restart image yang sama dengan
konfigurasi yang sama **bukan** rollback, dan skrip menolaknya.

Rollback versi aplikasi berbeda dengan restore data. Rollback tidak menyentuh database; untuk
data, lihat [backup-restore.md](backup-restore.md).

## Kapan

- Alert `HIGH_ERROR_RATE` atau `HIGH_LATENCY_P95` menyala setelah rilis.
- Smoke test atau pengecekan manual gagal setelah rilis.
- Rilis konfigurasi (mis. isi `~/.laundry-deploy/<env>.env`) menyebabkan error.

## Langkah

1. **Catat waktu deteksi** dan buktinya: snapshot metrik dan log error.
   ```powershell
   python scripts/ops.py logs staging --errors        # 5xx, ERROR, perubahan alert
   Invoke-RestMethod http://127.0.0.1:8081/version     # versi + fault_mode yang berjalan
   python scripts/ops.py status staging                # deploy mana yang terakhir
   ```
2. **Tentukan tujuan.** Kosongkan untuk "deployment baik terakhir yang berbeda", atau sebut
   versi (`1.0.0`), digest (minimal 7 karakter), atau nomor deployment (`#2`).
3. **Jalankan rollback.** Cara utama lewat GitHub: Actions > Rollback > Run workflow, pilih
   environment dan isi tujuan (opsional). Dari terminal:
   ```powershell
   gh workflow run rollback.yml -f environment=production -f tujuan=1.0.0
   # atau langsung (tanpa GitHub, beberapa detik saja):
   python scripts/ops.py rollback production --to 1.0.0
   ```
   Skrip men-deploy ulang image dan salinan konfigurasi tujuan, lalu menjalankan smoke test
   (versi + satu transaksi bisnis).
4. **Verifikasi (bukti sesudah):**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8080/version
   python scripts/loadtest.py run --base-url http://127.0.0.1:8080 --scenario create --requests 20 --concurrency 2 --warmup 0
   ```
   Kirim traffic pemulihan hanya ke staging atau drill bila tidak ingin menambah data di production.
   Dashboard harus kembali ke status OK.
5. **Tulis postmortem singkat** (contoh: [../postmortem-drill-gangguan.md](../postmortem-drill-gangguan.md)).
   Waktu tiap langkah ada di `~/.laundry-deploy/ops-log.jsonl`.

## Catatan

- Skema database hanya boleh berubah dengan cara menambah (kolom/index baru), supaya image lama
  tetap bisa memakai database yang sama setelah rollback. Lihat tes
  `test_index_status_hanya_tambahan_skema`.
- Rollback otomatis sudah terjadi di pipeline bila smoke test gagal saat deploy. Runbook ini
  untuk masalah yang baru ketahuan setelah deploy dinyatakan lolos.
