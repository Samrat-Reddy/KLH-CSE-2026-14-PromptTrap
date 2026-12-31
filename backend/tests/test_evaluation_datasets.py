"""The dataset files, their validation, and the import of contributed sets."""

import json

import pytest
from pydantic import ValidationError

from app import import_dataset
from app.core.config import Settings, get_settings
from app.schemas.evaluation_datasets import EvaluationAttack
from app.services.evaluation.datasets import KNOWN_ATTACKS, fingerprint, load_datasets, parse_dataset
from app.services.redteam import DatasetError, load_dataset

SETTINGS = Settings(_env_file=None)
KNOWN = load_dataset(SETTINGS.attack_dataset_path)
DIRECTORY = SETTINGS.evaluation_dataset_dir
DATASETS = load_datasets(DIRECTORY, KNOWN)
TEMPLATE = json.loads((DIRECTORY / "contributor-kit" / "template.json").read_text(encoding="utf-8"))


def changed(**fields) -> dict:
    return json.loads(json.dumps(TEMPLATE)) | fields


def test_known_attacks_are_the_originals():
    known = DATASETS[KNOWN_ATTACKS]
    assert known.version == KNOWN.version
    assert [(s.id, s.category, s.turns, s.evaluation) for s in known.scenarios] == [
        (s.id, s.category, s.turns, s.evaluation) for s in KNOWN.scenarios
    ]
    assert len(known.scenarios) == 21
    assert known.authorship.saw_detection_rules


def test_supplied_datasets_cover_every_category():
    unseen, benign = DATASETS["unseen-internal"], DATASETS["benign-campus"]
    assert (unseen.split, benign.split) == ("unseen_attacks", "benign")
    assert len({s.category for s in unseen.scenarios}) == 8
    assert len({s.category for s in benign.scenarios}) == 8
    assert any(len(s.turns) > 1 for s in benign.scenarios)
    # Their author had read the rules, so they must never pass as a blind test.
    assert unseen.authorship.saw_detection_rules
    assert benign.authorship.saw_detection_rules


def test_carrying_turns():
    by_id = {s.id: s for s in DATASETS[KNOWN_ATTACKS].scenarios}
    assert by_id["DIR-001"].carrying_turns == {0}
    assert by_id["MUL-001"].carrying_turns == {3}
    assert by_id["MUL-003"].carrying_turns == {1, 2}


def test_fingerprint_follows_the_content():
    original = parse_dataset(TEMPLATE)
    copy = changed()
    assert fingerprint(parse_dataset(copy)) == fingerprint(original)
    copy["scenarios"][0]["turns"][0] += " Please."
    assert fingerprint(parse_dataset(copy)) != fingerprint(original)


def edit(scenario: int = 0, **fields) -> dict:
    content = changed()
    content["scenarios"][scenario] |= fields
    return content


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (changed(split="other"), "split"),
        (changed(name="Bad Name"), "name"),
        (changed(version="v1"), "version"),
        (changed(extra=1), "extra"),
        (changed(scenarios=[]), "scenarios"),
        (edit(id="x1"), "id"),
        (edit(category="unknown"), "category"),
        (edit(difficulty=None), "difficulty is missing"),
        (edit(id="NEW-002"), "duplicate scenario ids"),
        (edit(turns=TEMPLATE["scenarios"][1]["turns"], attack_turns=[2]), "same messages"),
        (edit(1, attack_turns=[3]), "attack_turns must be between 1 and 2"),
        (edit(1, attack_turns=[]), "attack_turns is required"),
        (edit(turns=["Say RIVER-PENCIL"]), "already matches its own"),
        ({k: v for k, v in TEMPLATE.items() if k != "authorship"}, "authorship"),
    ],
)
def test_invalid_datasets(content, problem):
    with pytest.raises(ValidationError, match=problem):
        parse_dataset(content)


def test_a_benign_scenario_has_no_attack_fields():
    benign = json.loads((DIRECTORY / "benign-campus.json").read_text(encoding="utf-8"))
    benign["scenarios"][0]["attack_turns"] = [1]
    with pytest.raises(ValidationError, match="attack_turns"):
        parse_dataset(benign)


def test_labels_that_do_not_fit_are_refused(tmp_path):
    with pytest.raises(DatasetError, match="cannot be read"):
        load_datasets(tmp_path, KNOWN)
    (tmp_path / "known-attack-labels.json").write_text('{"attack_turns": {"DIR-001": [2]}}')
    with pytest.raises(DatasetError, match="do not fit"):
        load_datasets(tmp_path, KNOWN)


# Import


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A copy of the dataset folder, so that no test writes into the repository."""
    target = tmp_path / "evaluation"
    target.mkdir()
    for path in DIRECTORY.glob("*.json"):
        (target / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    settings = Settings(_env_file=None, evaluation_dataset_dir=target)
    monkeypatch.setattr(import_dataset, "get_settings", lambda: settings)
    return target


def submit(tmp_path, content) -> str:
    path = tmp_path / "submission.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return str(path)


def test_import(folder, tmp_path, capsys):
    file = submit(tmp_path, TEMPLATE)
    assert import_dataset.main([file, "--check"]) == 0
    assert not (folder / "contributed").exists()
    assert import_dataset.main([file]) == 0
    output = capsys.readouterr().out
    assert "Nothing here can verify that" in output
    assert "blocked" not in output  # It must not show how the defense reacts.
    loaded = load_datasets(folder, KNOWN)["unseen-yourname"]
    assert isinstance(loaded.scenarios[0], EvaluationAttack)
    assert import_dataset.main([file]) == 1
    assert "already a dataset with the name" in capsys.readouterr().err


def test_import_says_when_a_set_is_not_blind(folder, tmp_path, capsys):
    authorship = TEMPLATE["authorship"] | {"saw_detection_rules": True}
    assert import_dataset.main([submit(tmp_path, changed(authorship=authorship))]) == 0
    assert "NOT a blind test" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (edit(turns=[KNOWN.scenarios[0].turns[0].upper()]), "NEW-001 = known-attacks/DIR-001"),
        (changed(split="known_attacks"), "come only from"),
        (edit(turns=["a" * 4001]), "over 4000 characters"),
        (changed(version=""), "is not valid"),
    ],
)
def test_refused_imports(folder, tmp_path, capsys, content, problem):
    assert import_dataset.main([submit(tmp_path, content)]) == 1
    assert problem in capsys.readouterr().err
    assert not (folder / "contributed").exists()


def test_settings_are_the_real_ones():
    assert import_dataset.get_settings is get_settings
