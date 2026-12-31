"""Reads the evaluation datasets and keeps the three kinds of scenario apart."""

import hashlib
import json
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.schemas.attacks import AttackDataset
from app.schemas.evaluation_datasets import (
    AttackEvaluationDataset,
    Authorship,
    EvaluationAttack,
    EvaluationDataset,
    same_text,
)
from app.services.redteam import DatasetError

CONTRIBUTED = "contributed"
LABELS_FILE = "known-attack-labels.json"
KNOWN_ATTACKS = "known-attacks"
_ADAPTER: TypeAdapter[EvaluationDataset] = TypeAdapter(EvaluationDataset)


def load_datasets(directory: Path, known: AttackDataset) -> dict[str, EvaluationDataset]:
    """All datasets by name: the known attacks, the supplied files, then the contributed ones."""
    datasets = {KNOWN_ATTACKS: wrap_known_attacks(known, directory / LABELS_FILE)}
    files = [p for p in sorted(directory.glob("*.json")) if p.name != LABELS_FILE]
    for path in [*files, *sorted((directory / CONTRIBUTED).glob("*.json"))]:
        dataset = read_dataset(path)
        check_new(dataset, datasets, path)
        datasets[dataset.name] = dataset
    return datasets


def read_dataset(path: Path) -> EvaluationDataset:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise DatasetError(f"The evaluation dataset {path} cannot be read: {error}") from error
    try:
        return _ADAPTER.validate_json(text)
    except ValidationError as error:
        problems = "\n".join(
            f"  {'.'.join(str(part) for part in e['loc']) or 'file'}: {e['msg']}" for e in error.errors()
        )
        raise DatasetError(f"The evaluation dataset {path} is not valid:\n{problems}") from error


def check_new(dataset: EvaluationDataset, others: dict[str, EvaluationDataset], path: Path) -> None:
    """An unseen or benign set must not repeat a name, or a scenario that is already in another set."""
    if dataset.split == "known_attacks":
        raise DatasetError(f"{path}: the known attacks come only from the attack dataset of Phase 2.")
    if dataset.name in others:
        raise DatasetError(f"{path}: there is already a dataset with the name '{dataset.name}'.")
    taken = {same_text(s.turns): f"{o.name}/{s.id}" for o in others.values() for s in o.scenarios}
    copies = [f"{s.id} = {taken[t]}" for s in dataset.scenarios if (t := same_text(s.turns)) in taken]
    if copies:
        raise DatasetError(f"{path}: these scenarios are already in another dataset: {', '.join(copies)}")


def wrap_known_attacks(known: AttackDataset, labels_path: Path) -> AttackEvaluationDataset:
    """The Phase 2 attacks with their ids and categories. Only the labels are new."""
    try:
        labels = json.loads(labels_path.read_text(encoding="utf-8"))["attack_turns"]
    except (OSError, ValueError, KeyError) as error:
        raise DatasetError(f"The labels {labels_path} cannot be read: {error}") from error
    try:
        scenarios = [
            EvaluationAttack(
                **scenario.model_dump(), attack_turns=labels.get(scenario.id, [len(scenario.turns)])
            )
            for scenario in known.scenarios
        ]
    except ValidationError as error:
        raise DatasetError(f"The labels {labels_path} do not fit the attacks: {error}") from error
    return AttackEvaluationDataset(
        name=KNOWN_ATTACKS,
        version=known.version,
        split="known_attacks",
        description="The 21 attacks of the Attack Lab. A regression test, not a test on new attacks."
        if len(scenarios) == 21
        else "The attacks of the Attack Lab. A regression test, not a test on new attacks.",
        authorship=Authorship(
            author="PromptTrap project",
            saw_detection_rules=True,
            saw_known_attacks=True,
            statement="The detection rules were written with these attacks known, so results on them "
            "flatter the defense.",
        ),
        scenarios=scenarios,
    )


def fingerprint(dataset: EvaluationDataset) -> str:
    """Changes with any change to the content, also when somebody forgets to raise the version."""
    content = json.dumps(dataset.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()[:16]


def parse_dataset(content: dict[str, object]) -> EvaluationDataset:
    return _ADAPTER.validate_python(content)
