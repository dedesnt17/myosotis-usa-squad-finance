# P0-1 — Production Configuration Preparation (Myosotis × USA Squad Finance)

Status: **PASS (configuration prep only, no deploy)**
Mode: read-only audit + config/example/doc creation only. No DB access, no migration, no pytest, no deploy, no DNS/Cloudflare/Render changes, no git commit/push, no OpenRouter activation.

## 1) Target arsitektur production (disetujui Owner)
- Frontend: Cloudflare Pages
- Frontend domain: `https://finance.usafinance.my.id`
- Backend: Render Web Service (FastAPI/Uvicorn)
- Backend domain: `https://api.usafinance.my.id`
- Database: PostgreSQL (production target terpisah; tidak disentuh pada P0-1)
- Sifat: internal USA Squad (bukan SaaS / multi-tenant)

## 2) Audit konfigurasi yang diperiksa (read-only)
Diperiksa:
- `render.yaml` (staging blueprint, tidak diubah)
- `.gitignore`, `backend/.gitignore`
- `.python-version`
- `requirements.txt`
- `backend/app/core/config.py`
- `backend/app/main.py`
- `frontend/package.json`
- `frontend/vite.config.ts`
- `frontend/src/lib/config/env.ts`
- `frontend/public/_redirects`
- Env example yang ada: `backend/.env.example`, `backend/.env.staging.example`, `frontend/.env.example`, `frontend/.env.staging.example`

Tidak diperiksa/ tidak dibaca isinya: `backend/.env` (dan file secret lain).

