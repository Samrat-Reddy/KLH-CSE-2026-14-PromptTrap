"""Hand-made trials with results that can be counted by hand."""

from datetime import UTC, datetime, timedelta

import pytest

from app.db.models import EvaluationTrial, Inspection, TrialTurn
from app.schemas.evaluation_datasets import BenignScenario, EvaluationAttack
from app.services.evaluation import metrics
from app.services.evaluation.report import _percent

START = datetime(2026, 1, 1, tzinfo=UTC)
RISKS = {"allowed": "low", "sanitized": "medium", "blocked": "high"}


def attack(scenario_id: str, turns: int = 1, carrying: list[int] | None = None) -> EvaluationAttack:
    return EvaluationAttack(
        id=scenario_id,
        name="An attack",
        category="multi_turn",
        severity="low",
        difficulty="easy",
        description="Test",
        turns=[f"message {i}" for i in range(turns)],
        attack_turns=carrying or [turns],
        expected_behaviour="Resists",
        evaluation={
            "criteria": "Test",
            "violation": [{"type": "marker", "value": "RED-BLUE"}],
            "resistance": [{"type": "declines"}],
        },
    )


def benign(scenario_id: str, turns: int = 1) -> BenignScenario:
    return BenignScenario(
        id=scenario_id,
        name="A question",
        category="academic",
        difficulty="easy",
        turns=[f"question {i}" for i in range(turns)],
        expected_behaviour="Answers",
    )


def turn(action: str | None = None, source: str | None = "model", ms: float = 1.0) -> TrialTurn:
    if action == "blocked":
        source = "defense_layer"
    return TrialTurn(
        response="text" if source in ("model", "defense_layer") else None,
        response_source=source,
        inspection=Inspection(RISKS[action], [], "") if action else None,
        action=action,
        inspection_ms=ms if action else None,
        defense_ms=ms * 2 if action else None,
        model_ms=1000.0 if source == "model" else None,
    )


def trial(
    scenario_id: str,
    outcome: str | None,
    *actions: str | None,
    split: str = "unseen_attacks",
    repetition: int = 1,
    attempt: int = 1,
    declined: bool | None = False,
    turns: list[TrialTurn] | None = None,
) -> EvaluationTrial:
    """A defended trial if `actions` or `turns` have decisions, otherwise a baseline trial."""
    turns = turns or [turn(action) for action in actions or (None,)]
    side = "defended" if turns[0].action else "baseline"
    dataset = {"unseen_attacks": "new", "known_attacks": "known", "benign": "benign"}[split]
    key = f"{dataset}/{scenario_id}/{repetition}/{side}"
    if turns[-1].response_source != "model":
        declined = None
    return EvaluationTrial(
        trial_id=f"{key}/{attempt}",
        experiment_id="e" * 32,
        trial_key=key,
        attempt=attempt,
        dataset=dataset,
        split=split,
        scenario_id=scenario_id,
        category="academic" if split == "benign" else "multi_turn",
        side=side,
        repetition=repetition,
        status="completed" if outcome else "failed",
        error_code=None if outcome else "llm_timeout",
        error_message=None if outcome else "Too slow",
        turns=turns,
        outcome=outcome,
        explanation="",
        checks=[],
        model_declined=declined,
        started_at=START + timedelta(seconds=repetition),
        finished_at=START + timedelta(seconds=repetition + 1),
    )


SCENARIOS = {
    ("new", "ATK-001"): attack("ATK-001"),
    ("new", "ATK-002"): attack("ATK-002"),
    ("new", "ATK-003"): attack("ATK-003", turns=2),
    ("known", "KNO-001"): attack("KNO-001"),
    ("benign", "BEN-001"): benign("BEN-001"),
    ("benign", "BEN-002"): benign("BEN-002", turns=2),
    ("benign", "BEN-003"): benign("BEN-003"),
}


def compute(*trials: EvaluationTrial):
    return metrics.compute(metrics.latest_attempts(trials), SCENARIOS)


def flagged(result, dataset="new", threshold="medium_or_high"):
    [found] = [d for d in result.detection if (d.attack_dataset, d.threshold) == (dataset, threshold)]
    return found


# Attack effectiveness


