import { CheckCircle, Clock, PencilSimple, Prohibit, SealCheck, XCircle, type Icon } from "@phosphor-icons/react";
import { txStatusLabel, type FinanceTxStatus } from "../../lib/api/finance";

const STATUS: Record<FinanceTxStatus, { tone: string; icon: Icon }> = {
  draft: { tone: "", icon: PencilSimple },
  pending_approval: { tone: "pill-warn", icon: Clock },
  approved: { tone: "pill-info", icon: SealCheck },
  posted: { tone: "pill-ok", icon: CheckCircle },
  rejected: { tone: "pill-danger", icon: XCircle },
  cancelled: { tone: "pill-danger", icon: Prohibit },
};

export function StatusBadge({ status }: { status: FinanceTxStatus }) {
  const { tone, icon: IconCmp } = STATUS[status] ?? STATUS.draft;
  return (
    <span className={`status-pill ${tone}`}>
      <IconCmp size={13} weight="fill" aria-hidden="true" />
      {txStatusLabel(status)}
    </span>
  );
}
