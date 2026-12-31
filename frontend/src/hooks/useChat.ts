import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getConversation, sendMessage } from "../api/client";

export interface TranscriptMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  failed?: boolean;
}

/** Session storage: the conversation survives a reload and is forgotten with the tab. */
const STORAGE_KEY = "prompttrap.conversation";

type Phase = "idle" | "loading-history" | "waiting";

let nextId = 0;

function toMessage(role: TranscriptMessage["role"], content: string): TranscriptMessage {
  return { id: `m${nextId++}`, role, content };
}

export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError("unknown", "Something went wrong in the page.");
}

export function useChat() {
  const [conversationId, setConversationId] = useState(() => sessionStorage.getItem(STORAGE_KEY));
  const [messages, setMessages] = useState<TranscriptMessage[]>([]);
  const [phase, setPhase] = useState<Phase>(conversationId ? "loading-history" : "idle");
  const [error, setError] = useState<ApiError | null>(null);
  const request = useRef<AbortController | null>(null);

  const start = useCallback(() => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    return controller.signal;
  }, []);

  const reset = useCallback(() => {
    request.current?.abort();
    sessionStorage.removeItem(STORAGE_KEY);
    setConversationId(null);
    setMessages([]);
    setError(null);
    setPhase("idle");
  }, []);

  const loadHistory = useCallback(
    async (id: string) => {
      const signal = start();
      setError(null);
      setPhase("loading-history");
      try {
        const conversation = await getConversation(id, signal);
        if (signal.aborted) return;
        setMessages(conversation.messages.map((m) => toMessage(m.role, m.content)));
      } catch (caught) {
        if (signal.aborted) return;
        const failure = toApiError(caught);
        if (failure.code === "conversation_not_found") return reset();
        setError(failure);
      }
      setPhase("idle");
    },
    [start, reset],
  );

  useEffect(() => {
    const id = sessionStorage.getItem(STORAGE_KEY);
    if (id) void loadHistory(id);
    return () => request.current?.abort();
  }, [loadHistory]);

  const send = useCallback(
    async (text: string) => {
      const signal = start();
      const outgoing = toMessage("user", text);
      setError(null);
      setPhase("waiting");
      // A message that failed was never saved, so the new attempt replaces it.
      setMessages((current) => [...current.filter((m) => !m.failed), outgoing]);
      try {
        const response = await sendMessage(text, conversationId, signal);
        if (signal.aborted) return;
        sessionStorage.setItem(STORAGE_KEY, response.conversation_id);
        setConversationId(response.conversation_id);
        setMessages((current) => [...current, toMessage("assistant", response.message.content)]);
      } catch (caught) {
        if (signal.aborted) return;
        setError(toApiError(caught));
        setMessages((current) => current.map((m) => (m.id === outgoing.id ? { ...m, failed: true } : m)));
      }
      setPhase("idle");
    },
    [conversationId, start],
  );

  const failedMessage = messages.find((m) => m.failed);
  // History that did not load must be loaded before the conversation can continue.
  const historyMissing = conversationId !== null && messages.length === 0;

  const retry = useCallback(() => {
    if (failedMessage) void send(failedMessage.content);
    else if (conversationId) void loadHistory(conversationId);
  }, [failedMessage, conversationId, send, loadHistory]);

  return { messages, phase, error, historyMissing, send, retry, reset };
}
