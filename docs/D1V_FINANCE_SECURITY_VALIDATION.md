# D1-V — Finance API Security Validation (Disposable DB Only)

**Date:** 2026-12-19  
**Phase:** D1-V  
**Status:** **BLOCKED (safety gate)** — pytest NOT run.

## Objective
Validate Phase D1 Finance API CSRF + Origin hardening (`backend/app/api/v1/finance.py`) using a genuinely disposable PostgreSQL database, without touching protected DBs.

## Protected DBs (STRICT)
- `myosotis_usa_squad` (main) — **DO NOT TOUCH**
- `myosotis_usa_squad_test` (shared test/bootstrap DB) — **DO NOT TOUCH**

## 1) Pre-flight findings (read-only)

### Files inspected
- `backend/tests/conftest.py`
- `backend/tests/test_phaseD1_finance_api_security.py`
- `backend/app/core/csrf.py`
- `backend/app/core/config.py`
- `backend/alembic/env.py` / migration layout

### Test module guard (`test_phaseD1_finance_api_security.py`)
- Module-level skip is active by default.
- Guard: runs `pytest.skip(..., allow_module_level=True)` unless `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`.
- This prevents accidental execution under the default/shared harness.

### Conftest / fixture safety behavior (`backend/tests/conftest.py`)
- Hard-binds tests to `myosotis_usa_squad_test` only:
  - sets `os.environ["DB_NAME"] = TEST_DB_NAME` (`myosotis_usa_squad_test`)
  - sets `os.environ["DATABASE_URL"] = ""`
  - refuses any target where db name is main or not exactly `myosotis_usa_squad_test`.
- Acquires PostgreSQL advisory lock for shared test DB (`pg_try_advisory_lock`) to prevent concurrent pytest sessions.
- Schema policy: never downgrade shared DB to base at teardown; upgrades to Alembic head only when safe (fresh/base state). Fails safely on unknown/behind-head shared state.
- Per-test cleanup fixture `_clean_test_db` (autouse) is **destructive to data**:
  - runs `TRUNCATE TABLE ... RESTART IDENTITY CASCADE` on all public tables except `alembic_version` before each test.
- Conclusion: default pytest harness is unsafe for `myosotis_usa_squad_test` (contains Owner bootstrap) and cannot target a disposable DB without source-code changes.

### D1 test dependencies / requirements
- Test module depends on conftest fixtures (`test_engine`) and app DB override pattern.
- Tests create their own users/accounts/transactions via ORM/service helpers; no external seed/bootstrap script required.
- Migrations are required to provide schema (conftest normally handles this for the shared test DB only).

### DB config / target resolution (inspected)
- `app.core.config.Settings` prefers `DATABASE_URL` when set; otherwise builds URL from `DB_*`.
- Local `.env` exists (not read for secrets in this report; no changes made). Settings resolve local Postgres defaults.

### Read-only DB identity inspection performed (minimal)
A **read-only** inspection was performed using local settings resolution (no migration, no writes, no pytest, no bootstrap):
- Resolved target host/port/user/dbname (non-secret): `localhost:5432`, user `postgres`, db `myosotis_usa_squad_test` (from default test-binding context used for inspection script).
- `SELECT current_database()` confirmed `myosotis_usa_squad_test` for that inspection connection.
- `pg_database` listing showed only: `myosotis_usa_squad`, `myosotis_usa_squad_test`, `postgres`.
- No SQL writes were executed; no schema/data changes were made.

## 2) Disposable DB preparation attempt (safety gate)

### Disposable DB creation decision
**NOT CREATED.**

Reason:
- A disposable DB could be created on local PostgreSQL, but the requested validation requires running the D1 regression test module under pytest with `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`.
- The existing pytest harness (`conftest.py`) is hard-coded to the protected `myosotis_usa_squad_test` and refuses other DB names. The D1 test module depends on conftest `test_engine`.
- Reconfiguring the harness to use a disposable DB would require source-code changes (not authorized). Running pytest as-is would target/refuse around protected DB logic and is not a safe/valid disposable-DB execution path.
- Therefore a genuinely safe, compliant execution path for the requested pytest command does not exist without further Owner-approved code/harness change.

### Isolation verification status
- Protected DB names identified: `myosotis_usa_squad`, `myosotis_usa_squad_test`.
- No disposable DB was created.
- No migration/test command was run against any DB.

## 3) Test execution
**NOT RUN** (blocked by safety gate).

Commands intentionally NOT executed:
- `pytest ... test_phaseD1_finance_api_security.py` (would load conftest bound to protected shared test DB / unsafe harness mismatch)
- any Alembic migration against protected DBs
- any bootstrap/cleanup command

## 4) Required coverage review (static inspection of test module only)
The D1 test module (`test_phaseD1_finance_api_security.py`) appears to cover by assertions/request flow (static review, not executed):
- **CSRF/Origin:** missing CSRF rejected (403), invalid Origin rejected (403), CSRF mismatch rejected (403), valid CSRF+Origin accepted (201/200 on valid actions).
- **Finance mutations:** draft create (POST), draft patch, account patch, submit/approve/reject/cancel/post/reverse actions.
- **Auth/RBAC:** non-owner (management) denied (403) even with valid CSRF; owner valid flow succeeds.
- **Side effects:** asserts no transaction created after rejected create attempts; asserts status unchanged after rejected reject/submit; asserts only 1 journal exists after rejected reverse/post-invalid attempts.
- **Read-only GETs:** GET endpoints asserted 200 without mutation CSRF headers.

**Gaps / not explicitly asserted in this module (static review):**
- Invalid CSRF purpose (e.g. pre-auth token used on authenticated mutation) not explicitly tested.
- Session mismatch (CSRF token bound to different authenticated session) not explicitly tested.
- Unauthenticated mutation rejection (401) not explicitly tested as a separate case.
- PUT/DELETE not applicable (finance router has no PUT/DELETE endpoints).

## 5) Cleanup
- No disposable DB created => no disposable DB cleanup required.
- No test processes started.
- No cleanup/truncate/delete/drop/reset executed against any protected DB.

## 6) Protected DB safety confirmation
- `myosotis_usa_squad` was **not touched**.
- `myosotis_usa_squad_test` was **not modified** (read-only inspection only; no migrations, no pytest, no bootstrap, no truncate/delete/drop/reset).
- No `.env`/secrets/project config/source code changes made.
- No OpenRouter real calls. No deploy/DNS/cloud actions.

## 7) Result

**Overall result: BLOCKED**

Blocked because the existing pytest harness is hard-bound to the protected shared test DB (`myosotis_usa_squad_test`) and is destructive to data; running the requested D1 pytest module safely on a disposable DB is not possible without an approved harness/code change.

## Recommended next safe step (requires Owner approval)
Approve a minimal, safety-reviewed test-harness adjustment (separate task) that allows tests to run ONLY against an explicitly named disposable DB (never main/test), then rerun D1-V on that disposable DB.
