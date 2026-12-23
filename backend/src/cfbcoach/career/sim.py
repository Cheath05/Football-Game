"""The career's one door to the game engine (docs/ENGINE.md): loading teams for a week, playing a
game on the snap engine, the score model for FCS against FCS, and a team's default playbooks.

Everything else in ``career`` goes through a ``Simulator``, so tests can put a fake in its place.
``EngineSim`` is the real one. Teams are opaque here: what ``load_teams`` returns goes back into
``play`` unchanged.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, cast

from sqlalchemy import Connection

Periods = tuple[tuple[int, ...], tuple[int, ...]]  # (home, away): Q1..Q4, then one per OT
Playbooks = tuple[str | None, str | None]  # (offense, defense) playbook keys
Depth = Mapping[str, Sequence[int]]  # position (and "KR", "PR") -> player ids, best first
Plan = Mapping[str, int | None]  # game-plan sliders (engine.inputs.GamePlan's fields)
Coordinators = tuple[int, int, int]  # OC, DC and special-teams play-calling, 0-100


@dataclass(frozen=True)
class Played:
    """A finished game as the career stores it."""

    home: int  # final scores
    away: int
    overtimes: int
    periods: Periods
    # (home, away) TeamStats and PlayerLines (docs/ENGINE.md); None from the score model.
    team_stats: tuple[dict[str, Any], dict[str, Any]] | None = None
    players: tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]] | None = None
    injuries: tuple[dict[str, Any], ...] = ()  # ENGINE.md's Injury JSON
    report: dict[str, Any] | None = None  # the whole GameReport JSON, when it was kept


class Simulator(Protocol):
    def load_teams(self, conn: Connection, keys: Iterable[str], *, season: int,
                   unavailable: frozenset[int], playbooks: Mapping[str, Playbooks],
                   depth: Mapping[str, Depth] | None = None,
                   plans: Mapping[str, Plan] | None = None,
                   coordinators: Mapping[str, Coordinators] | None = None,
                   ) -> Mapping[str, object]:
        """The teams ``keys`` ready to play, ``unavailable`` players (injured) left out, with
        their stored depth charts, game plans and coordinators where given."""
        ...

    def auto_depth(self, conn: Connection, key: str, *, season: int) -> dict[str, list[int]]:
        """The depth chart the engine would play ``key`` with: position -> ids, best first."""
        ...

    def playbook_scores(self, conn: Connection, keys: Iterable[str], *, season: int
                        ) -> dict[str, tuple[dict[str, float], dict[str, float]]]:
        """How well each team's roster fits each offense and defense (z-score sums)."""
        ...

    def play(self, home: object, away: object, *, key: str, seed: int, season: int,
             neutral: bool, keep_report: bool) -> Played:
        """A game on the snap engine between two teams from ``load_teams``."""
        ...

    def play_fast(self, home_key: str, away_key: str, *, home_rating: float,
                  away_rating: float, key: str, seed: int, neutral: bool) -> Played:
        """The score model (FCS against FCS)."""
        ...

    def default_playbooks(self, conn: Connection, keys: Iterable[str], *,
                          season: int) -> dict[str, tuple[str, str]]:
        """Each team's AI playbooks, for a new career's ``team_scheme``."""
        ...


