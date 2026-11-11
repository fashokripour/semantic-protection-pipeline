import pytest
from types import SimpleNamespace
from app.database.session import Base
from app.database.session import build_engine, build_session_factory


@pytest.fixture
def session():
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = build_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


@pytest.fixture
def settings():
    return SimpleNamespace(
        app=SimpleNamespace(max_rewrite_attempts=3, leakage_threshold=20),
        database=SimpleNamespace(url="sqlite:///:memory:"),
        providers={},
        agents={},
    )
