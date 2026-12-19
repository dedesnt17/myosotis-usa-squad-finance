# D1-V4 — Regression Failure Investigation & Test Repair

**Date:** 2026-12-19  
**Phase:** D1-V4  
**Status:** **PASS** (both D1-V3 failures resolved; full D1 finance security regression module passed on fresh disposable DB)

## Objective
Investigate and fix the two D1-V3 failures, then rerun the complete D1 Finance API security regression module on a fresh disposable PostgreSQL database with no security weakening.

## Protected DB safety (confirmed before and after)
Protected DBs (never touched): `myosotis_usa_squad`, `myosotis_usa_squad_test`.

Read-only identity checks (before run, and rechecked after cleanup):
- `myosotis_usa_squad`: actual=`myosotis_usa_squad`, alembic=`0005_f2_user_mgmt_schema`, users=0, active_owners=0
- `myosotis_usa_squad_test`: actual=`myosotis_usa_squad_test`, alembic=`0005_f2_user_mgmt_schema`, users=1, active_owners=1

No pytest/migration/cleanup/bootstrap/TRUNCATE/DELETE/DROP/reset executed against protected DBs. Only local `postgres` admin DB was used for create/drop/list of the disposable DB.

## Pre-flight inspection (read-only)
Inspected:
- `backend/tests/test_phaseD1_finance_api_security.py` (failing module)
- `backend/tests/conftest.py` (disposable/shared harness)
- `backend/tests/db_safety.py` (disposable safety guards)
- `backend/app/api/v1/finance.py` (CSRF/Origin guard placement)
- `backend/app/core/csrf.py` (Origin + double-submit + session-bound CSRF validation)
- `backend/app/api/v1/auth.py` (login issues session cookie + CSRF cookie)
- `backend/app/api/deps.py` (session auth dependency)

## Failure A — Owner submit returned 403 (investigated)

### Failing test
`test_finance_patch_and_action_mutations_require_csrf_origin_and_non_owner_denied`

### Symptom (D1-V3)
`assert 403 == 200` on `POST /api/v1/finance/transactions/{tx_id}/submit` after a valid Owner PATCH.

### Investigation (request lifecycle)
- Finance mutating endpoints enforce auth/RBAC dependencies first, then call `validate_origin_and_csrf(...)` inside handler (`app/api/v1/finance.py`).
- CSRF validation (`app/core/csrf.py`) requires: valid Origin, CSRF cookie present, `X-CSRF-Token` header present, header == cookie (double-submit), valid signature/purpose (`authenticated`), and token subject bound to current session id.
- Login (`/api/v1/auth/login`) sets a new session cookie and a new authenticated CSRF cookie for that session.
- The original test used **one shared `TestClient`** for both Owner and Management logins. After Owner login it captured `owner_headers` (including Owner CSRF header value), then logged in as Management on the same client. That login overwrote the client's cookie jar with Management session+CSRF cookies.
- The subsequent "non-owner denied" request was sent with `mgmt_headers` (correct for mgmt client state) and passed (403). But the later "Owner can submit..." request reused `owner_headers` (old Owner CSRF header) while the shared cookie jar now held Management session/CSRF cookies. This makes CSRF validation fail (header/cookie mismatch and/or session binding mismatch) — **403 is correct security behavior**.

### Root cause
**Test defect (client/cookie-jar isolation).** The test mixed two authenticated user sessions in one `TestClient` cookie jar, corrupting the Owner CSRF/session context. Not a Finance API security defect and not an Origin/CSRF implementation defect.

### Repair (minimal, test-only)
- Use separate `TestClient` instances (`owner_client`, `mgmt_client`) for Owner and Management flows.
- Keep all security assertions intact (missing CSRF rejected, missing Origin rejected, valid Owner mutation succeeds, non-owner denied, no mutation on denied request).
- No application source changes.

## Failure B — DetachedInstanceError (investigated)

### Failing test
`test_finance_reject_cancel_post_reverse_require_csrf_origin`

### Symptom (D1-V3)
`sqlalchemy.orm.exc.DetachedInstanceError` when accessing `a["cash"].id` after previous DB session closed.

### Investigation
- Test created ORM objects inside `with Session(test_engine) as db:` blocks and then accessed lazy/expired ORM attributes (`a["cash"].id`, `a["income"].id`) after session close in later setup steps.
- This is ORM session-lifetime misuse in test setup.

### Root cause
**Test defect (detached ORM object access / session lifetime).**

### Repair (minimal, test-only)
- Capture primitive IDs (`cash_id`, `income_id`) while the session is active.
- Re-query the Owner user in subsequent sessions when creating additional drafts.
- No production finance behavior changes.

## Files changed
- `backend/tests/test_phaseD1_finance_api_security.py` — test-only fixes for Failure A (separate clients per role) and Failure B (capture IDs / re-query within active session). Security assertions unchanged.

No changes to:
- `backend/app/api/v1/finance.py`
- `backend/app/core/csrf.py`
- auth/RBAC/app runtime logic
- `.env` / secrets / prod config
- migrations

