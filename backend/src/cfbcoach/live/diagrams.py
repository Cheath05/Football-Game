"""Play diagrams for the play-call sheet (docs/LIVE.md, "Play diagrams"): each offensive play drawn
from its formation as the choreographer lines it up (engine/choreo/align.py) and its routes as the
choreographer runs them, each run with its path and blocking, and each defensive call as its
front, coverage and blitz against a formation. Plain words go with them: what the play is, what it's
good against, and which of the sheet's simple intents it belongs to.

Coordinates are yards from the ball: x across (negative to the offense's left), y downfield from the
line of scrimmage (positive toward the defense), rounded to 0.1. Nothing here draws a random number
the engine uses (the one coin a route can toss comes from a fixed source).
"""

from functools import cache
from types import SimpleNamespace
from typing import Any, cast

from cfbcoach.engine.choreo import align
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.choreo.plays import OUTSIDE_RUNS, Down
from cfbcoach.engine.choreo.scene import MID
from cfbcoach.engine.config import DROPS, TENDENCIES_DEFENSE, Football, Formation, Play
from cfbcoach.engine.coordinator import DefCall, def_call

QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB = range(11)
SKILL = (X, Z, SLOT, Y, RB)

# The sheet's simple intents, in its order.
OFFENSE_INTENTS = ("run_inside", "run_outside", "short_pass", "medium_pass", "deep", "screen",
                   "play_action")
DEFENSE_INTENTS = ("run", "balanced", "pass", "blitz")

RUN_TEXT = {
    "inside_zone": "The line steps together; the back reads it and cuts to the crease.",
    "outside_zone": "Everyone reaches for the edge; the back presses wide, then cuts up.",
    "power": "A guard pulls through the hole to lead a downhill run.",
    "counter": "A step one way, then the pullers lead it back the other.",
    "duo": "Double-teams inside, straight downhill at the linebackers.",
    "draw": "Shows pass, then hands it off once the rush is upfield.",
    "option": "The QB reads the end man: keeps it or pitches it.",
    "triple_option": "Dive, keep or pitch: the QB reads two defenders.",
    "sweep": "The back runs wide with blockers out in front.",
    "iso": "The lead back goes straight up into the linebacker.",
    "midline": "The QB reads the tackle: hands it inside or keeps it.",
    "dive": "A quick handoff straight up the middle.",
}
PASS_TEXT = {
    "hitch": "Receivers stop at five yards: a quick, safe completion.",
    "stick": "A tight end or slot sits at the sticks with a flat beside him.",
    "snag": "A triangle on one side: a corner, a sit and a flat.",
    "smash": "A hitch under a corner route: high-low on the corner.",
    "flood": "Three levels to one side: deep, middle and flat.",
    "mesh": "Two shallow crossers rub past each other underneath.",
    "four_verts": "Four receivers go deep and stretch every safety.",
    "curl_flat": "A curl over a flat: the outside linebacker can't take both.",
    "dagger": "A seam clears the middle for a deep dig behind it.",
    "y_cross": "The tight end crosses deep over the middle.",
    "slants": "Quick slants inside: the ball's out in a blink.",
    "slant_flat": "A slant and a flat: high-low on the flat defender.",
    "drive": "A shallow cross under a dig.",
    "spacing": "Five short spots across the field: take the open one.",
    "texas": "The back runs an angle route under the linebacker.",
    "choice": "The slot reads his man and breaks away from him.",
    "go_choice": "A go route on one side, an option route on the other.",
    "switch": "Two receivers swap paths off the line to beat press.",
    "boot": "Fake the run, roll out and throw on the move.",
    "crossers": "Crossers from both sides fill the middle.",
    "hail": "Everyone runs to the end zone and the QB heaves it.",
    "shot": "A deep shot off a run look.",
    "screen": "Let the rush through, then a screen behind the blockers.",
    "bubble": "A quick bubble screen to the slot.",
    "glance": "A quick skinny post behind the linebackers.",
    "out": "Out routes to the sideline: a sure gain.",
}
DROP_TEXT = {
    "quick": "A three-step throw: the ball comes out fast.",
    "dropback": "A full drop while the routes develop.",
    "pa": "A run fake, then a throw behind the linebackers.",
    "shot": "Max protection and a deep throw.",
    "screen": "Let the rush through, then a screen behind the blockers.",
    "rpo": "A run with a quick throw if the defender bites.",
    "boot": "Fake the run, roll out and throw on the move.",
    "hail": "Everyone runs to the end zone and the QB heaves it.",
}
BEATS = {"blitz": "the blitz", "man": "man coverage", "two_high": "two deep safeties",
         "single_high": "one deep safety", "box": "a loaded box"}


