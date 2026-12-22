"""The AI coordinators: play calls, the 4th-down and 2-point charts, tempo, timeouts, the kneel,
the spike, the Hail Mary and onside kicks.

**Calls.** A call is drawn for its situation (down and distance, field zone, clock mode:
coordinators.yaml) from the playbook's weights, tilted by the game plan's sliders. The tables are
built lazily and cached by playbook, plan and situation, so a season reuses them. A coordinator
draws ``candidates`` calls (more for a better coordinator) and calls the one that best counters
what he has seen of the other side this game: each side's tendencies are exponential averages he
learns at his own rate, and only how far they stray from the league's priors counts, so against a
typical opponent a coordinator calls his playbook as written.

**Draws.** Every snap the call stream gives a fixed number of uniforms (``CALL_DRAWS``), drawn
whether or not anyone overrides the call, and the calls are functions of them and the situation.
So the call stream never drifts, and the suggestions a viewer sees (``top_offense`` and
``top_defense``) cost no draws at all.

**Tactics change choices, never ability**: nothing here touches a rating; calls meet each other
through modifiers.yaml, and ratings decide the rest.
"""

import bisect
import math
from collections.abc import Sequence

from cfbcoach.engine.config import (
    PASS,
    RUN,
    SCREEN,
    TENDENCIES_DEFENSE,
    TENDENCIES_OFFENSE,
    Blitz,
    Coverage,
    DefenseBook,
    Football,
    Formation,
    Front,
    OffenseBook,
    Play,
)
from cfbcoach.engine.inputs import GamePlan, TeamInput
from cfbcoach.engine.state import ON_SNAP, READY, RUNNING, SCRIMMAGE, GameState

# The call stream's uniforms per snap: [0] the snap's choice (4th down, try, onside), [1-3] the
# offensive candidates, [4] the formation, [5-7] coverages, [8-10] blitzes, [11-13] packages,
# [14-16] fronts, [17] the tempo's jitter, [18] whether the corners press.
CALL_DRAWS = 19
U_CHOICE, U_PLAY, U_FORMATION, U_COVERAGE, U_BLITZ, U_PACKAGE, U_FRONT, U_TEMPO, U_PRESS = (
    0, 1, 4, 5, 8, 11, 14, 17, 18)
CLOCK_NORMAL, CLOCK_HURRY, CLOCK_PROTECT = 0, 1, 2
DD_BUCKETS, FIELD_ZONES, CLOCK_MODES = 9, 4, 3  # situations (coordinators.yaml)
# Personnel the defense meets with its short-yardage package (goal line, 3rd and 4th and short).
HEAVY = frozenset({"11", "12", "13", "21", "22"})
# A blitzer's rush lane by his role: linebackers come inside, defensive backs off the edge.
_BLITZ_LANE = {5: 1, 6: 1, 7: 0, 8: 0, 9: 0, 10: 0, 11: 0, 12: 1, 13: 0}
_DB_ROLES = frozenset({8, 9, 10, 11, 12, 13})  # NB DB C1 C2 FS SS
_LB_ROLES = frozenset({5, 6, 7})


def _pick(cumulative: Sequence[float], u: float) -> int:
    """The index ``u`` (0-1) lands on in a cumulative weight table."""
    return min(bisect.bisect_right(cumulative, u * cumulative[-1]), len(cumulative) - 1)


def _heaviest(cumulative: Sequence[float]) -> int:
    """The index of the largest weight in a cumulative table (the first, on a tie)."""
    weights = [cumulative[0]] + [cumulative[i] - cumulative[i - 1]
                                 for i in range(1, len(cumulative))]
    return weights.index(max(weights))


def _noise(u: float) -> float:
    """A second, decorrelated number in -0.5..0.5 from a candidate's own uniform (so scoring
    candidates costs no extra draws)."""
    x = u * 7919.0
    return x - math.floor(x) - 0.5


# --- Situations -------------------------------------------------------------------------------


def dd_bucket(down: int, distance: int) -> int:
    """Down and distance as one of the nine buckets (coordinators.yaml)."""
    if down == 1:
        return 0
    if down == 2:
        return 1 if distance <= 3 else 2 if distance <= 7 else 3
    if down == 3:
        return 4 if distance <= 2 else 5 if distance <= 6 else 6
    return 7 if distance <= 2 else 8


def field_zone(yardline: int) -> int:
    if yardline <= 10:
        return 0
    if yardline < 80:
        return 1
    return 2 if yardline < 96 else 3


