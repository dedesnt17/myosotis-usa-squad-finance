# PHASE D0 — Deployment Readiness Audit (Read-Only)

**Project:** Myosotis x USA Squad (`C:\USA FINANCE x Myosotis\Myosotis-USA-Squad`)  
**Date:** 2026-12-19 (local audit)  
**Status:** READ-ONLY audit selesai. Tidak ada deploy, tidak ada perubahan source code/config/.env/DB, tidak ada pembuatan resource provider, tidak ada migration/bootstrap.

## Target arsitektur (sesuai instruksi Owner)
- Frontend: Cloudflare Pages
- Frontend domain: `https://finance.usafinance.my.id`
- Backend: Render (FastAPI)
- API domain: `https://api.usafinance.my.id`
- Database: Neon PostgreSQL (staging terpisah)

## Batasan audit / evidence
- Audit berbasis inspeksi repository lokal + dokumen + verifikasi runtime lokal sebelumnya (C2-B baseline).
- Tidak ada akses ke dashboard Cloudflare/Render/Neon nyata; bagian provider = checklist konfigurasi yang dibutuhkan.
- DB utama `myosotis_usa_squad` tidak disentuh. Tidak ada query tulis.

---

## 1) Ringkasan eksekutif

**Kesimpulan:** Secara *code-level*, repo **mendekati siap** untuk deployment staging dengan arsitektur Cloudflare Pages + Render + Neon, tetapi **belum boleh deploy** sebelum blocker konfigurasi/staging di bawah diselesaikan.

### Siap (code/config foundation)
- Frontend React/Vite SPA punya build script, output `dist`, dan fallback SPA (`public/_redirects`).
- Backend FastAPI punya health endpoints, CORS allowlist eksplisit, session HttpOnly + CSRF double-submit + Origin validation untuk endpoint auth/user management/AI.
- Config backend mendukung `DATABASE_URL` + `DB_SSLMODE` + pool konservatif (`pool_pre_ping`) untuk Neon/Render.
- Alembic env membaca URL dari settings (`app.core.config`) sehingga cocok untuk managed Postgres.
- Ada CLI bootstrap Owner lokal yang guarded untuk test DB; pola safety-nya jelas (tapi perlu prosedur staging-equivalent yang aman).

### Belum siap / blocker sebelum deploy staging
1. **Belum ada definisi deploy Render/Pages yang eksplisit di repo** (tidak ada `render.yaml`, Procfile, Dockerfile, instruksi deploy resmi). Risiko salah start command/working dir/env.
2. **Env produksi/staging belum disiapkan**: `SESSION_SECRET_KEY`/`CSRF_SECRET_KEY` wajib di non-local; `ALLOWED_ORIGINS` harus mencakup `https://finance.usafinance.my.id`; `VITE_API_BASE_URL` harus `https://api.usafinance.my.id`.
3. **DB staging Neon belum ada / belum diverifikasi** (oleh desain; belum dibuat). Migration + bootstrap Owner untuk staging DB belum dijalankan.
4. **CORS/CSRF/same-site untuk subdomain belum diuji di HTTPS nyata**. Code terlihat kompatibel (SameSite=Lax, host-only cookie, CSRF token di response body), tapi perlu smoke test staging.
5. **Gap keamanan pre-existing:** endpoint finance mutation (`/api/v1/finance/*` POST/PATCH aksi) belum memakai Origin+CSRF seperti auth/users/ai (RBAC Owner-only tetap ada). Ini risiko sebelum expose publik.
6. **Seed data agent AI belum terjamin**: runtime AI mewajibkan row agent aktif (`ran/char/racha`) ada di tabel `agents`; tidak ditemukan migration/seed script untuk data agent. AI Workspace bisa error "agent unavailable" pada DB kosong.
7. **Observability/operasional minimal belum lengkap**: logging/monitoring/rate-limit in-memory only, no deployment health checks/config docs.

---

## 2) Audit frontend (Cloudflare Pages)

### Evidence
- `frontend/package.json`
  - build: `tsc -b && vite build`
  - dev/preview: Vite port 3000
  - deps: React 19, React Router 7, Vite 7, TS 5
