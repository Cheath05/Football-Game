"""Careers on a generated world (built once per test run, in a temporary folder) and a fake
simulator, so most tests never wait for the engine.

``FakeSim`` plays a game from the teams' prestige and the game key; it can injure a given player
in his team's next game, and it records what each week's ``load_teams`` was asked to leave out.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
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
from cfbcoach.world.build import build_world

USER = "ohio-state"
SEED = 20260701


@dataclass(frozen=True)
class FakeTeam:
    key: str
    strength: float
    players: tuple[int, ...]  # real player ids; one negative id for an FCS team


class FakeSim:
    def __init__(self, injuries: dict[str, tuple[int, int]] | None = None) -> None:
        # team key -> (player id, weeks): that player is hurt in his team's next game
        self.injuries = dict(injuries or {})
        self.unavailable: list[frozenset[int]] = []  # each load_teams call's, in order
        self.nfl_unavailable: list[frozenset[int]] = []  # ...and the NFL game days'
        self.played: list[str] = []  # game keys, in order
        self.depth: list[dict[str, Depth]] = []  # what each load_teams call was given
        self.coordinators: list[dict[str, Coordinators]] = []
        self.plans: list[dict[str, Plan]] = []

    def load_teams(self, conn: Connection, keys: Iterable[str], *, season: int,
                   unavailable: frozenset[int], playbooks: Mapping[str, Playbooks],
                   depth: Mapping[str, Depth] | None = None,
                   plans: Mapping[str, Plan] | None = None,
                   coordinators: Mapping[str, Coordinators] | None = None,
                   ) -> Mapping[str, object]:
        wanted = list(keys)
        rows = conn.execute(select(team.c.id, team.c.key, team.c.prestige, team.c.league)
                            .where(team.c.key.in_(wanted))).all()
        if rows and all(r.league == "nfl" for r in rows):  # an NFL game day (N2b): apart
            self.nfl_unavailable.append(unavailable)
        else:
            self.unavailable.append(unavailable)
            self.depth.append(dict(depth or {}))
            self.coordinators.append(dict(coordinators or {}))
            self.plans.append(dict(plans or {}))
        by_id = {r.id: r.key for r in rows}
        roster: dict[str, list[int]] = defaultdict(list)
        for pid, tid in conn.execute(select(player.c.id, player.c.team_id)
                                     .where(player.c.team_id.in_(list(by_id)))
                                     .order_by(player.c.id)):
            if pid not in unavailable:
                roster[by_id[tid]].append(pid)
        return {r.key: FakeTeam(r.key, float(r.prestige),
                                tuple(roster.get(r.key) or (-(r.id * 100 + 1),)))
                for r in rows}

    def play(self, home: object, away: object, *, key: str, seed: int, season: int,
             neutral: bool, keep_report: bool) -> Played:
        h, a = cast(FakeTeam, home), cast(FakeTeam, away)
        self.played.append(key)
        rng = derive_random(seed, "fake-game", key)
        home_pts = max(0, 10 + randint(rng, 0, 28) + round((h.strength - a.strength) / 4)
                       + (0 if neutral else 3))
        away_pts = max(0, 10 + randint(rng, 0, 28))
        overtimes = 0
        if home_pts == away_pts:
            home_pts, overtimes = home_pts + 7, 1
        injuries = []
        for side, t in (("home", h), ("away", a)):
            plan = self.injuries.pop(t.key, None)
            if plan is not None:
                injuries.append({"player": {"id": plan[0], "name": "Hurt Player", "pos": "QB",
                                            "jersey": 1},
                                 "team": side, "period": 2, "clock": "5:00",
                                 "kind": "ankle sprain", "weeks": plan[1]})
        stats = tuple({"plays": 60, "total_yards": 300 + pts} for pts in (home_pts, away_pts))
        lines = tuple(_lines(t) for t in (h, a))
        periods = _periods(home_pts, overtimes), _periods(away_pts - 0, overtimes)
        report = None
        if keep_report:
            report = {"version": 1, "key": key, "seed": seed, "season": season,
                      "neutral": neutral, "fake": True, "plays": [{"n": 1}],
                      "home": {"key": h.key, "score": home_pts},
                      "away": {"key": a.key, "score": away_pts}}
        return Played(home=home_pts, away=away_pts, overtimes=overtimes, periods=periods,
                      team_stats=(stats[0], stats[1]), players=(lines[0], lines[1]),
                      injuries=tuple(injuries), report=report)

    def play_fast(self, home_key: str, away_key: str, *, home_rating: float,
                  away_rating: float, key: str, seed: int, neutral: bool) -> Played:
        rng = derive_random(seed, "fake-fast", key)
        home_pts, away_pts = 7 + randint(rng, 0, 35), 7 + randint(rng, 0, 35)
        if home_pts == away_pts:
            away_pts += 3
        return Played(home=home_pts, away=away_pts, overtimes=0,
                      periods=(_periods(home_pts, 0), _periods(away_pts, 0)))

    def default_playbooks(self, conn: Connection, keys: Iterable[str], *,
                          season: int) -> dict[str, tuple[str, str]]:
        return {k: ("air-raid", "4-3") for k in keys}

    def auto_depth(self, conn: Connection, key: str, *, season: int) -> dict[str, list[int]]:
        """By overall at each position, best first."""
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


def _lines(t: FakeTeam) -> dict[str, list[dict[str, Any]]]:
    qb, rb = t.players[0], t.players[-1]
    return {"passing": [{"id": qb, "name": "Fake Passer", "pos": "QB", "jersey": 1, "comp": 15,
                         "att": 25, "yds": 200, "td": 1, "int": 0, "sacked": 1, "long": 40,
                         "rating": 140.0}],
            "rushing": [{"id": rb, "name": "Fake Runner", "pos": "RB", "jersey": 22, "car": 18,
                         "yds": 90, "td": 1, "long": 20, "fum_lost": 0}]}


def _periods(points: int, overtimes: int) -> tuple[int, ...]:
    quarters = [points // 4] * 4
    quarters[3] += points - sum(quarters)
    return tuple(quarters + [0] * overtimes)


@pytest.fixture(scope="session")
def generated_world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A whole generated world (every real team, made-up players), built once."""
    folder = tmp_path_factory.mktemp("generated-world")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CFBCOACH_DATA_DIR", str(folder))  # its build report goes here too
        build_world(generated=True, path=folder / "base-2026.sqlite", log=lambda _line: None)
    return folder / "base-2026.sqlite"


@pytest.fixture(scope="session")
def college_world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The same generated world as ``generated_world``, without the NFL."""
    folder = tmp_path_factory.mktemp("college-world")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CFBCOACH_DATA_DIR", str(folder))
        build_world(generated=True, path=folder / "base-2026.sqlite", log=lambda _line: None,
                    nfl=False)
    return folder / "base-2026.sqlite"


def open_copy(world: Path, folder: Path) -> Engine:
    """A working copy of ``world`` (as SaveManager makes one), migrated."""
    working = SaveManager(folder).new_career(1, world)
    engine = open_database(working)
    migrate(engine)
    check_schema(engine)
    return engine


@pytest.fixture
def career(generated_world: Path, tmp_path: Path) -> Iterator[Engine]:
    """A classic career at Ohio State, started with the fake simulator."""
    engine = open_copy(generated_world, tmp_path / "saves")
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Test Coach", seed=SEED,
                     sim=FakeSim())
        conn.commit()
    yield engine
    engine.dispose()
