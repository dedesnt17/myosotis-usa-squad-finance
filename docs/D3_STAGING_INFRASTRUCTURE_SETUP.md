# D3 — Staging Infrastructure Setup

**Project:** Myosotis x USA Squad (`C:\USA FINANCE x Myosotis\Myosotis-USA-Squad`)  
**Date:** 2026-12-19  
**Phase:** D3 (Staging Infrastructure Setup)  
**Status:** **BLOCKED / PARTIAL (local prep only)**

## Ringkasan eksekutif
D3 **diotorisasi Owner**, tetapi eksekusi pembuatan resource cloud **tidak dapat diselesaikan dari environment ini** karena akses provider yang dibutuhkan untuk Neon/Render/DNS tidak tersedia secara terverifikasi. Tidak ada resource cloud yang dibuat. Tidak ada DNS yang diubah. Tidak ada deployment dilakukan. Tidak ada database yang dimigrasi/bootstrap/di-seed.

Yang berhasil diselesaikan: audit source, pembuatan script staging-safe (Owner bootstrap + agent seed) lokal, verifikasi compile/help, audit akses tool/provider lokal, dan dokumentasi blocker + runbook eksekusi manual.

## 1) Target arsitektur (tetap)
- Frontend: Cloudflare Pages — `https://finance.usafinance.my.id`
- Backend: Render — `https://api.usafinance.my.id`
- Database: Neon PostgreSQL staging terpisah
- Nama DB staging yang direncanakan: `myosotis_usa_squad_staging` (**belum dibuat/diverifikasi di Neon**)
- Internal-only USA Squad (tanpa multi-tenancy)

## 2) Preflight akses provider / tool (fakta)

### Tersedia
- `wrangler` CLI terpasang (v4.166.0) dan **OAuth login aktif** (Cloudflare account terdeteksi; email/account ID terlihat di output lokal `wrangler whoami`, tidak dicatat di dokumen ini).
- `npx` tersedia.

