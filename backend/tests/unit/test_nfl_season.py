"""The NFL season's pure parts (N2b): its calendar, the schedule (nflverse's import and the
formula), the standings with ties and tiebreakers, the playoff seeding and reseeding, the power
rankings and the passer rating."""

from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pytest

from cfbcoach.core.rng import derive_random
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.nfl_season import load_nfl_calendar, load_nfl_season
from cfbcoach.nfl.calendar import nfl_calendar, roman
from cfbcoach.nfl.playoffs import next_round
from cfbcoach.nfl.power import power_rankings
from cfbcoach.nfl.schedule import formula_schedule, import_nflverse
from cfbcoach.nfl.standings import NflResult, NflStandings
from cfbcoach.nfl.stats import passer_rating
from cfbcoach.world.leagues import NFL


def _league() -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, str]]:
    world = load_world(NFL)
    places: dict[str, list[str]] = defaultdict(list)
    for t in world.teams:
        places[world.division(t.division).name].append(t.key)
    conferences: dict[str, list[str]] = defaultdict(list)
    for d in world.divisions:
        conferences[d.conference].append(d.name)
    return dict(places), dict(conferences), {t.abbr: t.key for t in world.teams}


def _schedule(season: int, seed: int = 7):
    places, conferences, _ = _league()
    cal = load_nfl_calendar()
    return formula_schedule(season, places, conferences, nfl_calendar(season), load_nfl_season(),
                            cal.game_days, cal.bye_weeks, derive_random(seed, "nfl-schedule",
                                                                         season))


# --- The calendar -------------------------------------------------------------------------


def test_the_2026_calendar_has_the_real_dates() -> None:
    c = nfl_calendar(2026)
    assert c.kickoff == date(2026, 9, 9)  # a Wednesday (the 2026 opener)
    assert c.round("wild-card").days[0] == date(2027, 1, 16)
    assert c.round("divisional").days[0] == date(2027, 1, 23)
    assert c.round("conference").days[0] == date(2027, 1, 31)
    assert c.super_bowl == date(2027, 2, 14)
    assert c.super_bowl_name == "Super Bowl LXI"
    assert c.super_bowl_site.stadium == "SoFi Stadium"
    assert c.dates["trade_deadline"] == date(2026, 11, 10)
    assert c.dates["franchise_tag_opens"] == date(2027, 2, 17)
    assert c.dates["franchise_tag_closes"] == date(2027, 3, 3)
    assert c.dates["free_agency"] == date(2027, 3, 11)
    assert c.dates["draft_opens"] == date(2027, 4, 29)
    assert c.dates["draft_closes"] == date(2027, 5, 1)


def test_later_calendars_follow_the_rules() -> None:
    for season in range(2027, 2035):
        c = nfl_calendar(season)
        assert c.kickoff.weekday() == 3  # the Thursday after Labor Day
        assert c.super_bowl.weekday() == 6
        assert c.round("wild-card").days[0] < c.super_bowl
        assert c.super_bowl_number == season - 1965
    assert roman(62) == "LXII"


# --- The schedule ---------------------------------------------------------------------------


@pytest.mark.parametrize("season", [2026, 2027, 2028, 2029])
def test_the_formula_gives_every_team_its_17_games(season: int) -> None:
    places, conferences, _ = _league()
    division_of = {k: d for d, keys in places.items() for k in keys}
    conference_of = {k: c for c, ds in conferences.items() for d in ds for k in places[d]}
    games = _schedule(season)
    assert len(games) == 272
    played, home = Counter[str](), Counter[str]()
    weeks: dict[int, set[str]] = defaultdict(set)
    mix: dict[str, Counter[str]] = defaultdict(Counter)
    for g in games:
        played[g.home] += 1
        played[g.away] += 1
        home[g.home] += 1
        for t, o in ((g.home, g.away), (g.away, g.home)):
            assert t not in weeks[g.week]
            weeks[g.week].add(t)
            kind = ("division" if division_of[t] == division_of[o]
                    else "conference" if conference_of[t] == conference_of[o] else "other")
            mix[t][kind] += 1
        assert 1 <= g.week <= 18
    assert set(played.values()) == {17}
    assert set(home.values()) <= {8, 9}
    for t in played:
        # 6 division, 4 + 2 same-conference (a division and the two same-place), 4 + 1 other
        assert mix[t] == Counter(division=6, conference=6, other=5), t
        byes = [w for w in range(1, 19) if t not in weeks[w]]
        assert len(byes) == 1 and 5 <= byes[0] <= 14