- `frontend/vite.config.ts`: dev/preview localhost:3000; no build base custom.
- `frontend/src/lib/config/env.ts`: `VITE_API_BASE_URL` default `http://localhost:8000` (fallback).
- `frontend/src/lib/api/client.ts`: `fetch(..., { credentials: "include" })`; JSON; CSRF header `X-CSRF-Token` untuk mutation; map error aman.
- `frontend/src/lib/api/csrf.ts` + `auth.ts` + `lib/auth/AuthContext.tsx`: bootstrap CSRF via body response (`/api/v1/auth/csrf` pre-auth, `/api/v1/auth/csrf/session` authenticated), simpan token di memory; cookie dipakai browser untuk SameSite flow.
- `frontend/public/_redirects`: `/* /index.html 200` (SPA fallback) — cocok untuk Cloudflare Pages.
- `frontend/index.html`: entry SPA standar.
- `frontend/.env.example`: hanya `VITE_API_BASE_URL`.

### Kesiapan
- **Build Pages:** SIAP secara teknis.
  - Project root: `frontend`
  - Build command: `npm ci && npm run build` (disarankan `npm ci` untuk deterministic)
  - Output dir: `dist`
  - Node: gunakan LTS kompatibel Vite 7 (disarankan Node 20/22; perlu dipin di Pages).
- **SPA routing:** SIAP (`_redirects` ada).
- **API base URL:** SIAP di code, tapi **butuh env Pages** `VITE_API_BASE_URL=https://api.usafinance.my.id`.

### Risiko / catatan
- Fallback default ke `http://localhost:8000` aman untuk dev, tapi di produksi env wajib diset benar (jangan bergantung fallback).
- Tidak ada file env produksi; jangan commit secret (tidak ada secret frontend saat ini).
- Perlu pastikan Pages build memakai Node version yang didukung dependency.

---

## 3) Audit backend (Render / FastAPI)

### Evidence
- `requirements.txt` (root): FastAPI 0.168.1, uvicorn 0.57.0, SQLAlchemy 2.1.10, psycopg 3.3.10 (+binary), alembic 1.20.1, pydantic-settings 2.16.4, argon2-cffi 25.1.0, httpx di dev.
- `backend/app/main.py`: FastAPI app, CORS middleware explicit allowlist dari settings + default localhost fallback; routers auth/dashboard/finance/ai/users; `/health` dan `/health/db`.
- `backend/app/core/config.py`: `DATABASE_URL` prioritas, fallback DB_*; validasi driver; `DB_SSLMODE`; pool settings; allowed origins parser (menolak wildcard); secrets via env.
- `backend/app/core/database.py`: SQLAlchemy engine `pool_pre_ping=True`, pool konservatif.
- `backend/alembic/*`: revisions sampai `0005_f2_user_mgmt_schema`.
- `.python-version`: `3.12`.
- Tidak ada `Dockerfile`, `render.yaml`, `Procfile`, start script deploy.

### Kesiapan
- **Runtime app:** SIAP (uvicorn + FastAPI). Entry point: `app.main:app` (working dir `backend`).
- **Health checks:** SIAP (`/health`, `/health/db`).
- **Dependency untuk Neon/Postgres:** SIAP (`psycopg[binary]`, `DATABASE_URL`, SSL mode support).

### Gap deploy Render
- Tidak ada manifest deploy. Perlu diset manual di Render:
  - Root directory: repo root atau `backend` (lebih aman `backend` + sesuaikan command); atau root repo dengan command `cd backend && ...`
  - Build command: `pip install -r requirements.txt` (jika root) / setara
  - Start command: `cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT` (contoh; verifikasi di Render)
  - Python version: 3.12 (sesuai `.python-version`)
- Perlu memastikan `PYTHONPATH`/working dir benar karena imports `app.*` mengasumsikan `backend` di sys.path.
- `ALLOWED_ORIGINS` default mengandung localhost; di staging harus di-override env agar hanya domain yang dibutuhkan (minimal `https://finance.usafinance.my.id`).

---

## 4) Env vars / secrets yang dibutuhkan

