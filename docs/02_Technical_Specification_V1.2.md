# Myosotis × USA Squad — Technical Specification V1.2

**Status:** Approved baseline; implementation details may be refined with Owner approval.

## 1. Proposed stack

- Frontend: HTML, CSS, and JavaScript (keep the initial client simple and modular).
- Backend: Python FastAPI.
- Database: PostgreSQL.
- ORM and validation: SQLAlchemy and Pydantic.
- Schema migrations: Alembic.
- AI: provider abstraction / configurable API integration behind an AI Orchestrator.
- WhatsApp: official Meta WhatsApp Business Platform Cloud API.
- Development: Google Antigravity + Gemini; Git version control.
- Initial local development may run natively on Windows. Docker, WSL2, and Ubuntu are optional, not prerequisites.

Do not introduce major framework or infrastructure changes without explaining the reason and obtaining Owner approval.

## 2. High-level architecture

Browser / PWA  
→ Frontend  
→ FastAPI backend  
→ Authentication and authorization  
→ Domain services (finance, tasks, reports, AI orchestration)  
→ PostgreSQL

WhatsApp Cloud API  
→ Verified webhook endpoint  
→ Message normalization and authorization  
→ Same conversation / AI orchestration services  
→ WhatsApp Cloud API outbound response

The frontend and WhatsApp must not implement separate business logic. They are channels into the same backend services.

## 3. Backend modules

Suggested modules:
- `auth`: login, password hashing, sessions, role checks.
- `users`: Owner and shared Management account administration.
- `conversations`: conversations and messages, including channel metadata.
- `agents`: Ran, Char, Racha role prompts and permission boundaries.
- `ai`: provider adapter, orchestration, context management, usage accounting.
- `tasks`: task lifecycle, assignments, due dates, events.
- `finance`: accounts, funds, categories, transactions, approvals, ledger, budgets, obligations, forecasts.
- `reports`: query and report generation using read-only data.
- `whatsapp`: webhook verification, inbound/outbound messages, sender allowlist, idempotency.
- `audit`: immutable event history for sensitive operations.
- `settings`: application and integration configuration.

## 4. API design baseline

Use versioned routes, for example `/api/v1/...`.

Expected route groups:
- `/auth/login`, `/auth/logout`, `/auth/me`
- `/dashboard/overview`
- `/conversations`, `/conversations/{id}/messages`
- `/agents`, `/agents/{agent_id}/runs`
- `/tasks`, `/tasks/{id}`
- `/finance/accounts`, `/finance/funds`, `/finance/categories`
- `/finance/transactions`, `/finance/transactions/{id}`
- `/finance/transactions/{id}/submit`
- `/finance/transactions/{id}/approve`
- `/finance/transactions/{id}/post`
- `/finance/transactions/{id}/reverse`
- `/finance/budgets`, `/finance/forecasts`
- `/reports`
- `/integrations/whatsapp/webhook`
- `/owner/settings`, `/owner/ai-usage`

These are route intentions, not a mandate to implement every endpoint in one pass. Document exact request/response schemas as endpoints are built.

## 5. Authentication and authorization

- Owner Dhe: individual credentials, full permissions.
- Management USA: one shared account, read-only.
- Store passwords using a modern password hashing algorithm (e.g. Argon2id or bcrypt with appropriate parameters); never store plaintext passwords.
- Use secure, HTTP-only, SameSite session cookies; enable Secure in HTTPS deployment.
- Apply session expiration, logout invalidation, login throttling, and safe error messages.
- Enforce permissions in backend dependencies/services for every mutation.
- Management must be denied write operations even if they call the API directly.
- Never put secrets, API keys, or WhatsApp tokens in frontend code or Git.

## 6. Financial integrity and transaction lifecycle

AI can collect details and prepare a transaction draft. It cannot directly update balances or post ledger entries.

Suggested lifecycle:
`draft → pending_information (if incomplete) → pending_owner_approval → approved → posted`

- Incomplete transactions remain pending and clearly identify missing fields.
- Owner approval and posting are distinct states.
- Posting is a deterministic backend operation, ideally atomic with ledger entries.
- Prevent duplicate posting using idempotency keys and database constraints.
- Posted records are not hard-deleted.
- Corrections use reversal/adjustment entries linked to the original transaction.
- Sensitive expenses require Owner approval.
- Every create, edit, approval, posting, reversal, and export action should be auditable.

For an expense, validate date, amount, purpose, payee, category, funding source/account, payment status, proof attachment where applicable, and approval. Define required fields per transaction type before implementation.

### Accounting model refinement

The V1.2 data model is a baseline. Before production, implement a properly balanced ledger (preferably double-entry), currency precision rules, account/fund mapping, reconciliation, and clear treatment of unpaid obligations versus paid cash movements. Never calculate balances by asking an LLM.

