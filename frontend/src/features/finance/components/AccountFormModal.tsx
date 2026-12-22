import { FloppyDisk, X } from "@phosphor-icons/react";
import { useMemo, useState } from "react";
import type {
  ChartOfAccountCreateInput,
  FinanceAccountSubtype,
  FinanceAccountType,
  FinanceCashflowCategory,
  FinanceNormalBalance,
} from "../../../lib/api/finance";

const ACCOUNT_TYPES: { value: FinanceAccountType; label: string }[] = [
  { value: "asset", label: "Asset" },
  { value: "liability", label: "Liability" },
  { value: "equity", label: "Equity" },
  { value: "income", label: "Income" },
  { value: "expense", label: "Expense" },
];

const SUBTYPES_BY_TYPE: Record<FinanceAccountType, { value: FinanceAccountSubtype; label: string }[]> = {
  asset: [
    { value: "cash", label: "Cash" },
    { value: "bank", label: "Bank" },
    { value: "accounts_receivable", label: "Accounts Receivable" },
    { value: "other_asset", label: "Other Asset" },
  ],
  liability: [
    { value: "accounts_payable", label: "Accounts Payable" },
    { value: "other_liability", label: "Other Liability" },
  ],
  equity: [
    { value: "opening_balance_equity", label: "Opening Balance Equity" },
    { value: "retained_earnings", label: "Retained Earnings" },
  ],
  income: [
    { value: "sponsorship_income", label: "Sponsorship Income" },
    { value: "tournament_prize_income", label: "Tournament Prize Income" },
    { value: "other_income", label: "Other Income" },
  ],
  expense: [
    { value: "player_salary", label: "Player Salary" },
    { value: "coach_analyst_salary", label: "Coach / Analyst Salary" },
    { value: "tournament_expenses", label: "Tournament Expenses" },
    { value: "jersey_equipment", label: "Jersey / Equipment" },
    { value: "operations", label: "Operations" },
    { value: "other_expense", label: "Other Expense" },
  ],
};

const CASHFLOW_OPTIONS: { value: "" | FinanceCashflowCategory; label: string }[] = [
  { value: "", label: "(Opsional)" },
  { value: "operating", label: "Operating" },
  { value: "investing", label: "Investing" },
  { value: "financing", label: "Financing" },
  { value: "non_cash", label: "Non-cash" },
];

function normalBalanceFor(type: FinanceAccountType | ""): FinanceNormalBalance | "" {
  if (type === "asset" || type === "expense") return "debit";
  if (type === "liability" || type === "equity" || type === "income") return "credit";
  return "";
}

type Props = {
  busy: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (payload: ChartOfAccountCreateInput) => Promise<void>;
};

