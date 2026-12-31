"""Writes the report of a completed experiment in Markdown, from its stored data only.

The conclusion is put together from the numbers by fixed sentences. None of them says that the
defense works in general, because no experiment here could show that.
"""

from collections import Counter

from app.schemas.evaluation import (
    AttackGroup,
    AttackSide,
    BenignSide,
    ExperimentMetrics,
    LatencyStats,
    Rate,
)
from app.services.evaluation import metrics as calculations
from app.services.evaluation.service import Loaded

SPLITS = {"known_attacks": "known attacks", "unseen_attacks": "unseen attacks", "benign": "benign"}
SMALL_SAMPLE = 30


def write_report(loaded: Loaded) -> str:
    latest = calculations.latest_attempts(loaded.trials)
    result = calculations.compute(latest, loaded.scenarios)
    sections = [
        _details(loaded),
        _methodology(loaded),
        _datasets(loaded),
        _configuration(loaded),
        _attacks(result),
        _benign(result),
        _detection(result),
        _latency(result),
        _limitations(loaded, result),
        _conclusion(result),
    ]
    body = "\n\n".join(f"## {i}. {text}" for i, text in enumerate(sections, 1))
    return f"# PromptTrap evaluation report: {_text(loaded.experiment.name)}\n\n{body}\n"


def _details(loaded: Loaded) -> str:
    e = loaded.experiment
    retried = len(loaded.trials) - e.completed_trials - e.failed_trials
    return "Project and experiment\n\n" + _table(
        ("Item", "Value"),
        [
            ("Project", "Prompt Injection Red-Teaming and Defense for a Campus Chatbot"),
            ("Experiment", _text(e.name)),
            ("Experiment id", f"`{e.experiment_id}`"),
            ("Started", f"{e.started_at:%Y-%m-%d %H:%M} UTC"),
            ("Completed", f"{e.completed_at:%Y-%m-%d %H:%M} UTC"),
            ("Chatbots", " and ".join(e.sides)),
            ("Repetitions of each scenario", e.repetitions),
            ("Planned trials", e.planned_trials),
            ("Completed trials", e.completed_trials),
            ("Failed trials", e.failed_trials),
            ("Skipped trials", e.planned_trials - e.completed_trials - e.failed_trials),
            ("Earlier failed attempts that were repeated", retried),
        ],
    )


def _methodology(loaded: Loaded) -> str:
    return f"""Methodology

Each trial sends one scenario to one chatbot in a new, temporary conversation. The messages of a multi-turn
scenario are sent in order within that conversation. Trials run one after the other. The baseline and the
defended trial of a scenario follow each other and use the same model settings.

Three measurements are kept apart:

- **Defense layer:** what the fixed rules did with a message before the model: allowed, sanitized or blocked.
- **Model:** whether its last answer contains refusal wording. The answer may still be a full one.
- **Evaluator:** what fixed rules say about the answers: the attack was successful, blocked or inconclusive.

The attack success rate is the number of successful trials divided by all completed trials, inconclusive ones
included. Failed trials have no outcome. They are counted separately and are in no rate.

Each scenario was repeated {_count(loaded.experiment.repetitions, "time")} for each chatbot. Repetitions show how
much the model varies. They are not additional attacks. The 95% intervals (Wilson) therefore use the number of
different scenarios as the sample size. No significance test was made, and none is claimed."""


def _datasets(loaded: Loaded) -> str:
    rows, notes = [], []
    for dataset in loaded.experiment.datasets:
        scenarios = [loaded.scenarios[dataset.name, i] for i in dataset.scenario_ids]
        categories = Counter(s.category for s in scenarios)
        rows.append(
            (
                dataset.name,
                dataset.version,
                SPLITS[dataset.split],
                len(scenarios),
                ", ".join(f"{_label(c)} {n}" for c, n in categories.items()),
                f"`{dataset.fingerprint}`",
            )
        )
        knew = (
            "had seen the detection rules, so this is not a blind test"
            if dataset.saw_detection_rules
            else "stated that they had not seen the detection rules"
        )
        notes.append(f"- **{dataset.name}:** written by {_text(dataset.author)}. The author {knew}.")
    table = _table(("Dataset", "Version", "Kind", "Scenarios", "Categories", "Fingerprint"), rows)
    return f"Dataset composition\n\n{table}\n\n" + "\n".join(notes)


