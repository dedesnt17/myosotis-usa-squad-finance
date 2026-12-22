import { PaperPlaneRight } from "@phosphor-icons/react";
type Props = {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  sending?: boolean;
  onSend: () => void;
  agentName: string;
};

export function ChatComposer({ value, onChange, disabled, sending, onSend, agentName }: Props) {
  const canSend = !disabled && !sending && value.trim().length > 0;

  return (
    <div className="chat-composer">
      <div className="chat-composer-inner">
        <textarea
          className="chat-input"
          rows={2}
          placeholder={`Tulis pesan untuk ${agentName}...`}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (canSend) onSend();
            }
          }}
          aria-label="Pesan chat"
          disabled={disabled}
        />
        <button type="button" className="btn btn-primary" onClick={onSend} disabled={!canSend}>
          <PaperPlaneRight size={16} weight="fill" aria-hidden="true" />
          {sending ? "Mengirim..." : "Kirim"}
        </button>
      </div>
      <p className="chat-composer-foot muted small">Enter kirim, Shift+Enter baris baru. AI tidak menjalankan aksi finance.</p>
    </div>
  );
}
