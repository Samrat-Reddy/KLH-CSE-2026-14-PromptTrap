import { useState } from "react";
import { downloadUrls } from "../../api/client";
import type { Experiment } from "../../api/types";
import { useEvaluation } from "../../hooks/useEvaluation";
import { categoryName } from "../categories";
import { ErrorNotice } from "../ErrorNotice";
import { ExperimentForm } from "./ExperimentForm";
import { count } from "./format";
import { Results } from "./Results";
import { Summary } from "./Summary";
import { Trials } from "./Trials";

const STATUS: Record<Experiment["status"], string> = {
  created: "Not started",
  running: "Running",
  stopped: "Stopped",
  interrupted: "Interrupted",
  completed: "Completed",
};

export function EvaluationPage({ onFailure }: { onFailure: () => void }) {
  const evaluation = useEvaluation(onFailure);
  const { datasets, experiments, selected, metrics } = evaluation;
  const [category, setCategory] = useState("");
  const attackCategories = [...new Set(metrics?.attacks_by_category.map((g) => g.category ?? "") ?? [])];
  const allCategories = [...new Set(datasets?.flatMap((d) => d.scenarios.map((s) => s.category)) ?? [])];

  return (
    <main className="main">
      <div className="lab evaluation">
        <header className="lab-intro">
          <h1>Evaluation</h1>
          <p>
            Run whole datasets against the chatbot without and with its defense layer, several times, and measure
            what the defense stops, what it misses and what it costs legitimate users.
          </p>
        </header>

        {evaluation.loadError && (
          <ErrorNotice error={evaluation.loadError} onRetry={evaluation.load} onNewConversation={evaluation.load} />
        )}
        {!datasets && !evaluation.loadError && <p className="loading">Loading the datasets</p>}

        {datasets && (
          <section className="lab-history" aria-label="New experiment">
            <h2>New experiment</h2>
            <ExperimentForm
              datasets={datasets}
              disabled={evaluation.busy}
              running={evaluation.running}
              onStart={(plan) => void evaluation.create(plan)}
            />
          </section>
        )}
        {evaluation.actionError && (
          <ErrorNotice
            error={evaluation.actionError.error}
            onRetry={evaluation.actionError.retry}
            onNewConversation={evaluation.actionError.retry}
          />
        )}

        {experiments && (
          <section className="lab-history" aria-label="Experiments">
            <h2>Experiments</h2>
            {experiments.length === 0 ? (
              <p className="quiet">No experiment has been run yet.</p>
            ) : (
              <ul className="attack-list experiment-list">
                {experiments.map((experiment) => (
                  <li key={experiment.experiment_id}>
                    <button
                      type="button"
                      className="history-row"
                      aria-pressed={experiment.experiment_id === selected?.experiment_id}
                      onClick={() => {
                        setCategory("");
                        evaluation.select(experiment.experiment_id);
                      }}
                    >
                      <span>{experiment.name}</span>
                      <span>{STATUS[experiment.status]}</span>
                      <span>
                        {experiment.completed_trials} of {experiment.planned_trials}
                      </span>
                      <span className="quiet">
                        {experiment.configuration.model}, {new Date(experiment.created_at).toLocaleString()}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {selected && (
          <section className="lab-history" aria-label="Selected experiment">
            <h2>{selected.name}</h2>
            <ExperimentStatus
              experiment={selected}
              busy={evaluation.busy}
              otherRunning={evaluation.running && selected.status !== "running"}
              onStart={() => void evaluation.start(selected.experiment_id)}
              onStop={() => void evaluation.stop(selected.experiment_id)}
            />
            {evaluation.resultsError && (
              <ErrorNotice
                error={evaluation.resultsError}
                onRetry={evaluation.reloadResults}
                onNewConversation={evaluation.reloadResults}
              />
            )}
            {selected.completed_trials + selected.failed_trials === 0 && (
              <p className="quiet">There are no results yet.</p>
            )}
            {metrics && (
              <>
                {attackCategories.length > 1 && (
                  <label className="lab-filter category-filter">
                    Attack category
                    <select value={category} onChange={(event) => setCategory(event.target.value)}>
                      <option value="">All categories</option>
                      {attackCategories.map((name) => (
                        <option key={name} value={name}>
                          {categoryName(name)}
                        </option>
                      ))}
                    </select>
                    {category && "Filters the attacks, the repeated trials and the single trials below."}
                  </label>
                )}
                <Results metrics={metrics} category={category} />
                <Trials key={selected.experiment_id} experiment={selected} category={category} />
              </>
            )}
          </section>
        )}

        {experiments && experiments.length > 0 && (
          <section className="lab-history" aria-label="Results by configuration">
            <h2>Results by model and defense configuration</h2>
            <Summary experiments={experiments} categories={allCategories} />
          </section>
        )}
      </div>
    </main>
  );
}

interface StatusProps {
  experiment: Experiment;
  busy: boolean;
  otherRunning: boolean;
  onStart: () => void;
  onStop: () => void;
}

function ExperimentStatus({ experiment: e, busy, otherRunning, onStart, onStop }: StatusProps) {
  const c = e.configuration;
  const done = e.completed_trials + e.failed_trials;
  const files = downloadUrls(e.experiment_id);
  const startLabel = { created: "Start", completed: "Repeat failed trials" }[e.status as string] ?? "Resume";
  const canStart = e.status !== "running" && (e.status !== "completed" || e.failed_trials > 0);
  return (
    <>
      <p className="quiet">
        {c.model} ({c.provider}), defense {c.defense_version} ({c.defense_policy}), {e.sides.join(" and ")},{" "}
        {count(e.repetitions, "repetition")}, {e.datasets.map((d) => `${d.name} ${d.version}`).join(", ")}
      </p>
      <div aria-live="polite">
        <p>
          <strong>{STATUS[e.status]}</strong>. {e.completed_trials} of {e.planned_trials} trials completed,{" "}
          {e.failed_trials} failed, {e.skipped_trials} {e.status === "running" ? "to go" : "not run"}.
        </p>
        {e.stop_reason && <p>{e.stop_reason}</p>}
      </div>
      <progress max={e.planned_trials} value={done} aria-label="Progress" />
      {e.status !== "completed" && done > 0 && (
        <p className="quiet">The results below are incomplete, and they will change.</p>
      )}
      <div className="run-controls">
        {e.status === "running" && (
          <button type="button" className="new-conversation" disabled={busy} onClick={onStop}>
            Stop after this trial
          </button>
        )}
        {canStart && (
          <button type="button" className="run-attack" disabled={busy || otherRunning} onClick={onStart}>
            {startLabel}
          </button>
        )}
        {e.status === "completed" && (
          <p>
            <a href={files.report}>Report</a>, <a href={files.csv}>trials as CSV</a>,{" "}
            <a href={files.json}>everything as JSON</a>
          </p>
        )}
      </div>
    </>
  );
}
