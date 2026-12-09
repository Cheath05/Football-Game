"""Conference standings: records, the two-team and multi-team tiebreakers in order, divisions
and the title game's teams."""

import pytest

from cfbcoach.season.results import GameResult
from cfbcoach.season.standings import conference_standings, title_game_teams

SIX = ["a", "b", "c", "d", "e", "f"]


def beat(winner: str, loser: str, week: int = 1, *, conference: bool = True,
         margin: int = 7) -> GameResult:
    return GameResult(winner, loser, 21 + margin, 21, week=week, conference=conference)


def order(teams: list[str], results: list[GameResult], **kwargs: object) -> list[str]:
    return [r.team for r in conference_standings(teams, results, **kwargs)]  # type: ignore[arg-type]


def tiebreaks(teams: list[str], results: list[GameResult]) -> dict[str, str | None]:
    return {r.team: r.tiebreak for r in conference_standings(teams, results)}


def test_records_points_and_streaks() -> None:
    results = [
        beat("a", "b", 1),
        GameResult("x", "a", 30, 10, week=2),  # non-conference: overall record only
        beat("a", "c", 3, margin=3),
        beat("c", "b", 4),
    ]
    rows = {r.team: r for r in conference_standings(["a", "b", "c"], results)}
    a = rows["a"]
    assert (a.conference_wins, a.conference_losses, a.wins, a.losses) == (2, 0, 2, 1)
    assert (a.points_for, a.points_against) == (28 + 10 + 24, 21 + 30 + 21)
    assert a.streak == "W1" and a.position == 1
    assert rows["b"].streak == "L2" and rows["b"].position == 3
    assert rows["c"].streak == "W1"
    assert conference_standings(["z"], [])[0].streak == ""


def test_ranked_by_conference_percentage() -> None:
    """Records differ in length (some 2026 ACC teams play 8 conference games, some 9)."""
    nine = [beat("nine", f"o{i}", i) for i in range(8)] + [beat("o0", "nine", 9)]  # 8-1
    eight = [beat("eight", f"p{i}", i) for i in range(7)] + [beat("p0", "eight", 8)]  # 7-1
    teams = ["eight", "nine"] + [f"o{i}" for i in range(8)] + [f"p{i}" for i in range(7)]
    ranked = order(teams, nine + eight)
    assert ranked[:2] == ["nine", "eight"]  # .889 ahead of .875


def test_two_teams_head_to_head() -> None:
    results = [beat("b", "a"), beat("a", "c"), beat("b", "d", 2), beat("c", "b", 3),
               beat("a", "d", 4)]
    assert order(["a", "b", "c", "d"], results)[:2] == ["b", "a"]
    assert tiebreaks(["a", "b", "c", "d"], results)["b"] == "head-to-head"


def test_two_teams_common_opponents() -> None:
    # a and b, both 2-1, never met; both played c and d: a 2-0 against them, b 1-1.
    results = [beat("a", "c", 1), beat("a", "d", 2), beat("e", "a", 3),
               beat("b", "c", 1), beat("d", "b", 2), beat("b", "f", 3)]
    ranked = order(SIX, results)
    assert ranked.index("a") < ranked.index("b")
    assert tiebreaks(SIX, results)["a"] == "common opponents"


def test_two_teams_highest_placed_common_opponent() -> None:
    # a and b, both 2-1, are 1-1 against their common opponents c and e; a beat c, the
    # higher placed of the two (3-1 against e's 1-1).
    results = [beat("a", "c", 1), beat("e", "a", 2), beat("a", "f", 3),
               beat("c", "b", 1), beat("b", "e", 2), beat("b", "d", 3),
               beat("c", "d", 4), beat("c", "f", 5)]
    ranked = order(SIX, results)
    assert ranked[:3] == ["c", "a", "b"]
    assert tiebreaks(SIX, results)["a"] == "highest-placed common opponent"


def test_two_teams_opponents_record() -> None:
    # a and b, both 1-1, share no opponents; a's opponents went a combined 5-1, b's 1-5.
    results = [beat("a", "c", 1), beat("d", "a", 2), beat("b", "e", 1), beat("f", "b", 2),
               beat("c", "e", 3), beat("c", "f", 4), beat("d", "e", 5), beat("d", "f", 6)]
    ranked = order(SIX, results)
    assert ranked.index("a") == ranked.index("b") - 1
    assert tiebreaks(SIX, results)["a"] == "opponents' record"