export function AccountFormModal({ busy, error, onClose, onSubmit }: Props) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [accountType, setAccountType] = useState<FinanceAccountType | "">("");
  const [accountSubtype, setAccountSubtype] = useState<FinanceAccountSubtype | "">("");
  const [cashflowCategory, setCashflowCategory] = useState<"" | FinanceCashflowCategory>("");
  const [category, setCategory] = useState("");
  const [description, setDescription] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [validationError, setValidationError] = useState<string | null>(null);

  const subtypeOptions = useMemo(
    () => (accountType ? SUBTYPES_BY_TYPE[accountType] : []),
    [accountType],
  );

  const normalBalance = normalBalanceFor(accountType);

  const handleTypeChange = (next: FinanceAccountType | "") => {
    setAccountType(next);
    setAccountSubtype(""); // reset agar tidak ada subtype yang tidak cocok dengan type
  };

  const handleSubmit = async () => {
    setValidationError(null);
    const trimmedCode = code.trim();
    const trimmedName = name.trim();
    if (!trimmedCode) { setValidationError("Kode akun wajib diisi."); return; }
    if (trimmedCode.length > 32) { setValidationError("Kode akun maksimal 32 karakter."); return; }
    if (!trimmedName) { setValidationError("Nama akun wajib diisi."); return; }
    if (trimmedName.length > 160) { setValidationError("Nama akun maksimal 160 karakter."); return; }
    if (!accountType) { setValidationError("Account type wajib dipilih."); return; }
    if (accountSubtype && !subtypeOptions.some((s) => s.value === accountSubtype)) {
      setValidationError("Subtype tidak sesuai dengan account type.");
      return;
    }
    if (category.trim().length > 64) { setValidationError("Kategori maksimal 64 karakter."); return; }

    const payload: ChartOfAccountCreateInput = {
      code: trimmedCode,
      name: trimmedName,
      account_type: accountType,
      is_active: isActive,
      // Normal balance ditentukan otomatis sesuai aturan backend; tidak bisa diisi manual.
      normal_balance: normalBalance as FinanceNormalBalance,
    };
    const trimmedCategory = category.trim();
    const trimmedDescription = description.trim();
    if (trimmedCategory) payload.category = trimmedCategory;
    if (trimmedDescription) payload.description = trimmedDescription;
    if (accountSubtype) payload.account_subtype = accountSubtype;
    if (cashflowCategory) payload.cashflow_category = cashflowCategory;

    await onSubmit(payload);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Tambah akun COA" onClick={() => !busy && onClose()}>
      <div className="modal-card modal-card-wide" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <p className="panel-label">Chart of Accounts</p>
            <h3>Tambah Akun</h3>
          </div>
          <button className="btn btn-ghost btn-small" onClick={onClose} disabled={busy}><X size={15} aria-hidden="true" />Tutup</button>
        </div>

        <p className="muted small">Akun baru akan dibuat melalui backend. Normal balance mengikuti aturan tipe akun dan tidak dapat diubah manual.</p>

        <div className="form-grid">
          <label className="field">
            <span>Kode akun *</span>
            <input className="input" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Contoh: 1101" maxLength={32} disabled={busy} />
          </label>

          <label className="field">
            <span>Nama akun *</span>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Contoh: Kas Utama" maxLength={160} disabled={busy} />
          </label>

          <label className="field">
            <span>Account type *</span>
            <select className="input" value={accountType} onChange={(e) => handleTypeChange(e.target.value as FinanceAccountType | "")} disabled={busy}>
              <option value="">Pilih type...</option>
              {ACCOUNT_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Account subtype (opsional)</span>
            <select className="input" value={accountSubtype} onChange={(e) => setAccountSubtype(e.target.value as FinanceAccountSubtype | "")} disabled={busy || !accountType}>
              <option value="">{accountType ? "(Opsional) Pilih subtype..." : "Pilih account type dulu"}</option>
              {subtypeOptions.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Normal balance (otomatis)</span>
            <input className="input" value={normalBalance || "-"} readOnly disabled aria-readonly="true" />
          </label>

          <label className="field">
            <span>Cashflow category (opsional)</span>
            <select className="input" value={cashflowCategory} onChange={(e) => setCashflowCategory(e.target.value as "" | FinanceCashflowCategory)} disabled={busy}>
              {CASHFLOW_OPTIONS.map((c) => <option key={c.value || "_none"} value={c.value}>{c.label}</option>)}
            </select>
          </label>

          <label className="field">
            <span>Kategori (opsional)</span>
            <input className="input" value={category} onChange={(e) => setCategory(e.target.value)} placeholder="Kategori internal" maxLength={64} disabled={busy} />
          </label>

          <label className="field">
            <span>Status</span>
            <label className="checkline" style={{ marginTop: 8 }}>
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} disabled={busy} />
              <span>Akun aktif</span>
            </label>
          </label>

          <label className="field field-full">
            <span>Deskripsi (opsional)</span>
            <textarea className="input textarea" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Catatan/deskripsi akun" disabled={busy} />
          </label>
        </div>

        <p className="muted small mt-12">Aturan normal balance: asset/expense = debit; liability/equity/income = credit.</p>

        {validationError && <div className="notice notice-error mt-12">{validationError}</div>}
        {error && <div className="notice notice-error mt-12">{error}</div>}

        <div className="form-actions">
          <button className="btn btn-secondary" onClick={onClose} disabled={busy}>Batal</button>
          <button className="btn btn-primary" onClick={() => void handleSubmit()} disabled={busy}>
            <FloppyDisk size={16} aria-hidden="true" />
            {busy ? "Menyimpan..." : "Simpan Akun"}
          </button>
        </div>
      </div>
    </div>
  );
}
