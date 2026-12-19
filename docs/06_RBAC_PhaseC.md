# Phase C — RBAC & Agent Permission Enforcement (Implemented Foundation)

Status: implemented (backend foundation, test-verified).  
Scope: backend authorization only. No frontend changes, no finance workflow posting, no AI provider/runtime, no deployment.

## 1) Authorization structure

- **Deny-by-default** for users and agents.
- Central user RBAC definitions: `backend/app/core/permissions.py`
  - `Permission` enum (explicit permissions)
  - `ROLE_PERMISSIONS` allowlist map
  - unknown role => no permissions
- Agent policy definitions: `backend/app/core/agent_permissions.py`
  - per-agent allowed actions
  - per-agent tool allowlist (foundation)
  - per-agent data scopes
  - Char transaction draft field whitelist + forbidden fields
- Central enforcement service (API + direct service use): `backend/app/services/authorization_service.py`
  - `require_user_permission(...)`
  - `authorize_owner_only_action(...)` (owner-only guard foundation)
  - `authorize_agent_action(...)`
  - `authorize_agent_tool(...)`
  - `authorize_agent_scope(...)`
  - `filter_payload_fields(...)` / `authorize_char_transaction_draft_payload(...)`
  - emits audit denial events (`auth.access_denied.*`)
- Reusable FastAPI guard dependency: `backend/app/api/authz.py`
  - `require_permission(Permission.X)`
  - `require_owner()`
- Minimal protected endpoint (aggregate-only, no fake numbers): `GET /api/v1/dashboard/executive` (`backend/app/api/v1/dashboard.py`), protected by `DASHBOARD_EXECUTIVE_READ`.

## 2) Human role permission matrix (Phase C foundation)

| Permission | Owner | Management |
|---|---:|---:|
| `dashboard.executive.read` (Executive Dashboard aggregate read-only) | ✅ | ✅ |
| `finance.raw.read` | ✅ | ❌ |
| `finance.contract_sensitive.read` | ✅ | ❌ |
| `finance.draft.create/update` | ✅ | ❌ |
| `finance.approve/post/reverse` | ✅ | ❌ |
| `finance.config.manage` | ✅ | ❌ |
| `ai.usage.read` | ✅ | ❌ |
| `ai.chat.internal.access` | ✅ | ❌ |
| `ai.command.execute` | ✅ | ❌ |
| `report.internal.read` | ✅ | ❌ |
| `content.draft.create/update/publish` | ✅ | ❌ |
| `task.manage` | ✅ | ❌ |
| `user.manage / role.manage / settings.manage / integration.manage / agent.config.manage / ai.budget.manage` | ✅ | ❌ |

Notes:
- Owner has full explicit permission set.
- Management is limited to **Executive Dashboard aggregate read-only** only.
- Unknown role => denied (and audited).

## 3) Agent policy matrix (Phase C foundation)

| Agent | Allowed | Denied (examples) |
|---|---|---|
| `ran` (content draft only) | Create/update/read content drafts; non-finance content/task scoped actions per allowlist | Any finance read/write, finance tools, publish content, settings/finance mutations |
| `char` (finance draft only) | Create/update/read finance drafts; scoped finance reads for drafting (master data/transactions/contracts/budgets/ledger balances) | Approve/post/reverse, ledger write, finance config change, forbidden/unknown transaction fields |
| `racha` (finance read only) | Read finance summaries/data per scope; create report/forecast/analysis artifacts | Any finance mutation, approve/post/reverse, finance draft creation, budget/contract/settings changes |

Char field whitelist (transaction draft payload): `transaction_type, direction, transaction_date, effective_at, amount_idr, currency, description, counterparty_name, account_id, category_id, fund_id, obligation_id, contract_id, external_reference, notes, source_channel, attachment_ids`.
Forbidden fields include approval/post/reversal/status/actor/system/ledger/balance fields (explicitly denied).

## 4) Audit coverage (Phase C)

Recorded (best-effort, redacted by audit service):
- `auth.access_denied.role_unknown`
- `auth.access_denied.permission`
- `auth.access_denied.owner_only` (foundation)
- `auth.access_denied.agent_unknown`
- `auth.access_denied.agent_inactive_or_missing`
- `auth.access_denied.agent_permission`
- `auth.access_denied.agent_tool`
- `auth.access_denied.agent_scope`
- `auth.access_denied.agent_field`
- `auth.access_denied.agent_payload_invalid`

Existing Phase A/B audit events remain unchanged (`auth.login_*`, `auth.logout`, etc.). No secrets/tokens/passwords logged.

## 5) Safety / compatibility notes

- No schema/migration changes. No DB reset. No main DB use in tests.
- Phase A/B security controls retained (Argon2id, HttpOnly session cookie, CSRF signed double-submit, Origin validation, CORS allowlist, session expiry/revocation, rate limit).
- Frontend unchanged in this phase.
- No AI provider/runtime, no finance posting workflow, no publishing.