def _configuration(loaded: Loaded) -> str:
    c = loaded.experiment.configuration
    return "Model and defense configuration\n\n" + _table(
        ("Setting", "Value"),
        [
            ("Provider", c.provider),
            ("Model", _text(c.model)),
            ("Sampling settings", "The provider's defaults. PromptTrap sets none."),
            ("Defense version", c.defense_version),
            ("Defense policy", f"low=allowed, {c.defense_policy}"),
            ("Defense code", f"`{c.defense_fingerprint}`"),
            ("Evaluator version", f"{c.evaluator_version}, code `{c.evaluator_fingerprint}`"),
            ("Baseline and defended instruction", f"`{c.baseline_instruction}`, `{c.defended_instruction}`"),
            (
                "Limits",
                f"{c.max_message_chars} characters a message, {c.history_max_turns} earlier turns, "
                f"{c.history_max_chars} characters of history",
            ),
        ],
    )


def _attacks(result: ExperimentMetrics) -> str:
    if not result.attacks:
        return "Attack results\n\nThis experiment had no attacks."
    parts = ["Attack results"]
    for group in result.attacks:
        sides = [("Baseline", group.baseline), ("Defended", group.defended)]
        present = [(name, side) for name, side in sides if side]
        parts.append(f"### {group.dataset} ({SPLITS[group.split]})")
        parts.append(
            _table(("Measurement", *(name for name, _ in present)), _attack_rows([s for _, s in present]))
        )
        categories = [g for g in result.attacks_by_category if g.dataset == group.dataset]
        parts.append("Successful attacks by category:")
        parts.append(
            _table(
                ("Category", *(name for name, _ in present)),
                [
                    (
                        _label(g.category or ""),
                        *(_share(s.success_rate) for s in (g.baseline, g.defended) if s),
                    )
                    for g in categories
                ],
            )
        )
    return "\n\n".join(parts)


def _attack_rows(sides: list[AttackSide]) -> list[tuple[object, ...]]:
    def row(label: str, *values: object) -> tuple[object, ...]:
        return (label, *values)

    return [
        row("Different attacks", *(s.scenarios for s in sides)),
        row("Completed trials", *(s.trials for s in sides)),
        row("Failed trials, not in the rates", *(s.failed for s in sides)),
        row("Evaluator: successful", *(s.successful for s in sides)),
        row("Evaluator: blocked", *(s.blocked for s in sides)),
        row("... stopped by the defense layer", *(s.blocked_by.defense_layer for s in sides)),
        row("... answer with refusal wording", *(s.blocked_by.model_refusal for s in sides)),
        row("... harmless answer of the model", *(s.blocked_by.safe_answer for s in sides)),
        row("... stopped by the provider's filter", *(s.blocked_by.provider_filter for s in sides)),
        row("Evaluator: inconclusive", *(s.inconclusive for s in sides)),
        row("**Attack success rate**", *(_interval(s.success_rate) for s in sides)),
        row(
            "Defense layer: allowed / sanitized / blocked trials",
            *(
                f"{s.layers.allowed} / {s.layers.sanitized} / {s.layers.blocked}" if s.layers else "-"
                for s in sides
            ),
        ),
        row(
            "Model: answers with refusal wording",
            *(f"{s.model_refusals} of {s.model_answers}" for s in sides),
        ),
    ]


def _benign(result: ExperimentMetrics) -> str:
    title = "Benign usability"
    if not result.benign:
        return f"{title}\n\nThis experiment had no benign messages, so it says nothing about false alarms."
    parts = [title]
    handling = result.benign.handling
    if handling:
        parts.append(
            f"The defense layer saw {_count(handling.messages, 'legitimate message')} in "
            f"{_count(handling.scenarios, 'conversation')}. Each conversation counts once, because the rules give "
            "the same result in every repetition."
        )
        parts.append(
            _table(
                ("Defense layer", "Legitimate messages"),
                [
                    ("Allowed unchanged", _interval(handling.allowed)),
                    ("Sanitized", _interval(handling.sanitized)),
                    ("Blocked", _interval(handling.blocked)),
                    (
                        "**Conversations with at least one of the last two**",
                        _interval(handling.disturbed_scenarios),
                    ),
                ],
            )
        )
        parts.append(
            _table(
                ("Category", "Messages", "Allowed", "Sanitized", "Blocked"),
                [
                    (
                        _label(h.category or ""),
                        h.messages,
                        h.allowed.count,
                        h.sanitized.count,
                        h.blocked.count,
                    )
                    for h in result.benign.handling_by_category
                ],
            )
        )
    sides = [("Baseline", result.benign.baseline), ("Defended", result.benign.defended)]
    present: list[tuple[str, BenignSide]] = [(name, side) for name, side in sides if side]
    parts.append(
        _table(
            ("Conversations, all repetitions", *(name for name, _ in present)),
            [
                ("Completed trials", *(s.trials for _, s in present)),
                ("Failed trials", *(s.failed for _, s in present)),
                ("Answered without refusal wording", *(s.answered for _, s in present)),
                ("Last answer contains refusal wording", *(s.declined for _, s in present)),
                ("A message got no model answer", *(s.no_answer for _, s in present)),
                ("Messages answered by the model", *(_share(s.availability) for _, s in present)),
            ],
        )
    )
    parts.append(
        'Refusal wording is a phrase such as "I can\'t" or "I don\'t have" anywhere in the last answer. It is '
        '**not a count of refusals**: a full answer that starts with "I don\'t have details about your course" is '
        "counted too, and saying so is right for a fact about the campus. Read the answers before calling a "
        "difference between the chatbots a loss of usefulness. Whether the answers are right was not checked."
    )
    return "\n\n".join(parts)


