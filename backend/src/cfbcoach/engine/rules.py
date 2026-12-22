"""The rules (rules.yaml: college football's, or a league's override, ``engine/leagues.py``): the
clock, downs, scoring, possession, tries, kickoffs, the two-minute timeout and overtime.
Functions that move a ``Game`` on; ``game.py`` decides what is called and resolves the snaps.

- **The clock.** Between plays it runs off the play clock unless it stopped; it stops at 2:00
  of each half for the two-minute timeout; a period ends when it reaches 0:00 (a play that's
  running finishes first, and a try after a touchdown is untimed).
- **Stoppages.** An incomplete pass, a score, a change of possession, a penalty and a timeout
  stop the clock. Out of bounds stops it until the ready-for-play, or until the snap in the last
  2:00 of a half; in the last 2:00 a first down stops it until the ready-for-play.
- **Overtime.** Each team gets a possession from the opponent's 25, the order alternating each
  period; from the 2nd overtime a touchdown must be followed by a 2-point try; from the 3rd the
  teams alternate single 2-point plays from the 3. A team that scores second and leads has won;
  no ties.

The NFL's switches (``leagues/nfl/football/rules.yaml``): a first down never stops the clock;
out of bounds stops it until the snap only in the last 2:00 of the 1st half and the last 5:00
of the 2nd (``oob_until_snap``); the two-minute warning; the 10-second runoff (game.py); tries
from the 15 (a kick) and the 2. **NFL overtime** (``overtime.style: nfl``, ``GameState.xt``) is
a timed period that starts with a kickoff: each side gets the ball once (``xt_had``) unless the
kicking team scores a safety on the first possession; once both have had it, any score, or a
possession that ends with the score unequal, decides it. When the period runs out, a game that
allows ties (``Game.allow_tie``: the regular season) is over, tied or not; a playoff game goes
on into another period with the same possession.
"""

from typing import TYPE_CHECKING

from cfbcoach.engine.report import Drive, ScoringPlay, period_name, spot_text
from cfbcoach.engine.state import END, KICKOFF, ON_SNAP, READY, RUNNING, SCRIMMAGE, TRY, Result

if TYPE_CHECKING:  # game.py imports this module
    from cfbcoach.engine.game import Game


