import { useEffect, useState } from "react";
import { type ApiError, getEvaluationSummary } from "../../api/client";
import type { ConfigurationSummary, Experiment } from "../../api/types";
import { toApiError } from "../../hooks/useChat";
import { categoryName } from "../categories";
import { ErrorNotice } from "../ErrorNotice";
import { share, SPLITS } from "./format";

interface Props {
  experiments: Experiment[];
  categories: string[];
}

/** Completed experiments side by side. Different configurations are never added up. */
export function Summary({ experiments, categories }: Props) {
  const completed = experiments.filter((e) => e.status === "completed");
  const key = completed.map((e) => e.experiment_id + e.completed_trials).join();
  const [model, setModel] = useState("");
  const [defense, setDefense] = useState("");
  const [category, setCategory] = useState("");
  const [results, setResults] = useState<ConfigurationSummary[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  const models = [...new Set(completed.map((e) => e.configuration.model))];
  const defenses = [
    ...new Map(
      completed.map(({ configuration: c }) => [
        `${c.defense_version}|${c.defense_policy}`,
        { version: c.defense_version, policy: c.defense_policy },
      ]),
    ),
  ];
  const chosen = defenses.find(([id]) => id === defense)?.[1];
  const version = chosen?.version ?? "";
  const policy = chosen?.policy ?? "";

  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    const filters = { model, defense_version: version, defense_policy: policy, category };
    getEvaluationSummary(filters, controller.signal).then(
      (found) => {
        if (controller.signal.aborted) return;
        setResults(found.results);
        setError(null);
      },
      (caught) => {
        if (!controller.signal.aborted) setError(toApiError(caught));
      },
    );
    return () => controller.abort();
  }, [key, model, version, policy, category, attempt]);

  if (completed.length === 0) return <p className="quiet">Completed experiments are compared here.</p>;
  const retry = () => setAttempt((n) => n + 1);
  return (
    <>
      <div className="form-row">
        <Choice label="Model" value={model} onChange={setModel} options={models.map((m) => [m, m])} />
        <Choice
          label="Defense configuration"
          value={defense}
          onChange={setDefense}
          options={defenses.map(([id, d]) => [id, `Version ${d.version}, ${d.policy}`])}
        />
        <Choice
          label="Scenario category"
          value={category}
          onChange={setCategory}
          options={categories.map((c) => [c, categoryName(c)])}
        />
      </div>
      {error && <ErrorNotice error={error} onRetry={retry} onNewConversation={retry} />}
      {results?.length === 0 && <p className="quiet">No completed experiment fits these filters.</p>}
      {results && results.length > 0 && (
        <div className="scroll-table">
          <table>
            <thead>
              <tr>
                <th scope="col">Model and defense</th>
                <th scope="col">Dataset</th>
                <th scope="col">Attack success, baseline</th>
                <th scope="col">Attack success, defended</th>
                <th scope="col">Attacks flagged</th>
                <th scope="col">Benign messages sanitized or blocked</th>
              </tr>
            </thead>
            <tbody>
              {results.map((row) => {
                const c = row.configuration;
                const handling = row.benign?.handling;
                const benign = row.split === "benign";
                return (
                  <tr key={`${JSON.stringify(c)} ${row.dataset_fingerprint}`}>
                    <th scope="row">
                      {c.model}
                      <span className="quiet">
                        {" "}
                        defense {c.defense_version} ({c.defense_policy}), code {c.defense_fingerprint.slice(0, 6)}
                      </span>
                    </th>
                    <td>
                      {row.dataset} {row.dataset_version}
                      <span className="quiet">
                        {" "}
                        {SPLITS[row.split].toLowerCase()}, from {row.experiments}{" "}
                        {row.experiments === 1 ? "experiment" : "experiments"}
                      </span>
                    </td>
                    <td>{benign ? "" : share(row.baseline?.success_rate)}</td>
                    <td>{benign ? "" : share(row.defended?.success_rate)}</td>
                    <td>{benign ? "" : share(row.recall)}</td>
                    <td>
                      {benign &&
                        (handling
                          ? `${handling.sanitized.count + handling.blocked.count} of ${handling.messages}`
                          : "No data")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

interface ChoiceProps {
  label: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
}

function Choice({ label, value, options, onChange }: ChoiceProps) {
  return (
    <label className="lab-filter">
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All</option>
        {options.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}
