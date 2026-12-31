/** The only module that talks to the network, and it only talks to the PromptTrap backend. */

import type { ChatResponse, ConversationResponse, StatusResponse } from "./types";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError("backend_unreachable", `The PromptTrap server at ${BASE_URL} cannot be reached.`);
  }
  const body: unknown = await response.json().catch(() => null);
  if (response.ok && body !== null) return body as T;

  const error = (body as { error?: { code?: string; message?: string } } | null)?.error;
  throw new ApiError(
    error?.code ?? "unexpected_response",
    error?.message ?? `The server sent an unexpected response (HTTP ${response.status}).`,
  );
}

export function sendMessage(
  message: string,
  conversationId: string | null,
  signal: AbortSignal,
): Promise<ChatResponse> {
  return request("/api/v1/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
    signal,
  });
}

export function getConversation(id: string, signal: AbortSignal): Promise<ConversationResponse> {
  return request(`/api/v1/conversations/${encodeURIComponent(id)}`, { signal });
}

export function getStatus(signal: AbortSignal): Promise<StatusResponse> {
  return request("/api/v1/status", { signal });
}
