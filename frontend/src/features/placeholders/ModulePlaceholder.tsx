import { CircleDashed, Hammer } from "@phosphor-icons/react";

export function ModulePlaceholder({ title, description, items }: { title: string; description: string; items: string[] }) {
  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        <span className="status-pill pill-warn"><Hammer size={13} aria-hidden="true" />Belum tersedia</span>
      </header>
      <section className="panel">
        <div className="panel-head"><h3>Rencana fitur</h3></div>
        <ul className="simple-list">
          {items.map((item) => <li key={item}><CircleDashed size={18} aria-hidden="true" />{item}</li>)}
        </ul>
      </section>
    </div>
  );
}