## 7. Finance calculations

Implement deterministic tested services for:
- Income, expenses, net cashflow, and balances.
- Fund/account balances and allocations.
- Receivables, liabilities, and due schedules.
- Budget versus actual and variance.
- Burn rate and cash runway.
- 3/6/12-month forecasts with optimistic, base, and pessimistic assumptions.

Forecast outputs must show assumptions, source period, and uncertainty. Distinguish actuals from forecasts in both API and UI.

## 8. AI Orchestrator

- Keep provider/model configuration server-side and replaceable.
- Apply role-specific system instructions and tool permissions for Ran, Char, and Racha.
- Char may prepare transaction drafts but must invoke the Owner approval workflow; no direct posting.
- Racha receives read-only data access.
- Ran can draft content but has no publishing permission.
- Use bounded conversation context, summaries, and retrieval as needed.
- Track input/output usage and estimated cost per request and per month.
- Alert at Rp50,000 and Rp70,000; block new requests at Rp80,000 until Owner review. Keep Rp20,000 reserve under the Rp100,000 target.
- Log provider, model, token/usage values, cost estimate, status, and correlation ID without exposing secrets.
- Handle provider failures and timeouts gracefully.

## 9. WhatsApp Cloud API

- Confirm number type and eligibility before setup.
- Evaluate WhatsApp Business App Coexistence if the number is on Business App.
- Explain migration implications if the number is ordinary Messenger.
- Require explicit Owner approval before migration or account changes.
- Verify webhook challenge and request signatures according to Meta's current documentation.
- Store access tokens securely in server-side environment/secret storage.
- Deduplicate inbound events by provider message/event ID.
- Maintain authorized sender mapping; only the Owner sender may execute Owner-level commands.
- Record channel metadata and message IDs.
- Apply rate limits, retries, error handling, and current Meta messaging-window/template/price rules.
- Never use unofficial WhatsApp Web automation as the production foundation.

## 10. Data, attachments, and audit

- Use database migrations for all schema changes.
- Store attachment metadata and files securely; restrict access and validate file type/size.
- Keep audit events for sensitive financial and administrative actions.
- Use UTC internally for timestamps and render Asia/Jakarta in the UI.
- Use fixed-precision decimal types for money; do not use binary floating point for currency.
- Add indexes and constraints for common queries and financial invariants.
- Back up database and attachments; test restore, not just backup creation.

## 11. Security baseline

- Validate and normalize all inputs.
- Protect against SQL injection through parameterized ORM queries.
- Apply CSRF protection where cookie-authenticated mutation routes require it.
- Configure CORS narrowly.
- Rate-limit login, AI, and webhook-related endpoints as appropriate.
- Redact credentials, tokens, and sensitive payloads from logs.
- Use HTTPS in remote deployment.
- Keep `.env` out of Git; provide `.env.example` with placeholders only.
- Add dependency updates and vulnerability checks to maintenance.

## 12. Frontend requirements

- Responsive desktop and Android layouts.
- PWA support can be added after core web functionality.
- Main navigation: Executive Overview, AI Team, Task Center, Finance Dashboard, Reports, Activity, Owner Control.
- UI must distinguish Owner and Management permissions.
- Empty states must say no data has been entered; never display fabricated financial KPIs.
- Provide clear pending/approved/posted/reversed transaction states.
- Show actual and forecast values distinctly.

## 13. Testing and acceptance

Minimum tests:
- Authentication and role authorization, including direct API mutation attempts by Management.
- Transaction lifecycle, missing information, approval, posting, reversal, and duplicate submission.
- Ledger balancing and currency precision.
- Forecast calculation tests with known fixtures.
- AI role permission tests (Ran cannot publish, Racha cannot mutate, Char cannot post).
- WhatsApp webhook signature and duplicate-event tests.
- Backup and restore procedure.
- Frontend empty states and responsive layouts.

## 14. Deployment stages

1. Local Windows development.
2. Local integration and test data clearly marked as test fixtures.
3. Security review, backup/restore validation, and Owner acceptance.
4. Select hosting and deploy with HTTPS and secret management.
5. Configure production database, monitoring, backups, and WhatsApp webhook.
6. Remote production only after explicit Owner approval.

## 15. Implementation discipline

- Read this specification, the Blueprint, the Database Schema document, and `AGENTS.md` before coding.
- Work in small steps and explain changes in beginner-friendly Indonesian.
- Do not invent project decisions, financial records, or credentials.
- Do not silently change approved architecture.
- Keep documentation in sync with implementation.
- Ask before destructive operations, account migration, production deployment, or changes to financial approval rules.
