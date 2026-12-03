"""Season schedules for the real world: every team's game count, conference counts, rivalries,
weeks and byes, home and away, FCS opponents, determinism and speed."""

import time
from collections import Counter, defaultdict
from datetime import date

import pytest

from cfbcoach.core.rng import derive_random
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.season import (
    ConferenceRulesDef,
    EraDef,
    RivalryDef,
    SeasonConfig,
    load_season_config,
)
from cfbcoach.defs.world import WorldDefs
from cfbcoach.season.calendar import SeasonCalendar, season_calendar
from cfbcoach.season.schedule import (
    ScheduledGame,
    ScheduleTeam,
    SchedulingError,
    generate_schedule,
    schedule_teams,
    season_schedule,
)

SEED = 20260701


@pytest.fixture(scope="module")
def world() -> WorldDefs:
    return load_world()


@pytest.fixture(scope="module")
def config() -> SeasonConfig:
    return load_season_config()


@pytest.fixture(scope="module", params=[2026, 2027])
def season(request: pytest.FixtureRequest) -> int:
    season: int = request.param
    return season


@pytest.fixture(scope="module")
def schedule(world: WorldDefs, config: SeasonConfig, season: int) -> tuple[ScheduledGame, ...]:
    return season_schedule(SEED, season, world, config)


@pytest.fixture(scope="module")
def teams(world: WorldDefs) -> dict[str, ScheduleTeam]:
    return {t.key: t for t in schedule_teams(world)}


def _calendar(config: SeasonConfig, season: int) -> SeasonCalendar:
    return season_calendar(config.calendar, season)


def _by_team(schedule: tuple[ScheduledGame, ...]) -> dict[str, list[ScheduledGame]]:
    out: dict[str, list[ScheduledGame]] = defaultdict(list)
    for g in schedule:
        out[g.home].append(g)
        out[g.away].append(g)
    return out


def test_every_fbs_team_plays_12_and_every_fcs_team_11(
        schedule: tuple[ScheduledGame, ...], teams: dict[str, ScheduleTeam]) -> None:
    games = _by_team(schedule)
    counts = Counter(len(games[k]) for k, t in teams.items() if t.level == "FBS")
    assert counts == {12: 138}
    assert Counter(len(games[k]) for k, t in teams.items() if t.level == "FCS") == {11: 128}
    for notre_dame_or_uconn in ("notre-dame", "connecticut"):
        assert len(games[notre_dame_or_uconn]) == 12


def test_conference_game_counts(schedule: tuple[ScheduledGame, ...],
                                teams: dict[str, ScheduleTeam], config: SeasonConfig,
                                season: int) -> None:
    rules = config.scheduling.conference_rules(season)
    conference_games: Counter[str] = Counter()
    for g in schedule:
        if g.conference_game:
            assert teams[g.home].conference == teams[g.away].conference
            conference_games[g.home] += 1
            conference_games[g.away] += 1
    for conf, rule in rules.items():
        members = [k for k, t in teams.items() if t.conference == conf]
        counts = Counter(conference_games[k] for k in members)
        if rule.fewer is None:
            assert counts == {rule.games: len(members)}, conf
        else:
            short = len(rule.fewer.teams) or rule.fewer.count
            assert counts == {rule.games: len(members) - short, rule.fewer.games: short}, conf
            for k in rule.fewer.teams:
                assert conference_games[k] == rule.fewer.games
        for a, b in rule.protected:
            assert any(g.conference_game and {g.home, g.away} == {a, b} for g in schedule)


def test_the_2026_acc_split_and_the_pac_12_flex_week(world: WorldDefs,
                                                    config: SeasonConfig) -> None:
    schedule = season_schedule(SEED, 2026, world, config)
    acc: Counter[str] = Counter()
    for g in schedule:
        if g.conference_game and g.home in {t.key for t in world.fbs if t.conference == "acc"}:
            acc[g.home] += 1
            acc[g.away] += 1
    assert {k for k, n in acc.items() if n == 8} == {
        "boston-college", "clemson", "florida-state", "georgia-tech", "north-carolina"}
    flex = [g for g in schedule if g.kind == "flex"]
    assert len(flex) == 4 and all(g.week == 13 and not g.conference_game for g in flex)
    conference_pairs = {frozenset((g.home, g.away)) for g in schedule if g.conference_game}
    assert all(frozenset((g.home, g.away)) in conference_pairs for g in flex)  # rematches


