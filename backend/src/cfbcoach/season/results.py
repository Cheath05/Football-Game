"""A played game's result, as standings and rankings read it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GameResult:
    home: str  # with neutral, the nominal home team
    away: str
    home_points: int
    away_points: int
    week: int = 0  # orders results (streaks, "this week"); postseason games count on past the last
    conference: bool = False  # counts in the conference standings
    neutral: bool = False
    # A game that may end level (an NFL regular-season game, GameSetup.allow_tie); college
    # games can't.
    tie_allowed: bool = False

    def __post_init__(self) -> None:
        if self.home == self.away:
            raise ValueError(f"{self.home} can't play itself")
        if self.home_points == self.away_points and not self.tie_allowed:
            raise ValueError(f"{self.home}-{self.away}: college games can't end level")

    @property
    def tied(self) -> bool:
        return self.home_points == self.away_points

    @property
    def winner(self) -> str:
        """The winner's key. ``ValueError`` for a tie: check ``tied`` first where ties can be."""
        if self.tied:
            raise ValueError(f"{self.home}-{self.away} was a tie: no winner")
        return self.home if self.home_points > self.away_points else self.away

    @property
    def loser(self) -> str:
        if self.tied:
            raise ValueError(f"{self.home}-{self.away} was a tie: no loser")
        return self.away if self.home_points > self.away_points else self.home

    def outcome(self, team: str) -> str:
        """"W", "L" or "T" for ``team``."""
        scored, allowed = self.points(team)
        return "W" if scored > allowed else "L" if scored < allowed else "T"

    def involves(self, team: str) -> bool:
        return team in (self.home, self.away)

    def opponent(self, team: str) -> str:
        return self.away if team == self.home else self.home

    def points(self, team: str) -> tuple[int, int]:
        """(scored, allowed) for ``team``."""
        if team == self.home:
            return self.home_points, self.away_points
        return self.away_points, self.home_points

    def margin(self, team: str) -> int:
        scored, allowed = self.points(team)
        return scored - allowed
