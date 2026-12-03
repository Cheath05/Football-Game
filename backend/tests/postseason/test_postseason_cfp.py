"""The College Football Playoff: the field and its seeds in both formats, the bracket's pairings,
sites and dates, and advancing results through it, checked against the published rules."""

from collections.abc import Mapping, Sequence
from datetime import date

import pytest

from cfbcoach.defs.postseason import CfpFormatDef, PostseasonDefs, load_postseason
from cfbcoach.defs.world import Tier
from cfbcoach.postseason.bracket import Bracket
from cfbcoach.postseason.cfp import (
    Champion,
    Entrant,
    advance,
    build_playoff,
    draw_bracket,
    select_field,
)

ND = "notre-dame"


def defs() -> PostseasonDefs:
    return load_postseason()


def twelve() -> CfpFormatDef:
    return defs().cfp.format_for(2026)


def twenty_four() -> CfpFormatDef:
    return defs().cfp.format_for(2027)


def ranked(count: int = 30, **placed: int) -> list[str]:
    """A ranking of made-up teams r01, r02, ..., with the named teams put at the given ranks
    (``notre_dame=9`` puts Notre Dame 9th)."""
    order = [f"r{i:02d}" for i in range(1, count + 1)]
    for name, rank in sorted(placed.items(), key=lambda item: item[1]):
        order.insert(rank - 1, ND if name == "notre_dame" else name)
    return order[:count]


def power_four(*teams: str) -> list[Champion]:
    return [Champion(t, c, "P4") for t, c in zip(teams, ("sec", "big-ten", "big-12", "acc"),
                                                    strict=False)]


def tiers_for(order: Sequence[str], group_of_six: Sequence[str] = ()) -> dict[str, Tier]:
    tiers: dict[str, Tier] = {t: "P4" for t in order}
    tiers.update({t: "G6" for t in group_of_six})
    tiers[ND] = "IND"
    return tiers


def field(fmt: CfpFormatDef, order: Sequence[str], champions: Sequence[Champion],
          group_of_six: Sequence[str] = ()) -> tuple[Entrant, ...]:
    return select_field(fmt, order, champions, tiers_for(order, group_of_six), notre_dame=ND)


def seeds(entrants: Sequence[Entrant]) -> dict[str, int]:
    return {e.team: e.seed for e in entrants}


def bracket_for(fmt: CfpFormatDef, entrants: Sequence[Entrant], season: int,
                locations: Mapping[str, tuple[float, float]] | None = None) -> Bracket:
    venues = {b.key: b for b in defs().bowls.cfp_bowls}
    return draw_bracket(fmt, defs().cfp.schedule_for(season), entrants, season=season,
                        venues=venues, locations=locations)


def by_seed(bracket: Bracket, entrants: Sequence[Entrant], round_key: str) -> list[tuple[int, ...]]:
    """A round's games as their teams' seeds, top to bottom."""
    seed = seeds(entrants)
    return [tuple(seed[t] for t in g.teams if t is not None)
            for g in bracket.round_games(round_key)]


def chalk(bracket: Bracket, round_key: str) -> Bracket:
    """``bracket`` with the better seed winning every game of the round."""
    return advance(bracket, {g.key: g.teams[0] for g in bracket.round_games(round_key)
                             if g.teams[0] is not None and g.teams[1] is not None})


# --- The 12-team field and its seeds (2026) ---

def test_a_champion_ranked_15th_takes_the_12th_seed() -> None:
    order = ranked()
    entrants = field(twelve(), order, [*power_four("r01", "r02", "r03", "r15"),
                                       Champion("r08", "american", "G6")], ["r08"])
    assert [e.team for e in entrants] == [*order[:11], "r15"]
    assert seeds(entrants)["r15"] == 12
    assert entrants[-1].bid == "power-four-champion" and entrants[-1].rank == 15
    assert [e.team for e in entrants if e.bye] == ["r01", "r02", "r03", "r04"]  # straight seeding