## Security behavior before/after
- **Before:** D1 CSRF+Origin hardening was present in finance mutation endpoints; regression module had two test defects causing false-negative/errored validation run.
- **After:** Same security enforcement (Origin validation + double-submit CSRF + authenticated purpose + session binding + Owner-only RBAC). Regression module now correctly isolates sessions and validates expected behavior; full module passes.

No security assertions weakened or removed.

## Regression coverage (confirmed by actual assertions in module)
- **Origin/CSRF:** missing CSRF rejected (403), invalid Origin rejected (403), CSRF mismatch rejected (403), valid CSRF+Origin accepted.
- **Finance mutations:** account PATCH protected; transaction draft create; draft PATCH; submit/approve/reject/cancel/post/reverse actions covered.
- **Authorization:** non-owner (management) denied with valid CSRF and no mutation; Owner allowed with valid CSRF+Origin.
- **Side effects:** rejected create attempts leave transaction count at 0; rejected submit leaves draft status unchanged; rejected reject leaves pending_approval unchanged; rejected post/reverse do not create extra journal entries (only 1 journal for posted tx3).
- **Read-only:** GET finance endpoints return 200 without mutation CSRF headers.

Coverage gaps still not explicitly asserted in this module (unchanged, noted): invalid CSRF purpose, CSRF session-mismatch as a dedicated case, unauthenticated mutation 401 case, PUT/DELETE N/A (no such finance endpoints).

## Execution sequence / commands
1. Read-only inspection of failing tests and CSRF/auth/finance code.
2. Safety identity check (protected DBs) — read-only.
3. Test-only repairs applied.
4. Syntax check:
   - `python -m py_compile tests\test_phaseD1_finance_api_security.py` (PASS)
5. Fresh disposable DB created (local PostgreSQL, admin connection to `postgres` only): `myosotis_usa_squad_d1v4_disposable`
   - pre-create existence check: not found
   - post-create identity check: `SELECT current_database()` = `myosotis_usa_squad_d1v4_disposable`
6. Final safety gate before migration (disposable env only): SQLAlchemy connect + `SELECT current_database()` verified exact target.
7. Migration (disposable DB only, process env):
   - Env: `MYOSOTIS_TEST_MODE=disposable`, `MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1`, `MYOSOTIS_DISPOSABLE_DATABASE_URL=<dedicated local disposable URL>`
   - Command: `python -m alembic upgrade head`
   - Result: return code 0
8. Post-migration identity check: `current_database()` = `myosotis_usa_squad_d1v4_disposable`; Alembic head target = `0005_f2_user_mgmt_schema`.
9. Pytest (disposable DB only, same env):
   - Command: `python -m pytest tests/test_phaseD1_finance_api_security.py -q`
   - Result: **5 passed, 1 warning in 2.36s** (return code 0)
10. Cleanup (safe): verified no active connections and exact DB identity, dropped only `myosotis_usa_squad_d1v4_disposable`; verified absent after drop.

## Disposable DB identity / isolation
- Disposable DB: `myosotis_usa_squad_d1v4_disposable` (fresh, local, dedicated)
- Host: localhost (127.0.0.1/localhost local Postgres)
- Verified by actual connection `SELECT current_database()` at: creation, pre-migration gate, post-migration check.
- Not reused; not protected; dropped after verification.
- Final DB list: `myosotis_usa_squad`, `myosotis_usa_squad_test`, `postgres`.

## Pytest summary
- **5 passed, 0 failed, 0 skipped, 0 errors, 1 warning** (existing StarletteDeprecationWarning)
- Duration: 2.36s

## Side-effect verification
- Rejected invalid CSRF/Origin/mismatch create requests: no transaction created (asserted).
- Rejected invalid mutation/action requests: transaction status unchanged where asserted.
- Rejected reverse/post-invalid path: no extra journal side effects (asserted count == 1).
- Non-owner valid-CSRF request denied and no mutation (asserted).
- Valid Owner flows succeeded (create/patch/submit/approve/reject/cancel/post/reverse).

## Cleanup status
- `myosotis_usa_squad_d1v4_disposable` dropped successfully after identity + no-active-connections check.
- No leftover disposable DB from this phase.

## Remaining risks / gaps
- Test module still does not explicitly cover invalid CSRF purpose and session-mismatch token cases as named scenarios (existing gap; not introduced by D1-V4).
- Unauthenticated-mutation-denied case is not a dedicated named test in this module.
- One non-blocking StarletteDeprecationWarning remains.
- Alembic revision readback in the ad-hoc script returned null in one field, but migration command returned 0, schema was usable, and tests passed on fresh DB; post-run protected DB identity checks remained clean.

## Final confirmations
- `myosotis_usa_squad` untouched.
- `myosotis_usa_squad_test` untouched.
- Owner data preserved (test DB still has 1 active owner).
- No OpenRouter real usage.
- No cloud/deployment/DNS activity.
- No D2 work.
