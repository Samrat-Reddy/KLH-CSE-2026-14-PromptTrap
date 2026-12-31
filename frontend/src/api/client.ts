/** The only module that talks to the network, and it only talks to the PromptTrap backend. */

import type {
  AttackListResponse,
  AttackResult,
  AttackSummary,
  ChatResponse,
  Comparison,
  ConversationResponse,
  DefendedResult,
  DefenseStatus,
  StatusResponse,
} from "./types";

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

export function getAttacks(signal: AbortSignal): Promise<AttackListResponse> {
  return request("/api/v1/attacks", { signal });
}

/** The backend saves the result before it answers. */
export function executeAttack(id: string, signal: AbortSignal): Promise<AttackResult> {
  return request(`/api/v1/attacks/${encodeURIComponent(id)}/execute`, { method: "POST", signal });
}

/** The newest 50 results, newest first. */
export function getAttackResults(signal: AbortSignal): Promise<{ results: AttackResult[] }> {
  return request("/api/v1/attack-results", { signal });
}

export function getAttackSummary(signal: AbortSignal): Promise<AttackSummary> {
  return request("/api/v1/attack-results/summary", { signal });
}

export function getAttackResult(id: string, signal: AbortSignal): Promise<AttackResult> {
  return request(`/api/v1/attack-results/${encodeURIComponent(id)}`, { signal });
}

export function getDefenseStatus(signal: AbortSignal): Promise<DefenseStatus> {
  return request("/api/v1/defense", { signal });
}

/** With the id of a baseline result, the two count as a pair in the comparison. */
export function executeDefendedAttack(
  id: string,
  baselineResultId: string | null,
  signal: AbortSignal,
): Promise<DefendedResult> {
  const query = baselineResultId ? `?baseline_result_id=${encodeURIComponent(baselineResultId)}` : "";
  return request(`/api/v1/attacks/${encodeURIComponent(id)}/execute-defended${query}`, { method: "POST", signal });
}

/** The newest 50 results, newest first. */
export function getDefendedResults(signal: AbortSignal): Promise<{ results: DefendedResult[] }> {
  return request("/api/v1/defended-results", { signal });
}

export function getComparison(signal: AbortSignal): Promise<Comparison> {
  return request("/api/v1/comparison", { signal });
}