def test_each_pair_meets_once_except_flex_rematches(schedule: tuple[ScheduledGame, ...]) -> None:
    meetings = Counter(frozenset((g.home, g.away)) for g in schedule)
    repeats = [p for p, n in meetings.items() if n > 1]
    assert len(repeats) == sum(1 for g in schedule if g.kind == "flex")


def test_rivalries_are_played(schedule: tuple[ScheduledGame, ...], config: SeasonConfig,
                              season: int) -> None:
    pairs = {frozenset((g.home, g.away)): g for g in schedule}
    for rivalry in config.rivalries:
        game = pairs.get(frozenset(rivalry.teams))
        if rivalry.played_in(season):
            assert game is not None, rivalry.key
            assert game.name == rivalry.name
        elif game is not None:
            assert game.name is None  # met by chance, not as the rivalry


def test_rivalry_weeks_sites_and_hosts(world: WorldDefs, config: SeasonConfig) -> None:
    schedule = season_schedule(SEED, 2026, world, config)
    named = {g.name: g for g in schedule if g.name}
    game = named["The Game"]
    assert (game.week, game.home, game.away) == (13, "ohio-state", "michigan")
    assert game.conference_game and game.kind == "conference"
    red_river = named["Red River Rivalry"]
    assert red_river.date == date(2026, 10, 10) and red_river.neutral
    assert red_river.site == "Cotton Bowl, Dallas"
    assert named["Florida-Georgia"].date == date(2026, 10, 31)
    assert named["Florida-Georgia"].site == "Mercedes-Benz Stadium, Atlanta"
    army_navy = named["Army-Navy Game"]
    assert army_navy.date == date(2026, 12, 12) and army_navy.week == 15
    assert army_navy.neutral and not army_navy.conference_game and army_navy.kind == "rivalry"
    assert named["Apple Cup"].week == 1 and named["Apple Cup"].home == "washington"
    assert named["Sunshine Showdown"].home == "florida-state"
    assert named["Big Game"].week == 12
    assert named["Bayou Classic"].week == 12  # the FCS's last week in 2026
    assert "Oregon-Oregon State" not in named  # off until 2028
    odd = {g.name: g for g in season_schedule(SEED, 2027, world, config) if g.name}
    assert odd["The Game"].home == "michigan"  # the hosts alternate
    assert odd["Apple Cup"].week == 3 and odd["Apple Cup"].home == "washington-state"
    assert odd["Army-Navy Game"].date == date(2027, 12, 4)


def test_one_game_a_week_and_one_or_two_byes(schedule: tuple[ScheduledGame, ...],
                                             teams: dict[str, ScheduleTeam],
                                             config: SeasonConfig, season: int) -> None:
    cal = _calendar(config, season)
    last = cal.last_week.number
    for key, games in _by_team(schedule).items():
        weeks = [g.week for g in games]
        assert len(weeks) == len(set(weeks)), key
        grid = [w for g, w in zip(games, weeks, strict=True) if g.date != cal.army_navy]
        if teams[key].level == "FCS":
            assert max(grid) <= cal.fcs_last_week, key
            continue
        assert max(grid) <= last
        first = 0 if (cal.week0_open or 0 in grid) else 1
        if cal.week0_open and len(grid) < 12:
            first = 1  # Army and Navy: Army-Navy is off the grid
        assert min(grid) >= first, key
        byes = (last - first + 1) - len(grid)
        assert 1 <= byes <= config.scheduling.max_byes, (key, sorted(grid))


def test_week_0(world: WorldDefs, config: SeasonConfig, teams: dict[str, ScheduleTeam]) -> None:
    fbs_week0 = [g for g in season_schedule(SEED, 2026, world, config)
                 if g.week == 0 and teams[g.home].level == teams[g.away].level == "FBS"]
    assert len(fbs_week0) == config.scheduling.week0_games == 8  # exempt games only, 2026
    later = [g for g in season_schedule(SEED, 2027, world, config) if g.week == 0]
    assert len(later) > 30  # open to every team from 2027


