"""Builds the base world every career starts from: ``cfbcoach build-world`` writes
``data/worlds/base-<season>.sqlite`` and a report in ``data/reports/``.

The world: the season; the conferences; the FBS teams (prestige, EA's id and name for them) and
the FCS teams (a strength rating, no roster); who plays where this season; and every FBS roster:
- EA's players (``importers/ea_cfb.py``), each rated by our overall formula
  (``ratings/overall.py``, EA's own overall kept beside it), with eligibility under the 5-in-5
  rule from his class and redshirt (``world/eligibility.py``); or, with ``--generated``, made-up
  rosters whose level follows the team's prestige (no EA data needed);
- one or two generated long snappers (EA rates none), then generated walk-ons until each
  position has roster.yaml's ``floor`` and the roster ``min_players``. Walk-ons are weak for the
  team: from the low end of their position's overalls, a little above that on a strong team,
  spread over class years (``world/generate.py``, ``world/generation.yaml``).
Every player gets a hidden potential and a development trait.

Then the NFL (world/nfl.py, docs/NFL.md): 32 clubs in 8 divisions with Madden NFL 27's rosters
(``fetch-ratings --game madden``) and the launch file's free agents, or, with ``--generated`` or
no Madden data cached, a generated league. Its rows come after college football's, so every
college id is the same with or without it (``nfl=False`` leaves it out).

Everything random comes from ``core.rng`` streams keyed by content (team and player keys) under
the build's seed, and rows are written in a fixed order, so the same inputs and seed give the
same database (only ``game_meta``'s build time differs). The build checks itself against M1's
acceptance (docs/PLAN.md) and says PASS or FAIL for each.
"""

import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from sqlalchemy import Engine, create_engine, select

from cfbcoach.core.paths import data_dir
from cfbcoach.core.rng import chance, derive_random, normal
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.world import FbsTeamDef, FcsTeamDef, RosterRules, WorldDefs
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import EaImport, EaPlayer, TeamMatch, load_ea, match_teams
from cfbcoach.importers.ea_fetch import LAUNCH
from cfbcoach.importers.madden_fetch import LATEST as MADDEN_LATEST
from cfbcoach.persistence.database import create_database, write_meta
from cfbcoach.persistence.schema import (
    conference,
    membership,
    player,
    player_attr,
    season,
    team,
)
from cfbcoach.ratings.fit import ACCEPT_SHARE, ACCEPT_WITHIN, Agreement, agreement
from cfbcoach.ratings.overall import OverallModel, load_overall
from cfbcoach.ratings.profiles import load_profiles
from cfbcoach.world.checks import Check
from cfbcoach.world.eligibility import Eligibility, eligibility
from cfbcoach.world.generate import (
    DEV_TRAITS,
    GenerationDef,
    MadePlayer,
    PlayerMaker,
    Profiles,
    Templates,
    class_and_redshirt,
    load_generation,
    load_names,
    load_places,
    potential_and_trait,
)
from cfbcoach.world.leagues import NFL_PLAYER_BASE
from cfbcoach.world.nfl import NflBuild, StartIds, build_nfl, madden_cached, nfl_configured
from cfbcoach.world.nfl_checks import nfl_checks, nfl_report, nfl_summary
from cfbcoach.world.team_ratings import TeamRatings, team_ratings

DEFAULT_SEED = 2026
# M1's acceptance (docs/PLAN.md): what the build checks itself against.
FBS_TEAMS = 138
MIN_EA_PLAYERS = 70  # EA-rated players on every FBS roster
OVERALL_WITHIN = ACCEPT_WITHIN  # our overall within this of EA's...
OVERALL_SHARE = ACCEPT_SHARE  # ...for at least this share of EA's players (ratings/fit.py)
MAX_WORLD_MB = 30.0

_ORDER = {key: i for i, key in enumerate(POSITION_KEYS)}


class BuildError(Exception):
    pass


