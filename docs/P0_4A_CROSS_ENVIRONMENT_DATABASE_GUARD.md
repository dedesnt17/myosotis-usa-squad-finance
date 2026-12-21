# P0-4A — Cross-Environment Database Identity Guard

Status: **PASS (controlled source-code hardening + focused tests; no DB access)**
Mode: controlled source changes to DB identity guards + focused tests + docs. No DB connection/query/migration/bootstrap/seed/deploy.

## Identitas environment (disetujui Owner)
### Production
- Project: `myosotis-usa-squad-production`
- Project ID: `long-haze-29715324`
- Branch: `production`
- Database: `neondb`
- Exact hostname (approved): `ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech`

### Staging
- Project ID: `old-sound-21742685`
- Branch ID: `br-gentle-moon-bi078rgo`
- Database: `neondb`
- Exact hostname (approved): `ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech`

Hostname exact dipakai sebagai anchor identitas environment. Nama DB (`neondb`) sama di kedua environment, jadi **nama DB saja tidak cukup** dan tidak dipakai sebagai satu-satunya keputusan allow/deny.

## Masalah yang diperbaiki
Sebelumnya production guard memblokir `neondb` secara global (karena dikenal sebagai staging DB name), sehingga production `neondb` yang sah ikut tertolak. P0-4A mengganti aturan global-by-name menjadi aturan berbasis identitas host + DB expected + cross-deny.

## Perubahan guard production
File: `backend/scripts/production_db_safety.py` (dipakai oleh `bootstrap_owner_production.py` dan `seed_agents_production.py`)

Aturan baru (fail-closed):
- `APP_ENV=production` wajib.
- `DATABASE_URL` wajib eksplisit (no DB_* fallback).
- `--expected-db-name` dan `--expected-host` wajib.
- Expected host harus **persis** approved production host.
- Expected DB name harus **persis** approved production DB (`neondb`).
- Expected host yang merupakan staging host ditolak eksplisit.
- Host unknown / tidak ada di production allowlist ditolak.
- Runtime configured URL host harus match expected host dan approved production host.
- Runtime configured DB name harus match expected DB name.
- `SELECT current_database()` check tetap dipertahankan di script production.
- Confirmation token + `--yes` tetap wajib.
- Tidak ada fallback localhost/config lain.
- Error tidak mencetak credential/connection string.

`neondb` sekarang **DITERIMA** untuk production hanya bila hostname production valid.

## Perubahan guard staging (cross-guard)
Files:
- `backend/scripts/bootstrap_owner_staging.py`
- `backend/scripts/seed_agents_staging.py`

Penguatan:
- `APP_ENV=staging` tetap wajib.
- DB name staging tetap harus `neondb`.
- Expected host wajib dan harus **persis** approved staging host.
- Production host ditolak eksplisit (expected host maupun configured URL host).
- Configured URL host harus match expected host dan approved staging host.
- `SELECT current_database()` check tetap dipertahankan.
- Runtime host identity check post-connect ditambahkan (fail jika host bukan staging approved).
- Confirmation `--yes` dan safety checks existing tetap berlaku.

Tidak ada perubahan perilaku bootstrap/seed selain penguatan validasi identitas.

## Contoh ACCEPT / REJECT

### Production
- ACCEPT: `APP_ENV=production`, expected host = `ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech`, expected DB = `neondb`, URL host/db match, SSL require, token+`--yes` valid.
- REJECT: expected host = staging host + DB `neondb`.
- REJECT: hostname unknown.
- REJECT: DB selain expected.
- REJECT: expected host tidak sama dengan production allowlist.
- REJECT: `DATABASE_URL` kosong.
- REJECT: SSL tidak `require` (config hardening P0-3C).

### Staging
- ACCEPT: `APP_ENV=staging`, expected host = `ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech`, expected DB = `neondb`, URL host/db match.
- REJECT: production host (expected/configured).
- REJECT: hostname unknown.
- REJECT: DB selain `neondb`.
- REJECT: expected host kosong.

## Prosedur aman sebelum bootstrap/seed (manual, nanti saat Owner izinkan)
1. Pastikan target environment benar (production vs staging).
2. Set `APP_ENV` sesuai environment.
3. Set `DATABASE_URL` eksplisit (secret; jangan tampilkan).
4. Berikan `--expected-host` dan `--expected-db-name` yang persis.
5. Gunakan confirmation token yang benar + `--yes`.
6. Jalankan hanya script environment yang sesuai.
7. Verifikasi output masked + audit/event sesuai environment.

## Batasan
- Hostname allowlist **bukan** pengganti credential security, akses DB, atau approval Owner.
- Guard ini mencegah salah target yang terdeteksi dari host/db/config; tetap butuh `DATABASE_URL` yang benar dan rahasia.
- Tidak ada koneksi DB otomatis; script tetap manual.

## Focused tests (no DB)
Command:
`$env:PYTHONPATH='backend'; python -m pytest backend/tests/test_p0_4a_db_identity_guards.py -q --noconftest`

Result: **19 passed**.

Cakupan:
- production accept prod host + neondb
- production reject staging host
- production reject unknown host
- production reject wrong db
- production reject expected host not in allowlist
- production reject missing DATABASE_URL
- production reject SSL non-require
- staging accept staging host + neondb (bootstrap/seed validators)
- staging reject production host (bootstrap/seed)
- staging reject unknown host
- staging reject wrong db
- staging reject missing expected host
- regression: neondb accepted when production host valid
- runtime target rejects staging/unknown host config
- staging rejects production host config mismatch
