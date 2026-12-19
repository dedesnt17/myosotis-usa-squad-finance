# D1-V2 — Disposable Test Harness Isolation

**Date:** 2026-12-19  
**Phase:** D1-V2  
**Status:** Implemented (harness isolation only). **D1 regression tests NOT executed.**

## Objective
Refactor backend test harness so future regression tests can run against a genuinely separate disposable PostgreSQL database, while preserving strict protection for existing protected DBs.

## Existing harness problem (before)
- `backend/tests/conftest.py` was hard-bound to `myosotis_usa_squad_test`.
- It forced `DB_NAME=myosotis_usa_squad_test` and cleared `DATABASE_URL`.
- It created SQLAlchemy engine + Alembic migration setup for that shared DB.
- It had autouse per-test cleanup using `TRUNCATE ... RESTART IDENTITY CASCADE` (destructive to data).
- This blocked D1-V because `myosotis_usa_squad_test` currently contains Owner bootstrap data and must not be used for destructive regression execution.

## New design (minimal, test-infra only)

### Files changed
- `backend/tests/db_safety.py` (new) — pure safety validators/helpers
- `backend/tests/conftest.py` (refactored) — explicit shared/disposable modes with fail-closed checks
- `backend/tests/test_phaseD1V2_test_harness_safety.py` (new) — focused no-DB safety tests (mocks only)
- `backend/pytest.ini` — registered `no_db` marker

No application runtime code changed. No finance/auth/RBAC/API logic changed. No `.env`/secrets changed.

## Test modes

### Shared mode (default, legacy)
- Default when `MYOSOTIS_TEST_MODE` is unset.
- Still hard-bound to `myosotis_usa_squad_test` only.
- Preserves existing protections:
  - deny main DB and any non-shared target
  - advisory lock
  - no downgrade-to-base teardown
  - upgrade-to-head only in safe condition (fresh/base)
  - fail closed on unknown/behind-head state
  - autouse TRUNCATE only after verified DB identity

### Disposable mode (explicit opt-in)
Activated only when all required config is present and valid:
- `MYOSOTIS_TEST_MODE=disposable`
- `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`
- `MYOSOTIS_DISPOSABLE_DATABASE_URL=<dedicated disposable DB URL>` (process env; not `.env`)

Fail-closed behavior:
- missing mode/flag/URL => error before engine/connection/cleanup
- ambiguous config (disposable vars set while mode is not `disposable`) => error
- invalid URL / missing db name / missing username / non-local host / missing `disposable` name token => error
- protected DB names always rejected

## Protected DB denylist (absolute)
The harness rejects these names for destructive test use/cleanup target validation:
- `myosotis_usa_squad`
- `myosotis_usa_squad_test`

Applied in:
- URL/config validation (`db_safety.py`)
- runtime URL validation before engine creation (`conftest.py`)
- actual connection identity verification (`SELECT current_database()`) before migration/cleanup (`conftest.py`)
- autouse cleanup preflight (`conftest.py`)

## Actual DB identity verification (required before destructive ops)
Before migration/cleanup operations, the harness connects and verifies:
1. `SELECT current_database()` returns a non-empty name
2. actual DB name is not protected (or is exactly the allowed shared DB in shared mode)
3. actual DB name exactly matches the explicitly configured expected DB name

If verification fails: raise clear safety error and do not run destructive SQL/migration step.

## Cleanup / migration safety behavior
- No automatic DB creation.
- No automatic DB deletion.
- No downgrade-to-base teardown.
- Alembic upgrade (when needed) is only attempted after identity verification and only for safe fresh/base state.
- Autouse TRUNCATE is destructive by design but now gated by:
  - explicit mode resolution
  - expected DB identity check
  - actual `current_database()` verification
  - protected-name rejection
- `no_db`-marked tests skip DB fixture/cleanup entirely (prevents accidental engine creation during pure safety tests).

## Harness safety tests added (no real DB)
`backend/tests/test_phaseD1V2_test_harness_safety.py` (mocked/fake connections only) covers:
- disposable mode disabled/default shared mode
- disposable mode missing URL
- disposable mode missing allow flag
- ambiguous disposable env vars while mode not disposable
- protected DB names rejected
- invalid URL / missing DB name / missing username / non-local host rejected
- DB name without `disposable` token rejected
- safe disposable identity accepted (summary has no password)
- mismatched connected DB identity rejected
- protected connected DB identity rejected
- exact `current_database()` match accepted

## Commands executed (safe only)
- `python -m py_compile tests\db_safety.py tests\conftest.py tests\test_phaseD1V2_test_harness_safety.py` (backend venv) — PASS
- `python -m pytest tests/test_phaseD1V2_test_harness_safety.py --collect-only -q` — PASS (12 collected)
- `python -m pytest tests/test_phaseD1V2_test_harness_safety.py -q` — PASS (**12 passed**)

## Checks NOT executed (intentional)
- D1 finance security regression module
- Full pytest suite
- Existing integration tests
- Alembic migrations
- Bootstrap scripts
- Any command that connects to real project DBs
- Any destructive DB cleanup

## Remaining risks / limitations
- Disposable mode code path was validated by static checks + pure/mocked tests only; no real disposable DB connection/migration was performed in D1-V2 (by design).
- Shared mode still contains destructive TRUNCATE for `myosotis_usa_squad_test` (legacy) but remains protected/locked/identity-verified; it must not be used when preserving bootstrap data.
- `db_conn` fixture in disposable mode currently opens a psycopg connection from validated URL for tests that request it; this is safe only when a genuinely disposable DB is provided under D1-V3 controls. No such connection was made in D1-V2.
- D1-V3 should run a real disposable-DB smoke validation (create/use separate disposable DB, run migrations, run D1 module only) with explicit pre/post identity proof.

## Safety confirmation
- No database connection was made during D1-V2 validation.
- No migration was executed.
- No destructive DB operation was executed.
- Protected DBs were not touched.
