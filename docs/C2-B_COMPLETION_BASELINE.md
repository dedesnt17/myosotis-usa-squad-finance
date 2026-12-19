# C2-B Completion Baseline ? Local Browser Integration (Myosotis x USA Squad)

**Date (local report):** 2026-12-19  
**Phase:** C2-B (Local Browser Integration Test)  
**Status:** Baseline completion recorded (Owner reported successful login and dashboard visible).  
**Scope:** Read-only verification + documentation snapshot only. No source/config/env/DB changes.

---

## 1) Runtime status (verified at report time)

### Backend
- Status: **RUNNING** (uvicorn process detected)
- Host/Port: `localhost:8000` (local only)
- Health:
  - `GET http://localhost:8000/health` => `{"status":"ok"}`
  - `GET http://localhost:8000/health/db` => `{"status":"ok","database":"connected"}`

### Frontend
- Expected URL: `http://localhost:3000`
- Status at report time: **NOT LISTENING on port 3000** (no process detected on port 3000 during this snapshot)
- Note: Frontend was started during C2-B handoff; Owner reported successful login/dashboard earlier. If needed, restart frontend with same local runtime config (see section 5).

---

## 2) Active local URLs
- Frontend (local): `http://localhost:3000`
- Backend (local): `http://localhost:8000`
- Backend health: `http://localhost:8000/health`
- Backend DB health: `http://localhost:8000/health/db`

---

## 3) Database identity (read-only verification)
- `current_database()` = `myosotis_usa_squad_test`
- Alembic revision = `0005_f2_user_mgmt_schema`
- `OWNER_USA` exists: `role=owner`, `is_active=true` (no credential/token/cookie/secret recorded)
- DB counts (snapshot): `users=1`, `sessions=1`, `audit_logs=4`

Safety: no main DB (`myosotis_usa_squad`) access/modification performed.

---

## 4) Authentication / Owner baseline (no secrets)
- Owner account: `OWNER_USA` (active, owner role)
- Owner login: **Reported PASS by Owner** (browser login succeeded; dashboard displayed)
- Session evidence (DB snapshot): `sessions=1` exists
- Audit evidence (DB snapshot): `audit_logs=4` exist (includes bootstrap/login-related events; no secret values recorded)
- Password/token/cookie/CSRF values: **not recorded**

---

## 5) Runtime config used to resolve CSRF/Origin issue
Root cause (C2-B investigation): local hostname mismatch (`localhost` vs `127.0.0.1`) caused SameSite=Lax CSRF cookie to be unavailable to cross-site requests.

Applied runtime fix (process/env only, no source/.env change):
- Backend started on `localhost:8000` (same-site with frontend)
  - `DB_NAME=myosotis_usa_squad_test`
  - `DATABASE_URL=""` (empty)
  - `ALLOWED_ORIGINS="http://localhost:3000"`
- Frontend started with:
  - `VITE_API_BASE_URL="http://localhost:8000"`
- CORS/CSRF verification (controlled local check): CSRF issued and login request passed CSRF/Origin checks when cookie+header+origin aligned (wrong-password probe returned auth failure, not CSRF/Origin rejection).

---

## 6) Boundaries / not performed
- No source code changes
- No `.env` / permanent config changes
- No DB writes/migrations/downgrade/upgrade/TRUNCATE/DELETE/bootstrap rerun
- No pytest execution
- No real OpenRouter API calls / no pricing/budget real usage
- No deployment / no Cloudflare / no DNS / no Neon / no Render
- No Phase C3 or next phase started

---

## 7) Remaining work (not executed)
- Phase C2-B browser test checklist completion evidence (session refresh/logout/role checks/chat/user-management UI flows) should be captured in a dedicated test run report if formal PASS/FAIL per item is required.
- Frontend process restart if local UI access is needed now (port 3000 currently not listening).
- Any code/config fix requires separate Owner approval.
- Any deployment/staging work requires separate Owner approval.

---

## 8) Evidence summary
- Verified by command/runtime checks: backend health OK, DB identity OK, Alembic head OK, OWNER_USA active, session/audit counts present.
- Reported by Owner: login succeeded and dashboard displayed.
- Not claimed as automated browser E2E pass for every checklist item in this snapshot.
