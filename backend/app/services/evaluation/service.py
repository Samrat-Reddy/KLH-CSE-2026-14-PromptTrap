"""Creates experiments, runs them one trial at a time, and reads the results back."""

import asyncio
import contextlib
import hashlib
import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.core.errors import (
    AppError,
    ConfigurationChangedError,
    DatabaseUnavailableError,
    DatasetNotFoundError,
    EmptySelectionError,
    ExperimentFinishedError,
    ExperimentNotCompletedError,
    ExperimentNotFoundError,
    ExperimentNotRunningError,
    ExperimentRunningError,
    LLMAuthenticationError,
    LLMModelNotFoundError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMUnavailableError,
    MessageTooLongError,
    TrialNotFoundError,
)
from app.db.models import (
    DatasetReference,
    EvaluationTrial,
    Experiment,
    ExperimentConfiguration,
    TrialSide,
)
from app.db.repository import EvaluationRepository
from app.schemas.evaluation import ConfigurationSummary, ExperimentMetrics
from app.schemas.evaluation_datasets import EvaluationDataset, Scenario
from app.services import defense
from app.services.defense import DEFENSE_VERSION, DefensePolicy
from app.services.evaluation import metrics
from app.services.evaluation.datasets import fingerprint, parse_dataset
from app.services.evaluation.runner import ChatLimits, PlannedTrial, TrialRunner
from app.services.llm import LLMProvider
from app.services.redteam import evaluator
from app.services.redteam.comparison import DEFENDED_FINGERPRINT
from app.services.redteam.service import INSTRUCTION_FINGERPRINT

logger = logging.getLogger(__name__)

SIDES: tuple[TrialSide, ...] = ("baseline", "defended")
# These will also fail for the next trial. A timeout or an empty answer may not.
PERSISTENT_ERRORS = {
    error.code
    for error in (
        LLMAuthenticationError,
        LLMModelNotFoundError,
        LLMNotConfiguredError,
        LLMRateLimitedError,
        LLMUnavailableError,
    )
}
STOP_AFTER_FAILURES = 3
MAX_EXPERIMENTS = 1000


@dataclass(frozen=True, slots=True)
class Loaded:
    """An experiment with everything needed to read its results."""

    experiment: Experiment
    trials: list[EvaluationTrial]
    scenarios: dict[tuple[str, str], Scenario]


