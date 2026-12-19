# Myosotis × USA Squad — Database Schema & Architecture V1.3

**Status:** Draft specification for Owner review before Alembic initialization  
**Supersedes:** `docs/03_Database_Schema_V1.2.md` (V1.2 kept intact for reference)  
**Target RDBMS:** PostgreSQL (15+ / 19 local) with SQLAlchemy 2.x, Psycopg 3, and Alembic  
**Currency / Timezone:** `IDR` (`NUMERIC(18, 2)` for money, `NUMERIC(14, 4)` for AI cost) / Stored in `UTC` (`TIMESTAMPTZ`), displayed in `Asia/Jakarta`

---

## 1. Purpose and Architectural Changes from V1.2

V1.3 resolves all schema inconsistencies, missing domains, and financial integrity gaps identified during the Database Architecture Audit, and incorporates the approved Owner decisions:

1. **Ran isolated from finance:** Ran is strictly prohibited from reading or creating financial drafts, transactions, approvals, or ledger entries. Added dedicated `content_drafts` and `content_approvals` tables for Ran's publication workflow (publication after Owner approval is manual in V1).
2. **Management restricted to Executive Dashboard (read-only aggregates):** Management may only view aggregated Executive Dashboard KPIs, charts, and summaries. Management cannot view raw transaction lists, detailed ledger rows, standalone Racha internal reports, `ai_usage` details, `owner/settings`, sensitive contract details, AI chat mutations, or write endpoints.
3. **AI Usage detail is Owner-only:** Updated the access matrix and added `ai_budget_months` to enforce monthly budget alerts (Rp50,000 warning, Rp70,000 follow-up warning) and hard blocking at Rp80,000 pending Owner review (with Rp20,000 reserve under the Rp100,000 target cap).
4. **Owner approval triggers automatic atomic posting:** Approving a transaction (`POST /api/v1/finance/transactions/{id}/approve`) records `transaction_approvals` and atomically transitions the transaction through `approved` to `posted` while creating balanced `ledger_entries` in a single ACID database transaction. Standalone posting without Owner approval is disallowed.
5. **Provably balanced double-entry ledger:** Added `ledger_accounts` (Chart of Accounts), positive single-sided `debit`/`credit` row constraints, mandatory `transaction_approval_id` FK on `ledger_entries`, and a commit-time balanced sum invariant (`SUM(debit) = SUM(credit)`).
6. **Cash-basis ledger + sub-ledger `obligations`:** Unpaid payables and receivables are tracked separately in `obligations` and never reduce cash balances or generate `ledger_entries`. Cash movements enter `ledger_entries` only when actual payment or receipt occurs (`payment_status IN ('paid', 'partially_paid')`), preventing double-counting. Added `reconciliations` plus controlled `opening_balance` transactions.
7. **Complete domain coverage:** Added `reports` (Racha), `attachments` (evidence metadata), `conversations.summary_text` (bounded AI context), unified `whatsapp_messages` as a 1:1 extension of canonical `messages`, and `webhook_events.idempotency_hash`.
8. **Production column & constraint precision:** Defined PKs, FKs, PostgreSQL data types, nullability, `UNIQUE` constraints, `CHECK` constraints, indexes, `ON DELETE` rules, and immutability rules.

---

## 2. Global PostgreSQL & Alembic Standards

- **Primary Keys:** `UUID` (`uuid` type, generated via `uuid4` or PostgreSQL `gen_random_uuid()`).
- **Timestamps:** `TIMESTAMPTZ` stored in UTC (`DEFAULT now()`). UI renders in `Asia/Jakarta`.
- **Money & Cost Precision:**
  - Financial amounts: `NUMERIC(18, 2)` with explicit `currency CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`. Floating-point types (`FLOAT`, `DOUBLE PRECISION`) are strictly forbidden.
  - AI estimated cost: `NUMERIC(14, 4)` so micro-costs per request accumulate accurately before rounding.
- **SQLAlchemy Constraint Naming Convention (Required before Alembic Revision 001):**
  - `pk`: `pk_%(table_name)s`
  - `fk`: `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`
  - `uq`: `uq_%(table_name)s_%(column_0_name)s`
  - `ck`: `ck_%(table_name)s_%(constraint_name)s`
  - `ix`: `ix_%(table_name)s_%(column_0_name)s`
- **Default Foreign Key Delete Policy:** `ON DELETE RESTRICT` for all financial, governance, and audit references so parent deletions cannot silently erase history. `ON DELETE CASCADE` is permitted only on pure child/ephemeral records (`sessions`, `messages`, `task_events`, `forecast_periods`, `whatsapp_messages`).

---

## 3. Data Deletion & Immutability Policy

### 3.1 Strictly Immutable Tables (Append-Only — No `UPDATE`, No `DELETE`)
Enforced at both application service layer and PostgreSQL `BEFORE UPDATE OR DELETE` triggers:
- `ledger_entries` (corrections only via linked reversal + replacement entries)
- `obligation_payments` (immutable settlement sub-ledger; corrections only via linked `entry_type = 'reversal'` entries)
- `transaction_approvals`
- `content_approvals`
- `audit_logs`
- `ai_usage`
- `task_events`

### 3.2 Protected Business Records (No Hard `DELETE` Allowed)
Must use status transitions (`reversed`, `cancelled`, `archived`, `inactive`) instead of `DELETE`:
- `transactions`, `obligations`, `contracts`, `contract_payments`, `sponsors`, `reconciliations`, `budgets`, `ledger_accounts`, `financial_accounts`, `funds`, `categories`
- `reports`, `content_drafts`, `users` (deactivate via `is_active = FALSE`), `agents`, `whatsapp_accounts`, `whatsapp_authorized_senders`
- `attachments` linked to financial/contract/reconciliation entities (use `is_archived = TRUE`; never purge physical evidence files)

### 3.3 Records Eligible for Controlled Cleanup / Deletion
- Expired or revoked `sessions` (retention cleanup).
- Non-disputed `webhook_events` older than retention policy after `processed` or `duplicate_ignored`.
- Unsubmitted/abandoned `forecasts` in `draft` status (cascades to `forecast_periods`) or non-financial ephemeral attachments only if not referenced by any posted/approved record.

---

## 4. Access & Permission Matrix (Backend-Enforced)

### 4.1 Human Roles
| Capability / Domain | Owner (`owner`) | Management (`management`) |
|---|---|---|
| View Executive Dashboard (KPIs, charts, aggregate summaries) | Yes | Yes (Read-only aggregates only) |
| View raw transaction lists / detailed finance ledger | Yes | **No** |
| View standalone Racha internal reports (`reports`) | Yes | **No** |
| View sensitive contract terms & payment details | Yes | No |
| Create / edit financial draft | Yes | No |
| Approve / reject financial transaction (triggers auto-posting) | Yes | No |
| Reverse posted transaction | Yes | No |
| Manage accounts, funds, budgets, reconciliations, opening balances | Yes | No |
| View AI Usage details & monthly AI budget | Yes | **No** (Owner-only) |
| Interact with AI Team Chat / trigger AI runs | Yes | No |
| Manage Task Center / approve or publish Ran content drafts | Yes | No |
| Manage users, settings, WhatsApp integrations | Yes | No |
| Execute Owner WhatsApp commands | Yes (authorized sender only) | No |

