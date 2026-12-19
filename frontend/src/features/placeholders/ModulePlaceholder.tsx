import { EmptyState } from "../../components/feedback/States";

export function ModulePlaceholder({ title, description, items }: { title: string; description: string; items: string[] }) {
  return (
    <div className="page-stack">
      <section className="panel">
        <p className="eyebrow">Module Preview</p>
        <h2>{title}</h2>
        <p className="muted">{description}</p>
      </section>
      <section className="panel">
        <div className="panel-head">
          <div>
            <p className="panel-label">Rencana fitur</p>
            <h3>Belum diaktifkan (API/Phase belum tersedia)</h3>
          </div>
          <span className="empty-badge">Placeholder</span>
        </div>
        <ul className="simple-list">
          {items.map((item) => <li key={item}>{item}</li>)}
        </ul>
        <div className="mt-16">
          <EmptyState
            title="Belum terhubung ke endpoint bisnis"
            detail="Halaman ini sengaja placeholder. Tidak ada data dummy, tidak ada aksi mutasi, dan tidak ada endpoint bisnis palsu."
          />
        </div>
      </section>
    </div>
  );
}