### Tidak tersedia / tidak terverifikasi
- `neonctl` tidak ada.
- `render` CLI tidak ada.
- `psql`/`pg_dump` CLI global tidak ada.
- `gh` tidak ada.
- Env kredensial provider tidak terset: `NEON_API_KEY`, `RENDER_API_KEY`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` (unset). `DATABASE_URL` unset.
- Akses dashboard Neon/Render tidak bisa diverifikasi dari environment CLI ini.
- Cloudflare Pages project list (akun OAuth saat ini) mengembalikan kosong (`[]`) via `wrangler pages project list --json`; ini bukan bukti project target belum ada di akun lain, hanya hasil akun/akses saat ini.

### Implikasi
- **Neon staging DB**: tidak bisa dibuat/diverifikasi dari sini.
- **Render backend service**: tidak bisa dibuat/deploy dari sini.
- **Cloudflare Pages project + custom domain**: akun Cloudflare ada, tapi pembuatan project/domain/DNS berisiko tanpa audit zona DNS lengkap dan keputusan repo/connect; tidak dieksekusi.
- **DNS `usafinance.my.id`**: belum diaudit record existing (butuh akses zona Cloudflare yang tepat). Tidak ada perubahan DNS.

## 3) Estimasi biaya / guard (sebelum create resource)
Tidak ada resource dibuat, jadi **tidak ada biaya baru yang dikeluarkan oleh tindakan D3 ini**.

Estimasi/known tier (harus diverifikasi ulang di provider saat D3 eksekusi nyata; harga dapat berubah):
- **Neon Postgres**: ada free tier (cukup untuk staging kecil). Risiko biaya jika upgrade plan/compute/storage melampaui free tier.
- **Render Web Service**: ada free/entry tier dengan keterbatasan (sleep/cold start) dan opsi paid. Risiko biaya saat pilih instance paid.
- **Cloudflare Pages**: free tier umumnya cukup untuk static frontend; biaya custom domain tergantung zona/domain yang sudah dimiliki.

**STOP rule:** jangan lanjut upgrade berbayar / komitmen biaya / addon berbayar tanpa persetujuan Owner. Pilih opsi gratis/terendah yang layak saat eksekusi.

## 4) D3-A — Owner bootstrap staging (local prep)

### Audit
- `backend/scripts/bootstrap_owner.py` tetap **test-DB only** (`myosotis_usa_squad_test`) — tidak diubah, tidak dipakai.

### Script baru dibuat
- `backend/scripts/bootstrap_owner_staging.py`

Guard yang diimplementasikan (fail-closed):
- Wajib `APP_ENV=staging`.
- Wajib `DATABASE_URL` eksplisit (menolak fallback DB_*).
- Wajib argumen `--expected-db-name` dan `--expected-host`.
- Menolak jika expected DB bukan `myosotis_usa_squad_staging`.
- Menolak protected DB (`myosotis_usa_squad`, `myosotis_usa_squad_test`) dan mismatch host/db sebelum connect.
- Setelah connect: verifikasi `SELECT current_database()` harus sama persis dengan expected staging DB; tolak protected/non-allowed.
- Verifikasi Alembic revision harus `0005_f2_user_mgmt_schema`.
- Lock tabel users, cek tidak ada active owner, cek username belum ada.
- Password via hidden prompt atau `--password-env` (tidak dicetak).
- Hash pakai `hash_password()` (Argon2id app).
- Insert Owner + audit log (`user.bootstrap_owner_created`, environment=staging) dalam transaksi.
- Post-check: tepat 1 active owner.
- Tidak auto-run saat startup.

Default target akun: username `OWNER_USA`, display name `OWNER_USA` (bisa dioverride argumen, tetap divalidasi).

### Validasi lokal aman
- `python -m compileall -q backend\scripts\bootstrap_owner_staging.py backend\scripts\seed_agents_staging.py` — PASS
- `--help` kedua script — PASS
- **Belum dieksekusi terhadap DB staging nyata** (belum ada). Tidak diuji pada DB protected.

## 5) D3-B — AI agent seed (local prep)

### Audit source (definisi agent yang dipakai)
- Tabel `agents` (migration 0001): key dibatasi `ran|char|racha`, scope dibatasi `content_draft_only|finance_draft_only|finance_readonly`, unique key.
- Runtime AI butuh agent row aktif (`_resolve_agent`): jika tidak ada/inactive -> error "Agent is not available".
- Definisi perilaku/scope dari source:
  - `ran` / Ran — content draft only (no finance access/mutation; no approval/post/settings). scope `content_draft_only`.
  - `char` / Char — **AI Accountant / finance drafting only**; tidak boleh approve/post/reverse/mutate balances/COA/config. scope `finance_draft_only`. (prioritas sesuai desain proyek)
  - `racha` / Racha — finance read-only summary/analysis; no mutation/config. scope `finance_readonly`.

### Script baru dibuat
- `backend/scripts/seed_agents_staging.py`

Sifat seed:
- Additive + idempotent (insert hanya jika key belum ada; tidak overwrite row existing; tidak delete/truncate/reset).
- Fail-closed guards sama pola staging: `APP_ENV=staging`, `DATABASE_URL` eksplisit, expected db/host wajib, deny protected DB, verifikasi `current_database()`, verifikasi Alembic revision.
- Audit log `agent.seed_created` hanya untuk row yang baru diinsert.
- Post-verify `ran,char,racha` ada.
- Tidak memanggil OpenRouter/provider AI.

### Status kesiapan
- Script siap untuk D3 staging nyata (setelah DB staging dibuat + migrasi sukses).
- **Belum dijalankan** (tidak ada staging DB).

## 6) D3-C — Neon PostgreSQL staging (BLOCKED)

### Status
**NOT CREATED / NOT VERIFIED** (no Neon access/credentials/tooling).

### Yang harus dilakukan saat akses Neon tersedia (runbook)
1. Buat Neon project/branch/database staging terpisah (nama target: `myosotis_usa_squad_staging`).
2. Pastikan SSL required; simpan connection string hanya di secret manager (Render/env aman), jangan di repo/chat/log.
3. Pre-migration checks (wajib):
   - host endpoint staging Neon benar
   - `SELECT current_database()` = `myosotis_usa_squad_staging`
   - `APP_ENV=staging`
   - DB kosong / kondisi awal sesuai
   - bukan `myosotis_usa_squad` / bukan `myosotis_usa_squad_test`
4. Jalankan `alembic upgrade head` hanya ke staging.
5. Verifikasi revision = `0005_f2_user_mgmt_schema`.
6. Jalankan `backend/scripts/seed_agents_staging.py` (additive/idempotent).
7. Jalankan `backend/scripts/bootstrap_owner_staging.py` (OWNER_USA, hidden password).
8. Verifikasi 1 active owner, 3 agent rows aktif.

## 7) D3-D — Render backend (BLOCKED)

### Status
**NOT CREATED / NOT DEPLOYED**.

### Persiapan lokal yang sudah ada
- `render.yaml` tersedia (manual deploy, health `/health`, start command uvicorn `$PORT`, Python 3.12, env staging placeholders).
- Backend health endpoints: `/health`, `/health/db`.

### Blocker
- Tidak ada akses Render API/dashboard credential di environment.
- Belum ada staging `DATABASE_URL` (karena Neon belum dibuat).
- Belum ada secrets staging (`SESSION_SECRET_KEY`, `CSRF_SECRET_KEY`) yang dibuat/tersimpan di provider.

## 8) D3-E — Cloudflare Pages (BLOCKED)

### Status
**NOT CREATED / NOT DEPLOYED**.

### Fakta
- Wrangler OAuth login aktif.
- `wrangler pages project list --json` (akun saat ini) => `[]`.
- Config frontend sudah siap: root `frontend`, build `npm ci && npm run build`, output `dist`, `_redirects` SPA fallback, env `VITE_API_BASE_URL`.

### Blocker
- Perlu keputusan koneksi repo/project Pages yang benar dan pembuatan project di akun Cloudflare yang tepat.
- Domain custom `finance.usafinance.my.id` perlu audit zona DNS dulu.

## 9) D3-F — DNS / custom domains (BLOCKED)

### Status
**NOT CHANGED**.

### Blocker / safety
- Tidak ada audit record DNS zona `usafinance.my.id` yang tereksekusi (akses API DNS via wrangler/CF API belum dipastikan untuk zona ini).
- Wajib audit record existing sebelum tambah/ubah.
- Dilarang menyentuh domain utama/resource Clan USA (worker `clanusa`, D1 `clanusa_db`, R2 `clanusa-storage`).

## 10) D3-G — Smoke test awal (NOT RUN)

Tidak dijalankan karena staging infra belum dibuat/deploy. Tidak ada login/session/CSRF/CORS/HTTPS smoke test terhadap staging.

## 11) Perubahan source code / file (D3 lokal)
- `backend/scripts/bootstrap_owner_staging.py` (baru, staging-safe Owner bootstrap)
- `backend/scripts/seed_agents_staging.py` (baru, additive/idempotent agent seed)
- `docs/D3_STAGING_INFRASTRUCTURE_SETUP.md` (baru, laporan ini)

Tidak ada perubahan logic runtime app, tidak ada perubahan migration, tidak ada perubahan `.env`/secrets.

## 12) Validasi aman yang dijalankan
- Read-only audit source/config/scripts.
- `python -m compileall -q backend\scripts\bootstrap_owner_staging.py backend\scripts\seed_agents_staging.py` — PASS.
- Help command kedua script — PASS.
- Wrangler version/whoami/pages project list (read-only) — PASS (info akses saja).
- Local Postgres read-only inventory query (melalui python/psycopg; hanya listing DB names, no mutation): melihat DB existing = `myosotis_usa_squad`, `myosotis_usa_squad_test`, `postgres`; target `myosotis_usa_squad_staging` **belum ada**.

## 13) Blocker utama (jujur)
1. **Neon access/credential/tooling tidak tersedia** -> tidak bisa buat staging DB.
2. **Render access/credential/tooling tidak tersedia** -> tidak bisa buat/deploy backend.
3. **Cloudflare zone DNS audit belum dilakukan / Pages project belum dipilih** -> tidak bisa aman ubah DNS/custom domain.
4. Belum ada staging `DATABASE_URL`/secrets yang dibuat di provider secret manager.
5. Staging bootstrap/seed scripts belum dieksekusi ke staging nyata (karena staging DB belum ada).

## 14) Langkah manual yang dibutuhkan Owner (tanpa kirim secret ke chat)
1. Buat Neon staging DB terpisah bernama `myosotis_usa_squad_staging` (SSL on). Simpan `DATABASE_URL` di secret manager (Render), jangan ke chat.
2. Buat Render Web Service (Python 3.12) pakai `render.yaml`/setting setara; set env staging + secrets (SESSION/CSRF random kuat, DATABASE_URL Neon staging). Jangan aktifkan OpenRouter.
3. Jalankan migration Alembic ke staging DB (preflight `current_database()` wajib).
4. Jalankan `seed_agents_staging.py` lalu `bootstrap_owner_staging.py` dengan env staging + expected DB/host yang benar (password hidden). 
5. Buat Cloudflare Pages project (root `frontend`, build `npm ci && npm run build`, output `dist`, env `VITE_API_BASE_URL=https://api.usafinance.my.id`).
6. Audit DNS zona lalu tambahkan hanya record yang dibutuhkan untuk `finance.usafinance.my.id` dan `api.usafinance.my.id`.
7. Jalankan smoke test D3-G.

