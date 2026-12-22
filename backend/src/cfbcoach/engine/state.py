"""The state of a game between snaps (``GameState``), and the indices of the statistics each
player keeps (``Man.st``, a list of ints).

Sides are 0 (home) and 1 (away). A yard line is 0-100 from the offense's own goal line (for a
kickoff, from the kicking team's). The clock is the seconds left in the period; college
overtime (``ot``) is untimed, the NFL's (``xt``) has a clock.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # lineup.py and coordinator.py import this module
    from cfbcoach.engine.config import Formation, Play
    from cfbcoach.engine.coordinator import DefCall
    from cfbcoach.engine.lineup import Man

# --- Phases: what the next snap is --------------------------------------------------------------
KICKOFF = 0  # a kickoff (or the free kick after a safety)
SCRIMMAGE = 1  # a down
TRY = 2  # the try after a touchdown (or a single 2-point play from the 3rd overtime)
END = 3

# --- How the clock starts before the next snap -----------------------------------------------
RUNNING = 0  # it never stopped: the play clock's runoff comes off the game clock
READY = 1  # it stopped and starts on the ready-for-play signal (out of bounds, a penalty)
ON_SNAP = 2  # it stopped and starts on the snap (incomplete pass, timeout, score, new series)

# --- Per-player statistics (Man.st) ------------------------------------------------------------
(PASS_COMP, PASS_ATT, PASS_YDS, PASS_TD, PASS_INT, PASS_SACKED, PASS_SACK_YDS, PASS_LONG,
 RUSH_CAR, RUSH_YDS, RUSH_TD, RUSH_LONG, FUMBLES, FUM_LOST,
 REC, TGT, REC_YDS, REC_TD, REC_LONG,
 TKL_SOLO, TKL_AST, TFL, SACKS, INTS, PD, FF, FR, DEF_TD,
 FGM, FGA, FG_LONG, XPM, XPA, KICK_PTS,
 PUNTS, PUNT_YDS, PUNT_LONG, PUNT_IN20, PUNT_TB,
 KR, KR_YDS, PR, PR_YDS, RET_LONG, RET_TD,
 TWO_PT) = range(46)
N_STATS = 46


class GameState:
    """Where the game is between snaps. Rules (``rules.py``) move it on; the coordinators read
    it to make their calls."""

    __slots__ = (
        "clock",  # seconds left in the period (0 in overtime)
        "clock_mode",  # RUNNING, READY or ON_SNAP: how the clock starts before the next snap
        "distance",  # yards to go (to the goal line when goal to go)
        "down",
        "first_half_kicker",  # the side that kicked off to start the game
        "kick_from",  # [home, away]: where each kicker is reliable (coordinator.kick_for_it)
        "free_kick",  # the coming kickoff is a free kick after a safety
        "offense",  # the side with the ball; for a kickoff, the kicking side
        "ot",  # the overtime period (1, 2, ...); 0 in regulation
        "ot_order",  # (first, second): which side has the ball first this overtime period
        "ot_turn",  # 0 or 1: whose possession of the period it is
        "ot_start",  # the score as the overtime period began, for deciding it
        "period",  # 1-4, then 5 for the 1st overtime, 6 for the 2nd...
        "periods",  # points by period: [home list, away list]
        "phase",  # KICKOFF, SCRIMMAGE, TRY or END
        "score",  # [home, away]
        "timeouts",  # [home, away], left in the half (or overtime period)
        "two_minute",  # whether this half's two-minute timeout has happened
        "untimed",  # an untimed down is owed (a defensive foul as time ran out)
        "xt",  # the NFL's timed overtime period (1, 2, ...); 0 otherwise (``ot`` stays 0)
        "xt_had",  # [home, away]: whether each side has had the ball in the NFL's overtime
        "yardline",  # 0-100 from the offense's own goal line
    )

    def __init__(self, quarter_seconds: int, timeouts: int, first_kicker: int) -> None:
        self.period = 1
        self.clock = float(quarter_seconds)
        self.clock_mode = ON_SNAP
        self.offense = first_kicker
        self.first_half_kicker = first_kicker
        self.kick_from = [101, 101]
        self.phase = KICKOFF
        self.free_kick = False
        self.yardline = 35
        self.down = 1
        self.distance = 10
        self.score = [0, 0]
        self.periods: list[list[int]] = [[0], [0]]
        self.timeouts = [timeouts, timeouts]
        self.two_minute = False
        self.untimed = False
        self.ot = 0
        self.ot_order = (0, 1)
        self.ot_turn = 0
        self.ot_start = (0, 0)
        self.xt = 0
        self.xt_had = [False, False]

    @property
    def defense(self) -> int:
        return 1 - self.offense

    def lead(self, side: int) -> int:
        """``side``'s lead (negative when it trails)."""
        return self.score[side] - self.score[1 - side]

    def game_seconds_left(self, quarters: int, quarter_seconds: int) -> float:
        """Seconds left in regulation (0 once it's over), or in a timed overtime period."""
        if self.period > quarters:
            return self.clock if self.xt else 0.0
        return (quarters - self.period) * quarter_seconds + self.clock

    def half_seconds_left(self, quarters: int, quarter_seconds: int) -> float:
        """Seconds left in the current half (0 in college overtime; the period's in the NFL's)."""
        if self.period > quarters:
            return self.clock if self.xt else 0.0
        half_end = quarters // 2 if self.period <= quarters // 2 else quarters
        return (half_end - self.period) * quarter_seconds + self.clock


