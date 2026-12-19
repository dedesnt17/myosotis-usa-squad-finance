# D1-V3 — Real Disposable DB Regression Validation

**Date:** 2026-12-19  
**Phase:** D1-V3  
**Status:** **PARTIAL** (real disposable DB validation ran; 2 test failures in D1 test module; no source changes made)

## Objective
Run real runtime validation of D1 Finance API CSRF+Origin hardening using a newly created, dedicated local PostgreSQL disposable database, without touching protected DBs.

## 1) Pre-flight (read-only) findings

### Files inspected
- `backend/tests/db_safety.py`
- `backend/tests/conftest.py`
- `backend/tests/test_phaseD1V2_test_harness_safety.py`
- `backend/tests/test_phaseD1_finance_api_security.py`
- `backend/alembic/env.py`
- `backend/app/core/config.py`

### Disposable-mode activation requirements (confirmed)
- `MYOSOTIS_TEST_MODE=disposable`
- `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`
- `MYOSOTIS_DISPOSABLE_DATABASE_URL=<dedicated disposable DB URL>` (process env only)
- Fail-closed checks include protected denylist, local-host-only, explicit username, DB name must contain `disposable`, and `current_database()` identity verification before destructive/migration steps.

### D1 test module fixtures/prereqs (confirmed)
- Uses conftest `test_engine` (session) + autouse TRUNCATE cleanup (destructive, but guarded by harness).
- Module has internal guard: skips unless `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`.
- Test data is self-contained (creates users/accounts/transactions itself). No Owner bootstrap required.
- Requires migrated schema (Alembic).

### PostgreSQL availability / DB names (read-only inspection)
- Local PostgreSQL reachable on localhost.
- Existing DB names observed before creation: `myosotis_usa_squad`, `myosotis_usa_squad_test`, `postgres`.
- Protected DBs present and were not used for test execution.

## 2) Disposable DB creation + identity verification

### Created disposable DB (dedicated, third DB)
- Name: `myosotis_usa_squad_d1v3_disposable`
- Host: localhost (local PostgreSQL instance)
- Port: 5432
- User: postgres (local admin connection used only for create/drop/list; no password recorded)

### Safety checks performed
- Confirmed name not in protected denylist and contains `disposable`.
- Confirmed DB did not already exist before creation.
- Created only on local PostgreSQL (`postgres` admin DB connection).
- Verified identity after creation by connecting to target and running `SELECT current_database()` => `myosotis_usa_squad_d1v3_disposable`.

## 3) Final safety gate before migration (passed)
Using disposable test config (process env only; no `.env` edit; no app `DATABASE_URL` reuse):
- Resolved SQLAlchemy URL pointed to disposable DB name.
- Host verified local (`localhost`).
- Connected and executed `SELECT current_database()` before migration.
- Actual DB identity matched expected disposable DB exactly.
- Target not protected.

No fallback to shared config. No protected DB used.

## 4) Migration execution (disposable DB only)

### Command (executed in backend, process env disposable mode)
- `python -m alembic upgrade head`

### Migration result
- Return code: `0` (success)

### Post-migration verification
- `SELECT current_database()` after migration: `myosotis_usa_squad_d1v3_disposable`
- Alembic revision: `0005_f2_user_mgmt_schema`
- Alembic head: `0005_f2_user_mgmt_schema` (match)
- Public tables present (includes expected schema tables such as users/sessions/finance tables/alembic_version)

## 5) D1 regression test execution (disposable DB only)

### Exact command
- `python -m pytest tests/test_phaseD1_finance_api_security.py -q`

(Also reran once with `-vv --tb=short` for failure detail capture; same 2 failures.)

### Environment (process-level only)
- `MYOSOTIS_TEST_MODE=disposable`
- `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`
- `MYOSOTIS_DISPOSABLE_DATABASE_URL=<dedicated local disposable URL>` (not recorded)

### Pytest summary
- **Total:** 5
- **Passed:** 3
- **Failed:** 2
- **Skipped:** 0
- **Errors:** 0
- **Duration:** ~2.29s (verbose rerun), ~2.62s (initial run)
- Warning: existing StarletteDeprecationWarning (`httpx` testclient deprecation), non-blocking

## 6) Coverage/results observed

### Passed (runtime-validated)
- GET finance endpoints work without mutation CSRF header (read-only remains functional)
- Finance mutations reject missing CSRF / invalid Origin / CSRF mismatch and show no side effect (no transaction created on rejected create attempts)
- Finance mutation succeeds with valid CSRF + Origin (Owner create draft returns 201)

### Failed
1. `test_finance_patch_and_action_mutations_require_csrf_origin_and_non_owner_denied`
   - Failure: `assert 403 == 200` at submit step after valid PATCH (`POST /api/v1/finance/transactions/{tx_id}/submit` returned 403 when test expected 200)
   - Location: `backend/tests/test_phaseD1_finance_api_security.py` around submit assertion (line ~283 in captured trace)
   - Classification: **needs investigation** (possible test defect in CSRF token reuse after authenticated mutation flow, or implementation/session-CSRF interaction). No source changes made.

2. `test_finance_reject_cancel_post_reverse_require_csrf_origin`
   - Failure: `sqlalchemy.orm.exc.DetachedInstanceError` when accessing `a["cash"].id` after prior session context (`ChartOfAccount` detached)
   - Location: test setup line using detached ORM object (`a["cash"].id`) after session closed/expired context
   - Classification: **test defect** (object lifetime/ID capture issue in test), not a Finance API CSRF/Origin logic failure.

## 7) Side-effect verification (from passing/failed test assertions + observed behavior)
- Confirmed by passing test: invalid CSRF/Origin/mismatch on draft-create did **not** create transactions (count remained 0 in that test).
- Confirmed by passing test: valid Owner request still creates draft successfully.
- Partially covered in runtime due to 2 failing tests before later sections completed:
  - reject/cancel/post/reverse invalid-request side effects not fully validated end-to-end in this module run (test aborted on failure).
  - non-owner denial was exercised earlier in failing test path setup, but the same test later failed at an unrelated/adjacent step; full intended flow not cleanly completed.

## 8) Cleanup

### Disposable DB cleanup (safe, verified)
- Before drop: confirmed target DB name exact match and no active connections (except own check context) on localhost admin connection.
- Dropped only `myosotis_usa_squad_d1v3_disposable` (explicit identifier).
- Post-drop verification: DB no longer exists.
- Final DB list shows only: `myosotis_usa_squad`, `myosotis_usa_squad_test`, `postgres`.

No broad PostgreSQL cleanup performed.

## 9) Prohibited actions confirmation
- No Finance API source changes
- No auth/RBAC source changes
- No `.env` / secrets / prod config changes
- No migrations/bootstrap against protected DBs
- No Owner bootstrap/reset/delete
- No OpenRouter real usage
- No cloud resource / DNS / deployment actions
- No D2 work

## 10) Protected DB / data safety confirmation
- `myosotis_usa_squad` **untouched**.
- `myosotis_usa_squad_test` **untouched**.
- Owner data in shared test DB preserved (no tests/migrations/cleanup run against it).
- All migration + pytest execution happened only against disposable DB `myosotis_usa_squad_d1v3_disposable` (created and then dropped after verification).

## Overall result
**PARTIAL**

- Real disposable DB + migration + D1 module execution succeeded operationally and safely.
- D1 hardening core cases passed (3/5), but module is not fully green due 2 failing tests (1 likely test defect; 1 needs investigation, possibly test harness/CSRF token handling in test flow).
