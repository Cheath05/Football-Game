"""Teams as the engine plays them (``TeamInput``), from a world or save database: the roster with
every player's ratings, the playbooks and the game plan. FCS teams, which have no stored roster,
get their generated lineup (``fcs.py``).

``load_teams`` loads any number of teams with two queries (the teams, then all their players
with their ratings), so a season can load every team every week. A team's playbooks are given
(M6 stores them) or the AI's: chosen by how the roster fits each playbook, with a nudge from the
team's key so teams with similar rosters don't all run the same thing. Deterministic either way.
"""

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from sqlalchemy import Connection, func, select

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, uniform
from cfbcoach.defs.common import DefModel, Slug
from cfbcoach.defs.loader import load_world, load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.engine.config import load_football
from cfbcoach.engine.fcs import fcs_lineup
from cfbcoach.engine.inputs import DEFAULT_COORDINATOR, GamePlan, PlayerInput, TeamInput
from cfbcoach.persistence.schema import game_meta, player, player_attr, season, team
from cfbcoach.world.team_ratings import rate_lineup

DEFAULT_WORLD_SEED = 2026
_INDEX = {k: i for i, k in enumerate(ATTRIBUTE_KEYS)}
Playbooks = tuple[str | None, str | None]  # (offense, defense); None takes the AI's


def season_of(conn: Connection) -> int:
    """The database's season (the latest)."""
    year = conn.execute(select(func.max(season.c.year))).scalar()
    if year is None:
        raise ValueError("the database has no season")
    return int(year)


def world_seed(conn: Connection) -> int:
    """The seed the world was built with (it seeds FCS lineups)."""
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    if raw:
        try:
            value = json.loads(raw).get("seed")
        except (ValueError, AttributeError):
            value = None
        if isinstance(value, int):
            return value
    return DEFAULT_WORLD_SEED


class Measure(DefModel):
    mean: float
    sd: float = Field(gt=0)


Measures = Literal["qb_speed", "qb_arm", "wr", "te", "rb", "fb", "ol", "dt", "edge", "lb", "db"]


class PlaybookFitDef(DefModel):
    measures: dict[Measures, Measure]
    offense: dict[Slug, dict[Measures, float]]
    defense: dict[Slug, dict[Measures, float]]
    nudge: float = Field(ge=0)


def load_playbook_fit() -> PlaybookFitDef:
    return _fit(config_dir())


@cache
def _fit(root: Path) -> PlaybookFitDef:
    return load_yaml(root / "football" / "playbook_fit.yaml", PlaybookFitDef)


def _top(players: tuple[PlayerInput, ...], pos: str, n: int, value: str | None = None) -> float:
    """The average of the best ``n`` at ``pos`` (by overall, or by one rating)."""
    if value is None:
        values = sorted((p.overall for p in players if p.pos == pos), reverse=True)[:n]
    else:
        i = _INDEX[value]
        values = sorted((p.ratings[i] for p in players if p.pos == pos), reverse=True)[:n]
    return sum(values) / len(values) if values else 50.0


def roster_measures(players: tuple[PlayerInput, ...]) -> dict[str, float]:
    """What a roster is strong in, for fitting playbooks (playbook_fit.yaml's measures)."""
    return {
        "qb_speed": _top(players, "QB", 1, "speed"),
        "qb_arm": (_top(players, "QB", 1, "throw_accuracy_mid")
                   + _top(players, "QB", 1, "throw_accuracy_deep")) / 2,
        "wr": _top(players, "WR", 4),
        "te": _top(players, "TE", 2),
        "rb": _top(players, "RB", 1),
        "fb": _top(players, "FB", 1),
        "ol": (_top(players, "OT", 2, "run_block") * 2 + _top(players, "OG", 2, "run_block") * 2
               + _top(players, "C", 1, "run_block")) / 5,
        "dt": _top(players, "DT", 3),
        "edge": _top(players, "EDGE", 2),
        "lb": _top(players, "LB", 4),
        "db": (_top(players, "CB", 3) + _top(players, "S", 3)) / 2,
    }


def default_playbooks(key: str, players: tuple[PlayerInput, ...]) -> tuple[str, str]:
    """The AI's offense and defense for a team: the best fit of its roster, nudged by its key."""
    fb = load_football()
    fit = load_playbook_fit()
    raw = roster_measures(players)
    z = {k: (raw[k] - m.mean) / m.sd for k, m in fit.measures.items()}
    rng = derive_random(0, "playbooks", key)

    def best(table: dict[str, dict[Measures, float]], books: Mapping[str, object]) -> str:
        scores = {name: sum(w * z[m] for m, w in weights.items())
                  + uniform(rng, -fit.nudge, fit.nudge)
                  for name, weights in sorted(table.items())}
        known = [name for name in scores if name in books]
        return max(known, key=lambda name: (scores[name], name)) if known else min(books)

    return best(fit.offense, fb.offense_books), best(fit.defense, fb.defense_books)


