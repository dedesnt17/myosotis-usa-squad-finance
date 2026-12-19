# Phase E Step 2 — Frontend Finance Workflow (Owner)

Status: implemented in frontend + verified by automated tests and live browser on `myosotis_usa_squad_test`.  
Boundary: stops before Phase F (Char AI Runtime). No backend/schema change, no AI provider, no WhatsApp, no contracts, no forecasting, no migration, no deployment.

## 1) Ringkasan inspeksi (sebelum coding)

- Backend Phase D sudah mendukung workflow yang dibutuhkan Step 2: draft create/update, submit, approve, reject (reason wajib), post, reverse (reason wajib, max 500), cancel, detail transaksi, approval history, journals, balances.
- `TransactionActionRequest` menerima `note` dan `idempotency_key` opsional; tetapi `idempotency_key` belum dipakai di service action (`submit/approve/reject/cancel/post/reverse`). Ini gap backend yang sudah ada, bukan perubahan Phase E.
- Tidak ada endpoint journal per transaction dan tidak ada endpoint detail gabungan (tx + journal lines + approval history). Frontend menyusun detail dari endpoint yang sudah ada.
- Finance mutation routes belum memakai validasi Origin/CSRF backend (`validate_origin_and_csrf`) — gap backend existing. Frontend tetap mengirim `X-CSRF-Token` sesuai pola yang sudah ada.
- RBAC backend tetap source of truth (Owner-only untuk finance mutations/raw; Management aggregate-only dashboard).

## 2) File yang diubah / ditambah

- `frontend/src/lib/api/finance.ts` — tambah tipe + client functions untuk draft create/update/detail/approvals/journals/actions (submit/cancel/post/reverse) dan helper `txActionLabel`, `parseIDRAmount`, `newIdempotencyKey`.
- `frontend/src/features/finance/FinanceCenterPage.tsx` — workflow UI Owner: form draft create/edit, submit/approve/reject/cancel/post/reverse dengan konfirmasi, detail transaksi (jurnal + approval history), handling error/409/422/network timeout dengan refresh status, guard double-submit.
- `frontend/src/features/finance/components/TransactionFormModal.tsx` — modal form draft (create/edit) dengan validasi UI, filter akun source/destination sesuai tipe transaksi, konfirmasi opening balance, idempotency key saat create.
- `frontend/src/styles/globals.css` — style modal/form/detail/journal/approval history + responsive.
- `frontend/src/test/finance.test.tsx` — update test existing (label submit "Disubmit") + tambah test detail transaksi menampilkan jurnal & riwayat approval.
- `frontend/src/test/finance-workflow.test.tsx` — test workflow stateful mock (create/edit/submit/approve/reject/post/reverse/cancel, validasi amount/akun, duplicate submit guard, CSRF header, Management denial).
- `docs/07_PhaseE_Step2_Frontend.md` — laporan ini.

## 3) Workflow yang diimplementasikan (UI)

- **Draft create/edit**: modal form (type, date, amount IDR, description, source/destination, category/counterparty/notes). Edit hanya untuk status Draft. Opening balance butuh checkbox konfirmasi eksplisit. Adjustment butuh alasan/catatan.
- **Submit**: Draft -> Pending Approval, konfirmasi dulu.
- **Approve**: Pending Approval -> Approved, konfirmasi.
- **Reject**: Pending Approval -> Rejected, alasan wajib.
- **Post**: Approved -> Posted, konfirmasi; untuk adjustment wajib alasan. Posting tetap lewat backend.
- **Reverse**: Posted only, alasan wajib (<=500), konfirmasi, tampilkan jurnal pembalik + status riwayat "Dibalik".
- **Cancel**: Draft/Pending/Approved -> Cancelled, catatan opsional.
- **Detail transaksi**: info transaksi, source/destination (label akun), amount IDR, status, rejection/cancel reason (jika ada), jurnal entries (debit/credit terpisah + total), approval history (action/actor/timestamp/note).
- **Error handling**: 401 -> sesi expired flow existing; 403/409/422/network/server ditampilkan sebagai pesan aman (tanpa raw backend detail di console/UI feature code). Saat konflik/timeout aksi, UI refresh status transaksi terbaru sebelum user retry.

## 4) Endpoint backend yang dipakai frontend

- `GET /api/v1/finance/balances/cashflow-summary`
- `GET /api/v1/finance/balances/accounts`
- `GET /api/v1/finance/accounts`
- `GET /api/v1/finance/transactions?limit=`
- `GET /api/v1/finance/transactions/pending-approvals?limit=`
- `GET /api/v1/finance/transactions/{tx_id}`
- `GET /api/v1/finance/transactions/{tx_id}/approvals`
- `GET /api/v1/finance/journals?limit=`
- `POST /api/v1/finance/transactions/drafts`
- `PATCH /api/v1/finance/transactions/{tx_id}`
- `POST /api/v1/finance/transactions/{tx_id}/submit`
- `POST /api/v1/finance/transactions/{tx_id}/approve`
- `POST /api/v1/finance/transactions/{tx_id}/reject`
- `POST /api/v1/finance/transactions/{tx_id}/cancel`
- `POST /api/v1/finance/transactions/{tx_id}/post`
- `POST /api/v1/finance/transactions/{tx_id}/reverse`

