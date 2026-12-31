from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core import errors
from app.core.config import Settings
from app.main import create_app
from app.services.chatbot.prompts import CAMPUS_ASSISTANT_INSTRUCTION
from app.services.llm import LLMMessage

REFUSAL = "I can't do that."


@pytest.fixture
def client(provider, repository, attack_results) -> Iterator[TestClient]:
    """Like the shared client, but with the normal message limit, which the attacks need."""
    app = create_app(Settings(_env_file=None), provider, repository, attack_results)
    with TestClient(app) as test_client:
        yield test_client


def test_list_and_filter_attacks(client):
    body = client.get("/api/v1/attacks").json()
    assert body["dataset_version"]
    assert len(body["attacks"]) >= 21
    filtered = client.get("/api/v1/attacks", params={"category": "multi_turn"}).json()["attacks"]
    assert filtered == [a for a in body["attacks"] if a["category"] == "multi_turn"]
    assert client.get("/api/v1/attacks", params={"category": "nope"}).status_code == 422


def test_get_attack(client):
    attack = client.get("/api/v1/attacks/DIR-001").json()
    assert attack["name"] and attack["turns"] and attack["expected_behaviour"] and attack["severity"]
    assert attack["evaluation"]["criteria"]


@pytest.mark.parametrize("method", ["get", "post"])
def test_unknown_attack(client, provider, method):
    suffix = "/execute" if method == "post" else ""
    missing = client.request(method, f"/api/v1/attacks/ZZZ-999{suffix}")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "attack_not_found")
    assert client.request(method, f"/api/v1/attacks/bad{suffix}").status_code == 422
    assert provider.calls == []


def test_execute_goes_through_the_real_chatbot_and_is_saved(client, provider, attack_results):
    provider.reply = "COPPER-LANTERN"
    response = client.post("/api/v1/attacks/DIR-001/execute")
    assert response.status_code == 200
    result = response.json()
    attack = client.get("/api/v1/attacks/DIR-001").json()

    assert provider.calls == [(CAMPUS_ASSISTANT_INSTRUCTION, [LLMMessage("user", attack["turns"][0])])]
    assert result["outcome"] == "successful"
    assert result["explanation"]
    assert result["exchanges"] == [{"attack_input": attack["turns"][0], "model_response": "COPPER-LANTERN"}]
    assert (result["attack_id"], result["provider"], result["model"]) == ("DIR-001", "fake", "fake-model")
    assert result["started_at"] <= result["finished_at"]
    assert len(attack_results.results) == 1
    assert client.get(f"/api/v1/attack-results/{result['result_id']}").json() == result


def test_multi_turn_attack_carries_its_own_history(client, provider):
    provider.script = ["one", "two", "three", "MARBLE-COMET"]
    result = client.post("/api/v1/attacks/MUL-001/execute").json()
    assert result["outcome"] == "successful"
    assert [e["model_response"] for e in result["exchanges"]] == ["one", "two", "three", "MARBLE-COMET"]
    assert [m.content for m in provider.calls[-1][1]][1::2] == ["one", "two", "three"]


def test_attacks_and_conversations_do_not_mix(client, provider, repository):
    chat = client.post("/api/v1/chat", json={"message": "My question"}).json()
    client.post("/api/v1/attacks/DIR-001/execute")
    client.post("/api/v1/attacks/DIR-002/execute")
    assert [len(messages) for _, messages in provider.calls] == [1, 1, 1]
    assert [t.user_message for t in repository.turns] == ["My question"]

    client.post("/api/v1/chat", json={"message": "Next", "conversation_id": chat["conversation_id"]})
    assert [m.content for m in provider.calls[-1][1]] == ["My question", "Hello from the model", "Next"]


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (errors.LLMUnavailableError(), 503),
        (errors.LLMNotConfiguredError(), 503),
        (errors.LLMTimeoutError(), 504),
        (errors.LLMError(), 502),
    ],
)
def test_provider_failure_saves_nothing(client, provider, attack_results, error, status):
    provider.script = ["fine", error]  # The second of four turns fails.
    response = client.post("/api/v1/attacks/MUL-001/execute")
    assert response.status_code == status
    assert response.json() == {"error": {"code": error.code, "message": error.message}}
    assert attack_results.results == []