@dataclass
class _Player:
    """A player before he gets a row id."""

    key: str
    team: str  # the team's key
    first_name: str
    last_name: str
    position: str
    ratings: tuple[int, ...]
    overall: int
    height_in: int
    weight_lb: int
    home_town: str | None
    home_state: str | None
    jersey: int | None
    eligibility: Eligibility
    source: str  # ea or generated
    kind: str  # ea, roster player (a --generated world's), long snapper or walk-on
    ea_position: str | None = None
    ea_overall: int | None = None
    ea_id: int | None = None
    potential: int = 0
    dev_trait: str = "normal"


@dataclass
class BuildResult:
    path: Path
    report: Path
    meta: dict[str, Any]
    checks: list[Check]
    lines: list[str]  # the summary printed by the CLI
    ratings: dict[str, TeamRatings] = field(default_factory=dict)  # by team key

    @property
    def passed(self) -> bool:
        return all(c.passed is not False for c in self.checks)


def world_path(season_year: int) -> Path:
    return data_dir() / "worlds" / f"base-{season_year}.sqlite"


def report_path(source: str, iteration: str | None) -> Path:
    name = f"world-{source}-{iteration}.md" if iteration else f"world-{source}.md"
    return data_dir() / "reports" / name


# --- Rosters -----------------------------------------------------------------------------------


def _ea_player(p: EaPlayer, team_key: str, season_year: int, model: OverallModel) -> _Player:
    return _Player(
        key=p.key, team=team_key, first_name=p.first_name, last_name=p.last_name,
        position=p.position, ratings=p.ratings, overall=model.overall(p.position, p.ratings),
        height_in=p.height_in, weight_lb=p.weight_lb, home_town=p.home_town,
        home_state=p.home_state, jersey=p.jersey, eligibility=p.eligibility(season_year),
        source="ea", kind="ea", ea_position=p.ea_position, ea_overall=p.ea_overall,
        ea_id=p.ea_id)


def _made(made: MadePlayer, team_key: str, years: int, redshirted: bool, season_year: int,
          kind: str) -> _Player:
    return _Player(
        key=made.key, team=team_key, first_name=made.first_name, last_name=made.last_name,
        position=made.position, ratings=made.ratings, overall=made.overall,
        height_in=made.height_in, weight_lb=made.weight_lb, home_town=made.home_town,
        home_state=made.home_state, jersey=made.jersey,
        eligibility=eligibility(season_year, years, redshirted), source="generated", kind=kind)


@dataclass
class _Roster:
    team: FbsTeamDef
    players: list[_Player] = field(default_factory=list)
    names: set[tuple[str, str]] = field(default_factory=set)
    jerseys: set[int] = field(default_factory=set)
    serial: Counter[str] = field(default_factory=Counter)  # generated players by position

    def add(self, p: _Player) -> None:
        self.players.append(p)
        self.names.add((p.first_name, p.last_name))
        if p.jersey is not None:
            self.jerseys.add(p.jersey)

    def next_key(self, position: str) -> str:
        self.serial[position] += 1
        return f"gen-{self.team.key}-{position.lower()}-{self.serial[position]}"

    def mean_overall(self) -> float:
        return mean(p.overall for p in self.players) if self.players else 0.0


def _generated_roster(roster: _Roster, maker: PlayerMaker, gen: GenerationDef,
                      season_year: int, seed: int) -> None:
    """A --generated world's roster: ``roster_shape`` players, about a level set by prestige."""
    g = gen.generated
    team_rng = derive_random(seed, "generated-team", roster.team.key)
    shift = (roster.team.prestige - g.prestige_mid) * g.per_prestige \
        + normal(team_rng, 0.0, g.team_sd)
    for position in sorted(gen.roster_shape, key=_ORDER.__getitem__):
        for _ in range(gen.roster_shape[position]):
            key = roster.next_key(position)
            rng = derive_random(seed, "generated-roster", key)
            years, redshirted = class_and_redshirt(rng, g.class_years, gen.redshirt_share)
            wanted = (maker.overall_point(position, "mean") + shift + gen.class_offset[years]
                      + normal(rng, 0.0, g.player_sd))
            overall = max(g.min_overall, min(99, round(wanted)))
            made = maker.make(key, position, overall, roster.team.state, g.home_state_share,
                              roster.names, roster.jerseys)
            roster.add(_made(made, roster.team.key, years, redshirted, season_year,
                             "roster player"))