class Result:
    """What happened on a scrimmage snap, before penalties are judged and the game moves on.
    The resolvers fill it; ``game.py`` credits the statistics and moves the ball only if the
    play stands."""

    __slots__ = (
        "air",  # air yards of a completion
        "assist",  # a second tackler sharing the tackle
        "broken",  # tackles broken on the play
        "carrier",  # who had the ball at the end: the runner, the receiver, the sacked QB
        "complete",
        "contact",  # yards gained when the first tackle try came (or the stop, on a stuff)
        "def_td",  # the defense returned a turnover for a touchdown
        "defender",  # the target's covering defender, if any
        "duration",  # seconds the play took
        "forcer",  # who forced a fumble
        "fumble",
        "fumble_lost",
        "grounding",  # an intentional grounding foul (enforced as a penalty)
        "intercepted",
        "interceptor",
        "kind",  # run, pass, sack, scramble, kneel, spike
        "oob",  # the play ended out of bounds
        "passer",
        "pbu",  # who broke up an incompletion
        "pressure",  # the rush got home before the throw
        "recoverer",  # who recovered a fumble
        "ret",  # yards an interception or fumble was returned
        "route",  # the route thrown to ("post")
        "read",  # which of the play's reads was thrown to (or looked at last), or -1
        "rusher",  # the rusher who got home (the sacker, or who forced a throw)
        "safety",
        "sacker",
        "sep",  # the target's separation (yards, as the reads judged it)
        "t_pressure",  # seconds after the snap when the rush got home (or would have)
        "t_throw",  # seconds after the snap when the ball was thrown (or the QB gave up)
        "tackler",
        "target",
        "td",
        "tfl",  # a tackle for loss on a run
        "throwaway",
        "turnover_spot",  # where the defense got the ball (yards from the offense's goal)
        "yards",  # yards gained from the line of scrimmage
        "zone",  # the zone of the throw (config.ZONES), or -1
    )

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.yards = 0
        self.air = 0
        self.carrier: Man | None = None
        self.passer: Man | None = None
        self.target: Man | None = None
        self.interceptor: Man | None = None
        self.tackler: Man | None = None
        self.assist: Man | None = None
        self.sacker: Man | None = None
        self.pbu: Man | None = None
        self.rusher: Man | None = None
        self.forcer: Man | None = None
        self.recoverer: Man | None = None
        self.complete = False
        self.intercepted = False
        self.def_td = False
        self.fumble = False
        self.fumble_lost = False
        self.td = False
        self.safety = False
        self.oob = False
        self.tfl = False
        self.throwaway = False
        self.grounding = False
        self.pressure = False
        self.ret = 0
        self.broken = 0
        self.duration = 0.0
        self.turnover_spot = 0
        self.route = ""
        self.zone = -1
        self.read = -1
        self.defender: Man | None = None
        self.sep = 0.0
        self.t_throw = 0.0
        self.t_pressure = 0.0
        self.contact = 0.0


class Snap:
    """What a resolver needs about the snap it resolves: the elevens (offense in OFF_SPOTS
    order, defense in its front's slot order), the calls and the situation."""

    __slots__ = ("call", "defense", "distance", "down", "formation", "home", "hurry", "loud",
                 "offense",
                 "off_men", "def_men", "play", "press", "protect", "room", "ypc", "yardline")

    def __init__(self) -> None:
        self.off_men: list[Man] = []
        self.def_men: list[Man] = []
        self.offense = 0  # the side with the ball
        self.defense = 1
        self.play: Play | None = None
        self.formation: Formation | None = None
        self.call: DefCall | None = None
        self.yardline = 25
        self.room = 75  # yards to the goal line
        self.down = 1
        self.distance = 10
        self.hurry = 0  # the offense's clock mode (coordinator.CLOCK_*)
        self.loud = False  # a visiting offense in a loud stadium (crowd noise)
        self.home = 0.0  # home field for the offense: + at home, - away (separation, run edge)
        self.press = False  # the corners press this snap
        self.protect = 0  # the protection's extra blockers (computed by the pass resolver)
        self.ypc = 4.3  # the offense's yards per carry so far (play action sells off it)