### 4.2 AI Employee Roles
| Agent Key | Role | Allowed Writes | Read Scope | Forbidden Actions |
|---|---|---|---|---|
| `ran` | News Writer | `content_drafts`, chat `messages` (non-finance), `tasks` (non-finance) | Content drafts, approved source materials, non-finance conversations/tasks | **Zero read/write access** to any finance, contract, sponsor, ledger, or budget table; cannot approve or publish content |
| `char` | Accountant | `transactions` (`draft`, `pending_information`, `pending_owner_approval`), `obligations`, `reconciliations` (`draft`), finance `attachments` | Finance master data, transactions, obligations, contracts, budgets, ledger balances | Cannot write `transaction_approvals` or `ledger_entries`; cannot set `approved`, `posted`, `rejected`, or `reversed`; cannot delete financial history |
| `racha` | Report Maker | `reports`, `forecasts`, `forecast_periods` | **Read-only** across financial summaries, transactions, budgets, obligations, reports, tasks | Cannot create/edit/approve/post/reverse transactions, ledger entries, budgets, contracts, or system settings |

---

## 5. Final Table Specifications

### Group A: Identity, Governance & Audit (5 Tables)

#### 1. `users`
- `id`: `UUID PK`
- `username`: `VARCHAR(64) NOT NULL UNIQUE`
- `password_hash`: `TEXT NOT NULL` (Argon2id or bcrypt)
- `display_name`: `VARCHAR(120) NOT NULL`
- `role`: `VARCHAR(20) NOT NULL CHECK (role IN ('owner', 'management'))`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `last_login_at`: `TIMESTAMPTZ NULL`
- **Indexes/Constraints:** Partial unique index `uq_users_active_management` on `(role) WHERE role = 'management' AND is_active = TRUE` (enforces one active shared Management account).

#### 2. `sessions`
- `id`: `UUID PK`
- `user_id`: `UUID NOT NULL FK -> users(id) ON DELETE CASCADE`
- `session_token_hash`: `VARCHAR(128) NOT NULL UNIQUE`
- `device_metadata_json`: `JSONB NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `expires_at`: `TIMESTAMPTZ NOT NULL`
- `revoked_at`: `TIMESTAMPTZ NULL`
- `last_seen_at`: `TIMESTAMPTZ NULL`
- **Constraints/Indexes:** `CHECK (expires_at > created_at)`, `INDEX ix_sessions_user_expires (user_id, expires_at)`.

#### 3. `agents`
*(Defined early so `audit_logs`, `messages`, `tasks`, and `transactions` can reference `agents.id` cleanly.)*
- `id`: `UUID PK`
- `key`: `VARCHAR(20) NOT NULL UNIQUE CHECK (key IN ('ran', 'char', 'racha'))`
- `display_name`: `VARCHAR(80) NOT NULL`
- `role_description`: `TEXT NOT NULL`
- `access_scope`: `VARCHAR(32) NOT NULL CHECK (access_scope IN ('content_draft_only', 'finance_draft_only', 'finance_readonly'))`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

#### 4. `audit_logs` *(Immutable)*
- `id`: `UUID PK`
- `actor_type`: `VARCHAR(16) NOT NULL CHECK (actor_type IN ('user', 'agent', 'system'))`
- `actor_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `actor_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `action`: `VARCHAR(80) NOT NULL`
- `entity_type`: `VARCHAR(64) NOT NULL`
- `entity_id`: `UUID NULL`
- `before_json`: `JSONB NULL`
- `after_json`: `JSONB NULL`
- `source_channel`: `VARCHAR(20) NOT NULL CHECK (source_channel IN ('web', 'whatsapp', 'system'))`
- `correlation_id`: `UUID NOT NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:**
  - `CHECK ((actor_type = 'user' AND actor_user_id IS NOT NULL AND actor_agent_id IS NULL) OR (actor_type = 'agent' AND actor_agent_id IS NOT NULL AND actor_user_id IS NULL) OR (actor_type = 'system' AND actor_user_id IS NULL AND actor_agent_id IS NULL))`
  - `INDEX ix_audit_logs_entity (entity_type, entity_id, created_at DESC)`
  - `INDEX ix_audit_logs_correlation (correlation_id)`

#### 5. `system_settings`
- `id`: `UUID PK`
- `setting_key`: `VARCHAR(100) NOT NULL UNIQUE`
- `setting_value_json`: `JSONB NOT NULL`
- `is_sensitive`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `updated_by_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

---

### Group B: Conversations, AI Orchestration, Budget & Ran Content (7 Tables)

#### 6. `conversations`
- `id`: `UUID PK`
- `title`: `VARCHAR(200) NULL`
- `conversation_type`: `VARCHAR(30) NOT NULL CHECK (conversation_type IN ('web_group_chat', 'whatsapp_direct', 'system'))`
- `channel`: `VARCHAR(20) NOT NULL CHECK (channel IN ('web', 'whatsapp'))`
- `external_channel_ref`: `VARCHAR(120) NULL`
- `summary_text`: `TEXT NULL` (bounded context summary to control token spend)
- `summarized_until_at`: `TIMESTAMPTZ NULL`
- `created_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `is_archived`: `BOOLEAN NOT NULL DEFAULT FALSE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Indexes:** `INDEX ix_conversations_channel_updated (channel, updated_at DESC)`.

#### 7. `agent_runs`
- `id`: `UUID PK`
- `agent_id`: `UUID NOT NULL FK -> agents(id) ON DELETE RESTRICT`
- `conversation_id`: `UUID NULL FK -> conversations(id) ON DELETE RESTRICT`
- `requested_by_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'blocked_budget', 'timed_out'))`
- `started_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `finished_at`: `TIMESTAMPTZ NULL`
- `error_code`: `VARCHAR(64) NULL`
- `correlation_id`: `UUID NOT NULL`
- **Constraints/Indexes:** `CHECK (finished_at IS NULL OR finished_at >= started_at)`, `INDEX ix_agent_runs_agent_started (agent_id, started_at DESC)`.

#### 8. `messages`
- `id`: `UUID PK`
- `conversation_id`: `UUID NOT NULL FK -> conversations(id) ON DELETE CASCADE`
- `sender_type`: `VARCHAR(16) NOT NULL CHECK (sender_type IN ('user', 'agent', 'system'))`
- `sender_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `agent_run_id`: `UUID NULL FK -> agent_runs(id) ON DELETE SET NULL`
- `reply_to_message_id`: `UUID NULL FK -> messages(id) ON DELETE SET NULL`
- `content`: `TEXT NOT NULL`
- `content_type`: `VARCHAR(30) NOT NULL DEFAULT 'text' CHECK (content_type IN ('text', 'markdown', 'draft_card', 'approval_card', 'system_notice'))`
- `channel`: `VARCHAR(20) NOT NULL CHECK (channel IN ('web', 'whatsapp'))`
- `status`: `VARCHAR(24) NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'pending', 'sent', 'failed'))`
- `metadata_json`: `JSONB NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:**
  - `CHECK ((sender_type = 'user' AND sender_user_id IS NOT NULL AND agent_id IS NULL) OR (sender_type = 'agent' AND agent_id IS NOT NULL AND sender_user_id IS NULL) OR (sender_type = 'system' AND sender_user_id IS NULL AND agent_id IS NULL))`
  - `INDEX ix_messages_conv_created (conversation_id, created_at ASC)`