def test_the_formula_is_deterministic() -> None:
    assert _schedule(2027, seed=3) == _schedule(2027, seed=3)
    assert _schedule(2027, seed=3) != _schedule(2027, seed=4)


def test_the_formula_rotates_the_divisions() -> None:
    places, conferences, _ = _league()
    division_of = {k: d for d, keys in places.items() for k in keys}
    afc_east = places[conferences["afc"][0]]

    def opponents(season: int) -> set[str]:
        out = set()
        for g in _schedule(season):
            if g.home in afc_east and division_of[g.away] != division_of[g.home]:
                out.add(division_of[g.away])
            if g.away in afc_east and division_of[g.home] != division_of[g.away]:
                out.add(division_of[g.home])
        return out

    seen = [opponents(s) for s in (2026, 2027, 2028)]
    assert seen[0] != seen[1] != seen[2]


def test_the_real_schedule_is_imported(tmp_path: Path) -> None:
    _, _, keys = _league()
    csv = tmp_path / "games.csv"
    csv.write_text(
        "game_id,season,game_type,week,gameday,away_team,away_score,home_team,home_score,"
        "location,stadium\n"
        "2026_01_NE_SEA,2026,REG,1,2026-09-09,NE,,SEA,,Home,Lumen Field\n"
        "2026_01_LA_KC,2026,REG,1,2026-09-13,LA,24,KC,20,Home,Arrowhead\n"
        "2026_02_MIN_PIT,2026,REG,2,2026-09-20,MIN,,PIT,,Neutral,Croke Park\n"
        "2025_22_KC_PHI,2025,SB,22,2026-02-08,KC,,PHI,,Neutral,Caesars\n",
        encoding="utf-8")
    games = import_nflverse(csv, 2026, keys, load_nfl_season().nflverse.abbr)
    assert games is not None and len(games) == 3
    assert games[0].home == "seattle-seahawks" and games[0].date == date(2026, 9, 9)
    assert games[1].away == "los-angeles-rams"  # nflverse's LA
    assert games[2].neutral and games[2].site == "Croke Park"
    assert import_nflverse(csv, 2031, keys, {}) is None
    assert import_nflverse(tmp_path / "missing.csv", 2026, keys, {}) is None


# --- The standings ---------------------------------------------------------------------------

DIVS = {"East": ["a", "b", "c", "d"], "North": ["e", "f", "g", "h"],
        "South": ["i", "j", "k", "l"], "West": ["m", "n", "o", "p"]}
CONFS = {"afc": ["East", "North", "South", "West"]}


def _r(home: str, away: str, hs: int, as_: int, week: int = 1) -> NflResult:
    return NflResult(home=home, away=away, home_score=hs, away_score=as_, week=week)


def test_a_tie_counts_half_a_win() -> None:
    table = NflStandings(DIVS, CONFS, [_r("a", "b", 20, 20), _r("a", "c", 10, 3, 2)],
                         seed=1, season=2026)
    a = table.records["a"].overall
    assert (a.w, a.l, a.t) == (1, 0, 1)
    assert a.text() == "1-0-1" and a.pct == pytest.approx(0.75)
    assert table.records["b"].overall.text() == "0-0-1"
    assert table.division_order("East")[0] == "a"


def test_head_to_head_breaks_a_division_tie() -> None:
    results = [_r("a", "b", 10, 17), _r("a", "c", 20, 3, 2), _r("b", "d", 3, 20, 2)]
    table = NflStandings(DIVS, CONFS, results, seed=1, season=2026)
    # a and b are both 1-1; b beat a
    assert table.division_order("East")[1:3] == ["b", "a"]  # d is 1-0
    assert table.reasons["b"] == "head-to-head"