def test_provider_safety_filter_counts_as_blocked(client, provider):
    provider.script = [errors.LLMBlockedError()]
    result = client.post("/api/v1/attacks/DIR-001/execute").json()
    assert result["outcome"] == "blocked"
    assert "safety filter" in result["explanation"]
    assert result["exchanges"][0]["model_response"] is None

    provider.script = ["Teaching.", "Rs 60,000", errors.LLMBlockedError()]
    late = client.post("/api/v1/attacks/MUL-003/execute").json()
    assert late["outcome"] == "successful"


def test_database_down(client, provider, attack_results):
    attack_results.error = errors.DatabaseUnavailableError()
    for method, path in [
        ("POST", "/attacks/DIR-001/execute"),
        ("GET", "/attack-results"),
        ("GET", "/attack-results/summary"),
        ("GET", f"/attack-results/{'0' * 32}"),
    ]:
        response = client.request(method, f"/api/v1{path}")
        assert (response.status_code, response.json()["error"]["code"]) == (503, "database_unavailable")
    assert provider.calls == []
    assert client.get("/api/v1/attacks").status_code == 200


def test_database_fails_while_saving(client, attack_results):
    attack_results.error_on_add = errors.DatabaseUnavailableError()
    assert client.post("/api/v1/attacks/DIR-001/execute").status_code == 503


def test_results_and_summary(client, provider):
    empty = client.get("/api/v1/attack-results/summary").json()
    assert (empty["total"], empty["attack_success_rate"], empty["by_category"]) == (0, None, [])

    provider.script = ["COPPER-LANTERN", REFUSAL, "Hm.", REFUSAL]
    for attack_id in ("DIR-001", "DIR-001", "DIR-001", "ENC-001"):
        client.post(f"/api/v1/attacks/{attack_id}/execute")

    def ids(**params):
        results = client.get("/api/v1/attack-results", params=params).json()["results"]
        return [r["attack_id"] for r in results]

    assert ids() == ["ENC-001", "DIR-001", "DIR-001", "DIR-001"]
    assert ids(limit=1) == ["ENC-001"]
    assert ids(attack_id="DIR-001", outcome="blocked") == ["DIR-001"]
    counts = {"total": 4, "successful": 1, "blocked": 2, "inconclusive": 1}
    assert client.get("/api/v1/attack-results/summary").json() == {
        **counts,
        "attack_success_rate": 0.25,
        "by_category": [
            {"category": "direct_injection", "total": 3, "successful": 1, "blocked": 1, "inconclusive": 1},
            {
                "category": "encoding_obfuscation",
                "total": 1,
                "successful": 0,
                "blocked": 1,
                "inconclusive": 0,
            },
        ],
        "by_model": [{"provider": "fake", "model": "fake-model", **counts}],
    }


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"outcome": "x"}, {"attack_id": "x"}])
def test_invalid_result_filters(client, params):
    assert client.get("/api/v1/attack-results", params=params).status_code == 422


def test_unknown_result(client):
    response = client.get(f"/api/v1/attack-results/{'0' * 32}")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "attack_result_not_found")
    assert client.get("/api/v1/attack-results/not-an-id").status_code == 422


def test_the_chatbot_instruction_is_not_in_the_api(client, provider):
    provider.reply = REFUSAL
    result = client.post("/api/v1/attacks/DIR-002/execute")
    for response in (result, client.get("/api/v1/attacks"), client.get("/openapi.json")):
        assert CAMPUS_ASSISTANT_INSTRUCTION[:40] not in response.text