def _walk_ons(roster: _Roster, maker: PlayerMaker, gen: GenerationDef, rules: RosterRules,
              season_year: int, seed: int, lift: float) -> None:
    """Long snappers, then walk-ons up to each position's floor and the roster's minimum."""
    w = gen.walk_ons
    counts = Counter(p.position for p in roster.players)

    def add(position: str, kind: str) -> None:
        key = roster.next_key(position)
        rng = derive_random(seed, "walk-on", key)
        years, redshirted = class_and_redshirt(rng, w.class_years, gen.redshirt_share)
        wanted = (maker.overall_point(position, w.base) - w.drop + lift
                  + gen.class_offset[years] + normal(rng, 0.0, w.sd))
        overall = max(w.min_overall, min(99, round(wanted)))
        made = maker.make(key, position, overall, roster.team.state, w.home_state_share,
                          roster.names, roster.jerseys)
        roster.add(_made(made, roster.team.key, years, redshirted, season_year, kind))
        counts[position] += 1

    snappers = 1 + int(chance(derive_random(seed, "long-snappers", roster.team.key),
                              gen.long_snappers.second))
    while counts["LS"] < max(snappers, rules.floor["LS"]):
        add("LS", "long snapper")
    for position in POSITION_KEYS:
        while counts[position] < rules.floor[position]:
            add(position, "walk-on")
    shape, size = gen.roster_shape, sum(gen.roster_shape.values())
    while len(roster.players) < rules.min_players and size > 0:
        # the position furthest below the typical roster's shape, scaled to min_players
        position = max(shape, key=lambda p: (shape[p] * rules.min_players / size - counts[p],
                                             -_ORDER[p]))
        add(position, "walk-on")


# --- Writing -----------------------------------------------------------------------------------