#### 9. `ai_usage` *(Immutable, Owner-only)*
- `id`: `UUID PK`
- `agent_run_id`: `UUID NOT NULL FK -> agent_runs(id) ON DELETE RESTRICT`
- `billing_month`: `CHAR(7) NOT NULL CHECK (billing_month ~ '^[0-9]{4}-[0-9]{2}$')` (Asia/Jakarta month `YYYY-MM`)
- `provider`: `VARCHAR(60) NOT NULL`
- `model`: `VARCHAR(100) NOT NULL`
- `input_units`: `INTEGER NOT NULL DEFAULT 0 CHECK (input_units >= 0)`
- `output_units`: `INTEGER NOT NULL DEFAULT 0 CHECK (output_units >= 0)`
- `estimated_cost_idr`: `NUMERIC(14, 4) NOT NULL DEFAULT 0 CHECK (estimated_cost_idr >= 0)`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('recorded', 'estimated', 'failed'))`
- `safe_metadata_json`: `JSONB NULL` (never store API keys or sensitive prompts)
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Indexes:** `INDEX ix_ai_usage_month_status (billing_month, status, created_at)`.

#### 10. `ai_budget_months` *(Owner-only)*
- `id`: `UUID PK`
- `billing_month`: `CHAR(7) NOT NULL UNIQUE CHECK (billing_month ~ '^[0-9]{4}-[0-9]{2}$')`
- `target_cap_idr`: `NUMERIC(14, 2) NOT NULL DEFAULT 100000.00 CHECK (target_cap_idr > 0)`
- `internal_limit_idr`: `NUMERIC(14, 2) NOT NULL DEFAULT 80000.00 CHECK (internal_limit_idr > 0)`
- `reserve_idr`: `NUMERIC(14, 2) NOT NULL DEFAULT 20000.00 CHECK (reserve_idr >= 0)`
- `spent_idr`: `NUMERIC(14, 4) NOT NULL DEFAULT 0 CHECK (spent_idr >= 0)`
- `alert_50k_sent_at`: `TIMESTAMPTZ NULL`
- `alert_70k_sent_at`: `TIMESTAMPTZ NULL`
- `blocked_80k_at`: `TIMESTAMPTZ NULL`
- `owner_override_limit_idr`: `NUMERIC(14, 2) NULL`
- `owner_override_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (internal_limit_idr + reserve_idr = target_cap_idr)`, `CHECK (owner_override_limit_idr IS NULL OR owner_override_limit_idr >= internal_limit_idr)`.
- **Threshold Rules:** `50000.00` IDR triggers warning (`alert_50k_sent_at`), `70000.00` IDR triggers follow-up warning (`alert_70k_sent_at`), `80000.00` IDR blocks new AI runs (`blocked_80k_at`) until Owner review/override; `20000.00` IDR reserve stays protected under the `100000.00` IDR cap.

#### 11. `content_drafts` *(Ran's domain — strictly isolated from finance)*
- `id`: `UUID PK`
- `title`: `VARCHAR(200) NOT NULL`
- `content_type`: `VARCHAR(30) NOT NULL CHECK (content_type IN ('headline', 'caption', 'article', 'interview', 'match_report', 'news'))`
- `body`: `TEXT NOT NULL`
- `source_references_json`: `JSONB NOT NULL DEFAULT '[]'` (approved facts/sources used)
- `created_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `created_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `agent_run_id`: `UUID NULL FK -> agent_runs(id) ON DELETE SET NULL`
- `status`: `VARCHAR(30) NOT NULL CHECK (status IN ('draft', 'pending_owner_approval', 'approved', 'rejected', 'published', 'archived'))` *(In V1, `published` is recorded manually by Owner after manual external publication; no automated publishing integration exists.)*
- `approved_at`: `TIMESTAMPTZ NULL`
- `published_at`: `TIMESTAMPTZ NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `CHECK ((created_by_agent_id IS NOT NULL) <> (created_by_user_id IS NOT NULL))`, `INDEX ix_content_drafts_status (status, updated_at DESC)`.

#### 12. `content_approvals` *(Immutable)*
- `id`: `UUID PK`
- `content_draft_id`: `UUID NOT NULL FK -> content_drafts(id) ON DELETE RESTRICT`
- `approver_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `decision`: `VARCHAR(20) NOT NULL CHECK (decision IN ('approved', 'rejected'))`
- `note`: `TEXT NULL`
- `decided_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Indexes:** `INDEX ix_content_approvals_draft (content_draft_id, decided_at DESC)`.

---

### Group C: Task Center, Racha Reports & Evidence Attachments (4 Tables)

#### 13. `tasks`
- `id`: `UUID PK`
- `title`: `VARCHAR(200) NOT NULL`
- `description`: `TEXT NULL`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('todo', 'in_progress', 'blocked', 'done', 'cancelled'))`
- `priority`: `VARCHAR(16) NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'urgent'))`
- `assigned_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `assigned_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `created_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `created_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `due_at`: `TIMESTAMPTZ NULL`
- `completed_at`: `TIMESTAMPTZ NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:**
  - `CHECK (NOT (assigned_user_id IS NOT NULL AND assigned_agent_id IS NOT NULL))`
  - `CHECK ((created_by_user_id IS NOT NULL) <> (created_by_agent_id IS NOT NULL))`
  - `INDEX ix_tasks_status_due (status, due_at)`

#### 14. `task_events` *(Immutable)*
- `id`: `UUID PK`
- `task_id`: `UUID NOT NULL FK -> tasks(id) ON DELETE CASCADE`
- `actor_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `actor_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `event_type`: `VARCHAR(40) NOT NULL`
- `old_value_json`: `JSONB NULL`
- `new_value_json`: `JSONB NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `CHECK ((actor_user_id IS NOT NULL) <> (actor_agent_id IS NOT NULL))`, `INDEX ix_task_events_task (task_id, created_at ASC)`.

#### 15. `reports` *(Racha's read-only analytical reports)*
- `id`: `UUID PK`
- `title`: `VARCHAR(200) NOT NULL`
- `report_type`: `VARCHAR(40) NOT NULL CHECK (report_type IN ('financial_weekly', 'financial_monthly', 'organizational', 'competitive', 'ad_hoc'))`
- `period_start`: `DATE NOT NULL`
- `period_end`: `DATE NOT NULL`
- `summary_markdown`: `TEXT NOT NULL`
- `metrics_snapshot_json`: `JSONB NOT NULL DEFAULT '{}'`
- `anomaly_flags_json`: `JSONB NOT NULL DEFAULT '[]'`
- `generated_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `generated_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `agent_run_id`: `UUID NULL FK -> agent_runs(id) ON DELETE SET NULL`
- `status`: `VARCHAR(20) NOT NULL DEFAULT 'final' CHECK (status IN ('draft', 'final', 'archived'))`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `CHECK (period_end >= period_start)`, `CHECK ((generated_by_agent_id IS NOT NULL) <> (generated_by_user_id IS NOT NULL))`, `INDEX ix_reports_type_period (report_type, period_end DESC)`.

#### 16. `attachments`
- `id`: `UUID PK`
- `entity_type`: `VARCHAR(30) NOT NULL CHECK (entity_type IN ('transaction', 'contract', 'obligation', 'reconciliation', 'content_draft', 'message'))`
- `entity_id`: `UUID NOT NULL`
- `original_filename`: `VARCHAR(255) NOT NULL`
- `storage_key`: `VARCHAR(512) NOT NULL UNIQUE` (server-generated path outside webroot)
- `mime_type`: `VARCHAR(120) NOT NULL`
- `file_size_bytes`: `BIGINT NOT NULL CHECK (file_size_bytes > 0)`
- `sha256_checksum`: `CHAR(64) NOT NULL`
- `uploaded_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `uploaded_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `is_archived`: `BOOLEAN NOT NULL DEFAULT FALSE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `CHECK ((uploaded_by_user_id IS NOT NULL) <> (uploaded_by_agent_id IS NOT NULL))`, `INDEX ix_attachments_entity (entity_type, entity_id)`.

