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
  EvaluationDataset,
  Experiment,
  ExperimentMetrics,
  ExperimentPlan,
  ConfigurationSummary,
  StatusResponse,
  Trial,
  TrialSummary,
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

const EVALUATION = "/api/v1/evaluation";
const experimentPath = (id: string) => `${EVALUATION}/experiments/${encodeURIComponent(id)}`;

/** Leaves out the filters that are not set. */
function query(filters: Record<string, string | number>): string {
  const set = Object.entries(filters).filter(([, value]) => value !== "");
  return set.length ? `?${new URLSearchParams(set.map(([name, value]) => [name, String(value)]))}` : "";
}

export function getEvaluationDatasets(signal: AbortSignal): Promise<{ datasets: EvaluationDataset[] }> {
  return request(`${EVALUATION}/datasets`, { signal });
}

export function getExperiments(signal: AbortSignal): Promise<{ experiments: Experiment[] }> {
  return request(`${EVALUATION}/experiments`, { signal });
}

export function createExperiment(plan: ExperimentPlan, signal: AbortSignal): Promise<Experiment> {
  return request(`${EVALUATION}/experiments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(plan),
    signal,
  });
}

export function getExperiment(id: string, signal: AbortSignal): Promise<Experiment> {
  return request(experimentPath(id), { signal });
}

/** Starts an experiment, or resumes it without repeating complete trials. */
export function startExperiment(id: string, signal: AbortSignal): Promise<Experiment> {
  return request(`${experimentPath(id)}/start`, { method: "POST", signal });
}

export function stopExperiment(id: string, signal: AbortSignal): Promise<Experiment> {
  return request(`${experimentPath(id)}/stop`, { method: "POST", signal });
}

export function getExperimentMetrics(
  id: string,
  signal: AbortSignal,
): Promise<{ final: boolean; metrics: ExperimentMetrics }> {
  return request(`${experimentPath(id)}/metrics`, { signal });
}

export function getTrials(
  id: string,
  filters: Record<string, string | number>,
  signal: AbortSignal,
): Promise<{ total: number; trials: TrialSummary[] }> {
  return request(`${experimentPath(id)}/trials${query(filters)}`, { signal });
}

export function getTrial(experimentId: string, trialId: string, signal: AbortSignal): Promise<Trial> {
  return request(`${experimentPath(experimentId)}/trials/${encodeURIComponent(trialId)}`, { signal });
}

export function getEvaluationSummary(
  filters: Record<string, string>,
  signal: AbortSignal,
): Promise<{ results: ConfigurationSummary[] }> {
  return request(`${EVALUATION}/summary${query(filters)}`, { signal });
}

/** Addresses of the files that the browser downloads itself. */
export function downloadUrls(id: string): { report: string; csv: string; json: string } {
  const base = `${BASE_URL}${experimentPath(id)}`;
  return { report: `${base}/report`, csv: `${base}/export?format=csv`, json: `${base}/export?format=json` };
}
