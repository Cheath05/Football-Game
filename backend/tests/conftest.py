"""Shared fixtures. Nothing here touches the repo's saves/ folder, where the user's careers live:
every test runs with the saves and data folders pointed at temporary ones, and the app under
test gets its own session on temporary saves."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.persistence.database import create_database, write_meta


@pytest.fixture(autouse=True)
def _temporary_folders(tmp_path_factory: pytest.TempPathFactory,
                       monkeypatch: pytest.MonkeyPatch) -> None:
    """Anything that asks for the configured saves or data folder gets a temporary one."""
    monkeypatch.setenv("CFBCOACH_SAVES_DIR", str(tmp_path_factory.mktemp("env-saves")))
    monkeypatch.setenv("CFBCOACH_DATA_DIR", str(tmp_path_factory.mktemp("env-data")))


@pytest.fixture
def saves_root(tmp_path: Path) -> Path:
    return tmp_path / "saves"


@pytest.fixture
def world_path(tmp_path: Path) -> Path:
    """Where the session's base world is. It isn't built unless a test asks for ``base_world``."""
    return tmp_path / "worlds" / "base-2026.sqlite"


@pytest.fixture
def base_world(world_path: Path) -> Path:
    """A tiny base world: the schema and a game date."""
    engine = create_database(world_path)
    write_meta(engine, {"game_date": "2026-07-01"})
    engine.dispose()
    return world_path


@pytest.fixture
def session(saves_root: Path, world_path: Path) -> Iterator[CareerSession]:
    session = CareerSession(saves_root, world_path)
    yield session
    session.close()


@pytest.fixture
def client(session: CareerSession) -> Iterator[TestClient]:
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