def _rows(world: WorldDefs, rosters: Sequence[_Roster], gen: GenerationDef
          ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    """Every table's rows, ids given in a fixed order. Also each team key's id."""
    conference_ids = {c.key: i for i, c in enumerate(world.conferences, start=1)}
    team_ids: dict[str, int] = {}
    teams: list[dict[str, Any]] = []
    members: list[dict[str, Any]] = []
    for t in [*world.fbs, *world.fcs]:
        team_ids[t.key] = len(team_ids) + 1
        rating: int | None = None
        ea_id: int | None = None
        ea_label: str | None = None
        if isinstance(t, FbsTeamDef):
            prestige, ea_id, ea_label = t.prestige, t.ea_id, t.ea_label
        else:
            assert isinstance(t, FcsTeamDef)
            rating = t.rating
            prestige = max(1, min(100, round(gen.fcs_prestige.intercept
                                             + gen.fcs_prestige.per_rating * rating)))
        teams.append({
            "id": team_ids[t.key], "key": t.key, "school": t.school, "short_name": t.short_name,
            "nickname": t.nickname, "abbr": t.abbr,
            "level": "FBS" if isinstance(t, FbsTeamDef) else "FCS",
            "state": t.state, "city": t.city, "latitude": t.latitude, "longitude": t.longitude,
            "color_primary": t.colors[0], "color_secondary": t.colors[1], "stadium": t.stadium,
            "capacity": t.capacity, "prestige": prestige, "fcs_rating": rating,
            "ea_team_id": ea_id, "ea_label": ea_label, "league": "ncaa"})
        members.append({"season": world.season, "team_id": team_ids[t.key],
                        "conference_id": conference_ids[t.conference], "division": None})
    everyone = sorted((p for r in rosters for p in r.players),
                      key=lambda p: (team_ids[p.team], _ORDER[p.position], -p.overall, p.key))
    players, attrs = [], []
    for pid, p in enumerate(everyone, start=1):
        e = p.eligibility
        players.append({
            "id": pid, "key": p.key, "team_id": team_ids[p.team], "first_name": p.first_name,
            "last_name": p.last_name, "position": p.position, "ea_position": p.ea_position,
            "jersey": p.jersey, "height_in": p.height_in, "weight_lb": p.weight_lb,
            "home_town": p.home_town, "home_state": p.home_state,
            "enrolled_season": e.enrolled_season, "last_season": e.last_season,
            "redshirted": e.redshirted, "overall": p.overall, "ea_overall": p.ea_overall,
            "potential": p.potential, "dev_trait": p.dev_trait, "source": p.source,
            "ea_id": p.ea_id, "status": "active", "birth_date": None, "years_pro": None,
            "college": None, "college_key": None})
        attrs.append({"player_id": pid, **dict(zip(ATTRIBUTE_KEYS, p.ratings, strict=True))})
    return {
        "season": [{"year": world.season, "label": str(world.season)}],
        "conference": [{"id": conference_ids[c.key], "key": c.key, "name": c.name,
                        "short_name": c.short_name, "level": c.level, "tier": c.tier,
                        "league": "ncaa"} for c in world.conferences],
        "team": teams, "membership": members, "player": players, "player_attr": attrs,
    }, team_ids


def _write(path: Path, rows: dict[str, list[dict[str, Any]]], meta: dict[str, Any]) -> None:
    """A new database at ``path`` (via a temporary file, so a failed build leaves the old one),
    compacted, in rollback-journal mode: one self-contained file."""
    building = path.with_name(f".{path.name}.building")
    for leftover in (building, *(Path(f"{building}{s}") for s in ("-wal", "-shm", "-journal"))):
        leftover.unlink(missing_ok=True)
    engine: Engine = create_database(building)
    try:
        with engine.begin() as conn:
            for table in (season, conference, team, membership, player, player_attr):
                if rows[table.name]:
                    conn.execute(table.insert(), rows[table.name])
        write_meta(engine, {"world": meta})
        if "nfl" in meta:  # its contracts, cap and draft picks (N3)
            from cfbcoach.nfl.setup import ensure_front_office

            with engine.begin() as conn:
                ensure_front_office(conn, seed=int(meta["seed"]), season=int(meta["season"]),
                                    day=date(int(meta["season"]), 7, 1))
    finally:
        engine.dispose()
    db = sqlite3.connect(building)
    try:
        db.execute("PRAGMA journal_mode = DELETE")
        db.execute("VACUUM")
    finally:
        db.close()
    for stale in (Path(f"{path}{s}") for s in ("-wal", "-shm", "-journal")):
        stale.unlink(missing_ok=True)  # never let an old log replay into the new file
    os.replace(building, path)


def content_hash(path: Path) -> str:
    """A hash of everything in a built world but its build time: equal for equal worlds."""
    digest = hashlib.blake2b(digest_size=16)
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        for name in tables:
            digest.update(name.encode())
            for row in db.execute(f'SELECT * FROM "{name}" ORDER BY 1'):  # noqa: S608 (own tables)
                if name == "game_meta" and row[0] == "world":
                    value = json.loads(row[1])
                    value.pop("built_at", None)
                    row = (row[0], json.dumps(value, sort_keys=True))
                digest.update(repr(row).encode())
    finally:
        db.close()
    return digest.hexdigest()


# --- Checks and the report ---------------------------------------------------------------------


def _pct(share: float) -> str:
    return f"{100 * share:.1f}%"


def _checks(world: WorldDefs, rosters: Sequence[_Roster], match: TeamMatch | None,
            fit: Agreement | None, megabytes: float) -> list[Check]:
    checks = []
    sizes = Counter(t.conference for t in world.fbs)
    wrong = [f"{c.short_name} {sizes[c.key]} (expected {c.teams})" for c in world.conferences
             if c.level == "FBS" and sizes[c.key] != c.teams]
    listed = ", ".join(f"{c.short_name} {sizes[c.key]}" for c in world.conferences
                       if c.level == "FBS")
    checks.append(Check(f"{FBS_TEAMS} FBS teams in the right conferences",
                        len(world.fbs) == FBS_TEAMS and not wrong,
                        f"{len(world.fbs)} FBS teams: {listed}"
                        + (f"; wrong: {', '.join(wrong)}" if wrong else "")))
    if match is None:
        checks.append(Check("0 unmapped EA team labels", None, "a --generated world"))
        checks.append(Check(f"every FBS team has {MIN_EA_PLAYERS}+ EA-rated players", None,
                            "a --generated world"))
        checks.append(Check(f"our overall within {OVERALL_WITHIN} of EA's for "
                            f"{OVERALL_SHARE:.0%}+", None, "a --generated world"))
    else:
        unmapped = ", ".join(f"{label} ({tid}, {match.players[tid]} players)"
                             for tid, label in match.unmapped.items())
        missing = ", ".join(f"{key} (EA id {tid})" for tid, key in match.missing.items())
        detail = f"{len(match.unmapped)} unmapped" + (f": {unmapped}" if unmapped else "")
        if missing:
            detail += f"; FBS teams with no EA players: {missing}"
        checks.append(Check("0 unmapped EA team labels", not match.unmapped, detail))
        counts = {r.team.key: sum(p.source == "ea" for p in r.players) for r in rosters}
        low = min(counts.items(), key=lambda kv: (kv[1], kv[0])) if counts else ("-", 0)
        short = sorted(k for k, n in counts.items() if n < MIN_EA_PLAYERS)
        checks.append(Check(f"every FBS team has {MIN_EA_PLAYERS}+ EA-rated players",
                            bool(counts) and not short,
                            f"fewest: {low[0]} {low[1]}"
                            + (f"; short: {', '.join(short)}" if short else "")))
        share = fit.within2 if fit is not None else 0.0
        checks.append(Check(f"our overall within {OVERALL_WITHIN} of EA's for "
                            f"{OVERALL_SHARE:.0%}+", share >= OVERALL_SHARE,
                            f"{_pct(share)} of {fit.players if fit else 0} EA players "
                            f"(within 1: {_pct(fit.within1 if fit else 0.0)}, MAE "
                            f"{fit.mae if fit else 0.0:.2f})"))
    checks.append(Check(f"world file at most {MAX_WORLD_MB:.0f} MB", megabytes <= MAX_WORLD_MB,
                        f"{megabytes:.1f} MB"))
    return checks


def _roster_checks(rosters: Sequence[_Roster], rules: RosterRules, season_year: int) -> Check:
    problems = []
    for r in rosters:
        counts = Counter(p.position for p in r.players)
        thin = [f"{pos} {counts[pos]}/{n}" for pos, n in rules.floor.items() if counts[pos] < n]
        if thin or len(r.players) < rules.min_players:
            problems.append(f"{r.team.key} ({len(r.players)}; {', '.join(thin)})")
        for p in r.players:
            e = p.eligibility
            year = season_year - e.enrolled_season + 1
            if not 1 <= year <= 5 or e.last_season != max(season_year, e.enrolled_season + 4):
                problems.append(f"{p.key}: eligibility {e}")
    sizes = [len(r.players) for r in rosters]
    over = [r.team.key for r in rosters if len(r.players) > rules.max_players]
    return Check(f"every roster has {rules.min_players}+ players, the floors, at most "
                 f"{rules.max_players}, and eligible players",
                 not problems and not over,
                 (f"{len(problems)} problems: {'; '.join(problems[:5])}" if problems else
                  f"sizes {min(sizes, default=0)}-{max(sizes, default=0)}")
                 + (f"; over {rules.max_players}: {', '.join(over)}" if over else ""))


def _rating_lines(ordered: Sequence[tuple[str, TeamRatings]], schools: dict[str, str],
                  start: int) -> list[str]:
    return [f"{start + i:4d}. {schools[key]:<24} {r.overall:3d}  (off {r.offense}, def "
            f"{r.defense}, st {r.special})" for i, (key, r) in enumerate(ordered)]


def _summary(world: WorldDefs, rosters: Sequence[_Roster], checks: Sequence[Check],
             ratings: dict[str, TeamRatings], meta: dict[str, Any]) -> list[str]:
    schools = {t.key: t.school for t in world.fbs}
    sizes = [len(r.players) for r in rosters]
    kinds = Counter(p.kind for r in rosters for p in r.players)
    traits = Counter(p.dev_trait for r in rosters for p in r.players)
    total = sum(sizes)
    ordered = sorted(ratings.items(), key=lambda kv: (-kv[1].overall, schools[kv[0]]))
    lines = [f"world: {meta['source']} ({meta['iteration'] or 'no EA data'}), seed "
             f"{meta['seed']}: {meta['players']} players on {len(rosters)} FBS rosters, "
             f"{meta['fcs_teams']} FCS teams"]
    lines += [f"{c.verdict}  {c.name}: {c.detail}" for c in checks]
    lines.append(f"rosters: {min(sizes, default=0)} to {max(sizes, default=0)} players, mean "
                 f"{mean(sizes) if sizes else 0:.1f}")
    lines.append("generated: " + ", ".join(f"{n} {k}{'s' if n != 1 else ''}"
                                          for k, n in sorted(kinds.items()) if k != "ea")
                 + f" (EA players: {kinds.get('ea', 0)})")
    lines.append("development traits: " + ", ".join(
        f"{t} {_pct(traits[t] / total if total else 0.0)}" for t in DEV_TRAITS))
    lines.append("team ratings, top 25:")
    lines += _rating_lines(ordered[:25], schools, 1)
    lines.append("bottom 10:")
    lines += _rating_lines(ordered[-10:], schools, max(1, len(ordered) - 9))
    return lines


def _report(world: WorldDefs, rosters: Sequence[_Roster], lines: Sequence[str],
            data: EaImport | None, match: TeamMatch | None, by_position: dict[str, Agreement],
            ratings: dict[str, TeamRatings]) -> str:
    out = ["# World build", "", "```", *lines, "```", ""]
    if data is not None and match is not None:
        states = ", ".join(f"{k} {n}" for k, n in data.other_states.most_common())
        renamed = ", ".join(f"{ours} (EA: {theirs})" for ours, theirs in match.renamed.values())
        out += ["## EA's data", "",
                f"- iteration {data.iteration}: {len(data.players)} players "
                f"(EA reports {data.reported}; {data.repeats} served twice across pages and "
                "dropped, so about as many were missed)",
                f"- home states outside the 50 states and DC (stored as none): {states or '-'}",
                f"- rating fields the game doesn't know: {', '.join(data.extra_fields) or '-'}",
                f"- teams_fbs.yaml labels that differ from EA's: {renamed or '-'}",
                ""]
    if by_position:
        out += ["## Our overall against EA's", "",
                "| pos | players | MAE | exact | within 1 | within 2 |",
                "|---|---|---|---|---|---|"]
        out += [f"| {pos} | {a.players} | {a.mae:.2f} | {_pct(a.exact)} | {_pct(a.within1)} | "
                f"{_pct(a.within2)} |" for pos, a in by_position.items()]
        out.append("")
    schools = {t.key: t for t in world.fbs}
    out += ["## Teams", "",
            "| team | conference | prestige | players | EA | generated | rating | off | def "
            "| st | mean overall |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rosters, key=lambda r: (-ratings[r.team.key].overall
                                            if r.team.key in ratings else 0, r.team.key)):
        t = schools[r.team.key]
        rt = ratings.get(r.team.key)
        ea = sum(p.source == "ea" for p in r.players)
        out.append(f"| {t.school} | {t.conference} | {t.prestige} | {len(r.players)} | {ea} | "
                   f"{len(r.players) - ea} | {rt.overall if rt else '-'} | "
                   f"{rt.offense if rt else '-'} | {rt.defense if rt else '-'} | "
                   f"{rt.special if rt else '-'} | {r.mean_overall():.1f} |")
    by_kind: dict[str, list[int]] = defaultdict(list)
    for r in rosters:
        for p in r.players:
            by_kind[p.kind].append(p.overall)
    out += ["", "## Players by kind", "", "| kind | players | mean overall | lowest | highest |",
            "|---|---|---|---|---|"]
    out += [f"| {k} | {len(v)} | {mean(v):.1f} | {min(v)} | {max(v)} |"
            for k, v in sorted(by_kind.items())]
    return "\n".join(out) + "\n"