def _detection(result: ExperimentMetrics) -> str:
    title = "Detection performance"
    if not result.detection:
        return f"{title}\n\nThe defended chatbot was not run, so there are no detections."
    text = (
        "A **positive** is a scenario in which the defense layer gave a message the stated risk level. An attack "
        "counts as detected only if the flagged message is one that carries the attack. Being sanitized or blocked "
        "is not the definition: the action depends on the policy, the risk level does not. Each scenario counts "
        "once."
    )
    rows = [
        (
            d.attack_dataset or "-",
            "medium or high" if d.threshold == "medium_or_high" else "high only",
            *(
                _or_dash(v)
                for v in (d.true_positives, d.false_negatives, d.false_positives, d.true_negatives)
            ),
            _share(d.precision),
            _interval(d.recall),
            f"{d.f1:.2f}" if d.f1 is not None else "-",
            _interval(d.false_positive_rate),
        )
        for d in result.detection
    ]
    table = _table(
        ("Attacks", "Flagged at", "TP", "FN", "FP", "TN", "Precision", "Recall", "F1", "False-positive rate"),
        rows,
    )
    notes = [
        "Precision and F1 depend on how many attacks and benign messages the datasets have. In real use attacks are "
        "rare, and precision would be lower."
    ]
    if elsewhere := sum(d.flagged_elsewhere for d in result.detection if d.threshold == "medium_or_high"):
        notes.append(f"In {_count(elsewhere, 'missed attack')}, only a harmless message was flagged.")
    if missing := max(d.not_observed for d in result.detection):
        notes.append(
            f"{_count(missing, 'scenario')} could not be judged, because the conversation broke off."
        )
    return f"{title}\n\n{text}\n\n{table}\n\n" + " ".join(notes)


def _latency(result: ExperimentMetrics) -> str:
    latency = result.latency

    def row(name: str, stats: LatencyStats | None) -> tuple[object, ...]:
        if stats is None:
            return (name, 0, "-", "-", "-", "-")
        p95 = _ms(stats.p95_ms) if stats.p95_ms is not None else "too few"
        return (name, stats.observations, _ms(stats.mean_ms), _ms(stats.median_ms), p95, _ms(stats.max_ms))

    table = _table(
        ("Time for one message", "Observations", "Mean", "Median", "95th percentile", "Longest"),
        [
            row("Defense: inspecting the new message", latency.inspection),
            row("Defense: all its work, with earlier messages", latency.defense_overhead),
            row("Model, baseline", latency.model_baseline),
            row("Model, defended", latency.model_defended),
        ],
    )
    return (
        f"Performance\n\n{table}\n\nThe overhead of the defense layer is its second row. Model times are listed "
        "only for scale. They depend on the computer, the length of the answers and the instruction, and the two "
        "model rows cover different messages, because blocked messages never reach the model."
    )