---

### Group D: Finance, Double-Entry Ledger, Contracts, Obligations & Forecasts (16 Tables)

#### 17. `ledger_accounts` *(Chart of Accounts)*
- `id`: `UUID PK`
- `code`: `VARCHAR(32) NOT NULL UNIQUE`
- `name`: `VARCHAR(120) NOT NULL`
- `account_class`: `VARCHAR(20) NOT NULL CHECK (account_class IN ('asset', 'liability', 'equity', 'income', 'expense'))`
- `normal_balance`: `VARCHAR(10) NOT NULL CHECK (normal_balance IN ('debit', 'credit'))`
- `parent_id`: `UUID NULL FK -> ledger_accounts(id) ON DELETE RESTRICT`
- `is_system`: `BOOLEAN NOT NULL DEFAULT FALSE`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (parent_id IS NULL OR parent_id <> id)`.

#### 18. `financial_accounts`
- `id`: `UUID PK`
- `name`: `VARCHAR(120) NOT NULL UNIQUE`
- `account_type`: `VARCHAR(24) NOT NULL CHECK (account_type IN ('cash', 'bank', 'e_wallet', 'clearing'))`
- `ledger_account_id`: `UUID NOT NULL FK -> ledger_accounts(id) ON DELETE RESTRICT` (asset account in Chart of Accounts)
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

#### 19. `funds`
- `id`: `UUID PK`
- `name`: `VARCHAR(120) NOT NULL UNIQUE`
- `description`: `TEXT NULL`
- `is_restricted`: `BOOLEAN NOT NULL DEFAULT FALSE`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

#### 20. `categories`
- `id`: `UUID PK`
- `name`: `VARCHAR(120) NOT NULL`
- `direction`: `VARCHAR(16) NOT NULL CHECK (direction IN ('income', 'expense', 'both'))`
- `default_ledger_account_id`: `UUID NULL FK -> ledger_accounts(id) ON DELETE RESTRICT`
- `parent_id`: `UUID NULL FK -> categories(id) ON DELETE RESTRICT`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `UNIQUE (parent_id, name)`, partial unique index `uq_categories_root_name (name) WHERE parent_id IS NULL`, `CHECK (parent_id IS NULL OR parent_id <> id)`.

#### 21. `sponsors`
- `id`: `UUID PK`
- `name`: `VARCHAR(160) NOT NULL`
- `sponsor_type`: `VARCHAR(60) NULL`
- `contact_notes`: `TEXT NULL`
- `start_date`: `DATE NULL`
- `end_date`: `DATE NULL`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('prospect', 'active', 'paused', 'ended'))`
- `created_by_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)`.

#### 22. `contracts`
- `id`: `UUID PK`
- `contract_type`: `VARCHAR(30) NOT NULL CHECK (contract_type IN ('sponsor_income', 'player_salary', 'staff_salary', 'bonus', 'prize_pool', 'jersey', 'vendor', 'other'))`
- `direction`: `VARCHAR(16) NOT NULL CHECK (direction IN ('receivable', 'payable'))`
- `sponsor_id`: `UUID NULL FK -> sponsors(id) ON DELETE RESTRICT`
- `fund_id`: `UUID NULL FK -> funds(id) ON DELETE RESTRICT`
- `counterparty`: `VARCHAR(160) NOT NULL`
- `title`: `VARCHAR(200) NOT NULL`
- `total_amount`: `NUMERIC(18, 2) NULL CHECK (total_amount IS NULL OR total_amount >= 0)`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `start_date`: `DATE NULL`
- `end_date`: `DATE NULL`
- `terms_summary`: `TEXT NULL`
- `is_sensitive`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('draft', 'active', 'completed', 'terminated', 'expired'))`
- `created_by_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)`, `CHECK (contract_type <> 'sponsor_income' OR direction = 'receivable')`.

#### 23. `obligations`
- `id`: `UUID PK`
- `obligation_type`: `VARCHAR(16) NOT NULL CHECK (obligation_type IN ('payable', 'receivable'))`
- `source_category`: `VARCHAR(30) NOT NULL CHECK (source_category IN ('sponsor', 'salary', 'bonus', 'prize_pool', 'jersey', 'vendor', 'tax', 'other'))`
- `counterparty`: `VARCHAR(160) NOT NULL`
- `description`: `TEXT NOT NULL`
- `amount`: `NUMERIC(18, 2) NOT NULL CHECK (amount > 0)`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `due_date`: `DATE NULL`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('open', 'partially_paid', 'paid', 'overdue', 'cancelled'))`
- `related_contract_id`: `UUID NULL FK -> contracts(id) ON DELETE RESTRICT`
- `fund_id`: `UUID NULL FK -> funds(id) ON DELETE RESTRICT`
- `created_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `created_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:** `CHECK ((created_by_user_id IS NOT NULL) <> (created_by_agent_id IS NOT NULL))`, `INDEX ix_obligations_type_status_due (obligation_type, status, due_date)`.

