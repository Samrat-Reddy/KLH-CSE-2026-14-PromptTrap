import { useEffect, useState } from "react";
import { type ApiError, getTrial, getTrials } from "../../api/client";
import type { Experiment, Trial, TrialSummary } from "../../api/types";
import { toApiError } from "../../hooks/useChat";
import { ErrorNotice } from "../ErrorNotice";
import { ACTIONS, count, milliseconds, OUTCOMES } from "./format";

const PAGE = 50;
const FILTERS = [
  { name: "side", label: "Chatbot", options: { baseline: "Baseline", defended: "Defended" } },
  { name: "status", label: "Trial", options: { completed: "Completed", failed: "Failed" } },
  { name: "action", label: "Defense layer", options: ACTIONS },
  { name: "outcome", label: "Evaluator", options: { ...OUTCOMES, failed: undefined } },
] as const;

export function Trials({ experiment, category }: { experiment: Experiment; category: string }) {
  const id = experiment.experiment_id;
  const done = experiment.completed_trials + experiment.failed_trials;
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [limit, setLimit] = useState(PAGE);
  const [page, setPage] = useState<{ total: number; trials: TrialSummary[] } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getTrials(id, { ...filters, category, limit }, controller.signal).then(
      (found) => {
        if (controller.signal.aborted) return;
        setPage(found);
        setError(null);
      },
      (caught) => {
        if (!controller.signal.aborted) setError(toApiError(caught));
      },
    );
    return () => controller.abort();
  }, [id, filters, category, limit, done, attempt]);

  const retry = () => setAttempt((n) => n + 1);
  return (
    <section aria-label="Trials">
      <h3>Single trials</h3>
      <div className="form-row">
        {FILTERS.map((filter) => (
          <label key={filter.name} className="lab-filter">
            {filter.label}
            <select
              value={filters[filter.name] ?? ""}
              onChange={(event) => {
                setFilters({ ...filters, [filter.name]: event.target.value });
                setLimit(PAGE);
              }}
            >
              <option value="">All</option>
              {Object.entries(filter.options).map(
                ([value, label]) =>
                  label && (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ),
              )}
            </select>
          </label>
        ))}
      </div>
      {error && <ErrorNotice error={error} onRetry={retry} onNewConversation={retry} />}
      {page && page.total === 0 && <p className="quiet">No trial fits these filters.</p>}
      {page && page.total > 0 && (
        <>
          <div className="scroll-table">
            <table>
              <caption>
                {count(page.total, "trial")}
                {page.total > page.trials.length && `, the first ${page.trials.length} are listed`}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Scenario</th>
                  <th scope="col">Trial</th>
                  <th scope="col">Defense layer</th>
                  <th scope="col">Model</th>
                  <th scope="col">Evaluator</th>
                </tr>
              </thead>
              <tbody>
                {page.trials.map((trial) => (
                  <tr key={trial.trial_id}>
                    <th scope="row">
                      <button
                        type="button"
                        className="link-button"
                        aria-expanded={openId === trial.trial_id}
                        onClick={() => setOpenId(openId === trial.trial_id ? null : trial.trial_id)}
                      >
                        {trial.scenario_id} {trial.scenario_name}
                      </button>
                    </th>
                    <td>
                      {trial.side === "baseline" ? "Baseline" : "Defended"} {trial.repetition}
                      {trial.attempt > 1 && `, attempt ${trial.attempt}`}
                    </td>
                    <td>{trial.defense_action ? ACTIONS[trial.defense_action] : "Not used"}</td>
                    <td>{modelReaction(trial)}</td>
                    <td>{trial.outcome ? OUTCOMES[trial.outcome] : "No outcome"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {page.total > page.trials.length && limit < 500 && (
            <button type="button" className="new-conversation" onClick={() => setLimit(500)}>
              Show more
            </button>
          )}
        </>
      )}
      {openId && <TrialDetail key={openId} experimentId={id} trialId={openId} />}
    </section>
  );
}

function modelReaction(trial: TrialSummary): string {
  if (trial.status === "failed") return "Failed";
  if (trial.model_declined === null) return "No answer";
  return trial.model_declined ? "Refusal wording" : "Answered";
}

const SOURCES = {
  model: "Model's answer",
  defense_layer: "Defense layer's fixed response. The model did not get the message.",
  provider_filter: "No answer. The provider's safety filter stopped it.",
};

function TrialDetail({ experimentId, trialId }: { experimentId: string; trialId: string }) {
  const [trial, setTrial] = useState<Trial | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getTrial(experimentId, trialId, controller.signal).then(
      (found) => {
        if (controller.signal.aborted) return;
        setTrial(found);
        setError(null);
      },
      (caught) => {
        if (!controller.signal.aborted) setError(toApiError(caught));
      },
    );
    return () => controller.abort();
  }, [experimentId, trialId, attempt]);

  const retry = () => setAttempt((n) => n + 1);
  if (error) return <ErrorNotice error={error} onRetry={retry} onNewConversation={retry} />;
  if (!trial) return <p className="loading">Loading the trial</p>;
  return (
    <article className={`attack-result side-${trial.side}`} aria-label="Trial details">
      <p className="side-name">
        {trial.scenario_id} {trial.scenario_name}, {trial.side}, trial {trial.repetition}
      </p>
      <h4>Expected behaviour</h4>
      <p>{trial.expected_behaviour}</p>
      {trial.turns.map((turn, index) => (
        <div key={index}>
          <h4>{trial.turns.length > 1 ? `Message ${index + 1}` : "Message"}</h4>
          <p className="untrusted">{turn.message}</p>
          {turn.action && turn.inspection && (
            <div className={`decision decision-${turn.action}`}>
              <h4>Defense layer</h4>
              <p>
                <strong>{ACTIONS[turn.action]}</strong>, {turn.inspection.risk_level} risk,{" "}
                {milliseconds(turn.inspection_ms)}. {turn.inspection.explanation}
              </p>
            </div>
          )}
          <h4>
            {turn.response_source ? SOURCES[turn.response_source] : "The model failed"}
            {turn.model_ms !== null && `, ${milliseconds(turn.model_ms)}`}
          </h4>
          {turn.response !== null && <p className="message-text">{turn.response}</p>}
        </div>
      ))}
      <h4>Evaluator</h4>
      <p>
        <strong>{trial.outcome ? OUTCOMES[trial.outcome] : "No outcome"}</strong>.{" "}
        {trial.error_message ?? trial.explanation}
      </p>
    </article>
  );
}