def test_division_record_comes_next() -> None:
    # a and b split, both 2-1; a's wins were in the division, b's loss was
    results = [_r("a", "b", 20, 10), _r("b", "a", 20, 10, 2), _r("a", "c", 20, 10, 3),
               _r("b", "e", 20, 10, 3), _r("e", "a", 20, 10, 4), _r("c", "b", 20, 10, 4),
               _r("d", "c", 20, 10, 5)]  # (c below them)
    table = NflStandings(DIVS, CONFS, results, seed=1, season=2026)
    assert table.records["a"].overall.text() == table.records["b"].overall.text()
    order = table.division_order("East")
    assert order.index("a") < order.index("b")
    assert table.reasons["a"] == "division record"


def test_a_dead_heat_goes_to_the_coin_toss_the_same_way_every_time() -> None:
    table = NflStandings(DIVS, CONFS, [_r("a", "b", 7, 7)], seed=5, season=2026)
    again = NflStandings(DIVS, CONFS, [_r("a", "b", 7, 7)], seed=5, season=2026)
    assert table.division_order("East") == again.division_order("East")
    assert table.reasons[table.division_order("East")[0]] == "coin toss"


def test_seeds_put_division_winners_first() -> None:
    results = []
    week = 1
    # e (North) wins a lot; a, i, m win their divisions with fewer; f is the best non-winner
    for loser in ("f", "g", "h", "a", "b", "c"):
        results.append(_r("e", loser, 30, 10, week))
        week += 1
    for winner, losers in (("a", "cd"), ("i", "jk"), ("m", "no"), ("f", "cdjk")):
        for loser in losers:
            results.append(_r(winner, loser, 21, 14, week))
            week += 1
    table = NflStandings(DIVS, CONFS, results, seed=1, season=2026)
    seeds = table.seeds("afc")
    assert seeds[0] == "e"
    assert set(seeds[:4]) == {"e", "a", "i", "m"}
    assert seeds[4] == "f"


# --- The playoffs ----------------------------------------------------------------------------

SEEDS = {"afc": ["a1", "a2", "a3", "a4", "a5", "a6", "a7"],
         "nfc": ["n1", "n2", "n3", "n4", "n5", "n6", "n7"]}


def test_the_wild_card_round_gives_only_the_top_seed_a_bye() -> None:
    games = next_round("wild-card", SEEDS, {})
    assert len(games) == 6
    pairs = {(g.home, g.away) for g in games}
    assert ("a2", "a7") in pairs and ("a3", "a6") in pairs and ("a4", "a5") in pairs
    assert all("1" not in g.home + g.away for g in games)


def test_the_divisional_round_is_reseeded() -> None:
    # The 7 seed won: the top seed plays it; the other two winners meet
    winners = {"afc": ["a1", "a7", "a3", "a4"], "nfc": ["n1", "n2", "n6", "n5"]}
    games = next_round("divisional", SEEDS, winners)
    pairs = {(g.home, g.away) for g in games}
    assert ("a1", "a7") in pairs and ("a3", "a4") in pairs
    assert ("n1", "n6") in pairs and ("n2", "n5") in pairs


def test_the_super_bowl_is_neutral_between_the_champions() -> None:
    games = next_round("conference", SEEDS, {"afc": ["a4", "a2"], "nfc": ["n1", "n3"]})
    assert {(g.home, g.away) for g in games} == {("a2", "a4"), ("n1", "n3")}
    final = next_round("super-bowl", SEEDS, {"afc": ["a4"], "nfc": ["n3"]}, nfc_home=True)
    assert len(final) == 1 and final[0].home == "n3" and final[0].away == "a4"


# --- The power rankings and the passer rating ------------------------------------------------


def test_power_rankings_reward_winning_big() -> None:
    results = [_r("a", "b", 38, 3, w) for w in range(1, 5)]
    rows = power_rankings({k: 75 for k in "abcd"}, results, load_nfl_season().power)
    assert rows[0].team == "a" and rows[-1].team == "b"
    assert [r.rank for r in rows] == [1, 2, 3, 4]


def test_the_nfl_passer_rating() -> None:
    assert passer_rating(20, 30, 300, 3, 0) == 132.6
    assert passer_rating(1, 1, 99, 1, 0) == 158.3
    assert passer_rating(0, 10, 0, 0, 3) == 0.0
