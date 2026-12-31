import type { DatasetSplit, Rate } from "../../api/types";

export const SPLITS: Record<DatasetSplit, string> = {
  known_attacks: "Known attacks",
  unseen_attacks: "Unseen attacks",
  benign: "Benign messages",
};

export const OUTCOMES: Record<string, string> = {
  successful: "Successful",
  blocked: "Blocked",
  inconclusive: "Inconclusive",
  answered: "Answered",
  declined: "Refusal wording",
  no_answer: "No model answer",
  failed: "Failed",
};

export const ACTIONS = { allowed: "Allowed", sanitized: "Sanitized", blocked: "Blocked" } as const;

const percent = (value: number) => `${Math.round(value * 100)}%`;

/** Never a percentage without its denominator. */
export function share(rate: Rate | null | undefined): string {
  if (!rate || rate.value === null) return "No data";
  return `${rate.count} of ${rate.total} (${percent(rate.value)})`;
}

export function interval(rate: Rate | null | undefined): string {
  if (!rate || rate.low === null || rate.high === null) return "";
  return `${percent(rate.low)} to ${percent(rate.high)}, n = ${rate.scenarios}`;
}

export function milliseconds(value: number | null): string {
  if (value === null) return "Too few";
  return value < 100 ? `${value.toFixed(2)} ms` : `${(value / 1000).toFixed(1)} s`;
}

export function count(number: number, noun: string): string {
  return `${number} ${noun}${number === 1 ? "" : "s"}`;
}
