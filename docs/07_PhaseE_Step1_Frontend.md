# Phase E Step 1 — Frontend Dashboard & Finance Center Foundation

Status: implemented and test-verified on `myosotis_usa_squad_test`.  
Boundary: stops before Step 2. No AI provider, WhatsApp, contracts, forecasting, migration, or deployment work.

## 1) Scope

- Owner navigation: 7 items — Executive Dashboard, AI Workspace, Finance Center, Contracts, Task Center, Reports, Activity Logs.
- Non-finance Owner modules are explicit placeholders: no fake data, no fake endpoints, no mutation controls.
- Owner Dashboard reads the executive aggregate endpoint and Owner-only transaction/approval lists from the Phase D backend.
- Finance Center foundation has 5 tabs: Overview, Transactions, Approvals, Chart of Accounts, Journals.
- All money is displayed as IDR. Balances come only from posted journal lines. No opening balances, historical numbers, or dummy figures are injected by the frontend.

## 2) Finance correctness rules

- Total assets are never presented as cash balance. Cash, bank, cash equivalents, AR, AP, income, expense, and net cashflow are separate widgets.
- There is no quick-post, mass-approval, checkbox bulk action, or direct ledger-posting control.
- Approve/Reject require a confirmation dialog. Reject requires a reason that is sent to the backend.
- Backend RBAC remains the source of truth. Frontend route guards only shape the UI.

## 3) Management restriction

- Management sees the single Executive Dashboard nav item and aggregate widgets only.
- The UI does not call finance detail endpoints for Management.
- A direct URL to `/finance` is redirected to `/access-denied`.
- Direct API probe to `/api/v1/finance/transactions` with a Management session returned HTTP 403 from the backend.

## 4) Security/session preservation

- Session cookie remains HttpOnly; no session token is stored in `localStorage` or `sessionStorage`.
- CSRF token is still sent through the existing CSRF cookie/header flow.
- 401, 403, 409, 422, rate-limit, server, and network failures are rendered as generic safe messages. Raw backend detail is not shown in the UI or console by the feature code.

## 5) API contract note

`GET /api/v1/finance/accounts` returns a bare JSON array. The frontend client accepts both that contract and a wrapped `{ items }` form for safety. Other finance list endpoints keep the `{ status, items }` / `{ status, summary }` envelope.

## 6) Verification performed

- Frontend: `npm test -- --run` — 5 files, 23 tests passed.
- Frontend: `npm run build` — passed (`tsc -b && vite build`).
- Backend: `python -m pytest -q` on `myosotis_usa_squad_test` — 85 passed, 1 Starlette deprecation warning.
- Live browser on test DB: Owner 7-item nav and all 5 placeholders checked; Finance Center 5 tabs and empty states checked; 390 px viewport smoke checked with visible mobile menu and no horizontal overflow; Management aggregate-only dashboard and `/finance` denial checked.
- Test DB Alembic head remains `0003_phaseD2_coa_hardening`. `backend/.env` still points to the main DB and was not modified.