def _r(v: float) -> float:
    return round(v, 1)


class _Men:
    """Stand-ins for the eleven a formation (or a front) puts out: only their positions."""

    def __init__(self, positions: list[str]) -> None:
        self.men = [SimpleNamespace(pos=p) for p in positions]


def _offense_spots(f: Formation) -> tuple[list[tuple[float, float]], list[str]]:
    men = _Men(["QB", "OT", "OG", "C", "OG", "OT", *(pos for pos, _ in f.roles)]).men
    return align.offense(f, cast(Any, men), 0.0, MID)


def _flat(points: list[tuple[float, float]]) -> list[float]:
    out: list[float] = []
    for x, y in points:
        out += [_r(x - MID), _r(y)]
    return out


def intent_of(play: Play) -> str:
    tag = ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")[play.tag]
    if tag == "SCREEN":
        return "screen"
    if tag == "PA":
        return "play_action"
    if tag == "SHOT":
        return "deep"
    if tag in ("RUN", "RPO"):
        return "run_outside" if play.scheme in OUTSIDE_RUNS or play.scheme in (
            "triple_option", "option") else "run_inside"
    air = play.reads[0].air if play.reads else 8.0
    return "short_pass" if air <= 7.0 else "medium_pass" if air <= 15.0 else "deep"


def text_of(play: Play) -> str:
    if play.kind == "run":
        return RUN_TEXT.get(play.scheme, "A designed run.")
    if play.kind == "rpo":
        return DROP_TEXT["rpo"]
    drop = DROPS[play.drop] if play.drop >= 0 else ""
    return PASS_TEXT.get(play.concept) or DROP_TEXT.get(drop, "A pass play.")


def good_against(play: Play) -> list[str]:
    ranked = sorted(((v, k) for k, v in zip(TENDENCIES_DEFENSE, play.beats, strict=True)
                     if v > 0.0 and k in BEATS), reverse=True)
    return [BEATS[k] for _, k in ranked[:2]]


def _route_coin() -> float:
    return 0.0  # a route's coin (the back's side, an option route's break): always the first way


def offense_play(play: Play, f: Formation, spots: list[tuple[float, float]]) -> dict[str, Any]:
    """One play from one formation: routes, run path and blocking, the QB's drop."""
    cfg = load_choreo()
    shim = cast(Any, SimpleNamespace(los=0.0, bx=MID, rnd=_route_coin))
    out: dict[str, Any] = {"play": play.key, "formation": f.key}
    routes: list[list[float]] = []
    if play.kind in ("pass", "rpo"):
        keep = align.blockers_for(play)
        reads = {r.spot: r for r in play.reads}
        primary = play.reads[0].spot if play.reads else -1
        for o in SKILL:
            if o in keep:
                continue
            x0, _ = spots[o]
            r = reads.get(o)
            if r is not None:
                pts = Down.route(shim, r.route, x0, max(1.0, r.air), o)
            elif play.kind == "rpo":
                continue  # on a run-pass option the others block
            elif f.roles[o - X][0] == "WR":
                pts = Down.route(shim, "go", x0, 22.0, o)
            else:
                pts = Down.route(shim, "flat", x0, 2.0, o)
            routes.append([o, 1 if o == primary else 0, *_flat(pts)])
        out["keep"] = sorted(keep)
    out["routes"] = routes
    qx, qy = spots[QB]
    gun = f.family != align.UNDER_CENTER
    if play.kind == "pass":
        name = DROPS[play.drop] if play.drop >= 0 else "dropback"
        depth, _ = cfg.pass_.drops.get(name, (7.0, 1.3))
        x = MID + (cfg.pass_.boot_width if name == "boot" else 0.0)
        out["drop"] = _flat([(x, -depth)])
        if name in ("pa", "boot") or play.tag == 3:  # play action: the back's fake
            bx, by = spots[RB]
            out["fake"] = _flat([(bx, by), (MID + 1.0, by + 1.5)])
    if play.kind in ("run", "rpo"):
        d = 1.0  # drawn to the offense's right
        lo, hi = cfg.run.outside if play.scheme in OUTSIDE_RUNS or "option" in play.scheme \
            else cfg.run.inside
        hole = MID + d * (lo + hi) / 2.0
        carrier = play.carrier
        cx, cy = spots[carrier]
        if carrier == QB:
            path = [(cx, cy), (hole, -0.4), (hole + d * 1.0, 5.0)]
        else:
            mesh = (qx + d * 0.7, qy + 0.3) if gun else (MID + d * 1.2, -3.2)
            path = [(cx, cy), mesh, (hole, -0.4), (hole + d * 1.0, 5.0)]
        run: dict[str, Any] = {"carrier": carrier, "path": _flat(path), "dir": int(d)}
        scheme = play.scheme
        run["blocks"] = "reach" if scheme in ("inside_zone", "outside_zone", "option",
                                              "triple_option", "sweep") \
            else "pull" if scheme in ("power", "counter") else "drive"
        run["pull"] = [LG] if scheme == "power" else [LG, LT] if scheme == "counter" else []
        run["lead"] = play.lead if play.lead >= 0 else -1
        if play.pitch >= 0:
            px, py = spots[play.pitch]
            run["pitch"] = [play.pitch, *_flat([(px, py), (hole + d * 4.0, -3.5),
                                                 (hole + d * 6.0, 4.0)])]
        out["run"] = run
    return out


