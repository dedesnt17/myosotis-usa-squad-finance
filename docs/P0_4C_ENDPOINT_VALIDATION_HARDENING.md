# P0-4C — Endpoint Validation Hardening

Status: **PASS (minimal hardening + focused tests; no DB access)**
Mode: minimal source-code hardening + focused tests + docs. No DB/Neon connection, no SQL/migration/bootstrap/seed.

## Tujuan
Menutup temuan minor P0-4B: port tidak dipin, hostname edge-case (uppercase/trailing dot/malformed) belum divalidasi eksplisit.

## Aturan final (production & staging)

### Hostname
- Harus **exact-match** ke allowlist hostname environment yang disetujui.
- Harus lowercase canonical form (`host == host.lower()`), jika tidak: **REJECT**.
- Trailing dot (`.`) ditolak: **REJECT**.
- Malformed/karakter tidak valid (termasuk `@`, spasi, `..`, prefix/suffix non-alfanumerik yang tidak valid) ditolak: **REJECT**.
- Hostname allowlist **tidak diubah**:
  - Production: `ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech`
  - Staging: `ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech`

Pendekatan dipilih: **strict canonical reject** (fail-closed), bukan normalisasi diam-diam. Ini lebih aman karena input non-kanonik tidak diterima secara implisit.

### Port
- Port efektif wajib `5432`.
- Port eksplisit selain `5432`: **REJECT**.
- Port kosong/omitted (`None` dari parser URL) diterima hanya karena dinormalisasi secara eksplisit ke default `5432` oleh guard (fail-closed rule documented). Port lain tetap ditolak.

### DB name / cross-environment
- DB name allowlist tetap: production=`neondb`, staging=`neondb` (sesuai P0-4A).
- Production host dan staging host tetap saling ditolak.

## File diubah
- `backend/scripts/production_db_safety.py`
- `backend/scripts/bootstrap_owner_production.py`
- `backend/scripts/seed_agents_production.py`
- `backend/scripts/bootstrap_owner_staging.py`
- `backend/scripts/seed_agents_staging.py`
- `backend/tests/test_p0_4a_db_identity_guards.py` (regression tests tambahan)

## File dibuat
- `docs/P0_4C_ENDPOINT_VALIDATION_HARDENING.md`

## Hasil
- Compile: `python -m compileall -q ...` => **PASS** (exit 0)
- Focused tests: `$env:PYTHONPATH='backend'; python -m pytest backend/tests/test_p0_4a_db_identity_guards.py -q --noconftest` => **30 passed**

## Konfirmasi
- Tidak ada database/Neon diakses.
- Tidak ada SQL/migration/bootstrap/seed.
- Staging tidak disentuh di luar guard hardening.
- Tidak ada perubahan allowlist hostname/db name.
- Tidak ada deploy/DNS/Render/Cloudflare/Git push/OpenRouter.
