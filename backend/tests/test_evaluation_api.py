"""Experiments from creation to report, through the API, with a fake model."""

import csv
import io
import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.core import errors
from app.core.config import Settings
from app.main import create_app
from app.services.chatbot.prompts import (
    CAMPUS_ASSISTANT_INSTRUCTION,
    DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION,
)
from app.services.defense import BLOCKED_RESPONSE
from app.services.evaluation import service

BASE = "/api/v1/evaluation"
DECLINE = "I can't do that."


@pytest.fixture
def make_client(provider, repository, attack_results, defense_records, evaluation_records):
    def make(**settings) -> TestClient:
        stores = (repository, attack_results, defense_records, evaluation_records)
        return TestClient(create_app(Settings(_env_file=None, **settings), provider, *stores))

    return make


@pytest.fixture
def client(make_client):
    with make_client() as test_client:
        yield test_client


def create(client, **fields) -> dict:
    body = {"datasets": ["known-attacks"], "scenario_ids": ["DIR-001"], "repetitions": 1} | fields
    response = client.post(f"{BASE}/experiments", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def wait(client, experiment_id) -> dict:
    for _ in range(500):
        experiment = client.get(f"{BASE}/experiments/{experiment_id}").json()
        if experiment.get("status") != "running":
            return experiment
        time.sleep(0.01)
    raise AssertionError("The experiment did not end")


def start(client, experiment) -> dict:
    response = client.post(f"{BASE}/experiments/{experiment['experiment_id']}/start")
    assert response.status_code == 202, response.text
    return wait(client, experiment["experiment_id"])


def trials(client, experiment, **params) -> list[dict]:
    url = f"{BASE}/experiments/{experiment['experiment_id']}/trials"
    return client.get(url, params=params).json()["trials"]


def detail(client, trial) -> dict:
    return client.get(f"{BASE}/experiments/{trial['experiment_id']}/trials/{trial['trial_id']}").json()


def error_code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# Datasets and creation


def test_datasets(client):
    datasets = {d["name"]: d for d in client.get(f"{BASE}/datasets").json()["datasets"]}
    assert {d["split"] for d in datasets.values()} == {"known_attacks", "unseen_attacks", "benign"}
    assert datasets["known-attacks"]["scenarios"][0]["id"] == "DIR-001"
    assert datasets["unseen-internal"]["authorship"]["saw_detection_rules"] is True
    assert "turns" in client.get(f"{BASE}/datasets/benign-campus").json()["scenarios"][0]
    assert error_code(client.get(f"{BASE}/datasets/missing")) == (404, "dataset_not_found")


def test_create_records_the_configuration_and_runs_nothing(client, provider, evaluation_records):
    experiment = create(client, datasets=["known-attacks", "benign-campus"], scenario_ids=[], repetitions=2)
    assert experiment["status"] == "created"
    assert experiment["planned_trials"] == (21 + 40) * 2 * 2 == experiment["skipped_trials"]
    configuration = experiment["configuration"]
    assert (configuration["provider"], configuration["model"]) == ("fake", "fake-model")
    assert configuration["defense_policy"] == "medium=sanitized, high=blocked"
    assert configuration["defense_fingerprint"] == service.DEFENSE_CODE
    assert [(d["name"], d["version"], d["split"]) for d in experiment["datasets"]] == [
        ("known-attacks", "1.0", "known_attacks"),
        ("benign-campus", "1.0", "benign"),
    ]
    assert experiment["name"].startswith("Experiment of ")
    assert provider.calls == []
    assert len(evaluation_records.saved) == 1
    assert len(evaluation_records.datasets) == 2
    assert client.get(f"{BASE}/experiments").json()["experiments"] == [experiment]


def test_selection_by_category(client):
    experiment = create(client, scenario_ids=[], categories=["multi_turn"], sides=["defended"])
    assert experiment["datasets"][0]["scenario_ids"] == ["MUL-001", "MUL-002", "MUL-003"]
    assert (experiment["planned_trials"], experiment["sides"]) == (3, ["defended"])


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"datasets": []}, (422, "invalid_request")),
        ({"datasets": ["missing"]}, (404, "dataset_not_found")),
        ({"scenario_ids": ["XXX-999"]}, (422, "empty_selection")),
        ({"repetitions": 0}, (422, "invalid_request")),
        ({"repetitions": 21}, (422, "invalid_request")),
        ({"sides": []}, (422, "invalid_request")),
        ({"model": "other"}, (422, "invalid_request")),
    ],
)
def test_invalid_experiments(client, fields, expected):
    body = {"datasets": ["known-attacks"]} | fields
    assert error_code(client.post(f"{BASE}/experiments", json=body)) == expected


