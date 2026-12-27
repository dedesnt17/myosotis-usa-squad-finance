import { FilePdf } from "@phosphor-icons/react";
import { useState } from "react";
import { downloadFinanceReport, reportPeriod } from "../../../lib/api/reports";

export function ReportButton({ request }: { request: string }) {
  const period = reportPeriod(request);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="chat-attachment">
      <button
        type="button"
        className="btn btn-secondary btn-small"
        onClick={() => {
          setError(null);
          downloadFinanceReport(period.start, period.end).catch((e: Error) => setError(e.message));
        }}
      >
        <FilePdf size={16} aria-hidden="true" />Unduh PDF: {period.label}
      </button>
      {error && <p className="muted small" role="alert">{error}</p>}
    </div>
  );
}