def test_home_and_away(schedule: tuple[ScheduledGame, ...], teams: dict[str, ScheduleTeam],
                       config: SeasonConfig) -> None:
    home = Counter(g.home for g in schedule if not g.neutral)
    classes = config.scheduling.classes
    for key, team in teams.items():
        if team.level == "FCS":
            lo, hi = classes["fcs"].home
        elif team.tier == "P4" or key in config.scheduling.power_independents:
            lo, hi = classes["power"].home
        else:
            lo, hi = classes["group"].home
        assert lo <= home[key] <= hi, (key, home[key])
    assert classes["power"].home == (6, 7)
    # Group of Six teams take road paydays at power schools; FCS teams always visit.
    guarantee = [g for g in schedule if g.kind == "guarantee"]
    assert sum(1 for g in guarantee if teams[g.away].tier == "G6") > 40
    assert all(teams[g.home].level == "FBS" for g in schedule
               if teams[g.home].level != teams[g.away].level)


def test_fcs_opponents(schedule: tuple[ScheduledGame, ...],
                       teams: dict[str, ScheduleTeam]) -> None:
    fcs_games: Counter[str] = Counter()
    fbs_games: Counter[str] = Counter()
    for g in schedule:
        levels = teams[g.home].level, teams[g.away].level
        if levels == ("FBS", "FCS"):
            fcs_games[g.home] += 1
            fbs_games[g.away] += 1
        assert levels != ("FCS", "FBS")
    for key, team in teams.items():
        if team.tier == "P4":
            assert fcs_games[key] <= 1, key
        elif team.tier == "G6":
            assert fcs_games[key] <= 2, key
        elif team.level == "FCS":
            assert fbs_games[key] <= 2, key
    assert fcs_games["notre-dame"] == 0
    assert sum(fcs_games.values()) > 80


def test_power_teams_meet_ten_power_opponents(schedule: tuple[ScheduledGame, ...],
                                              teams: dict[str, ScheduleTeam]) -> None:
    power = {k for k, t in teams.items() if t.tier == "P4"} | {"notre-dame"}
    against: Counter[str] = Counter()
    for g in schedule:
        if g.away in power:
            against[g.home] += 1
        if g.home in power:
            against[g.away] += 1
    assert all(against[k] >= 10 for k in power)


def test_notre_dame_plays_five_acc_teams(schedule: tuple[ScheduledGame, ...],
                                         teams: dict[str, ScheduleTeam]) -> None:
    acc = [g for g in schedule if "notre-dame" in (g.home, g.away)
           and teams[g.away if g.home == "notre-dame" else g.home].conference == "acc"]
    assert len(acc) >= 5


def test_kickoff_games_are_neutral(schedule: tuple[ScheduledGame, ...], config: SeasonConfig,
                                   teams: dict[str, ScheduleTeam]) -> None:
    kickoffs = [g for g in schedule if g.kind == "kickoff"]
    assert len(kickoffs) == config.scheduling.kickoff.games
    for g in kickoffs:
        assert g.neutral and g.site in config.scheduling.kickoff.venues
        assert g.week == config.scheduling.kickoff.week
        assert teams[g.home].tier == teams[g.away].tier == "P4" or "notre-dame" in (g.home, g.away)


def test_dates_follow_the_weeks(schedule: tuple[ScheduledGame, ...], config: SeasonConfig,
                                season: int) -> None:
    cal = _calendar(config, season)
    for g in schedule:
        if g.date == cal.army_navy:
            continue
        assert g.date == cal.week(g.week).saturday
    assert list(schedule) == sorted(schedule, key=lambda g: (g.week, g.date, g.home, g.away))


def test_the_same_seed_gives_the_same_schedule(world: WorldDefs, config: SeasonConfig,
                                               schedule: tuple[ScheduledGame, ...],
                                               season: int) -> None:
    assert season_schedule(SEED, season, world, config) == schedule
    other = season_schedule(SEED + 1, season, world, config)
    assert other != schedule
    conference = {frozenset((g.home, g.away)) for g in schedule if g.conference_game}
    assert conference != {frozenset((g.home, g.away)) for g in other if g.conference_game}


def test_a_season_takes_under_a_second(world: WorldDefs, config: SeasonConfig) -> None:
    start = time.perf_counter()
    season_schedule(SEED + 7, 2026, world, config)
    assert time.perf_counter() - start < 1.0


def test_later_seasons_schedule_too(world: WorldDefs, config: SeasonConfig) -> None:
    for season in (2028, 2031):
        games = season_schedule(SEED, season, world, config)
        mac: Counter[str] = Counter()
        for g in games:
            if g.conference_game and g.home in {t.key for t in world.fbs if t.conference == "mac"}:
                mac[g.home] += 1
                mac[g.away] += 1
        assert sorted(mac.values()) == [8] + [9] * 12  # nine MAC games from 2028
        if season == 2028:
            assert any(g.name == "Oregon-Oregon State" for g in games)