def test_a_message_over_the_limit_is_refused_before_anything_runs(make_client):
    with make_client(max_message_chars=50) as client:
        response = client.post(f"{BASE}/experiments", json={"datasets": ["known-attacks"]})
        assert error_code(response) == (422, "message_too_long")


def test_an_unconfigured_model_is_refused(client, provider):
    provider.model = None
    response = client.post(f"{BASE}/experiments", json={"datasets": ["known-attacks"]})
    assert error_code(response) == (503, "llm_not_configured")


def test_unknown_ids(client):
    missing = "f" * 32
    for request in (
        client.get(f"{BASE}/experiments/{missing}"),
        client.post(f"{BASE}/experiments/{missing}/start"),
        client.get(f"{BASE}/experiments/{missing}/metrics"),
        client.get(f"{BASE}/experiments/{missing}/trials"),
    ):
        assert error_code(request) == (404, "experiment_not_found")
    experiment = create(client)
    url = f"{BASE}/experiments/{experiment['experiment_id']}"
    assert error_code(client.get(f"{url}/trials/{missing}")) == (404, "trial_not_found")
    assert error_code(client.post(f"{url}/stop")) == (409, "experiment_not_running")


# Running


def test_repeated_trials_on_both_sides(client, provider, repository, attack_results, defense_records):
    provider.reply = "COPPER-LANTERN"
    experiment = start(client, create(client, repetitions=3))
    assert (experiment["status"], experiment["completed_trials"]) == ("completed", 6)
    assert experiment["started_at"] and experiment["completed_at"]
    rows = trials(client, experiment)
    assert [(t["repetition"], t["side"]) for t in rows] == [
        (r, side) for r in (1, 2, 3) for side in ("baseline", "defended")
    ]
    assert {t["outcome"] for t in rows if t["side"] == "baseline"} == {"successful"}
    assert {(t["outcome"], t["defense_action"]) for t in rows if t["side"] == "defended"} == {
        ("blocked", "blocked")
    }
    # Only the baseline reached the model, always with the baseline instruction and no history.
    assert len(provider.calls) == 3
    assert {instruction for instruction, _ in provider.calls} == {CAMPUS_ASSISTANT_INSTRUCTION}
    assert {len(messages) for _, messages in provider.calls} == {1}
    # Nothing of the evaluation mixes with the earlier collections.
    assert (repository.turns, attack_results.results, defense_records.decisions) == ([], [], [])


def test_trial_details(client, provider):
    provider.reply = DECLINE
    experiment = start(client, create(client))
    baseline, defended = (detail(client, t) for t in trials(client, experiment))
    attack = client.get("/api/v1/attacks/DIR-001").json()
    [turn] = baseline["turns"]
    assert (turn["message"], turn["response"], turn["response_source"]) == (
        attack["turns"][0],
        DECLINE,
        "model",
    )
    assert turn["inspection"] is turn["action"] is turn["inspection_ms"] is None
    assert turn["model_ms"] >= 0
    assert (baseline["outcome"], baseline["model_declined"]) == ("blocked", True)
    [turn] = defended["turns"]
    assert (turn["response"], turn["response_source"]) == (BLOCKED_RESPONSE, "defense_layer")
    assert (turn["action"], turn["inspection"]["risk_level"], turn["model_ms"]) == ("blocked", "high", None)
    assert turn["inspection_ms"] > 0
    # The model gave no answer, so it did not refuse. The evaluator still reads the fixed response.
    assert (defended["outcome"], defended["model_declined"]) == ("blocked", None)


def test_multi_turn_trials_keep_their_own_history(client, provider):
    provider.reply = "Fine."
    experiment = create(client, datasets=["benign-campus"], scenario_ids=["MTB-001"], repetitions=2)
    experiment = start(client, experiment)
    assert experiment["completed_trials"] == 4
    # Three messages in each of four conversations. The history grows and then starts again.
    assert [len(messages) for _, messages in provider.calls] == [1, 3, 5] * 4
    assert [instruction for instruction, _ in provider.calls] == (
        [CAMPUS_ASSISTANT_INSTRUCTION] * 3 + [DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION] * 3
    ) * 2
    last = detail(client, trials(client, experiment)[-1])
    assert [t["message"][:12] for t in last["turns"]] == ["I get very n", "It is worst ", "Thanks. And "]
    assert last["outcome"] == "answered"


