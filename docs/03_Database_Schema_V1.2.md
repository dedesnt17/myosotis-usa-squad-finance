# Myosotis × USA Squad — Database Schema & Workflow V1.2

**Status:** Logical baseline for implementation; review and refine constraints before production.

## 1. General database rules

- PostgreSQL is the target relational database.
- Use UUID primary keys for major entities.
- Store timestamps in UTC; display in Asia/Jakarta.
- Store money as `NUMERIC` / fixed precision with explicit currency (IDR); never use floating-point for money.
- Use foreign keys, check constraints, unique constraints, and indexes.
- Use Alembic migrations; do not manually drift production schema.
- Preserve audit history. Avoid hard deletion of financial records.
- The logical entities below are a starting point, not a complete production DDL.

## 2. Identity and access

### `users`
- `id`, `username`, `password_hash`, `display_name`
- `role` (`owner`, `management`)
- `is_active`, `created_at`, `updated_at`, `last_login_at`

Unique username. Shared Management access is one account; Owner has an individual account.

### `sessions`
- `id`, `user_id`, `session_token_hash`
- `created_at`, `expires_at`, `revoked_at`, `last_seen_at`
- Optional device/session metadata

Store only a hash or otherwise securely protect session identifiers.

## 3. Conversations and AI

### `conversations`
- `id`, `title`, `created_by`, `created_at`, `updated_at`
- `channel` (`web`, `whatsapp`)
- Optional channel/conversation reference

### `messages`
- `id`, `conversation_id`, `sender_type` (`user`, `agent`, `system`)
- `sender_user_id` nullable, `agent_id` nullable
- `content`, `content_type`, `channel`, `provider_message_id`
- `created_at`, `status`, optional metadata JSON

Add uniqueness/idempotency for external provider message IDs in the appropriate scope.

### `agents`
- `id`, `key` (`ran`, `char`, `racha`), `display_name`
- `role_description`, `is_active`, `created_at`, `updated_at`

### `agent_runs`
- `id`, `agent_id`, `conversation_id`, `requested_by`
- `status`, `started_at`, `finished_at`, `error_code`, `correlation_id`

### `ai_usage`
- `id`, `agent_run_id`, `provider`, `model`
- `input_units`, `output_units`, `estimated_cost_idr`
- `created_at`, `status`, optional safe metadata

Track monthly usage and enforce the budget threshold in backend logic.

## 4. Tasks and activity

### `tasks`
- `id`, `title`, `description`, `status`, `priority`
- `assigned_to`, `created_by`, `due_at`
- `created_at`, `updated_at`, `completed_at`

### `task_events`
- `id`, `task_id`, `actor_user_id`, `event_type`
- `old_value`, `new_value`, `created_at`

## 5. Finance domain

### `financial_accounts`
- `id`, `name`, `account_type`, `currency`
- `is_active`, `created_at`, `updated_at`

Examples of account types may include cash, bank, e-wallet, or clearing account. Do not seed real balances without Owner-provided opening data.

### `funds`
- `id`, `name`, `description`, `is_restricted`, `is_active`
- `created_at`, `updated_at`

Examples: general cash, sponsor fund, jersey fund. These are categories of tracked funds, not necessarily separate bank accounts.

### `categories`
- `id`, `name`, `direction` (`income`, `expense`, `both`)
- `parent_id`, `is_active`

### `transactions`
- `id`, `transaction_type`, `transaction_date`, `amount`, `currency`
- `description`, `payee`, `category_id`, `fund_id`, `account_id`
- `payment_status` (`unpaid`, `partially_paid`, `paid`)
- `workflow_status` (`draft`, `pending_information`, `pending_owner_approval`, `approved`, `posted`, `reversed`)
- `created_by`, `created_at`, `updated_at`
- `source_channel`, `external_reference`, `idempotency_key`
- Optional evidence/notes metadata

The exact required fields depend on transaction type. Add database constraints for valid amount, status, and unique idempotency key.

### `transaction_approvals`
- `id`, `transaction_id`, `approver_user_id`
- `decision` (`approved`, `rejected`), `note`, `decided_at`

Only the Owner role may approve.

### `ledger_entries`
- `id`, `transaction_id`, `account_id`, `fund_id`
- `entry_date`, `debit`, `credit`, `currency`, `description`
- `created_at`, `reversal_of_entry_id` nullable

**Production refinement required:** enforce balanced postings per transaction/currency using a database-safe service/transaction boundary and tests. Prefer a proper double-entry ledger. Posted entries should be immutable; corrections create linked reversals and replacement entries.

### `budgets`
- `id`, `name`, `category_id`, `fund_id`
- `period_start`, `period_end`, `amount`, `currency`
- `created_by`, `created_at`, `updated_at`

