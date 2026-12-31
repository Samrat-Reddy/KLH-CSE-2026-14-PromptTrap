import { useEffect, useRef } from "react";
import type { ApiError } from "../api/client";

interface Props {
  error: ApiError;
  onRetry: () => void;
  onNewConversation: () => void;
}

export function ErrorNotice({ error, onRetry, onNewConversation }: Props) {
  const conversationGone = error.code === "conversation_not_found";
  const notice = useRef<HTMLDivElement>(null);

  useEffect(() => {
    notice.current?.scrollIntoView?.({ block: "nearest" });
  }, [error]);

  return (
    <div ref={notice} className="error" role="alert">
      <p>{error.message}</p>
      <button type="button" onClick={conversationGone ? onNewConversation : onRetry}>
        {conversationGone ? "New conversation" : "Try again"}
      </button>
    </div>
  );
}
