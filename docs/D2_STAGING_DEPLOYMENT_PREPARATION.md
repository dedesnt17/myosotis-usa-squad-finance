# D2 — Staging Deployment Preparation

**Project:** Myosotis x USA Squad (`C:\USA FINANCE x Myosotis\Myosotis-USA-Squad`)  
**Date:** 2026-12-19  
**Phase:** D2 (Staging Deployment Preparation)  
**Status:** **PARTIAL** (repo/config/docs prepared for D3; no cloud/DNS/deploy/DB actions; some blockers remain)

## Tujuan
Menyiapkan repository agar siap memasuki D3 (Staging Infrastructure Setup) dengan konfigurasi terdokumentasi, aman, dan reproducible, tanpa membuat resource cloud, tanpa deploy, tanpa DNS, tanpa sentuh DB.

## Arsitektur staging (target)
- Frontend: Cloudflare Pages
- Frontend domain: `https://finance.usafinance.my.id`
- Backend: Render (FastAPI + Uvicorn)
- Backend domain: `https://api.usafinance.my.id`
- Database: Neon PostgreSQL **staging terpisah** (bukan production/main/test)

Production dan staging harus terpisah (DB terpisah, env terpisah, secrets terpisah).

## A. Audit konfigurasi (hasil)

### Frontend
- Build command ada: `npm ci && npm run build` (sesuai target; `package.json` punya `build` = `tsc -b && vite build`).
- Output Vite default `dist` (sesuai Cloudflare Pages).
- SPA fallback ada: `frontend/public/_redirects` berisi `/* /index.html 200`.
- `VITE_API_BASE_URL` dibaca dari env (`frontend/src/lib/config/env.ts`) dengan fallback lokal `http://localhost:8000` untuk dev.