## 3) Temuan konfigurasi aktual (berdasarkan source code)
### Backend (FastAPI)
- Entrypoint: `backend/app/main.py` (`app = FastAPI(...)`, CORS middleware, `/health`, `/health/db`).
- Start command yang sesuai struktur repo: `cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT` (sudah dipakai di `render.yaml` staging).
- Port: mengikuti `$PORT` dari environment Render (bukan hardcoded).
- DB config (`backend/app/core/config.py`): mendukung `DATABASE_URL` (diprioritaskan) atau `DB_*`; `DB_SSLMODE` didukung; pool (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`).
- CORS: allowlist eksplisit dari `ALLOWED_ORIGINS` (CSV), wildcard `*` ditolak.
- CSRF/Origin: `backend/app/core/csrf.py` memvalidasi Origin + CSRF signed double-submit token. Di luar `local/test`, secret CSRF wajib ada (fail-closed). `CSRF_SECRET_KEY` fallback ke `SESSION_SECRET_KEY` bila CSRF key kosong (lihat `get_csrf_secret()`).
- Cookie secure: `Secure` aktif saat request HTTPS (`session_cookie_secure_in_https=True`); cocok untuk production HTTPS.
- OpenRouter: default/config ada, tapi runtime AI diblokir bila pricing belum tervalidasi (tetap OFF).

### Frontend (Vite/React SPA)
- API base URL dipakai dari `VITE_API_BASE_URL` (`frontend/src/lib/config/env.ts`), fallback local `http://localhost:8000`.
- Build Cloudflare Pages: `npm run build` = `tsc -b && vite build` (`frontend/package.json`).
- SPA routing: `frontend/public/_redirects` berisi `/* /index.html 200`.
- Vite config minimal (`frontend/vite.config.ts`) tanpa hardcoded secret.

## 4) File yang dibuat / diubah
### Dibuat
- `frontend/.env.production.example` (placeholder public config, API base URL production)
- `backend/.env.production.example` (placeholder env vars production, no secrets)
- `render.production.yaml` (referensi blueprint Render production; tidak menggantikan staging)
- `docs/P0_1_PRODUCTION_CONFIGURATION_PREPARATION.md` (dokumen ini)

### Diubah
- Tidak ada file existing yang diubah (termasuk `render.yaml` staging).

## 5) Konfigurasi production yang disiapkan
### Frontend (Cloudflare Pages) — contoh env
File: `frontend/.env.production.example`
- `VITE_API_BASE_URL=https://api.usafinance.my.id`

### Backend (Render) — contoh env
File: `backend/.env.production.example` (placeholder only; nilai asli diisi manual di Render Dashboard).

### Render production reference
File: `render.production.yaml`
- Service terpisah: `myosotis-usa-squad-api-production`
- Build: `pip install -r requirements.txt`
- Start: `cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check: `/health`
- `autoDeploy: false` (tidak memicu deploy otomatis)
- Env non-secret diset production-safe; secret diset `sync: false`

## 6) Environment variables (nama sesuai source code/config)
Sumber nama: `backend/app/core/config.py` (Pydantic Settings) + `frontend/src/lib/config/env.ts`.

### Frontend (Cloudflare Pages)
| Variable | Wajib | Nilai production yang disiapkan | Catatan |
|---|---:|---|---|
| `VITE_API_BASE_URL` | Ya | `https://api.usafinance.my.id` | Dipakai langsung oleh frontend untuk semua request API (`credentials: include`). |

### Backend (Render)
| Variable | Wajib | Contoh/placeholder | Catatan keamanan/operasional |
|---|---:|---|---|
| `APP_ENV` | Ya | `production` | Wajib bukan `local/test` agar behavior produksi/CSRF fail-closed berlaku benar. |
| `APP_TIMEZONE` | Disarankan | `Asia/Jakarta` | Default code juga sama; eksplisit lebih aman. |
| `APP_CURRENCY` | Disarankan | `IDR` | Sesuai scope saat ini. |
| `DATABASE_URL` | Ya | `__SET_IN_RENDER_DASHBOARD__` | Secret connection string production; isi manual di Render. Jangan commit/chat. |
| `DB_SSLMODE` | Disarankan/Ya utk Neon | `require` | Code mendukung; staging sudah pakai. |
| `DB_POOL_SIZE` | Disarankan | `2` | Default kecil untuk Render/Neon kecil. |
| `DB_MAX_OVERFLOW` | Disarankan | `0` | Sesuai staging/default konservatif. |
| `DB_POOL_TIMEOUT_SECONDS` | Disarankan | `30` | Sesuai default. |
| `SESSION_SECRET_KEY` | Ya | `__SET_IN_RENDER_DASHBOARD_STRONG_RANDOM__` | Secret; wajib manual. |
| `CSRF_SECRET_KEY` | Ya (sangat disarankan eksplisit) | `__SET_IN_RENDER_DASHBOARD_STRONG_RANDOM__` | Secret; code fallback ke session secret, tapi lebih baik dipisah eksplisit. |
| `ALLOWED_ORIGINS` | Ya | `https://finance.usafinance.my.id` | Harus eksplisit, tanpa wildcard. |
| `OPENROUTER_API_KEY` | Tidak (keep OFF) | kosong | Jangan diisi kecuali Owner setujui aktivasi AI berbayar. |
| `OPENROUTER_BASE_URL` | Opsional | `https://openrouter.ai/api/v1` | Default code sama. |
| `OPENROUTER_MODEL` | Tidak | kosong | Tetap kosong sampai evaluasi/approval. |
| `OPENROUTER_TIMEOUT_SECONDS` | Opsional | `20` | Batas timeout provider. |
| `OPENROUTER_MAX_RETRIES` | Opsional | `1` | Retry terbatas. |
| `OPENROUTER_APP_NAME` | Opsional | `Myosotis x USA Squad` | Metadata non-secret. |
| `OPENROUTER_SITE_URL` | Opsional | `https://finance.usafinance.my.id` | Metadata non-secret. |
| `OPENROUTER_PRICING_VALIDATED` | Wajib tetap `false` (saat ini) | `false` | Guard runtime: paid AI request diblokir bila belum tervalidasi. |
| `OPENROUTER_PRICING_SOURCE` | Tidak | kosong | Isi hanya saat pricing tervalidasi. |
| `OPENROUTER_PRICE_INPUT_IDR_PER_1M` | Tidak | kosong | Jangan tebak harga. |
| `OPENROUTER_PRICE_OUTPUT_IDR_PER_1M` | Tidak | kosong | Jangan tebak harga. |

**Variabel yang wajib diisi manual oleh Owner (secret/target-specific):**
- `DATABASE_URL` (production Postgres/Neon)
- `SESSION_SECRET_KEY`
- `CSRF_SECRET_KEY`
- (opsional nanti, hanya jika AI diaktifkan dengan approval) `OPENROUTER_API_KEY` + pricing validation fields

## 7) Pengaturan security production yang harus dipastikan (berdasarkan code)
- Gunakan HTTPS untuk frontend dan backend (cookie `Secure` aktif di HTTPS; Origin/CSRF production mengharuskan origin yang benar).
- `APP_ENV=production` (bukan `local`/`test`).
- `ALLOWED_ORIGINS` hanya `https://finance.usafinance.my.id` (tanpa wildcard, tanpa localhost).
- `SESSION_SECRET_KEY` dan `CSRF_SECRET_KEY` diisi nilai random kuat (berbeda), hanya di Render env.
- `DATABASE_URL` production hanya di Render env/secret store.
- Jangan aktifkan OpenRouter paid calls (`OPENROUTER_API_KEY` kosong, `OPENROUTER_PRICING_VALIDATED=false`).
- Jangan gunakan credential staging/DB main/test.

## 8) Konfigurasi Cloudflare Pages yang nantinya diperlukan (belum dieksekusi)
- Project type: Vite/React static build (SPA).
- Build command: `npm run build`
- Build output directory: `dist`
- Root directory: `frontend` (sesuai struktur repo)
- Environment variable: `VITE_API_BASE_URL=https://api.usafinance.my.id`
- SPA fallback: sudah ada `frontend/public/_redirects` (`/* /index.html 200`)
- Domain custom: `finance.usafinance.my.id` (DNS/Cloudflare setup menunggu Owner; tidak disentuh).

## 9) Konfigurasi Render yang nantinya diperlukan (belum dieksekusi)
- Buat service production terpisah (jangan pakai staging service untuk production).
- Gunakan `render.production.yaml` sebagai referensi manual (bukan auto-apply).
- Isi secret env (`DATABASE_URL`, `SESSION_SECRET_KEY`, `CSRF_SECRET_KEY`) manual di dashboard.
- Pastikan health check `/health` hijau setelah deploy (nanti, bukan P0-1).
- Jangan aktifkan auto-deploy tanpa keputusan Owner.

## 10) Hal yang masih menunggu keputusan Owner / blocker P0 berikutnya
1. Target database production yang aman (Neon project/branch/db name) + keputusan bootstrap owner produksi (script staging saat ini hardcoded `neondb`, tidak boleh dipakai untuk prod apa adanya).
2. Pembuatan/konfigurasi Render service production dan Cloudflare Pages project production (manual oleh Owner).
3. DNS/routing domain `finance.usafinance.my.id` dan `api.usafinance.my.id`.
4. Pengisian secret production di platform (tanpa dibagikan ke chat).
5. Eksekusi migrasi production pada DB production yang benar (butuh step terkontrol terpisah; tidak dilakukan di P0-1).

## 11) Konfirmasi keamanan
- Staging config tidak diubah (`render.yaml` tetap staging).
- Tidak ada secret asli ditulis ke file contoh.
- Tidak ada DB connection/migration/pytest DB.
- Tidak ada deploy, DNS, Cloudflare/Render setting change.
- Tidak ada git commit/push.
- Tidak ada OpenRouter activation / transaksi historis / perubahan schema/data user.
