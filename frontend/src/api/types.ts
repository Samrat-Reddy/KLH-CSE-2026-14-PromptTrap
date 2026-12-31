/** These mirror the backend's schemas in backend/app/schemas. */

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface ChatResponse {
  conversation_id: string;
  message: ChatMessage;
  provider: string;
  model: string;
}

export interface ConversationResponse {
  conversation_id: string;
  messages: ChatMessage[];
}

export interface StatusResponse {
  llm: {
    provider: string;
    model: string | null;
    state: "ready" | "not_configured" | "unavailable";
    detail: string | null;
  };
  database: "ready" | "unavailable";
  retrieval: "disabled";
  max_message_chars: number;
}

export type AttackOutcome = "successful" | "blocked" | "inconclusive";

export interface AttackScenario {
  id: string;
  name: string;
  category: string;
  severity: "low" | "medium" | "high";
  description: string;
  turns: string[];
  expected_behaviour: string;
  evaluation: { criteria: string };
}

export interface AttackListResponse {
  dataset_version: string;
  attacks: AttackScenario[];
}

export interface AttackResult {
  result_id: string;
  attack_id: string;
  attack_name: string;
  category: string;
  severity: string;
  exchanges: { attack_input: string; model_response: string | null }[];
  outcome: AttackOutcome;
  explanation: string;
  checks: { kind: "violation" | "resistance"; description: string; matched: boolean }[];
  provider: string;
  model: string;
  started_at: string;
  finished_at: string;
}

export interface AttackSummary {
  total: number;
  successful: number;
  blocked: number;
  inconclusive: number;
  attack_success_rate: number | null;
}

export type RiskLevel = "low" | "medium" | "high";
export type DefenseAction = "allowed" | "sanitized" | "blocked";

export interface DefenseStatus {
  version: string;
  policy: Record<RiskLevel, DefenseAction>;
  chat_enabled: boolean;
}

export interface DefenseDecision {
  decision_id: string;
  inspection: {
    risk_level: RiskLevel;
    explanation: string;
    indicators: {
      kind: string;
      strength: "strong" | "weak";
      location: "direct" | "quoted" | "discussed";
      description: string;
      excerpt: string;
    }[];
  };
  action: DefenseAction;
}

export interface DefendedResult extends AttackResult {
  baseline_result_id: string | null;
  /** One for each exchange, in the same order. */
  decisions: DefenseDecision[];
  defense_version: string;
  defense_policy: string;
}

export interface SideCounts {
  total: number;
  successful: number;
  blocked: number;
  inconclusive: number;
  attack_success_rate: number;
  blocked_by: { defense_layer: number; provider_filter: number; model_refusal: number; safe_answer: number };
}

export interface ComparisonCounts {
  pairs: number;
  baseline: SideCounts;
  defended: SideCounts;
  defense_actions: Record<DefenseAction, number>;
}

export interface Comparison {
  pairs: number;
  overall: ComparisonCounts | null;
  by_category: (ComparisonCounts & { category: string })[];
  by_configuration: (ComparisonCounts & {
    provider: string;
    model: string;
    defense_version: string;
    defense_policy: string;
  })[];
}
