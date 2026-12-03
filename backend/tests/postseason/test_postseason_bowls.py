"""Bowl selection: the invariants on the real 2026 lineup with a made-up season (every team at most
once, no playoff teams, tie-ins kept when possible, the same picks every time), and each rule on a
small hand-made lineup."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pytest

from cfbcoach.core.rng import derive_random
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.postseason import LineupDef, load_postseason
from cfbcoach.postseason.bowls import AT_LARGE, BowlSelection, select_bowls


@dataclass(frozen=True)
class Season:
    order: list[str]  # every FBS team, best first
    standings: dict[str, list[str]]
    records: dict[str, tuple[int, int]]
    locations: dict[str, tuple[float, float]]
    cfp: list[str]


def made_up_season(seed: int = 3) -> Season:
    """138 teams ordered by prestige plus noise, with records falling from 12-0 to 1-11 down the
    order: 81 teams win six or more, so with the playoff's 12 taken, three 5-7 teams are needed."""
    world = load_world()
    rng = derive_random(seed, "test-bowl-season")
    strength = {t.key: t.prestige + 30 * rng.random() for t in world.fbs}
    order = sorted(strength, key=lambda k: (-strength[k], k))
    records = {}
    for i, key in enumerate(order):
        losses = round(i * 11 / (len(order) - 1))
        records[key] = (12 - losses, losses)
    conference = {t.key: t.conference for t in world.fbs}
    standings: dict[str, list[str]] = {}
    for key in order:
        standings.setdefault(conference[key], []).append(key)
    return Season(order, standings, records,
                  {t.key: (t.latitude, t.longitude) for t in world.fbs}, order[:12])


def lineup_2026() -> LineupDef:
    return load_postseason().bowls.lineup_for(2026)


def pick(season: Season, lineup: LineupDef | None = None, seed: int = 1,
         **changes: Any) -> BowlSelection:
    inputs: dict[str, Any] = {"standings": season.standings, "records": season.records,
                              "ranking": season.order, "cfp_teams": season.cfp, "seed": seed,
                              "locations": season.locations}
    inputs.update(changes)
    return select_bowls(lineup or lineup_2026(), 2026, **inputs)


def members(lineup: LineupDef, standings: Mapping[str, Sequence[str]], tie_in: str) -> set[str]:
    group = lineup.groups.get(tie_in)
    if group is None:
        return set(standings.get(tie_in, ()))
    teams = {t for c in group.conferences for t in standings.get(c, ())}
    return (teams - set(group.excluding)) | set(group.teams)


# --- The real lineup ---

def test_every_bowl_is_filled_and_each_team_plays_once_outside_the_playoff() -> None:
    season = made_up_season()
    selection = pick(season)
    teams = [t for game in selection.games for t in game.teams]
    assert len(selection.games) == 36 and selection.unplayed == ()
    assert len(teams) == len(set(teams)) == 72
    assert not set(teams) & set(season.cfp)
    assert all(season.records[t][0] >= 5 for t in teams)
    # Three 5-7 teams fill in, the best ones of the 13 with five wins.
    fill_ins = [t for t in teams if season.records[t][0] == 5]
    five_wins = [t for t in season.order if season.records[t][0] == 5]
    assert sorted(fill_ins) == sorted(five_wins[:3])
    assert selection.left_out == ()
    assert [g.bowl for g in selection.games] == [b.key for b in lineup_2026().bowls]


def test_tie_ins_are_kept_when_they_have_a_team_left() -> None:
    season = made_up_season()
    lineup = lineup_2026()
    selection = pick(season)
    bowls = {b.key: b for b in lineup.bowls}
    eligible = {t for t, (wins, _) in season.records.items() if wins >= 6} - set(season.cfp)
    place = {g.bowl: i for i, g in enumerate(selection.games)}
    for i, game in enumerate(selection.games):
        for side, (team, via) in enumerate(zip(game.teams, game.via, strict=True)):
            tie_ins = bowls[game.bowl].sides[side]
            if via != AT_LARGE:
                assert via in tie_ins and team in members(lineup, season.standings, via)
                continue
            # Filled at-large: every eligible team its tie-ins could have sent was already gone.
            for tie_in in tie_ins:
                for other in members(lineup, season.standings, tie_in) & eligible:
                    went = selection.bowl_of(other)
                    assert went is not None and place[went.bowl] <= i, (game.bowl, other)
    # The top bowls are all Power Four tie-ins.
    assert all(AT_LARGE not in g.via for g in selection.games[:14])


