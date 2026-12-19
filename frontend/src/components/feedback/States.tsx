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
      <h3>{title}</h3>
      {detail && <p>{detail}</p>}
      {onRetry && <button className="btn btn-secondary" onClick={onRetry}>Coba lagi</button>}
    </div>
  );
}

export function EmptyState({
  title,
  detail,
  badge = "Belum tersedia",
}: {
  title: string;
  detail: string;
  badge?: string;
}) {
  return (
    <div className="empty-state">
      <div className="empty-badge">{badge}</div>
      <h3>{title}</h3>
      <p>{detail}</p>
    </div>
  );
}
