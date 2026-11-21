import os

# Required config must exist before app modules are imported.
os.environ.setdefault("COOKIE_SECRET", "test-secret")
os.environ.setdefault("REPLY_MODE", "scripted")

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine


@pytest.fixture
def engine():
    """In-memory SQLite engine. Import app.models before use so tables are registered."""
    try:
        import app.models  # noqa: F401  (registers tables on SQLModel.metadata)
    except ModuleNotFoundError:
        pass
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine):
    with Session(engine) as session:
        yield session


class FakeLLMClient:
    """Deterministic stand-in for the LLM client. Set `fail=True` to simulate failure/timeout."""

    def __init__(self, text: str = "fake llm reply", fail: bool = False):
        self.text = text
        self.fail = fail
        self.calls: list[dict] = []

    def complete(self, system_prompt: str, messages: list[dict], **kwargs) -> str:
        self.calls.append({"system_prompt": system_prompt, "messages": messages, **kwargs})
        if self.fail:
            raise TimeoutError("fake LLM failure")
        return self.text


@pytest.fixture
def fake_llm():
    return FakeLLMClient()


@pytest.fixture
def failing_llm():
    return FakeLLMClient(fail=True)


# Fast, deterministic Hypothesis defaults for the whole suite.
from hypothesis import HealthCheck, settings  # noqa: E402

settings.register_profile(
    "fast", max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
settings.load_profile("fast")


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    """Point the app's global engine at a fresh temp SQLite file for every test."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    from app import config, models

    config.get_settings.cache_clear()
    monkeypatch.setattr(models, "_engine", None)
    yield
    if models._engine is not None:
        models._engine.dispose()
    config.get_settings.cache_clear()