## 15) Rollback plan
- Jika resource staging salah dibuat: hapus hanya resource staging yang baru dibuat (Neon staging DB/Render service/Pages project/DNS records yang baru ditambah) setelah verifikasi identitas.
- Jangan sentuh `myosotis_usa_squad`, `myosotis_usa_squad_test`, atau resource Clan USA.
- Jika migration staging gagal: stop, jangan reset destruktif; investigasi dengan snapshot/log.

## 16) Konfirmasi safety (eksplisit)
- `myosotis_usa_squad` **tidak disentuh**.
- `myosotis_usa_squad_test` **tidak disentuh**.
- Owner data di test DB tidak diubah.
- Cloudflare Worker `clanusa`, D1 `clanusa_db`, R2 `clanusa-storage` **tidak disentuh**.
- Tidak ada DROP/TRUNCATE/DELETE/reset/bootstrap/migration terhadap DB terproteksi.
- Tidak ada resource cloud dibuat.
- Tidak ada DNS diubah.
- Tidak ada deployment dilakukan.
- Tidak ada OpenRouter API key ditambahkan / tidak ada request AI berbayar.

## 17) Final status
**BLOCKED** untuk eksekusi infra cloud nyata (akses provider belum tersedia). **PARTIAL** untuk persiapan lokal D3 (script staging-safe + audit + dokumentasi siap).
