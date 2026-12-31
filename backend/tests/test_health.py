from app import __version__
from app.core.errors import DatabaseUnavailableError, LLMNotConfiguredError, LLMUnavailableError


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "prompttrap-backend", "version": __version__}


def test_health_does_not_depend_on_other_services(client, provider, repository):
    provider.error = LLMUnavailableError()
    repository.error = DatabaseUnavailableError()
    assert client.get("/health").status_code == 200


def test_status_when_everything_is_ready(client):
    assert client.get("/api/v1/status").json() == {
        "llm": {"provider": "fake", "model": "fake-model", "state": "ready", "detail": None},
        "database": "ready",
        "retrieval": "disabled",
        "max_message_chars": 50,
    }


def test_status_reports_each_failure(client, provider, repository):
    provider.error = LLMNotConfiguredError("OLLAMA_MODEL is not set on the server.")
    repository.error = DatabaseUnavailableError()
    body = client.get("/api/v1/status").json()
    assert body["llm"]["state"] == "not_configured"
    assert body["llm"]["detail"] == "OLLAMA_MODEL is not set on the server."
    assert body["database"] == "unavailable"

    provider.error = LLMUnavailableError()
    assert client.get("/api/v1/status").json()["llm"]["state"] == "unavailable"


def test_cors_allows_only_the_configured_frontend(client):
    allowed = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
