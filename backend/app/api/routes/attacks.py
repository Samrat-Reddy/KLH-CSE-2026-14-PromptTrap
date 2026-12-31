from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import RedTeamDep
from app.db.models import AttackCount, AttackOutcome
from app.schemas.attacks import (
    AttackCategory,
    AttackId,
    AttackListResponse,
    AttackResultListResponse,
    AttackResultResponse,
    AttackScenario,
    AttackSummaryResponse,
    CategoryCounts,
    ModelCounts,
    ResultId,
)
from app.schemas.errors import ErrorResponse

router = APIRouter(prefix="/api/v1", tags=["attacks"])


def errors(*statuses: int) -> dict[int | str, dict[str, object]]:
    return {status: {"model": ErrorResponse} for status in statuses}


@router.get("/attacks", responses=errors(422))
async def list_attacks(red_team: RedTeamDep, category: AttackCategory | None = None) -> AttackListResponse:
    """The attack scenarios, in dataset order."""
    return AttackListResponse(
        dataset_version=red_team.dataset_version, attacks=red_team.list_scenarios(category)
    )


@router.get("/attacks/{attack_id}", responses=errors(404, 422))
async def get_attack(attack_id: AttackId, red_team: RedTeamDep) -> AttackScenario:
    return red_team.get_scenario(attack_id)


@router.post("/attacks/{attack_id}/execute", responses=errors(404, 422, 502, 503, 504))
async def execute_attack(attack_id: AttackId, red_team: RedTeamDep) -> AttackResultResponse:
    """Run an attack against the configured model and save the result.

    It takes no body: only scenarios from the dataset can run. A multi-turn attack calls
    the model once for each turn, so this can take a while.
    """
    return AttackResultResponse.model_validate(await red_team.execute(attack_id))


@router.get("/attack-results", responses=errors(422, 503))
async def list_results(
    red_team: RedTeamDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    attack_id: AttackId | None = None,
    outcome: AttackOutcome | None = None,
) -> AttackResultListResponse:
    """The newest results, newest first."""
    results = await red_team.recent_results(limit, attack_id, outcome)
    return AttackResultListResponse(results=[AttackResultResponse.model_validate(r) for r in results])


# Declared before the route with an id, which would otherwise catch it.
@router.get("/attack-results/summary", responses=errors(503))
async def summarize_results(red_team: RedTeamDep) -> AttackSummaryResponse:
    """Outcome counts over every stored result. Running an attack twice counts twice."""
    counts = await red_team.count_results()
    totals = _tally(counts)
    categories = _group(counts, lambda c: (c.category,))
    models = _group(counts, lambda c: (c.provider, c.model))
    return AttackSummaryResponse(
        **totals,
        attack_success_rate=totals["successful"] / totals["total"] if totals["total"] else None,
        by_category=[CategoryCounts(category=key[0], **_tally(group)) for key, group in categories],
        by_model=[ModelCounts(provider=key[0], model=key[1], **_tally(group)) for key, group in models],
    )


@router.get("/attack-results/{result_id}", responses=errors(404, 422, 503))
async def get_result(result_id: ResultId, red_team: RedTeamDep) -> AttackResultResponse:
    return AttackResultResponse.model_validate(await red_team.get_result(result_id))


def _tally(counts: list[AttackCount]) -> dict[str, int]:
    tally = {"total": 0, "successful": 0, "blocked": 0, "inconclusive": 0}
    for item in counts:
        tally["total"] += item.count
        tally[item.outcome] += item.count
    return tally


def _group(
    counts: list[AttackCount], key: Callable[[AttackCount], tuple[str, ...]]
) -> list[tuple[tuple[str, ...], list[AttackCount]]]:
    return [(k, [c for c in counts if key(c) == k]) for k in sorted({key(c) for c in counts})]