def test_notre_dame_ranked_9th_is_the_9th_seed_and_never_a_champion() -> None:
    order = ranked(notre_dame=9)
    entrants = field(twelve(), order, [*power_four("r01", "r02", "r03", "r04"),
                                       Champion("r05", "pac-12", "G6")], ["r05"])
    nd = next(e for e in entrants if e.team == ND)
    assert (nd.seed, nd.rank, nd.bid) == (9, 9, "at-large")
    assert sum(e.bid == "power-four-champion" for e in entrants) == 4


def test_notre_dame_in_the_top_12_takes_the_last_at_large_place() -> None:
    # Two champions ranked outside the top 12 leave seven at-large places for ranks 4-10, so the
    # guarantee puts Notre Dame (12th) in instead of the 10th team.
    order = ranked(notre_dame=12)
    champions = [*power_four("r01", "r02", "r03", "r20"), Champion("r22", "american", "G6")]
    entrants = field(twelve(), order, champions, ["r22"])
    assert [e.team for e in entrants] == [*order[:9], ND, "r20", "r22"]
    nd = next(e for e in entrants if e.team == ND)
    assert (nd.seed, nd.bid) == (10, "notre-dame")
    assert order[9] not in seeds(entrants)


def test_notre_dame_13th_has_no_guarantee() -> None:
    order = ranked(notre_dame=13)
    champions = [*power_four("r01", "r02", "r03", "r20"), Champion("r22", "american", "G6")]
    assert ND not in seeds(field(twelve(), order, champions, ["r22"]))


def test_a_group_of_six_champion_ranked_20th_is_the_12th_seed() -> None:
    order = ranked()
    entrants = field(twelve(), order, [*power_four("r01", "r02", "r03", "r04"),
                                       Champion("r20", "sun-belt", "G6")], ["r20"])
    assert [e.team for e in entrants] == [*order[:11], "r20"]
    assert (entrants[-1].seed, entrants[-1].bid, entrants[-1].rank) == (12, "group-of-six", 20)


def test_the_group_of_six_place_goes_to_its_highest_ranked_team() -> None:
    # 2026: the highest-ranked Group of Six team, champion or not.
    order = ranked()
    champions = [*power_four("r01", "r02", "r03", "r04"), Champion("r20", "american", "G6")]
    entrants = field(twelve(), order, champions, ["r14", "r20"])
    assert seeds(entrants)["r14"] == 12 and "r20" not in seeds(entrants)
    # The champions-only rule a format can choose instead.
    rules = twelve().bids.model_copy(update={"group_of_six": "highest-ranked-champion"})
    by_champion = field(twelve().model_copy(update={"bids": rules}), order, champions,
                        ["r14", "r20"])
    assert seeds(by_champion)["r20"] == 12 and "r14" not in seeds(by_champion)


def test_unranked_champions_take_the_last_seeds_in_the_order_given() -> None:
    order = ranked(25)
    champions = [*power_four("r01", "r02", "acc-champ", "b12-champ"),
                 Champion("g6-champ", "mac", "G6")]
    entrants = field(twelve(), order, champions, [])
    assert [e.team for e in entrants][-3:] == ["acc-champ", "b12-champ", "g6-champ"]
    assert entrants[-1].rank is None and entrants[-1].bid == "group-of-six"


def test_the_field_needs_a_ranking_without_repeats_and_long_enough() -> None:
    with pytest.raises(ValueError, match="twice"):
        field(twelve(), ["r01", "r01", *ranked()[2:]], power_four("r01", "r02", "r03", "r04"))
    with pytest.raises(ValueError, match="at-large"):
        field(twelve(), ranked(8), power_four("r01", "r02", "r03", "r04"))


# --- The 24-team field (2027 on) ---

def test_the_24_team_field_has_five_automatic_bids_and_19_at_large() -> None:
    order = ranked(40)
    champions = [*power_four("r01", "r06", "r18", "r31"), Champion("r27", "mountain-west", "G6")]
    entrants = field(twenty_four(), order, champions, ["r27"])
    assert len(entrants) == 24
    assert sum(e.bid == "at-large" for e in entrants) == 19
    assert [e.team for e in entrants][-2:] == ["r27", "r31"]
    assert [e.seed for e in entrants if e.bye] == list(range(1, 9))


