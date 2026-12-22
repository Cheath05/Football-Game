"""Batches of engine games, for calibration (``cfbcoach calibrate [--league nfl]``) and speed
(``cfbcoach bench``).

College batches play FBS teams (targets: ``data/config/calibration/game_targets.yaml``); NFL
batches play NFL teams under the NFL's rules (``engine.leagues.football_for("nfl")``; targets:
``data/config/leagues/nfl/game_targets.yaml``), the same way, conference pairs (AFC, NFC) with
the targets' share.

A batch plays seeded games between a world's teams, read only, one after another (no process
pools: the Mac this runs on is shared). Matchups are mostly conference pairs, the rest random FBS
pairs, plus FBS-against-FCS games for the rate FBS teams beat FCS teams; every choice comes from
streams keyed by the batch's seed, so a batch is repeatable. Teams play their AI playbooks, or with
``rotate`` (``cfbcoach calibrate --by-playbook``) every playbook in turn, so each one gets the same
number of team-games against a mix of the others.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic import Field
from sqlalchemy import select

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml
from cfbcoach.engine import GameSetup, TeamInput, load_teams
from cfbcoach.engine.config import TAGS, load_football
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


TARGETS = {"ncaa": Path("calibration") / "game_targets.yaml",
           "nfl": Path("leagues") / "nfl" / "game_targets.yaml"}


def load_targets(league: str = "ncaa") -> TargetsDef:
    if league not in TARGETS:
        raise ValueError(f"unknown league {league!r}: one of {sorted(TARGETS)}")
    return load_yaml(config_dir() / TARGETS[league], TargetsDef)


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
    # each team's (offense, defense) playbooks, and its calls: the offense's by tag (RUN, RPO,
    # PASS, PA, SCREEN, SHOT), the defense's blitzes, man coverages and all its calls
    books: tuple[tuple[str, str], tuple[str, str]] = (("", ""), ("", ""))
    calls: tuple[dict[str, int], dict[str, int]] = field(default_factory=lambda: ({}, {}))
    drives: tuple[int, int] = (0, 0)  # each team's drives
    kickoffs: tuple[int, int] = (0, 0)  # each team's kickoffs (onside kicks apart)


@dataclass
class Batch:
    seed: int
    world: Path
    games: list[GameRecord] = field(default_factory=list)  # FBS against FBS (or NFL games)
    fcs: list[GameRecord] = field(default_factory=list)  # FBS (home) against FCS
    wall: float = 0.0
    rotated: bool = False  # the FBS games rotated the playbooks (not the AI's)
    league: str = "ncaa"


def _nfl_teams(conn: Any, season_year: int) -> tuple[list[str], dict[str, str]]:
    """The NFL's teams and their conferences (AFC, NFC)."""
    rows = conn.execute(
        select(team.c.key, conference.c.key)
        .join(membership, membership.c.team_id == team.c.id)
        .join(conference, conference.c.id == membership.c.conference_id)
        .where(membership.c.season == season_year, team.c.league == "nfl")
        .order_by(team.c.key)).all()
    return [k for k, _ in rows], {k: c for k, c in rows}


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


def _calls(game: Game) -> tuple[dict[str, int], dict[str, int]]:
    """Each team's calls: its offense's by tag, its defense's blitzes and man coverages."""
    fb = load_football()
    tags = {p.name: TAGS[p.tag] for p in fb.plays}  # the log names the calls
    man = {c.name for c in fb.coverages if c.is_man}
    rush = fb.blitz["none"].name
    out: tuple[dict[str, int], dict[str, int]] = ({}, {})
    for p in game.log:
        if p.call is None:
            continue
        _, play, _, coverage, blitz = p.call
        off, dfn = out[p.offense], out[1 - p.offense]
        tag = tags[play]
        off[tag] = off.get(tag, 0) + 1
        dfn["calls"] = dfn.get("calls", 0) + 1
        if blitz != rush:
            dfn["blitz"] = dfn.get("blitz", 0) + 1
        if coverage in man:
            dfn["man"] = dfn.get("man", 0) + 1
    return out