class EvaluationService:
    def __init__(
        self,
        datasets: dict[str, EvaluationDataset],
        provider: LLMProvider,
        policy: DefensePolicy,
        limits: ChatLimits,
        store: EvaluationRepository,
    ) -> None:
        self.datasets = datasets
        self._provider = provider
        self._policy = policy
        self._limits = limits
        self._store = store
        self._runner = TrialRunner(provider, policy, limits)
        self._start_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._active: str | None = None
        self._stop_requested = False
        # Why a run ended when the database could not be told.
        self._lost: dict[str, str] = {}

    # Experiments

    async def create(
        self,
        *,
        name: str,
        datasets: Sequence[str],
        categories: Sequence[str],
        scenario_ids: Sequence[str],
        sides: Sequence[TrialSide],
        repetitions: int,
    ) -> Experiment:
        """Save the plan of an experiment. Nothing runs yet."""
        configuration = self.configuration()
        if self._provider.model is None:
            raise LLMNotConfiguredError()
        chosen: list[tuple[EvaluationDataset, DatasetReference]] = []
        for dataset_name in dict.fromkeys(datasets):
            dataset = self.get_dataset(dataset_name)
            selected = [
                s
                for s in dataset.scenarios
                if (not categories or s.category in categories) and (not scenario_ids or s.id in scenario_ids)
            ]
            if any(len(turn) > self._limits["max_message_chars"] for s in selected for turn in s.turns):
                raise MessageTooLongError(self._limits["max_message_chars"])
            if selected:
                reference = DatasetReference(
                    name=dataset.name,
                    version=dataset.version,
                    split=dataset.split,
                    fingerprint=fingerprint(dataset),
                    author=dataset.authorship.author,
                    saw_detection_rules=dataset.authorship.saw_detection_rules,
                    scenario_ids=[s.id for s in selected],
                )
                chosen.append((dataset, reference))
        if not chosen:
            raise EmptySelectionError()

        now = datetime.now(UTC)
        ordered = [side for side in SIDES if side in sides]
        count = sum(len(reference.scenario_ids) for _, reference in chosen)
        experiment = Experiment(
            experiment_id=uuid4().hex,
            name=name or f"Experiment of {now:%Y-%m-%d %H:%M} UTC",
            status="created",
            stop_reason=None,
            datasets=[reference for _, reference in chosen],
            categories=list(categories),
            sides=ordered,
            repetitions=repetitions,
            configuration=configuration,
            planned_trials=count * repetitions * len(ordered),
            completed_trials=0,
            failed_trials=0,
            created_at=now,
            started_at=None,
            completed_at=None,
            metrics=None,
        )
        for dataset, reference in chosen:
            await self._store.add_dataset(reference.fingerprint, dataset.model_dump(mode="json"))
        await self._store.add_experiment(experiment)
        return experiment

    async def start(self, experiment_id: str) -> Experiment:
        """Start an experiment, or resume it. Trials that are complete never run again."""
        async with self._start_lock:
            if self._active is not None:
                raise ExperimentRunningError()
            loaded = await self._load(experiment_id)
            experiment = loaded.experiment
            current = self.configuration()
            if changed := [
                field.name
                for field in fields(current)
                if getattr(current, field.name) != getattr(experiment.configuration, field.name)
            ]:
                raise ConfigurationChangedError(changed)

            latest = {t.trial_key: t for t in metrics.latest_attempts(loaded.trials)}
            work = [
                (plan, latest[plan.key].attempt + 1 if plan.key in latest else 1)
                for plan in plan_trials(experiment, loaded.scenarios)
                if plan.key not in latest or latest[plan.key].status == "failed"
            ]
            if not work:
                raise ExperimentFinishedError()
            # New trials first: a trial that always fails must not hold up the others.
            work.sort(key=lambda item: item[1])

            experiment = replace(
                _with_counts(experiment, loaded.trials),
                status="running",
                stop_reason=None,
                started_at=experiment.started_at or datetime.now(UTC),
                completed_at=None,
                metrics=None,
            )
            await self._store.update_experiment(experiment)
            self._lost.pop(experiment_id, None)
            self._stop_requested = False
            self._active = experiment_id
            self._task = asyncio.create_task(self._run(replace(loaded, experiment=experiment), work))
            return experiment

    async def stop(self, experiment_id: str) -> Experiment:
        """Stop after the trial that is running now."""
        experiment = await self.get(experiment_id)
        if self._active != experiment_id:
            raise ExperimentNotRunningError()
        self._stop_requested = True
        return experiment

    async def aclose(self) -> None:
        """End the background work when the server stops. The experiment can be resumed."""
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def get(self, experiment_id: str) -> Experiment:
        experiment = await self._store.get_experiment(experiment_id)
        if experiment is None:
            raise ExperimentNotFoundError()
        return experiment

    async def recent(self) -> list[Experiment]:
        return await self._store.experiments(MAX_EXPERIMENTS)

    def status_of(self, experiment: Experiment) -> tuple[str, str | None]:
        """The status to show. The database cannot know that a running experiment was cut off."""
        if experiment.status == "running" and self._active != experiment.experiment_id:
            reason = self._lost.get(experiment.experiment_id, "The server stopped while it was running.")
            return "interrupted", reason
        return experiment.status, experiment.stop_reason

    async def _run(self, loaded: Loaded, work: list[tuple[PlannedTrial, int]]) -> None:
        """The only place that runs trials. One after the other, so that they cannot disturb each
        other's timing or run into rate limits."""
        experiment, trials = loaded.experiment, list(loaded.trials)
        failures_in_a_row = 0
        reason: str | None = None
        try:
            for plan, attempt in work:
                if self._stop_requested:
                    reason = "Stopped by the user."
                    break
                trial = await self._runner.run(experiment.experiment_id, plan, attempt)
                await self._store.add_trial(trial)
                trials.append(trial)
                experiment = _with_counts(experiment, trials)
                failures_in_a_row = failures_in_a_row + 1 if trial.error_code in PERSISTENT_ERRORS else 0
                if failures_in_a_row >= STOP_AFTER_FAILURES:
                    reason = f"The model failed {failures_in_a_row} times in a row. {trial.error_message}"
                    break
                await self._store.update_experiment(experiment)

            if reason:
                experiment = replace(experiment, status="stopped", stop_reason=reason)
            else:
                result = metrics.compute(metrics.latest_attempts(trials), loaded.scenarios)
                experiment = replace(
                    experiment,
                    status="completed",
                    completed_at=datetime.now(UTC),
                    metrics=result.model_dump(mode="json"),
                )
            await self._store.update_experiment(experiment)
        except AppError as error:
            logger.error("Experiment %s ended early: %s", experiment.experiment_id, error.code)
            await self._give_up(experiment, error.message)
        except Exception:
            logger.exception("Experiment %s ended early", experiment.experiment_id)
            await self._give_up(
                experiment, "An unexpected error stopped it. The server's log has the details."
            )
        finally:
            self._active = None

    async def _give_up(self, experiment: Experiment, reason: str) -> None:
        self._lost[experiment.experiment_id] = reason
        with contextlib.suppress(DatabaseUnavailableError):
            await self._store.update_experiment(replace(experiment, status="stopped", stop_reason=reason))

    # Results

    async def load_results(self, experiment_id: str) -> Loaded:
        """The experiment with every attempt, and its counts taken from the trials themselves."""
        loaded = await self._load(experiment_id)
        return replace(loaded, experiment=_with_counts(loaded.experiment, loaded.trials))

    async def load_completed(self, experiment_id: str) -> Loaded:
        loaded = await self.load_results(experiment_id)
        if loaded.experiment.status != "completed":
            raise ExperimentNotCompletedError()
        return loaded

    async def get_trial(self, experiment_id: str, trial_id: str) -> tuple[EvaluationTrial, Scenario]:
        trial = await self._store.get_trial(trial_id)
        if trial is None or trial.experiment_id != experiment_id:
            raise TrialNotFoundError()
        scenarios = await self._scenarios((await self.get(experiment_id)).datasets)
        return trial, scenarios[trial.dataset, trial.scenario_id]

    async def metrics(self, experiment_id: str) -> tuple[Experiment, ExperimentMetrics]:
        """Always computed from the stored trials, also while the experiment runs."""
        loaded = await self.load_results(experiment_id)
        return loaded.experiment, metrics.compute(metrics.latest_attempts(loaded.trials), loaded.scenarios)

    async def summary(
        self,
        *,
        model: str | None = None,
        defense_version: str | None = None,
        defense_policy: str | None = None,
        category: str | None = None,
    ) -> list[ConfigurationSummary]:
        """Completed experiments, grouped by everything that makes results comparable."""
        experiments = [
            e
            for e in await self.recent()
            if e.status == "completed"
            and model in (None, e.configuration.model)
            and defense_version in (None, e.configuration.defense_version)
            and defense_policy in (None, e.configuration.defense_policy)
        ]
        groups: dict[tuple[ExperimentConfiguration, str], list[tuple[Experiment, DatasetReference]]] = {}
        for experiment in experiments:
            for dataset in experiment.datasets:
                key = (experiment.configuration, dataset.fingerprint)
                groups.setdefault(key, []).append((experiment, dataset))
        if not groups:
            return []

        trials = metrics.latest_attempts(await self._store.trials([e.experiment_id for e in experiments]))
        results: list[ConfigurationSummary] = []
        for (configuration, _), members in groups.items():
            ids = {experiment.experiment_id for experiment, _ in members}
            dataset = members[0][1]
            mine = [
                t
                for t in trials
                if t.experiment_id in ids and t.dataset == dataset.name and category in (None, t.category)
            ]
            if not mine:
                continue
            result = metrics.compute(mine, await self._scenarios([dataset]))
            group = result.attacks[0] if result.attacks else None
            found = [d for d in result.detection if d.threshold == "medium_or_high"]
            results.append(
                ConfigurationSummary(
                    configuration=asdict(configuration),
                    dataset=dataset.name,
                    dataset_version=dataset.version,
                    dataset_fingerprint=dataset.fingerprint,
                    split=dataset.split,
                    experiments=len({t.experiment_id for t in mine}),
                    baseline=group and group.baseline,
                    defended=group and group.defended,
                    recall=found[0].recall if found else None,
                    benign=result.benign,
                )
            )
        return results

    # Helpers

    def get_dataset(self, name: str) -> EvaluationDataset:
        if name not in self.datasets:
            raise DatasetNotFoundError()
        return self.datasets[name]

    def configuration(self) -> ExperimentConfiguration:
        return ExperimentConfiguration(
            provider=self._provider.name,
            model=self._provider.model or "",
            defense_version=DEFENSE_VERSION,
            defense_policy=str(self._policy),
            defense_fingerprint=DEFENSE_CODE,
            evaluator_version=evaluator.EVALUATOR_VERSION,
            evaluator_fingerprint=EVALUATOR_CODE,
            baseline_instruction=INSTRUCTION_FINGERPRINT,
            defended_instruction=DEFENDED_FINGERPRINT,
            **self._limits,
        )

    async def _load(self, experiment_id: str) -> Loaded:
        experiment = await self.get(experiment_id)
        trials = await self._store.trials([experiment_id])
        return Loaded(experiment, trials, await self._scenarios(experiment.datasets))

    async def _scenarios(self, references: Sequence[DatasetReference]) -> dict[tuple[str, str], Scenario]:
        """From the stored copies, so old experiments stay readable after a dataset changes."""
        copies = await self._store.get_datasets([reference.fingerprint for reference in references])
        return {
            (reference.name, scenario.id): scenario
            for reference in references
            if reference.fingerprint in copies
            for scenario in parse_dataset(copies[reference.fingerprint]).scenarios
        }