# ---------------------------------------------------------------------------- plain inputs


def _league() -> list[ScheduleTeam]:
    """Three six-team FBS conferences and three six-team FCS ones, spread over a small map.
    (With only two FCS conferences their non-conference games would have to pair across one
    divide, which works only when both sides happen to have the same open slots.)"""
    teams = []
    for c, (conf, tier) in enumerate((("north", "P4"), ("south", "G6"), ("west", "G6"))):
        for i in range(6):
            teams.append(ScheduleTeam(f"{conf}-{i}", conf, "FBS", tier, prestige=40 + 5 * i,
                                      latitude=33 + 2 * i, longitude=-80 - 6 * c))
    for c, conf in enumerate(("hills", "plains", "coast")):
        for i in range(6):
            teams.append(ScheduleTeam(f"{conf}-{i}", conf, "FCS", "FCS", latitude=34 + i,
                                      longitude=-82 - 6 * c))
    return teams


def _rules(config: SeasonConfig) -> SeasonConfig:
    """The real non-conference rules with conference rules for the little league."""
    era = EraDef(first_season=2026, conferences={
        "north": ConferenceRulesDef(games=5, protected=(("north-0", "north-1"),)),
        "south": ConferenceRulesDef(games=5),
        "west": ConferenceRulesDef(games=4),
        "hills": ConferenceRulesDef(games=5),
        "plains": ConferenceRulesDef(games=5),
        "coast": ConferenceRulesDef(games=5),
    })
    sched = config.scheduling.model_copy(update={
        "eras": (era,), "partners": {}, "power_independents": (), "no_fcs": (),
        "week0_games": 2})
    return config.model_copy(update={"scheduling": sched})


def test_plain_inputs_make_a_valid_schedule(config: SeasonConfig) -> None:
    small = _rules(config)
    league = _league()
    rivalry = RivalryDef(key="border", name="Border Bowl", teams=("north-3", "south-3"),
                         week="last")
    cal = _calendar(config, 2026)
    games = generate_schedule(2026, league, cal, small.scheduling, [rivalry],
                              derive_random(1, "schedule", 2026))
    counts = Counter(t for g in games for t in (g.home, g.away))
    assert all(counts[t.key] == (12 if t.level == "FBS" else 11) for t in league)
    border = [g for g in games if g.name == "Border Bowl"]
    assert len(border) == 1 and border[0].week == cal.last_week.number
    assert any(g.conference_game and {g.home, g.away} == {"north-0", "north-1"} for g in games)
    again = generate_schedule(2026, league, cal, small.scheduling, [rivalry],
                              derive_random(1, "schedule", 2026))
    assert again == games


def test_clashing_fixed_weeks_are_an_error(config: SeasonConfig) -> None:
    small = _rules(config)
    clash = [RivalryDef(key="one", name="One", teams=("north-3", "south-3"), week=5),
             RivalryDef(key="two", name="Two", teams=("north-3", "west-4"), week=5)]
    with pytest.raises(SchedulingError, match="two fixed games"):
        generate_schedule(2026, _league(), _calendar(config, 2026), small.scheduling, clash,
                          derive_random(1, "schedule", 2026))


def test_an_impossible_placement_stops_with_an_error() -> None:
    """Three teams that all meet need three weeks; with two allowed, the swaps and ejections
    can't succeed, and the placer gives up instead of looping."""
    from collections import defaultdict as dd

    from cfbcoach.season.schedule import _Game, _Placer

    games = [_Game("a", "b", "open", week=1), _Game("b", "c", "open", week=2),
             _Game("a", "c", "open")]
    busy: dict[str, dict[int, int]] = dd(dict)
    for i, g in enumerate(games[:2]):
        busy[g.a][g.week or 0] = i
        busy[g.b][g.week or 0] = i
    allowed = {0: [1, 2], 1: [1, 2], 2: [1, 2]}
    cost = {i: {1: 0.0, 2: 0.0} for i in allowed}
    placer = _Placer(games, allowed, cost, busy, derive_random(1, "test"))
    with pytest.raises(SchedulingError):
        placer.run([2])