def scores_needed(fb: Football, deficit: int) -> int:
    """How many scores (a touchdown and a 2-point try each) a deficit takes to tie or lead."""
    return -(-deficit // fb.coord.clock.per_score) if deficit > 0 else 0


def kick_for_it(fb: Football, st: GameState, side: int, half_left: float) -> bool:
    """Whether ``side``'s offense plays for a kick at the end of the half: close to the end, the
    ball where its kicker is reliable, and (in the 4th quarter) a kick that ties or wins."""
    c, rules = fb.coord.clock, fb.rules
    if st.ot or half_left > c.kick_window or st.yardline < st.kick_from[side]:
        return False
    if st.period <= rules.quarters // 2:
        return bool(half_left <= c.kick_window_half)
    lead = st.score[side] - st.score[1 - side]
    if c.kick_tie is not None and lead == -rules.points.fg and half_left > c.kick_tie:
        return False  # a kick that only ties: still playing for the touchdown
    return bool(st.period >= rules.quarters and -rules.points.fg <= lead <= 0)


def clock_mode(st: GameState, side: int, fb: Football) -> int:
    """Whether ``side``'s offense is hurrying (needs points late), protecting a lead (or running
    the clock down for a last kick, or out the half), or neither."""
    rules, c = fb.rules, fb.coord.clock
    if st.ot:
        return CLOCK_NORMAL
    lead = st.score[side] - st.score[1 - side]
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    if half_left <= c.kick_window and kick_for_it(fb, st, side, half_left):
        return CLOCK_PROTECT
    if st.period <= rules.quarters // 2:
        if half_left > c.hurry_half:
            return CLOCK_NORMAL
        # the two-minute drill when the field is in reach; otherwise run the half out
        reach = ((c.reach_to - st.yardline) * c.reach_per_yard
                 - c.reach_timeout * st.timeouts[side])
        return CLOCK_HURRY if half_left >= reach else CLOCK_PROTECT
    game_left = st.game_seconds_left(rules.quarters, rules.quarter_seconds)
    if lead < 0:
        need = scores_needed(fb, -lead)
        extra = c.hurry_per_score * (need - 1) if need <= c.hurry_scores else 0
        if game_left <= c.hurry_game + extra:
            return CLOCK_HURRY
    if lead <= 0 and lead >= -c.per_score and game_left <= c.hurry_half:
        return CLOCK_HURRY
    if lead > 0 and st.period >= rules.quarters and game_left <= c.protect:
        return CLOCK_PROTECT
    return CLOCK_NORMAL


def _tilt(k: float, value: int, default: int) -> float:
    return math.exp(k * (value - default) / 50.0)


# --- The resolved defensive call ---------------------------------------------------------------


class DefCall:
    """A front, coverage and blitz worked out against the eleven spots: who rushes from where,
    who covers each receiver in each zone, the run box, and who tackles at each level."""

    __slots__ = ("blitz", "box", "coverage", "cover", "droppers", "extra", "front", "key", "l1",
                 "l2", "l3", "rushers", "shell", "two_high")

    def __init__(self, front: Front, coverage: Coverage, blitz: Blitz) -> None:
        self.front, self.coverage, self.blitz = front, coverage, blitz
        self.key = (front.index, coverage.index, blitz.index)
        role_slot = front.role_slot
        rush: dict[int, int] = {i: lane for i, lane in enumerate(front.lanes) if lane != 2}
        drops: set[int] = set()
        for group in blitz.drop:
            for role in group:
                slot = role_slot.get(role)
                if slot is not None and slot in rush:
                    del rush[slot]
                    drops.add(slot)
                    break
        db_blitzers = 0
        for group in blitz.rush:
            for role in group:
                slot = role_slot.get(role)
                if slot is not None and slot not in rush and slot not in drops:
                    rush[slot] = _BLITZ_LANE.get(role, 1)
                    db_blitzers += role in _DB_ROLES
                    break
        self.rushers: tuple[tuple[int, int], ...] = tuple(sorted(rush.items()))
        self.droppers = frozenset(drops)
        self.extra = min(2, max(0, len(self.rushers) - 4))
        self.box = front.box + coverage.rotate + db_blitzers
        self.shell = coverage.shell
        self.two_high = coverage.shell == 2
        # who covers each receiver spot (X Z SLOT Y RB) in each zone: a slot, or -1 (nobody)
        cover: list[int] = []
        slot_role = {slot: role for role, slot in role_slot.items()}
        spare = [s for s in range(11) if s not in rush]
        for spot in range(6, 11):
            side = 0 if spot in (6, 9, 10) else 1
            for zone in range(6):
                if coverage.is_man:
                    roles = coverage.man.get(spot, ())
                else:
                    roles = coverage.zones[zone][side]
                slot = -1
                for role in roles:
                    s = role_slot.get(role)
                    if s is not None and s not in rush:
                        slot = s
                        break
                if slot < 0 and not coverage.is_man:
                    # the zone's man is blitzing: a dropping lineman fills it, else whoever's left
                    slot = next(iter(sorted(drops)), -1)
                    if slot < 0:
                        slot = next((s for s in spare
                                     if slot_role.get(s) in _DB_ROLES | _LB_ROLES), -1)
                cover.append(slot)
        self.cover = tuple(cover)
        # tacklers by level: the line and blitzers at the point of attack, then the second level,
        # then the deep defenders
        l1, l2, l3 = [], [], []
        for slot, (role, _, _) in enumerate(front.slots):
            if slot in rush and role not in _DB_ROLES:
                l1.append(slot)
            elif (role in _LB_ROLES or role in (8, 9)  # linebackers, nickel and dime backs
                  or role == 13 and coverage.rotate >= 1 or role == 12 and coverage.rotate >= 2):
                l2.append(slot)  # (a safety the coverage rolls into the box plays here too)
            else:
                l3.append(slot)
            if slot in rush and role in _DB_ROLES:
                l1.append(slot)
        self.l1 = tuple(l1) or tuple(slot for slot, _ in self.rushers)
        self.l2 = tuple(l2) or self.l1
        self.l3 = tuple(l3) or self.l2


_DEF_CALLS: dict[int, DefCall] = {}


def def_call(front: Front, coverage: Coverage, blitz: Blitz) -> DefCall:
    """The resolved call (made once per front, coverage and blitz, then kept)."""
    key = (front.index * 256 + coverage.index) * 256 + blitz.index
    call = _DEF_CALLS.get(key)
    if call is None or call.front is not front:
        call = _DEF_CALLS[key] = DefCall(front, coverage, blitz)
    return call


# --- Call tables (cached by playbook, plan and situation) ----------------------------------------
# Keyed by the definitions too: each league's coordinators weigh situations their own way.

_OFF_TABLES: dict[tuple[object, ...], tuple[tuple[Play, ...], tuple[float, ...]]] = {}
_COV_TABLES: dict[tuple[object, ...], tuple[tuple[Coverage, ...], tuple[float, ...]]] = {}
_BLITZ_TABLES: dict[tuple[object, ...], tuple[tuple[Blitz, ...], tuple[float, ...]]] = {}


def _off_table(fb: Football, book: OffenseBook, plan: GamePlan, dd: int, field: int,
               clock: int) -> tuple[tuple[Play, ...], tuple[float, ...]]:
    key = (fb, book.key, plan.run_pass, plan.deep_shots, dd, field, clock)
    table = _OFF_TABLES.get(key)
    if table is not None:
        return table
    sit, tilt, defaults = fb.coord.situations, fb.coord.tilt, book.plan
    assert plan.run_pass is not None and plan.deep_shots is not None
    pass_tilt = _tilt(tilt.run_pass, plan.run_pass, defaults.run_pass)
    deep_tilt = _tilt(tilt.deep_shots, plan.deep_shots, defaults.deep_shots)
    plays, weights = [], []
    names = ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")
    for play, w in book.plays:
        s = getattr(sit, names[play.tag])
        weight = w * s.dd[dd] * s.field[field] * s.clock[clock]
        if play.tag == RUN:
            weight /= pass_tilt
        elif play.tag >= PASS:
            weight *= pass_tilt
        if play.deep:
            weight *= deep_tilt
        if weight > 0:
            plays.append(play)
            weights.append(weight)
    if not plays:  # a playbook with nothing for this spot (only specials weighted out): anything
        plays = [p for p, _ in book.plays]
        weights = [w for _, w in book.plays]
    cumulative: list[float] = []
    total = 0.0
    for w in weights:
        total += w
        cumulative.append(total)
    table = (tuple(plays), tuple(cumulative))
    _OFF_TABLES[key] = table
    return table


def _coverage_table(fb: Football, book: DefenseBook, plan: GamePlan, dd: int,
                    clock: int) -> tuple[tuple[Coverage, ...], tuple[float, ...]]:
    key = (fb, book.key, plan.shell, plan.man_zone, dd, clock)
    table = _COV_TABLES.get(key)
    if table is not None:
        return table
    tilt, defaults = fb.coord.tilt, book.plan
    sit = fb.coord_def.defense_situations.coverage
    assert plan.shell is not None and plan.man_zone is not None
    two = _tilt(tilt.shell, plan.shell, defaults.shell)
    man = _tilt(tilt.man_zone, plan.man_zone, defaults.man_zone)
    items, cumulative, total = [], [], 0.0
    for cov, w in book.coverages:
        s = sit[cov.key]
        weight = w * s.dd[dd] * s.clock[clock] * (two if cov.shell == 2 else 1.0 / two)
        weight *= man if cov.is_man else 1.0 / man
        if weight > 0:
            total += weight
            items.append(cov)
            cumulative.append(total)
    table = (tuple(items), tuple(cumulative))
    _COV_TABLES[key] = table
    return table


def _blitz_table(fb: Football, book: DefenseBook, plan: GamePlan, dd: int, clock: int,
                 coverage: Coverage) -> tuple[tuple[Blitz, ...], tuple[float, ...]]:
    key = (fb, book.key, plan.blitz_rate, dd, clock, coverage.index)
    table = _BLITZ_TABLES.get(key)
    if table is not None:
        return table
    sit = fb.coord_def.defense_situations.blitz
    assert plan.blitz_rate is not None
    more = _tilt(fb.coord.tilt.blitz, plan.blitz_rate, book.plan.blitz_rate)
    items, cumulative, total = [], [], 0.0
    for blitz, w in book.blitzes:
        if coverage.index not in blitz.coverages:
            continue
        s = sit["none" if not blitz.rush else "blitz"]
        weight = w * s.dd[dd] * s.clock[clock] * (more if blitz.rush else 1.0)
        if weight > 0:
            total += weight
            items.append(blitz)
            cumulative.append(total)
    if not items:  # nothing goes with this coverage in the book: a plain rush
        items, cumulative = [fb.blitz["none"]], [1.0]
    table = (tuple(items), tuple(cumulative))
    _BLITZ_TABLES[key] = table
    return table


# --- One team's coordinators --------------------------------------------------------------------


def candidates(fb: Football, rating: int) -> int:
    n = 1
    for start, count in fb.coord.coordinator.candidates:
        if rating >= start:
            n = count
    return n


class Caller:
    """One team's coordinators: its offensive calls when it has the ball, its defensive calls
    when it hasn't, and what each has learned about the other side this game. Each keeps its
    own call tables by situation (lists indexed by small ints, filled from the shared cache on
    first use), so a snap's call costs no hashing."""

    __slots__ = ("blitz_tables", "counter", "cov_tables", "dbook", "k_def", "k_off", "learn_def",
                 "learn_off", "noise", "obook", "off_tables", "plan", "pri_def", "pri_off",
                 "seen_def", "seen_off")

    def __init__(self, fb: Football, team: TeamInput, plan: GamePlan) -> None:
        self.obook = fb.offense_books[team.offense]
        self.dbook = fb.defense_books[team.defense]
        q = fb.coord.coordinator
        self.k_off = candidates(fb, team.oc)
        self.k_def = candidates(fb, team.dc)
        self.learn_off = q.learn.base + q.learn.per_100 * team.oc / 100.0
        self.learn_def = q.learn.base + q.learn.per_100 * team.dc / 100.0
        self.counter = float(q.counter)
        self.noise = float(q.noise)
        priors = fb.coord.priors
        self.pri_def: tuple[float, ...] = tuple(getattr(priors.defense, t)
                                                for t in TENDENCIES_DEFENSE)
        self.pri_off: tuple[float, ...] = tuple(getattr(priors.offense, t)
                                                for t in TENDENCIES_OFFENSE)
        # the offensive coordinator's picture of the other defense, the defensive coordinator's
        # of the other offense (TENDENCIES_DEFENSE and TENDENCIES_OFFENSE order)
        self.seen_def = list(self.pri_def)
        self.seen_off = list(self.pri_off)
        self.set_plan(fb, plan)

    def set_plan(self, fb: Football, plan: GamePlan) -> None:
        """A new game plan (the tables built for the old one no longer apply)."""
        self.plan = plan
        self.off_tables: list[tuple[tuple[Play, ...], tuple[float, ...]] | None] = \
            [None] * (DD_BUCKETS * FIELD_ZONES * CLOCK_MODES)
        self.cov_tables: list[tuple[tuple[Coverage, ...], tuple[float, ...]] | None] = \
            [None] * (DD_BUCKETS * CLOCK_MODES)
        self.blitz_tables: list[tuple[tuple[Blitz, ...], tuple[float, ...]] | None] = \
            [None] * (DD_BUCKETS * CLOCK_MODES * len(fb.coverages))


def resolve_plan(fb: Football, team: TeamInput) -> GamePlan:
    """The team's game plan with every slider it leaves out taken from its playbooks."""
    o = fb.offense_books[team.offense].plan
    d = fb.defense_books[team.defense].plan
    defaults = GamePlan(run_pass=o.run_pass, tempo=o.tempo, deep_shots=o.deep_shots,
                        fourth_down=o.fourth_down, two_point=o.two_point,
                        blitz_rate=d.blitz_rate, shell=d.shell, man_zone=d.man_zone,
                        press=d.press)
    return team.plan.filled(defaults)


def _off_score(caller: Caller, play: Play) -> float:
    """How well a play counters what the offense's coordinator has seen of the defense, against
    a typical defense."""
    seen, pri, b = caller.seen_def, caller.pri_def, play.beats
    return float((b[0] * (seen[0] - pri[0]) + b[1] * (seen[1] - pri[1])
                  + b[2] * (seen[2] - pri[2]) + b[3] * (seen[3] - pri[3])
                  + b[4] * (seen[4] - pri[4])) * caller.counter)


def offense_call(fb: Football, caller: Caller, opp: Caller, dd: int, field: int, clock: int,
                 u: Sequence[float]) -> tuple[Play, Formation]:
    """The offensive coordinator's call: ``caller.k_off`` candidates from the situation's table,
    the best counter to the other defense's tendencies, and a formation for it."""
    b = (dd * FIELD_ZONES + field) * CLOCK_MODES + clock
    table = caller.off_tables[b]
    if table is None:
        table = caller.off_tables[b] = _off_table(fb, caller.obook, caller.plan, dd, field, clock)
    plays, cumulative = table
    total, last = cumulative[-1], len(cumulative) - 1
    best: Play | None = None
    best_score = -math.inf
    noise = caller.noise
    for i in range(caller.k_off):
        uu = u[U_PLAY + i]
        j = bisect.bisect_right(cumulative, uu * total)
        play = plays[j if j < last else last]
        score = _off_score(caller, play) + noise * _noise(uu)
        if score > best_score:
            best, best_score = play, score
    assert best is not None
    return best, formation_for(caller.obook, best, u[U_FORMATION])


def formation_for(book: OffenseBook, play: Play, u: float) -> Formation:
    formations, cumulative = book.play_formations[play.index]
    return formations[_pick(cumulative, u)]


def top_offense(fb: Football, caller: Caller, dd: int, field: int, clock: int,
                n: int = 4) -> list[tuple[Play, Formation]]:
    """The situation's likeliest calls (weight and counters), with each one's likeliest
    formation: the play-call sheet's suggestions."""
    plays, cumulative = _off_table(fb, caller.obook, caller.plan, dd, field, clock)
    scored = []
    previous = 0.0
    for play, c in zip(plays, cumulative, strict=True):
        weight = c - previous
        previous = c
        scored.append((weight * math.exp(_off_score(caller, play)), play))
    scored.sort(key=lambda x: (-x[0], x[1].index))
    out = []
    for _, play in scored[:n]:
        formations, cw = caller.obook.play_formations[play.index]
        out.append((play, formations[_heaviest(cw)]))
    return out


def _package(book: DefenseBook, personnel: str, short: bool, u: float) -> str:
    group = "short" if short and personnel in HEAVY else personnel
    names, cumulative = book.packages[group]
    return names[_pick(cumulative, u)]


def _front(fb: Football, book: DefenseBook, package: str, u: float) -> Front:
    fronts = book.fronts.get(package)
    if fronts is None:  # the book never plays that package: its most common front instead
        fronts = max(book.fronts.values(), key=lambda f: f[1][-1])
    items, cumulative = fronts
    return items[_pick(cumulative, u)]


def _def_score(caller: Caller, call: DefCall, dd: int) -> float:
    """How well a call counters the offense's tendencies, against a typical offense's."""
    seen, pri = caller.seen_off, caller.pri_off
    if dd <= 3:
        run, prior = seen[0], pri[0]
    elif dd == 4 or dd == 7:
        run, prior = seen[1], pri[1]
    else:
        run, prior = seen[2], pri[2]
    f, c, b = call.front, call.coverage, call.blitz
    run_fit = f.fit_run + c.fit_run + b.fit_run
    pass_fit = f.fit_pass + c.fit_pass + b.fit_pass
    score = (run - prior) * (run_fit - pass_fit) + (seen[3] - pri[3]) * c.fit_deep
    # quick game beats the blitz: a quick-throwing offense makes blitzing worse
    score -= (seen[4] - pri[4]) * call.extra * 0.5
    return float(score * caller.counter)


def defense_call(fb: Football, caller: Caller, personnel: str, short: bool, dd: int, clock: int,
                 u: Sequence[float]) -> DefCall:
    """The defensive coordinator's call against ``personnel`` (he sees who's on the field)."""
    book, plan = caller.dbook, caller.plan
    sit = dd * CLOCK_MODES + clock
    cov_table = caller.cov_tables[sit]
    if cov_table is None:
        cov_table = caller.cov_tables[sit] = _coverage_table(fb, book, plan, dd, clock)
    coverages, cov_cumulative = cov_table
    cov_total, cov_last = cov_cumulative[-1], len(cov_cumulative) - 1
    names, pkg_cumulative = book.packages["short" if short and personnel in HEAVY else personnel]
    pkg_total, pkg_last = pkg_cumulative[-1], len(pkg_cumulative) - 1
    n_cov = len(fb.coverages)
    bisect_right = bisect.bisect_right
    best: DefCall | None = None
    best_score = -math.inf
    noise = caller.noise
    for i in range(caller.k_def):
        uc = u[U_COVERAGE + i]
        j = bisect_right(cov_cumulative, uc * cov_total)
        cov = coverages[j if j < cov_last else cov_last]
        bt = sit * n_cov + cov.index
        b_table = caller.blitz_tables[bt]
        if b_table is None:
            b_table = caller.blitz_tables[bt] = _blitz_table(fb, book, plan, dd, clock, cov)
        blitzes, b_cumulative = b_table
        j = bisect_right(b_cumulative, u[U_BLITZ + i] * b_cumulative[-1])
        blitz = blitzes[min(j, len(b_cumulative) - 1)]
        j = bisect_right(pkg_cumulative, u[U_PACKAGE + i] * pkg_total)
        fronts = book.fronts.get(names[j if j < pkg_last else pkg_last])
        if fronts is None:
            front = _front(fb, book, names[j if j < pkg_last else pkg_last], u[U_FRONT + i])
        else:
            f_items, f_cumulative = fronts
            k = bisect_right(f_cumulative, u[U_FRONT + i] * f_cumulative[-1])
            front = f_items[min(k, len(f_cumulative) - 1)]
        call = def_call(front, cov, blitz)
        score = _def_score(caller, call, dd) + noise * _noise(uc)
        if score > best_score:
            best, best_score = call, score
    assert best is not None
    return best


def top_defense(fb: Football, caller: Caller, personnel: str, short: bool, dd: int, clock: int,
                n: int = 4) -> list[DefCall]:
    """The likeliest defensive calls for the situation (the play-call sheet's suggestions)."""
    book, plan = caller.dbook, caller.plan
    group = "short" if short and personnel in HEAVY else personnel
    names, pc = book.packages[group]
    package = names[_heaviest(pc)]
    fronts = book.fronts.get(package) or max(book.fronts.values(), key=lambda f: f[1][-1])
    front = fronts[0][_heaviest(fronts[1])]
    coverages, cc = _coverage_table(fb, book, plan, dd, clock)
    scored: list[tuple[float, int, DefCall]] = []
    previous = 0.0
    for cov, c in zip(coverages, cc, strict=True):
        cov_w = c - previous
        previous = c
        blitzes, bc = _blitz_table(fb, book, plan, dd, clock, cov)
        prev_b = 0.0
        for blitz, b in zip(blitzes, bc, strict=True):
            w = cov_w * (b - prev_b) / bc[-1]
            prev_b = b
            call = def_call(front, cov, blitz)
            w *= math.exp(_def_score(caller, call, dd))
            scored.append((w, cov.index * 100 + blitz.index, call))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [call for _, _, call in scored[:n]]


def observe(fb: Football, offense: Caller, defense: Caller, play: Play, call: DefCall,
            dd: int) -> None:
    """After a snap, each side's coordinator updates what he's seen of the other: the defense's
    coordinator the offense's run rate (by down group), shots and quick game; the offense's the
    defense's blitzes, man coverage, shells and loaded boxes."""
    a = defense.learn_def
    seen = defense.seen_off
    is_run = 1.0 if play.tag == RUN else 0.5 if play.tag == 1 else 0.0
    group = 0 if dd <= 3 else 1 if dd in (4, 7) else 2
    seen[group] += a * (is_run - seen[group])
    seen[3] += a * ((1.0 if play.deep else 0.0) - seen[3])
    seen[4] += a * ((1.0 if play.quick and play.tag in (PASS, SCREEN) else 0.0) - seen[4])
    b = offense.learn_off
    s = offense.seen_def
    s[0] += b * ((1.0 if call.extra else 0.0) - s[0])
    s[1] += b * ((1.0 if call.coverage.is_man else 0.0) - s[1])
    s[2] += b * ((1.0 if call.shell == 2 else 0.0) - s[2])
    s[3] += b * ((1.0 if call.shell <= 1 else 0.0) - s[3])
    s[4] += b * ((1.0 if call.box >= 8 else 0.0) - s[4])


# --- Clock, 4th down, tries, kickoffs ------------------------------------------------------


def play_clock_used(fb: Football, plan: GamePlan, mode: int, u: float) -> float:
    """Seconds of the play clock the offense uses before snapping."""
    t = fb.coord.tempo
    if mode == CLOCK_HURRY:
        base = t.hurry
    elif mode == CLOCK_PROTECT:
        base = t.milk
    else:
        assert plan.tempo is not None
        lo, mid, hi = t.used
        x = plan.tempo / 50.0
        base = lo + (mid - lo) * x if x <= 1.0 else mid + (hi - mid) * (x - 1.0)
    used: float = base + t.jitter * (2.0 * u - 1.0)
    return max(3.0, min(float(fb.rules.play_clock) - 1.0, used))


def fg_make(fb: Football, leg: float, aim: float, yards_to_goal: int) -> float:
    """The chance a kicker makes a field goal from this far out."""
    f = fb.special.field_goal
    distance = yards_to_goal + f.snap
    x = (f.logit_at_20 - f.per_yard * (distance - 20) + f.per_10_aim * (aim - 75.0) / 10.0
         + f.per_10_leg * (leg - 75.0) / 10.0 * max(0.0, (distance - f.leg_from) / 10.0))
    return 1.0 / (1.0 + math.exp(-x))


def fourth_down(fb: Football, st: GameState, plan: GamePlan, fg_p: float, u: float) -> str:
    """go, punt or fg, from the 4th-down chart, the plan's aggressiveness and the game."""
    fd, rules = fb.coord.fourth_down, fb.rules
    side = st.offense
    yl, dist = st.yardline, st.distance
    lead = st.score[side] - st.score[1 - side]
    assert plan.fourth_down is not None
    aggr = float(plan.fourth_down)
    in_range = fg_p >= fd.fg_min
    fg = rules.points.fg
    if st.ot:
        if lead < 0 and (lead < -fg or not in_range):
            return "go"  # a field goal can't save it
        if in_range and (lead >= -fg or dist > 3):
            return "fg"
        return "go"
    game_left = st.game_seconds_left(rules.quarters, rules.quarter_seconds)
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    late = st.period >= rules.quarters
    go_max = fb.go_distance[yl] + fd.per_aggression * (aggr - 50.0) / 50.0
    if late and lead > 0 and game_left <= fb.coord.clock.protect:
        go_max -= fd.per_aggression * fd.protect / 50.0
    if half_left <= fb.coord.clock.kick_fg + 4 and in_range and not (late and lead < -fg):
        return "fg"
    if late and lead < 0:
        need = scores_needed(fb, -lead)
        # a kick that ties or wins, or leaves one score fewer to get
        kick_helps = lead >= -fg or scores_needed(fb, -lead - fg) < need
        if game_left <= fd.desperate * need:
            if in_range and kick_helps and (lead >= -fg or game_left >= fd.kick_first):
                return "fg"
            return "go"
        if game_left <= fd.late * need and not (in_range and kick_helps):
            go_max = max(go_max, fd.late_go)
    if in_range and fg_p >= fd.fg_prefer and half_left <= 240 and not (late and lead < -fg):
        return "fg"
    p_go = 1.0 / (1.0 + math.exp(-(go_max + 0.5 - dist) / fd.softness))
    if u < p_go:
        return "go"
    return "fg" if in_range else "punt"


def two_point(fb: Football, st: GameState, plan: GamePlan, u: float) -> bool:
    """Whether to go for two after a touchdown (overtime's requirement is the rules')."""
    tp = fb.coord.two_point
    side = st.offense
    margin = st.score[side] - st.score[1 - side]  # after the six, before the try
    assert plan.two_point is not None
    from_quarter = tp.from_quarter - (1 if plan.two_point >= tp.early_at else 0)
    if st.period >= from_quarter and margin in tp.chart:
        return True
    return bool(u < tp.anyway * plan.two_point / 50.0)


def onside(fb: Football, st: GameState, u: float) -> tuple[bool, bool]:
    """Whether the kicking side kicks onside, and whether it's a surprise (else everyone
    expects it: trailing late)."""
    o, rules = fb.coord.onside, fb.rules
    side = st.offense
    lead = st.score[side] - st.score[1 - side]
    if st.period >= rules.quarters and not st.ot:
        game_left = st.game_seconds_left(rules.quarters, rules.quarter_seconds)
        if lead < 0 and -lead <= o.margin and game_left <= o.late:
            # down one score with timeouts to stop the clock: kick deep and trust the defense
            trust = (-lead <= o.one_score and st.timeouts[side] >= o.deep_timeouts
                     and game_left > o.one_score_late)
            if not trust:
                return True, False
    surprise = u < o.surprise
    return surprise, surprise


def kick_aim(fb: Football, st: GameState, u: float, returner_edge: float) -> bool:
    """A dynamic kickoff's aim (coordinators.yaml ``kickoff``): True for the landing zone (a
    return), False deep into the end zone (a touchback at the 35). Aims for the zone more when
    its coverage beats the returner (``returner_edge``, his edge over it), and less leading late.
    Uses the snap's choice uniform, decorrelated (``_noise``): no extra draws."""
    k = fb.coord.kickoff
    assert k is not None
    rules = fb.rules
    side = st.offense
    share = k.zone - k.per_10 * returner_edge / 10.0
    if st.period >= rules.quarters and st.lead(side) > 0 \
            and st.game_seconds_left(rules.quarters, rules.quarter_seconds) <= k.late:
        share = k.late_zone
    return bool(_noise(u) + 0.5 < share)


def wants_timeout(fb: Football, st: GameState, side: int, timeouts: int) -> bool:
    """Whether ``side`` stops a running clock before the snap (``st.offense`` has the ball)."""
    if timeouts <= 0 or st.clock_mode != RUNNING or st.ot:
        return False
    rules, c = fb.rules, fb.coord.clock
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    if side == st.offense:
        return (clock_mode(st, side, fb) == CLOCK_HURRY and half_left <= c.timeout_offense
                and half_left > 1)
    if st.period <= rules.quarters // 2:
        # the end of the 1st half: the other side is running it out in its own end, so get the
        # ball back with time to use
        return (st.period == rules.quarters // 2
                and c.half_defense_min < half_left <= c.half_defense
                and st.yardline < c.half_defense_own and st.down < 4
                and clock_mode(st, st.offense, fb) != CLOCK_HURRY)
    if st.period < rules.quarters:
        return False
    lead = st.score[side] - st.score[1 - side]
    game_left = st.game_seconds_left(rules.quarters, rules.quarter_seconds)
    return lead < 0 and -lead <= c.timeout_margin and game_left <= c.timeout_defense


def kick_setup(fb: Football, st: GameState) -> float | None:
    """Playing for the last kick with a timeout in hand and the clock running out: the seconds
    the offense lets run before calling it (so it kicks with ``kick_leave`` left), else None."""
    if st.ot or st.clock_mode == ON_SNAP or st.phase != SCRIMMAGE:
        return None
    side = st.offense
    rules, c = fb.rules, fb.coord.clock
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    if st.timeouts[side] <= 0 or not kick_for_it(fb, st, side, half_left):
        return None
    ready = float(rules.ready_delay) if st.clock_mode == READY else 0.0
    if half_left > rules.play_clock - ready + 1:
        return None  # the play clock can't run it out: snap and run a play
    return max(0.0, float(half_left - c.kick_leave))


def ice(fb: Football, st: GameState) -> bool:
    """Whether the defense calls a timeout to ice the kicker (a kick to tie or win, late)."""
    rules, c = fb.rules, fb.coord.clock
    side = 1 - st.offense
    if st.ot or st.phase != SCRIMMAGE or st.timeouts[side] <= 0 or st.period < rules.quarters:
        return False
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    lead = st.score[st.offense] - st.score[side]
    return bool(half_left <= c.ice and -rules.points.fg <= lead <= 0
                and (st.down == 4 or half_left <= c.kick_now)
                and st.yardline >= st.kick_from[st.offense] - c.ice_reach)


def kneel(fb: Football, st: GameState) -> bool:
    """Whether the offense takes a knee (as the snap comes, the play clock run): it leads and
    kneeling runs out the half, it's the end of the 1st half and points are out of reach, or it's
    tied late and deep in its own end (playing for overtime)."""
    rules = fb.rules
    side = st.offense
    if st.ot or st.down >= 4:
        return False
    lead = st.score[side] - st.score[1 - side]
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    c = fb.coord.clock
    # each kneel takes a couple of seconds, and the play clock runs between them unless the
    # defense stops it with a timeout
    downs = 4 - st.down
    opp_timeouts = st.timeouts[1 - side]
    burn = downs * 2.0 + max(0, downs - 1 - opp_timeouts) * (rules.play_clock - 1)
    if st.period <= rules.quarters // 2:
        if (half_left > c.hurry_half or st.yardline >= st.kick_from[side]
                or clock_mode(st, side, fb) == CLOCK_HURRY):
            return False
        return bool(half_left <= burn
                    or (half_left <= c.half_kneel and st.yardline < c.half_kneel_inside))
    if lead == 0 and st.period == rules.quarters:
        # tied, deep in its own end with the clock running out: play for overtime
        return bool(half_left <= c.tied_kneel and st.yardline < c.tied_inside)
    if lead <= 0:
        return False
    return bool(half_left <= burn)


def spike(fb: Football, st: GameState) -> bool:
    """Whether the hurrying offense spikes it to stop the clock. Decided before the play clock
    runs (the clock is running, or starts on the ready-for-play): with no timeouts left, or after
    a first down when it's saving its last one."""
    c = fb.coord.clock
    rules = fb.rules
    if st.clock_mode == ON_SNAP or st.down >= 3 or st.ot or st.untimed:
        return False
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    if not c.spike_min < half_left <= c.spike:
        return False
    if clock_mode(st, st.offense, fb) != CLOCK_HURRY:
        return False
    timeouts = st.timeouts[st.offense]
    return timeouts == 0 or (st.clock_mode == READY and timeouts <= c.spike_keep)


def snap_used(fb: Football, st: GameState, mode: int, used: float, spiking: bool) -> float:
    """The play clock the AI offense uses at the end of a half: a spike comes quickly; a hurrying
    offense gets its snap off before the half runs out, if it can; and one playing for a last
    kick with no timeouts snaps it with a few seconds left."""
    if st.clock_mode == ON_SNAP or st.ot:
        return used
    rules, c, t = fb.rules, fb.coord.clock, fb.coord.tempo
    ready = float(rules.ready_delay) if st.clock_mode == READY else 0.0
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    side = st.offense
    if spiking:
        used = t.spike
    if mode == CLOCK_PROTECT and st.timeouts[side] == 0 \
            and kick_for_it(fb, st, side, half_left):
        return max(3.0, min(used, float(half_left + ready - c.kick_leave)))
    if mode == CLOCK_HURRY or spiking:
        latest = half_left + ready - 1.0  # the snap with a second to spare
        fastest = t.spike if spiking else t.hurry - t.jitter
        if latest >= fastest:
            used = min(used, latest)
    return used


def end_of_half(fb: Football, st: GameState, fg_p: float) -> str | None:
    """A kick or a Hail Mary with the half about to run out: "fg", "hail" or None."""
    c, rules = fb.coord.clock, fb.rules
    if st.ot:
        return None
    half_left = st.half_seconds_left(rules.quarters, rules.quarter_seconds)
    if half_left > max(c.kick_fg, c.hail_mary, c.kick_now):
        return None
    side = st.offense
    lead = st.score[side] - st.score[1 - side]
    late = st.period >= rules.quarters
    if late and lead > 0:
        return None
    if half_left <= c.kick_now and kick_for_it(fb, st, side, half_left):
        return "fg"
    if half_left > max(c.kick_fg, c.hail_mary):
        return None
    if fg_p >= c.fg_last and half_left <= c.kick_fg and not (late and lead < -rules.points.fg):
        return "fg"
    if half_left <= c.hail_mary and c.hail_from <= st.yardline < c.hail_to:
        return "hail"
    return None
