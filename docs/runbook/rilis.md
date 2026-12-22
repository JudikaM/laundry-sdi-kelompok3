# Runbook: Rilis

Tujuan: versi baru masuk staging, lolos smoke test, lalu **image yang sama (digest sama)**
dipromosikan ke production demo. Strategi rilis: Recreate (downtime singkat, sekitar 1-3 detik,
diukur otomatis).

## Prasyarat

1. Docker Desktop menyala.
2. Runner self-hosted menyala (biarkan jendelanya terbuka):
   ```powershell
   cd $env:USERPROFILE\actions-runner-laundry
   .\run.cmd
   ```
   Cek di GitHub: Settings > Actions > Runners, `JUDIKA-laundry` harus berstatus Idle.
3. Perubahan sudah di-merge ke `main` lewat pull request dengan CI hijau.
4. File `VERSION` di `main` berisi versi baru (mis. `1.1.0`) dan `CHANGELOG.md` sudah diisi.

## Langkah

1. **Catat kondisi sebelum rilis** (bukti sebelum):
   ```powershell
   python scripts/ops.py status staging production
   ```
2. **Buat dan push tag** dari `main`:
   ```powershell
   git switch main; git pull
   git tag -a v1.1.0 -m "Rilis v1.1.0"
   git push origin v1.1.0
   ```
3. **Pantau workflow Release** (tab Actions, atau `gh run watch`). Urutannya:
   gerbang tes -> build dan push ke GHCR (tag `1.1.0` dan `sha-<commit>`) -> scan Trivy dan
   SBOM -> deploy staging dan smoke test. Bila tes gagal, rilis berhenti dan tidak ada yang
   berubah. Bila smoke test staging gagal, skrip otomatis rollback staging ke versi baik terakhir.
4. **Cek staging:**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8081/version
   ```
   `version`, `commit`, dan `image` (digest) harus sesuai manifest di artefak
   `release-evidence-<versi>-<sha>`.
5. **Persetujuan dan promosi ke production demo:** di GitHub, Actions > "Promote ke production
   demo" > Run workflow. Ketik `PROMOTE`, kosongkan digest (berarti digest yang sedang berjalan
   di staging). Dari terminal, perintah yang setara:
   ```powershell
   gh workflow run promote.yml -f konfirmasi=PROMOTE
   ```
6. **Verifikasi production (bukti sesudah):**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8080/version   # digest harus sama dengan staging
   python scripts/ops.py status production
   ```
   Buka halaman Daftar Order dan pastikan data lama masih ada.

## Bila gagal

- Tes gagal: perbaiki lewat PR baru; tag yang sudah dibuat tidak dipakai lagi (naikkan versi patch).
- Smoke test gagal: lihat [troubleshooting.md](troubleshooting.md); environment sudah di-rollback
  otomatis, cek dengan `python scripts/ops.py status`.
- Job deploy menunggu lama di antrean: runner mati, nyalakan `run.cmd`.

## Tanpa GitHub (darurat, mis. internet mati)

Image yang sudah ada di laptop bisa di-deploy langsung. Langkah ini tetap memakai smoke test dan
rollback otomatis:
```powershell
python scripts/ops.py deploy staging --image ghcr.io/judikam/laundry-sdi-kelompok3@sha256:<digest>
python scripts/ops.py promote --from staging --to production --approved-by <nama>
```
