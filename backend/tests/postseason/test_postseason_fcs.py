"""The FCS playoff: automatic and at-large bids, the 16 seeds and the byes, the bracket's
pairings, hosts and dates, and the Celebration Bowl, on the world's FCS teams."""

from collections.abc import Sequence
from datetime import date

import pytest

from cfbcoach.defs.loader import load_world
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.postseason.fcs_playoff import FcsPostseason, advance, build_fcs_playoff

AUTOMATIC = {"big-sky", "caa", "ivy", "mvfc", "nec", "ovc", "patriot", "pioneer", "socon",
             "southland", "uac"}


def ranking_and_champions() -> tuple[list[str], dict[str, str]]:
    """The FCS teams by rating (best first), and each conference's best team as its champion."""
    world = load_world()
    order = [t.key for t in sorted(world.fcs, key=lambda t: (-t.rating, t.key))]
    conference = {t.key: t.conference for t in world.fcs}
    champions: dict[str, str] = {}
    for team in order:
        champions.setdefault(conference[team], team)
    champions.pop("fcs-independents")
    return order, champions


def playoff(excluded: Sequence[str] = ()) -> FcsPostseason:
    order, champions = ranking_and_champions()
    return build_fcs_playoff(load_postseason(), 2026, order, champions, excluded=excluded)


def test_eleven_champions_and_thirteen_at_large_teams_make_the_field() -> None:
    order, champions = ranking_and_champions()
    entrants = playoff().entrants
    assert len(entrants) == 24
    automatic = [e for e in entrants if e.bid == "automatic"]
    assert {e.conference for e in automatic} == AUTOMATIC
    assert all(champions[e.conference or ""] == e.team for e in automatic)
    at_large = [e.team for e in entrants if e.bid == "at-large"]
    assert len(at_large) == 13
    # The at-large teams are the best-ranked of the rest, the Celebration Bowl's two aside.
    away = {champions["meac"], champions["swac"]}
    rest = [t for t in order if t not in {e.team for e in automatic} | away]
    assert sorted(at_large) == sorted(rest[:13])
    assert not away & {e.team for e in entrants}


def test_the_16_best_ranked_are_seeded_and_the_top_8_get_byes() -> None:
    entrants = playoff().entrants
    assert [e.slot for e in entrants] == list(range(1, 25))
    ranks = [e.rank or 999 for e in entrants]
    assert ranks == sorted(ranks)  # slots follow the ranking, unseeded included
    assert [e.seed for e in entrants] == [*range(1, 17), *[None] * 8]


def test_the_bracket_puts_the_seeds_at_home_on_the_published_dates() -> None:
    result = playoff()
    bracket = result.bracket
    slot = {e.team: e.slot for e in result.entrants}
    first_round = bracket.round_games("first-round")
    assert [tuple(slot[t or ""] for t in g.teams) for g in first_round] == [
        (16, 17), (9, 24), (13, 20), (12, 21), (15, 18), (10, 23), (14, 19), (11, 22)]
    assert all(g.site.host == g.teams[0] for g in first_round)
    assert [slot[g.teams[0] or ""] for g in bracket.round_games("second-round")] == [
        1, 8, 4, 5, 2, 7, 3, 6]
    dates = {key: sorted({g.date for g in bracket.round_games(key)}) for key in bracket.rounds}
    assert dates == {"first-round": [date(2026, 11, 28)], "second-round": [date(2026, 12, 5)],
                     "quarterfinals": [date(2026, 12, 11), date(2026, 12, 12)],
                     "semifinals": [date(2026, 12, 19)], "final": [date(2027, 1, 11)]}
    final = bracket.final.site
    assert (final.kind, final.stadium, final.city) == ("neutral", "FirstBank Stadium", "Nashville")


def test_after_upsets_the_better_slot_left_hosts() -> None:
    result = playoff()
    team = {e.slot: e.team for e in result.entrants}
    upsets = {g.key: team for g in result.bracket.round_games("first-round")
              for team in g.teams[1:] if team is not None}  # slots 17-24 all win
    bracket = advance(result.bracket, upsets)
    bracket = advance(bracket, {"second-round-1": team[17], "second-round-2": team[24]})
    quarterfinal = bracket.game("quarterfinals-1")
    assert quarterfinal.teams == (team[17], team[24]) and quarterfinal.site.host == team[17]


def test_a_celebration_bowl_conference_can_still_send_another_team_at_large() -> None:
    order, champions = ranking_and_champions()
    swac = [t.key for t in load_world().fcs if t.conference == "swac"]
    runner_up = next(t for t in swac if t != champions["swac"])
    boosted = [runner_up, *(t for t in order if t != runner_up)]
    result = build_fcs_playoff(load_postseason(), 2026, boosted, champions)
    entrant = next(e for e in result.entrants if e.team == runner_up)
    assert (entrant.bid, entrant.seed) == ("at-large", 1)
    assert champions["swac"] not in result.teams


def test_excluded_teams_are_passed_over() -> None:
    best_at_large = next(e.team for e in playoff().entrants if e.bid == "at-large")
    assert best_at_large not in playoff(excluded=[best_at_large]).teams


def test_the_celebration_bowl_matches_the_meac_and_swac_champions() -> None:
    _, champions = ranking_and_champions()
    bowl = playoff().celebration_bowl
    assert bowl is not None
    assert bowl.teams == (champions["meac"], champions["swac"])
    assert (bowl.date, bowl.site.stadium, bowl.site.city) == (
        date(2026, 12, 12), "Mercedes-Benz Stadium", "Atlanta")


def test_a_missing_champion_or_a_short_ranking_is_refused() -> None:
    order, champions = ranking_and_champions()
    defs = load_postseason()
    without_ivy = {c: t for c, t in champions.items() if c != "ivy"}
    with pytest.raises(ValueError, match="ivy has an automatic bid"):
        build_fcs_playoff(defs, 2026, order, without_ivy)
    with pytest.raises(ValueError, match="at-large"):
        build_fcs_playoff(defs, 2026, order[:12], champions)  # 13 at-large places to fill
