"""Rivalry trophies (world/rivalries.yaml's ``trophy`` and ``trophies``): the real trophy games,
who holds each, and the series in this career.

Nothing is stored for them: every regular-season game is kept for the whole career, so a
trophy's meetings are read from the ``game`` table (a pair's regular-season games: a rematch in
a title game or a bowl doesn't move a trophy). The holder is whoever won the latest meeting;
before the career's first one, it's up for grabs (the trophies' real holders before 2026 aren't
in the game). The user's trophies by season go by the school he coached that season (his coach
history), so a move doesn't rewrite them.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.coach import read_coach
from cfbcoach.career.meta import read_career
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import game


@dataclass(frozen=True)
class Trophy:
    key: str
    name: str  # "Paul Bunyan Trophy"
    teams: tuple[str, str]
    rivalry: str | None  # the rivalry's own name, when it has one ("Big Game")


@cache
def all_trophies() -> tuple[Trophy, ...]:
    config = load_season_config()
    out = [Trophy(r.key, r.trophy, r.teams, r.name if r.name != r.trophy else None)
           for r in config.rivalries if r.trophy is not None]
    out += [Trophy(t.key, t.trophy, t.teams, None) for t in config.trophies]
    return tuple(sorted(out, key=lambda t: t.name))


def by_pair() -> dict[frozenset[str], Trophy]:
    return {frozenset(t.teams): t for t in all_trophies()}


@dataclass
class Meeting:
    season: int
    game_id: int
    date: str
    home: str
    away: str
    home_score: int | None
    away_score: int | None
    final: bool

    @property
    def winner(self) -> str | None:
        if not self.final or self.home_score is None or self.away_score is None:
            return None
        return self.home if self.home_score > self.away_score else self.away


def meetings(conn: Connection, teams: Teams) -> dict[str, list[Meeting]]:
    """Each trophy's regular-season games in the career (played and scheduled), oldest first."""
    pairs = by_pair()
    ids = {t.key: t.id for t in teams.by_key.values()}
    wanted = {ids[k] for t in all_trophies() for k in t.teams if k in ids}
    out: dict[str, list[Meeting]] = defaultdict(list)
    rows = conn.execute(select(game.c.id, game.c.season, game.c.date, game.c.home_id,
                               game.c.away_id, game.c.home_score, game.c.away_score,
                               game.c.status)
                        .where(game.c.kind == "regular", game.c.home_id.in_(sorted(wanted)),
                               game.c.away_id.in_(sorted(wanted)))
                        .order_by(game.c.date, game.c.id))
    for r in rows:
        home, away = teams.by_id.get(int(r.home_id)), teams.by_id.get(int(r.away_id))
        if home is None or away is None:
            continue
        trophy = pairs.get(frozenset((home.key, away.key)))
        if trophy is None:
            continue
        out[trophy.key].append(Meeting(int(r.season), int(r.id), str(r.date), home.key, away.key,
                                       r.home_score, r.away_score, r.status == "final"))
    return out


def _user_teams(conn: Connection, season: int, team: str) -> dict[int, str]:
    """The school the user coached each season (his coach history; this season his team)."""
    state = read_coach(conn)
    out: dict[int, str] = {}
    for h in state.history if state is not None else []:
        out.setdefault(h.season, h.team)
    out[season] = team if state is None or state.since <= season else out.get(season, team)
    return out


def trophy_out(t: Trophy, games: Sequence[Meeting], teams: Teams) -> dict[str, Any]:
    played = [m for m in games if m.final]
    holder = played[-1].winner if played else None
    since = None
    if holder is not None:
        since = played[-1].season
        for m in reversed(played):
            if m.winner != holder:
                break
            since = m.season
    series = {k: sum(1 for m in played if m.winner == k) for k in t.teams}
    upcoming = next((m for m in games if not m.final), None)
    return {
        "key": t.key, "name": t.name, "rivalry": t.rivalry,
        "teams": [teams.by_key[k].brief() for k in t.teams],
        "holder": teams.by_key[holder].brief() if holder else None,
        "held_since": since,
        "series": [{"team": k, "wins": series[k]} for k in t.teams],
        "meetings": [{"season": m.season, "game_id": m.game_id, "date": m.date,
                      "home": m.home, "away": m.away, "home_score": m.home_score,
                      "away_score": m.away_score, "winner": m.winner}
                     for m in reversed(played)],
        "next_game": None if upcoming is None else {"game_id": upcoming.game_id,
                                                    "date": upcoming.date,
                                                    "season": upcoming.season},
    }


def trophies_view(conn: Connection) -> dict[str, Any]:
    """TrophiesOut: every trophy game (who holds it, the series, its meetings and next game),
    and the user's: those his school plays for, and the ones he won season by season."""
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    games = meetings(conn, teams)
    listed = [trophy_out(t, games.get(t.key, []), teams) for t in all_trophies()
              if all(k in teams.by_key for k in t.teams)]
    coached = _user_teams(conn, meta.season, meta.team)
    won: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for t in all_trophies():
        for m in games.get(t.key, []):
            mine = coached.get(m.season)
            if m.final and mine is not None and m.winner == mine:
                other = m.away if m.home == mine else m.home
                won[m.season].append({"key": t.key, "name": t.name, "game_id": m.game_id,
                                      "school": teams.by_key[mine].school,
                                      "opponent": teams.by_key[other].brief()})
    return {
        "team": teams.by_key[meta.team].brief(),
        "trophies": listed,
        "yours": [t["key"] for t in listed if meta.team in (x["key"] for x in t["teams"])],
        "holding": [t["key"] for t in listed
                    if t["holder"] is not None and t["holder"]["key"] == meta.team],
        "won": [{"season": s, "trophies": sorted(w, key=lambda x: x["name"])}
                for s, w in sorted(won.items(), reverse=True)],
    }
