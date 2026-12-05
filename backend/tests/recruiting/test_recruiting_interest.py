"""How a prospect weighs a program: each factor moves the right way, and all else equal a closer
program (or a better one) appeals more, gains interest faster and is worth more to him."""

from collections import Counter
from dataclasses import replace

from cfbcoach.defs.recruiting import FACTORS, load_recruiting
from cfbcoach.recruiting import interest as model
from cfbcoach.recruiting.cycle import Board, Prospect
from cfbcoach.recruiting.programs import Program

CFG = load_recruiting().rules.interest
DECISION = load_recruiting().rules.decision


def test_factors_move_the_right_way() -> None:
    assert model.proximity_factor(CFG, 50, False) > model.proximity_factor(CFG, 500, False) \
        > model.proximity_factor(CFG, 1500, False)
    assert model.proximity_factor(CFG, 1500, True) >= CFG.region_floor
    assert model.prestige_factor(CFG, 90, 100) > model.prestige_factor(CFG, 60, 100)
    # A five-star expects more than a two-star does of the same program.
    assert model.prestige_factor(CFG, 60, 10) < model.prestige_factor(CFG, 60, 2000)
    assert model.pipeline_factor(CFG, 0) < model.pipeline_factor(CFG, 6) \
        <= model.pipeline_factor(CFG, 40) == 1.0
    returning = sorted([70, 72, 75, 80, 82])
    assert model.playing_time_factor(CFG, 70, 1, returning, []) < \
        model.playing_time_factor(CFG, 70, 3, returning, []) == 1.0
    assert model.playing_time_factor(CFG, 60, 1, returning, []) < \
        model.playing_time_factor(CFG, 70, 1, returning, [])
    assert model.playing_time_factor(CFG, 70, 3, returning, [71, 72]) < 1.0  # the class too
    assert model.winning_factor(CFG, 0.9, 8, 9) > model.winning_factor(CFG, 0.3, 2, 9)
    assert model.coaches_factor(CFG, 80, 80) > model.coaches_factor(CFG, 50, 50)


def test_interest_grows_with_effort_and_appeal_and_fades_without() -> None:
    assert model.grow(CFG, 30, 10, 0.8, 1.0) > model.grow(CFG, 30, 10, 0.4, 1.0) > 30
    assert model.grow(CFG, 30, 10, 0.5, 1.2) > model.grow(CFG, 30, 10, 0.5, 1.0)
    assert model.grow(CFG, 30, 0, 0.9, 1.0) < 30
    assert model.grow(CFG, 99, 100, 1.0, 2.0) <= 100
    assert model.value(DECISION, 50, 0.6, True) > model.value(DECISION, 50, 0.6, False)


def _program(pid: int, key: str, lat: float, lon: float, state: str, region: str) -> Program:
    return Program(
        id=pid, key=key, school=key.title(), prestige=70, prestige_rank=20, state=state,
        region=region, latitude=lat, longitude=lon, tier="P4", conference_prestige=60,
        capacity=80000, offense=None, defense=None, head_coach=65,
        coach_development={"WR": 65}, coach_recruiting={"WR": 65}, staff_skill=1.0,
        last_pct=0.6, wins=0, games=0, pipeline=Counter(), returning={"WR": [70, 74, 78]},
        returning_count=70)


def _board(programs: list[Program], prospect: Prospect) -> Board:
    return Board(load_recruiting(), 1, 2026, 2027, programs[0].id, False,
                 {p.id: p for p in programs}, {prospect.id: prospect}, {}, {}, [])


def test_closer_means_more_interest_all_else_equal() -> None:
    """Two programs alike in everything but where they are: the one nearer his Texas home
    appeals more, so it starts with more interest, gains more for the same effort, and is worth
    more to him."""
    defs = load_recruiting()
    wm = defs.rules.prospects.what_matters
    r = Prospect(1, "hs-2027-0001", "Test Prospect", "WR", "TX", 4, 0.95, 120, 1.5, 70,
                 "[" + ",".join(["60"] * 53) + "]", model.weights_for(wm, ["proximity",
                                                                            "prestige", "nil"]),
                 0.05, 0.2, "open", None, None, None)
    near = _program(1, "near", 30.3, -97.7, "TX", "southwest")  # Austin
    far = _program(2, "far", 44.0, -123.1, "OR", "pacific")  # Eugene
    board = _board([near, far], r)
    assert board.factors(r, near)["proximity"] > board.factors(r, far)["proximity"]
    others = [f for f in FACTORS if f not in ("proximity",)]
    assert all(board.factors(r, near)[f] == board.factors(r, far)[f] for f in others)
    a_near, a_far = board.appeal(r, near), board.appeal(r, far)
    assert a_near > a_far
    start_near = board.row(r, near, "2026-07-05").interest
    start_far = board.row(r, far, "2026-07-05").interest
    assert start_near > start_far
    assert model.grow(CFG, 40, 8, a_near, 1.0) > model.grow(CFG, 40, 8, a_far, 1.0)
    assert model.value(DECISION, 50, a_near, False) > model.value(DECISION, 50, a_far, False)
    # The further away, the less: a campus out of state but in his region sits between.
    middle = replace(far, id=3, key="middle", latitude=35.2, longitude=-97.4, state="OK",
                     region="southwest")
    board = _board([near, far, middle], r)
    assert board.appeal(r, near) > board.appeal(r, middle) > board.appeal(r, far)


def test_what_matters_counts_most() -> None:
    wm = load_recruiting().rules.prospects.what_matters
    weights = model.weights_for(wm, ["playing_time", "winning", "prestige"])
    by = dict(zip(FACTORS, weights, strict=True))
    assert by["playing_time"] > by["winning"] > by["prestige"] > by["nil"] == wm.base
    good_time = {f: 0.5 for f in FACTORS} | {"playing_time": 1.0}
    good_nil = {f: 0.5 for f in FACTORS} | {"nil": 1.0}
    assert model.appeal(good_time, weights) > model.appeal(good_nil, weights)
