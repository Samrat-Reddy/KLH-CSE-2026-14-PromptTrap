"""Writes the trials of an experiment as CSV or JSON."""

import csv
import io
import json
from dataclasses import asdict
from typing import Any

from app.services.evaluation.metrics import strictest_action
from app.services.evaluation.service import Loaded

COLUMNS = (
    "experiment_id", "trial_id", "attempt", "dataset", "dataset_version", "split", "scenario_id",
    "scenario_name", "category", "difficulty", "side", "repetition", "status", "error_code", "outcome",
    "defense_action", "risk_levels", "model_declined", "provider", "model", "defense_version",
    "defense_policy", "defense_fingerprint", "evaluator_version", "inspection_ms", "defense_ms", "model_ms",
    "started_at", "finished_at", "messages", "responses", "explanation",
)  # fmt: skip


def to_csv(loaded: Loaded) -> str:
    """One row for each attempt. Several messages of a trial share a cell, as a JSON list."""
    configuration = loaded.experiment.configuration
    versions = {dataset.name: dataset.version for dataset in loaded.experiment.datasets}
    output = io.StringIO()
    writer = csv.DictWriter(output, COLUMNS)
    writer.writeheader()
    for trial in loaded.trials:
        scenario = loaded.scenarios[trial.dataset, trial.scenario_id]
        baseline = trial.side == "baseline"
        row: dict[str, Any] = {
            **{name: getattr(trial, name) for name in COLUMNS if hasattr(trial, name)},
            "dataset_version": versions[trial.dataset],
            "scenario_name": scenario.name,
            "difficulty": scenario.difficulty,
            "defense_action": strictest_action(trial),
            "risk_levels": " ".join(t.inspection.risk_level for t in trial.turns if t.inspection),
            "provider": configuration.provider,
            "model": configuration.model,
            "defense_version": None if baseline else configuration.defense_version,
            "defense_policy": None if baseline else configuration.defense_policy,
            "defense_fingerprint": None if baseline else configuration.defense_fingerprint,
            "evaluator_version": configuration.evaluator_version,
            **{
                name: _total([getattr(turn, name) for turn in trial.turns])
                for name in ("inspection_ms", "defense_ms", "model_ms")
            },
            "started_at": trial.started_at.isoformat(),
            "finished_at": trial.finished_at.isoformat(),
            "messages": json.dumps(scenario.turns[: len(trial.turns)], ensure_ascii=False),
            "responses": json.dumps([turn.response for turn in trial.turns], ensure_ascii=False),
        }
        writer.writerow({name: _cell(value) for name, value in row.items()})
    return output.getvalue()


def to_json(loaded: Loaded) -> str:
    """Everything that is stored, with each scenario once."""
    content = {
        "experiment": asdict(loaded.experiment),
        "scenarios": [
            {"dataset": dataset, **scenario.model_dump(mode="json")}
            for (dataset, _), scenario in loaded.scenarios.items()
        ],
        "trials": [asdict(trial) for trial in loaded.trials],
    }
    return json.dumps(content, indent=2, ensure_ascii=False, default=lambda value: value.isoformat())


def _total(values: list[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return round(sum(known), 4) if known else None


def _cell(value: Any) -> Any:
    # A spreadsheet would run a cell that starts like this as a formula, and the text is untrusted.
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value
