# Myosotis × USA Squad — Project Blueprint V1.2

**Status:** Approved baseline for implementation planning  
**Owner:** Dhe  
**Organization:** USA Squad  
**Technology partner:** Myosotis Tech Hub  
**Primary language:** Indonesian  
**Currency / timezone:** IDR / Asia-Jakarta

## 1. Vision

Myosotis × USA Squad is a private AI-assisted management workspace for USA Squad. It brings team operations, financial visibility, reporting, and AI assistance into one controlled system. The web workspace is the primary interface; WhatsApp is an additional communication channel connected to the same backend.

This project is separate from Myosotis Flux / the AI writing office.

## 2. Product principles

- Private workspace: authentication is required before any internal page is accessible.
- Owner control: Dhe has full control; management access is shared and view-only.
- Accurate finance: balances and calculations come from the database and deterministic backend logic, never from AI memory.
- Human approval: financial transactions must be explicitly confirmed by the Owner before final posting.
- Evidence and traceability: preserve source documents, approvals, reversals, and audit history.
- Indonesian-first: user-facing copy and AI conversation default to Indonesian.
- Build incrementally: stabilize local development before remote deployment.

## 3. Users and permissions

### Owner — Dhe
- Personal username and password.
- Full access to workspace, settings, AI commands, finance records, approvals, and administration.
- Sole authority to approve and post financial transactions and sensitive expenses.

### USA Squad Management
- One shared management username and password.
- Read-only access to the workspace and full finance dashboard.
- Cannot edit records, approve payments, post transactions, or issue commands that mutate data.

Permissions must be enforced by the backend, not merely by hiding interface controls.

## 4. AI team

All three AI employees report directly to the Owner and have separate roles and permissions.

### Ran — News Writer
- Cheerful, expressive, creative, enthusiastic.
- Drafts headlines, captions, articles, interviews, match reports, and USA Squad news using supplied or approved source material.
- Must not invent facts, statistics, quotes, or events.
- Every publication requires Owner approval. Ran never publishes autonomously.

### Char — Accountant
- Meticulous, strict, detail-oriented, and asks follow-up questions when data is incomplete.
- Handles income, expenses, cash, funds, sponsor funds, jersey funds, contracts, salaries, bonuses, prize pools, receipts, debts, receivables, obligations, and payment schedules.
- Incomplete transactions remain pending.
- Prepares transactions and requests Owner confirmation before final posting.
- Supports budgeting, reconciliation, cashflow, runway, and forecasts for 3, 6, and 12 months.
- Accounting arithmetic and balance changes are deterministic backend operations.
- No hard deletion of posted financial records; corrections use reversals/adjustments with audit history.

For an expense, collect as applicable: date, purpose, recipient/payee, amount, category, funding source, paid/unpaid status, supporting proof, and approval.

### Racha — Report Maker
- Calm, intelligent, objective, analytical, concise, data-focused.
- Produces weekly/monthly financial, organizational, and competitive reports.
- Creates charts, trends, comparisons, anomaly flags, and evidence-based conclusions.
- Read-only for financial records; cannot change transactions or balances.

## 5. Core workspace

- **Executive Overview:** key financial and organizational indicators from real database records.
- **AI Team / Group Chat:** one shared workspace conversation with Ran, Char, and Racha.
- **Task Center:** tasks, status, owners, due dates, and activity.
- **Finance Dashboard:** complete management read-only visibility, with Owner controls.
- **Reports:** financial, organizational, and competitive reporting.
- **Activity / History:** traceable actions and approvals.
- **Owner Control:** users, permissions, AI usage, integrations, and system settings.

Do not present invented sample figures as real financial data. Empty states should clearly say that data has not yet been entered.

## 6. Finance dashboard

Use the Dark Finance visual direction: dark navy/grey surfaces, red accents, white text, clear typography.

