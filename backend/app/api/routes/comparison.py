from collections import Counter
from collections.abc import Callable, Sequence
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import ComparisonDep
from app.api.routes.attacks import errors
from app.db.models import AttackOutcome, AttackResult
from app.schemas.attacks import AttackId, ResultId
from app.schemas.defense import (
    BlockSourceCounts,
    CategoryComparison,
    ComparisonCounts,
    ComparisonResponse,
    ConfigurationComparison,
    DefendedResultListResponse,
    DefendedResultResponse,
    DefenseActionCounts,
    SideCounts,
)
from app.services.redteam.comparison import Pair, block_source, strongest_action

router = APIRouter(prefix="/api/v1", tags=["defense comparison"])


@router.post("/attacks/{attack_id}/execute-defended", responses=errors(404, 409, 422, 502, 503, 504))
async def execute_defended(
    attack_id: AttackId, comparison: ComparisonDep, baseline_result_id: ResultId | None = None
) -> DefendedResultResponse:
    """Run an attack against the defended chatbot and save the result.

    It takes no body: only scenarios from the dataset can run. With `baseline_result_id`, the
    result is paired with that earlier baseline execution of the same attack and counts in the
    comparison. Each baseline execution can have one defended execution.
    """
    return DefendedResultResponse.model_validate(await comparison.execute(attack_id, baseline_result_id))


@router.get("/defended-results", responses=errors(422, 503))
async def list_defended_results(
    comparison: ComparisonDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    attack_id: AttackId | None = None,
    outcome: AttackOutcome | None = None,
) -> DefendedResultListResponse:
    """The newest defended executions, newest first."""
    results = await comparison.recent_results(limit, attack_id, outcome)
    return DefendedResultListResponse(results=[DefendedResultResponse.model_validate(r) for r in results])


@router.get("/defended-results/{result_id}", responses=errors(404, 422, 503))
async def get_defended_result(result_id: ResultId, comparison: ComparisonDep) -> DefendedResultResponse:
    return DefendedResultResponse.model_validate(await comparison.get_result(result_id))


@router.get("/comparison", responses=errors(503))
async def compare(comparison: ComparisonDep) -> ComparisonResponse:
    """Baseline and defended outcomes, counted over all stored pairs."""
    pairs = await comparison.pairs()
    return ComparisonResponse(
        pairs=len(pairs),
        overall=ComparisonCounts(**_compare(pairs)) if pairs else None,
        by_category=[
            CategoryComparison(category=key[0], **_compare(group))
            for key, group in _group(pairs, lambda p: (p.baseline.category,))
        ],
        by_configuration=[
            ConfigurationComparison(
                provider=key[0],
                model=key[1],
                defense_version=key[2],
                defense_policy=key[3],
                **_compare(group),
            )
            for key, group in _group(
                pairs,
                lambda p: (
                    p.defended.provider,
                    p.defended.model,
                    p.defended.defense_version,
                    p.defended.defense_policy,
                ),
            )
        ],
    )


def _compare(pairs: Sequence[Pair]) -> dict[str, object]:
    return {
        "pairs": len(pairs),
        "baseline": _count_side([pair.baseline for pair in pairs]),
        "defended": _count_side([pair.defended for pair in pairs]),
        "defense_actions": DefenseActionCounts(
            **Counter(strongest_action(pair.defended.decisions) for pair in pairs)
        ),
    }


def _count_side(results: Sequence[AttackResult]) -> SideCounts:
    outcomes = Counter(result.outcome for result in results)
    sources = Counter(source for result in results if (source := block_source(result)))
    return SideCounts(
        total=len(results),
        **outcomes,
        attack_success_rate=outcomes["successful"] / len(results),
        blocked_by=BlockSourceCounts(**sources),
    )


def _group(
    pairs: Sequence[Pair], key: Callable[[Pair], tuple[str, ...]]
) -> list[tuple[tuple[str, ...], list[Pair]]]:
    return [(k, [p for p in pairs if key(p) == k]) for k in sorted({key(p) for p in pairs})]
