# P0-3C — Production Database Configuration Hardening

Status: **PASS (code/config hardening + focused config tests lulus; no DB/migration/deploy)**
Mode: code change terbatas + unit test config-only + static checks. No DB access, no migration, no bootstrap/seed, no deploy, no staging config change.

## Keputusan Owner (diterapkan)
- DB: Neon PostgreSQL (project `myosotis-usa-squad-production`, region Singapore) — **tidak diakses**
- Runtime: SQLAlchemy **SYNC** + Psycopg 3 (no async refactor)
- Endpoint: Neon **DIRECT** (bukan pooled)
- SSL: `require`
- Pool: `2 / 0 / 30`
- Backend: Render
- Staging dipertahankan, tidak berubah

## 1) Perilaku sebelum vs sesudah

### Sebelum
- `build_database_url()` memprioritaskan `DATABASE_URL`, lalu fallback ke `DB_*` (default localhost/myosotis_usa_squad/postgres).
- `DB_SSLMODE` opsional; jika kosong, URL bisa tanpa sslmode.
- Driver dinormalisasi ke `postgresql+psycopg`, tapi production tidak punya hard-fail khusus.
- Risiko: production bisa salah target ke localhost/default jika env tidak lengkap.

### Sesudah
- **Jika `APP_ENV=production` (fail-hard):**
  - `DATABASE_URL` wajib ada dan tidak kosong.
  - Tidak ada fallback ke `DB_*` / localhost default.
  - `DB_SSLMODE` wajib `require`.
  - Driver final wajib `postgresql+psycopg` (URL postgres/postgresql dinormalisasi; driver lain ditolak).
  - URL akhir wajib memiliki `sslmode=require`; SSL disabled/invalid ditolak.
  - Query params URL lain dipertahankan.
  - Error tidak mencetak credential/connection string.
- **Jika non-production:** perilaku kompatibel dipertahankan (DATABASE_URL-first + fallback `DB_*`, SSL opsional seperti sebelumnya).

## 2) Aturan production yang diterapkan
File: `backend/app/core/config.py` (`Settings.build_database_url()`)

1. `APP_ENV=production` + `DATABASE_URL` kosong => **ERROR**: `"DATABASE_URL is required when APP_ENV=production..."`
2. `APP_ENV=production` + `DB_SSLMODE != require` => **ERROR**: `"DB_SSLMODE must be 'require' when APP_ENV=production."`
3. `APP_ENV=production` + driver bukan `postgresql+psycopg` (setelah normalisasi) => **ERROR**
4. `APP_ENV=production` + sslmode URL disabled/non-require => **ERROR**
5. `APP_ENV=production` + URL final tanpa `sslmode=require` => **ERROR**
6. `DB_*` fallback hanya untuk non-production.

## 3) SSL / driver / pool
- Driver produksi: **hanya `postgresql+psycopg://`** (sinkron, Psycopg 3).
- SSL produksi: **`sslmode=require` wajib**.
- Pool aplikasi (tetap konservatif): `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=0`, `DB_POOL_TIMEOUT_SECONDS=30`, `pool_pre_ping=True` (lihat `backend/app/core/database.py`).
- Alembic tetap sync + `NullPool` (`backend/alembic/env.py`).

## 4) File dibuat / diubah
### Dibuat
- `backend/tests/test_p0_3c_production_db_config.py` (unit test config-only, no DB)
- `docs/P0_3C_PRODUCTION_DATABASE_HARDENING.md`

### Diubah
- `backend/app/core/config.py` (hard-fail production DB config)

### Tidak diubah (staging/schema aman)
- `render.yaml` (staging) ❌ tidak diubah
- `.env.staging.example` / `backend/.env.staging.example` ❌ tidak diubah
- script bootstrap/seed staging ❌ tidak diubah
- schema/model/migration ❌ tidak diubah

## 5) Regression checks (aman, no DB)
### Static
- `python -m compileall -q backend/app/core/config.py backend/tests/test_p0_3c_production_db_config.py` ✅ PASS

### Unit test config-only (focused)
Command (focused, no conftest DB fixtures):
- `$env:PYTHONPATH='backend'; python -m pytest backend/tests/test_p0_3c_production_db_config.py -q --noconftest`

Hasil: **8 passed**.

Kasus yang dibuktikan:
- production tanpa `DATABASE_URL` ditolak ✅
- production tanpa `DB_SSLMODE=require` ditolak ✅
- production dengan `sslmode` disabled ditolak ✅
- production dengan driver salah ditolak ✅
- production dengan URL psycopg3 + sslmode require diterima (config parse) ✅
- production tidak fallback ke `DB_*`/localhost ✅
- non-production fallback `DB_*` tetap bekerja ✅
- non-production `DATABASE_URL` + sslmode tetap bekerja ✅

### Keterbatasan
- Pytest full suite **tidak dijalankan**.
- Koleksi test normal repo memuat `backend/tests/conftest.py` yang punya guard/fixture DB; karena itu test ini dijalankan dengan `--noconftest` (aman, test tidak butuh DB).
- Tidak ada koneksi DB/SQL query/migration.

## 6) Langkah konfigurasi manual di Render (nanti, oleh Owner)
Untuk service production (reference: `render.production.yaml`):
- `APP_ENV=production`
- `DATABASE_URL=<Neon DIRECT production URL>` (secret, manual)
- `DB_SSLMODE=require`
- `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=0`, `DB_POOL_TIMEOUT_SECONDS=30`
- `SESSION_SECRET_KEY` / `CSRF_SECRET_KEY` (secret, manual)
- `ALLOWED_ORIGINS=https://finance.usafinance.my.id`
- OpenRouter tetap OFF (`OPENROUTER_API_KEY` kosong, `OPENROUTER_PRICING_VALIDATED=false`)

Jangan pakai pooled endpoint untuk migration awal. Jangan set nilai secret di repo/chat.

## 7) Konfirmasi
- Staging tidak berubah.
- Tidak ada database diakses.
- Tidak ada migration/bootstrap/seed.
- Tidak ada deployment/DNS/Cloudflare/Render changes.
- Tidak ada Git commit/push.