LEGACY_BIG_TEN = ("oregon", "ucla", "usc", "washington")  # in the legacy Pac-12 group for 2026


def left(season: Season, conference: str) -> list[str]:
    """A conference's teams outside the playoff, in standings order (the Big Ten's without the
    schools that bowl as the legacy Pac-12 in 2026)."""
    return [t for t in season.standings[conference]
            if t not in season.cfp and t not in LEGACY_BIG_TEN]


def test_the_citrus_bowl_takes_the_best_big_ten_and_sec_teams_left() -> None:
    season = made_up_season()
    citrus = pick(season).games[0]
    assert citrus.bowl == "citrus"
    assert citrus.teams == (left(season, "big-ten")[0], left(season, "sec")[0])


def test_the_legacy_pac_12_schools_keep_its_old_bowls() -> None:
    season = made_up_season()
    selection = pick(season)
    for game in selection.games:
        for team, via in zip(game.teams, game.via, strict=True):
            if team in ("utah", "arizona-state", "arizona", "colorado"):
                assert via in ("pac-12-legacy", AT_LARGE)  # never the Big 12's own slots
            if team in ("usc", "ucla", "oregon", "washington"):
                assert via in ("pac-12-legacy", AT_LARGE)


def test_the_picks_are_the_same_every_time_whatever_order_the_inputs_come_in() -> None:
    season = made_up_season()
    first = pick(season)
    assert pick(season) == first
    shuffled = dict(reversed(list(season.standings.items())))
    assert pick(season, standings=shuffled) == first
    # The whole order is ranked here, so the seed has no ties to break.
    assert pick(season, seed=99) == first


def test_a_regular_season_rematch_is_avoided_in_the_window() -> None:
    season = made_up_season()
    big_ten, sec = left(season, "big-ten")[0], left(season, "sec")
    selection = pick(season, opponents={big_ten: [sec[0]]})
    assert selection.games[0].teams == (big_ten, sec[1])
    assert selection.games[1].teams[1] == sec[0]  # the ReliaQuest Bowl takes him next


# --- Each rule, on a small lineup ---

def small_lineup(*bowls: tuple[str, int, list[list[str]], tuple[float, float]],
                 groups: Mapping[str, Mapping[str, list[str]]] | None = None) -> LineupDef:
    return LineupDef.model_validate({
        "first_season": 2026,
        "rules": {"wins": 6, "fallback_wins": 5, "independents": ["ind"], "tiers": [
            {"tier": 1, "window": 2, "near_home": False},
            {"tier": 2, "window": 3, "near_home": True}]},
        "groups": groups or {},
        "bowls": [{"key": key, "name": key.title(), "date": "2026-12-26", "tier": tier,
                   "sides": sides, "stadium": "Stadium", "city": "City", "state": "TX",
                   "latitude": lat, "longitude": lon}
                  for key, tier, sides, (lat, lon) in bowls]})


STANDINGS = {"a": ["a1", "a2", "a3", "a4"], "b": ["b1", "b2", "b3"], "c": ["c1", "c2"],
             "ind": ["i1", "i2"]}
RECORDS = {"a1": (10, 2), "a2": (9, 3), "a3": (8, 4), "a4": (7, 5), "b1": (9, 3), "b2": (8, 4),
           "b3": (6, 6), "c1": (7, 5), "c2": (6, 6), "i1": (8, 4), "i2": (6, 6)}
ORDER = ["a1", "b1", "a2", "i1", "b2", "a3", "a4", "c1", "b3", "c2", "i2"]
FAR = (45.0, -70.0)


def small(lineup: LineupDef, **changes: Any) -> BowlSelection:
    inputs: dict[str, Any] = {"standings": STANDINGS, "records": RECORDS, "ranking": ORDER,
                              "cfp_teams": (), "seed": 5}
    inputs.update(changes)
    return select_bowls(lineup, 2026, **inputs)


def test_a_lower_bowl_takes_the_team_nearest_home_within_its_window() -> None:
    near = {"a1": FAR, "a2": FAR, "a3": (30.1, -90.1), "a4": (30.0, -90.0)}
    lower = small_lineup(("lower", 2, [["a"], ["b"]], (30.0, -90.0)))
    assert small(lower, locations=near).games[0].teams[0] == "a3"  # a4 is outside the window
    upper = small_lineup(("upper", 1, [["a"], ["b"]], (30.0, -90.0)))
    assert small(upper, locations=near).games[0].teams[0] == "a1"