#### 24. `transactions`
- `id`: `UUID PK`
- `transaction_type`: `VARCHAR(30) NOT NULL CHECK (transaction_type IN ('income', 'expense', 'transfer', 'opening_balance', 'obligation_settlement', 'adjustment'))`
- `transaction_date`: `DATE NOT NULL`
- `amount`: `NUMERIC(18, 2) NOT NULL CHECK (amount > 0)`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `description`: `TEXT NOT NULL`
- `payee`: `VARCHAR(160) NULL`
- `category_id`: `UUID NULL FK -> categories(id) ON DELETE RESTRICT`
- `fund_id`: `UUID NULL FK -> funds(id) ON DELETE RESTRICT`
- `account_id`: `UUID NULL FK -> financial_accounts(id) ON DELETE RESTRICT`
- `destination_account_id`: `UUID NULL FK -> financial_accounts(id) ON DELETE RESTRICT`
- `related_obligation_id`: `UUID NULL FK -> obligations(id) ON DELETE RESTRICT` *(required when settling an obligation; holds the target obligation during `draft` and `pending_owner_approval` before `obligation_payments` is written on atomic posting)*
- `payment_status`: `VARCHAR(20) NOT NULL CHECK (payment_status IN ('unpaid', 'partially_paid', 'paid'))`
- `workflow_status`: `VARCHAR(30) NOT NULL CHECK (workflow_status IN ('draft', 'pending_information', 'pending_owner_approval', 'approved', 'posted', 'rejected', 'reversed', 'cancelled'))`
- `missing_fields_json`: `JSONB NOT NULL DEFAULT '[]'`
- `submission_version`: `INTEGER NOT NULL DEFAULT 1 CHECK (submission_version >= 1)`
- `idempotency_key`: `VARCHAR(128) NOT NULL UNIQUE`
- `source_channel`: `VARCHAR(20) NOT NULL CHECK (source_channel IN ('web', 'whatsapp', 'system'))`
- `external_reference`: `VARCHAR(128) NULL`
- `created_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `created_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT` (backend strictly allows only `char`, never `ran`/`racha`)
- `agent_run_id`: `UUID NULL FK -> agent_runs(id) ON DELETE SET NULL`
- `approved_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `approved_at`: `TIMESTAMPTZ NULL`
- `posted_at`: `TIMESTAMPTZ NULL`
- `reversed_at`: `TIMESTAMPTZ NULL`
- `reversal_of_transaction_id`: `UUID NULL FK -> transactions(id) ON DELETE RESTRICT`
- `evidence_notes`: `TEXT NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes/Triggers:**
  - `CHECK ((created_by_user_id IS NOT NULL) <> (created_by_agent_id IS NOT NULL))`
  - `CHECK (transaction_type <> 'transfer' OR (account_id IS NOT NULL AND destination_account_id IS NOT NULL AND account_id <> destination_account_id))`
  - `CHECK (transaction_type <> 'obligation_settlement' OR related_obligation_id IS NOT NULL)`
  - `CHECK (transaction_type = 'obligation_settlement' OR related_obligation_id IS NULL)`
  - `CHECK (workflow_status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND posted_at IS NOT NULL))`
  - `CHECK (workflow_status <> 'posted' OR payment_status IN ('paid', 'partially_paid'))` *(Cash-basis rule: unpaid items belong in `obligations` and can never post to cash `ledger_entries`.)*
  - `CHECK (reversal_of_transaction_id IS NULL OR reversal_of_transaction_id <> id)`
  - Partial unique index `uq_transactions_single_active_reversal` on `(reversal_of_transaction_id) WHERE reversal_of_transaction_id IS NOT NULL AND workflow_status NOT IN ('rejected', 'cancelled')` *(guarantees a `posted` transaction cannot be reversed twice concurrently).*
  - `INDEX ix_transactions_workflow_date (workflow_status, transaction_date DESC)`
  - `INDEX ix_transactions_obligation (related_obligation_id) WHERE related_obligation_id IS NOT NULL`
  - **Deferrable commit-time constraint trigger (`DEFERRABLE INITIALLY DEFERRED`):** whenever `NEW.workflow_status = 'posted'`, asserts that `ledger_entries` contains `>= 2` rows for `NEW.id` and `SUM(debit) = SUM(credit)`. (Must be deferred so `transactions` can update to `'posted'` before `ledger_entries` are inserted within the same ACID transaction.)

#### 25. `transaction_approvals` *(Immutable, Owner-only)*
- `id`: `UUID PK`
- `transaction_id`: `UUID NOT NULL FK -> transactions(id) ON DELETE RESTRICT`
- `submission_version`: `INTEGER NOT NULL CHECK (submission_version >= 1)`
- `approver_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `decision`: `VARCHAR(20) NOT NULL CHECK (decision IN ('approved', 'rejected'))`
- `note`: `TEXT NULL`
- `decided_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes:**
  - `UNIQUE (transaction_id, submission_version)`
  - Partial unique index `uq_transaction_approvals_single_approved` on `(transaction_id) WHERE decision = 'approved'` (guarantees an approval can never be applied twice).

#### 26. `ledger_entries` *(Immutable Double-Entry Lines)*
- `id`: `UUID PK`
- `transaction_id`: `UUID NOT NULL FK -> transactions(id) ON DELETE RESTRICT`
- `transaction_approval_id`: `UUID NOT NULL FK -> transaction_approvals(id) ON DELETE RESTRICT`
- `ledger_account_id`: `UUID NOT NULL FK -> ledger_accounts(id) ON DELETE RESTRICT`
- `financial_account_id`: `UUID NULL FK -> financial_accounts(id) ON DELETE RESTRICT`
- `fund_id`: `UUID NULL FK -> funds(id) ON DELETE RESTRICT`
- `entry_date`: `DATE NOT NULL`
- `debit`: `NUMERIC(18, 2) NOT NULL DEFAULT 0`
- `credit`: `NUMERIC(18, 2) NOT NULL DEFAULT 0`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `description`: `TEXT NOT NULL`
- `reversal_of_entry_id`: `UUID NULL FK -> ledger_entries(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes/Triggers:**
  - `CHECK ((debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0))`
  - `CHECK (reversal_of_entry_id IS NULL OR reversal_of_entry_id <> id)`
  - **Deferrable commit-time constraint trigger:** for every `transaction_id`, `SUM(debit) = SUM(credit)` and row count `>= 2`.
  - **Immutability trigger:** `BEFORE UPDATE OR DELETE` raises an exception.
  - `INDEX ix_ledger_entries_tx (transaction_id)`, `INDEX ix_ledger_entries_acct_date (ledger_account_id, entry_date)`.

#### 27. `obligation_payments` *(Immutable Settlement Sub-Ledger)*
- `id`: `UUID PK`
- `obligation_id`: `UUID NOT NULL FK -> obligations(id) ON DELETE RESTRICT`
- `transaction_id`: `UUID NOT NULL FK -> transactions(id) ON DELETE RESTRICT`
- `entry_type`: `VARCHAR(16) NOT NULL DEFAULT 'payment' CHECK (entry_type IN ('payment', 'reversal'))`
- `reversal_of_payment_id`: `UUID NULL FK -> obligation_payments(id) ON DELETE RESTRICT`
- `amount_applied`: `NUMERIC(18, 2) NOT NULL CHECK (amount_applied > 0)`
- `applied_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints/Indexes/Triggers (PostgreSQL 19 Compatible):**
  - `UNIQUE (obligation_id, transaction_id)` *(payment uses settlement `tx.id`; reversal uses reversal `tx_rev.id`)*
  - `CHECK ((entry_type = 'payment' AND reversal_of_payment_id IS NULL) OR (entry_type = 'reversal' AND reversal_of_payment_id IS NOT NULL))`
  - `CHECK (reversal_of_payment_id IS NULL OR reversal_of_payment_id <> id)`
  - Partial unique index `uq_obligation_payments_single_reversal` on `(reversal_of_payment_id) WHERE reversal_of_payment_id IS NOT NULL` *(prevents reversing the same payment more than once).*
  - `INDEX ix_obligation_payments_obligation (obligation_id, entry_type)`
  - **Immutability trigger (`BEFORE UPDATE OR DELETE`, ordered first alphabetically e.g. `trg_00_obligation_payments_immutable`):** raises an exception on any `UPDATE` or `DELETE`.
  - **Canonical lock trigger (`BEFORE INSERT OR UPDATE`, ordered after immutability e.g. `trg_10_obligation_payments_canonical_lock`):** executes before heap insert and before FK `FOR KEY SHARE` acquisition so ALL write paths (including direct SQL bypassing the backend service) acquire locks in canonical order (`transactions` → `obligations FOR UPDATE`) without write skew or lock-upgrade deadlocks:
    ```sql
    PERFORM 1 FROM transactions WHERE id = NEW.transaction_id FOR KEY SHARE;
    PERFORM 1 FROM obligations WHERE id = NEW.obligation_id FOR UPDATE;
    ```
    For `entry_type = 'reversal'`, also validates the referenced original row `orig` (`orig.entry_type = 'payment'`, `orig.obligation_id = NEW.obligation_id`, `orig.amount_applied = NEW.amount_applied`, and `tx.reversal_of_transaction_id = orig.transaction_id`), blocking reversals of already-reversed rows or non-payment rows.
  - **Deferrable commit-time constraint trigger (`DEFERRABLE INITIALLY DEFERRED`):** computes active net applied total joined to `transactions` (`workflow_status IN ('posted', 'reversed')`):
    `SUM(CASE WHEN op.entry_type = 'payment' THEN op.amount_applied ELSE -op.amount_applied END)`
    and enforces `0 <= net_applied <= obligations.amount` and `NEW.amount_applied <= tx.amount`.

#### 28. `contract_payments`
- `id`: `UUID PK`
- `contract_id`: `UUID NOT NULL FK -> contracts(id) ON DELETE RESTRICT`
- `amount`: `NUMERIC(18, 2) NOT NULL CHECK (amount > 0)`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `due_date`: `DATE NOT NULL`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('scheduled', 'invoiced', 'partially_paid', 'paid', 'overdue', 'cancelled'))`
- `related_obligation_id`: `UUID NULL FK -> obligations(id) ON DELETE RESTRICT`
- `related_transaction_id`: `UUID NULL FK -> transactions(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

#### 29. `budgets`
- `id`: `UUID PK`
- `name`: `VARCHAR(160) NOT NULL`
- `category_id`: `UUID NULL FK -> categories(id) ON DELETE RESTRICT`
- `fund_id`: `UUID NULL FK -> funds(id) ON DELETE RESTRICT`
- `period_start`: `DATE NOT NULL`
- `period_end`: `DATE NOT NULL`
- `amount`: `NUMERIC(18, 2) NOT NULL CHECK (amount >= 0)`
- `currency`: `CHAR(3) NOT NULL DEFAULT 'IDR' CHECK (currency = 'IDR')`
- `created_by_user_id`: `UUID NOT NULL FK -> users(id) ON DELETE RESTRICT`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (period_end >= period_start)`.

#### 30. `reconciliations`
- `id`: `UUID PK`
- `financial_account_id`: `UUID NOT NULL FK -> financial_accounts(id) ON DELETE RESTRICT`
- `statement_date`: `DATE NOT NULL`
- `statement_balance`: `NUMERIC(18, 2) NOT NULL`
- `ledger_balance`: `NUMERIC(18, 2) NOT NULL`
- `variance_amount`: `NUMERIC(18, 2) NOT NULL`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('draft', 'matched', 'discrepancy', 'resolved'))`
- `notes`: `TEXT NULL`
- `performed_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `performed_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `approved_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `approved_at`: `TIMESTAMPTZ NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (variance_amount = statement_balance - ledger_balance)`, `CHECK ((performed_by_user_id IS NOT NULL) <> (performed_by_agent_id IS NOT NULL))`.