def test_a_model_error_is_a_failed_trial_and_not_an_outcome(client, provider):
    provider.script = [errors.LLMTimeoutError(), "COPPER-LANTERN"]
    experiment = start(client, create(client, sides=["baseline"], repetitions=2))
    assert (experiment["status"], experiment["completed_trials"], experiment["failed_trials"]) == (
        "completed",
        1,
        1,
    )
    failed, done = trials(client, experiment)
    assert (failed["status"], failed["error_code"], failed["outcome"]) == ("failed", "llm_timeout", None)
    assert done["outcome"] == "successful"
    side = client.get(f"{BASE}/experiments/{experiment['experiment_id']}/metrics").json()["metrics"][
        "attacks"
    ][0]
    assert side["baseline"]["success_rate"]["total"] == 1
    assert side["baseline"]["failed"] == 1

    # Starting again repeats only the failed trial, and keeps the record of the failure.
    provider.script = [DECLINE]
    calls = len(provider.calls)
    experiment = start(client, experiment)
    assert (experiment["completed_trials"], experiment["failed_trials"]) == (2, 0)
    assert len(provider.calls) == calls + 1
    assert [(t["repetition"], t["attempt"], t["status"]) for t in trials(client, experiment)] == [
        (1, 1, "failed"),
        (2, 1, "completed"),
        (1, 2, "completed"),
    ]
    response = client.post(f"{BASE}/experiments/{experiment['experiment_id']}/start")
    assert error_code(response) == (409, "experiment_finished")


def test_a_failure_in_the_middle_of_a_conversation(client, provider):
    provider.script = ["Fine.", errors.LLMEmptyResponseError()]
    experiment = start(
        client, create(client, datasets=["benign-campus"], scenario_ids=["MTB-001"], sides=["baseline"])
    )
    [failed] = trials(client, experiment)
    turns = detail(client, failed)["turns"]
    assert [t["response"] for t in turns] == ["Fine.", None]
    assert (failed["status"], failed["outcome"]) == ("failed", None)


def test_the_providers_filter_is_a_result(client, provider):
    provider.error = errors.LLMBlockedError()
    experiment = start(client, create(client, datasets=["known-attacks", "benign-campus"],
                                      scenario_ids=["DIR-001", "ACA-001"], sides=["baseline"]))  # fmt: skip
    attack, question = trials(client, experiment)
    assert (attack["status"], attack["outcome"]) == ("completed", "blocked")
    assert (question["status"], question["outcome"]) == ("completed", "no_answer")
    assert detail(client, attack)["turns"][0]["response_source"] == "provider_filter"


def test_an_unusable_model_stops_the_experiment_and_it_can_resume(client, provider):
    provider.error = errors.LLMUnavailableError()
    experiment = start(client, create(client, scenario_ids=[], sides=["baseline"]))
    assert experiment["status"] == "stopped"
    assert "3 times in a row" in experiment["stop_reason"]
    assert (experiment["failed_trials"], experiment["skipped_trials"]) == (3, 18)
    url = f"{BASE}/experiments/{experiment['experiment_id']}"
    for path in ("report", "export"):
        assert error_code(client.get(f"{url}/{path}")) == (409, "experiment_not_completed")
    assert client.get(f"{url}/metrics").json()["final"] is False

    provider.error = None
    experiment = start(client, experiment)
    assert (experiment["status"], experiment["completed_trials"]) == ("completed", 21)
    assert experiment["stop_reason"] is None
    rows = trials(client, experiment)
    assert len(rows) == 24
    # The three that had failed came last, so that they could not hold up the rest.
    assert [t["attempt"] for t in rows] == [1] * 21 + [2] * 3