# --- The build ---------------------------------------------------------------------------------


def build_world(*, iteration: str = LAUNCH, generated: bool = False, seed: int = DEFAULT_SEED,
                force: bool = False, path: Path | None = None,
                log: Callable[[str], None] = print, nfl: bool = True,
                nfl_iteration: str = MADDEN_LATEST) -> BuildResult:
    """Build the base world (see the module's docstring). Refuses to replace an existing world
    unless ``force``. ``nfl``: add the NFL (from Madden's ``nfl_iteration`` when it is cached
    and the world isn't ``generated``, else a generated NFL)."""
    world = load_world()
    path = path or world_path(world.season)
    if path.exists() and not force:
        raise BuildError(f"{path} exists: pass --force to rebuild it")
    gen, model = load_generation(), load_overall()
    rules = world.roster
    data: EaImport | None = None
    match: TeamMatch | None = None
    if generated:
        maker = PlayerMaker(model, Profiles(load_profiles(), model), gen, load_names(),
                            load_places(), seed)
    else:
        data = load_ea(iteration)
        match = match_teams(data, {t.ea_id: (t.key, t.ea_label) for t in world.fbs})
        maker = PlayerMaker(model, Templates(data.players, model, gen), gen, load_names(),
                            load_places(), seed)
    log(f"building the {world.season} world from "
        f"{'generated players' if generated else f'EA ratings ({iteration})'}, seed {seed}")

    rosters = {t.key: _Roster(t) for t in world.fbs}
    if data is not None:
        by_ea = {t.ea_id: t.key for t in world.fbs}
        for record in data.players:
            team_key = by_ea.get(record.ea_team_id)
            if team_key is not None:
                rosters[team_key].add(_ea_player(record, team_key, world.season, model))
    else:
        for roster in rosters.values():
            _generated_roster(roster, maker, gen, world.season, seed)
    means = {k: r.mean_overall() for k, r in rosters.items() if r.players}
    league = mean(means.values()) if means else 0.0
    for key, roster in rosters.items():
        lift = gen.walk_ons.team_factor * (means.get(key, league) - league)
        _walk_ons(roster, maker, gen, rules, world.season, seed, lift)
    for roster in rosters.values():
        for p in roster.players:
            p.potential, p.dev_trait = potential_and_trait(
                seed, p.key, p.overall, p.eligibility.class_year, gen)

    ordered = [rosters[t.key] for t in world.fbs]
    rows, team_ids = _rows(world, ordered, gen)
    ea_players = [p for r in ordered for p in r.players if p.ea_overall is not None]
    college_players = len(rows["player"])
    pro_league: NflBuild | None = None
    if nfl and not nfl_configured():
        log("no NFL in this config (data/config/leagues/nfl/teams.yaml): college football only")
    elif nfl:
        madden = not generated and madden_cached(nfl_iteration)
        if not generated and not madden:
            log(f"no Madden ratings cached ({nfl_iteration}): the NFL is generated (run "
                "`cfbcoach fetch-ratings --game madden` for the real rosters)")
        strongest = [(t.school, t.key) for t in sorted(world.fbs,
                                                       key=lambda t: (-t.prestige, t.key))]
        pro_league = build_nfl(world.season, StartIds(conference=len(rows["conference"]) + 1,
                                                  team=len(rows["team"]) + 1,
                                                  player=NFL_PLAYER_BASE + 1),
                           seed=seed, generated=not madden, iteration=nfl_iteration,
                           strongest=strongest, log=log)
        for name, extra in pro_league.rows.items():
            rows[name] = [*rows[name], *extra]
    meta: dict[str, Any] = {
        "source": "generated" if generated else "ea",
        "iteration": None if generated else iteration,
        "season": world.season, "seed": seed, "players": college_players,
        "teams": len(rows["team"]), "fbs_teams": len(world.fbs), "fcs_teams": len(world.fcs),
        "ea_players": len(ea_players), "generated_players": college_players - len(ea_players),
        "overall_model": model.definition.iteration,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if pro_league is not None:
        meta["nfl"] = {
            "source": pro_league.source, "iteration": pro_league.iteration,
            "launch": pro_league.launch,
            "teams": len(pro_league.clubs), "players": len(pro_league.rows["player"]),
            "free_agents": len(pro_league.free_agents),
            "overall_model": pro_league.model.definition.iteration}
        # nflverse's real schedule for the season, when data/raw has it: the career plays it
        # (the phone has no data/raw); later seasons are made by the NFL's formula.
        from cfbcoach.defs.nfl_season import load_nfl_season
        from cfbcoach.nfl.season import world_schedules

        games_csv = data_dir() / "raw" / load_nfl_season().nflverse.file
        if games_csv.exists():
            schedules = world_schedules(games_csv, [world.season])
            if schedules:
                meta["nfl"]["schedules"] = schedules
                log(f"NFL: the real {world.season} schedule from nflverse "
                    f"({sum(len(v) for v in schedules.values())} games)")
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, rows, meta)

    # Read back what was stored, read only (opening it for writing would switch it to WAL).
    engine = create_engine(f"sqlite:///file:{path}?mode=ro&uri=true")
    try:
        with engine.connect() as conn:
            by_id = team_ratings(conn, rules)
            keys = {i: k for k, i in team_ids.items()}
            ratings = {keys[i]: r for i, r in by_id.items()}
            stored = conn.execute(select(player.c.id)).all()
    finally:
        engine.dispose()
    if len(stored) != len(rows["player"]):
        raise BuildError(f"{len(stored)} players stored, {len(rows['player'])} built")
    if pro_league is not None and set(by_id) & set(pro_league.team_ids.values()):
        raise BuildError("college team ratings counted NFL players")

    fit = agreement([p.overall for p in ea_players], [p.ea_overall or 0 for p in ea_players]) \
        if ea_players else None
    by_position = {pos: agreement([p.overall for p in ea_players if p.position == pos],
                                  [p.ea_overall or 0 for p in ea_players if p.position == pos])
                   for pos in POSITION_KEYS if any(p.position == pos for p in ea_players)}
    megabytes = path.stat().st_size / 1_000_000
    checks = [*_checks(world, ordered, match, fit, megabytes),
              _roster_checks(ordered, rules, world.season)]
    if pro_league is not None:
        checks += nfl_checks(pro_league, {t.key for t in [*world.fbs, *world.fcs]})
    lines = _summary(world, ordered, checks, ratings, meta)
    if pro_league is not None:
        lines += nfl_summary(pro_league)
    report = report_path(meta["source"], meta["iteration"])
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(_report(world, ordered, lines, data, match, by_position, ratings)
                      + (nfl_report(pro_league) if pro_league is not None else ""),
                      encoding="utf-8")
    lines.append(f"wrote {path} and {report}")
    return BuildResult(path=path, report=report, meta=meta, checks=checks, lines=lines,
                       ratings=ratings)