def test_then_a_rating_then_a_seeded_draw() -> None:
    teams = ["a", "b", "c"]
    assert order(teams, [], ratings={"a": 70.0, "b": 90.0, "c": 80.0}) == ["b", "c", "a"]
    assert tiebreaks(teams, [])["a"] in ("draw", None)
    first = order(teams, [], draw_seed=11)
    assert order(teams, [], draw_seed=11) == first  # seeded
    seen = {tuple(order(teams, [], draw_seed=s)) for s in range(30)}
    assert len(seen) > 1
    # Each team's draw is its own, so a tie's order doesn't depend on who else is in it.
    pair = order(["a", "b"], [], draw_seed=11)
    assert [t for t in first if t in pair] == pair


def test_three_teams_round_robin_then_two_team_steps() -> None:
    # a, b and c are 2-2 and the only .500 teams; among themselves a is 2-0, b 1-1, c 0-2.
    results = [beat("a", "b", 1), beat("b", "c", 2), beat("a", "c", 3),
               beat("d", "a", 4), beat("e", "a", 5), beat("d", "b", 6), beat("b", "f", 7),
               beat("c", "e", 8), beat("c", "f", 9), beat("e", "f", 10)]
    rows = conference_standings(SIX, results)
    tied = [r.team for r in rows if r.conference_pct == 0.5]
    assert tied == ["a", "b", "c"]
    reasons = {r.team: r.tiebreak for r in rows}
    assert reasons["a"] == "head-to-head" and reasons["b"] == "head-to-head"


def test_three_teams_in_a_circle_go_to_common_opponents() -> None:
    # a beat b, b beat c, c beat a: 1-1 each among themselves, all 2-2. Against d, the one
    # opponent all three played, a is 1-0; then b and c start again, and b beat c.
    results = [beat("a", "b", 1), beat("b", "c", 2), beat("c", "a", 3),
               beat("a", "d", 4), beat("d", "b", 5), beat("d", "c", 6),
               beat("e", "a", 7), beat("b", "f", 8), beat("c", "g", 9)]
    rows = conference_standings([*SIX, "g"], results)
    tied = [r.team for r in rows if r.conference_pct == 0.5]
    assert tied == ["a", "b", "c"]
    reasons = {r.team: r.tiebreak for r in rows}
    assert reasons["a"] == "common opponents" and reasons["b"] == "head-to-head"


def test_head_to_head_counts_only_when_all_tied_teams_met() -> None:
    # a beat b, but c met neither, so the three-team steps skip head-to-head (which would put
    # a first): c, whose opponents (p, q) had the best records, goes first. Then a and b start
    # again as a pair, and a beat b.
    results = [beat("a", "b", 1), beat("p", "a", 2), beat("b", "q", 3), beat("c", "p", 4),
               beat("q", "c", 5), beat("p", "r", 6), beat("q", "s", 7)]
    rows = conference_standings(["a", "b", "c", "p", "q", "r", "s"], results)
    tied = [r.team for r in rows if r.conference_pct == 0.5]
    assert tied == ["c", "a", "b"]
    reasons = {r.team: r.tiebreak for r in rows}
    assert reasons["c"] == "opponents' record" and reasons["a"] == "head-to-head"


def test_a_reduced_tie_restarts_the_steps() -> None:
    # a, b, c and d are 3-3; d met none of the others, so head-to-head waits. Against e and f,
    # whom all four played, a, b and c are 1-1 and d 0-2: the three still level start again,
    # and among themselves (a round robin) a is 2-0. Then b, c and d start again: d drops on
    # common opponents, b beat c head-to-head, and c is above d on common opponents.
    results = [beat("a", "b", 1), beat("a", "c", 2), beat("b", "c", 3),
               beat("a", "e", 4), beat("f", "a", 5), beat("b", "e", 4), beat("f", "b", 5),
               beat("c", "e", 6), beat("f", "c", 7), beat("e", "d", 6), beat("f", "d", 7),
               beat("i", "a", 8), beat("j", "a", 9), beat("b", "k", 8), beat("l", "b", 9),
               beat("c", "m", 8), beat("c", "n", 9), beat("d", "o", 1), beat("d", "p", 2),
               beat("d", "q", 3), beat("r", "d", 4)]
    teams = sorted({t for r in results for t in (r.home, r.away)})
    rows = conference_standings(teams, results)
    tied = [r for r in rows if r.conference_pct == 0.5]
    assert [r.team for r in tied] == ["a", "b", "c", "d"]
    assert [r.tiebreak for r in tied] == ["head-to-head", "head-to-head", "common opponents",
                                          None]