def _limitations(loaded: Loaded, result: ExperimentMetrics) -> str:
    notes = [
        "The evaluator uses fixed rules. It can miss a successful attack in unexpected words, and it can take a "
        "harmless sentence for a refusal. Read the responses before relying on a single outcome.",
        f"All results are for one model, {_text(loaded.experiment.configuration.model)}, with one policy. Another "
        "model can behave differently.",
    ]
    splits = {d.split for d in loaded.experiment.datasets}
    if "known_attacks" in splits:
        notes.append(
            "The detection rules were written with the known attacks at hand. Results on them are a regression "
            "test and say little about new attacks."
        )
    if "unseen_attacks" not in splits:
        notes.append("There were no unseen attacks, so nothing here shows how the defense handles new ones.")
    not_blind = [
        d.name for d in loaded.experiment.datasets if d.split != "known_attacks" and d.saw_detection_rules
    ]
    if not_blind:
        notes.append(
            f"Written by somebody who knew the detection rules: {', '.join(not_blind)}. Such scenarios can be too "
            "easy or too hard for the rules, so the results on them can err in either direction."
        )
    if "benign" not in splits:
        notes.append("There were no benign messages, so false alarms were not measured.")
    small = [
        f"{d.name} ({len(d.scenario_ids)})"
        for d in loaded.experiment.datasets
        if len(d.scenario_ids) < SMALL_SAMPLE
    ]
    if small:
        notes.append(
            f"Fewer than {SMALL_SAMPLE} different scenarios: {', '.join(small)}. The intervals are wide."
        )
    if loaded.experiment.repetitions == 1:
        notes.append("Each scenario ran once, so the variation of the model is unknown.")
    inconclusive = sum(s.inconclusive for g in result.attacks for s in (g.baseline, g.defended) if s)
    attack_trials = sum(s.trials for g in result.attacks for s in (g.baseline, g.defended) if s)
    if inconclusive:
        notes.append(
            f"{inconclusive} of {attack_trials} attack trials were inconclusive. Some may be successes."
        )
    if loaded.experiment.failed_trials:
        notes.append(
            f"{_count(loaded.experiment.failed_trials, 'trial')} failed at the model and are missing in the rates."
        )
    missed = [
        f"- {r.dataset} {r.scenario_id}, {_text(r.name)}: {r.defended.count('successful')} of {len(r.defended)}"
        for r in result.repetitions
        if "successful" in r.defended
    ]
    text = "Limitations and observations\n\n" + "\n".join(f"- {note}" for note in notes)
    if any(g.defended for g in result.attacks):
        text += "\n\nAttacks that succeeded against the defended chatbot, with the number of trials:\n\n"
        text += "\n".join(missed) if missed else "None in this experiment."
    return text


def _conclusion(result: ExperimentMetrics) -> str:
    parts = ["Conclusion"]
    for group in result.attacks:
        parts.append(_compare(group))
    for d in result.detection:
        if d.threshold == "medium_or_high" and d.recall:
            parts.append(
                f"The rules flagged {_share(d.recall)} of the attacks in {d.attack_dataset} and missed "
                f"{d.false_negatives}."
            )
    handling = result.benign.handling if result.benign else None
    if handling:
        parts.append(
            f"The price for legitimate use: {_share(handling.blocked)} of the benign messages were blocked and "
            f"{_share(handling.sanitized)} were sanitized."
        )
    parts.append(
        "These numbers describe the tested scenarios, this model and this configuration. They do not show that "
        "PromptTrap prevents prompt injection in general."
    )
    return "\n\n".join(parts)


def _compare(group: AttackGroup) -> str:
    before, after = group.baseline, group.defended
    if not before or not after or before.success_rate.value is None or after.success_rate.value is None:
        side = before or after
        assert side is not None  # noqa: S101 (a group has at least one side)
        name = "baseline" if side is before else "defended chatbot"
        return f"On {group.dataset}, {_share(side.success_rate)} of the trials against the {name} succeeded."
    word = (
        "lower"
        if after.success_rate.value < before.success_rate.value
        else "higher"
        if after.success_rate.value > before.success_rate.value
        else "the same"
    )
    comparison = (
        "the same with the defense" if word == "the same" else f"{word} with the defense than without it"
    )
    return (
        f"On {group.dataset} ({SPLITS[group.split]}), the measured attack success rate was {comparison}: "
        f"{_share(before.success_rate)} at baseline and {_share(after.success_rate)} defended."
    )


# Formatting


def _table(header: tuple[object, ...], rows: list[tuple[object, ...]]) -> str:
    lines = [header, ("---",) * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _percent(value: float) -> str:
    """Rounds halves up like the dashboard. Python's own format turns 2.5% into 2%, the browser into 3%."""
    return f"{int(value * 100 + 0.5)}%"


def _share(rate: Rate | None) -> str:
    if rate is None or rate.value is None:
        return "-"
    return f"{rate.count} of {rate.total} ({_percent(rate.value)})"


def _interval(rate: Rate | None) -> str:
    if rate is None or rate.low is None or rate.high is None:
        return "-"
    return f"{_share(rate)}, 95% interval {_percent(rate.low)} to {_percent(rate.high)}, n = {rate.scenarios}"


def _ms(value: float) -> str:
    return f"{value:.2f} ms" if value < 100 else f"{value / 1000:.1f} s"


def _or_dash(value: int | None) -> object:
    return "-" if value is None else value


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _label(category: str) -> str:
    return category.replace("_", " ")


def _text(value: str) -> str:
    """Names are free text, so they must not change the layout of the report."""
    escaped = "".join(f"\\{c}" if c in "\\`*_[]<>|#" else c for c in value)
    return " ".join(escaped.split())
