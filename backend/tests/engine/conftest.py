"""The engine's fixtures: a whole generated world (``build_world(generated=True)``: made-up
players, no EA data) built once per test session in a temporary folder, its teams, and games."""

from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import pytest
from sqlalchemy import Connection, Engine

from cfbcoach.api.session import open_read_only
from cfbcoach.engine import GameSetup, TeamInput, load_teams
from cfbcoach.engine.load import season_of
from cfbcoach.world.build import build_world

WORLD_SEED = 11
# Teams the tests play: four FBS teams from different tiers and two FCS teams.
FBS = ("ohio-state", "michigan", "georgia", "kent-state")
FCS = ("montana-state", "weber-state")


@pytest.fixture(scope="session")
def gen_world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A generated world (138 FBS rosters, the FCS teams), built once per session."""
    folder = tmp_path_factory.mktemp("engine-world")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CFBCOACH_DATA_DIR", str(folder))  # the build's report goes here too
        result = build_world(generated=True, seed=WORLD_SEED, path=folder / "gen.sqlite",
                             force=True, log=lambda _: None)
    assert result.passed
    return result.path


@pytest.fixture(scope="session")
def gen_engine(gen_world: Path) -> Iterator[Engine]:
    engine = open_read_only(gen_world)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(gen_engine: Engine) -> Iterator[Connection]:
    with gen_engine.connect() as c:
        yield c


@pytest.fixture(scope="session")
def teams(gen_engine: Engine) -> dict[str, TeamInput]:
    with gen_engine.connect() as c:
        return load_teams(c, FBS + FCS, season=season_of(c))


class MakeSetup(Protocol):
    def __call__(self, home: str, away: str, seed: int = 1, neutral: bool = False) -> GameSetup:
        ...


@pytest.fixture(scope="session")
def make_setup(teams: dict[str, TeamInput]) -> MakeSetup:
    """A game between two of the session's teams."""
    def make(home: str, away: str, seed: int = 1, neutral: bool = False) -> GameSetup:
        return GameSetup(teams[home], teams[away], f"test-{away}@{home}", seed,
                         neutral=neutral, season=2026)
    return make
