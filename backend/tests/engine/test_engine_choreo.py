"""The choreographer (docs/LIVE.md, "Choreography"): tracing a game changes nothing, and every
snap's picture has 22 players on the field, nobody faster than the fastest allowed, the ball
carrier tackled at the resolved spot with a defender on him, in about a millisecond a snap.
Reads are drawn at the engine's separation, receivers keep working, hits say which way and who
goes down, kicks describe their flight, and the kicker makes the tackle the engine gave him."""

import math
import time
from typing import Any

from conftest import MakeSetup

from cfbcoach.engine import Game
from cfbcoach.engine.choreo import choreograph, next_ball_x
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.choreo.render import page
from cfbcoach.engine.resolve_pass import PassResult
from cfbcoach.engine.trace import Trace

DOWNS = ("run", "pass", "scramble", "sack")


def test_tracing_changes_nothing(make_setup: MakeSetup) -> None:
    plain = Game(make_setup("ohio-state", "michigan", seed=4)).run().to_json()
    traced = Game(make_setup("ohio-state", "michigan", seed=4))
    traced.tracing = True
    assert traced.run().to_json() == plain


def _traced(make_setup: MakeSetup, seed: int,
            teams: tuple[str, str] = ("georgia", "kent-state")) -> list[tuple[Trace, Any, dict]]:  # type: ignore[type-arg]
    setup = make_setup(*teams, seed=seed)
    game = Game(setup)
    game.tracing = True
    out = []
    ball_x = None
    while not game.done:
        play = game.snap()
        anim = choreograph(game.trace, play, seed=setup.seed, key=setup.key, snap_no=game.snaps,
                           ball_x=ball_x)
        if anim is not None and game.trace is not None:
            out.append((game.trace, play, anim))
            ball_x = next_ball_x(anim)
    return out


def _anims(make_setup: MakeSetup, seed: int) -> list[tuple[Any, dict]]:  # type: ignore[type-arg]
    return [(play, anim) for _, play, anim in _traced(make_setup, seed)]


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


def _moved(f: list[float], g: list[float], i: int) -> float:
    return math.hypot(g[5 + 2 * i] - f[5 + 2 * i], g[6 + 2 * i] - f[6 + 2 * i])


def test_reads_are_drawn_at_the_engines_separation(make_setup: MakeSetup) -> None:
    """When the quarterback looks at a read, its receiver and the defender the engine had on him
    are as far apart as the engine's separation says (PassResult.seps, t_reads, covers); a
    defender the engine put on two reads is drawn on the one thrown to."""
    c = load_choreo().pass_.sep_yards
    near = total = 0
    for seed in (1, 2):
        for tr, _, anim in _traced(make_setup, seed):
            res = tr.res if tr.kind == "down" else None
            if not isinstance(res, PassResult) or res.kind != "pass" or res.throwaway:
                continue
            assert tr.play is not None
            frames = anim["frames"]
            for j, r in enumerate(tr.play.reads):
                if j >= len(res.covers) or res.covers[j] < 0:
                    continue
                if j == res.read and (res.intercepted or res.pbu is not None):
                    continue  # he's drawn on the ball
                if j != res.read and (res.t_reads[j] > res.t_throw
                                      or res.covers[j] in res.covers[:j]
                                      or (0 <= res.read < len(res.covers)
                                          and res.covers[res.read] == res.covers[j])):
                    continue
                f = frames[min(len(frames) - 1, round(res.t_reads[j] * 10))]
                o, d = r.spot, 11 + res.covers[j]
                drawn = math.hypot(f[5 + 2 * o] - f[5 + 2 * d], f[6 + 2 * o] - f[6 + 2 * d])
                want = min(c.max, max(c.base, c.base + c.per * res.seps[j]))
                near += abs(drawn - want) <= 1.0
                total += 1
    assert total >= 90 and near / total >= 0.75, (near, total)  # (two games: about 100 reads)