class EngineSim:
    """The real engine (cfbcoach.engine)."""

    def load_teams(self, conn: Connection, keys: Iterable[str], *, season: int,
                   unavailable: frozenset[int], playbooks: Mapping[str, Playbooks],
                   depth: Mapping[str, Depth] | None = None,
                   plans: Mapping[str, Plan] | None = None,
                   coordinators: Mapping[str, Coordinators] | None = None,
                   ) -> Mapping[str, object]:
        from cfbcoach.engine import GamePlan, load_teams

        return load_teams(conn, keys, season=season, unavailable=unavailable,
                          playbooks=playbooks, depth=depth, coordinators=coordinators,
                          plans={k: GamePlan(**dict(v)) for k, v in (plans or {}).items()})

    def auto_depth(self, conn: Connection, key: str, *, season: int) -> dict[str, list[int]]:
        from cfbcoach.engine import load_teams
        from cfbcoach.engine.config import load_football
        from cfbcoach.engine.game import composite_spec
        from cfbcoach.engine.lineup import auto_depth

        team = load_teams(conn, [key], season=season)[key]
        return auto_depth(team, composite_spec(load_football()))

    def playbook_scores(self, conn: Connection, keys: Iterable[str], *, season: int
                        ) -> dict[str, tuple[dict[str, float], dict[str, float]]]:
        from cfbcoach.engine import load_teams
        from cfbcoach.engine.config import load_football
        from cfbcoach.engine.load import load_playbook_fit, roster_measures

        fb, fit = load_football(), load_playbook_fit()
        out = {}
        for key, team in load_teams(conn, keys, season=season).items():
            raw = roster_measures(team.players)
            z = {k: (raw[k] - m.mean) / m.sd for k, m in fit.measures.items()}
            offense = {name: sum(w * z[m] for m, w in weights.items())
                       for name, weights in fit.offense.items() if name in fb.offense_books}
            defense = {name: sum(w * z[m] for m, w in weights.items())
                       for name, weights in fit.defense.items() if name in fb.defense_books}
            out[key] = (offense, defense)
        return out

    def play(self, home: object, away: object, *, key: str, seed: int, season: int,
             neutral: bool, keep_report: bool) -> Played:
        from cfbcoach.engine import GameSetup, TeamInput, play_game

        setup = GameSetup(key=key, seed=seed, season=season, home=cast(TeamInput, home),
                          away=cast(TeamInput, away), neutral=neutral)
        return self._played(setup, play_game(setup), keep_report)

    def play_league(self, home: object, away: object, *, key: str, seed: int, season: int,
                    neutral: bool, league: str, playoff: bool,
                    keep_report: bool = False) -> Played:
        """A game under ``league``'s rules (the NFL's: engine.leagues); a playoff game can't end
        in a tie."""
        from cfbcoach.engine import Game, GameSetup, TeamInput
        from cfbcoach.engine.leagues import football_for

        setup = GameSetup(key=key, seed=seed, season=season, home=cast(TeamInput, home),
                          away=cast(TeamInput, away), neutral=neutral, league=league,
                          playoff=playoff)
        return self._played(setup, Game(setup, football_for(league)).run(), keep_report)

    def _played(self, setup: Any, report: Any, keep_report: bool) -> Played:
        if keep_report:
            from cfbcoach.live.setup import setup_json

            full = report.to_json()
            full["commands"] = []
            full["live_setup"] = setup_json(setup)  # to watch it again (about 13 KB compressed)
            sides = (full["home"], full["away"])
            return Played(
                home=sides[0]["score"], away=sides[1]["score"], overtimes=full["overtimes"],
                periods=(tuple(sides[0]["periods"]), tuple(sides[1]["periods"])),
                team_stats=(full["team_stats"]["home"], full["team_stats"]["away"]),
                players=(full["players"]["home"], full["players"]["away"]),
                injuries=tuple(full["injuries"]), report=full)
        # Without the play log: the box score and lines only (cheaper than the whole report).
        return Played(
            home=report.score[0], away=report.score[1], overtimes=report.overtimes,
            periods=(tuple(report.periods[0]), tuple(report.periods[1])),
            team_stats=(report.team_stats(0), report.team_stats(1)),
            players=(report.player_lines(0), report.player_lines(1)),
            injuries=tuple(i.to_json() for i in report.injuries))

    def play_fast(self, home_key: str, away_key: str, *, home_rating: float,
                  away_rating: float, key: str, seed: int, neutral: bool) -> Played:
        from cfbcoach.engine import play_fast

        r = play_fast(home_key, away_key, home_rating=home_rating, away_rating=away_rating,
                      key=key, seed=seed, neutral=neutral)
        return Played(home=r.home, away=r.away, overtimes=r.overtimes,
                      periods=(tuple(r.periods[0]), tuple(r.periods[1])))

    def default_playbooks(self, conn: Connection, keys: Iterable[str], *,
                          season: int) -> dict[str, tuple[str, str]]:
        from cfbcoach.engine import load_teams

        return {key: (t.offense, t.defense)
                for key, t in load_teams(conn, keys, season=season).items()}


def play_league(sim: Simulator, home: object, away: object, *, key: str, seed: int,
                season: int, neutral: bool, league: str, playoff: bool,
                keep_report: bool = False) -> Played:
    """A game in another league than college football's (the NFL), on ``sim``'s
    ``play_league`` when it has one (the real engine), else its ``play`` (test fakes)."""
    league_play = getattr(sim, "play_league", None)
    if league_play is None:
        return sim.play(home, away, key=key, seed=seed, season=season, neutral=neutral,
                        keep_report=keep_report)
    extra = {"keep_report": True} if keep_report else {}
    played: Played = league_play(home, away, key=key, seed=seed, season=season,
                                 neutral=neutral, league=league, playoff=playoff, **extra)
    return played


def default_sim() -> Simulator:
    return EngineSim()