def test_a_rematch_is_avoided_but_accepted_when_the_window_holds_nothing_else() -> None:
    lineup = small_lineup(("bowl", 1, [["a"], ["b"]], FAR))
    assert small(lineup, opponents={"a1": ["b1"]}).games[0].teams == ("a1", "b2")
    assert small(lineup, opponents={"b1": ["a1"]}).games[0].teams == ("a1", "b2")
    assert small(lineup, opponents={"a1": ["b1", "b2"]}).games[0].teams == ("a1", "b1")


def test_secondary_tie_ins_fill_in_and_then_the_teams_left() -> None:
    lineup = small_lineup(("first", 1, [["a"], ["z", "c"]], FAR),
                          ("second", 1, [["z"], ["b"]], FAR))
    first, second = small(lineup).games
    assert (first.teams, first.via) == (("a1", "c1"), ("a", "c"))
    # No "z" team at all: the best team left (b1 goes to its own tie-in on the other side).
    assert second.via == (AT_LARGE, "b") and second.teams == ("a2", "b1")


def test_a_slot_filled_from_the_teams_left_avoids_a_same_conference_game() -> None:
    lineup = small_lineup(("bowl", 1, [["a"], ["z"]], FAR))
    a_first = ["a1", "a2", "b1", "i1"]
    assert small(lineup, ranking=a_first).games[0].teams == ("a1", "b1")  # a2 is next in line
    independents = small_lineup(("bowl", 1, [["ind"], ["z"]], FAR))
    assert small(independents, ranking=["i1", "i2", *ORDER[:3]]).games[0].teams == ("i1", "i2")


def test_playoff_and_barred_teams_are_left_out() -> None:
    lineup = small_lineup(("bowl", 1, [["a"], ["b"]], FAR))
    assert small(lineup, cfp_teams=["a1"], ineligible=["b1"]).games[0].teams == ("a2", "b2")


def test_5_7_teams_fill_in_by_record_then_ranking_when_six_wins_are_too_few() -> None:
    lineup = small_lineup(("one", 1, [["a"], ["b"]], FAR), ("two", 1, [["c"], ["z"]], FAR))
    records = {**{t: (4, 8) for t in RECORDS}, "a1": (7, 5), "b1": (6, 6), "c1": (6, 6),
               "a2": (5, 7), "b2": (5, 6)}
    selection = small(lineup, records=records)
    assert [g.teams for g in selection.games] == [("a1", "b1"), ("c1", "b2")]
    assert selection.unplayed == () and selection.left_out == ()


def test_with_too_few_teams_the_last_bowls_go_unplayed() -> None:
    lineup = small_lineup(("one", 1, [["a"], ["b"]], FAR), ("two", 1, [["c"], ["z"]], FAR))
    records = {**{t: (4, 8) for t in RECORDS}, "a1": (7, 5), "b1": (6, 6), "c1": (6, 6)}
    selection = small(lineup, records=records)
    assert [g.teams for g in selection.games] == [("a1", "b1")]
    assert selection.unplayed == ("two",) and selection.left_out == ("c1",)


def test_unranked_ties_are_broken_by_the_seeded_stream() -> None:
    lineup = small_lineup(("bowl", 1, [["c"], ["z"]], FAR))
    standings = {"c": ["c1"], "x": ["x1", "x2"]}
    records = {"c1": (8, 4), "x1": (7, 5), "x2": (7, 5)}
    winners = [small(lineup, standings=standings, records=records, ranking=[],
                     seed=seed).games[0].teams[1] for seed in range(20)]
    assert set(winners) == {"x1", "x2"}
    assert winners == [small(lineup, standings=standings, records=records, ranking=[],
                             seed=seed).games[0].teams[1] for seed in range(20)]


def test_groups_merge_conferences_and_extra_teams_keeping_standings_order() -> None:
    lineup = small_lineup(("bowl", 1, [["mix"], ["c"]], FAR),
                          groups={"mix": {"conferences": ["a"], "teams": ["i1"],
                                          "excluding": ["a1"]}})
    assert small(lineup).games[0].teams == ("a2", "c1")  # a1 is excluded; a2 outranks i1
    assert small(lineup, cfp_teams=["a2"]).games[0].teams == ("i1", "c1")


def test_a_team_in_two_conferences_standings_is_refused() -> None:
    lineup = small_lineup(("bowl", 1, [["a"], ["b"]], FAR))
    with pytest.raises(ValueError, match="two conferences"):
        small(lineup, standings={**STANDINGS, "c": ["c1", "a1"]})