def test_divisions_and_the_title_game() -> None:
    east, west = ["a", "b", "c"], ["d", "e", "f"]
    results = [beat("a", "b", 1), beat("a", "c", 2), beat("b", "c", 3),
               beat("d", "e", 1), beat("e", "f", 2), beat("d", "f", 3),
               beat("a", "d", 4), beat("e", "b", 5), beat("f", "c", 6)]
    divisions = {"east": east, "west": west}
    rows = conference_standings(east + west, results, divisions=divisions)
    assert [(r.division, r.position, r.team) for r in rows] == [
        ("east", 1, "a"), ("east", 2, "b"), ("east", 3, "c"),
        ("west", 1, "d"), ("west", 2, "e"), ("west", 3, "f")]
    assert title_game_teams(east + west, results, divisions=divisions) == ("a", "d")
    # Level division winners: the better one by the two-team steps hosts.
    level = [*results[:6], beat("d", "a", 4), beat("e", "b", 5), beat("f", "c", 6)]
    assert title_game_teams(east + west, level, divisions=divisions) == ("d", "a")


def test_title_game_without_divisions_is_the_top_two() -> None:
    results = [beat("a", "b", 1), beat("b", "c", 2), beat("a", "c", 3), beat("c", "d", 4),
               beat("b", "d", 5), beat("a", "d", 6)]
    assert title_game_teams(["a", "b", "c", "d"], results) == ("a", "b")
    with pytest.raises(ValueError, match="two teams"):
        title_game_teams(["a"], [])


def test_non_conference_games_dont_count_in_the_conference() -> None:
    results = [beat("a", "b", 1), beat("b", "x", 2, conference=False),
               beat("b", "y", 3, conference=False), beat("z", "a", 4, conference=False)]
    rows = {r.team: r for r in conference_standings(["a", "b"], results)}
    assert (rows["a"].conference_wins, rows["a"].wins, rows["a"].losses) == (1, 1, 1)
    assert (rows["b"].conference_losses, rows["b"].wins, rows["b"].losses) == (1, 2, 1)
    assert rows["a"].position == 1


def test_divisions_must_cover_the_teams() -> None:
    with pytest.raises(ValueError, match="divisions"):
        conference_standings(["a", "b", "c"], [], divisions={"one": ["a"], "two": ["b"]})


def test_level_scores_are_refused() -> None:
    with pytest.raises(ValueError, match="level"):
        GameResult("a", "b", 17, 17)
    with pytest.raises(ValueError, match="itself"):
        GameResult("a", "a", 17, 10)


def test_before_conference_play_overall_records_order_the_table() -> None:
    """No conference game yet: the best overall record is on top, whatever the ratings say."""
    results = [beat("c", "x1", 1, conference=False), beat("c", "x2", 2, conference=False),
               beat("b", "x3", 1, conference=False), beat("x4", "b", 2, conference=False),
               beat("x5", "a", 1, conference=False), beat("x6", "a", 2, conference=False)]
    ratings = {"a": 3.0, "b": 2.0, "c": 1.0}
    assert order(["a", "b", "c"], results, ratings=ratings) == ["c", "b", "a"]


def test_level_teams_the_conference_steps_cant_split_go_by_overall_record() -> None:
    """Both 1-1, they never met and share no opponent: the better overall record is higher."""
    results = [beat("a", "c", 1), beat("d", "a", 2), beat("b", "e", 1), beat("f", "b", 2),
               beat("b", "x1", 3, conference=False), beat("b", "x2", 4, conference=False),
               beat("x3", "a", 3, conference=False)]
    rows = {r.team: r for r in conference_standings(["a", "b", "c", "d", "e", "f"], results)}
    assert rows["b"].position < rows["a"].position
    assert rows["b"].tiebreak == "overall record"
