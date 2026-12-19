# Database Integration Test Plan — Myosotis × USA Squad

**Baseline Schema:** `docs/03_Database_Schema_V1.3.md` (Approved Baseline)  
**Target Engine:** PostgreSQL 19 (`psycopg` 3 + SQLAlchemy 2.x + Alembic)

---

## 1. Execution Principles
- Run integration tests against an isolated local test database (never against production or live Owner data).
- Use real PostgreSQL 19 connections (no SQLite/mock substitutes for trigger, lock, or constraint tests).
- Wrap each test case in clean setup/teardown (or recreate schema via Alembic `upgrade head` / `downgrade base` in test fixtures).
- Concurrency tests must use **two independent PostgreSQL connections** (e.g., two `psycopg` connections or parallel worker threads/asyncio tasks) to prove real lock contention, serialization, and rollback behavior.

---

## 2. Phase 1 Test Cases (Identity, Governance & Immutable Audit)
1. **IT-P1-01 — `audit_logs` Immutability:**
   - Insert a valid `audit_logs` row (`actor_type = 'user'`).
   - Attempt `UPDATE audit_logs SET action = 'tampered'` → expect PostgreSQL exception (`SQLSTATE 55000` from `trg_00_audit_logs_immutable`).
   - Attempt `DELETE FROM audit_logs` → expect PostgreSQL exception (`SQLSTATE 55000`).
2. **IT-P1-02 — Actor & Role Constraints:**
   - Attempt inserting `users` with invalid `role` → rejected by `ck_users_role_valid`.
   - Insert two active `management` users → second fails `uq_users_active_management`.
   - Insert `audit_logs` with `actor_type = 'user'` and `actor_user_id IS NULL` → rejected by `ck_audit_logs_actor_consistency`.
3. **IT-P1-03 — Foreign Key `ON DELETE RESTRICT`:**
   - Attempt `DELETE FROM users` when referenced by `audit_logs` or `system_settings` → rejected by `ON DELETE RESTRICT`.

---

## 3. Finance & Ledger Integration Test Plan (Phases 2–4)

### 3.1 Immutable Records
- **IT-IMM-01 — `ledger_entries` Immutability:** `UPDATE` and `DELETE` on any posted `ledger_entries` row fail at DB trigger level.
- **IT-IMM-02 — `obligation_payments` Immutability:** `UPDATE` and `DELETE` on any `obligation_payments` row fail at DB trigger level (`trg_00_obligation_payments_immutable`).
- **IT-IMM-03 — `transaction_approvals` Immutability:** `UPDATE` and `DELETE` fail at DB trigger level.

### 3.2 Double-Entry Ledger & Atomic Posting Rollback
- **IT-LE-01 — Balanced Posting Invariant:** Posting a valid `expense`, `income`, `transfer`, `opening_balance`, or `obligation_settlement` inserts `>= 2` rows in `ledger_entries` where `SUM(debit) = SUM(credit)`.
- **IT-LE-02 — Imbalanced Entry Rejection:** Attempting to `COMMIT` a transaction whose `ledger_entries` have `SUM(debit) <> SUM(credit)` or `< 2` rows is rejected by the `DEFERRABLE INITIALLY DEFERRED` constraint trigger, rolling back `transaction_approvals` and `transactions` atomically.
- **IT-LE-03 — Posted Without Ledger Entries Rejection:** Attempting to set `transactions.workflow_status = 'posted'` without inserting `>= 2` balanced `ledger_entries` fails at `COMMIT` via the deferred trigger on `transactions`.
- **IT-LE-04 — Unpaid Guard (Cash-Basis):** Attempting to set `transactions.workflow_status = 'posted'` while `payment_status = 'unpaid'` fails `CHECK (workflow_status <> 'posted' OR payment_status IN ('paid', 'partially_paid'))`.

### 3.3 Partial Settlement & Reversal
- **IT-PS-01 — Staged Payments (Rp1,000,000 = Rp400,000 + Rp600,000):**
  - Creating `OB1` (`1,000,000.00`) produces `0` `ledger_entries` and `0` cash impact.
  - Posting `TX1` (`400,000.00`) updates `OB1.status = 'partially_paid'`, remaining = `600,000.00`, cash reduced by `400,000.00`.
  - Posting `TX2` (`600,000.00`) against the same `OB1` updates `OB1.status = 'paid'`, remaining = `0.00`, total cash reduced by `1,000,000.00`, with no duplicate obligation created.
- **IT-PS-02 — Overpayment Rejection:** Attempting a 3rd settlement `TX3` (`100,000.00`) against `OB1` (`paid`, remaining `0.00`) is rejected at `COMMIT` by the deferred trigger on `obligation_payments`.
- **IT-REV-01 — Reversal Restores Obligation & Nets Cash to Zero:**
  - Reverse `TX1` (`400,000.00`) via new `TX1_REV` (`adjustment`), mirror `ledger_entries`, and `OP1_REV` (`entry_type = 'reversal'`).
  - Verify `TX1`, `LE1`/`LE2`, and `OP1` remain untouched.
  - Verify cash sum across `workflow_status IN ('posted', 'reversed')` equals `0.00` (if only `TX1` + `TX1_REV` exist).
  - Verify `OB1` remaining returns to `1,000,000.00` (`status = 'open'`).
- **IT-REV-02 — Double-Reversal Blocked:**
  - Attempting to reverse `TX1` or `OP1` a second time fails `uq_transactions_single_active_reversal` and `uq_obligation_payments_single_reversal`.
  - Attempting to reverse `OP1_REV` fails `orig.entry_type = 'payment'` check.

### 3.4 Two-Connection Concurrency Tests (PostgreSQL 19)
- **IT-CC-01 — Concurrent Approval of Same Transaction:**
  - Connection A and Connection B simultaneously run approval for `TX1` (`pending_owner_approval`).
  - Expected: exactly **one** connection succeeds (`workflow_status = 'posted'`, 1 `transaction_approvals` row, 2 `ledger_entries` rows); the second connection fails cleanly (`Conflict` / unique constraint) without duplicate posting.
- **IT-CC-02 — Concurrent Partial Settlement (Direct SQL / Two Connections):**
  - `OB1` has `1,000,000.00` open.
  - Connection A inserts `OP_A = 600,000.00` (holding transaction open before `COMMIT`).
  - Connection B simultaneously executes `INSERT INTO obligation_payments` (`OP_B = 600,000.00`) directly via SQL (bypassing Python service layer).
  - Expected: Connection B blocks cleanly on `trg_10_obligation_payments_canonical_lock` (`FOR UPDATE` on `OB1`) with **no deadlock (`40P01`)**. When Connection A commits, Connection B resumes and its deferred constraint trigger rejects `OP_B` (`600,000 + 600,000 > 1,000,000`), leaving `OB1` at `600,000.00` applied / `400,000.00` remaining.
- **IT-CC-03 — Concurrent Settlement vs Reversal Deadlock Freedom:**
  - Connection A reverses `TX1` on `OB1` while Connection B approves `TX2` on `OB1`.
  - Expected: canonical lock order (`transactions` → `obligations`) completes both transactions cleanly or rejects invalid balance without `deadlock detected (40P01)`.

---

## 4. Prerequisites Before Running Phase 1–4 Tests
- Owner approval of Migration `0001_phase1_identity_audit` and subsequent Phase 2–4 migrations.
- Dedicated local test database (e.g. `myosotis_usa_squad_test`) and `pytest` added when test suite implementation is approved.