def _play(teams: dict[str, TeamInput], home: str, away: str, key: str, seed: int,
          books: tuple[tuple[str, str], tuple[str, str]] | None = None,
          league: str | None = None) -> GameRecord:
    h, a = teams[home], teams[away]
    if books is not None:
        h = replace(h, offense=books[0][0], defense=books[0][1])
        a = replace(a, offense=books[1][0], defense=books[1][1])
    start = time.perf_counter()
    game = Game(GameSetup(h, a, key, seed, league=league))
    report = game.run()
    seconds = time.perf_counter() - start
    snaps = sum(1 for p in game.log if p.kind in SNAP_KINDS)
    big20 = sum(1 for p in game.log if p.kind in ("run", "pass", "scramble") and p.yards >= 20)
    drives = (sum(1 for d in game.drives if d.team == 0),
              sum(1 for d in game.drives if d.team == 1))
    kicks = (sum(1 for p in game.log if p.kind == "kickoff" and p.offense == 0),
             sum(1 for p in game.log if p.kind == "kickoff" and p.offense == 1))
    return GameRecord(home, away, float(h.rating or 0), float(a.rating or 0), h.level, a.level,
                      report.score, report.overtimes,
                      (report.team_stats(0), report.team_stats(1)), snaps, seconds, big20,
                      ((h.offense, h.defense), (a.offense, a.defense)), _calls(game), drives,
                      kicks)


def rotation(i: int) -> tuple[tuple[str, str], tuple[str, str]]:
    """Game ``i``'s playbooks when they rotate: every offense and defense in turn, home and away,
    with the pairings shifting every lap so each offense meets every defense."""
    fb = load_football()
    off, dfn = sorted(fb.offense_books), sorted(fb.defense_books)
    n, m = len(off), len(dfn)
    lap = i // n
    return ((off[i % n], dfn[(i + lap + n // 2) % m]),
            (off[(i + n // 2) % n], dfn[(i + lap) % m]))


def run_batch(world: Path, games: int, seed: int, fcs_games: int = 0,
              progress: Callable[[int, int], None] | None = None,
              rotate: bool = False, league: str = "ncaa") -> Batch:
    """Play ``games`` FBS-against-FBS games (and ``fcs_games`` FBS-against-FCS games) in the
    world at ``world``, read only; with ``rotate``, the FBS games rotate the playbooks. With
    ``league="nfl"``, NFL games under the NFL's rules instead (no FCS games)."""
    from cfbcoach.api.session import open_read_only

    if league == "nfl":
        return _nfl_batch(world, games, seed, progress, rotate)
    targets = load_targets()
    batch = Batch(seed=seed, world=world, rotated=rotate)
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
        batch.games.append(_play(teams, home, away, f"cal-{i}-{away}@{home}", seed,
                                 rotation(i) if rotate else None))
        if progress is not None:
            progress(i + 1, total)
    for i, (home, away) in enumerate(fcs_pairs):
        batch.fcs.append(_play(teams, home, away, f"cal-fcs-{i}-{away}@{home}", seed))
        if progress is not None:
            progress(len(pairs) + i + 1, total)
    batch.wall = time.perf_counter() - start
    return batch


def _nfl_batch(world: Path, games: int, seed: int,
               progress: Callable[[int, int], None] | None, rotate: bool) -> Batch:
    """``games`` NFL games between the world's NFL teams, under the NFL's rules."""
    from cfbcoach.api.session import open_read_only

    targets = load_targets("nfl")
    batch = Batch(seed=seed, world=world, rotated=rotate, league="nfl")
    engine = open_read_only(world)
    try:
        with engine.connect() as conn:
            season_year = season_of(conn)
            nfl, conf = _nfl_teams(conn, season_year)
            if len(nfl) < 2:
                raise ValueError(f"{world.name} has no NFL (build the world without --no-nfl)")
            pairs = matchups(nfl, conf, games, seed, targets.conference_share)
            teams = load_teams(conn, sorted({k for pair in pairs for k in pair}),
                               season=season_year)
    finally:
        engine.dispose()
    start = time.perf_counter()
    for i, (home, away) in enumerate(pairs):
        batch.games.append(_play(teams, home, away, f"cal-nfl-{i}-{away}@{home}", seed,
                                 rotation(i) if rotate else None, league="nfl"))
        if progress is not None:
            progress(i + 1, len(pairs))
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