def load_teams(conn: Connection, keys: Iterable[str], *, season: int,
               unavailable: frozenset[int] | set[int] = frozenset(),
               playbooks: Mapping[str, Playbooks] | None = None,
               depth: Mapping[str, Mapping[str, Sequence[int]]] | None = None,
               plans: Mapping[str, GamePlan] | None = None,
               coordinators: Mapping[str, tuple[int, int, int]] | None = None,
               ) -> dict[str, TeamInput]:
    """The teams ``keys`` as the engine plays them, by key, in two queries.

    ``unavailable`` are player ids left out of the lineups (injured). ``playbooks`` maps a team's
    key to its (offense, defense) playbook keys (None, or a team left out, takes the AI's).
    FCS teams get their generated lineup. ``ValueError`` for an unknown team or playbook.

    From M6, a career also passes each team's stored ``depth`` chart (position -> player ids,
    best first; "KR" and "PR" name the returners), game ``plans`` and ``coordinators`` (OC, DC
    and special-teams ratings, 0-100). Teams left out get the automatic chart, the default plan
    and the default coordinators, as before."""
    wanted = list(dict.fromkeys(keys))
    rows = {r.key: r for r in conn.execute(
        select(team.c.id, team.c.key, team.c.school, team.c.nickname, team.c.abbr,
               team.c.color_primary, team.c.color_secondary, team.c.level, team.c.state,
               team.c.fcs_rating).where(team.c.key.in_(wanted)))}
    missing = [k for k in wanted if k not in rows]
    if missing:
        raise ValueError(f"unknown team{'s' if len(missing) > 1 else ''} "
                         f"{', '.join(repr(k) for k in missing)}")
    ids = {r.id: r.key for r in rows.values()}
    by_team: dict[str, list[PlayerInput]] = defaultdict(list)
    cols = [player_attr.c[k] for k in ATTRIBUTE_KEYS]
    result = conn.execute(
        select(player.c.team_id, player.c.id, player.c.first_name, player.c.last_name,
               player.c.position, player.c.jersey, player.c.overall, *cols)
        .join(player_attr, player_attr.c.player_id == player.c.id)
        .where(player.c.team_id.in_(list(ids)), player.c.status == "active")
        .order_by(player.c.id))
    for r in result:
        if r[1] in unavailable:
            continue
        by_team[ids[r[0]]].append(PlayerInput(id=r[1], name=f"{r[2]} {r[3]}", pos=r[4],
                                              jersey=r[5], overall=r[6], ratings=r[7:]))
    fb = load_football()
    rules = load_world().roster
    seed: int | None = None
    chosen = playbooks or {}
    out: dict[str, TeamInput] = {}
    for key in wanted:
        row = rows[key]
        players = tuple(by_team.get(key, ()))
        rating: int | None
        if not players:
            if row.fcs_rating is None:
                raise ValueError(f"{key} has no players and no FCS rating")
            if seed is None:
                seed = world_seed(conn)
            players = tuple(p for p in fcs_lineup(row.id, row.key, row.state,
                                                  int(row.fcs_rating), season, seed)
                            if p.id not in unavailable)
            rating = int(row.fcs_rating)
        else:
            by_position: dict[str, list[int]] = defaultdict(list)
            for p in players:
                by_position[p.pos].append(p.overall)
            rating = rate_lineup(by_position, rules).overall
        offense, defense = chosen.get(key, (None, None))
        if offense is None or defense is None:
            ai_offense, ai_defense = default_playbooks(key, players)
            offense = offense or ai_offense
            defense = defense or ai_defense
        if offense not in fb.offense_books:
            raise ValueError(f"{key}: no offensive playbook {offense!r}")
        if defense not in fb.defense_books:
            raise ValueError(f"{key}: no defensive playbook {defense!r}")
        chart = (depth or {}).get(key, {})
        oc, dc, st = (coordinators or {}).get(key, (DEFAULT_COORDINATOR,) * 3)
        out[key] = TeamInput(key=row.key, school=row.school, nickname=row.nickname,
                             abbr=row.abbr, color_primary=row.color_primary,
                             color_secondary=row.color_secondary, level=row.level,
                             players=players, offense=offense, defense=defense,
                             plan=(plans or {}).get(key, GamePlan()), oc=oc, dc=dc, st=st,
                             rating=rating,
                             depth=tuple((pos, tuple(ids)) for pos, ids in sorted(chart.items())
                                         if pos not in ("KR", "PR")),
                             returners=(_first(chart.get("KR")), _first(chart.get("PR"))))
    return out


def _first(ids: Sequence[int] | None) -> int | None:
    return ids[0] if ids else None


def load_team(conn: Connection, key: str, season_year: int | None = None, *,
              offense: str | None = None, defense: str | None = None) -> TeamInput:
    """One team (``load_teams`` for a single key)."""
    year = season_year if season_year is not None else season_of(conn)
    return load_teams(conn, [key], season=year, playbooks={key: (offense, defense)})[key]