### Backend (Render/secret env) — minimal staging
- `APP_ENV=staging` (atau nilai non-local yang dipilih; penting karena CSRF secret fail-closed saat non-local)
- `APP_TIMEZONE=Asia/Jakarta`
- `APP_CURRENCY=IDR`
- `DATABASE_URL=<Neon staging connection string>` (**secret**)
- `DB_SSLMODE=require` (atau pastikan sslmode ada di URL; jangan double-conflict tanpa cek)
- `SESSION_SECRET_KEY=<random kuat>` (**secret, wajib non-local**)
- `CSRF_SECRET_KEY=<random kuat>` (**secret, direkomendasikan terpisah**)
- `ALLOWED_ORIGINS=https://finance.usafinance.my.id` (tambahkan localhost hanya jika memang perlu)
- `DB_POOL_SIZE=2` (default sudah konservatif)
- `DB_MAX_OVERFLOW=0`
- `DB_POOL_TIMEOUT_SECONDS=30`

### Backend AI/OpenRouter (tetap OFF sampai approval)
- `OPENROUTER_API_KEY` kosong
- `OPENROUTER_MODEL` kosong / belum diaktifkan
- `OPENROUTER_PRICING_VALIDATED=false`
- `OPENROUTER_SITE_URL=https://finance.usafinance.my.id` (opsional, non-secret)
- `OPENROUTER_APP_NAME=Myosotis x USA Squad`

### Frontend (Cloudflare Pages env)
- `VITE_API_BASE_URL=https://api.usafinance.my.id`

### Catatan keamanan env
- Jangan commit `.env` nyata. `.env.example` sudah ada dan aman (placeholder).
- Jangan masukkan `DATABASE_URL`/secret ke docs/log/chat.

---

## 5) Auth / CORS / CSRF / cookie / session untuk subdomain

### Evidence utama
- `backend/app/core/security_settings.py`: cookie session `myosotis_session` HttpOnly, SameSite=`lax`, Secure saat HTTPS, Path `/`, TTL 12 jam. CSRF cookie `myosotis_csrf` non-HttpOnly (double submit) SameSite `lax`.
- `backend/app/core/csrf.py`: Origin wajib untuk mutation (`validate_origin`), exact-origin normalization; signed CSRF token HMAC; purpose pre-auth/authenticated; session-bound untuk authenticated.
- `backend/app/api/v1/auth.py`: login validasi Origin+CSRF pre-auth; logout validasi Origin+CSRF authenticated; `/csrf/session` untuk bootstrap authenticated cross-origin safely; session cookie HttpOnly.
- `frontend/src/lib/api/*`: pakai `credentials: "include"`, ambil token dari response body, kirim `X-CSRF-Token`.

### Penilaian untuk `finance.usafinance.my.id` -> `api.usafinance.my.id`
- **Same-site (beda subdomain, scheme sama HTTPS):** cocok dengan `SameSite=Lax` untuk top-level/navigasi dan cookie dikirim pada same-site request context browser modern; namun implementasi bergantung perilaku browser untuk fetch cross-origin same-site. Desain ini **perlu smoke test HTTPS staging**.
- **CORS:** perlu `ALLOWED_ORIGINS` tepat domain frontend HTTPS. `allow_credentials=True` sudah benar; wildcard ditolak (bagus).
- **CSRF:** double-submit + Origin check adalah kontrol yang baik. Token bootstrap via endpoint `/api/v1/auth/csrf/session` membantu reload.
- **Cookie domain:** saat ini host-only (tidak set Domain) — aman dan sesuai untuk `api.usafinance.my.id` saja.

### Risiko
- Login CSRF awal bergantung cookie pre-auth yang diset oleh `GET /api/v1/auth/csrf`. Ini harus diuji di staging HTTPS cross-subdomain.
- Jika frontend/backed tidak dianggap same-site oleh browser dalam skenario tertentu, cookie bisa tidak terkirim. Mitigasi desain sudah ada (bootstrap endpoint + token in body) tapi cookie tetap diperlukan untuk double-submit.
- `APP_ENV` non-local tanpa secret akan membuat CSRF gagal (fail-closed) — ini blocker konfigurasi, bukan bug code.

---

## 6) Database / migration / bootstrap staging

