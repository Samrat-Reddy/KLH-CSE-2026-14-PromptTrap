from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.doubles import FakeProvider, InMemoryAttackResults, InMemoryRepository


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own environment variables out of the tests."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, max_message_chars=50, cors_origins="http://localhost:5173")


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def repository() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def attack_results() -> InMemoryAttackResults:
    return InMemoryAttackResults()


@pytest.fixture
def client(
    settings: Settings,
    provider: FakeProvider,
    repository: InMemoryRepository,
    attack_results: InMemoryAttackResults,
) -> Iterator[TestClient]:
    with TestClient(create_app(settings, provider, repository, attack_results)) as test_client:
        yield test_client