def test_receivers_keep_working_till_the_ball_gets_there(make_setup: MakeSetup) -> None:
    """A receiver who isn't thrown to doesn't stand still once his route's run: he settles and
    shuffles in a zone's window or keeps running against man, until the ball's caught or down,
    then blocks (or pulls up)."""
    idle = runners = 0
    for seed in (1, 2, 3):
        for tr, _, anim in _traced(make_setup, seed):
            res = tr.res if tr.kind == "down" else None
            if not isinstance(res, PassResult) or res.kind != "pass" or tr.play is None:
                continue
            frames = anim["frames"]
            whistle = next(e["t"] for e in anim["events"] if e["kind"] == "whistle")
            downs = anim["down"]
            target = next((r.spot for k, r in enumerate(tr.play.reads) if k == res.read), -1)
            for r in tr.play.reads:
                i = r.spot
                if i == target:
                    continue
                runners += 1
                still = 0.0
                for k in range(15, min(len(frames), int((whistle - 0.3) * 10))):
                    t = k / 10
                    down = any(w == i and a <= t <= b for w, a, b in downs)
                    if not down and _moved(frames[k - 1], frames[k], i) * 10 < 0.3:
                        still += 0.1
                        if still >= 1.0:
                            idle += 1
                            break
                    else:
                        still = 0.0
    assert runners >= 200 and idle / runners <= 0.03, (idle, runners)


def test_hits_say_which_way_and_who_goes_down(make_setup: MakeSetup) -> None:
    """Tackles, missed tackles, sacks and hits carry the man hit (``on``), the hit's direction
    and force; whoever is tackled is on the ground (Anim.down) from just after it, and stays
    put while he's down."""
    hits = 0
    for seed in (1, 2):
        for play, anim in _anims(make_setup, seed):
            downs = anim["down"]
            frames = anim["frames"]
            for e in anim["events"]:
                if e["kind"] not in ("tackle", "broken_tackle", "sack", "big_hit", "qb_hit") \
                        or "on" not in e:
                    continue
                hits += 1
                dx, dy = e["dir"]
                assert abs(math.hypot(dx, dy) - 1.0) <= 0.02, (play.text, e)
                assert 0.0 < e["force"] <= 1.0, (play.text, e)
                if e["kind"] in ("tackle", "sack"):
                    on = e["on"]
                    spans = [(a, b) for w, a, b in downs if w == on and a <= e["t"] + 0.3]
                    assert spans, (play.text, e)
                    a, b = spans[-1]
                    k0, k1 = math.ceil(a * 10), min(len(frames) - 1, math.floor(b * 10))
                    for k in range(k0 + 1, k1 + 1):
                        assert _moved(frames[k - 1], frames[k], on) < 1e-6, (play.text, e)
    assert hits >= 150


def test_kicks_describe_their_phases_and_flight(make_setup: MakeSetup) -> None:
    """Every kick says when the foot meets it (after the plant; for a punt, after the drop; for
    a place kick, after the hold) and how it flies: the ball's height in the frames is the
    descriptor's arc."""
    kicks = 0
    for play, anim in _anims(make_setup, 1):
        if play.kind not in ("kickoff", "onside", "punt", "fg", "xp"):
            continue
        k = anim["kick"]
        assert k is not None, play.text
        kinds = [e["kind"] for e in anim["events"]]
        assert "plant" in kinds and k["plant"] < k["contact"] <= k["land"], (play.text, k)
        if k["kind"] == "punt":
            assert "drop" in kinds and k["drop"] < k["plant"]
        if k["kind"] in ("fg", "xp"):
            assert "hold" in kinds and k["hold"] < k["plant"]
        if "blocked" in k or k["kind"] == "onside":
            continue
        t0, t1, g = k["contact"], k["land"], k["gravity"]
        h0, h1 = k["from"][2], k["to"][2]
        for f in anim["frames"]:
            t = f[0]
            if t0 + 0.05 < t < t1 - 0.05:
                h = h0 + (h1 - h0) * (t - t0) / (t1 - t0) + 0.5 * g * (t - t0) * (t1 - t)
                assert abs(f[3] - h) <= 0.2 and f[3] <= k["apex"][1] + 0.2, (play.text, t)
        kicks += 1
    assert kicks >= 15


