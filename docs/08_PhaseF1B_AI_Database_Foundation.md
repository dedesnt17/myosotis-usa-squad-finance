# Phase F1-B — AI Database Foundation

Status: implemented (migration + ORM models + tests) on `myosotis_usa_squad_test` only.  
Boundary: **F1-B only**. No AI chat runtime, no F1-C, no provider runtime call, no frontend AI chat implementation.

## 1) Tujuan

Menyiapkan fondasi database untuk:
- conversation history (per user + agent),
- AI messages,
- AI usage tracking,
- dasar kontrol budget (policy constants; cost calculation belum diaktifkan karena pricing/kurs belum tervalidasi).

## 2) Database safety (wajib)

- Migration diuji/dijalankan **hanya** lewat test harness ke `myosotis_usa_squad_test` (pytest/alembic fixture).
- **Tidak menyentuh** `myosotis_usa_squad` (main DB).
- Tidak ada reset/downgrade main DB.
- Tidak ada import data historis, tidak ada data transaksi dummy ledger.
- Tidak mengubah tabel finance existing.
- File migration dibuat, tetapi **tidak dijalankan manual ke production/main DB**.

## 3) Migration

- Revision: `0004_phaseF_ai_db_foundation`
- Down revision: `0003_phaseD2_coa_hardening`
- File: `backend/alembic/versions/0004_phaseF_ai_db_foundation.py`

Catatan: revision ID disingkat agar aman dengan batas panjang `alembic_version.version_num` (varchar(32) pada setup existing).

## 4) Schema & relationship

### `ai_conversations`
- `id` UUID PK (`gen_random_uuid()`).
- `user_id` UUID FK -> `users.id` (`ON DELETE RESTRICT`).
- `agent_key` (`ran|char|racha`).
- `title` nullable (non-blank jika diisi).
- `status` (`active|archived|closed`, default `active`).
- `created_at`, `updated_at`.

Purpose: container percakapan per user + agent (isolasi ownership).

### `ai_messages`
- `id` UUID PK.
- `conversation_id` UUID FK -> `ai_conversations.id` (`ON DELETE RESTRICT`).
- `role` (`system|user|assistant`).
- `content` TEXT (non-blank).
- `provider` nullable, `model` nullable.
- `input_tokens` / `output_tokens` / `total_tokens` nullable (>= 0).
- `correlation_id` UUID.
- `created_at`.

Purpose: riwayat pesan conversation. Tidak ada kolom secret/API key.

### `ai_usage_events`
- `id` UUID PK.
- `user_id` UUID FK -> `users.id` (`ON DELETE RESTRICT`).
- `conversation_id` UUID nullable FK -> `ai_conversations.id` (`ON DELETE RESTRICT`).
- `agent_key` (`ran|char|racha`).
- `provider`, `model`.
- `input_tokens`, `output_tokens`, `total_tokens` (integer, >= 0).
- `estimated_cost_idr` numeric(18,2) nullable, >= 0.
- `pricing_source` nullable.
- `request_status` (`success|error|timeout|rate_limited|blocked_budget|blocked_policy|cancelled`).
- `correlation_id` UUID.
- `created_at`.

Purpose: append-only usage ledger untuk audit/budget control.

## 5) Indexes & constraints

- `ai_conversations`: check agent/status/title; index (`user_id`,`created_at`), (`user_id`,`agent_key`,`created_at`).
- `ai_messages`: check role/content/token non-negative; index (`conversation_id`,`created_at`), (`correlation_id`).
- `ai_usage_events`: check agent/status/token/cost non-negative; index (`user_id`,`created_at`), (`conversation_id`,`created_at`), (`agent_key`,`created_at`), (`correlation_id`).
- Semua FK memakai `RESTRICT` untuk mencegah penghapusan yang menghilangkan jejak usage/history secara tidak sengaja.
- Trigger append-only pada `ai_usage_events`: `UPDATE` dan `DELETE` ditolak (`prevent_ai_usage_event_mutation`).

## 6) Security review

- Tidak ada kolom API key/secret/password/auth token/cookie.
- `estimated_cost_idr` nullable: **tidak ada pricing/kurs yang dikarang**.
- Ownership conversation diikat ke `user_id`; query runtime (F1-C nanti) wajib filter user+agent.
- Usage events append-only (immutability trigger).
- Content message disimpan sebagai teks biasa; service F1-C harus tetap redaksi data sensitif/secrets sebelum simpan.
- Gap Phase E Step 2 (finance mutation routes belum validasi Origin/CSRF backend) **tetap dicatat, belum selesai**.

## 7) Budget foundation

Konstanta policy (sudah disetujui Owner, di `backend/app/core/ai_budget_policy.py`):
- Monthly budget: Rp100.000
- Internal hard cap: Rp80.000
- Reserve: Rp20.000
- Warning: Rp50.000 dan Rp70.000
- Scope: global workspace

Belum ada enforcement runtime; enforcement membutuhkan usage events + pricing tervalidasi (F1-C+).

## 8) Tests

Command:
- `python3 -m pytest tests/test_phaseF1B_ai_database_foundation.py -q`
- `python3 -m pytest -q` (full backend regression, test DB only)

Result:
- F1-B tests: **6 passed**.
- Full backend suite: **101 passed, 1 warning** (pre-existing StarletteDeprecationWarning dari fastapi testclient/httpx).

F1-B coverage:
- Tabel AI ada setelah migration.
- Conversation/message/usage relationship + ownership query by user/agent.
- Usage event persistence.
- Append-only protection (update/delete ditolak).
- FK integrity + role/agent/status/token checks.
- Budget policy constants.
- Tidak ada kolom secret di tabel AI.

## 9) DB verification

- Test harness memverifikasi target DB adalah `myosotis_usa_squad_test` (conftest guard + current_database check).
- Migration upgrade/downgrade berjalan pada test DB selama pytest session.
- Tidak ada perintah migration yang dijalankan ke main DB.

## 10) Known limitations / next step

- Belum ada AI chat runtime/service/API (F1-C).
- Belum ada enforcement budget runtime.
- Belum ada pricing source tervalidasi untuk `estimated_cost_idr`.
- Belum ada endpoint/UI conversation.
- Rekomendasi next step (setelah approval): F1-C runtime + endpoint chat Owner-only dengan permission enforcement, conversation isolation, budget guard, dan mocked-provider tests; tetap tanpa real provider call berbayar tanpa approval.
