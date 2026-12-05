"""The game engine (docs/ENGINE.md): one snap engine for every game an FBS team plays, and a
score model for FCS against FCS (``engine.fast``).

- ``play_game(setup)`` plays a game from its setup and returns its ``GameReport``.
- ``play_exhibition(conn, home, away, seed=..., neutral=..., playbooks=...)`` plays two teams
  from a world or save database (FCS teams get their generated lineup).
- ``playbook_catalog()`` lists the playbooks a team can be given.
- ``load_teams(conn, keys, season=..., unavailable=..., playbooks=...)`` loads teams for M3's
  weekly games; ``play_fast(home_key, away_key, home_rating=..., away_rating=..., key=...,
  seed=..., neutral=...)`` is the score model for FCS against FCS.
- ``Game(setup)`` steps through a game snap by snap (``engine.game``).
"""

from collections.abc import Mapping

from sqlalchemy import Connection

from cfbcoach.engine.config import load_football
from cfbcoach.engine.fast import FastResult, play_fast
from cfbcoach.engine.game import Game
from cfbcoach.engine.inputs import GamePlan, GameSetup, PlayerInput, TeamInput
from cfbcoach.engine.load import load_teams, season_of
from cfbcoach.engine.report import GameReport

__all__ = ["FastResult", "Game", "GamePlan", "GameReport", "GameSetup", "PlayerInput",
           "TeamInput", "exhibition_key", "exhibition_setup", "load_teams", "play_exhibition",
           "play_fast", "play_game", "playbook_catalog"]

PLAYBOOK_SLOTS = ("home_offense", "home_defense", "away_offense", "away_defense")


def play_game(setup: GameSetup) -> GameReport:
    """Play a game from its setup."""
    return Game(setup).run()


def exhibition_key(season: int, home: str, away: str, neutral: bool) -> str:
    return f"exh-{season}-{away}{'vs' if neutral else '@'}{home}"


def play_exhibition(conn: Connection, home: str, away: str, *, seed: int, neutral: bool = False,
                    playbooks: Mapping[str, str] | None = None) -> GameReport:
    """One game between any two teams in ``conn``'s world or save, FBS or FCS. ``playbooks``
    can set "home_offense", "home_defense", "away_offense" and "away_defense" (playbook keys).
    ``ValueError`` for an unknown team, the same team twice, or an unknown playbook."""
    if home == away:
        raise ValueError(f"{home} can't play itself")
    chosen = dict(playbooks or {})
    unknown = sorted(set(chosen) - set(PLAYBOOK_SLOTS))
    if unknown:
        raise ValueError(f"unknown playbook slots {unknown}: use {PLAYBOOK_SLOTS}")
    return play_game(exhibition_setup(conn, home, away, seed=seed, neutral=neutral,
                                      playbooks=chosen))


def exhibition_setup(conn: Connection, home: str, away: str, *, seed: int,
                     neutral: bool = False, playbooks: Mapping[str, str] | None = None
                     ) -> GameSetup:
    """The setup ``play_exhibition`` plays (for a game watched snap by snap). Same errors."""
    if home == away:
        raise ValueError(f"{home} can't play itself")
    chosen = dict(playbooks or {})
    unknown = sorted(set(chosen) - set(PLAYBOOK_SLOTS))
    if unknown:
        raise ValueError(f"unknown playbook slots {unknown}: use {PLAYBOOK_SLOTS}")
    season = season_of(conn)
    teams = load_teams(conn, [home, away], season=season, playbooks={
        home: (chosen.get("home_offense"), chosen.get("home_defense")),
        away: (chosen.get("away_offense"), chosen.get("away_defense"))})
    return GameSetup(teams[home], teams[away], exhibition_key(season, home, away, neutral),
                     seed, neutral=neutral, season=season)


def playbook_catalog() -> dict[str, list[dict[str, str]]]:
    """Every playbook a team can be given: ``{"offense": [{"key", "name", "summary"}],
    "defense": [...]}``, each by name."""
    fb = load_football()
    return {
        "offense": [{"key": b.key, "name": b.name, "summary": b.summary}
                    for b in sorted(fb.offense_books.values(), key=lambda b: b.name)],
        "defense": [{"key": b.key, "name": b.name, "summary": b.summary}
                    for b in sorted(fb.defense_books.values(), key=lambda b: b.name)],
    }