def test_the_kicker_hangs_back_and_makes_the_tackle_he_is_given(make_setup: MakeSetup) -> None:
    """On a return the kicker (or punter) waits as a safety well past the kick; when the
    engine names him the tackler, it's him who makes it."""
    cfg = load_choreo().kick
    waited = tackled = 0
    for seed in range(1, 9):
        for tr, play, anim in _traced(make_setup, seed, ("ohio-state", "michigan")):
            k = tr.kick
            kinds = [e["kind"] for e in anim["events"]]
            if tr.kind not in ("kickoff", "punt") or k is None or "catch" not in kinds or k.td:
                continue
            frames = anim["frames"]
            t_catch = next(e["t"] for e in anim["events"] if e["kind"] == "catch")
            y = frames[min(len(frames) - 1, round(t_catch * 10) + 5)][6]
            lo = (cfg.kicker_safety if tr.kind == "kickoff" else cfg.punter_safety)[0]
            assert y >= tr.yardline + lo - 3.0, (play.text, y)
            waited += 1
            if k.tackler is not None and k.tackler is k.kicker:
                hit = next(e for e in anim["events"] if e["kind"] == "tackle")
                assert hit["who"] == 0 and hit["on"] == 11, (play.text, hit)
                tackled += 1
    assert waited >= 30 and tackled >= 1, (waited, tackled)


def test_nobody_stands_and_watches(make_setup: MakeSetup) -> None:
    """While the ball's live everyone on his feet has something to do: hardly any man goes 0.7 s
    under half a yard a second (a holder on his knee, a kneeling quarterback and a foul before
    the snap aside; a kickoff's from the kick)."""
    still: dict[str, int] = {}
    total: dict[str, int] = {}
    for seed in (1, 2, 3):
        for tr, play, anim in _traced(make_setup, seed):
            if tr.kind == "presnap" or play.kind in ("kneel", "spike"):
                continue
            frames = anim["frames"]
            events = anim["events"]
            start = 3
            if tr.kind in ("kickoff", "onside"):
                start += round(next(e["t"] for e in events if e["kind"] == "kick") * 10)
            stop = min(len(frames) - 1, int(events[-1]["t"] * 10))
            for i in range(22):
                if tr.kind in ("fg", "xp") and i == 1:
                    continue
                spans = [(a, b) for w, a, b in anim["down"] if w == i]
                slow = 0
                for k in range(start + 1, stop + 1):
                    if any(a - 0.1 <= k / 10 <= b + 0.1 for a, b in spans):
                        slow = 0
                        continue
                    total[play.kind] = total.get(play.kind, 0) + 1
                    slow = slow + 1 if _moved(frames[k - 1], frames[k], i) < 0.05 else 0
                    if slow >= 7:
                        still[play.kind] = still.get(play.kind, 0) + 1
    assert sum(total.values()) > 200_000
    assert sum(still.values()) / sum(total.values()) <= 0.005, still
    assert all(still.get(k, 0) / n <= 0.02 for k, n in total.items()), (still, total)


def test_blocks_say_who_has_whom(make_setup: MakeSetup) -> None:
    """Anim.blocks: a blocker and the opponent he's on, from when to when; they're within arm's
    reach (give or take a step) all through it, both on their feet."""
    blocks = 0
    for play, anim in _anims(make_setup, 1):
        frames, downs = anim["frames"], anim["down"]
        for i, d, a, b in anim["blocks"]:
            assert (i < 11) != (d < 11) and 0.0 <= a < b <= frames[-1][0], (play.text, i, d, a, b)
            for k in range(round(a * 10), round(b * 10) + 1):
                f = frames[k]
                gap = math.hypot(f[5 + 2 * i] - f[5 + 2 * d], f[6 + 2 * i] - f[6 + 2 * d])
                assert gap <= 2.6, (play.text, i, d, k, gap)
            mid = 0.5 * (a + b)
            assert not any(w == i and s <= a and e >= b for w, s, e in downs), (play.text, mid)
            blocks += 1
    assert blocks >= 700