### Evidence
- Alembic revisions: 0001..0005 (termasuk `0005_f2_user_mgmt_schema`).
- `alembic/env.py` pakai `settings.build_database_url()` (mendukung `DATABASE_URL`).
- `backend/scripts/bootstrap_owner.py`: guarded ketat tapi **hanya untuk `myosotis_usa_squad_test`** (hardcoded). Tidak bisa dipakai untuk staging Neon baru tanpa perubahan prosedur/script terpisah (butuh approval Owner).
- Tidak ditemukan script seed agent (`ran/char/racha`) di `backend/scripts` atau migration data.

### Kesiapan staging DB
- **Schema migration:** SIAP secara teknis (alembic ada). Belum dijalankan ke staging DB.
- **Owner bootstrap staging:** **BELUM SIAP**. Script existing sengaja menolak selain test DB. Perlu keputusan Owner: buat script/prosedur staging terpisah yang sama ketatnya (DB target eksplisit, konfirmasi ganda, no secret output).
- **AI agent rows:** **RISIKO/BLOCKER fungsional AI**. Tabel `agents` dibuat oleh migration awal, tapi data row agent aktif tidak terlihat disiapkan otomatis. Sebelum test AI workspace di staging, perlu verifikasi/insert data agent yang disetujui (tanpa menyentuh main DB).

### Aturan safety (wajib)
- Jangan pakai `myosotis_usa_squad` (main).
- Staging Neon harus DB/branch terpisah.
- Jangan import transaksi historis/dummy/fake opening balance.

---

## 7) Temuan keamanan & deployment blockers

