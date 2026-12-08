"""The choreographer (docs/LIVE.md, "Choreography"): tracing a game changes nothing, and every
snap's picture has 22 players on the field, nobody faster than the fastest allowed, the ball
carrier tackled at the resolved spot with a defender on him, in about a millisecond a snap."""

import math
import time

from conftest import MakeSetup

from cfbcoach.engine import Game
from cfbcoach.engine.choreo import choreograph, next_ball_x
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.choreo.render import page

DOWNS = ("run", "pass", "scramble", "sack")


def test_tracing_changes_nothing(make_setup: MakeSetup) -> None:
    plain = Game(make_setup("ohio-state", "michigan", seed=4)).run().to_json()
    traced = Game(make_setup("ohio-state", "michigan", seed=4))
    traced.tracing = True
    assert traced.run().to_json() == plain


def _anims(make_setup: MakeSetup, seed: int) -> list[tuple[object, dict]]:  # type: ignore[type-arg]
    setup = make_setup("georgia", "kent-state", seed=seed)
    game = Game(setup)
    game.tracing = True
    out = []
    ball_x = None
    while not game.done:
        play = game.snap()
        anim = choreograph(game.trace, play, seed=setup.seed, key=setup.key, snap_no=game.snaps,
                           ball_x=ball_x)
        if anim is not None:
            out.append((play, anim))
            ball_x = next_ball_x(anim)
    return out


def test_every_picture_keeps_the_rules(make_setup: MakeSetup) -> None:
    fast = load_choreo().speed.fast
    checked = 0
    for seed in (1, 2):
        for play, anim in _anims(make_setup, seed):
            ids, frames = anim["ids"], anim["frames"]
            assert anim["hz"] == 10 and len(ids) == 22 and len(set(ids)) == 22
            assert len(anim["roles"]) == 22 and len(anim["pre"]) == 44
            assert all(len(f) == 49 for f in frames) and frames[0][0] == 0.0
            for k, f in enumerate(frames):
                xs, ys = f[5::2], f[6::2]
                assert all(0.0 <= x <= 53.3 for x in xs), play.text
                assert all(-10.0 <= y <= 110.0 for y in ys), play.text
                if k:
                    prev = frames[k - 1]
                    for i in range(22):
                        v = math.hypot(f[5 + 2 * i] - prev[5 + 2 * i],
                                       f[6 + 2 * i] - prev[6 + 2 * i]) * 10
                        assert v <= fast + 0.3, (play.text, anim["roles"][i], v)
            kinds = [e["kind"] for e in anim["events"]]
            assert kinds[0] == "snap" or play.kind == "penalty"
            assert kinds[-1] == "whistle"
            plain = (play.kind in DOWNS and "turnover" not in play.tags and "td" not in play.tags
                     and "penalty" not in play.tags and "fumbled" not in play.text
                     and "incomplete" not in play.text and "intercepted" not in play.text)
            if not plain:
                continue
            tackle = next(e["t"] for e in anim["events"]
                          if e["kind"] in ("tackle", "out_of_bounds", "sack"))
            f = frames[min(len(frames) - 1, round(tackle * 10))]
            carrier = f[4]
            assert carrier >= 0, play.text
            cx, cy = f[5 + 2 * carrier], f[6 + 2 * carrier]
            assert abs(cy - (play.yardline + play.yards)) <= 0.6, (play.text, cy)
            if "out_of_bounds" not in kinds:
                near = min(math.hypot(f[5 + 2 * i] - cx, f[6 + 2 * i] - cy)
                           for i in range(11, 22))
                assert near <= 1.6, (play.text, near)
            checked += 1
    assert checked > 150


def test_about_a_millisecond_a_snap(make_setup: MakeSetup) -> None:
    setup = make_setup("ohio-state", "georgia", seed=9)
    game = Game(setup)
    game.tracing = True
    spent, snaps = 0.0, 0
    while not game.done:
        play = game.snap()
        t = time.perf_counter()
        choreograph(game.trace, play, seed=setup.seed, key=setup.key, snap_no=game.snaps)
        spent += time.perf_counter() - t
        snaps += 1
    assert spent / snaps < 0.004  # about 1 ms here; room for a slow test machine


def test_a_picture_renders(make_setup: MakeSetup) -> None:
    play, anim = _anims(make_setup, 3)[5]
    html = page(anim, play.to_json(), "a snap")  # type: ignore[attr-defined]
    assert html.startswith("<!doctype html>") and "<svg" in html and "polyline" in html


def test_kick_returns_form_up_and_big_moments_name_their_man(make_setup: MakeSetup) -> None:
    """The return team falls back from the kick (it doesn't stand and wait for the catch); a
    sack, a broken tackle, a big hit and an interception say who; a kick that's good carries on
    past the posts."""
    returns = moments = goals = 0
    for seed in (1, 2, 3):
        for play, anim in _anims(make_setup, seed):
            events = anim["events"]
            kinds = [e["kind"] for e in events]
            frames = anim["frames"]
            if play.kind == "kickoff" and "catch" in kinds and "touchback" not in kinds:
                t_kick = next(e["t"] for e in events if e["kind"] == "kick")
                t_catch = next(e["t"] for e in events if e["kind"] == "catch")
                a = frames[round(t_kick * 10)]
                b = frames[min(len(frames) - 1, round(t_catch * 10))]
                moved = [math.hypot(b[5 + 2 * i] - a[5 + 2 * i], b[6 + 2 * i] - a[6 + 2 * i])
                         for i in range(12, 22)]
                assert sum(m >= 2.0 for m in moved) >= 7, (play.text, moved)
                returns += 1
            for e in events:
                if e["kind"] in ("sack", "broken_tackle", "interception"):
                    assert "who" in e and 0 <= e["who"] < 22, (play.text, e)
                    moments += 1
                if e["kind"] == "big_hit":
                    assert 0 <= e["who"] < 22
            if play.kind in ("fg", "xp") and "good" in kinds:
                assert frames[-1][2] > 110.0, play.text
                goals += 1
    assert returns >= 3 and moments >= 10 and goals >= 3