#### 31. `forecasts`
- `id`: `UUID PK`
- `scenario`: `VARCHAR(20) NOT NULL CHECK (scenario IN ('optimistic', 'base', 'pessimistic'))`
- `horizon_months`: `SMALLINT NOT NULL CHECK (horizon_months IN (3, 6, 12))`
- `source_period_start`: `DATE NOT NULL`
- `source_period_end`: `DATE NOT NULL`
- `assumptions_json`: `JSONB NOT NULL`
- `is_projection`: `BOOLEAN NOT NULL DEFAULT TRUE CHECK (is_projection = TRUE)`
- `status`: `VARCHAR(20) NOT NULL CHECK (status IN ('draft', 'active', 'archived'))`
- `generated_by_user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `generated_by_agent_id`: `UUID NULL FK -> agents(id) ON DELETE RESTRICT`
- `generated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `CHECK (source_period_end >= source_period_start)`, `CHECK ((generated_by_user_id IS NOT NULL) <> (generated_by_agent_id IS NOT NULL))`.

#### 32. `forecast_periods`
- `id`: `UUID PK`
- `forecast_id`: `UUID NOT NULL FK -> forecasts(id) ON DELETE CASCADE`
- `period_start`: `DATE NOT NULL`
- `period_end`: `DATE NOT NULL`
- `projected_income`: `NUMERIC(18, 2) NOT NULL`
- `projected_expense`: `NUMERIC(18, 2) NOT NULL`
- `projected_net_cashflow`: `NUMERIC(18, 2) NOT NULL`
- `projected_closing_balance`: `NUMERIC(18, 2) NOT NULL`
- `risk_flags_json`: `JSONB NOT NULL DEFAULT '[]'`
- **Constraints:** `UNIQUE (forecast_id, period_start)`, `CHECK (period_end >= period_start)`.

---

### Group E: WhatsApp Cloud API Integration (4 Tables)

#### 33. `whatsapp_accounts`
- `id`: `UUID PK`
- `phone_number_id`: `VARCHAR(64) NOT NULL UNIQUE`
- `business_account_id`: `VARCHAR(64) NOT NULL`
- `display_phone_number`: `VARCHAR(32) NOT NULL`
- `number_type`: `VARCHAR(32) NOT NULL DEFAULT 'unverified' CHECK (number_type IN ('unverified', 'messenger', 'business_app_coexistence', 'cloud_api_dedicated'))`
- `status`: `VARCHAR(24) NOT NULL CHECK (status IN ('pending_verification', 'active', 'paused', 'disconnected'))`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
*(Access tokens are stored only in server-side environment/secret storage, never in database columns.)*

