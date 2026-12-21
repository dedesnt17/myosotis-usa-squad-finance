# P0-2 — Production-Safe Bootstrap Implementation

Status: **PASS (implementasi + static checks only; NOT EXECUTED)**
Mode: code/docs/static inspection only. No DB access, no migration, no bootstrap/seed execution, no pytest, no deploy/DNS/Cloudflare/Render changes, no git commit/push, no OpenRouter activation.

## 1) Scope
Menyiapkan jalur **production-only** yang fail-closed untuk:
- bootstrap Owner pertama (manual, explicit)
- seed AI agents default (additive/idempotent)

Script staging yang sudah ada **tidak diubah** dan **tidak boleh dipakai untuk production**.

## 2) Audit referensi (read-only)
Dipelajari (tanpa mengubah):
- `backend/scripts/bootstrap_owner_staging.py`
- `backend/scripts/seed_agents_staging.py`
- `backend/app/core/config.py` (env/config, DATABASE_URL/DB_* resolution)
- `backend/app/core/database.py` (engine/session pattern)
- `backend/app/core/security.py` (`hash_password`)
- `backend/app/models/identity.py` (User/Agent/AuditLog constraints)
- `backend/app/services/audit_service.py` (audit shape/validation)
- `backend/app/services/auth_service.py` (auth/session context)
- `backend/app/services/ai_runtime_service.py` + `backend/app/core/agent_permissions.py` (agent definitions/scope)
- `docs/D3_STAGING_INFRASTRUCTURE_SETUP.md`, `docs/P0_1_PRODUCTION_CONFIGURATION_PREPARATION.md`

## 3) File baru
- `backend/scripts/production_db_safety.py` — shared fail-closed guard (env/db identity/confirmation/denylist).
- `backend/scripts/bootstrap_owner_production.py` — production Owner bootstrap (manual only).
- `backend/scripts/seed_agents_production.py` — production AI agent seed (manual only, additive/idempotent).
- `docs/P0_2_PRODUCTION_SAFE_BOOTSTRAP.md` — dokumen ini.

## 4) File yang diubah
- Tidak ada file existing yang diubah.
- Script staging **tidak diubah**:
  - `backend/scripts/bootstrap_owner_staging.py`
  - `backend/scripts/seed_agents_staging.py`

## 5) Arsitektur keamanan (fail-closed)
Kedua script production memakai guard yang sama (`production_db_safety.py`):

### Wajib sebelum koneksi DB
- `APP_ENV` harus **`production`**.
- `DATABASE_URL` harus diset eksplisit (menolak fallback `DB_*`).
- Argumen wajib: `--expected-db-name`, `--expected-host`.
- Argumen konfirmasi wajib:
  - bootstrap: `--confirm-production BOOTSTRAP_PRODUCTION_OWNER --yes`
  - seed: `--confirm-production SEED_PRODUCTION_AGENTS --yes`
- Menolak jika expected DB/host kosong.

### Denylist / target-blocking (fail-closed)
Ditolak jika nama DB masuk protected/staging-known:
- protected: `myosotis_usa_squad`, `myosotis_usa_squad_test`, `myosotis_usa_squad_staging`
- known staging (D3/D4): `neondb` (nama staging yang sudah dipakai), host staging known `ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech`

Juga ditolak jika configured `DATABASE_URL` host/db mengarah ke protected/staging-known, atau tidak sama persis dengan expected.

> Catatan fail-closed: karena production target belum diputuskan Owner, `neondb` diblok sebagai known staging name. Jika production resmi nantinya memakai nama berbeda, script bisa dipakai dengan expected identity yang sesuai. Jika production ternyata harus memakai nama yang saat ini diblok, **butuh review/perubahan code terkontrol** (bukan bypass diam-diam).

### Verifikasi saat koneksi (tetap fail-closed)
- `SELECT current_database()` harus sama persis dengan `--expected-db-name`.
- Host runtime dari `DATABASE_URL` (parsed, tidak dicetak) harus sama persis dengan `--expected-host`.
- Cek tabel `alembic_version` = tepat 1 row dan revision = `0005_f2_user_mgmt_schema`.
- Jika verifikasi gagal: stop (tanpa aksi lanjut).

### Larangan
- No default DB target.
- No fallback connection.
- No drop/truncate/reset schema.
- No secret/password/connection string printing.
- No OpenRouter/API call.

## 6) Mekanisme bootstrap Owner production
Script: `backend/scripts/bootstrap_owner_production.py`

Perilaku:
- Manual only (CLI). Tidak auto-run.
- Input wajib eksplisit: `--username`, `--display-name`, `--expected-db-name`, `--expected-host`, `--confirm-production`, `--yes`.
- Password via `--password-env <ENV_VAR_NAME>` (disarankan) atau hidden prompt interaktif; password tidak pernah dicetak.
- Username/display name divalidasi (non-empty, max length, charset aman untuk username).
- Password divalidasi minimal length (>=8) dan max length; diproses pakai `app.core.security.hash_password()` (Argon2id app).
- Transaction (`engine.begin()`): lock `users`, cek tidak ada active owner, cek username belum ada, insert owner, insert audit log, verifikasi post-count = 1 active owner.
- Jika ada active owner / username conflict / verifikasi gagal: rollback otomatis (transaction) + exit error.
- Audit log action: `user.bootstrap_owner_created` (actor system, environment `production`, tanpa secret).

## 7) Mekanisme seed AI agents production
Script: `backend/scripts/seed_agents_production.py`

