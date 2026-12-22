"""An NFL game watched live (docs/LIVE.md, "NFL games"): which games can be, loading the two teams
as the season loop would for that day, storing the game when it ends exactly as the loop stores
one, and watching a finished one again.

- **Which:** the games of the NFL's next game day, when it's within ``AHEAD`` days of the
  career's date (as the user's own game can be watched any time in its week). The game's day is
  the NFL's next event in every way that matters to it, and nothing of college football's touches
  the NFL, so the game is the one the season loop would play that day.
- **Before it:** the week's injury clocks drop and the clubs make their moves with its first game
  (``season.start_week``).
  ``start`` does it in a transaction it rolls back, so a game left unfinished changes nothing;
  ``finish`` does it again.
- **After it:** the rest of the day is left for the advance, which plays only games still
  scheduled. When the watched game was the day's last, ``finish`` ends the day itself (the
  headlines, the playoffs' next round, the champion). The career's date doesn't move.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.sim import Played, Simulator
from cfbcoach.engine.inputs import GameSetup
from cfbcoach.nfl import replays
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.state import NflState, write_state
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.nfl.teams import load_nfl_teams

AHEAD = 7  # days before a game day from which its games can be watched


class NflWatchError(ValueError):
    """An NFL game that can't be watched (or stored as watched, or watched again): the message
    says why."""


@dataclass(frozen=True)
class NflWatch:
    game_id: int
    setup: GameSetup
    day: str  # ISO date
    name: str | None  # a playoff game's name


def game_day(conn: Connection, meta: CareerMeta, state: NflState | None = None) -> date | None:
    """The NFL's next game day, when its games can be watched now (within ``AHEAD`` days)."""
    found = state if state is not None else nfl_season.active_state(conn, meta)
    if found is None or not found.scheduled or found.done:
        return None
    first = conn.execute(select(func.min(nfl_game.c.date)).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled")).scalar()
    if first is None:
        return None
    day = date.fromisoformat(first)
    return day if day <= date.fromisoformat(meta.game_date) + timedelta(days=AHEAD) else None


def _row(conn: Connection, game_id: int) -> Any:
    row = conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).first()
    if row is None:
        raise NflWatchError(f"no NFL game {game_id}")
    return row


def _playable(conn: Connection, meta: CareerMeta, row: Any) -> None:
    if row.season != meta.season:
        raise NflWatchError("this game isn't in this season")
    if row.status != "scheduled":
        raise NflWatchError("this game has been played")
    day = game_day(conn, meta)
    if day is None or row.date != day.isoformat():
        raise NflWatchError("only the coming game day's NFL games can be watched, from "
                            f"{AHEAD} days before it: sim closer to this one first")


def _up_to(conn: Connection, meta: CareerMeta, sim: Simulator, day: date) -> NflState:
    """Run what the NFL has before that day's games (the All-Pro teams, NFL Honors), so the game
    is played, and everything written, as if the season had gone day by day."""
    while (event := nfl_season.next_event(conn, meta)) is not None and event[0] <= day \
            and event[1] != "nfl_games":
        nfl_season.run_event(conn, meta, sim, *event)
    state = nfl_season.active_state(conn, meta)
    if state is None:
        raise NflWatchError("the NFL season is over: there's no game to watch")
    return state


def start(conn: Connection, game_id: int, sim: Simulator) -> NflWatch:
    """The NFL game ``game_id``, ready to watch. Leaves ``conn`` rolled back: it changes
    nothing."""
    meta = read_career(conn)
    row = _row(conn, game_id)
    try:
        _playable(conn, meta, row)
        state = _up_to(conn, meta, sim, date.fromisoformat(row.date))
        teams = load_nfl_teams(conn, meta.season)
        home, away = teams.by_id[row.home_id].key, teams.by_id[row.away_id].key
        nfl_season.start_week(conn, meta, state, int(row.week), date.fromisoformat(row.date))
        loaded = nfl_season.load_day(conn, sim, meta.season, [home, away],
                                     nfl_season.injured(conn))
    finally:
        conn.rollback()
    setup = replays.setup_of(loaded[home], loaded[away], key=row.key, seed=meta.seed,
                             season=meta.season, neutral=bool(row.neutral),
                             playoff=row.kind != "regular")
    if setup is None:
        raise NflWatchError("live games need the game engine")
    return NflWatch(game_id, setup, str(row.date), row.name)


def played_of(report: dict[str, Any]) -> Played:
    """A finished live game's report as the season loop's ``Played``."""
    h, a = report["home"], report["away"]
    return Played(home=h["score"], away=a["score"], overtimes=report["overtimes"],
                  periods=(tuple(h["periods"]), tuple(a["periods"])),
                  team_stats=(report["team_stats"]["home"], report["team_stats"]["away"]),
                  players=(report["players"]["home"], report["players"]["away"]),
                  injuries=tuple(report["injuries"]))


def finish(conn: Connection, w: NflWatch, report: dict[str, Any], sim: Simulator) -> None:
    """Store the watched game as ``season.play_day`` stores one, with its setup to watch again.
    ``conn`` must not be in a transaction."""
    with conn.begin():
        meta = read_career(conn)
        row = _row(conn, w.game_id)
        if row.status != "scheduled":
            raise NflWatchError("this game was played while you watched it: the watched game "
                                "isn't stored")
        day = date.fromisoformat(w.day)
        state = _up_to(conn, meta, sim, day)
        nfl_season.start_week(conn, meta, state, int(row.week), day)
        played = played_of(report)
        nfl_season.store_result(conn, row, played)
        replays.keep(conn, w.game_id, w.setup)
        nfl_season.record_injuries(conn, played.injuries)
        left = conn.execute(select(func.count()).select_from(nfl_game).where(
            nfl_game.c.season == meta.season, nfl_game.c.date == w.day,
            nfl_game.c.status == "scheduled")).scalar()
        if not left:
            nfl_season.end_day(conn, meta, load_nfl_teams(conn, meta.season), state, day)
        write_state(conn, state)


def again(conn: Connection, game_id: int) -> GameSetup:
    """A finished NFL game's setup, to watch it again: checked to give the stored result (after
    an update to the engine it may not)."""
    from cfbcoach.engine import Game

    meta = read_career(conn)
    row = _row(conn, game_id)
    if row.status != "final":
        raise NflWatchError("this game hasn't been played yet")
    setup = replays.load(conn, int(row.season), game_id)
    if setup is None:
        raise NflWatchError(replays.why_not(row, meta.season))
    score = Game(setup).run().score
    if (score[0], score[1]) != (row.home_score, row.away_score):
        raise NflWatchError(replays.CHANGED)
    return setup
