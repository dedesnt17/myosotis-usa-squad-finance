# D1 — Finance API Security Hardening

**Date:** 2026-12-19  
**Phase:** D1 (Finance API Security Hardening)  
**Status:** Implemented in local source (not deployed). No DB touched. No pytest executed on shared test DB.

## Tujuan
Memastikan seluruh endpoint mutasi Finance (`/api/v1/finance/*`) memiliki proteksi **Origin + CSRF** yang konsisten dengan endpoint Auth, Users, dan AI.

## Batasan yang dipatuhi
- Tidak menyentuh `myosotis_usa_squad` (main DB).
- Tidak menyentuh `myosotis_usa_squad_test`.
- Tidak menjalankan migration/bootstrap.
- Tidak menghapus/mengubah akun Owner.
- Tidak mengubah `.env` / secrets.
- Tidak mengaktifkan OpenRouter real.
- Tidak melakukan deployment / DNS / resource cloud.
- Tidak mengerjakan Phase D2.
- **Tidak menjalankan pytest** pada DB test shared karena conftest melakukan TRUNCATE data per test dan DB test saat ini berisi Owner bootstrap.

## Investigasi (audit)

### Endpoint finance yang diaudit
Semua endpoint di `backend/app/api/v1/finance.py` (prefix `/api/v1/finance`).

#### GET (read-only, tidak diberi CSRF mutation)
- `GET /accounts`
- `GET /accounts/{account_id}`
- `GET /transactions`
- `GET /transactions/pending-approvals`
- `GET /transactions/{tx_id}/approvals`
- `GET /transactions/{tx_id}`
- `GET /journals`
- `GET /journals/{journal_entry_id}`
- `GET /balances/accounts`
- `GET /balances/cashflow-summary`

#### Mutasi (POST/PATCH) — sekarang diproteksi Origin + CSRF
- `POST /accounts`
- `PATCH /accounts/{account_id}`
- `POST /transactions/drafts`
- `PATCH /transactions/{tx_id}`
- `POST /transactions/{tx_id}/submit`
- `POST /transactions/{tx_id}/approve`
- `POST /transactions/{tx_id}/reject`
- `POST /transactions/{tx_id}/cancel`
- `POST /transactions/{tx_id}/post`
- `POST /transactions/{tx_id}/reverse`

#### PUT/DELETE
- Tidak ada endpoint PUT/DELETE pada finance router saat audit.

### Mekanisme keamanan existing yang dipakai ulang
- `app.core.csrf.validate_origin_and_csrf(...)` (Origin check dulu, lalu CSRF)
- `app.core.csrf.CSRF_PURPOSE_AUTHENTICATED`
- Session-bound CSRF (`current_session_id`) + double-submit cookie/header (`X-CSRF-Token`)
- Auth/RBAC existing tetap dipakai:
  - `get_current_session_and_user` (session auth)
  - `require_permission(...)` (deny-by-default; finance Owner-only)

Pola ini konsisten dengan `app/api/v1/ai.py` (dan sejalan dengan users/auth). Tidak membuat mekanisme CSRF baru.

## Perubahan file

### 1. `backend/app/api/v1/finance.py`
- Tambah import: `CSRF_PURPOSE_AUTHENTICATED`, `validate_origin_and_csrf`.
- Tambah helper kecil:
  - `_csrf_for_authenticated_mutation(request, current)` memanggil `validate_origin_and_csrf` dengan `expected_purpose=CSRF_PURPOSE_AUTHENTICATED` dan `current_session_id=session.id`.
- Panggil helper ini pada **setiap endpoint mutasi** (semua POST/PATCH finance) sebelum `_ctx()`/pemanggilan service.
- Endpoint GET tidak diubah.

Efek keamanan:
- Request mutasi tanpa Origin valid / Origin tidak diizinkan -> ditolak.
- Request mutasi tanpa CSRF cookie/header, token mismatch, token purpose salah, token tidak terikat session aktif -> ditolak.
- Request tanpa session/permission tetap ditolak oleh dependency auth/RBAC existing.
- Tidak ada side effect mutasi finance dari handler ketika validasi CSRF/Origin gagal (handler return sebelum service dipanggil).

### 2. `backend/tests/test_phaseD1_finance_api_security.py` (baru, disiapkan)
Test cases disiapkan untuk:
- GET finance tetap berfungsi tanpa CSRF mutation header (read path normal).
- POST tanpa CSRF token -> ditolak; tidak ada side effect.
- POST dengan Origin tidak valid -> ditolak.
- POST dengan CSRF token mismatch -> ditolak.
- POST dengan CSRF+Origin valid -> sukses (201 draft).
- PATCH tanpa CSRF / action POST tanpa Origin -> ditolak.
- PATCH valid dengan CSRF+Origin -> sukses.
- User non-owner (management) dengan CSRF valid tetap ditolak RBAC; tidak ada mutasi.
- Reject/cancel/post/reverse membutuhkan CSRF+Origin; request invalid tidak mengubah status/menambah journal.

Catatan safety test file:
- File diberi **guard module-level skip** kecuali `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`.
- Ini mencegah eksekusi tidak sengaja pada default pytest harness yang terikat ke shared test DB.

### 3. `docs/D1_FINANCE_SECURITY_HARDENING.md` (dokumen ini)

## Verifikasi yang dijalankan (aman)
- `python -m py_compile app/api/v1/finance.py` (dari `backend/`, pakai venv proyek) => **PASS**.
- Audit manual statis terhadap pola endpoint auth/users/ai/finance => selesai.

## Pengujian yang TIDAK dijalankan (dan alasan)
- **Pytest tidak dijalankan** (termasuk test baru/lama).
  - Alasan: `backend/tests/conftest.py` default menggunakan `myosotis_usa_squad_test` dan melakukan TRUNCATE data per test (destruktif data), sedangkan DB test saat ini berisi Owner bootstrap yang harus dipertahankan.
  - Tidak ada disposable DB harness terpisah yang sudah disiapkan/diapprove untuk eksekusi aman saat ini.

## Risiko / catatan sisa
- Test D1 baru belum dieksekusi; butuh harness disposable DB terpisah (bukan `myosotis_usa_squad_test`, bukan main DB) untuk menjalankan secara aman.
- Urutan enforcement mutasi finance sekarang: dependency auth/RBAC FastAPI berjalan dulu, lalu handler memvalidasi Origin+CSRF. Ini konsisten dengan pola existing (AI/users), tetapi berarti request tanpa session bisa dapat 401 sebelum 403 CSRF. Untuk request session valid, CSRF/Origin tetap ditolak sebelum service mutasi.
- Endpoint GET finance tetap tanpa CSRF mutation check (sesuai desain; GET tidak mutasi).
- Frontend finance API client sudah mengirim CSRF pada mutation (`csrf: true` default) dan `credentials: include`; perubahan backend ini selaras, tapi butuh smoke test browser end-to-end saat fase yang diizinkan.
- Gap pre-existing lain (di luar D1): idempotency_key finance belum dipakai penuh; OpenRouter real tetap OFF.

## Hasil akhir
- Hardening CSRF+Origin untuk mutasi finance **sudah diterapkan di source lokal**.
- Test regresi **sudah disiapkan**, belum dieksekusi karena batasan safety DB shared.
- Tidak ada perubahan DB/config/env/deploy.