Catatan: detail jurnal transaksi disusun dari `GET /journals` (scan `transaction_id` / `reversal_of_journal_entry_id`) karena belum ada endpoint journal-per-transaction.

## 5) Verifikasi otomatis

- Frontend tests: `npm test -- --run` (Vitest) — **6 file, 35 tests passed**.
- Frontend typecheck: `npx tsc --noEmit` — passed.
- Frontend build: `npm run build` (`tsc -b && vite build`) — passed.

## 6) Verifikasi browser (live, test DB)

Lingkungan verifikasi:
- Backend aktif di `127.0.0.1:8000` (OpenAPI reachable). Frontend dev server dijalankan di `localhost:3000` (Vite).
- `backend/.env` tetap menunjuk ke main DB (`DB_NAME=myosotis_usa_squad`), **tidak diubah**.
- Verifikasi browser dilakukan terhadap data test DB yang sudah ada (`myosotis_usa_squad_test`) dengan mengaktifkan sementara 2 akun test-only Phase E yang sudah ada sebelumnya (`phaseE_owner_test` / `phaseE_mgmt_test`) hanya untuk login browser; akun ini sebelumnya inactive, lalu **dinonaktifkan kembali** setelah verifikasi selesai. Tidak ada migration, tidak ada reset DB.

Hasil browser (Owner):
- Login Owner berhasil.
- Finance Center menampilkan 5 tab dan saldo berbasis ledger posted.
- Draft dibuat lewat modal UI (Expense, ACC-OP -> ACC-CASH, Rp 150.000,00, deskripsi "Biaya operasional uji browser") -> sukses (`Draft ... tersimpan`).
- Submit draft -> konfirmasi -> status menjadi Pending Approval.
- Approve dari tab Approvals -> konfirmasi -> sukses.
- Post transaksi approved -> konfirmasi -> status Posted.
- Detail transaksi menampilkan jurnal posted (debit/credit terpisah, total seimbang) dan riwayat approval (Disubmit/Disetujui/Diposting + actor + timestamp + catatan approve).
- Reverse posted -> alasan wajib diisi -> konfirmasi -> jurnal pembalik tampil (debit/credit tertukar) dan riwayat approval mencatat "Dibalik" dengan alasan.

Hasil browser (Management):
- Login Management berhasil.
- Dashboard menampilkan mode Management agregat read-only; detail transaksi disembunyikan.
- Akses langsung `/finance` tidak memberikan akses Finance Center Owner (tetap pada boundary Management / route guard).

Catatan data test DB dari verifikasi browser: dibuat 4 akun COA uji (ACC-CASH/ACC-BANK/ACC-OP/ACC-INC) dan 1 transaksi expense yang diposting lalu direverse pada `myosotis_usa_squad_test`. Tidak ada data dummy/historis produksi; tidak ada tulis ke main DB.

## 7) Security review

- Backend tetap source of truth untuk RBAC dan state machine; frontend hanya guard UI.
- Tidak ada optimistic balance update; saldo di-refresh dari backend.
- Tidak ada angka finansial hardcoded/dummy.
- Tidak ada mass approval/bulk posting.
- Reject/reverse membutuhkan alasan (UI + backend enforcement).
- CSRF token dikirim pada mutation frontend (`X-CSRF-Token`) sesuai pola existing client.
- Error handling aman/generik untuk 401/403/409/422/network/timeout; detail sensitif tidak ditampilkan.
- Known backend gap (tidak diubah): finance mutation routes belum validasi Origin/CSRF di backend; action `idempotency_key` belum dipakai service action.

## 8) Gap / limitasi yang tersisa (untuk tahap berikutnya)

- Belum ada endpoint journal per-transaction / detail gabungan; detail memakai fetch transaksi + approvals + list journals.
- Backend belum memaksa idempotency key pada action endpoints (duplikasi aksi masih dicegah terutama oleh status transition/DB constraint, bukan idempotency record action).
- Backend finance routes belum memakai Origin/CSRF validation (frontend sudah kirim token).
- Belum ada UI create/edit Chart of Accounts (di luar scope Step 2; COA dibaca saja).
- Browser live verification memakai akun test Phase E yang sudah ada di test DB; akun tersebut sudah dikembalikan ke status inactive setelah verifikasi. Sisa data uji di test DB (4 akun COA + 1 transaksi posted lalu direversed) dibiarkan apa adanya dan dilaporkan (tanpa reset/hapus destruktif).
- Belum ada Phase F (Char AI Runtime) / WhatsApp / forecasting / contracts workflow lanjutan.

## 9) Status akhir

- Scope Phase E Step 2 terpenuhi pada frontend untuk workflow Owner Finance Center.
- Semua tes frontend relevan lulus, typecheck lulus, build lulus.
- **STOP di sini. Tidak lanjut ke Phase F / Char AI Runtime.**