def test_notre_dame_has_no_guarantee_in_the_24_team_field() -> None:
    order = ranked(40, notre_dame=20)
    champions = [*power_four("r21", "r22", "r23", "r24"), Champion("r25", "mac", "G6")]
    assert ND not in seeds(field(twenty_four(), order, champions, ["r25"]))


# --- The bracket ---

def twelve_team_playoff(locations: Mapping[str, tuple[float, float]] | None = None
                        ) -> tuple[tuple[Entrant, ...], Bracket]:
    order = ranked()
    entrants = field(twelve(), order, [*power_four("r01", "r02", "r03", "r04"),
                                       Champion("r12", "american", "G6")], ["r12"])
    return entrants, bracket_for(twelve(), entrants, 2026, locations)


def test_the_12_team_first_round_is_on_the_better_seeds_campuses() -> None:
    entrants, bracket = twelve_team_playoff()
    assert by_seed(bracket, entrants, "first-round") == [(8, 9), (5, 12), (7, 10), (6, 11)]
    seed = seeds(entrants)
    for game in bracket.round_games("first-round"):
        assert game.site.kind == "campus" and game.site.host == game.teams[0]
        assert seed[game.teams[0] or ""] in (5, 6, 7, 8)
    # Fri 18 Dec (one game) and Sat 19 Dec 2026 (three)
    assert [g.date for g in bracket.round_games("first-round")] == [
        date(2026, 12, 18), date(2026, 12, 19), date(2026, 12, 19), date(2026, 12, 19)]


def test_the_quarterfinals_pair_1_v_8_9_2_v_7_10_3_v_6_11_4_v_5_12() -> None:
    entrants, bracket = twelve_team_playoff()
    assert by_seed(bracket, entrants, "quarterfinals") == [(1,), (4,), (2,), (3,)]
    after = chalk(bracket, "first-round")
    assert by_seed(after, entrants, "quarterfinals") == [(1, 8), (4, 5), (2, 7), (3, 6)]
    upset = advance(bracket, {"first-round-1": "r09", "first-round-2": "r12",
                              "first-round-3": "r10", "first-round-4": "r11"})
    assert by_seed(upset, entrants, "quarterfinals") == [(1, 9), (4, 12), (2, 10), (3, 11)]
    # The 1/4 side meets in one semifinal, 2/3 in the other; no reseeding.
    final_four = chalk(chalk(after, "quarterfinals"), "semifinals")
    assert by_seed(final_four, entrants, "semifinals") == [(1, 4), (2, 3)]
    assert by_seed(final_four, entrants, "final") == [(1, 2)]


def test_the_top_seeds_take_the_quarterfinal_bowls_nearest_home_in_seed_order() -> None:
    locations = {"r01": (33.95, -83.37),   # Athens, Ga.: the Peach Bowl, Atlanta
                 "r02": (34.05, -118.25),  # Los Angeles: the Rose Bowl
                 "r03": (30.27, -97.74),   # Austin: the Cotton Bowl, Arlington
                 "r04": (34.05, -118.25)}  # Los Angeles too, but the Rose is gone: the Fiesta
    entrants, bracket = twelve_team_playoff(locations)
    bowls = {g.teams[0]: g.site.bowl for g in bracket.round_games("quarterfinals")}
    assert bowls == {"r01": "peach", "r02": "rose", "r03": "cotton", "r04": "fiesta"}
    assert [g.date for g in bracket.round_games("quarterfinals")] == [
        date(2027, 1, 1), date(2026, 12, 30), date(2027, 1, 1), date(2027, 1, 1)]
    # The No. 1 seed picks its semifinal too: the Sugar Bowl is nearer Athens than the Orange.
    semifinals = bracket.round_games("semifinals")
    assert [(g.site.bowl, g.date) for g in semifinals] == [
        ("sugar", date(2027, 1, 15)), ("orange", date(2027, 1, 14))]


def test_without_locations_the_seeds_take_the_bowls_in_listed_order() -> None:
    _, bracket = twelve_team_playoff()
    assert [g.site.bowl for g in bracket.round_games("quarterfinals")] == [
        "fiesta", "rose", "cotton", "peach"]  # seeds 1, 4, 2, 3 top to bottom
    final = bracket.final
    assert (final.date, final.site.kind, final.site.stadium, final.site.city) == (
        date(2027, 1, 25), "neutral", "Allegiant Stadium", "Las Vegas")


