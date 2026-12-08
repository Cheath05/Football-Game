"""M6's playbooks: all sixteen load and every play has a formation; they play differently (the
flexbone runs, the run and shoot throws); the triple option pitches and draws within the
choreographer's rules; and a tied team deep in its own end late plays for overtime."""

import math
from collections import Counter
from dataclasses import replace

from conftest import MakeSetup

from cfbcoach.engine import Game, GameSetup
from cfbcoach.engine.choreo import choreograph, next_ball_x
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.config import load_football
from cfbcoach.engine.coordinator import kneel

OFFENSE = {"spread-rpo", "pro-style", "air-raid", "power-i", "west-coast", "pistol", "flexbone",
           "run-and-shoot"}
DEFENSE = {"4-3", "3-4", "4-2-5", "3-3-5-tite", "3-3-5-stack", "4-4-quarters", "46-bear",
           "3-2-6-dime"}


def _with(setup: GameSetup, offense: str, defense: str, seed: int) -> GameSetup:
    return replace(setup, home=replace(setup.home, offense=offense),
                   away=replace(setup.away, defense=defense), seed=seed)


def test_sixteen_playbooks() -> None:
    fb = load_football()
    assert set(fb.offense_books) == OFFENSE and set(fb.defense_books) == DEFENSE
    for book in fb.offense_books.values():
        for play, _ in book.plays:
            formations, _ = book.play_formations[play.index]
            assert formations and all(play.fits(f) for f in formations), (book.key, play.key)
    for dbook in fb.defense_books.values():
        packages = {p for names, _ in dbook.packages.values() for p in names}
        assert packages <= set(dbook.fronts), dbook.key


def _dropbacks(make_setup: MakeSetup, offense: str) -> float:
    base = make_setup("ohio-state", "michigan")
    kinds: Counter[str] = Counter()
    for seed in range(3):
        game = Game(_with(base, offense, "4-3", seed))
        game.run()
        kinds.update(p.kind for p in game.log if p.offense == 0)
    drop = kinds["pass"] + kinds["sack"]
    return drop / (drop + kinds["run"] + kinds["scramble"])


def test_the_flexbone_runs_and_the_run_and_shoot_throws(make_setup: MakeSetup) -> None:
    flexbone, shoot = _dropbacks(make_setup, "flexbone"), _dropbacks(make_setup, "run-and-shoot")
    assert flexbone < 0.35 and shoot > 0.5


def test_the_triple_option_pitches_within_the_rules(make_setup: MakeSetup) -> None:
    fb = load_football()
    fast = load_choreo().speed.fast
    triple = fb.play["triple-option"]
    carriers: Counter[str] = Counter()
    pitched = 0
    for seed in (1, 2, 3):
        setup = _with(make_setup("georgia", "michigan"), "flexbone", "46-bear", seed)
        game = Game(setup)
        game.tracing = True
        ball_x = None
        while not game.done:
            play = game.snap()
            tr = game.trace
            anim = choreograph(tr, play, seed=setup.seed, key=setup.key, snap_no=game.snaps,
                               ball_x=ball_x)
            if anim is None:
                continue
            ball_x = next_ball_x(anim)
            if play.kind != "run" or tr.play is not triple or tr.res is None:
                continue
            men = tr.off_men
            spot = next(i for i, m in enumerate(men) if m is tr.res.carrier)
            carriers[("QB", "RB", "SLOT")[(0, 10, 8).index(spot)]] += 1
            kinds = [e["kind"] for e in anim["events"]]
            if spot == triple.pitch:
                pitched += 1
                assert "pitch" in kinds
            frames = anim["frames"]
            for k in range(1, len(frames)):
                f, prev = frames[k], frames[k - 1]
                for i in range(22):
                    v = math.hypot(f[5 + 2 * i] - prev[5 + 2 * i],
                                   f[6 + 2 * i] - prev[6 + 2 * i]) * 10
                    assert v <= fast + 0.3, (play.text, anim["roles"][i], v)
    # the dive, the keep and the pitch all happen
    assert set(carriers) == {"QB", "RB", "SLOT"} and pitched >= 3, carriers


def test_tied_late_and_backed_up_it_plays_for_overtime(make_setup: MakeSetup) -> None:
    fb = load_football()
    clock = fb.coord.clock
    game = Game(make_setup("ohio-state", "michigan"))
    st = game.state
    st.period, st.clock, st.down = fb.rules.quarters, clock.tied_kneel - 5, 1
    st.score = [17, 17]
    st.yardline = clock.tied_inside - 10
    assert kneel(fb, st)
    st.yardline = clock.tied_inside + 10  # in reach of a field goal: it tries
    assert not kneel(fb, st)
    st.yardline, st.score = clock.tied_inside - 10, [17, 20]  # behind: it tries
    assert not kneel(fb, st)