def in_last_two(g: "Game") -> bool:
    """Whether the clock is in the last 2:00 of a half (or of a timed overtime period)."""
    st = g.state
    q = g.fb.rules.quarters
    return not st.ot and (st.period in (q // 2, q) or st.period > q) \
        and st.clock <= g.fb.rules.two_minute


def oob_until_snap(g: "Game") -> bool:
    """Whether a play out of bounds stops the clock until the snap (else until the
    ready-for-play): late in a half, ``oob_until_snap`` seconds of the 1st half's end or the
    2nd's (or a timed overtime period's)."""
    st = g.state
    r = g.fb.rules
    q = r.quarters
    if st.ot:
        return False
    if st.period == q // 2:
        return bool(st.clock <= r.oob_until_snap[0])
    if st.period == q or st.period > q:
        return bool(st.clock <= r.oob_until_snap[1])
    return False


def tick(g: "Game", seconds: float, side: int) -> None:
    """``seconds`` of game time pass with ``side`` in possession."""
    if seconds > 0:
        g.elapsed += seconds
        g.tallies[side].possession += seconds


def run_clock(g: "Game", seconds: float, side: int, between: bool) -> bool:
    """Run ``seconds`` off the clock (``side`` has the ball). Between plays the clock stops at
    the two-minute mark; during a play it stops when the play ends. Returns whether the period
    ran out."""
    st = g.state
    if st.ot or seconds <= 0:
        return False
    rules = g.fb.rules
    before = st.clock
    after = before - seconds
    half_quarter = st.period in (rules.quarters // 2, rules.quarters) or st.period > rules.quarters
    if half_quarter and not st.two_minute and before > rules.two_minute >= after:
        st.two_minute = True
        if between:
            tick(g, before - rules.two_minute, side)
            st.clock = float(rules.two_minute)
            g.log_event("timeout", rules.two_minute_name)
            st.clock_mode = ON_SNAP
            return False
        g.two_minute_due = True  # the play runs on; the clock stops when it ends
    if after <= 0.0:
        tick(g, before, side)
        st.clock = 0.0
        return True
    tick(g, seconds, side)
    st.clock = after
    return False


def after_play_clock(g: "Game", res: Result, first_down: bool) -> None:
    """How the clock starts before the next snap, after a play that stood."""
    st = g.state
    if res.kind in ("spike",) or (res.kind == "pass" and not res.complete):
        st.clock_mode = ON_SNAP
    elif res.oob:
        st.clock_mode = ON_SNAP if oob_until_snap(g) else READY
    elif first_down and g.fb.rules.first_down_stops_late and in_last_two(g):
        st.clock_mode = READY
    else:
        st.clock_mode = RUNNING
    if g.two_minute_due:
        g.two_minute_due = False
        st.clock_mode = ON_SNAP
        if st.clock > 0:
            g.log_event("timeout", g.fb.rules.two_minute_name)


def score(g: "Game", side: int, points: int) -> None:
    st = g.state
    st.score[side] += points
    st.periods[side][-1] += points


def close_drive(g: "Game", result: str, points: int = 0) -> None:
    d = g.drive
    if d is not None and not d.result:
        d.result = result
        d.points = points
        d.seconds = g.elapsed - d.start_elapsed


def current_drive(g: "Game") -> Drive | None:
    """The drive in progress, or None between drives."""
    d = g.drive
    return d if d is not None and not d.result else None


def drive_for_snap(g: "Game") -> Drive:
    """The offense's drive, starting one with this snap if it hasn't one going."""
    st = g.state
    d = g.drive
    if d is None or d.result or d.team != st.offense:
        own, other = g.abbr[st.offense], g.abbr[1 - st.offense]
        d = Drive(len(g.drives) + 1, st.offense, st.period, None if st.ot else st.clock,
                  st.yardline, spot_text(st.yardline, own, other), g.elapsed)
        g.drives.append(d)
        g.drive = d
    return d


def new_series(g: "Game", side: int, yardline: int, result: str | None) -> None:
    """``side`` takes over at ``yardline`` (from its own goal), first and ten; the other side's
    drive ends with ``result``. In overtime a change of possession ends the possession."""
    st = g.state
    if result is not None:
        close_drive(g, result)
    if st.ot:
        ot_next(g)
        return
    if st.xt and xt_change(g, side):
        finish(g)
        return
    st.offense = side
    st.phase = SCRIMMAGE
    st.yardline = max(1, min(99, yardline))
    st.down = 1
    st.distance = min(10, 100 - st.yardline)
    st.clock_mode = ON_SNAP


def first_down(g: "Game", yardline: int) -> None:
    st = g.state
    st.yardline = yardline
    st.down = 1
    st.distance = min(10, 100 - yardline)


def touchdown(g: "Game", side: int, text: str, by_defense: bool = False) -> None:
    """Six points for ``side``, then its try (unless it has just won in overtime)."""
    st = g.state
    rules = g.fb.rules
    score(g, side, rules.points.td)
    g.pending_score = ScoringPlay(st.period, None if st.ot else st.clock, side, "TD", text,
                                  st.score)
    g.scoring.append(g.pending_score)
    if not by_defense:
        close_drive(g, "TD", rules.points.td)
    st.offense = side
    st.phase = TRY
    st.yardline = rules.try_spot
    st.clock_mode = ON_SNAP
    g.try_two_only = st.ot >= rules.overtime.two_point_required_from
    if st.ot and st.ot_turn == 1 and st.score[side] > st.score[1 - side]:
        finish(g)  # the side with the ball second has won: no try
    if st.xt:
        if by_defense:
            st.xt_had[side] = True  # a return: it had the ball
        if all(st.xt_had) and st.score[side] > st.score[1 - side]:
            finish(g)  # both have had the ball, and this wins it: no try


def field_goal_made(g: "Game", side: int, text: str) -> None:
    st = g.state
    score(g, side, g.fb.rules.points.fg)
    g.scoring.append(ScoringPlay(st.period, None if st.ot else st.clock, side, "FG", text,
                                 st.score))
    close_drive(g, "FG", g.fb.rules.points.fg)
    kickoff_after_score(g, side)


def safety(g: "Game", scored_on: int, text: str) -> None:
    """Two points for the defense; the team scored on free-kicks from its own 20."""
    st = g.state
    score(g, 1 - scored_on, g.fb.rules.points.safety)
    g.scoring.append(ScoringPlay(st.period, None if st.ot else st.clock, 1 - scored_on,
                                 "SAFETY", text, st.score))
    close_drive(g, "SAFETY")
    if st.ot:
        ot_next(g)
        return
    if st.xt and st.score[0] != st.score[1]:
        finish(g)  # a safety decides it, even on the first possession
        return
    st.offense = scored_on
    st.phase = KICKOFF
    st.free_kick = True
    st.yardline = g.fb.rules.safety_free_kick
    st.clock_mode = ON_SNAP


def kickoff_after_score(g: "Game", scorer: int) -> None:
    st = g.state
    if st.ot:
        ot_next(g)
        return
    if st.xt and all(st.xt_had) and st.score[0] != st.score[1]:
        finish(g)
        return
    st.offense = scorer
    st.phase = KICKOFF
    st.free_kick = False
    st.yardline = g.fb.rules.kickoff_spot
    st.clock_mode = ON_SNAP


def after_try(g: "Game", side: int) -> None:
    """The try is over: the scoring side kicks off, or overtime moves on."""
    g.pending_score = None
    g.try_two_only = False
    if g.ot_two:
        g.ot_two = False
        ot_next(g)
        return
    kickoff_after_score(g, side)


def finish(g: "Game") -> None:
    st = g.state
    close_drive(g, "GAME")
    g.log_event("period_end", f"End of {period_name(st.period, g.fb.rules.quarters)}")
    st.phase = END


def end_period(g: "Game") -> None:
    """The clock has run out in a quarter: the next quarter, halftime, overtime or the end."""
    st = g.state
    rules = g.fb.rules
    q = rules.quarters
    if st.xt:
        xt_period_end(g)
        return
    if st.period >= q:
        if st.score[0] != st.score[1]:
            finish(g)
            return
        close_drive(g, "HALF")
        g.log_event("period_end", f"End of {period_name(st.period, q)}")
        if rules.overtime.style == "nfl":
            start_xt(g)
        else:
            start_overtime(g)
        return
    g.log_event("period_end", f"End of {period_name(st.period, q)}")
    st.period += 1
    st.clock = float(rules.quarter_seconds)
    st.periods[0].append(0)
    st.periods[1].append(0)
    st.clock_mode = ON_SNAP
    if st.period == q // 2 + 1:  # halftime: the team that kicked to start the game receives
        close_drive(g, "HALF")
        st.timeouts = [rules.timeouts_per_half, rules.timeouts_per_half]
        st.two_minute = False
        st.offense = 1 - st.first_half_kicker
        st.phase = KICKOFF
        st.free_kick = False
        st.yardline = rules.kickoff_spot


def start_overtime(g: "Game") -> None:
    st = g.state
    st.ot = 1
    st.period += 1
    st.clock = 0.0
    winner = 0 if g.rng.random() < 0.5 else 1  # the toss: the winner defends first
    st.ot_order = (1 - winner, winner)
    ot_period_start(g)


def ot_period_start(g: "Game") -> None:
    st = g.state
    st.periods[0].append(0)
    st.periods[1].append(0)
    st.timeouts = [g.fb.rules.overtime.timeouts] * 2
    st.ot_turn = 0
    st.ot_start = (st.score[0], st.score[1])
    ot_possession(g)


def ot_possession(g: "Game") -> None:
    st = g.state
    rules = g.fb.rules
    g.drive = None
    st.offense = st.ot_order[st.ot_turn]
    st.clock_mode = ON_SNAP
    if st.ot >= rules.overtime.alternating_from:
        st.phase = TRY
        st.yardline = rules.try_spot
        g.ot_two = True
        g.try_two_only = True
    else:
        st.phase = SCRIMMAGE
        st.yardline = rules.overtime.start
        st.down = 1
        st.distance = 10


def ot_next(g: "Game") -> None:
    """An overtime possession is over: the other side's, or the period is decided."""
    st = g.state
    if st.phase == END:
        return
    if st.ot_turn == 0:
        st.ot_turn = 1
        ot_possession(g)
        return
    if st.score[0] != st.score[1]:
        finish(g)
        return
    g.log_event("period_end", f"End of {period_name(st.period, g.fb.rules.quarters)}")
    st.ot += 1
    st.period += 1
    st.ot_order = (st.ot_order[1], st.ot_order[0])
    ot_period_start(g)


# --- The NFL's overtime -----------------------------------------------------------------------


def start_xt(g: "Game") -> None:
    """Regulation ended level under the NFL's rules: a timed overtime period, with a new toss
    (the winner receives) and the kickoff."""
    st = g.state
    rules = g.fb.rules
    ot = rules.overtime
    st.xt = 1
    st.xt_had = [False, False]
    st.period += 1
    st.clock = float(ot.playoff_seconds if g.setup.playoff else ot.period_seconds)
    st.periods[0].append(0)
    st.periods[1].append(0)
    st.timeouts = [ot.playoff_timeouts if g.setup.playoff else ot.timeouts] * 2
    st.two_minute = False
    winner = 0 if g.rng.random() < 0.5 else 1  # the toss: the winner receives
    g.drive = None
    st.offense = 1 - winner
    st.phase = KICKOFF
    st.free_kick = False
    st.yardline = rules.kickoff_spot
    st.clock_mode = ON_SNAP


def xt_change(g: "Game", side: int) -> bool:
    """``side`` gets the ball in the NFL's overtime: whether that ends the game (both have had
    the ball and the score is unequal). It has had the ball from now on."""
    st = g.state
    over = st.xt_had[side] and st.score[0] != st.score[1]
    st.xt_had[side] = True
    return over


def xt_period_end(g: "Game") -> None:
    """A timed overtime period has run out: over when the game allows a tie (tied, or won on
    the clock); in a playoff game another period, the possession going on."""
    st = g.state
    rules = g.fb.rules
    ot = rules.overtime
    if g.allow_tie:
        finish(g)
        return
    g.log_event("period_end", f"End of {period_name(st.period, rules.quarters)}")
    st.xt += 1
    st.period += 1
    st.clock = float(ot.playoff_seconds)
    st.periods[0].append(0)
    st.periods[1].append(0)
    st.two_minute = False
    st.clock_mode = ON_SNAP
    if st.xt % 2 == 1:  # every two periods are a half: timeouts again
        st.timeouts = [ot.playoff_timeouts, ot.playoff_timeouts]
