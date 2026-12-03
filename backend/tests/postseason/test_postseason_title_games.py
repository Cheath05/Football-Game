"""Conference title games: who holds one each season, the matchups from the standings, and the
sites and days."""

from datetime import date

import pytest

from cfbcoach.defs.loader import load_world
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.postseason.title_games import title_game_conferences, title_games

POWER_FOUR = {"acc", "big-12", "big-ten", "sec"}
GROUP_OF_SIX = {"american", "cusa", "mac", "mountain-west", "pac-12", "sun-belt"}


def standings() -> dict[str, list[str]]:
    """Every FBS conference's teams in the world file's order."""
    order: dict[str, list[str]] = {}
    for team in load_world().fbs:
        order.setdefault(team.conference, []).append(team.key)
    return order


def test_2026_has_ten_title_games_and_2027_only_the_group_of_six() -> None:
    defs = load_postseason()
    assert set(title_game_conferences(defs, 2026)) == POWER_FOUR | GROUP_OF_SIX
    assert set(title_game_conferences(defs, 2027)) == GROUP_OF_SIX
    assert set(title_game_conferences(defs, 2035)) == GROUP_OF_SIX


def test_a_chosen_playoff_format_brings_its_title_games() -> None:
    defs = load_postseason()
    held = title_game_conferences(defs, 2029, cfp_format="twelve-team")
    assert set(held) == POWER_FOUR | GROUP_OF_SIX
    assert set(title_game_conferences(defs, 2026, cfp_format="twenty-four-team")) == GROUP_OF_SIX


def test_the_top_two_meet_at_the_conferences_site_on_its_day() -> None:
    order = standings()
    games = {g.conference: g for g in title_games(load_postseason(), 2026, order)}
    assert len(games) == 10
    for conference, game in games.items():
        assert game.teams == (order[conference][0], order[conference][1])
    venues = {c: (g.site.kind, g.site.city) for c, g in games.items()}
    assert venues["sec"] == ("neutral", "Atlanta")
    assert venues["big-ten"] == ("neutral", "Indianapolis")
    assert venues["big-12"] == ("neutral", "Arlington")
    assert venues["acc"] == ("neutral", "Charlotte")
    assert venues["mac"] == ("neutral", "Detroit")
    for conference in GROUP_OF_SIX - {"mac"}:
        site = games[conference].site
        assert (site.kind, site.host) == ("campus", order[conference][0])
    fridays = {c for c, g in games.items() if g.date == date(2026, 12, 4)}
    assert fridays == {"big-12", "cusa", "mountain-west", "pac-12", "sun-belt"}
    assert all(g.date == date(2026, 12, 5) for c, g in games.items() if c not in fridays)


def test_later_seasons_play_on_the_first_weekend_in_december() -> None:
    games = title_games(load_postseason(), 2027, standings())
    assert {g.conference for g in games} == GROUP_OF_SIX
    assert {g.date for g in games} == {date(2027, 12, 3), date(2027, 12, 4)}


def test_a_title_game_needs_two_teams() -> None:
    order = standings()
    order["sec"] = order["sec"][:1]
    with pytest.raises(ValueError, match="sec: a title game needs two teams"):
        title_games(load_postseason(), 2026, order)
