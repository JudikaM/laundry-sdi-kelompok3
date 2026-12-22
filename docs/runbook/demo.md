# Skrip Demo (10 menit + 5 menit tanya jawab)

Urutan mengikuti dokumen tugas. Rekaman cadangan 5-7 menit memakai urutan yang sama.

## Persiapan (sebelum giliran)

- [ ] Docker Desktop menyala; `python scripts/ops.py status` menunjukkan staging dan production v1.0.0.
- [ ] Runner menyala (`run.cmd`), status Idle di GitHub.
- [ ] PR #1 (v1.1.0) hijau dan bisa di-merge.
- [ ] Tab browser siap: repo GitHub (Actions, PR #1), staging :8081, production :8080, dashboard
      staging (`python scripts/ops.py dashboard staging`).
- [ ] File bukti drill dan eksperimen terbuka: `docs/drill.md`, `docs/eksperimen-kinerja.md`.
- [ ] Clone lokal ada di branch `main` dan sudah `git pull` (tag dibuat dari sini).

## Hasil latihan (15 Desember 2026)

Latihan memakai pipeline yang sama, tetapi dipicu dari branch `fitur/v1.1.0` (tanpa merge dan
tanpa tag, supaya tag `v1.1.0` tetap tersedia untuk demo). Setelah itu kedua environment
dikembalikan ke v1.0.0 lewat workflow Rollback.

| Langkah | Waktu terukur |
|---|---|
| Release: tes + build + push + deploy staging | 2 menit 1 detik (run 49472560299) |
| Promote ke production | 1 menit 34 detik (run 49472823897); job-nya 27 detik, sisanya persiapan job di runner |
| Cek versi, data, dan filter di production | beberapa detik |
| `ops.py drill-restore drill` | 4 detik |
| Rollback production ke 1.0.0 lewat workflow | 45 detik |

Temuan:
- Production naik ke v1.1.0 dengan digest yang sama dengan staging (`8367b8b0f17c`). Order yang
  dibuat sebelum rilis tetap ada, dan filter status bekerja.
- Order yang sama juga tetap ada setelah rollback ke v1.0.0 (skema hanya menambah index).
- Saat menunggu Release (sekitar 2 menit), isi waktu dengan menjelaskan alur pipeline di tab Actions.
  Promote bisa butuh 30-90 detik karena persiapan job di runner laptop bervariasi.

## 1. Commit, pipeline, digest, versi (sekitar 2 menit)

- Tunjukkan tag `v1.0.0`, run Release-nya, dan artefak `release-evidence` (manifest dengan digest, scan, SBOM).
- `Invoke-RestMethod http://127.0.0.1:8081/version` dan `:8080/version`: commit dan digest sama.

## 2. Transaksi, rilis v1.1.0, data persisten (sekitar 4 menit)

1. Buat satu order di production demo (Buat Order), catat nomornya.
2. Merge PR #1, lalu:
   ```powershell
   git switch main; git pull
   git tag -a v1.1.0 -m "Rilis v1.1.0"; git push origin v1.1.0
   ```
3. Sambil Release berjalan (sekitar 2 menit), jelaskan alurnya: tes -> build -> GHCR -> deploy staging + smoke test.
4. Jalankan Promote (`PROMOTE`) -> production v1.1.0, digest sama dengan staging.
5. Buka Daftar Order production: order dari langkah 1 masih ada, filter status (fitur baru) bekerja.

## 3. CI menolak tes gagal, drill alert dan rollback (sekitar 2 menit)

- Run CI dan Release dari branch `uji/pipeline-gagal`: berhenti di gerbang tes, build dan deploy *skipped*.
- `docs/drill.md` bagian 2: timeline alert (8,7 detik), log error, rollback lewat workflow, snapshot metrik.

## 4. Restore dan benchmark (sekitar 2 menit)

- Langsung: `python scripts/ops.py drill-restore drill` (sekitar 10 detik).
- Tabel benchmark di `docs/eksperimen-kinerja.md`: P95 23.267 ms -> 64 ms, dengan penjelasan GIL.

## 5. Tanya jawab individu

Setiap anggota siap menjelaskan alur rilis dari tag sampai production, dan melakukan perubahan
kecil langsung. Contoh latihan:

- Ubah ambang alert (`ALERT_ERROR_RATE`) di `~/.laundry-deploy/staging.env`, deploy ulang, tunjukkan efeknya.
- Tambah validasi kecil (mis. nama minimal 2 huruf) + tesnya, buka PR, tunjukkan CI.
- Diagnosis: diberi satu request ID, cari di log dengan `ops.py logs --request-id`.
- Rollback production ke 1.0.0 dan jelaskan kenapa aman bagi data (skema hanya menambah index).
