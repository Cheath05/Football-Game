"""What an engine-played NFL game needs to be watched again: its setup (docs/LIVE.md, "NFL games"),
kept as each game is stored, however it was played (watched or by the season loop).

College football keeps a setup in the user's own games' reports (``game_report``). The NFL has 285
games a season and any of them can be watched, so its setups are kept small, in ``game_meta`` rows
of bulk data (``persistence.schema.BULK``: left out when a save's metadata is read as a whole):

- ``bulk:nfl-game:<season>:<game id>``: the game's setup without its players (the seed, the key, the
  playbooks and plans), and for each side a squad and its players' ids in order;
- ``bulk:nfl-squad:<season>:<team>:<n>``: a team's players as the engine played them (name,
  position, number, ratings). The next game points at the same squad while every one of its players
  is in it unchanged (the injured are simply left off its list), so a team has a few a season.

Values are JSON strings of zlib-compressed JSON. ``prune`` keeps this season's and last season's, as
college football keeps its reports. A quick result has no setup: its ``nfl_game.periods`` says
``"quick": true``.
"""

import base64
import json
import zlib
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.engine.inputs import GameSetup, TeamInput
from cfbcoach.persistence.schema import BULK, game_meta

GAME = f"{BULK}nfl-game:"
SQUAD = f"{BULK}nfl-squad:"
SEASONS = 2  # this season's and last season's replays are kept (as college's reports are)

QUICK = ("This game was a quick result: a score and a made-up box score, with no plays behind "
         "them, so there is nothing to watch.")
OLD = "Replays are kept for this season and last season, and this game is older."
BEFORE = "This game was played before NFL replays were kept."
CHANGED = ("The game engine has changed since this game was played, so playing it again gives a "
           "different game: it can't be watched. Its result and box score stand.")


def _pack(value: Any) -> str:
    raw = json.dumps(value, separators=(",", ":")).encode()
    return json.dumps(base64.b85encode(zlib.compress(raw, 6)).decode())


def _unpack(text: str) -> Any:
    return json.loads(zlib.decompress(base64.b85decode(json.loads(text))))


def _read(conn: Connection, key: str) -> Any:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == key)).scalar()
    return None if raw is None else _unpack(raw)


def _keys(conn: Connection, prefix: str) -> list[str]:
    """The rows whose key starts with ``prefix`` (a range of the primary key's index)."""
    found: list[str] = list(conn.execute(select(game_meta.c.key).where(
        game_meta.c.key >= prefix, game_meta.c.key < prefix + "\uffff")).scalars())
    return found


def _squad(conn: Connection, season: int, team: str, players: list[list[Any]]) -> int:
    """The number of a squad of ``team``'s that holds every one of ``players`` as he is now: its
    latest, or a new one (the latest's players brought up to date)."""
    prefix = f"{SQUAD}{season}:{team}:"
    numbers = sorted(int(k[len(prefix):]) for k in _keys(conn, prefix))
    known: dict[int, list[Any]] = {}
    if numbers:
        known = {int(p[0]): p for p in _read(conn, f"{prefix}{numbers[-1]}")}
        if all(known.get(int(p[0])) == p for p in players):
            return numbers[-1]
    known.update({int(p[0]): p for p in players})
    n = numbers[-1] + 1 if numbers else 1
    conn.execute(game_meta.insert(), [{"key": f"{prefix}{n}",
                                       "value": _pack([known[i] for i in sorted(known)])}])
    return n


def keep(conn: Connection, game_id: int, setup: GameSetup) -> None:
    """Keep ``setup`` with the NFL game ``game_id``, which was just played from it."""
    from cfbcoach.live.setup import setup_json

    out = setup_json(setup)
    for side in ("home", "away"):
        team = out[side]
        players = team.pop("players")
        team["squad"] = _squad(conn, setup.season, team["key"], players)
        team["ids"] = [p[0] for p in players]
    key = f"{GAME}{setup.season}:{game_id}"
    conn.execute(game_meta.delete().where(game_meta.c.key == key))
    conn.execute(game_meta.insert(), [{"key": key, "value": _pack(out)}])


def setup_of(home: object, away: object, *, key: str, seed: int, season: int, neutral: bool,
             playoff: bool) -> GameSetup | None:
    """The setup of an NFL game between two teams from ``Simulator.load_teams`` (None when they
    aren't the engine's: a test's fake)."""
    if not isinstance(home, TeamInput) or not isinstance(away, TeamInput):
        return None
    return GameSetup(home, away, key, seed, neutral=neutral, season=season, league="nfl",
                     playoff=playoff)


def load(conn: Connection, season: int, game_id: int) -> GameSetup | None:
    """The setup kept with an NFL game, or None."""
    from cfbcoach.live.setup import setup_from_json

    data = _read(conn, f"{GAME}{season}:{game_id}")
    if data is None:
        return None
    for side in ("home", "away"):
        team = data[side]
        squad = _read(conn, f"{SQUAD}{season}:{team['key']}:{team.pop('squad')}")
        if squad is None:
            return None
        by_id = {p[0]: p for p in squad}
        team["players"] = [by_id[i] for i in team.pop("ids")]
    return setup_from_json(data)


def kept(conn: Connection, season: int) -> frozenset[int]:
    """The season's NFL games that can be watched again."""
    prefix = f"{GAME}{season}:"
    return frozenset(int(k[len(prefix):]) for k in _keys(conn, prefix))


def why_not(row: Any, current: int) -> str:
    """Why the finished NFL game ``row`` (an ``nfl_game``), which has no setup kept, can't be
    watched again. ``current`` is the career's season."""
    if row.periods and json.loads(row.periods).get("quick"):
        return QUICK
    return OLD if int(row.season) <= current - SEASONS else BEFORE


def prune(conn: Connection, current: int) -> None:
    """At the start of season ``current``: the replays from before last season go."""
    for prefix in (GAME, SQUAD):
        old = [k for k in _keys(conn, prefix)
               if int(k[len(prefix):].split(":", 1)[0]) <= current - SEASONS]
        for i in range(0, len(old), 500):
            conn.execute(game_meta.delete().where(game_meta.c.key.in_(old[i:i + 500])))
