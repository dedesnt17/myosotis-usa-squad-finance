import type { AIMessage } from "../../../lib/api/ai";
import { formatTimeLabel } from "./types";
import { MarkdownContent } from "./MarkdownContent";

type Props = {
  message: AIMessage;
  agentName: string;
  agentTone: string;
};

export function MessageBubble({ message, agentName, agentTone }: Props) {
  const isUser = message.role === "user";
  return (
    <div className={`chat-row ${isUser ? "chat-row-user" : "chat-row-assistant"}`}>
      {!isUser && (
        <div className={`chat-avatar chat-avatar-${agentTone}`} aria-hidden="true">
          {agentName.slice(0, 1)}
        </div>
      )}
      <div className={`chat-bubble ${isUser ? "chat-bubble-user" : "chat-bubble-assistant"}`}>
        <div className="chat-bubble-meta">
          <span className="chat-bubble-author">{isUser ? "You" : agentName}</span>
          <span className="chat-bubble-time">{formatTimeLabel(message.created_at)}</span>
        </div>
        <div className="chat-bubble-content">
          {isUser ? message.content : <MarkdownContent content={message.content} />}
        </div>
      </div>
    </div>
  );
}