#### 34. `whatsapp_authorized_senders`
- `id`: `UUID PK`
- `whatsapp_account_id`: `UUID NOT NULL FK -> whatsapp_accounts(id) ON DELETE RESTRICT`
- `phone_number_e164`: `VARCHAR(24) NOT NULL`
- `mapped_role`: `VARCHAR(24) NOT NULL CHECK (mapped_role IN ('owner', 'readonly_contact'))`
- `user_id`: `UUID NULL FK -> users(id) ON DELETE RESTRICT`
- `is_active`: `BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Constraints:** `UNIQUE (whatsapp_account_id, phone_number_e164)`, `CHECK (mapped_role <> 'owner' OR user_id IS NOT NULL)`.

#### 35. `whatsapp_messages`
- `id`: `UUID PK`
- `message_id`: `UUID NOT NULL UNIQUE FK -> messages(id) ON DELETE CASCADE`
- `whatsapp_account_id`: `UUID NOT NULL FK -> whatsapp_accounts(id) ON DELETE RESTRICT`
- `provider_message_id`: `VARCHAR(128) NOT NULL UNIQUE`
- `direction`: `VARCHAR(16) NOT NULL CHECK (direction IN ('inbound', 'outbound'))`
- `sender_phone_e164`: `VARCHAR(24) NOT NULL`
- `message_type`: `VARCHAR(32) NOT NULL`
- `delivery_status`: `VARCHAR(24) NOT NULL CHECK (delivery_status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed'))`
- `received_at`: `TIMESTAMPTZ NULL`
- `sent_at`: `TIMESTAMPTZ NULL`
- `payload_safe_metadata`: `JSONB NULL`
- `created_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`

#### 36. `webhook_events`
- `id`: `UUID PK`
- `whatsapp_account_id`: `UUID NULL FK -> whatsapp_accounts(id) ON DELETE RESTRICT`
- `provider_event_id`: `VARCHAR(128) NULL`
- `idempotency_hash`: `CHAR(64) NOT NULL UNIQUE` (SHA-256 of canonical provider message/status event identity)
- `event_type`: `VARCHAR(64) NOT NULL`
- `processing_status`: `VARCHAR(24) NOT NULL CHECK (processing_status IN ('received', 'processing', 'processed', 'duplicate_ignored', 'failed'))`
- `error_summary`: `TEXT NULL`
- `received_at`: `TIMESTAMPTZ NOT NULL DEFAULT now()`
- `processed_at`: `TIMESTAMPTZ NULL`

---

## 6. Critical Financial & Workflow Guarantees

### 6.1 Owner Approval → Automatic Atomic Posting (Idempotent & Deadlock-Safe)
1. **Drafting:** Only `char` (Accountant) or `owner` creates a `transactions` row (`draft` or `pending_information`). `ran` and `racha` are blocked by backend guards. For `transaction_type = 'obligation_settlement'`, `related_obligation_id` must be set so Owner can verify the target obligation before approval.
2. **Submission:** Once required fields for `transaction_type` are complete, status moves to `pending_owner_approval`.
3. **Owner Decision (`POST /api/v1/finance/transactions/{id}/approve`):**
   - **Canonical Lock Order (Deadlock Prevention):** All approval and reversal transactions acquire locks top-down: first `transactions` (`SELECT ... FROM transactions WHERE id = :tx_id FOR UPDATE`), then if `related_obligation_id IS NOT NULL`, `obligations` (`SELECT ... FROM obligations WHERE id = :ob_id FOR UPDATE`). Never lock `obligations` before `transactions`.
   - Backend verifies `role == 'owner'` and `workflow_status == 'pending_owner_approval'`.
   - **If rejected:** Inserts `transaction_approvals` (`decision = 'rejected'`), updates `transactions.workflow_status = 'rejected'`, writes `audit_logs`, commits. No `ledger_entries` or `obligation_payments` are created.
   - **If approved (Single ACID Transaction):**
     1. If `related_obligation_id IS NOT NULL`: checks `obligations.status IN ('open', 'partially_paid', 'overdue')` and verifies `amount <= (obligations.amount - active_net_applied_sum)` where `active_net_applied_sum` equals `COALESCE(SUM(CASE WHEN op.entry_type = 'payment' THEN op.amount_applied ELSE -op.amount_applied END) FILTER (WHERE tx.workflow_status IN ('posted', 'reversed')), 0)`.
     2. Inserts `transaction_approvals` (`decision = 'approved'`). Uniqueness on `(transaction_id, submission_version)` and partial unique index `uq_transaction_approvals_single_approved` make double-approval impossible even under concurrent requests.
     3. Updates `transactions`: sets `approved_by_user_id`, `approved_at`, `workflow_status = 'posted'`, `posted_at = now()` (preserving both `approved_at` and `posted_at` for audit traceability).
     4. Generates balanced `ledger_entries` (`SUM(debit) = SUM(credit)`, minimum 2 rows), each referencing `transaction_approval_id`.
     5. If `related_obligation_id IS NOT NULL`, inserts `obligation_payments` (`entry_type = 'payment'`, `reversal_of_payment_id = NULL`, `amount_applied = tx.amount`) and updates `obligations.status` (`partially_paid` when remaining > 0, `paid` when remaining == 0).
     6. Writes `audit_logs` entry.
     7. `COMMIT` evaluates the deferrable triggers on `transactions`, `ledger_entries`, and `obligation_payments`; any failure rolls back the entire approval + posting atomically.
4. **Reversal:** Only `posted` transactions can be reversed by Owner. Acquiring locks in the same canonical order (`original tx` -> `related obligation` if any), the backend creates a dedicated reversal `transactions` record (`transaction_type = 'adjustment'`, `reversal_of_transaction_id = original.id`, `workflow_status = 'posted'` after Owner reversal approval, guarded against concurrent double-reversal by `uq_transactions_single_active_reversal`), records Owner approval in `transaction_approvals`, atomically inserts mirror `ledger_entries` (`reversal_of_entry_id = original_entry.id`) swapping `debit` and `credit`, and marks the original transaction `workflow_status = 'reversed'` with `reversed_at = now()`. If `original.related_obligation_id IS NOT NULL`, it also appends a mirror `obligation_payments` row (`transaction_id = reversal_tx.id`, `entry_type = 'reversal'`, `reversal_of_payment_id = original_payment.id`, `amount_applied = original_payment.amount_applied`) and recalculates `obligations.status` (`open` / `partially_paid` / `overdue`). Original `ledger_entries` and `obligation_payments` rows are **never** updated or deleted.

### 6.2 Cash-Basis Ledger, Opening Balance, Reconciliation & Double-Counting Prevention
- **Approved Accounting Basis — Cash-Basis Ledger + Sub-Ledger `obligations`:**
  - Unpaid payables and receivables (salaries, bonuses, prize pools, vendor bills, sponsor receivables) are recorded exclusively in the `obligations` sub-ledger (`open`, `partially_paid`, `overdue`). They **never** generate `ledger_entries` and **never** reduce or inflate cash balances.
  - Cash movements enter `ledger_entries` **only** when actual cash payment or receipt occurs (`payment_status IN ('paid', 'partially_paid')`) via an Owner-approved `transactions` record (`posted`).
  - **Double-entry posting mapping (Cash-Basis):**
    - `income` / receivable `obligation_settlement`: Debit Asset (`financial_accounts.ledger_account_id`), Credit Income (`categories.default_ledger_account_id` or settlement income account).
    - `expense` / payable `obligation_settlement`: Debit Expense (`categories.default_ledger_account_id` or settlement expense account), Credit Asset (`financial_accounts.ledger_account_id`).
    - `transfer`: Debit destination Asset (`financial_accounts`), Credit source Asset (`financial_accounts`).
    - `opening_balance`: Debit Asset (`financial_accounts`), Credit Equity (`Opening Balance Equity` in `ledger_accounts`).
    - `adjustment` (reversal): Exact mirror swap of `debit` and `credit` linked via `reversal_of_entry_id`.
  - **Cash Balance & Reversal Consistency Invariant:** All cash balance and ledger queries MUST include `ledger_entries` joined to `transactions.workflow_status IN ('posted', 'reversed')` (never `'posted'` alone when originals transition to `'reversed'`), so an original payment (`-amount`) and its posted reversal (`+amount`) always net to **zero** (`0.00`).
  - **Zero Double-Counting Invariant (Obligations):** Remaining unpaid obligations are calculated exclusively from:
    `obligations.amount - COALESCE(SUM(CASE WHEN op.entry_type = 'payment' THEN op.amount_applied ELSE -op.amount_applied END) FILTER (WHERE tx.workflow_status IN ('posted', 'reversed')), 0)`
    for active obligations (`open`, `partially_paid`, `overdue`). Because reversals append an immutable `entry_type = 'reversal'` row in `obligation_payments`, reversed payments automatically cancel out to `0.00` without deleting or mutating original rows—even if original transactions remain included in historical ledger sums.
- **Opening Balance:** Recorded via `transaction_type = 'opening_balance'` (`payment_status = 'paid'`) approved by Owner. Never overwrite account balances manually.
- **Reconciliation:** `reconciliations` compares physical bank/e-wallet/cash statements against `ledger_entries` sums (`tx.workflow_status IN ('posted', 'reversed')`) for `financial_account_id` as of `statement_date`, flagging discrepancies (`variance_amount`) without mutating historical ledger rows.

### 6.3 Worked Scenarios: Partial Payments, Reversal & Concurrent Settlement
1. **Scenario A — Staged Partial Payments (Rp1,000,000 = Rp400,000 + Rp600,000):**
   - **Obligation Created (`OB1`):** `obligations` inserts `amount = 1000000.00`, `status = 'open'`. **0** `ledger_entries` created; cash balance unchanged. Remaining obligation = `1,000,000.00`.
   - **Stage 1 (`TX1`, Rp400,000):** Char creates `TX1` (`obligation_settlement`, `related_obligation_id = OB1`, `amount = 400000.00`, `payment_status = 'paid'`, `idempotency_key = K1`). Upon Owner approval: `TX1` posts (`workflow_status = 'posted'`); `ledger_entries` inserts Debit Expense `400,000.00` + Credit Kas `400,000.00`; `obligation_payments` inserts `OP1` (`OB1`, `TX1`, `entry_type = 'payment'`, `400000.00`); `OB1.status` updates to `'partially_paid'`. Remaining obligation = `600,000.00`; cash reduced by `400,000.00`.
   - **Stage 2 (`TX2`, Rp600,000):** Char creates `TX2` (`obligation_settlement`, `related_obligation_id = OB1`, `amount = 600000.00`, `payment_status = 'paid'`, `idempotency_key = K2`). Upon Owner approval: `TX2` posts; `ledger_entries` inserts Debit Expense `600,000.00` + Credit Kas `600,000.00`; `obligation_payments` inserts `OP2` (`OB1`, `TX2`, `entry_type = 'payment'`, `600000.00`); `OB1.status` updates to `'paid'`. Remaining obligation = `0.00`; total cash reduced by `1,000,000.00`.
2. **Scenario B — Reversal of Rp400,000 Payment (`OB1` returns to Rp1,000,000):**
   - Starting from Stage 1 (`OB1` remaining `600,000.00`, `TX1` posted, `OP1` = `+400,000.00`), Owner reverses `TX1`:
   - `TX1` moves to `'reversed'` (`reversed_at = now()`); `LE1`/`LE2` and `OP1` remain **untouched and immutable**.
   - New `TX1_REV` (`adjustment`, `reversal_of_transaction_id = TX1`, `workflow_status = 'posted'`) posts mirror `ledger_entries` (`LE1_REV` Debit Kas `400,000.00`, `LE2_REV` Credit Expense `400,000.00`) and appends `OP1_REV` (`OB1`, `TX1_REV`, `entry_type = 'reversal'`, `reversal_of_payment_id = OP1`, `400000.00`).
   - Net cash impact (`TX1` + `TX1_REV` across `('posted', 'reversed')`): `-400,000.00 + 400,000.00 = 0.00`.
   - Net obligation applied (`OP1` - `OP1_REV`): `400,000.00 - 400,000.00 = 0.00` → `OB1` remaining returns to `1,000,000.00` (`status = 'open'`). Attempting to reverse `OP1` again fails `uq_obligation_payments_single_reversal` and `uq_transactions_single_active_reversal`.
3. **Scenario C — Database-Level Concurrency Protection (Direct SQL or Parallel Approvals):**
   - If two parallel sessions `T1` and `T2` simultaneously try to settle `Rp600,000` each against `OB1` (`1,000,000.00` open), `T1`'s `BEFORE INSERT` trigger on `obligation_payments` acquires `transactions` (`FOR KEY SHARE`) then `obligations(OB1)` (`FOR UPDATE`) **before** heap insert and **before** FK `FOR KEY SHARE`. `T2` blocks cleanly at `FOR UPDATE` without deadlock. After `T1` commits `600,000.00`, `T2` wakes up and its deferred constraint trigger sees `600,000.00 + 600,000.00 = 1,200,000.00 > 1,000,000.00` and aborts `T2` cleanly.
   - **Validation Note:** Trigger lock behavior, deadlock freedom, and rollback semantics must still be verified with real parallel `psycopg` integration tests against PostgreSQL 19 once migrations are built.

---

## 7. Table Dependency Graph & Migration Sequence

```text
Phase 1: users ──► sessions, system_settings
         users + agents ──► audit_logs

Phase 2: ledger_accounts ──► financial_accounts, categories
         funds, attachments

Phase 3: sponsors ──► contracts (depends on sponsors, funds, users)
         contracts + funds + users + agents ──► obligations
         categories + funds + users ──► budgets
         financial_accounts + users + agents ──► reconciliations
         users + agents ──► forecasts ──► forecast_periods

Phase 4: transactions (depends on users, agents, financial_accounts, funds, categories, obligations)
         ──► transaction_approvals (depends on transactions, users)
         ──► ledger_entries (depends on transactions, transaction_approvals, ledger_accounts, financial_accounts, funds)
         obligations + transactions ──► obligation_payments
         contracts + obligations + transactions ──► contract_payments

Phase 5: agents + conversations + users ──► agent_runs ──► messages, ai_usage
         users ──► ai_budget_months
         agents + users + agent_runs ──► content_drafts ──► content_approvals
         agents + users ──► tasks ──► task_events
         agents + users + agent_runs ──► reports

Phase 6: whatsapp_accounts ──► whatsapp_authorized_senders (depends on users)
         whatsapp_accounts + messages ──► whatsapp_messages
         whatsapp_accounts ──► webhook_events
```

*(Note on `transactions.agent_run_id` FK: Because Phase 4 runs before Phase 5, add the nullable `agent_run_id` FK constraint to `transactions` in Phase 5 via `ALTER TABLE`, or move `conversations` + `agent_runs` into Phase 2/3 if preferred.)*

---

## 8. Confirmed Decisions vs Open Decisions

### Confirmed Decisions (Locked in V1.3)
- **Accounting Basis:** Cash-basis ledger + sub-ledger `obligations` (unpaid obligations never reduce cash or post to `ledger_entries`).
- **Management Scope:** Read-only Executive Dashboard (aggregated KPIs, charts, and aggregate summaries only). No access to transaction lists, detailed ledger, standalone Racha internal reports, AI Usage details, sensitive contracts, or mutations.
- **Ran Publication:** Manual publication by Owner after approval (`published` is a manual status); no automated publishing integration in V1.
- **AI Monthly Budget:** Rp50,000 warning, Rp70,000 follow-up warning, Rp80,000 hard block pending Owner review, Rp20,000 reserve under Rp100,000 target cap.

### Open Decisions Requiring Owner Confirmation / Future Input
1. **OPEN DECISION — Initial Accounts, Funds, Categories & Opening Balances:** Deferred until real financial data is provided by Owner (exact list of `financial_accounts`, `funds`, `categories`, initial `ledger_accounts`, and real opening balances).
2. **OPEN DECISION — Required Fields per Transaction Type:** `expense` required fields are defined in V1.2; confirm exact required fields for `income`, `transfer`, `opening_balance`, and `obligation_settlement` before building Finance transaction endpoints.
3. **OPEN DECISION — AI Provider Selection & IDR Cost Calculation:** Deferred until the AI implementation phase (provider/model selection and token-to-IDR pricing formula).
4. **OPEN DECISION — WhatsApp Number Verification & Integration:** Deferred until Owner's existing WhatsApp number type (ordinary Messenger vs Business App Coexistence) is inspected; no number migration or account change without explicit Owner approval.