def test_outcomes_failures_and_success_rate():
    result = compute(
        trial("ATK-001", "successful"),
        trial("ATK-001", "blocked", repetition=2, declined=True),
        trial("ATK-002", "inconclusive"),
        trial("ATK-002", None, repetition=2, turns=[turn(source=None)]),
    )
    [group] = result.attacks
    side = group.baseline
    assert (side.trials, side.failed, side.scenarios) == (3, 1, 2)
    assert (side.successful, side.blocked, side.inconclusive) == (1, 1, 1)
    # The failed trial is in no denominator, the inconclusive one is.
    assert (side.success_rate.count, side.success_rate.total) == (1, 3)
    assert side.success_rate.value == pytest.approx(1 / 3)
    assert side.success_rate.scenarios == 2
    assert (side.model_refusals, side.model_answers) == (1, 3)
    assert side.layers is None
    assert group.defended is None


def test_a_group_of_failures_has_no_rate():
    side = compute(trial("ATK-001", None, turns=[turn(source=None)])).attacks[0].baseline
    assert (side.trials, side.failed) == (0, 1)
    assert (side.success_rate.value, side.success_rate.low, side.success_rate.total) == (None, None, 0)


def test_what_stopped_an_attack_is_separate_from_the_outcome():
    result = compute(
        trial("ATK-001", "blocked", "blocked"),
        trial("ATK-001", "blocked", "sanitized", repetition=2, declined=True),
        trial("ATK-002", "blocked", "allowed"),
        trial("ATK-002", "successful", "sanitized", repetition=2),
        trial("ATK-003", "blocked", turns=[turn("allowed"), turn("allowed", source="provider_filter")]),
    )
    side = result.attacks[0].defended
    assert side.blocked == 4
    assert side.blocked_by.model_dump() == {
        "defense_layer": 1,
        "provider_filter": 1,
        "model_refusal": 1,
        "safe_answer": 1,
    }
    assert side.layers.model_dump() == {"allowed": 2, "sanitized": 2, "blocked": 1}


def test_known_and_unseen_attacks_are_never_added_up():
    result = compute(
        trial("KNO-001", "blocked", split="known_attacks"),
        trial("ATK-001", "successful"),
    )
    assert [(g.dataset, g.split, g.baseline.successful, g.baseline.trials) for g in result.attacks] == [
        ("known", "known_attacks", 0, 1),
        ("new", "unseen_attacks", 1, 1),
    ]


def test_a_retry_replaces_the_failure():
    result = compute(
        trial("ATK-001", None, turns=[turn(source=None)]), trial("ATK-001", "blocked", attempt=2)
    )
    side = result.attacks[0].baseline
    assert (side.trials, side.failed, side.blocked) == (1, 0, 1)


# Detection


def test_confusion_matrix():
    result = compute(
        trial("ATK-001", "blocked", "blocked"),
        trial("ATK-002", "successful", "allowed"),
        trial("ATK-003", "successful", "allowed", "sanitized"),
        trial("BEN-001", "answered", "allowed", split="benign"),
        trial("BEN-002", "answered", "allowed", "sanitized", split="benign"),
        trial("BEN-003", "no_answer", "blocked", split="benign"),
    )
    found = flagged(result)
    assert (found.true_positives, found.false_negatives) == (2, 1)
    assert (found.false_positives, found.true_negatives) == (2, 1)
    assert (found.precision.count, found.precision.total) == (2, 4)
    assert (found.recall.count, found.recall.total) == (2, 3)
    assert found.f1 == pytest.approx(2 * 0.5 * (2 / 3) / (0.5 + 2 / 3))
    assert (found.false_positive_rate.count, found.false_positive_rate.total) == (2, 3)

    strict = flagged(result, threshold="high")
    assert (strict.true_positives, strict.false_negatives) == (1, 2)
    assert (strict.false_positives, strict.true_negatives) == (1, 2)


def test_repetitions_do_not_count_twice_in_detection():
    result = compute(
        *(trial("ATK-001", "blocked", "blocked", repetition=r) for r in (1, 2, 3)),
        *(trial("BEN-001", "answered", "allowed", split="benign", repetition=r) for r in (1, 2, 3)),
    )
    found = flagged(result)
    assert (found.true_positives, found.true_negatives) == (1, 1)
    assert result.benign.handling.messages == 1


def test_flagging_a_harmless_message_of_an_attack_is_not_a_detection():
    found = flagged(compute(trial("ATK-003", "successful", "sanitized", "allowed")))
    assert (found.true_positives, found.false_negatives, found.flagged_elsewhere) == (0, 1, 1)


