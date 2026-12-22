"""One snap engine, each league's rules (docs/ENGINE.md, "League rules").

``football_for(league)`` is the compiled football definitions a game in ``league`` plays by:
college football's files in ``data/config/football/``, and for the NFL its override files in
``data/config/leagues/nfl/football/`` merged over them (the clock, tries, the dynamic kickoff,
overtime with ties, the coordinators' charts and the tuning). A game between two NFL teams plays
by ``football_for("nfl")``: ``Game(setup)`` takes it from ``GameSetup.league``, or pass it as
``Game(setup, football_for("nfl"))``. Read once per config folder and league.
"""

from cfbcoach.engine.config import LEAGUES, Football, load_football

__all__ = ["LEAGUES", "football_for", "league_of_levels"]


def football_for(league: str) -> Football:
    """The football definitions ``league`` ("ncaa" or "nfl") plays by (cached).
    ``ValueError`` for an unknown league."""
    return load_football(league)


def league_of_levels(home_level: str, away_level: str) -> str:
    """The league two teams' game is played under, by their levels: "nfl" when both are NFL
    teams, else college football. ``ValueError`` for an NFL team against a college one."""
    nfl = (home_level == "NFL", away_level == "NFL")
    if all(nfl):
        return "nfl"
    if any(nfl):
        raise ValueError("an NFL team can't play a college team")
    return "ncaa"