### Blocker (harus dibereskan sebelum deploy staging publik)
1. **Render deploy spec belum ada** (start command/working dir/env tidak terdokumentasi di repo).
2. **Staging secrets/env belum ditentukan/diset** (`SESSION_SECRET_KEY`, `CSRF_SECRET_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `VITE_API_BASE_URL`).
3. **Neon staging DB belum dibuat + migration belum dijalankan + Owner belum di-bootstrap**.
4. **Prosedur bootstrap Owner untuk staging belum ada** (script existing test-only).
5. **Smoke test HTTPS cross-subdomain auth/CSRF/cookie belum dilakukan**.

### Risiko tinggi / perlu keputusan
- **Finance mutation endpoints belum pakai Origin+CSRF validation** (hanya RBAC auth). Karena Owner-only, risiko lebih kecil, tapi tetap gap untuk defense-in-depth.
- **Agent AI rows mungkin kosong** pada DB baru -> AI workspace gagal.
- **Login rate limiter in-memory** (reset saat restart/scale) — cukup untuk staging awal, bukan proteksi kuat produksi.
- **`backend/.env` ada lokal** dan berisi password DB lokal; sudah di-ignore oleh gitignore, tapi pastikan tidak pernah dipublish. (Tidak dibaca isinya di laporan ini selain keberadaan.)

### Risiko sedang/rendah
- Tidak ada security headers eksplisit tambahan (CSP/HSTS) di app; Cloudflare/Pages bisa bantu sebagian.
- Tidak ada endpoint/versioned deploy metadata.
- Pydantic/Starlette deprecation warning (diketahui dari test sebelumnya, non-blocking).
- Python lokal 3.15 dipakai dev, target 3.12 dipin (baik), tapi perlu konsisten di Render.

---

## 8) Kesiapan komponen (ringkas)

| Komponen | Status | Catatan |
|---|---|---|
| Frontend build (Vite) | SIAP | `npm run build`, dist output |
| SPA routing Pages | SIAP | `_redirects` ada |
| Frontend env staging | BELUM | perlu `VITE_API_BASE_URL=https://api.usafinance.my.id` |
| Backend app runtime | SIAP | FastAPI+uvicorn, `/health`, `/health/db` |
| Backend deploy manifest | BELUM | tidak ada render.yaml/Procfile/Dockerfile |
| CORS allowlist | SIAP (code) | perlu env origin staging yang benar |
| CSRF/Origin auth/users/AI | SIAP (code) | perlu smoke test HTTPS subdomain |
| CSRF/Origin finance mutations | GAP | RBAC ada, CSRF/Origin belum konsisten |
| Session cookie settings | SIAP | HttpOnly, SameSite=Lax, Secure on HTTPS |
| DB config Neon (DATABASE_URL/SSL/pool) | SIAP (code) | butuh env staging nyata |
| Alembic migrations | SIAP (code) | belum dijalankan di staging DB |
| Owner bootstrap staging | BELUM | script existing test-DB only |
| AI agent seed data | BELUM JELAS | perlu verifikasi row `ran/char/racha` |
| OpenRouter real | OFF (aman) | jangan aktifkan |
| Observability/logging | MINIMAL | cukup untuk staging awal |

---

## 9) Urutan kerja sebelum deployment (disarankan, butuh approval per fase)

### D0-A (dokumen/keputusan, no infra)
1. Kunci keputusan staging: Render service name/region, Neon project/branch/DB name, secret owner.
2. Tentukan start/build command Render final (repo root vs backend dir) dan Node version Pages.
3. Tentukan prosedur bootstrap Owner staging yang aman (script baru guarded ATAU SQL/manual procedure yang di-approve; tanpa secret di chat/log).

### D0-B (buat resource staging, Owner-only action; belum deploy app)
4. Buat Neon staging DB terpisah (bukan main). Catat connection string secara aman.
5. Buat Render web service (tanpa auto-deploy publik dulu jika perlu) + env vars.
6. Buat Cloudflare Pages project + env var `VITE_API_BASE_URL`.

### D0-C (schema + bootstrap staging)
7. Jalankan Alembic upgrade ke head pada **staging DB saja** (preflight DB identity wajib).
8. Verifikasi/siapkan data agent aktif yang dibutuhkan runtime AI (jika diputuskan perlu).
9. Bootstrap 1 Owner aktif di staging DB dengan prosedur aman (password hidden).

### D0-D (deploy + smoke test)
10. Deploy backend Render; cek `/health` dan `/health/db`.
11. Deploy frontend Pages; cek load/login.
12. Smoke test HTTPS: login, `/me`, CSRF session bootstrap, logout, User Management, Finance page load (Owner), AI workspace behavior (harus tetap blocked karena pricing not validated), CORS/Origin.
13. Catat hasil dan blocker; jangan aktifkan OpenRouter real.

---

## 10) Estimasi kebutuhan konfigurasi provider

### Cloudflare Pages
- Type: static SPA
- Root dir: `frontend`
- Build: `npm ci && npm run build`
- Output: `dist`
- Env: `VITE_API_BASE_URL=https://api.usafinance.my.id`
- Custom domain: `finance.usafinance.my.id`
- Catatan: pastikan HTTPS aktif; SPA fallback sudah ada.

### Render (backend)
- Type: Web Service (Python)
- Runtime: Python 3.12
- Root/Workdir: `backend` (disarankan)
- Build: `pip install -r ../requirements.txt` (jika root backend) atau `pip install -r requirements.txt` (jika root repo)
- Start: `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check path: `/health`
- Env: lihat bagian Env vars.
- Instance: 1 small/free instance cukup untuk staging awal (pool DB sudah konservatif).

### Neon PostgreSQL (staging)
- 1 DB/branch terpisah khusus staging
- SSL required (`sslmode=require`)
- Simpan `DATABASE_URL` sebagai secret
- Jalankan migration Alembic ke head sebelum app dipakai
- Jangan konekkan ke DB main

---

## 11) Rekomendasi minimum sebelum Owner approve deployment

Prioritas paling aman:
1. Tambah dokumen runbook deploy staging (command/env/checklist) tanpa secret.
2. Putuskan & siapkan prosedur bootstrap Owner staging (aman, testable, no secret).
3. Konfirmasi strategi data `agents` untuk DB baru.
4. Pertimbangkan patch kecil defense-in-depth: tambah Origin+CSRF ke finance mutation endpoints (butuh approval code change terpisah).
5. Setelah infra siap, jalankan staging smoke test dengan akun Owner staging.

## Status akhir
- Audit: **COMPLETE (read-only)**
- Deploy: **NOT STARTED / NOT APPROVED**
- Code/config/env/DB: **NO CHANGES**