Definisi agent (sesuai source existing; sama dengan staging seed):
- `ran` / `content_draft_only` — content draft only
- `char` / `finance_draft_only` — finance draft only (AI Accountant)
- `racha` / `finance_readonly` — finance read-only analysis

Perilaku:
- Manual only (CLI). Tidak auto-run.
- Guard production+DB identity+confirmation sama seperti bootstrap.
- Additive + idempotent:
  - jika agent key belum ada: insert + audit log `agent.seed_created`
  - jika sudah ada dan config cocok: skip
  - jika sudah ada tapi config berbeda (`display_name`/`role_description`/`access_scope`/`is_active`): **STOP konflik, no overwrite**
- Lock `agents` table dalam transaksi untuk check+insert deterministik.
- Post-verify: keys `ran,char,racha` ada dan aktif.
- Tidak memanggil OpenRouter/provider.

## 8) Environment variables yang diperlukan (saat eksekusi manual nanti)
Wajib (runtime script, nilai di environment operator; jangan dicetak):
- `APP_ENV=production`
- `DATABASE_URL=<production-db-url>` (explicit; secret, jangan dibagikan ke chat)

Opsional untuk input password non-interaktif:
- env var custom yang namanya diberikan ke `--password-env` (mis. `MYOSOTIS_PROD_OWNER_PASSWORD`) berisi password Owner sementara.

Wajib argumen CLI (bukan secret):
- `--expected-db-name <nama_db_production_yang_disetujui>`
- `--expected-host <host_production_yang_disetujui>`
- `--confirm-production <TOKEN>` + `--yes`
- bootstrap saja: `--username`, `--display-name`

## 9) Cara menjalankan manual (hanya setelah Owner memberi izin eksplisit)
> Jangan jalankan sekarang. Contoh bentuk perintah saja (placeholder).

### Bootstrap Owner (sekali, DB production kosong/siap)
```powershell
$env:APP_ENV='production'
$env:DATABASE_URL='__SET_MANUALLY__'
$env:MYOSOTIS_PROD_OWNER_PASSWORD='__SET_MANUALLY__'
python backend/scripts/bootstrap_owner_production.py `
  --username "<owner_username>" `
  --display-name "<owner_display_name>" `
  --expected-db-name "<approved_prod_db_name>" `
  --expected-host "<approved_prod_db_host>" `
  --confirm-production BOOTSTRAP_PRODUCTION_OWNER `
  --password-env MYOSOTIS_PROD_OWNER_PASSWORD `
  --yes
```

### Seed agents (additive/idempotent)
```powershell
$env:APP_ENV='production'
$env:DATABASE_URL='__SET_MANUALLY__'
python backend/scripts/seed_agents_production.py `
  --expected-db-name "<approved_prod_db_name>" `
  --expected-host "<approved_prod_db_host>" `
  --confirm-production SEED_PRODUCTION_AGENTS `
  --yes
```

## 10) Kondisi script MENOLAK eksekusi
- `APP_ENV` bukan `production`
- `DATABASE_URL` kosong / tidak eksplisit
- expected db/host tidak diberikan atau tidak cocok
- target cocok dengan protected/staging-known denylist
- token konfirmasi / `--yes` salah atau hilang
- `current_database()` tidak cocok
- alembic revision tidak tepat `0005_f2_user_mgmt_schema`
- bootstrap: owner aktif sudah ada, username sudah ada, password invalid, post-count != 1
- seed: definisi agent existing konflik (no overwrite), post-verification missing/inactive

## 11) Langkah verifikasi setelah bootstrap/seed (nanti, saat Owner izinkan)
Read-only/verifikasi terbatas (tanpa cetak secret):
- script exit code 0
- output hanya menampilkan status + identifier tersamar (masked)
- audit event tercatat (`user.bootstrap_owner_created`, `agent.seed_created`) pada DB production yang benar
- tepat 1 active owner
- 3 agent rows (`ran`,`char`,`racha`) ada dan aktif

## 12) Pemeriksaan statis yang dilakukan (aman)
- `python -m compileall -q backend/scripts/production_db_safety.py backend/scripts/bootstrap_owner_production.py backend/scripts/seed_agents_production.py` ✅ (exit 0)
- `python -c "ast.parse(...)"` untuk ketiga file ✅
- `python backend/scripts/bootstrap_owner_production.py --help` ✅ (import OK, no DB)
- `python backend/scripts/seed_agents_production.py --help` ✅ (import OK, no DB)
- Smoke test fungsi guard (reject staging/protected, accept valid expected shape) ✅ (no DB)

Tidak dijalankan (sesuai instruksi): pytest, migration, bootstrap/seed real, DB connection, deploy.

## 13) Temuan / batasan tersisa
- Production DB target nyata belum diputuskan Owner (nama DB/host). Script sengaja fail-closed sampai expected identity diberikan dan bukan target staging/protected.
- `neondb` diblok karena dipakai sebagai staging DB pada D4; ini aman/fail-closed tapi perlu review code jika production resmi memakai nama yang sama.
- Tidak ada test DB-disposable yang dijalankan untuk script baru (static only). Jika ingin unit test, perlu harness disposable yang terverifikasi (tanpa sentuh protected DB).
- Script melakukan import `app.core.config.Settings()` saat run (membaca env sesuai mekanisme app); tidak mencetak nilai env/secret.

## 14) Konfirmasi
- Staging scripts tidak berubah.
- Tidak ada database diakses.
- Tidak ada bootstrap/seed/migration/deployment/DNS/Git push dijalankan.
- Tidak ada OpenRouter activation.
