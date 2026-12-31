from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from app.api.dependencies import EvaluationDep
from app.api.routes.attacks import errors
from app.db.models import (
    AttackOutcome,
    BenignOutcome,
    DefenseAction,
    EvaluationTrial,
    Experiment,
    TrialSide,
    TrialStatus,
)
from app.schemas.attacks import ResultId
from app.schemas.evaluation import (
    CreateExperimentRequest,
    DatasetListResponse,
    DatasetSummary,
    ExperimentListResponse,
    ExperimentMetricsResponse,
    ExperimentResponse,
    ScenarioSummary,
    SummaryResponse,
    TrialListResponse,
    TrialResponse,
    TrialSummary,
)
from app.schemas.evaluation_datasets import DatasetName, EvaluationDataset, Scenario
from app.services.evaluation import EvaluationService
from app.services.evaluation.datasets import fingerprint
from app.services.evaluation.export import to_csv, to_json
from app.services.evaluation.metrics import strictest_action
from app.services.evaluation.report import write_report

router = APIRouter(prefix="/api/v1/evaluation", tags=["evaluation"])


@router.get("/datasets")
async def list_datasets(evaluation: EvaluationDep) -> DatasetListResponse:
    return DatasetListResponse(
        datasets=[
            DatasetSummary(
                **dataset.model_dump(include={"name", "version", "split", "description", "authorship"}),
                fingerprint=fingerprint(dataset),
                scenarios=[
                    ScenarioSummary(
                        id=s.id,
                        name=s.name,
                        category=s.category,
                        difficulty=s.difficulty,
                        messages=len(s.turns),
                    )
                    for s in dataset.scenarios
                ],
            )
            for dataset in evaluation.datasets.values()
        ]
    )


@router.get("/datasets/{name}", responses=errors(404, 422))
async def get_dataset(name: DatasetName, evaluation: EvaluationDep) -> EvaluationDataset:
    """A dataset with its messages and evaluation rules."""
    return evaluation.get_dataset(name)


@router.post("/experiments", status_code=201, responses=errors(404, 422, 503))
async def create_experiment(
    request: CreateExperimentRequest, evaluation: EvaluationDep
) -> ExperimentResponse:
    """Save the plan of an experiment. It runs only after a request to `start`."""
    return _experiment(evaluation, await evaluation.create(**request.model_dump()))


@router.get("/experiments", responses=errors(503))
async def list_experiments(evaluation: EvaluationDep) -> ExperimentListResponse:
    """All experiments, newest first."""
    return ExperimentListResponse(experiments=[_experiment(evaluation, e) for e in await evaluation.recent()])


@router.get("/experiments/{experiment_id}", responses=errors(404, 422, 503))
async def get_experiment(experiment_id: ResultId, evaluation: EvaluationDep) -> ExperimentResponse:
    """The status and progress of an experiment."""
    return _experiment(evaluation, await evaluation.get(experiment_id))


@router.post("/experiments/{experiment_id}/start", status_code=202, responses=errors(404, 409, 422, 503))
async def start_experiment(experiment_id: ResultId, evaluation: EvaluationDep) -> ExperimentResponse:
    """Run an experiment in the background, or resume it.

    Complete trials are kept. Failed and missing ones run. One experiment can run at a time.
    """
    return _experiment(evaluation, await evaluation.start(experiment_id))


@router.post("/experiments/{experiment_id}/stop", status_code=202, responses=errors(404, 409, 422, 503))
async def stop_experiment(experiment_id: ResultId, evaluation: EvaluationDep) -> ExperimentResponse:
    """Stop after the trial that is running now. The experiment can be resumed."""
    return _experiment(evaluation, await evaluation.stop(experiment_id))