### Backend
- Python target dipin `3.12` (`.python-version`).
- Entrypoint FastAPI: `app.main:app` (`backend/app/main.py`).
- Start command staging (Render) disiapkan: `cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Health checks tersedia: `/health` dan `/health/db`.
- Alembic tersedia (`backend/alembic/*`, head saat ini `0005_f2_user_mgmt_schema`) dan pakai config DB dari `app.core.config` (`backend/alembic/env.py`).
- CORS explicit allowlist (tanpa wildcard) dari `ALLOWED_ORIGINS` (`backend/app/main.py`, `backend/app/core/config.py`).
- CSRF/Origin protection sudah ada untuk auth/users/AI/finance mutasi (D1). Cookie session HttpOnly SameSite=Lax, Secure saat HTTPS.

### Catatan keamanan penting (tidak diubah untuk “memaksa deploy”)
- `SESSION_SECRET_KEY` / `CSRF_SECRET_KEY` wajib tersedia untuk mode non-local (fail-closed di CSRF). Staging harus set secrets.
- `ALLOWED_ORIGINS` harus exact origin HTTPS staging (`https://finance.usafinance.my.id`), tanpa wildcard.
- OpenRouter tetap OFF (default/pricing guard). Tidak ada aktivasi OpenRouter.

## B. Deployment manifests / config yang disiapkan

### Dibuat
- `render.yaml` (Render Blueprint, staging-safe defaults)
  - `autoDeploy: false` (manual control)
  - build: `pip install -r requirements.txt`
  - start: `cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - health: `/health`
  - env vars dideklarasikan (secrets `sync: false`, tanpa nilai rahasia)
  - OpenRouter tetap non-aktif (`OPENROUTER_PRICING_VALIDATED=false`, key kosong)

### Sudah ada / dipakai
- `frontend/public/_redirects` (SPA fallback Cloudflare Pages)
- `.python-version` (Python 3.12)

### Tidak dibuat (tidak perlu saat ini)
- Dockerfile / container config
- workflow CI/CD deploy otomatis

## C. Staging environment templates (tanpa secret)

### Dibuat
- `backend/.env.staging.example` (template backend staging, placeholder saja)
- `frontend/.env.staging.example` (template frontend staging)

### Env vars backend yang benar-benar dibaca source code (ringkas)
Dari `backend/app/core/config.py` / `backend/app/main.py`:
- App: `APP_ENV`, `APP_TIMEZONE`, `APP_CURRENCY`, `APP_NAME` (opsional)
- DB: `DATABASE_URL` (preferred), atau `DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD`, `DB_SSLMODE`
- Pool: `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`
- Security: `SESSION_SECRET_KEY`, `CSRF_SECRET_KEY`, `ALLOWED_ORIGINS`
- OpenRouter (tetap OFF): `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL`, `OPENROUTER_TIMEOUT_SECONDS`, `OPENROUTER_MAX_RETRIES`, `OPENROUTER_APP_NAME`, `OPENROUTER_SITE_URL`, `OPENROUTER_PRICING_VALIDATED`, `OPENROUTER_PRICING_SOURCE` (+ optional pricing fields)

### Env vars frontend
- `VITE_API_BASE_URL` (dipakai `frontend/src/lib/config/env.ts`)

### Nilai staging target (wajib, tanpa secret)
- Backend: `APP_ENV=staging`, `DB_SSLMODE=require`, `ALLOWED_ORIGINS=https://finance.usafinance.my.id`
- Frontend: `VITE_API_BASE_URL=https://api.usafinance.my.id`
- Secrets (`DATABASE_URL` kredensial, `SESSION_SECRET_KEY`, `CSRF_SECRET_KEY`) **hanya** di secret manager Render/Cloudflare, bukan di repo.

## D. Staging Owner bootstrap procedure (aman, fail-closed)

### Temuan audit
- Script existing `backend/scripts/bootstrap_owner.py` **sengaja hard-bound ke test DB** `myosotis_usa_squad_test` dan menolak target lain / menolak `DATABASE_URL` override. Ini aman untuk C2, tapi **tidak bisa dipakai untuk staging**.
- Runtime app tidak punya bootstrap otomatis saat startup (bagus).

### Prosedur yang disiapkan untuk D3 (manual, aman) — desain
Karena script staging belum diimplementasikan (dan butuh guard identitas staging yang eksplisit), D3 harus memakai prosedur manual yang diapprove, dengan prinsip berikut:

1. **Preflight wajib (read-only):**
   - Pastikan target adalah Neon staging DB yang baru/terpisah (bukan `myosotis_usa_squad`, bukan `myosotis_usa_squad_test`).
   - Verifikasi identitas DB via SQL: `SELECT current_database();` dan host/endpoint Neon staging (catat tanpa credential).
   - Verifikasi Alembic revision = head `0005_f2_user_mgmt_schema`.
2. **Cek tidak ada owner aktif:**
   - `SELECT COUNT(*) FROM users WHERE role='owner' AND is_active=TRUE;` harus 0.
3. **Buat Owner (manual, controlled):**
   - Jalankan proses one-off lokal/operasional yang aman (bukan endpoint publik), dengan password diinput hidden (tidak di-log).
   - Password di-hash Argon2id (konsisten dengan app) dan insert user role `owner`, `is_active=true`.
   - Tulis audit log `user.bootstrap_owner_created` (tanpa password/hash/secret).
4. **Post-check:**
   - Tepat 1 active owner.
   - Bisa login di staging, lalu ganti/prosedur kredensial sesuai kebijakan Owner.

### Blocker (belum siap otomatis)
- Belum ada `bootstrap_owner_staging` script yang fail-closed untuk Neon staging (butuh mekanisme identitas target yang eksplisit, mis. env `EXPECTED_DB_NAME`/`EXPECTED_DB_HOST` + konfirmasi ganda + larangan protected DB). **Jangan pakai script test DB.**

## E. AI agent seed readiness (`ran`, `char`, `racha`)

### Temuan audit
- Schema `agents` dibuat di migration `0001_phase1_identity_audit` (kolom/key constraint mendukung `ran/char/racha`) **tetapi tidak ada seed data row agent** di migration.
- Runtime AI (`backend/app/services/ai_runtime_service.py`) mewajibkan row agent aktif ada di tabel `agents` (`_resolve_agent` -> jika tidak ada/aktif: error `Agent is not available`). Tidak ada auto-create silent.
- Permission/prompt mapping untuk `ran/char/racha` sudah ada di code.

### Dampak
- Pada DB staging baru yang hanya dimigrasi (tanpa seed agent), endpoint AI workspace kemungkinan gagal "agent unavailable" sampai row agent dibuat.

### Readiness (saat ini)
- **Belum siap otomatis** untuk staging baru.
- Diperlukan langkah D3 yang diapprove: insert/seed 3 row agent (`ran`, `char`, `racha`) secara aman (idempotent, tanpa hapus data, tanpa OpenRouter call) setelah verifikasi DB staging.

### Guardrails
- Tidak ada OpenRouter real usage.
- Tidak perlu API key untuk menyiapkan DB/seed agent.
- Seed harus additive/idempotent saja (no truncate/delete/reset).

## F. Runbook D3 (staging) — urutan kerja + verifikasi + rollback

> D3 hanya setelah Owner instruksi eksplisit. Semua aksi cloud/DB hanya pada resource staging terpisah.

### 1. Buat Neon staging database terpisah
- Buat project/branch/database Neon khusus staging.
- **Verifikasi:** nama DB/endpoint jelas staging; bukan `myosotis_usa_squad` / `myosotis_usa_squad_test`.
- **Rollback:** hapus resource staging yang salah (hanya jika yakin itu staging baru dan kosong); jangan sentuh DB lain.

### 2. Siapkan Render backend service (staging)
- Pakai `render.yaml` sebagai referensi (atau input manual). `autoDeploy=false`.
- Region dekat Neon/Singapore jika tersedia.
- **Verifikasi:** service menunjuk repo/branch yang benar; start command sesuai.
- **Rollback:** suspend/delete service staging saja.

### 3. Set backend env vars (Render secrets/env)
- Set semua env wajib (lihat template `backend/.env.staging.example`).
- Pastikan `APP_ENV=staging`, `ALLOWED_ORIGINS=https://finance.usafinance.my.id`, `DB_SSLMODE=require`.
- Set secrets kuat random untuk `SESSION_SECRET_KEY` dan `CSRF_SECRET_KEY`.
- `OPENROUTER_*` tetap OFF.
- **Verifikasi:** tidak ada secret di repo/log; origin exact.
- **Rollback:** revert env vars ke nilai staging sebelumnya.

### 4. Jalankan migration ke staging DB (manual, explicit)
- Jalankan Alembic upgrade ke head **hanya** pada Neon staging (preflight `current_database()` wajib).
- **Verifikasi:** revision = `0005_f2_user_mgmt_schema`; tabel terbentuk.
- **Rollback:** jangan downgrade otomatis. Jika migration gagal, stop; snapshot/log error; perbaiki di fase terpisah.

### 5. Bootstrap Owner staging (manual, aman)
- Ikuti prosedur Section D (fail-closed). Jangan pakai script test DB.
- **Verifikasi:** tepat 1 active owner; login berhasil; audit log tercatat.
- **Rollback:** jika salah target DB terdeteksi sebelum write, stop. Jika write sudah terjadi di staging salah (harus dicegah), lakukan koreksi manual terbatas hanya pada DB staging yang benar-benar ditarget (dengan approval).

### 6. Siapkan Cloudflare Pages (frontend)
- Root `frontend`, build `npm ci && npm run build`, output `dist`.
- Env `VITE_API_BASE_URL=https://api.usafinance.my.id`.
- **Verifikasi:** build sukses; preview/staging URL load.
- **Rollback:** rollback ke deployment Pages sebelumnya.

### 7. Custom domains + DNS
- `finance.usafinance.my.id` -> Pages
- `api.usafinance.my.id` -> Render
- **Verifikasi:** HTTPS valid, DNS resolve benar.
- **Rollback:** revert DNS record ke nilai sebelumnya.

### 8. CORS/CSRF/cookie/session verification config
- Pastikan `ALLOWED_ORIGINS` hanya origin staging yang benar.
- Pastikan frontend pakai HTTPS API URL.
- **Verifikasi:** preflight CORS, cookie set, login/logout/CSRF session bootstrap.
- **Rollback:** revert env origin.

### 9. Health checks
- `GET https://api.usafinance.my.id/health` = 200
- `GET https://api.usafinance.my.id/health/db` = 200 (setelah DB siap)
- **Rollback:** jangan buka akses publik lebih lanjut jika health/db gagal.

### 10. Staging verification (smoke)
- Login Owner, `/me`, refresh, logout.
- User management page (Owner only).
- Finance page load (Owner) dan 1 flow aman non-produksi jika diapprove.
- AI workspace: pastikan aman (OpenRouter OFF) / tampil error aman sesuai policy.
- **Rollback:** disable deployment staging / revert ke build sebelumnya.

## G. Validasi aman yang dijalankan (D2)
- Static review konfigurasi frontend/backend/env/alembic/auth/csrf/bootstrap/AI seed path.
- Python compile check: `python -m compileall -q backend\app backend\scripts` (PASS).
- Pembuatan template/manifest dokumen lokal.
- **Tidak** menjalankan full pytest suite.
- **Tidak** menjalankan migration/bootstrap/DB command.
- **Tidak** menjalankan frontend build (tidak diminta; bisa dijalankan di D3/CI), tapi config build sudah diaudit.

## H. Blocker / risiko tersisa untuk D3
1. **Bootstrap Owner staging belum ada script aman siap pakai** (script existing test-DB only). Perlu prosedur/script staging-specific fail-closed (approval Owner).
2. **Seed agent `ran/char/racha` belum otomatis** setelah migration; AI workspace bisa "agent unavailable" di staging baru.
3. **Belum ada smoke test HTTPS staging nyata** untuk cookie/CSRF/CORS cross-subdomain.
4. **Finance endpoints masih tanpa CSRF/Origin?** (sudah diperbaiki di D1 source; perlu dipastikan deploy memakai source terbaru).
5. Render build/start command perlu diverifikasi saat D3 karena repo layout (root + `backend/`); `render.yaml` disiapkan konservatif tapi harus divalidasi di staging.
6. Secret management/rotasi untuk staging harus dilakukan manual di provider (tanpa commit).

## I. File dibuat/diubah (D2)
- `render.yaml` (baru)
- `backend/.env.staging.example` (baru)
- `frontend/.env.staging.example` (baru)
- `docs/D2_STAGING_DEPLOYMENT_PREPARATION.md` (baru)

Tidak ada perubahan runtime logic aplikasi, tidak ada perubahan `.env`, tidak ada perubahan DB.

## Konfirmasi safety
- `myosotis_usa_squad` **tidak disentuh**.
- `myosotis_usa_squad_test` **tidak disentuh**.
- Tidak ada migration/bootstrap/cleanup/reset/pytest terhadap DB terlindungi.
- Tidak ada resource cloud dibuat.
- Tidak ada DNS/deployment.
- Tidak ada OpenRouter real usage / API key baru.
