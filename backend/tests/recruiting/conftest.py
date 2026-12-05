"""Recruiting's fixtures: a generated world (built once per run, in a temporary folder), careers
started on it with a small fake simulator (scores from prestige and the game key: recruiting
never needs the engine), and a career whose class has been recruited through signing day.

The helpers are fixtures (``fake_sim``, ``new_career``) rather than imports, so this folder's
conftest never clashes with career/'s.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import Connection, Engine, select

from cfbcoach.career.new import start_career
from cfbcoach.career.sim import Coordinators, Depth, Plan, Playbooks, Played
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager
from cfbcoach.persistence.schema import player, team
from cfbcoach.recruiting import hooks
from cfbcoach.world.build import build_world

USER = "ohio-state"
SEED = 20270203


@dataclass(frozen=True)
class _Team:
    key: str
    strength: float


class FakeSim:
    """Plays a game from the teams' prestige (no box scores, no injuries)."""

    def load_teams(self, conn: Connection, keys: Iterable[str], *, season: int,
                   unavailable: frozenset[int], playbooks: Mapping[str, Playbooks],
                   depth: Mapping[str, Depth] | None = None,
                   plans: Mapping[str, Plan] | None = None,
                   coordinators: Mapping[str, Coordinators] | None = None,
                   ) -> Mapping[str, object]:
        rows = conn.execute(select(team.c.key, team.c.prestige)
                            .where(team.c.key.in_(list(keys)))).all()
        return {r.key: _Team(r.key, float(r.prestige)) for r in rows}

    def _score(self, key: str, seed: int, edge: float) -> tuple[int, int]:
        rng = derive_random(seed, "fake-game", key)
        home = max(0, 10 + randint(rng, 0, 28) + round(edge))
        away = max(0, 10 + randint(rng, 0, 28))
        return (home + 3, away) if home == away else (home, away)

    def play(self, home: object, away: object, *, key: str, seed: int, season: int,
             neutral: bool, keep_report: bool) -> Played:
        h, a = cast(_Team, home), cast(_Team, away)
        hp, ap = self._score(key, seed, (h.strength - a.strength) / 4 + (0 if neutral else 3))
        return Played(home=hp, away=ap, overtimes=0, periods=(_quarters(hp), _quarters(ap)))

    def play_fast(self, home_key: str, away_key: str, *, home_rating: float,
                  away_rating: float, key: str, seed: int, neutral: bool) -> Played:
        hp, ap = self._score(key, seed, (home_rating - away_rating) / 3)
        return Played(home=hp, away=ap, overtimes=0, periods=(_quarters(hp), _quarters(ap)))

    def default_playbooks(self, conn: Connection, keys: Iterable[str], *,
                          season: int) -> dict[str, tuple[str, str]]:
        return {k: ("air-raid", "4-3") for k in keys}

    def auto_depth(self, conn: Connection, key: str, *, season: int) -> dict[str, list[int]]:
        tid = conn.execute(select(team.c.id).where(team.c.key == key)).scalar()
        chart: dict[str, list[int]] = defaultdict(list)
        for pid, pos in conn.execute(select(player.c.id, player.c.position).where(
                player.c.team_id == tid, player.c.status == "active")
                .order_by(player.c.overall.desc(), player.c.id)):
            chart[pos].append(pid)
        chart["KR"], chart["PR"] = chart["WR"][2:3], chart["WR"][2:3]
        return dict(chart)

    def playbook_scores(self, conn: Connection, keys: Iterable[str], *, season: int
                        ) -> dict[str, tuple[dict[str, float], dict[str, float]]]:
        return {k: ({"air-raid": 0.2, "spread-rpo": 0.1}, {"4-3": 0.1, "3-4": 0.0})
                for k in keys}


def _quarters(points: int) -> tuple[int, ...]:
    q = [points // 4] * 4
    q[3] += points - sum(q)
    return tuple(q)


@pytest.fixture(scope="session")
def recruiting_world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("recruiting-world")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CFBCOACH_DATA_DIR", str(folder))
        build_world(generated=True, path=folder / "base-2026.sqlite", log=lambda _line: None)
    return folder / "base-2026.sqlite"


@pytest.fixture
def fake_sim() -> FakeSim:
    return FakeSim()


def _open_copy(world: Path, folder: Path) -> Engine:
    working = SaveManager(folder).new_career(1, world)
    engine = open_database(working)
    migrate(engine)
    check_schema(engine)
    return engine


def _start(world: Path, folder: Path, team_key: str = USER, seed: int = SEED) -> Engine:
    engine = _open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=team_key, coach="Test Coach", seed=seed,
                     sim=FakeSim())
        conn.commit()
    return engine


@pytest.fixture
def new_career(recruiting_world: Path, tmp_path: Path) -> Iterator[Callable[..., Engine]]:
    """Starts careers on copies of the world: ``new_career(team=..., seed=...)``."""
    engines: list[Engine] = []

    def make(team_key: str = USER, seed: int = SEED) -> Engine:
        engine = _start(recruiting_world, tmp_path / f"saves-{len(engines)}", team_key, seed)
        engines.append(engine)
        return engine

    yield make
    for engine in engines:
        engine.dispose()


@pytest.fixture
def career(new_career: Callable[..., Engine]) -> Engine:
    return new_career()


@pytest.fixture(scope="module")
def signed_class(recruiting_world: Path, tmp_path_factory: pytest.TempPathFactory
                 ) -> Iterator[Engine]:
    """A career whose class of 2027 was recruited through National Signing Day (no games
    played; the user's board run by the assistant). Read it, don't change it."""
    engine = _start(recruiting_world, tmp_path_factory.mktemp("signed-class"))
    with engine.connect() as conn:
        from cfbcoach.career.meta import read_career
        from cfbcoach.recruiting.actions import set_auto

        set_auto(conn, True)
        meta = read_career(conn)
        hooks.run_until(conn, meta, hooks.calendar_of(meta).signing_day)
        conn.commit()
    yield engine
    engine.dispose()


def run_weeks(engine: Engine, weeks: int) -> list[Any]:
    """Recruiting's first ``weeks`` weekly steps (no games)."""
    from cfbcoach.career.meta import read_career

    with engine.connect() as conn:
        meta = read_career(conn)
        days = hooks.sundays(hooks.calendar_of(meta))
        hooks.run_until(conn, meta, days[weeks - 1])
        conn.commit()
    return days[:weeks]


@pytest.fixture
def weeks() -> Callable[[Engine, int], list[Any]]:
    return run_weeks
