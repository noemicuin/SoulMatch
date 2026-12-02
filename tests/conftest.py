import os

# Required config must exist before app modules are imported.
os.environ.setdefault("COOKIE_SECRET", "test-secret")
os.environ.setdefault("REPLY_MODE", "scripted")
os.environ.setdefault("REPLY_JITTER", "false")  # exact delays in tests
# Force, not setdefault: a value already in this process (e.g. leaked from .env
# tooling) must not win in tests.
os.environ["DEFAULT_SPEED_MULTIPLIER"] = "6"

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
    monkeypatch.setenv("PHOENIX_COLLECTOR_ENDPOINT", "")  # never export traces from tests
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    # No test may call the model: a real agent run fails fast and takes the scripted path.
    from app.agents import runner as _runner

    async def _no_network(*args, **kwargs):
        raise RuntimeError("model calls are disabled in tests")

    monkeypatch.setattr(_runner, "_run_agent", _no_network)
    from app.agents import vision as _vision

    def _no_vision(*args, **kwargs):
        raise RuntimeError("model calls are disabled in tests")

    monkeypatch.setattr(_vision, "_call", _no_vision)
    monkeypatch.setenv("REPLY_MODE", "scripted")
    from app import config, models

    config.get_settings.cache_clear()
    monkeypatch.setattr(models, "_engine", None)
    yield
    if models._engine is not None:
        models._engine.dispose()
    config.get_settings.cache_clear()
