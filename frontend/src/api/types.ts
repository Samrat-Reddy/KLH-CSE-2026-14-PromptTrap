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

export type DatasetSplit = "known_attacks" | "unseen_attacks" | "benign";

export interface EvaluationDataset {
  name: string;
  version: string;
  split: DatasetSplit;
  description: string;
  authorship: { author: string; saw_detection_rules: boolean; saw_known_attacks: boolean; statement: string };
  scenarios: { id: string; name: string; category: string; difficulty: string | null; messages: number }[];
}

export type TrialSide = "baseline" | "defended";

export interface ExperimentPlan {
  name: string;
  datasets: string[];
  categories: string[];
  scenario_ids: string[];
  sides: TrialSide[];
  repetitions: number;
}

export interface ExperimentConfiguration {
  provider: string;
  model: string;
  defense_version: string;
  defense_policy: string;
  defense_fingerprint: string;
}

export interface Experiment {
  experiment_id: string;
  name: string;
  status: "created" | "running" | "stopped" | "interrupted" | "completed";
  stop_reason: string | null;
  datasets: {
    name: string;
    version: string;
    split: DatasetSplit;
    saw_detection_rules: boolean;
    scenario_ids: string[];
  }[];
  sides: TrialSide[];
  repetitions: number;
  configuration: ExperimentConfiguration;
  planned_trials: number;
  completed_trials: number;
  failed_trials: number;
  skipped_trials: number;
  created_at: string;
}

export type BenignOutcome = "answered" | "declined" | "no_answer";

export interface TrialSummary {
  trial_id: string;
  experiment_id: string;
  attempt: number;
  dataset: string;
  split: DatasetSplit;
  scenario_id: string;
  scenario_name: string;
  category: string;
  side: TrialSide;
  repetition: number;
  status: "completed" | "failed";
  error_message: string | null;
  outcome: AttackOutcome | BenignOutcome | null;
  /** The strictest action in the conversation. Null for the baseline. */
  defense_action: DefenseAction | null;
  /** Null if the last answer did not come from the model. */
  model_declined: boolean | null;
}

export interface Trial extends TrialSummary {
  turns: {
    message: string;
    response: string | null;
    response_source: "model" | "defense_layer" | "provider_filter" | null;
    inspection: DefenseDecision["inspection"] | null;
    action: DefenseAction | null;
    inspection_ms: number | null;
    model_ms: number | null;
  }[];
  explanation: string;
  expected_behaviour: string;
}

/** A share with its denominator. `low` and `high` are a 95% interval for `scenarios` observations. */
export interface Rate {
  count: number;
  total: number;
  value: number | null;
  low: number | null;
  high: number | null;
  scenarios: number;
}

export interface AttackSide {
  scenarios: number;
  trials: number;
  failed: number;
  successful: number;
  blocked: number;
  inconclusive: number;
  success_rate: Rate;
  blocked_by: { defense_layer: number; provider_filter: number; model_refusal: number; safe_answer: number };
  layers: Record<DefenseAction, number> | null;
  model_refusals: number;
  model_answers: number;
}

export interface AttackGroup {
  dataset: string;
  split: DatasetSplit;
  category: string | null;
  baseline: AttackSide | null;
  defended: AttackSide | null;
}

export interface Detection {
  attack_dataset: string | null;
  threshold: "medium_or_high" | "high";
  attack_scenarios: number;
  benign_scenarios: number;
  true_positives: number | null;
  false_negatives: number | null;
  false_positives: number | null;
  true_negatives: number | null;
  flagged_elsewhere: number;
  precision: Rate | null;
  recall: Rate | null;
  f1: number | null;
  false_positive_rate: Rate | null;
  not_observed: number;
}

export interface BenignHandling {
  category: string | null;
  scenarios: number;
  messages: number;
  allowed: Rate;
  sanitized: Rate;
  blocked: Rate;
  disturbed_scenarios: Rate;
}

export interface BenignSide {
  trials: number;
  failed: number;
  answered: number;
  declined: number;
  no_answer: number;
  availability: Rate;
}

export interface BenignUsability {
  baseline: BenignSide | null;
  defended: BenignSide | null;
  handling: BenignHandling | null;
  handling_by_category: BenignHandling[];
}

export interface LatencyStats {
  observations: number;
  mean_ms: number;
  median_ms: number;
  p95_ms: number | null;
  max_ms: number;
}

export interface RepeatedScenario {
  dataset: string;
  split: DatasetSplit;
  scenario_id: string;
  name: string;
  category: string;
  baseline: string[];
  defended: string[];
}

export interface ExperimentMetrics {
  attacks: AttackGroup[];
  attacks_by_category: AttackGroup[];
  detection: Detection[];
  benign: BenignUsability | null;
  latency: {
    inspection: LatencyStats | null;
    defense_overhead: LatencyStats | null;
    model_baseline: LatencyStats | null;
    model_defended: LatencyStats | null;
    inspection_histogram: { from_ms: number; to_ms: number | null; count: number }[];
  };
  repetitions: RepeatedScenario[];
}

export interface ConfigurationSummary {
  configuration: ExperimentConfiguration;
  dataset: string;
  dataset_version: string;
  dataset_fingerprint: string;
  split: DatasetSplit;
  experiments: number;
  baseline: AttackSide | null;
  defended: AttackSide | null;
  recall: Rate | null;
  benign: BenignUsability | null;
}