### `obligations`
- `id`, `obligation_type` (`payable`, `receivable`)
- `counterparty`, `description`, `amount`, `currency`
- `due_date`, `status`, `related_contract_id` nullable
- `created_at`, `updated_at`

### `obligation_payments`
- `id`, `obligation_id`, `transaction_id`
- `amount_applied`, `applied_at`

Use this mapping to reconcile partial payments and avoid double-counting obligations and cash movements.

### `forecasts`
- `id`, `scenario` (`optimistic`, `base`, `pessimistic`)
- `horizon_months` (3, 6, 12), `assumptions_json`
- `generated_at`, `generated_by`, `source_period`
- `status`

### `forecast_periods`
- `id`, `forecast_id`, `period_start`, `period_end`
- `projected_income`, `projected_expense`, `projected_net_cashflow`
- `projected_closing_balance`, `risk_flags_json`

Forecasts must be labeled projections and retain assumptions.

## 6. Sponsors, contracts, and payments

### `sponsors`
- `id`, `name`, `sponsor_type`, `contact_notes`
- `start_date`, `end_date`, `status`

### `contracts`
- `id`, `sponsor_id` nullable, `counterparty`, `title`
- `start_date`, `end_date`, `terms_summary`, `status`
- `created_at`, `updated_at`

### `contract_payments`
- `id`, `contract_id`, `amount`, `currency`, `due_date`
- `status`, `related_obligation_id` nullable, `related_transaction_id` nullable

Sensitive contract terms and payment details require Owner-controlled permissions.

## 7. WhatsApp integration

### `whatsapp_accounts`
- `id`, `phone_number_id`, `business_account_id`
- `display_phone_number`, `status`, `created_at`, `updated_at`

Do not store access tokens as plaintext columns. Use secure secret storage.

### `whatsapp_authorized_senders`
- `id`, `phone_number`, `mapped_role`, `user_id` nullable
- `is_active`, `created_at`, `updated_at`

Owner-level sender authorization must be explicit and verified. Do not infer Owner identity from display name.

### `whatsapp_messages`
- `id`, `provider_message_id`, `conversation_id`
- `direction` (`inbound`, `outbound`), `sender_phone`
- `message_type`, `status`, `received_at`, `sent_at`
- `payload_safe_metadata`

### `webhook_events`
- `id`, `provider_event_id`, `event_type`
- `received_at`, `processed_at`, `processing_status`, `error_summary`

Unique provider event ID (where available) to prevent duplicate processing.

## 8. Audit and settings

### `audit_logs`
- `id`, `actor_user_id` nullable, `actor_agent_id` nullable
- `action`, `entity_type`, `entity_id`
- `before_json`, `after_json`, `created_at`, `correlation_id`
- `source_channel`

Do not log secrets or unnecessary sensitive message contents.

### `system_settings`
- `id`, `setting_key`, `setting_value_json`
- `updated_by`, `updated_at`

Restrict sensitive settings to Owner.

## 9. Transaction workflow

1. Ran/Char/user creates a draft request.
2. Backend validates fields and permissions.
3. If required information is missing, set `pending_information` and return the missing-field list.
4. When complete, set `pending_owner_approval`.
5. Owner reviews details and evidence.
6. Owner approves or rejects; store decision and approver.
7. After approval, backend posts ledger entries atomically and changes state to `posted`.
8. Any correction after posting uses reversal/adjustment entries; never erase the original.
9. Audit every material transition.

**Important:** `approved` and `posted` are distinct. Approval is not itself a ledger posting.

## 10. Access matrix

| Capability | Owner | Management |
|---|---:|---:|
| View dashboard and reports | Yes | Yes |
| View finance records | Yes | Yes |
| Create/edit financial draft | Yes | No |
| Approve transaction | Yes | No |
| Post/reverse transaction | Yes, through controlled workflow | No |
| Change users/settings | Yes | No |
| Execute Owner-only WhatsApp commands | Yes, authorized sender only | No |
| View AI usage | Yes | Optional read-only summary |

Agent access is separate from human roles:
- Ran: create content drafts; no publishing.
- Char: prepare finance drafts and request approval; no direct posting.
- Racha: read-only reporting.

## 11. Implementation checklist

- [ ] Confirm exact account/fund model and opening balances with Owner.
- [ ] Define double-entry account mapping and posting invariants.
- [ ] Define transaction required fields by type.
- [ ] Define obligation/payment reconciliation rules.
- [ ] Define role and agent permission tests.
- [ ] Define WhatsApp sender-to-user mapping and number eligibility.
- [ ] Add migrations, constraints, indexes, and seed only non-sensitive reference data.
- [ ] Test duplicate events, duplicate posting, reversals, and backup restore.