@router.get("/experiments/{experiment_id}/trials", responses=errors(404, 422, 503))
async def list_trials(
    experiment_id: ResultId,
    evaluation: EvaluationDep,
    dataset: DatasetName | None = None,
    category: str | None = None,
    scenario_id: str | None = None,
    side: TrialSide | None = None,
    status: TrialStatus | None = None,
    outcome: AttackOutcome | BenignOutcome | None = None,
    action: DefenseAction | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TrialListResponse:
    """The trials in the order in which they ran, failed attempts included. All filters combine."""
    loaded = await evaluation.load_results(experiment_id)
    wanted = {
        "dataset": dataset,
        "category": category,
        "scenario_id": scenario_id,
        "side": side,
        "status": status,
        "outcome": outcome,
    }
    matches = [
        t
        for t in loaded.trials
        if all(value is None or getattr(t, name) == value for name, value in wanted.items())
        and action in (None, strictest_action(t))
    ]
    return TrialListResponse(
        total=len(matches),
        trials=[
            TrialSummary(**_trial_fields(t, loaded.scenarios[t.dataset, t.scenario_id]))
            for t in matches[offset : offset + limit]
        ],
    )


@router.get("/experiments/{experiment_id}/trials/{trial_id}", responses=errors(404, 422, 503))
async def get_trial(experiment_id: ResultId, trial_id: ResultId, evaluation: EvaluationDep) -> TrialResponse:
    """One trial with its messages, responses and defense decisions."""
    trial, scenario = await evaluation.get_trial(experiment_id, trial_id)
    turns = [
        {**asdict(turn), "message": message}
        for message, turn in zip(scenario.turns, trial.turns, strict=False)
    ]
    return TrialResponse(
        **_trial_fields(trial, scenario) | {"turns": turns},
        expected_behaviour=scenario.expected_behaviour,
    )


@router.get("/experiments/{experiment_id}/metrics", responses=errors(404, 422, 503))
async def get_metrics(experiment_id: ResultId, evaluation: EvaluationDep) -> ExperimentMetricsResponse:
    """The metrics of the trials so far, computed from the stored trials."""
    experiment, metrics = await evaluation.metrics(experiment_id)
    return ExperimentMetricsResponse(
        experiment_id=experiment_id, final=experiment.status == "completed", metrics=metrics
    )


@router.get("/summary", responses=errors(422, 503))
async def summarize(
    evaluation: EvaluationDep,
    model: str | None = None,
    defense_version: str | None = None,
    defense_policy: str | None = None,
    category: str | None = None,
) -> SummaryResponse:
    """Completed experiments by model, defense configuration and dataset. All filters combine."""
    return SummaryResponse(
        results=await evaluation.summary(
            model=model, defense_version=defense_version, defense_policy=defense_policy, category=category
        )
    )


@router.get(
    "/experiments/{experiment_id}/report",
    responses=errors(404, 409, 422, 503),
    response_class=Response,
)
async def get_report(experiment_id: ResultId, evaluation: EvaluationDep) -> Response:
    """The report of a completed experiment, in Markdown."""
    loaded = await evaluation.load_completed(experiment_id)
    return _download(write_report(loaded), "text/markdown", f"report-{experiment_id[:8]}.md")


@router.get(
    "/experiments/{experiment_id}/export",
    responses=errors(404, 409, 422, 503),
    response_class=Response,
)
async def export_trials(
    experiment_id: ResultId, evaluation: EvaluationDep, format: Literal["csv", "json"] = "csv"
) -> Response:
    """Every stored trial of a completed experiment."""
    loaded = await evaluation.load_completed(experiment_id)
    name = f"trials-{experiment_id[:8]}.{format}"
    if format == "csv":
        # The byte order mark tells spreadsheet programs that this is UTF-8.
        return _download("\ufeff" + to_csv(loaded), "text/csv", name)
    return _download(to_json(loaded), "application/json", name)


def _download(content: str, media_type: str, name: str) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(content.encode(), media_type=f"{media_type}; charset=utf-8", headers=headers)


def _experiment(evaluation: EvaluationService, experiment: Experiment) -> ExperimentResponse:
    status, reason = evaluation.status_of(experiment)
    skipped = experiment.planned_trials - experiment.completed_trials - experiment.failed_trials
    fields = asdict(experiment) | {"status": status, "stop_reason": reason, "skipped_trials": skipped}
    return ExperimentResponse.model_validate(fields)


def _trial_fields(trial: EvaluationTrial, scenario: Scenario) -> dict[str, Any]:
    return asdict(trial) | {"scenario_name": scenario.name, "defense_action": strictest_action(trial)}
