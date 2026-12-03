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

    def __post_init__(self) -> None:
        if self.home == self.away:
            raise ValueError(f"{self.home} can't play itself")
        if self.home_points == self.away_points:
            raise ValueError(f"{self.home}-{self.away}: college games can't end level")

    @property
    def winner(self) -> str:
        return self.home if self.home_points > self.away_points else self.away

    @property
    def loser(self) -> str:
        return self.away if self.home_points > self.away_points else self.home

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
