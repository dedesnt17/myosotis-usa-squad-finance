import { FloppyDisk, X } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";
import {
  newIdempotencyKey,
  parseIDRAmount,
  txTypeLabel,
  type ChartOfAccount,
  type FinancialTransaction,
  type FinanceTxType,
  type TransactionDraftInput,
  type TransactionDraftUpdate,
} from "../../../lib/api/finance";

const TX_TYPES: FinanceTxType[] = ["income", "expense", "transfer", "opening_balance", "adjustment"];

type Props = {
  accounts: ChartOfAccount[];
  initial?: FinancialTransaction | null;
  busy: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (payload: TransactionDraftInput | TransactionDraftUpdate, mode: "create" | "edit") => Promise<void>;
};

function isCashBank(account: ChartOfAccount): boolean {
  return account.account_type === "asset" && (account.account_subtype === "cash" || account.account_subtype === "bank");
}

function accountLabel(account: ChartOfAccount): string {
  return `${account.code} — ${account.name} (${account.account_type}${account.account_subtype ? `/${account.account_subtype}` : ""})`;
}

export function TransactionFormModal({ accounts, initial, busy, error, onClose, onSubmit }: Props) {
  const mode: "create" | "edit" = initial ? "edit" : "create";
  const [transactionType, setTransactionType] = useState<FinanceTxType | "">("");
  const [transactionDate, setTransactionDate] = useState("");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [referenceNo, setReferenceNo] = useState("");
  const [category, setCategory] = useState("");
  const [counterparty, setCounterparty] = useState("");
  const [notes, setNotes] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [destinationId, setDestinationId] = useState("");
  const [openingConfirmed, setOpeningConfirmed] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (!initial) {
      setTransactionType("");
      setTransactionDate("");
      setAmount("");
      setDescription("");
      setReferenceNo("");
      setCategory("");
      setCounterparty("");
      setNotes("");
      setSourceId("");
      setDestinationId("");
      setOpeningConfirmed(false);
      return;
    }
    setTransactionType(initial.transaction_type);
    setTransactionDate(initial.transaction_date);
    setAmount(String(initial.amount ?? ""));
    setDescription(initial.description || "");
    setReferenceNo(initial.reference_no || "");
    setCategory(initial.category || "");
    setCounterparty(initial.counterparty || "");
    setNotes(initial.notes || "");
    setSourceId(initial.source_account_id || "");
    setDestinationId(initial.destination_account_id || "");
    setOpeningConfirmed(false);
  }, [initial]);

  const usable = useMemo(() => accounts.filter((a) => a.is_active && a.is_postable), [accounts]);

  const { sourceOptions, destinationOptions } = useMemo(() => {
    switch (transactionType) {
      case "income":
        return {
          sourceOptions: usable.filter(isCashBank),
          destinationOptions: usable.filter((a) => a.account_type === "income"),
        };
      case "expense":
        return {
          sourceOptions: usable.filter((a) => a.account_type === "expense"),
          destinationOptions: usable.filter(isCashBank),
        };
      case "transfer":
        return {
          sourceOptions: usable.filter(isCashBank),
          destinationOptions: usable.filter(isCashBank),
        };
      case "opening_balance":
        return {
          sourceOptions: usable.filter((a) => a.account_type === "asset"),
          destinationOptions: usable.filter((a) => a.account_type === "equity"),
        };
      case "adjustment":
        return { sourceOptions: usable, destinationOptions: usable };
      default:
        return { sourceOptions: [], destinationOptions: [] };
    }
  }, [transactionType, usable]);

  const hint = useMemo(() => {
    switch (transactionType) {
      case "income": return "Sumber: kas/bank. Tujuan: akun income.";
      case "expense": return "Sumber: akun expense. Tujuan: kas/bank.";
      case "transfer": return "Sumber dan tujuan harus kas/bank berbeda. Transfer tidak dihitung sebagai income/expense.";
      case "opening_balance": return "Hanya untuk saldo awal yang sah. Sumber: asset. Tujuan: equity. Tidak boleh dipakai untuk transaksi biasa.";
      case "adjustment": return "Penyesuaian memerlukan alasan. Sumber dan tujuan harus akun aktif/postable.";
      default: return "Pilih jenis transaksi untuk melihat akun yang diizinkan.";
    }
  }, [transactionType]);

  const handleSubmit = async () => {
    setValidationError(null);
    if (!transactionType) { setValidationError("Jenis transaksi wajib dipilih."); return; }
    if (!transactionDate) { setValidationError("Tanggal transaksi wajib diisi."); return; }
    const normalizedAmount = parseIDRAmount(amount);
    if (!normalizedAmount) { setValidationError("Nominal harus lebih dari 0 dan maksimal 2 angka desimal."); return; }
    if (!description.trim()) { setValidationError("Deskripsi wajib diisi."); return; }
    if (!sourceId || !destinationId) { setValidationError("Source account dan destination account wajib dipilih."); return; }
    if (sourceId === destinationId) { setValidationError("Source dan destination tidak boleh sama."); return; }
    if (transactionType === "adjustment" && !notes.trim()) { setValidationError("Adjustment wajib memiliki alasan."); return; }
    if (transactionType === "opening_balance" && !openingConfirmed) {
      setValidationError("Konfirmasi bahwa ini benar-benar saldo awal yang sah.");
      return;
    }

    const base: TransactionDraftInput = {
      transaction_date: transactionDate,
      transaction_type: transactionType,
      amount: normalizedAmount,
      description: description.trim(),
      source_account_id: sourceId,
      destination_account_id: destinationId,
    };
    if (referenceNo.trim()) base.reference_no = referenceNo.trim();
    if (category.trim()) base.category = category.trim();
    if (counterparty.trim()) base.counterparty = counterparty.trim();
    if (notes.trim()) base.notes = notes.trim();
    if (mode === "create") base.idempotency_key = newIdempotencyKey();

    const payload: TransactionDraftInput | TransactionDraftUpdate = base;
    await onSubmit(payload, mode);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={mode === "create" ? "Form draft transaksi" : "Form edit draft"} onClick={() => !busy && onClose()}>
      <div className="modal-card modal-card-wide" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <p className="panel-label">Finance workflow</p>
            <h3>{mode === "create" ? "Buat draft transaksi" : `Edit draft ${initial?.reference_no || ""}`}</h3>
          </div>
          <button className="btn btn-ghost btn-small" onClick={onClose} disabled={busy}><X size={15} aria-hidden="true" />Tutup</button>
        </div>

        <p className="muted small">Draft disimpan lebih dulu. Approval dan posting adalah langkah terpisah setelah draft disubmit.</p>

        <div className="form-grid">
          <label className="field">
            <span>Jenis transaksi *</span>
            <select className="input" value={transactionType} onChange={(e) => { setTransactionType(e.target.value as FinanceTxType | ""); setSourceId(""); setDestinationId(""); setOpeningConfirmed(false); }} disabled={busy}>
              <option value="">Pilih jenis...</option>
              {TX_TYPES.map((t) => <option key={t} value={t}>{txTypeLabel(t)}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Tanggal transaksi *</span>
            <input className="input" type="date" value={transactionDate} onChange={(e) => setTransactionDate(e.target.value)} disabled={busy} />
          </label>

          <label className="field">
            <span>Nominal (IDR) *</span>
            <input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Contoh: 1250000" disabled={busy} />
          </label>

          <label className="field">
            <span>Reference number (opsional)</span>
            <input className="input" value={referenceNo} onChange={(e) => setReferenceNo(e.target.value)} placeholder="Dibiarkan kosong → dibuat backend" disabled={busy} />
          </label>

          <label className="field field-full">
            <span>Deskripsi *</span>
            <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Tujuan transaksi" disabled={busy} />
          </label>

          <label className="field">
            <span>Source account *</span>
            <select className="input" value={sourceId} onChange={(e) => setSourceId(e.target.value)} disabled={busy || !transactionType}>
              <option value="">Pilih akun...</option>
              {sourceOptions.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Destination account *</span>
            <select className="input" value={destinationId} onChange={(e) => setDestinationId(e.target.value)} disabled={busy || !transactionType}>
              <option value="">Pilih akun...</option>
              {destinationOptions.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Kategori (opsional)</span>
            <input className="input" value={category} onChange={(e) => setCategory(e.target.value)} disabled={busy} />
          </label>

          <label className="field">
            <span>Counterparty (opsional)</span>
            <input className="input" value={counterparty} onChange={(e) => setCounterparty(e.target.value)} disabled={busy} />
          </label>

          <label className="field field-full">
            <span>Catatan / alasan {transactionType === "adjustment" ? "*" : "(opsional)"}</span>
            <textarea className="input textarea" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} disabled={busy} />
          </label>
        </div>

        <p className="muted small mt-12">{hint}</p>

        {transactionType === "opening_balance" && (
          <label className="checkline">
            <input type="checkbox" checked={openingConfirmed} onChange={(e) => setOpeningConfirmed(e.target.checked)} disabled={busy} />
            <span>Saya memahami bahwa ini adalah saldo awal resmi, bukan transaksi operasional.</span>
          </label>
        )}

        {validationError && <div className="notice notice-error mt-12">{validationError}</div>}
        {error && <div className="notice notice-error mt-12">{error}</div>}

        <div className="form-actions">
          <button className="btn btn-secondary" onClick={onClose} disabled={busy}>Batal</button>
          <button className="btn btn-primary" onClick={() => void handleSubmit()} disabled={busy}>
            <FloppyDisk size={16} aria-hidden="true" />
            {busy ? "Menyimpan..." : mode === "create" ? "Simpan Draft" : "Simpan Perubahan"}
          </button>
        </div>
      </div>
    </div>
  );
}