def test_the_24_team_bracket_gives_seeds_1_to_8_byes_and_home_games() -> None:
    order = ranked(40)
    entrants = field(twenty_four(), order, [*power_four("r01", "r02", "r03", "r04"),
                                            Champion("r05", "pac-12", "G6")], ["r05"])
    bracket = bracket_for(twenty_four(), entrants, 2027)
    assert by_seed(bracket, entrants, "first-round") == [
        (16, 17), (9, 24), (13, 20), (12, 21), (15, 18), (10, 23), (14, 19), (11, 22)]
    assert by_seed(bracket, entrants, "second-round") == [(1,), (8,), (4,), (5,), (2,), (7,),
                                                          (3,), (6,)]
    seed = seeds(entrants)
    # The seeds with byes host the second round, known before the first round is played.
    assert [seed[g.site.host or ""] for g in bracket.round_games("second-round")] == [
        1, 8, 4, 5, 2, 7, 3, 6]
    assert [seed[g.site.host or ""] for g in bracket.round_games("first-round")] == [
        16, 9, 13, 12, 15, 10, 14, 11]
    assert [g.date for g in bracket.round_games("first-round")][::2] == [
        date(2027, 12, 9), date(2027, 12, 10), date(2027, 12, 11), date(2027, 12, 11)]
    assert {g.date for g in bracket.round_games("second-round")} == {
        date(2027, 12, 16), date(2027, 12, 17), date(2027, 12, 18)}
    rounds = chalk(chalk(bracket, "first-round"), "second-round")
    assert by_seed(rounds, entrants, "quarterfinals") == [(1, 8), (4, 5), (2, 7), (3, 6)]
    final = chalk(chalk(chalk(rounds, "quarterfinals"), "semifinals"), "final")
    assert by_seed(final, entrants, "final") == [(1, 2)]
    assert final.champion == "r01"
    assert (final.final.date, final.final.site.stadium) == (date(2028, 1, 24),
                                                           "Caesars Superdome")


def test_build_playoff_uses_the_seasons_format_or_the_override() -> None:
    order = ranked(40)
    champions = [*power_four("r01", "r02", "r03", "r04"), Champion("r05", "pac-12", "G6")]
    tiers = tiers_for(order, ["r05"])
    playoff = build_playoff(defs(), 2026, order, champions, tiers)
    assert (playoff.format, len(playoff.teams), playoff.byes) == (
        "twelve-team", 12, ("r01", "r02", "r03", "r04"))
    assert playoff.seed("r05") == 5
    later = build_playoff(defs(), 2030, order, champions, tiers)
    assert (later.format, len(later.teams)) == ("twenty-four-team", 24)
    chosen = build_playoff(defs(), 2030, order, champions, tiers, override="twelve-team")
    assert (chosen.format, len(chosen.teams)) == ("twelve-team", 12)
    with pytest.raises(ValueError, match="no CFP format"):
        build_playoff(defs(), 2030, order, champions, tiers, override="sixteen-team")


def test_advancing_fills_the_later_rounds_and_crowns_a_champion() -> None:
    _, bracket = twelve_team_playoff()
    results = {"first-round-1": "r09", "first-round-2": "r05", "first-round-3": "r07",
               "first-round-4": "r11"}
    after = advance(bracket, results)
    assert after.game("quarterfinals-1").teams == ("r01", "r09")
    assert after.game("first-round-1").winner == "r09"
    # Passing every result so far again is fine; the bracket only moves on.
    later = advance(after, {**results, "quarterfinals-1": "r09", "quarterfinals-2": "r05"})
    assert later.game("semifinals-1").teams == ("r05", "r09")
    assert later.champion is None
    done = advance(later, {"quarterfinals-3": "r02", "quarterfinals-4": "r11",
                           "semifinals-1": "r09", "semifinals-2": "r11", "final-1": "r11"})
    assert done.final.teams == ("r09", "r11") and done.champion == "r11"
