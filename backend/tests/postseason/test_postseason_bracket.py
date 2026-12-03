"""Brackets drawn in lines: the games each round holds, campus hosts, and advancing results,
including the mistakes ``advance`` refuses."""

from datetime import date

import pytest

from cfbcoach.postseason.bracket import Bracket, RoundPlan, Site, advance, draw, paths

LINES = [(1, 4, 5), (2, 3, 6)]  # 6 teams: 1 and 2 wait for the 4/5 and 3/6 winners
TEAMS = ["one", "two", "three", "four", "five", "six"]
DAY = date(2026, 12, 19)


def six_team_bracket() -> Bracket:
    return draw(TEAMS, LINES, [RoundPlan("opening", (DAY, DAY)),
                               RoundPlan("semis", (DAY, DAY)),
                               RoundPlan("final", (DAY,), (Site("neutral", stadium="Somewhere"),))])


def test_the_rounds_follow_the_lines() -> None:
    bracket = six_team_bracket()
    assert bracket.rounds == ("opening", "semis", "final")
    assert [g.key for g in bracket.games] == ["opening-1", "opening-2", "semis-1", "semis-2",
                                              "final-1"]
    assert [g.teams for g in bracket.round_games("opening")] == [("four", "five"),
                                                                 ("three", "six")]
    assert [g.teams for g in bracket.round_games("semis")] == [("one", None), ("two", None)]
    assert bracket.game("final-1").sides[0].source == "semis-1"
    assert paths(LINES) == [[4, 3], [1, 2], [1]]


def test_a_campus_host_is_named_once_no_opponent_could_outrank_it() -> None:
    bracket = six_team_bracket()
    assert [g.site.host for g in bracket.round_games("opening")] == ["four", "three"]
    assert [g.site.host for g in bracket.round_games("semis")] == ["one", "two"]
    assert bracket.final.site.host is None and bracket.final.site.kind == "neutral"
    # A final on campus waits until the better slot that could reach it is known.
    on_campus = draw(TEAMS, LINES, [RoundPlan(k, (DAY,) * n) for k, n in
                                    (("opening", 2), ("semis", 2), ("final", 1))])
    upsets = advance(on_campus, {"opening-1": "five", "opening-2": "six",
                                 "semis-1": "five"})
    assert upsets.final.site.host is None  # "two" or "six" could still host
    assert advance(upsets, {"semis-2": "six"}).final.site.host == "five"


def test_results_can_be_passed_again_but_not_changed() -> None:
    bracket = advance(six_team_bracket(), {"opening-1": "four"})
    assert advance(bracket, {"opening-1": "four"}) == bracket
    with pytest.raises(ValueError, match="already won by four"):
        advance(bracket, {"opening-1": "five"})


@pytest.mark.parametrize(("results", "message"), [
    ({"opening-9": "four"}, "no such games"),
    ({"opening-1": "one"}, "isn't playing"),
    ({"semis-1": "one"}, "aren't both known"),
])
def test_bad_results_are_refused(results: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        advance(six_team_bracket(), results)


def test_a_bracket_must_hold_every_slot_once_with_a_plan_for_each_round() -> None:
    plans = [RoundPlan("a", (DAY, DAY)), RoundPlan("b", (DAY, DAY)), RoundPlan("c", (DAY,))]
    with pytest.raises(ValueError, match="slots 1-6"):
        draw(TEAMS, [(1, 4, 5), (2, 3, 3)], plans)
    with pytest.raises(ValueError, match="rounds"):
        draw(TEAMS, LINES, plans[:2])
    with pytest.raises(ValueError, match="a date and a site"):
        draw(TEAMS, LINES, [plans[0], RoundPlan("b", (DAY,)), plans[2]])
