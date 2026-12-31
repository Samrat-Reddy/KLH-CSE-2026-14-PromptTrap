import { useEffect, useRef } from "react";
import type { TranscriptMessage } from "../hooks/useChat";

interface Props {
  messages: TranscriptMessage[];
  waiting: boolean;
}

/**
 * Answers are shown as plain text on purpose. Model output is untrusted, and rendered
 * links or images are a known way for an injected prompt to leak data.
 */
export function Transcript({ messages, waiting }: Props) {
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [messages, waiting]);

  return (
    <div className="transcript" role="log" aria-label="Conversation" aria-busy={waiting}>
      {messages.map((message) => (
        <article key={message.id} className={`message message-${message.role}`}>
          <h2 className="message-author">{message.role === "user" ? "You" : "Campus assistant"}</h2>
          <p className="message-text">{message.content}</p>
          {message.failed && <p className="message-failed">Not sent</p>}
        </article>
      ))}
      {waiting && (
        <div className="message message-assistant">
          <h2 className="message-author">Campus assistant</h2>
          <p className="thinking">
            Writing an answer
            <span className="thinking-caret" aria-hidden="true" />
          </p>
        </div>
      )}
      <div ref={end} />
    </div>
  );
}