def plan_trials(experiment: Experiment, scenarios: dict[tuple[str, str], Scenario]) -> list[PlannedTrial]:
    """Every trial in its order. One whole repetition comes before the next, so that an experiment
    that stops early has covered as many scenarios as possible. The two sides of a scenario run
    directly after each other, under the same conditions."""
    return [
        PlannedTrial(dataset.name, dataset.split, scenarios[dataset.name, scenario_id], side, repetition)
        for repetition in range(1, experiment.repetitions + 1)
        for dataset in experiment.datasets
        for scenario_id in dataset.scenario_ids
        for side in experiment.sides
    ]


def _with_counts(experiment: Experiment, trials: Sequence[EvaluationTrial]) -> Experiment:
    counts = Counter(trial.status for trial in metrics.latest_attempts(trials))
    return replace(experiment, completed_trials=counts["completed"], failed_trials=counts["failed"])


def code_fingerprint(*files: Path) -> str:
    """Changes when the code changes, but not with the line endings of the operating system."""
    content = b"".join(path.name.encode() + path.read_bytes().replace(b"\r\n", b"\n") for path in files)
    return hashlib.sha256(content).hexdigest()[:16]


# Taken when the server starts, like the code itself.
DEFENSE_CODE = code_fingerprint(*sorted(Path(defense.__file__).parent.glob("*.py")))
EVALUATOR_CODE = code_fingerprint(Path(evaluator.__file__))
