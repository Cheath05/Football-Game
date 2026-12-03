"""Batches of engine games, for calibration (``cfbcoach calibrate``) and speed (``cfbcoach
bench``).

A batch plays seeded games between a world's teams, read only, one after another (no process
pools: the Mac this runs on is shared). Matchups are mostly conference pairs, the rest random FBS
pairs, plus FBS-against-FCS games for the rate FBS teams beat FCS teams; every choice comes from
streams keyed by the batch's seed, so a batch is repeatable.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import Field
from sqlalchemy import select

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml
from cfbcoach.engine import GameSetup, TeamInput, load_teams
from cfbcoach.engine.game import Game
from cfbcoach.engine.load import season_of
from cfbcoach.persistence.schema import conference, membership, team

SNAP_KINDS = frozenset({"run", "pass", "sack", "scramble", "kneel", "spike", "punt", "kickoff",
                        "onside", "fg", "xp", "two_point", "penalty"})


class Band(DefModel):
    label: Label
    low: float
    high: float
    real: float | None = None


class TargetsDef(DefModel):
    bands: dict[str, Band]
    extras: dict[str, Band]
    gap_buckets: tuple[tuple[float, float], ...]
    conference_share: float = Field(ge=0, le=1)
    fcs_games: int = Field(ge=0)


def load_targets() -> TargetsDef:
    return load_yaml(config_dir() / "calibration" / "game_targets.yaml", TargetsDef)


@dataclass
class GameRecord:
    """One game of a batch: the teams, their ratings, the score and both box scores."""

    home: str
    away: str
    home_rating: float
    away_rating: float
    home_level: str
    away_level: str
    score: tuple[int, int]
    overtimes: int
    stats: tuple[dict[str, Any], dict[str, Any]]
    snaps: int
    seconds: float  # the game's own wall time
    big20: int = 0  # plays from scrimmage of 20+ yards (runs, catches, scrambles), both teams


@dataclass
class Batch:
    seed: int
    world: Path
    games: list[GameRecord] = field(default_factory=list)  # FBS against FBS
    fcs: list[GameRecord] = field(default_factory=list)  # FBS (home) against FCS
    wall: float = 0.0


def _fbs_and_fcs(conn: Any, season_year: int) -> tuple[list[str], dict[str, str], list[str]]:
    rows = conn.execute(
        select(team.c.key, team.c.level, conference.c.key)
        .join(membership, membership.c.team_id == team.c.id)
        .join(conference, conference.c.id == membership.c.conference_id)
        .where(membership.c.season == season_year)
        .order_by(team.c.key)).all()
    fbs = [k for k, level, _ in rows if level == "FBS"]
    fcs = [k for k, level, _ in rows if level == "FCS"]
    conf = {k: c for k, level, c in rows if level == "FBS"}
    return fbs, conf, fcs


def matchups(fbs: Sequence[str], conf: dict[str, str], games: int, seed: int,
             conference_share: float) -> list[tuple[str, str]]:
    """``games`` (home, away) pairs: conference opponents with ``conference_share``, otherwise
    any two FBS teams. Deterministic from ``seed``."""
    rng = derive_random(seed, "calibration", "matchups")
    by_conf: dict[str, list[str]] = {}
    for k in fbs:
        by_conf.setdefault(conf[k], []).append(k)
    pairs = []
    for _ in range(games):
        home = fbs[randint(rng, 0, len(fbs) - 1)]
        mates = [k for k in by_conf[conf[home]] if k != home]
        if rng.random() < conference_share and mates:
            away = mates[randint(rng, 0, len(mates) - 1)]
        else:
            away = home
            while away == home:
                away = fbs[randint(rng, 0, len(fbs) - 1)]
        pairs.append((home, away))
    return pairs


def _play(teams: dict[str, TeamInput], home: str, away: str, key: str, seed: int) -> GameRecord:
    start = time.perf_counter()
    game = Game(GameSetup(teams[home], teams[away], key, seed))
    report = game.run()
    seconds = time.perf_counter() - start
    h, a = teams[home], teams[away]
    snaps = sum(1 for p in game.log if p.kind in SNAP_KINDS)
    big20 = sum(1 for p in game.log if p.kind in ("run", "pass", "scramble") and p.yards >= 20)
    return GameRecord(home, away, float(h.rating or 0), float(a.rating or 0), h.level, a.level,
                      report.score, report.overtimes,
                      (report.team_stats(0), report.team_stats(1)), snaps, seconds, big20)


def run_batch(world: Path, games: int, seed: int, fcs_games: int = 0,
              progress: Callable[[int, int], None] | None = None) -> Batch:
    """Play ``games`` FBS-against-FBS games (and ``fcs_games`` FBS-against-FCS games) in the
    world at ``world``, read only."""
    from cfbcoach.api.session import open_read_only

    targets = load_targets()
    batch = Batch(seed=seed, world=world)
    engine = open_read_only(world)
    try:
        with engine.connect() as conn:
            season_year = season_of(conn)
            fbs, conf, fcs = _fbs_and_fcs(conn, season_year)
            pairs = matchups(fbs, conf, games, seed, targets.conference_share)
            rng = derive_random(seed, "calibration", "fcs")
            fcs_pairs = [(fbs[randint(rng, 0, len(fbs) - 1)], fcs[randint(rng, 0, len(fcs) - 1)])
                         for _ in range(fcs_games)] if fcs else []
            keys = sorted({k for pair in pairs + fcs_pairs for k in pair})
            teams = load_teams(conn, keys, season=season_year)
    finally:
        engine.dispose()
    start = time.perf_counter()
    total = len(pairs) + len(fcs_pairs)
    for i, (home, away) in enumerate(pairs):
        batch.games.append(_play(teams, home, away, f"cal-{i}-{away}@{home}", seed))
        if progress is not None:
            progress(i + 1, total)
    for i, (home, away) in enumerate(fcs_pairs):
        batch.fcs.append(_play(teams, home, away, f"cal-fcs-{i}-{away}@{home}", seed))
        if progress is not None:
            progress(len(pairs) + i + 1, total)
    batch.wall = time.perf_counter() - start
    return batch


@dataclass(frozen=True)
class Bench:
    games: int
    snaps: int
    seconds: float  # playing the games, loading excluded

    @property
    def ms_per_game(self) -> float:
        return 1000 * self.seconds / max(1, self.games)

    @property
    def us_per_snap(self) -> float:
        return 1e6 * self.seconds / max(1, self.snaps)


def bench(world: Path, games: int, seed: int = 1) -> Bench:
    """Time ``games`` FBS games in the world at ``world`` (teams loaded beforehand, so this is
    the engine alone: what a season pays per game)."""
    from cfbcoach.api.session import open_read_only

    engine = open_read_only(world)
    try:
        with engine.connect() as conn:
            season_year = season_of(conn)
            fbs, conf, _ = _fbs_and_fcs(conn, season_year)
            pairs = matchups(fbs, conf, games, seed, load_targets().conference_share)
            teams = load_teams(conn, sorted({k for pair in pairs for k in pair}),
                               season=season_year)
    finally:
        engine.dispose()
    # one game first: the definitions and composites load once per process, not per game
    _play(teams, pairs[0][0], pairs[0][1], "bench-warmup", seed)
    snaps = 0
    start = time.perf_counter()
    for i, (home, away) in enumerate(pairs):
        game = Game(GameSetup(teams[home], teams[away], f"bench-{i}-{away}@{home}", seed))
        game.run()
        snaps += sum(1 for p in game.log if p.kind in SNAP_KINDS)
    return Bench(games, snaps, time.perf_counter() - start)