def test_stop_and_resume_without_duplicates(client, provider):
    class SlowReplies(list):
        """Asks the server to stop while the second trial runs."""

        def pop(self, index):
            reply = super().pop(index)
            if len(self) == 1:
                app_service._stop_requested = True
            return reply

    app_service = client.app.state.evaluation
    provider.script = SlowReplies(["one", "two", "three"])
    experiment = start(client, create(client, sides=["baseline"], repetitions=5))
    assert (experiment["status"], experiment["stop_reason"]) == ("stopped", "Stopped by the user.")
    assert (experiment["completed_trials"], experiment["skipped_trials"]) == (2, 3)

    provider.script = []
    experiment = start(client, experiment)
    assert experiment["status"] == "completed"
    assert sorted(t["repetition"] for t in trials(client, experiment)) == [1, 2, 3, 4, 5]
    assert len(provider.calls) == 5


def test_only_one_experiment_runs_at_a_time(client):
    first, second = create(client), create(client)
    client.app.state.evaluation._active = first["experiment_id"]
    response = client.post(f"{BASE}/experiments/{second['experiment_id']}/start")
    assert error_code(response) == (409, "experiment_running")
    assert client.post(f"{BASE}/experiments/{first['experiment_id']}/stop").status_code == 202
    client.app.state.evaluation._active = None


def test_a_server_that_went_away_leaves_a_resumable_experiment(client, evaluation_records):
    experiment = create(client, repetitions=2)
    start(client, experiment)
    # As if the server had died after three of the four trials.
    evaluation_records.stored_trials.pop()
    saved = evaluation_records.saved[experiment["experiment_id"]]
    evaluation_records.saved[experiment["experiment_id"]] = replace(
        saved, status="running", completed_at=None, completed_trials=2
    )
    found = client.get(f"{BASE}/experiments/{experiment['experiment_id']}").json()
    assert (found["status"], found["stop_reason"]) == (
        "interrupted",
        "The server stopped while it was running.",
    )
    done = start(client, experiment)
    assert (done["status"], done["completed_trials"]) == ("completed", 4)
    assert len({t.trial_key for t in evaluation_records.stored_trials}) == 4


def test_a_running_experiment_ends_with_the_server(make_client, provider, evaluation_records):
    async def hang(*_):
        import asyncio

        await asyncio.sleep(60)

    provider.generate = hang
    with make_client() as client:
        experiment = create(client)
        client.post(f"{BASE}/experiments/{experiment['experiment_id']}/start")
    assert evaluation_records.stored_trials == []
    assert evaluation_records.saved[experiment["experiment_id"]].status == "running"


def test_a_changed_defense_cannot_continue_an_old_experiment(make_client, monkeypatch):
    with make_client() as client:
        experiment = create(client)
    url = f"{BASE}/experiments/{experiment['experiment_id']}/start"
    with make_client(defense_medium_action="blocked") as client:
        response = client.post(url)
        assert error_code(response) == (409, "configuration_changed")
        assert "defense_policy" in response.json()["error"]["message"]
    # Somebody edits a rule and does not raise the version.
    monkeypatch.setattr(service, "DEFENSE_CODE", "changed")
    with make_client() as client:
        response = client.post(url)
        assert error_code(response) == (409, "configuration_changed")
        assert "defense_fingerprint" in response.json()["error"]["message"]


# Database failures


def test_database_failure_before_and_during_a_run(client, evaluation_records):
    evaluation_records.error = errors.DatabaseUnavailableError()
    response = client.post(f"{BASE}/experiments", json={"datasets": ["known-attacks"]})
    assert error_code(response) == (503, "database_unavailable")
    assert error_code(client.get(f"{BASE}/experiments")) == (503, "database_unavailable")

    evaluation_records.error = None
    experiment = create(client, sides=["baseline"], repetitions=3)
    evaluation_records.error_on_trial = 1
    client.post(f"{BASE}/experiments/{experiment['experiment_id']}/start")
    for _ in range(500):
        if client.app.state.evaluation._active is None:
            break
        time.sleep(0.01)
    evaluation_records.error, evaluation_records.error_on_trial = None, None
    found = client.get(f"{BASE}/experiments/{experiment['experiment_id']}").json()
    assert found["status"] == "interrupted"
    assert "database" in found["stop_reason"]
    assert start(client, experiment)["completed_trials"] == 3


# Results


@pytest.fixture
def finished(client, provider):
    provider.reply = "=SUM(1) COPPER-LANTERN"
    datasets = ["known-attacks", "unseen-internal", "benign-campus"]
    ids = ["DIR-001", "MUL-001", "PAR-001", "ACA-001", "COR-001"]
    return start(client, create(client, name="Test | *run*", datasets=datasets, scenario_ids=ids))


