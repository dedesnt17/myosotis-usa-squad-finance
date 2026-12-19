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
        <div className="chat-composer-actions">
          <span className="muted small chat-composer-hint">
            {sending ? "Mengirim ke backend..." : "Enter kirim • Shift+Enter baris baru"}
          </span>
          <button type="button" className="btn btn-primary btn-small" onClick={onSend} disabled={!canSend}>
            {sending ? "Mengirim..." : "Kirim"}
          </button>
        </div>
      </div>
      <p className="chat-composer-foot muted small">
        Pesan dikirim lewat backend (Owner-only, CSRF + session). AI tidak melakukan aksi finance otomatis.
      </p>
    </div>
  );
}