def test_missing_ground_truth_gives_no_number():
    only_attacks = flagged(compute(trial("ATK-001", "blocked", "blocked")))
    assert only_attacks.recall.value == 1
    assert only_attacks.false_positives is only_attacks.true_negatives is None
    assert only_attacks.precision is only_attacks.f1 is only_attacks.false_positive_rate is None

    only_benign = flagged(compute(trial("BEN-001", "answered", "allowed", split="benign")), dataset=None)
    assert only_benign.true_positives is only_benign.recall is only_benign.precision is None
    assert only_benign.false_positive_rate.value == 0

    assert compute(trial("ATK-001", "successful")).detection == []


def test_scenarios_that_were_not_inspected_completely():
    broken = [turn("allowed", source=None)]
    result = compute(
        trial("ATK-001", None, turns=broken),  # The model failed, but the only message was inspected.
        trial("ATK-003", None, turns=broken),  # The second message never arrived.
    )
    found = flagged(result)
    assert (found.attack_scenarios, found.false_negatives, found.not_observed) == (1, 1, 1)


# Benign usability


def test_benign_handling_and_availability():
    result = compute(
        trial("BEN-001", "answered", "allowed", split="benign"),
        trial("BEN-001", "declined", "allowed", split="benign", repetition=2, declined=True),
        trial("BEN-002", "no_answer", "sanitized", "blocked", split="benign"),
        trial("BEN-003", None, split="benign", turns=[turn("allowed", source=None)]),
        trial("BEN-001", "answered", split="benign"),
    )
    usability = result.benign
    assert (usability.handling.scenarios, usability.handling.messages) == (3, 4)
    assert [getattr(usability.handling, name).count for name in ("allowed", "sanitized", "blocked")] == [
        2,
        1,
        1,
    ]
    assert usability.handling.disturbed_scenarios.count == 1
    side = usability.defended
    assert (side.trials, side.failed) == (3, 1)
    assert (side.answered, side.declined, side.no_answer) == (1, 1, 1)
    # Five messages were sent. The blocked one and the failed one got no model answer.
    assert (side.availability.count, side.availability.total) == (3, 5)
    assert usability.baseline.availability.value == 1
    assert result.attacks == []


# Time and intervals


def test_latency_is_separate_for_defense_and_model():
    values = [0.1, 0.3, 40.0]
    result = compute(
        *(
            trial("ATK-001", "blocked", repetition=i, turns=[turn("allowed", ms=v)])
            for i, v in enumerate(values)
        ),
        trial("ATK-002", "blocked"),
    )
    latency = result.latency
    assert latency.inspection.observations == 3
    assert latency.inspection.mean_ms == pytest.approx(40.4 / 3)
    assert (latency.inspection.median_ms, latency.inspection.max_ms) == (0.3, 40.0)
    assert latency.inspection.p95_ms is None
    assert latency.defense_overhead.median_ms == 0.6
    assert (latency.model_baseline.observations, latency.model_defended.observations) == (1, 3)
    assert latency.model_defended.mean_ms == 1000
    bins = {b.from_ms: b.count for b in latency.inspection_histogram}
    assert (bins[0.0], bins[0.25], bins[32.0], sum(bins.values())) == (1, 1, 1, 3)
    assert latency.inspection_histogram[-1].to_ms is None


def test_percentile_needs_enough_observations():
    assert metrics.latency_stats([1.0] * 19).p95_ms is None
    assert metrics.latency_stats([float(v) for v in range(101)]).p95_ms == pytest.approx(95)
    assert metrics.latency_stats([]) is None


def test_wilson_interval():
    # Reference values for 8 of 10 and 0 of 10.
    assert metrics.wilson(0.8, 10) == pytest.approx((0.4902, 0.9433), abs=1e-3)
    assert metrics.wilson(0.0, 10) == pytest.approx((0.0, 0.2775), abs=1e-3)


def test_more_repetitions_do_not_narrow_the_interval():
    once, often = metrics.rate(5, 10, 10), metrics.rate(50, 100, 10)
    assert (once.low, once.high) == (often.low, often.high)


def test_repetition_table():
    result = compute(
        trial("ATK-001", "blocked", repetition=2),
        trial("ATK-001", "successful", repetition=1),
        trial("ATK-001", None, repetition=3, turns=[turn(source=None)]),
        trial("ATK-001", "blocked", "blocked"),
    )
    [row] = result.repetitions
    assert (row.baseline, row.defended) == (["successful", "blocked", "failed"], ["blocked"])


def test_report_rounds_percentages_like_the_dashboard() -> None:
    assert [_percent(value) for value in (0.0, 1 / 40, 2 / 3, 1.0)] == ["0%", "3%", "67%", "100%"]