@cache
def offense_book(fb: Football, book_key: str) -> dict[str, Any]:
    """A playbook's diagrams: its formations' spots once, then every play from every formation
    it's run from (the sheet's whole playbook)."""
    book = fb.offense_books[book_key]
    formations: dict[str, Any] = {}
    plays: dict[str, Any] = {}
    diagrams: list[dict[str, Any]] = []
    for play, _ in book.plays:
        plays[play.key] = {"name": play.name,
                           "tag": ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")[play.tag],
                           "intent": intent_of(play), "text": text_of(play),
                           "good": good_against(play)}
        for f in book.play_formations.get(play.index, ((), ()))[0]:
            spots, labels = _offense_spots(f)
            if f.key not in formations:
                formations[f.key] = {"name": f.name, "spots": _flat(spots), "labels": labels}
            diagrams.append(offense_play(play, f, spots))
    return {"book": book_key, "formations": formations, "plays": plays, "diagrams": diagrams}


def defense_intent(call: DefCall) -> str:
    rushers = len(call.rushers)
    base = sum(1 for lane in call.front.lanes if lane != 2)  # the front's own rushers
    if rushers > base:
        return "blitz"
    if call.shell == 2 or rushers <= 3:
        return "pass"
    if call.box >= 8 and call.shell <= 1:
        return "run"
    return "balanced"


def defense_words(call: DefCall) -> str:
    n = len(call.rushers)
    man = call.coverage.is_man
    under = "man coverage" if man else "zones"
    intent = defense_intent(call)
    if intent == "blitz":
        deep = ", nobody deep" if call.shell == 0 else ""
        return f"Aggressive: {n} rushers, {under} behind{deep}."
    if intent == "pass":
        if n <= 3:
            return f"Safe: {n} rush and eight in coverage."
        return f"Safe: two deep safeties, {n} rush, {under} underneath."
    if intent == "run":
        return f"Stop the run: {call.box} in the box, one deep safety."
    return f"Balanced: {n} rush, {call.coverage.name.lower()}."


def defense_picture(call: DefCall, f: Formation) -> dict[str, Any]:
    """A defensive call drawn against formation ``f``: where the eleven line up, who rushes
    (with his lane), each zone dropper's landmark and each man defender's receiver."""
    off, _ = _offense_spots(f)
    men = _Men([pos for _, pos, _ in call.front.slots]).men
    spots, labels = align.defense(call, cast(Any, men), off, 0.0, MID, False)
    rush = []
    lt, rt = off[LT][0], off[RT][0]
    for slot, lane in call.rushers:
        x, _ = spots[slot]
        if lane == 0:  # the edge: outside the tackle
            tx = lt - 1.5 if x < MID else rt + 1.5
            ty = -4.5
        else:
            tx, ty = MID + (x - MID) * 0.35, -4.0
        rush.append([slot, _r(tx - MID), _r(ty)])
    zones = [[slot, _r(x - MID), _r(y), 1 if y >= 14.0 else 0]
             for slot, (x, y) in sorted(align.zone_marks(call, 0.0).items())]
    man = [[slot, spot] for slot, spot in sorted(align.man_marks(call).items())]
    return {"spots": _flat(spots), "labels": labels, "off": _flat(off), "rush": rush,
            "zones": zones, "man": man, "intent": defense_intent(call),
            "words": defense_words(call)}


def picture_for(fb: Football, front: str, coverage: str, blitz: str,
                formation: str) -> dict[str, Any]:
    call = def_call(fb.front[front], fb.coverage[coverage], fb.blitz[blitz])
    return defense_picture(call, fb.formation[formation])