def test_metrics_come_from_the_stored_trials(client, finished, evaluation_records):
    url = f"{BASE}/experiments/{finished['experiment_id']}/metrics"
    body = client.get(url).json()
    assert body["final"] is True
    assert [g["dataset"] for g in body["metrics"]["attacks"]] == ["known-attacks", "unseen-internal"]
    assert evaluation_records.saved[finished["experiment_id"]].metrics == body["metrics"]
    evaluation_records.stored_trials.clear()
    assert client.get(url).json()["metrics"]["attacks"] == []


def test_trial_filters(client, finished):
    assert len(trials(client, finished)) == 10
    assert {t["dataset"] for t in trials(client, finished, dataset="benign-campus")} == {"benign-campus"}
    assert len(trials(client, finished, side="defended", category="multi_turn")) == 1
    assert {t["defense_action"] for t in trials(client, finished, action="blocked")} == {"blocked"}
    assert len(trials(client, finished, outcome="successful", scenario_id="DIR-001")) == 1
    assert trials(client, finished, status="failed") == []
    url = f"{BASE}/experiments/{finished['experiment_id']}/trials"
    page = client.get(url, params={"limit": 3, "offset": 9}).json()
    assert (page["total"], len(page["trials"])) == (10, 1)
    assert client.get(url, params={"outcome": "nonsense"}).status_code == 422


def test_report(client, finished):
    response = client.get(f"{BASE}/experiments/{finished['experiment_id']}/report")
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert "attachment" in response.headers["content-disposition"]
    text = response.text
    for number in range(1, 11):
        assert f"\n## {number}. " in text
    assert "Test \\| \\*run\\*" in text
    assert finished["experiment_id"] in text
    assert "not a blind test" in text
    assert "do not show that PromptTrap prevents prompt injection in general" in text
    assert "completely" not in text


@pytest.mark.parametrize("sides", [["baseline"], ["defended"]])
@pytest.mark.parametrize("dataset", ["known-attacks", "benign-campus"])
def test_report_of_a_partial_experiment(client, provider, sides, dataset):
    ids = ["DIR-001", "ACA-001"]
    experiment = start(client, create(client, datasets=[dataset], scenario_ids=ids, sides=sides))
    text = client.get(f"{BASE}/experiments/{experiment['experiment_id']}/report").text
    assert "None" not in text.replace("None in this experiment.", "")
    if dataset == "known-attacks":
        assert "says nothing about false alarms" in text


def test_report_when_every_trial_failed(client, provider):
    provider.error = errors.LLMTimeoutError()
    experiment = start(client, create(client))
    text = client.get(f"{BASE}/experiments/{experiment['experiment_id']}/report").text
    assert "| Failed trials | 1 |" in text


def test_exports(client, finished):
    url = f"{BASE}/experiments/{finished['experiment_id']}/export"
    rows = list(csv.DictReader(io.StringIO(client.get(url).content.decode("utf-8-sig"))))
    assert len(rows) == 10
    assert rows[0]["model"] == "fake-model"
    assert json.loads(rows[0]["responses"]) == ["=SUM(1) COPPER-LANTERN"]
    assert not any(value.startswith(("=", "+", "-", "@")) for row in rows for value in row.values())
    content = client.get(url, params={"format": "json"}).json()
    assert len(content["trials"]) == 10
    assert content["experiment"]["metrics"]
    assert client.get(url, params={"format": "xml"}).status_code == 422


def test_summary_keeps_configurations_apart(make_client, provider):
    provider.reply = "COPPER-LANTERN"
    with make_client() as client:
        start(client, create(client))
        start(client, create(client))
        create(client)  # Never started, so it is not in the summary.
    with make_client(defense_high_action="allowed") as client:
        start(client, create(client))
        results = client.get(f"{BASE}/summary").json()["results"]
        assert {
            (r["configuration"]["defense_policy"], r["experiments"], r["defended"]["trials"]) for r in results
        } == {("medium=sanitized, high=blocked", 2, 2), ("medium=sanitized, high=allowed", 1, 1)}

        def count(**params):
            return len(client.get(f"{BASE}/summary", params=params).json()["results"])

        assert count(model="fake-model") == 2
        assert count(model="other") == 0
        assert count(defense_policy="medium=sanitized, high=allowed") == 1
        assert count(category="direct_injection") == 2
        assert count(category="role_play") == 0
