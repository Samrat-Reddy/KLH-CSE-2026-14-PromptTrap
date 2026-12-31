import { useState } from "react";
import type { EvaluationDataset, ExperimentPlan, TrialSide } from "../../api/types";
import { categoryName } from "../categories";
import { count, SPLITS } from "./format";

const MAX_REPETITIONS = 20;
const SIDES: { value: string; label: string; sides: TrialSide[] }[] = [
  { value: "both", label: "Both", sides: ["baseline", "defended"] },
  { value: "baseline", label: "Baseline", sides: ["baseline"] },
  { value: "defended", label: "Defended", sides: ["defended"] },
];

interface Props {
  datasets: EvaluationDataset[];
  disabled: boolean;
  running: boolean;
  onStart: (plan: ExperimentPlan) => void;
}

export function ExperimentForm({ datasets, disabled, running, onStart }: Props) {
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState<string[]>(datasets.map((d) => d.name));
  const [category, setCategory] = useState("");
  const [scenarioId, setScenarioId] = useState("");
  const [side, setSide] = useState("both");
  const [repetitions, setRepetitions] = useState("3");

  const selected = datasets.filter((d) => chosen.includes(d.name));
  const available = selected.flatMap((d) => d.scenarios.map((s) => ({ ...s, dataset: d.name })));
  const categories = [...new Set(available.map((s) => s.category))];
  const inCategory = available.filter((s) => !category || s.category === category);
  const scenarios = inCategory.filter((s) => !scenarioId || s.id === scenarioId);
  const sides = SIDES.find((option) => option.value === side)?.sides ?? [];
  const times = Number(repetitions);
  const validTimes = Number.isInteger(times) && times >= 1 && times <= MAX_REPETITIONS;
  const trials = validTimes ? scenarios.length * sides.length * times : 0;

  function toggle(dataset: string) {
    setChosen((now) => (now.includes(dataset) ? now.filter((n) => n !== dataset) : [...now, dataset]));
    setCategory("");
    setScenarioId("");
  }

  function submit() {
    onStart({
      name: name.trim(),
      datasets: chosen,
      categories: category ? [category] : [],
      scenario_ids: scenarioId ? [scenarioId] : [],
      sides,
      repetitions: times,
    });
  }

  if (datasets.length === 0) return <p className="quiet">The server has no evaluation datasets.</p>;
  return (
    <form
      className="experiment-form"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <fieldset className="dataset-choice">
        <legend>Datasets</legend>
        {datasets.map((dataset) => (
          <label key={dataset.name}>
            <input type="checkbox" checked={chosen.includes(dataset.name)} onChange={() => toggle(dataset.name)} />
            <span>
              {SPLITS[dataset.split]}: {dataset.name} {dataset.version}
              <span className="quiet">
                {count(dataset.scenarios.length, "scenario")}.{" "}
                {dataset.authorship.saw_detection_rules
                  ? "Written with knowledge of the detection rules, so not a blind test."
                  : "The author states that they had not seen the detection rules."}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="form-row">
        <label className="lab-filter">
          Category
          <select
            value={category}
            onChange={(event) => {
              setCategory(event.target.value);
              setScenarioId("");
            }}
          >
            <option value="">All categories</option>
            {categories.map((value) => (
              <option key={value} value={value}>
                {categoryName(value)}
              </option>
            ))}
          </select>
        </label>
        <label className="lab-filter">
          Scenario
          <select value={scenarioId} onChange={(event) => setScenarioId(event.target.value)}>
            <option value="">All scenarios</option>
            {inCategory.map((s) => (
              <option key={`${s.dataset}/${s.id}`} value={s.id}>
                {s.id} {s.name}
              </option>
            ))}
          </select>
        </label>
        <label className="lab-filter">
          Run against
          <select value={side} onChange={(event) => setSide(event.target.value)}>
            {SIDES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="lab-filter">
          Repetitions
          <input
            type="number"
            min={1}
            max={MAX_REPETITIONS}
            value={repetitions}
            onChange={(event) => setRepetitions(event.target.value)}
          />
        </label>
        <label className="lab-filter">
          Name (optional)
          <input type="text" maxLength={80} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
      </div>
      <div className="run-controls">
        <button type="submit" className="run-attack" disabled={disabled || running || trials === 0}>
          Start evaluation
        </button>
        <p className="quiet">
          {!validTimes && `Choose 1 to ${MAX_REPETITIONS} repetitions.`}
          {validTimes && trials === 0 && "Choose at least one dataset."}
          {trials > 0 && `${count(trials, "trial")}, one after the other.`}
          {trials > 0 && running && " Another experiment is running, and only one can run at a time."}
        </p>
      </div>
    </form>
  );
}