Required areas:
1. Executive Overview: income, expenses, net cashflow, available balance, receivables, liabilities, trends, and fund allocations.
2. Cashflow & Runway: balances, inflows/outflows, burn rate, runway, forecast, and shortfall risk.
3. Budget vs Actual: budgets, actual expenses, variance, and utilization.
4. Liabilities & Receivables: debts, receivables, bills, salaries, contracts due, and payment schedules.
5. Forecasting: 3/6/12-month optimistic, base, and pessimistic scenarios, with assumptions and uncertainty.

Actual values must be derived from persisted records. Char owns accounting workflows; Racha interprets read-only data; Dhe makes decisions.

## 7. Channels and WhatsApp

The web application is the main workspace and group chat. WhatsApp is an additional one-to-one channel to the Myosotis endpoint, not a required WhatsApp group containing all three AI employees.

Use the official Meta WhatsApp Business Platform Cloud API. The selected direction is to evaluate the user's existing WhatsApp number, but its type and eligibility have not yet been confirmed.

Before setup:
- Determine whether the existing number is WhatsApp Messenger or WhatsApp Business App.
- If Business App, check eligibility for Coexistence.
- If ordinary Messenger, explain migration/new-number implications before any change.
- Never migrate, disconnect, or delete an account without explicit Owner approval.

Both channels use the same backend and database. Store channel metadata with messages. Secure webhook verification, sender allowlisting, idempotency, rate limits, and token storage are required. Only an authorized Owner sender may execute Owner commands. Follow Meta's current customer-service-window, template, and pricing rules.

## 8. AI provider and budget

The production model/provider is not yet selected. Keep the provider configurable; do not hard-code the application to one vendor.

Monthly AI API budget:
- Target cap: Rp100,000.
- Internal usage limit: Rp80,000.
- Reserve: Rp20,000.
- Alerts at Rp50,000 and Rp70,000.
- Block new AI requests at Rp80,000 pending Owner review; in-flight requests may cause a small overrun.

Use one shared model/provider where practical. Call AI only for tasks requiring language/reasoning. Use deterministic backend code for arithmetic, ledger operations, permissions, and validation. Avoid sending the entire conversation on every turn; use bounded context and summaries.

ChatGPT or Gemini consumer subscriptions do not automatically pay for API usage. API billing must be evaluated separately.

## 9. Interface and delivery

- Custom UI combining ChatGPT-like minimal chat, Discord-like AI team panel, and Dark Finance dashboard.
- Responsive desktop and Android layouts.
- PWA installability is desired.
- Login screen: “MYOSOTIS × USA SQUAD”, “PRIVATE MANAGEMENT WORKSPACE”, “Authorized Management Only · USA Squad”.
- Username, password, sign-in.
- Navy background, red accents, white text.
- Dashboard data is database-backed; visual mockups are not production data.

## 10. Development approach

- Use Google Antigravity with Gemini for this project.
- Keep OpenCode for the separate public USA Squad website and other website projects.
- Keep separate project folders, repositories, configurations, and databases.
- Start with Windows-native development; Docker/WSL2/Ubuntu are not mandatory for the first local milestone.
- Use Git and small, reviewable changes.
- Do not deploy remotely until local functionality, security, and backups are tested.

## 11. Suggested milestones

1. Project documentation, repository, and local environment.
2. Authentication, roles, base layout, and navigation.
3. Database migrations and audit foundation.
4. Finance ledger and transaction approval workflow.
5. AI orchestration and the three employee roles.
6. AI group chat and task center.
7. Finance dashboard and reporting.
8. WhatsApp eligibility check and Cloud API integration.
9. Security testing, backup/restore, and local acceptance.
10. Remote deployment after Owner approval.

## 12. Non-negotiable acceptance principles

- No unauthenticated access to private workspace.
- Management role cannot mutate data, even through direct API requests.
- No financial posting without Owner approval.
- No hard delete of posted financial history.
- No fabricated finance figures, match statistics, quotes, or news facts.
- All material actions are auditable.
- WhatsApp account changes require explicit approval.
