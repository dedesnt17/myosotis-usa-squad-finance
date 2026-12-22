import { ArrowClockwise, Tray, WarningCircle, type Icon } from "@phosphor-icons/react";

export function LoadingState({ label = "Memuat..." }: { label?: string }) {
  return (
    <div className="state-card">
      <div className="spinner" aria-hidden="true" />
      <p>{label}</p>
    </div>
  );
}

export function ErrorState({ title = "Terjadi kesalahan", detail, onRetry }: { title?: string; detail?: string; onRetry?: () => void }) {
  return (
    <div className="state-card state-error">
      <h3><WarningCircle size={20} weight="fill" aria-hidden="true" />{title}</h3>
      {detail && <p>{detail}</p>}
      {onRetry && (
        <button className="btn btn-secondary" onClick={onRetry}>
          <ArrowClockwise size={16} aria-hidden="true" />Coba lagi
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, detail, icon: IconCmp = Tray }: { title: string; detail: string; icon?: Icon }) {
  return (
    <div className="empty-state">
      <span className="empty-icon" aria-hidden="true"><IconCmp size={20} /></span>
      <h3>{title}</h3>
      <p>{detail}</p>
    </div>
  );
}
