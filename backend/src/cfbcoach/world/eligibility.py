"""Eligibility under the NCAA's 5-in-5 rule (June 2026): a player has five seasons of play within
five years of enrolling, with no redshirts and no four-game rule.

A player's ``class_year`` is his year in the program this season (1 = his first). Under the old
rules a player could redshirt once, sitting out a season that didn't count; a player who did is
a year further into the program than his class says (a "redshirt sophomore" is in his third
year). From 2026 every season counts, so his eligibility runs out five years after he enrolled:
``last_season = enrolled_season + 4``. Nobody already in the program loses a season he was
promised, so a player in his fifth year (or one the old rules would have given a fifth) plays
this season at least.
"""

from dataclasses import dataclass

SEASONS = 5  # five seasons of play within five years of enrolling


@dataclass(frozen=True)
class Eligibility:
    class_year: int  # the year in the program this season, 1-5
    enrolled_season: int
    last_season: int  # the last season he can play
    redshirted: bool  # had a redshirt year before 2026 (under the old rules)


def eligibility(season: int, years_in_program: int, redshirted: bool) -> Eligibility:
    """A player's eligibility in ``season``, his ``years_in_program``-th (counting this one)."""
    if not 1 <= years_in_program <= SEASONS:
        raise ValueError(f"years in the program must be 1-{SEASONS}, not {years_in_program}")
    enrolled = season - years_in_program + 1
    return Eligibility(class_year=years_in_program, enrolled_season=enrolled,
                       last_season=max(season, enrolled + SEASONS - 1), redshirted=redshirted)


def class_year(season: int, enrolled_season: int) -> int:
    """The year in the program in ``season`` of a player who enrolled in ``enrolled_season``."""
    return season - enrolled_season + 1
