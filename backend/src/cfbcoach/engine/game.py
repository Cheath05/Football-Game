"""A game, snap by snap (docs/ENGINE.md): ``Game(setup)``, then ``next_decision()`` (what is
about to be decided, the AI's suggestion and its alternatives), ``apply(command)`` (a user's
override for the next snap), ``snap()`` (resolve one snap and return its Play), ``run()`` (play
to the end) and ``report()``.

Two random streams, keyed by content: ``derive_random(seed, "game", key, "play")`` decides how
every snap goes, ``derive_random(seed, "game", key, "call")`` the coordinators' choices. The call
stream gives the same number of uniforms every snap (``coordinator.CALL_DRAWS``) whether or not
a command overrides the AI, so the same seed, setup and commands give the same game: watched,
instant or replayed from its command log (``Game.replay``).

Commands are plain dicts, logged as ``(snap number, command)``:
- ``{"type": "offense", "play": key, "formation": key}`` (the formation is optional);
- ``{"type": "defense", "front": key, "coverage": key, "blitz": key}`` (any of the three);
- ``{"type": "fourth", "choice": "go" | "punt" | "fg"}``;
- ``{"type": "try", "choice": "kick" | "two"}``;
- ``{"type": "kickoff", "choice": "deep" | "onside"}``;
- ``{"type": "timeout", "team": "home" | "away", "used": seconds?}`` (before the next snap;
  with ``used``, called that far into the play clock: the game clock runs that long first);
- ``{"type": "clock", "used": seconds, "delay": bool}``: the offense snaps after ``used`` seconds
  of the play clock (a user calling in real time), clamped to when the offense can be lined up
  (``play_clock_plan()["min_used"]``) and the play clock; ``delay``: the play clock ran out, and
  the offense takes a delay-of-game foul instead of a snap.
A command that doesn't fit the next snap when it comes (a play call before a kickoff) is ignored.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from cfbcoach.core.rng import derive_random
from cfbcoach.engine import penalties as pen
from cfbcoach.engine import rules
from cfbcoach.engine.config import (
    DROPS,
    QB,
    Football,
    Formation,
    Penalty,
    PenaltyDef,
    load_football,
)
from cfbcoach.engine.config import Play as PlayDef
from cfbcoach.engine.coordinator import (
    CALL_DRAWS,
    CLOCK_HURRY,
    CLOCK_NORMAL,
    U_CHOICE,
    U_FORMATION,
    U_PRESS,
    U_TEMPO,
    Caller,
    DefCall,
    clock_mode,
    dd_bucket,
    def_call,
    defense_call,
    end_of_half,
    fg_make,
    field_zone,
    formation_for,
    fourth_down,
    ice,
    kick_aim,
    kick_setup,
    kneel,
    observe,
    offense_call,
    onside,
    play_clock_used,
    resolve_plan,
    snap_used,
    spike,
    top_defense,
    top_offense,
    two_point,
    wants_timeout,
)
from cfbcoach.engine.injuries import hurt, injure
from cfbcoach.engine.inputs import GamePlan, GameSetup
from cfbcoach.engine.leagues import league_of_levels
from cfbcoach.engine.lineup import CompositeSpec, Man, Roster
from cfbcoach.engine.matchup import set_cap
from cfbcoach.engine.report import (
    SIDES,
    Drive,
    GameReport,
    Injury,
    Play,
    ScoringPlay,
    Tally,
    TeamInfo,
    clock_text,
    spot_text,
    yds,
)
from cfbcoach.engine.resolve_pass import resolve_pass
from cfbcoach.engine.resolve_run import resolve_rpo, resolve_run
from cfbcoach.engine.resolve_special import (
    Kick,
    extra_point,
    field_goal,
    kickoff,
    punt,
    return_edge,
)
from cfbcoach.engine.state import (
    DEF_TD,
    END,
    FF,
    FG_LONG,
    FGA,
    FGM,
    FR,
    FUM_LOST,
    FUMBLES,
    INTS,
    KICK_PTS,
    KICKOFF,
    KR,
    KR_YDS,
    ON_SNAP,
    PASS_ATT,
    PASS_COMP,
    PASS_INT,
    PASS_LONG,
    PASS_SACK_YDS,
    PASS_SACKED,
    PASS_TD,
    PASS_YDS,
    PD,
    PR,
    PR_YDS,
    PUNT_IN20,
    PUNT_LONG,
    PUNT_TB,
    PUNT_YDS,
    PUNTS,
    READY,
    REC,
    REC_LONG,
    REC_TD,
    REC_YDS,
    RET_LONG,
    RET_TD,
    RUSH_CAR,
    RUSH_LONG,
    RUSH_TD,
    RUSH_YDS,
    SACKS,
    SCRIMMAGE,
    TFL,
    TGT,
    TKL_AST,
    TKL_SOLO,
    TRY,
    XPA,
    XPM,
    GameState,
    Result,
    Snap,
)
from cfbcoach.engine.trace import Trace

COMMANDS = ("offense", "defense", "fourth", "try", "kickoff", "timeout", "gameplan", "clock")
PLAN_SLIDERS = ("run_pass", "tempo", "deep_shots", "blitz_rate", "shell", "man_zone", "press",
                "fourth_down", "two_point")
assert CALL_DRAWS == 19, "Game._uniforms writes out the call stream's draws: update it too"
MAX_SNAPS = 1500  # far more than any game: a bug guard, never reached
_SPECIAL_PLAY = {"kneel": "kneel", "spike": "spike", "hail": "hail-mary"}

_SPECS: dict[int, tuple[Football, CompositeSpec]] = {}


def composite_spec(fb: Football) -> CompositeSpec:
    """The composites for ``fb``'s definitions (one per definitions: its cache of players'
    composites lasts across games)."""
    got = _SPECS.get(id(fb))
    if got is None or got[0] is not fb:
        r = getattr(fb.tuning, "ratings", None)
        if r is None:
            spec = CompositeSpec(fb.composites)
        else:
            centre = getattr(r, "centre", None)
            spec = CompositeSpec(fb.composites, vars(r.offset), float(getattr(r, "stretch", 1.0)),
                                 vars(centre) if centre is not None else None)
        got = _SPECS[id(fb)] = (fb, spec)
    return got[1]


class Game:
    """One game between two teams (see the module's docstring)."""

    def __init__(self, setup: GameSetup, football: Football | None = None) -> None:
        league = setup.league or league_of_levels(setup.home.level, setup.away.level)
        fb = football or load_football(league)
        for team in (setup.home, setup.away):
            if team.offense not in fb.offense_books:
                raise ValueError(f"{team.key}: no offensive playbook {team.offense!r}")
            if team.defense not in fb.defense_books:
                raise ValueError(f"{team.key}: no defensive playbook {team.defense!r}")
        self.fb = fb
        self.setup = setup
        self.rng = derive_random(setup.seed, "game", setup.key, "play")
        self.calls = derive_random(setup.seed, "game", setup.key, "call")
        set_cap(fb.tuning.matchup_cap)
        spec = composite_spec(fb)
        self.rosters = (Roster(setup.home, 0, spec), Roster(setup.away, 1, spec))
        self.plans = (resolve_plan(fb, setup.home), resolve_plan(fb, setup.away))
        self.callers = (Caller(fb, setup.home, self.plans[0]),
                        Caller(fb, setup.away, self.plans[1]))
        self.abbr = (setup.home.abbr, setup.away.abbr)
        self.drops = tuple(tuple(getattr(fb.tuning.pass_.drops, d)) for d in DROPS)
        self.tallies = (Tally(), Tally())
        self.loud = not setup.neutral  # the home crowd: noise for the visiting offense
        # the game can end level: the rules have ties (the NFL's) and the setup allows one
        self.allow_tie = fb.rules.overtime.ties and setup.allow_tie
        r = fb.rules
        winner = 0 if self.rng.random() < 0.5 else 1  # the coin toss: the winner defers
        self.state = GameState(r.quarter_seconds, r.timeouts_per_half, winner)
        self.state.yardline = r.kickoff_spot
        self.log: list[Play] = []
        self.drives: list[Drive] = []
        self.scoring: list[ScoringPlay] = []
        self.injuries: list[Injury] = []
        self.commands: list[tuple[int, dict[str, Any]]] = []
        self.pending: list[dict[str, Any]] = []
        self.snaps = 0
        self.elapsed = 0.0
        self.drive: Drive | None = None
        self.pending_score: ScoringPlay | None = None  # a touchdown waiting for its try
        self.try_two_only = False  # the coming try must go for two (2nd overtime on)
        self.ot_two = False  # the coming try is an overtime 2-point play (3rd overtime on)
        self.two_minute_due = False  # the two-minute mark passed during the play
        self.carries = [0, 0]  # designed runs and their yards, for play action's sell
        self.run_yards = [0, 0]
        self.ctx = Snap()
        # Far enough from the end of a half, the clock's own decisions (timeouts, the hurry and
        # the four-minute offense, kneels, spikes, last-second kicks) can't apply: every one of
        # them needs the half to be within the longest of their thresholds of its end.
        c = fb.coord.clock
        self.calm_above = max(c.protect, c.hurry_game + c.hurry_per_score * (c.hurry_scores - 1),
                              c.hurry_half, c.timeout_defense, c.timeout_offense, c.spike,
                              c.kick_fg + 4, c.hail_mary, c.kick_window, c.half_defense,
                              4 * r.play_clock)
        # where each kicker is reliable enough to play for a last kick (coordinator.kick_for_it)
        for side in (0, 1):
            k = self.rosters[side].specialist("K")
            self.state.kick_from[side] = next(
                (yl for yl in range(1, 100)
                 if fg_make(fb, k.leg, k.aim, 100 - yl) >= c.kick_p), 101)
        self._u: list[float] | None = None
        self._last: Play | None = None
        self.last_used: float | None = None  # play-clock seconds used before the last snap
        self._delay = False  # the coming snap is a delay of game (the user let the clock run out)
        self._spiking = False  # the coming snap is a spike (decided before the play clock ran)
        self._clock_ran = False  # the game clock was running at the coming snap
        # A watched game records each snap for the choreographer (engine/trace.py): no draws.
        self.tracing = False
        self.trace: Trace | None = None

    # --- The public API ------------------------------------------------------------------------

    @property
    def done(self) -> bool:
        return self.state.phase == END

    @classmethod
    def replay(cls, setup: GameSetup, commands: Sequence[tuple[int, Mapping[str, Any]]],
               football: Football | None = None) -> "Game":
        """The game played again with its command log: the same game."""
        game = cls(setup, football)
        for n, command in commands:
            while game.snaps < n and not game.done:
                game.snap()
            if not game.done:
                game.apply(command)
        while not game.done:
            game.snap()
        return game

    def run(self) -> GameReport:
        """Play to the end."""
        while self.state.phase != END:
            self.snap()
        return self.report()

    def report(self) -> GameReport:
        st = self.state
        teams = tuple(TeamInfo(t.key, t.school, t.nickname, t.abbr, t.color_primary,
                               t.color_secondary, t.level, t.offense, t.defense)
                      for t in (self.setup.home, self.setup.away))
        assert len(teams) == 2
        return GameReport(self.setup.key, self.setup.seed, self.setup.season,
                          self.setup.neutral, (teams[0], teams[1]),
                          (st.score[0], st.score[1]), (list(st.periods[0]), list(st.periods[1])),
                          st.ot or st.xt, (self.rosters[0].men, self.rosters[1].men), self.tallies,
                          self.scoring, self.drives, self.log, self.injuries)

    def apply(self, command: Mapping[str, Any]) -> None:
        """A user's command for the next snap (see the module's docstring). ``ValueError`` for
        one that names nothing the game knows, or a timeout a team hasn't got."""
        cmd = self._check(command)
        self.commands.append((self.snaps, cmd))
        if cmd["type"] == "gameplan":  # from now on: the next snap's calls already use it
            self._gameplan(cmd)
            return
        self.pending.append(cmd)

    def next_decision(self) -> dict[str, Any]:
        """What the next snap decides, the AI's suggestion and its top-3 alternatives. Costs no
        draws: the suggestion is the call the AI would make now (the clock may still run before
        the snap)."""
        st = self.state
        fb = self.fb
        if st.phase == END:
            return {"kind": "none", "snap": self.snaps}
        u = self._uniforms()
        side = st.offense
        out: dict[str, Any] = {
            "snap": self.snaps, "team": SIDES[side], "period": st.period,
            "clock": None if st.ot else clock_text(st.clock),
            "score": {"home": st.score[0], "away": st.score[1]},
            "timeouts": {"home": st.timeouts[0], "away": st.timeouts[1]},
        }
        if st.phase == KICKOFF:
            kick_onside, _ = onside(fb, st, u[U_CHOICE])
            out.update(kind="kickoff", suggested={"choice": "onside" if kick_onside else "deep"},
                       options=["deep", "onside"])
            return out
        out.update(down=st.down if st.phase == SCRIMMAGE else None,
                   distance=st.distance if st.phase == SCRIMMAGE else None,
                   yardline=st.yardline,
                   ball_on=spot_text(st.yardline, self.abbr[side], self.abbr[1 - side]))
        mode = clock_mode(st, side, fb)
        special: str | None = None
        if st.phase == TRY:
            two = self.try_two_only or two_point(fb, st, self.plans[side], u[U_CHOICE])
            out.update(kind="try", suggested={"choice": "two" if two else "kick"},
                       options=["two"] if self.try_two_only else ["kick", "two"])
            dd, zone = 4, 3
        else:
            kicker = self.rosters[side].specialist("K")
            fg_p = fg_make(fb, kicker.leg, kicker.aim, 100 - st.yardline)
            special = self._special(fg_p)
            dd, zone = dd_bucket(st.down, st.distance), field_zone(st.yardline)
            if special == "fg" or (special is None and st.down == 4):
                choice = "fg" if special == "fg" else fourth_down(fb, st, self.plans[side], fg_p,
                                                                  u[U_CHOICE])
                out.update(kind="fourth", suggested={"choice": choice},
                           options=["go", "fg"] if st.ot else ["go", "punt", "fg"])
            else:
                out.update(kind="play")
        caller = self.callers[side]
        play, formation = offense_call(fb, caller, self.callers[1 - side], dd, zone, mode, u)
        if special in _SPECIAL_PLAY:
            play = fb.play[_SPECIAL_PLAY[special]]
            formation = self._formation(play, u[U_FORMATION])
        alternatives = [(p, f) for p, f in top_offense(fb, caller, dd, zone, mode)
                        if p is not play][:3]
        call = defense_call(fb, self.callers[1 - side], formation.personnel,
                            self._short(), dd, mode, u)
        others = [c for c in top_defense(fb, self.callers[1 - side], formation.personnel,
                                         self._short(), dd, mode) if c is not call][:3]
        out["offense"] = {"suggested": _offense_json(play, formation),
                          "top": [_offense_json(p, f) for p, f in alternatives]}
        out["defense"] = {"suggested": _defense_json(call),
                          "top": [_defense_json(c) for c in others]}
        return out

    def play_clock_plan(self) -> dict[str, Any] | None:
        """The play clock before the next down (None before a kickoff or a try, or in
        overtime): its length (40, or 25 when the clock waits for the snap), whether the game
        clock runs with it ("running"), from the ready-for-play ("ready", ``ready_delay`` seconds
        in) or waits for the snap ("stopped"), the earliest the offense can snap (``min_used``
        seconds in: lined up from the huddle, or with no huddle in a hurry) and when the AI
        would (``used``). Costs no draws: the snap's uniforms are drawn once either way."""
        st = self.state
        if st.phase != SCRIMMAGE or st.ot:
            return None
        fb = self.fb
        r = fb.rules
        side = st.offense
        calm = self._calm()
        mode = CLOCK_NORMAL if calm else clock_mode(st, side, fb)
        u = self._uniforms()
        used = play_clock_used(fb, self.plans[side], mode, u[U_TEMPO])
        if not calm:
            used = snap_used(fb, st, mode, used, spike(fb, st))
        t = fb.coord.tempo
        line_up = (t.hurry if mode == CLOCK_HURRY else t.used[2]) - t.jitter
        stopped = st.clock_mode == ON_SNAP or st.untimed
        length = r.play_clock_admin if stopped else r.play_clock
        return {"play_clock": int(length),
                "mode": "stopped" if stopped else "ready" if st.clock_mode == READY
                else "running",
                "ready_delay": float(r.ready_delay), "min_used": max(3.0, float(line_up)),
                "used": float(min(used, length)), "seconds": float(st.clock)}

    def snap(self) -> Play:
        """Resolve the next snap and return its Play (timeouts and the ends of periods before it
        go into the log too)."""
        st = self.state
        if st.phase == END:
            raise RuntimeError("the game is over")
        if self.snaps >= MAX_SNAPS:
            raise RuntimeError(f"{self.setup.key}: {MAX_SNAPS} snaps and still going")
        u = self._uniforms()
        self._last = None
        self.trace = None
        self.last_used = None
        self._delay = False
        self._spiking = False
        self._clock_ran = False
        while st.phase != END:
            if st.phase in (SCRIMMAGE, KICKOFF) and not st.ot and st.clock <= 0 \
                    and not st.untimed:
                rules.end_period(self)
                continue
            if st.phase == SCRIMMAGE and not st.ot:
                calm = self._calm()
                if not calm or self.pending:
                    self._timeouts()
                if self._runoff(u, calm):
                    rules.end_period(self)
                    continue
            if st.phase == KICKOFF:
                self._kickoff(u)
            elif st.phase == TRY:
                self._try(u)
            else:
                self._scrimmage(u)
            break
        self.snaps += 1
        self._u = None
        self._delay = False
        self.pending.clear()
        if st.phase in (SCRIMMAGE, KICKOFF) and not st.ot and st.clock <= 0 and not st.untimed:
            rules.end_period(self)
        return self._last if self._last is not None else self.log[-1]

    # --- Commands ---------------------------------------------------------------------------------

    def _check(self, command: Mapping[str, Any]) -> dict[str, Any]:
        fb = self.fb
        if not isinstance(command, Mapping) or command.get("type") not in COMMANDS:
            raise ValueError(f"a command needs a type, one of {COMMANDS}: {command!r}")
        kind = command["type"]
        if self.state.phase == END:
            raise ValueError("the game is over")
        if kind == "offense":
            play, formation = command.get("play"), command.get("formation")
            if play not in fb.play:
                raise ValueError(f"unknown play {play!r}")
            if formation is not None:
                if formation not in fb.formation:
                    raise ValueError(f"unknown formation {formation!r}")
                if not fb.play[play].fits(fb.formation[formation]) and play != "spike":
                    raise ValueError(f"{play} can't be run from {formation}")
            return {"type": kind, "play": play, "formation": formation}
        if kind == "defense":
            out: dict[str, Any] = {"type": kind}
            for field, table in (("front", fb.front), ("coverage", fb.coverage),
                                 ("blitz", fb.blitz)):
                value = command.get(field)
                if value is not None and value not in table:
                    raise ValueError(f"unknown {field} {value!r}")
                out[field] = value
            if all(out[f] is None for f in ("front", "coverage", "blitz")):
                raise ValueError("a defensive call needs a front, a coverage or a blitz")
            return out
        if kind == "gameplan":
            team = command.get("team")
            if team not in SIDES:
                raise ValueError(f"a game plan is home's or away's, not {team!r}")
            unknown = sorted(set(command) - {"type", "team", *PLAN_SLIDERS})
            if unknown:
                raise ValueError(f"unknown game-plan sliders {unknown}")
            plan: dict[str, Any] = {"type": kind, "team": team}
            for name in PLAN_SLIDERS:
                if name in command:
                    value = command[name]
                    if value is not None and (isinstance(value, bool) or not isinstance(
                            value, int) or not 0 <= value <= 100):
                        raise ValueError(f"{name} is 0-100 (or null: the playbook's), "
                                         f"not {value!r}")
                    plan[name] = value
            return plan
        if kind == "timeout":
            team = command.get("team")
            if team not in SIDES:
                raise ValueError(f"a timeout is called by home or away, not {team!r}")
            if self.state.timeouts[SIDES.index(team)] <= 0:
                raise ValueError(f"{team} has no timeouts left")
            out = {"type": kind, "team": team}
            if command.get("used") is not None:
                out["used"] = _seconds(command["used"])
            return out
        if kind == "clock":
            delay = command.get("delay", False)
            if not isinstance(delay, bool):
                raise ValueError(f"delay is true or false, not {delay!r}")
            return {"type": kind, "used": _seconds(command.get("used")), "delay": delay}
        choices = {"fourth": ("go", "punt", "fg"), "try": ("kick", "two"),
                   "kickoff": ("deep", "onside")}[kind]
        choice = command.get("choice")
        if choice not in choices:
            raise ValueError(f"a {kind} choice is one of {choices}, not {choice!r}")
        return {"type": kind, "choice": choice}

    def plan_of(self, side: int) -> dict[str, int]:
        """``side``'s game plan as it stands: every slider's value."""
        return {k: int(getattr(self.plans[side], k)) for k in PLAN_SLIDERS}

    def _gameplan(self, cmd: Mapping[str, Any]) -> None:
        """A new game plan for one side: the sliders given (null: the playbook's own)."""
        side = SIDES.index(cmd["team"])
        team = self.setup.home if side == 0 else self.setup.away
        defaults = resolve_plan(self.fb, replace(team, plan=GamePlan()))
        changes = {k: (getattr(defaults, k) if v is None else v)
                   for k, v in cmd.items() if k in PLAN_SLIDERS}
        plan = replace(self.plans[side], **changes)
        self.plans = (plan, self.plans[1]) if side == 0 else (self.plans[0], plan)
        self.callers[side].set_plan(self.fb, plan)

    def _take(self, kind: str) -> dict[str, Any] | None:
        """The latest pending command of ``kind`` for this snap, if any (used up: a command
        applies once)."""
        if not self.pending:
            return None
        for i in range(len(self.pending) - 1, -1, -1):
            if self.pending[i]["type"] == kind:
                return self.pending.pop(i)
        return None

    def _uniforms(self) -> list[float]:
        if self._u is None:
            r = self.calls.random
            # written out: this runs every snap (CALL_DRAWS of them, in order)
            self._u = [r(), r(), r(), r(), r(), r(), r(), r(), r(), r(), r(), r(), r(), r(), r(),
                       r(), r(), r(), r()]
        return self._u

    def _calm(self) -> bool:
        """Whether the half is too far from its end for the clock's own decisions to apply."""
        st = self.state
        if st.ot:
            return False
        q = self.fb.rules.quarters
        half_end = q // 2 if st.period <= q // 2 else q
        return bool((half_end - st.period) * self.fb.rules.quarter_seconds + st.clock
                    > self.calm_above)

    # --- The log ----------------------------------------------------------------------------------

    def _entry(self, kind: str, side: int, yardline: int, clock: float | None) -> Play:
        st = self.state
        p = Play(len(self.log) + 1, kind, st.period, None if st.ot else clock, side, yardline,
                 spot_text(yardline, self.abbr[side], self.abbr[1 - side]))
        self.log.append(p)
        return p

    def _close(self, p: Play) -> None:
        """The score after the play."""
        p.home, p.away = self.state.score

    def log_event(self, kind: str, text: str) -> None:
        """A timeout or a period's end: the drive in progress, if any."""
        st = self.state
        p = self._entry(kind, st.offense, st.yardline, st.clock)
        d = rules.current_drive(self)
        p.drive = d.n if d is not None else None
        p.text = text
        self._close(p)

    # --- Between snaps ------------------------------------------------------------------------

    def _timeouts(self) -> None:
        """A timeout before the snap: a user's, else an AI's that wants one (it saves the play
        clock's runoff)."""
        st = self.state
        cmd = self._take("timeout")
        if cmd is not None:
            side = SIDES.index(cmd["team"])
            if st.timeouts[side] > 0:
                if "used" in cmd and st.clock_mode != ON_SNAP and not st.untimed:
                    run = cmd["used"] - (self.fb.rules.ready_delay if st.clock_mode == READY
                                         else 0.0)
                    run = min(max(0.0, run), max(0.0, st.clock - 1.0))  # it's called in time
                    if rules.run_clock(self, run, st.offense, between=True):
                        return
                    if st.clock_mode == ON_SNAP:  # the two-minute warning stopped it first
                        return
                self._timeout(side)
            return
        fb = self.fb
        run = kick_setup(fb, st)
        if run is not None:  # playing for a last kick: let it run down, then stop it
            if rules.run_clock(self, run, st.offense, between=True) or st.clock_mode == ON_SNAP:
                return  # (the two-minute timeout stopped it first)
            self._timeout(st.offense)
        else:
            for side in (st.offense, 1 - st.offense):
                if wants_timeout(fb, st, side, st.timeouts[side]):
                    self._timeout(side)
                    break
        if ice(fb, st):
            self._timeout(1 - st.offense)

    def _timeout(self, side: int) -> None:
        st = self.state
        st.timeouts[side] -= 1
        st.clock_mode = ON_SNAP
        team = self.setup.home if side == 0 else self.setup.away
        self.log_event("timeout", f"Timeout {team.school}, clock {clock_text(st.clock)}")

    def _runoff(self, u: Sequence[float], calm: bool = False) -> bool:
        """The play clock runs before the snap (when the game clock is running, or from the
        ready-for-play). Returns whether the period ran out."""
        st = self.state
        cmd = self._take("clock")
        if cmd is not None:
            self._delay = cmd["delay"]
        if st.clock_mode == ON_SNAP or st.untimed:
            st.clock_mode = ON_SNAP
            return False
        self._clock_ran = True
        side = st.offense
        mode = CLOCK_NORMAL if calm else clock_mode(st, side, self.fb)
        used = play_clock_used(self.fb, self.plans[side], mode, u[U_TEMPO])
        if not calm:  # the end of a half: a spike, a hurried snap, a last kick (decided first)
            self._spiking = spike(self.fb, st)
            used = snap_used(self.fb, st, mode, used, self._spiking)
        if cmd is not None:
            plan = self.play_clock_plan()
            assert plan is not None
            top = float(self.fb.rules.play_clock)
            used = top if cmd["delay"] else min(top, max(plan["min_used"], cmd["used"]))
        self.last_used = used
        if st.clock_mode == READY:
            used = max(0.0, used - self.fb.rules.ready_delay)
        st.clock_mode = ON_SNAP
        return rules.run_clock(self, used, side, between=True)

    # --- Calls --------------------------------------------------------------------------------

    def _special(self, fg_p: float, spiking: bool | None = None) -> str | None:
        """The clock's own calls: kneel, spike, a last-second kick or Hail Mary. ``spiking`` is
        the spike decided before the play clock ran (None: decide it now, before it runs)."""
        fb, st = self.fb, self.state
        if kneel(fb, st):
            return "kneel"
        if spike(fb, st) if spiking is None else spiking:
            return "spike"
        return end_of_half(fb, st, fg_p)

    def _short(self) -> bool:
        st = self.state
        return st.yardline >= 96 or (st.phase == SCRIMMAGE and st.down >= 3 and st.distance <= 2)

    def _formation(self, play: PlayDef, u: float) -> Formation:
        book = self.callers[self.state.offense].obook
        if play.index in book.play_formations:
            return formation_for(book, play, u)
        fits = [f for f, _ in book.formations if play.fits(f)] or \
            [f for f in self.fb.formations if play.fits(f)] or [book.formations[0][0]]
        return fits[0]

    def _offense_call(self, u: Sequence[float], special: str | None, dd: int, zone: int,
                      mode: int) -> tuple[PlayDef, Formation]:
        fb, st = self.fb, self.state
        side = st.offense
        play, formation = offense_call(fb, self.callers[side], self.callers[1 - side], dd, zone,
                                       mode, u)
        if special in _SPECIAL_PLAY:
            play = fb.play[_SPECIAL_PLAY[special]]
            formation = self._formation(play, u[U_FORMATION])
        cmd = self._take("offense")
        if cmd is not None:
            play = fb.play[cmd["play"]]
            formation = fb.formation[cmd["formation"]] if cmd["formation"] else \
                self._formation(play, u[U_FORMATION])
        return play, formation

    def _defense_call(self, u: Sequence[float], formation: Formation, dd: int,
                      mode: int) -> DefCall:
        fb, st = self.fb, self.state
        call = defense_call(fb, self.callers[1 - st.offense], formation.personnel, self._short(),
                            dd, mode, u)
        cmd = self._take("defense")
        if cmd is not None:
            call = def_call(fb.front[cmd["front"]] if cmd["front"] else call.front,
                            fb.coverage[cmd["coverage"]] if cmd["coverage"] else call.coverage,
                            fb.blitz[cmd["blitz"]] if cmd["blitz"] else call.blitz)
        return call

    def _prepare(self, play: PlayDef, formation: Formation, call: DefCall, mode: int,
                 u: Sequence[float]) -> Snap:
        st = self.state
        side = st.offense
        off, dfn = self.rosters[side], self.rosters[1 - side]
        off.rotate(True)
        dfn.rotate(False)
        s = self.ctx
        s.off_men = off.offense(formation, self._resting(side))
        s.def_men = dfn.defense(call.front, self._resting(1 - side))
        s.offense, s.defense = side, 1 - side
        s.play, s.formation, s.call = play, formation, call
        s.yardline = st.yardline
        s.room = 100 - st.yardline
        s.down, s.distance = st.down, st.distance
        s.hurry = mode
        s.loud = self.loud and side == 1
        if self.loud:
            h = self.fb.tuning.home
            s.home = h.travel if side == 0 else -h.travel - (h.third_down if st.down >= 3 else 0.0)
        else:
            s.home = 0.0
        press = self.plans[1 - side].press
        assert press is not None
        s.press = u[U_PRESS] * 100.0 < press
        s.ypc = (self.run_yards[side] + 4.3 * 5) / (self.carries[side] + 5)
        return s

    def _resting(self, side: int) -> bool:
        """Garbage time: ``side`` leads by enough, late enough, to rest its starters."""
        st = self.state
        if st.ot or st.period < 3:
            return False
        g = self.fb.tuning.garbage
        lead = st.score[side] - st.score[1 - side]
        return bool(lead >= (g.third if st.period == 3 else g.fourth))

    def _resolve(self, s: Snap) -> Result:
        play = s.play
        assert play is not None
        if play.kind == "kneel":
            res = Result("kneel")
            res.carrier = s.off_men[QB]
            res.yards = -1 if s.yardline > 1 else 0
            res.duration = self.fb.tuning.pass_.kneel_seconds
            return res
        if play.kind == "spike":
            res = Result("spike")
            res.passer = s.off_men[QB]
            res.duration = self.fb.tuning.pass_.spike_seconds
            return res
        if play.kind == "rpo":
            return resolve_rpo(self, s)
        if play.kind == "run":
            return resolve_run(self, s)
        return resolve_pass(self, s)

    # --- A down ------------------------------------------------------------------------------

    def _scrimmage(self, u: Sequence[float]) -> None:
        fb, st = self.fb, self.state
        side = st.offense
        calm = self._calm()
        fg_p = 0.0
        if st.down == 4 or not calm:
            kicker = self.rosters[side].specialist("K")
            fg_p = fg_make(fb, kicker.leg, kicker.aim, 100 - st.yardline)
        dd, zone = dd_bucket(st.down, st.distance), field_zone(st.yardline)
        mode = CLOCK_NORMAL if calm else clock_mode(st, side, fb)
        special = None if calm else self._special(fg_p, self._spiking)
        choice = "go"
        if special == "fg":
            choice = "fg"
        elif st.down == 4 and special is None:
            choice = fourth_down(fb, st, self.plans[side], fg_p, u[U_CHOICE])
        cmd = self._take("fourth")
        if cmd is not None and st.down == 4:
            choice = "go" if cmd["choice"] == "punt" and st.ot else cmd["choice"]
        if choice == "punt":
            self._punt()
            return
        if choice == "fg":
            self._field_goal()
            return
        play, formation = self._offense_call(u, special, dd, zone, mode)
        call = self._defense_call(u, formation, dd, mode)
        s = self._prepare(play, formation, call, mode, u)
        self._down(s, dd)

    def _down(self, s: Snap, dd: int) -> None:
        fb, st = self.fb, self.state
        rng = self.rng
        side, dside = s.offense, s.defense
        play, call = s.play, s.call
        assert play is not None and call is not None and s.formation is not None
        drive = rules.drive_for_snap(self)
        drive.plays += 1
        tally = self.tallies[side]
        if st.yardline >= 80 and not drive.red_zone:
            drive.red_zone = True
            tally.rz_att += 1
        clock = st.clock
        st.untimed = False  # an untimed down owed is this one
        names = (s.formation.name, play.name, call.front.name, call.coverage.name,
                 call.blitz.name)
        foul = pen.pre_snap(fb, rng, s.loud, s.off_men, s.def_men)
        if self._delay:  # the user let the play clock run out
            foul = pen.Foul(next(x for x in fb.penalties if x.key == "delay-of-game"), True,
                           s.off_men[QB])
        if foul is not None:
            p = self._entry("penalty", side, st.yardline, clock)
            p.drive = drive.n
            p.down, p.distance = st.down, st.distance
            p.call = names
            if self.tracing:
                self.trace = Trace("presnap", side, st.yardline, self.rosters, s, foul=foul)
            self._penalty(p, foul, s)
            if foul.against_offense and self._clock_ran:
                self._foul_runoff(side)
            return
        res = self._resolve(s)
        if self.tracing:
            self.trace = Trace("down", side, st.yardline, self.rosters, s, res)
        observe(fb, self.callers[side], self.callers[dside], play, call, dd)
        p = self._entry(res.kind, side, st.yardline, clock)
        p.drive = drive.n
        p.down, p.distance = st.down, st.distance
        p.call = names
        thrown = res.kind == "pass"
        live = pen.live(fb, rng, thrown, s.off_men, s.def_men)
        if res.grounding and live is None:
            live = pen.Foul(_GROUNDING, True, s.off_men[QB])
        if live is not None:
            spot = res.air if thrown else 0
            if live.penalty is _GROUNDING:
                pen.enforce(live, st.yardline, st.down, st.distance)
                live.new_yardline = max(1, st.yardline - 7)
                live.yards = live.new_yardline - st.yardline
                live.new_distance = st.yardline + st.distance - live.new_yardline
                accepted = True
            else:
                pen.enforce(live, st.yardline, st.down, st.distance, spot)
                accepted = pen.accept(fb, live, self._result_ep(s, res))
            if accepted and live.penalty is not _GROUNDING:
                if self.trace is not None:
                    self.trace.foul = live
                ran_out = rules.run_clock(self, res.duration, side, between=False)
                p.kind = "penalty"
                p.text = self._play_text(s, res) + " " + self._foul_text(live, s, wiped=True)
                self._apply_foul(p, live, s)
                if ran_out and not live.against_offense:
                    st.untimed = True  # a half can't end on a defensive foul
                self._injury(p, s, res)
                return
            if not accepted:
                live.declined = True
        self._settle(p, s, res, drive, live if live is not None and live.declined else None,
                     live if live is not None and live.penalty is _GROUNDING else None)
        self._injury(p, s, res)

    def _foul_runoff(self, side: int) -> None:
        """The runoff (rules.yaml ``runoff``): an offensive foul before the snap stopped a
        running clock late in a half, so ``runoff`` seconds come off it (the half can end on it)
        and it starts again on the ready-for-play."""
        st = self.state
        r = self.fb.rules
        if not r.runoff or st.ot or st.untimed:
            return
        if st.half_seconds_left(r.quarters, r.quarter_seconds) > r.runoff_inside:
            return
        rules.run_clock(self, float(min(r.runoff, st.clock)), side, between=True)
        st.clock_mode = READY
        if self._last is not None:
            self._last.text += f", {r.runoff}-second runoff"

    def _result_ep(self, s: Snap, res: Result) -> float:
        """The offense's expected points after the play as it happened (for penalty choices)."""
        fb = self.fb
        td = float(fb.coord.expected_points.touchdown)
        if res.td:
            return td
        if res.intercepted or (res.fumble and res.fumble_lost):
            if res.def_td:
                return -td
            spot = 20 if res.turnover_spot >= 100 else 100 - res.turnover_spot + res.ret
            return -pen.expected_points(fb, spot, 1, 10)
        if res.safety:
            return -3.0
        new = s.yardline + res.yards
        to_gain = s.yardline + s.distance
        if new >= to_gain:
            return pen.expected_points(fb, new, 1, min(10, 100 - new))
        return pen.expected_points(fb, new, s.down + 1, to_gain - new)

    def _penalty(self, p: Play, foul: pen.Foul, s: Snap) -> None:
        """A foul before the snap: enforced, and the down is played again."""
        st = self.state
        pen.enforce(foul, st.yardline, st.down, st.distance)
        p.text = self._foul_text(foul, s, wiped=False)
        self._apply_foul(p, foul, s)

    def _apply_foul(self, p: Play, foul: pen.Foul, s: Snap) -> None:
        st = self.state
        side = s.offense
        fouling = side if foul.against_offense else s.defense
        t = self.tallies[fouling]
        t.penalties += 1
        t.penalty_yds += abs(foul.yards)
        p.yards = foul.yards
        p.tags.append("penalty")
        p.ids = [foul.man.id]
        if foul.first_down and not foul.against_offense:
            self.tallies[side].fd_penalty += 1
            p.tags.append("first_down")
        d = self.drive
        if d is not None:
            d.end_yardline = foul.new_yardline
        st.clock_mode = ON_SNAP if rules.in_last_two(self) else READY
        if foul.turnover:
            rules.new_series(self, s.defense, 100 - foul.new_yardline, "DOWNS")
        else:
            st.yardline = foul.new_yardline
            st.down = foul.new_down
            st.distance = foul.new_distance
        if self.two_minute_due:
            self.two_minute_due = False
            st.clock_mode = ON_SNAP
            if st.clock > 0:
                self.log_event("timeout", self.fb.rules.two_minute_name)
        self._close(p)
        self._last = p

    # --- A play that stood -------------------------------------------------------------------

    def _settle(self, p: Play, s: Snap, res: Result, drive: Drive, declined: pen.Foul | None,
                grounding: pen.Foul | None) -> None:
        fb, st = self.fb, self.state
        side, dside = s.offense, s.defense
        yl, down, distance = s.yardline, s.down, s.distance
        to_gain = yl + distance
        tally = self.tallies[side]
        self._credit(res, side)
        if down == 3:
            tally.third_att += 1
        elif down == 4:
            tally.fourth_att += 1
            p.tags.append("fourth_down")
        rules.run_clock(self, res.duration, side, between=False)
        p.yards = res.yards
        p.ids = self._ids(res)
        new = yl + res.yards
        text = self._play_text(s, res)
        if declined is not None:
            text += " " + self._foul_text(declined, s, wiped=False)
        converted = False
        if res.kind in ("run", "scramble") and res.yards >= 15 or \
                res.complete and res.yards >= 20 or \
                res.intercepted and res.ret >= 30:
            p.tags.append("big")
        if res.kind == "sack":
            p.tags.append("sack")
        if res.intercepted:
            p.tags.append("turnover")
            drive.end_yardline = yl
            rules.close_drive(self, "INT")
            if st.ot:
                rules.ot_next(self)
            elif res.turnover_spot >= 100:
                rules.new_series(self, dside, fb.rules.punt_touchback, None)
            elif res.def_td:
                p.tags += ["td", "score"]
                rules.touchdown(self, dside, f"{res.interceptor.name if res.interceptor else ''} "
                                f"{res.ret} yd interception return", by_defense=True)
            else:
                rules.new_series(self, dside, 100 - res.turnover_spot + res.ret, None)
        elif res.fumble and res.fumble_lost:
            p.tags.append("turnover")
            drive.end_yardline = res.turnover_spot
            rules.close_drive(self, "FUMBLE")
            scoop = self.rng.random() < fb.tuning.tackle.scoop and not st.ot
            if st.ot:
                rules.ot_next(self)
            elif scoop:
                rec = res.recoverer
                if rec is not None:
                    rec.st[DEF_TD] += 1
                p.tags += ["td", "score"]
                rules.touchdown(self, dside, f"{rec.name if rec else ''} "
                                f"{res.turnover_spot} yd fumble return", by_defense=True)
            else:
                rules.new_series(self, dside, 100 - res.turnover_spot, None)
        elif res.td:
            converted = True
            drive.end_yardline = 100
            p.tags += ["td", "score"]
            if drive.red_zone:
                tally.rz_td += 1
            self._first_down(res, tally, p)
            rules.touchdown(self, side, self._td_text(res))
        elif res.safety:
            drive.end_yardline = 0
            p.tags += ["safety", "score"]
            rules.safety(self, side, f"Safety, {_name(res.tackler)} tackled {_name(res.carrier)} "
                                     "in the end zone")
        else:
            drive.end_yardline = new
            first = new >= to_gain
            if grounding is not None:
                first = False
                new = grounding.new_yardline
                drive.end_yardline = new
                text += " " + self._foul_text(grounding, s, wiped=False)
                t = self.tallies[side]
                t.penalties += 1
                t.penalty_yds += abs(grounding.yards)
                p.tags.append("penalty")
            if first:
                converted = True
                self._first_down(res, tally, p)
                rules.first_down(self, new)
                rules.after_play_clock(self, res, True)
            elif down >= 4 or (grounding is not None and down + 1 > 4):
                rules.new_series(self, dside, 100 - new, "DOWNS")
            else:
                st.yardline = new
                st.down = down + 1
                st.distance = to_gain - new
                rules.after_play_clock(self, res, False)
            if st.phase == SCRIMMAGE and st.offense == side and not res.oob:
                after = pen.after_play(fb, self.rng, s.off_men, s.def_men)
                if after is not None:
                    text += " " + self._after_foul(after, s)
        if converted:
            if down == 3:
                tally.third_conv += 1
            elif down == 4:
                tally.fourth_conv += 1
        if res.fumble and not res.fumble_lost and not res.td:
            text += f" {_name(res.carrier)} fumbled, recovered by {self.abbr[side]} " \
                    f"{_name(res.recoverer)}"
        p.text = text
        self._close(p)
        self._last = p

    def _first_down(self, res: Result, tally: Tally, p: Play) -> None:
        if res.kind in ("run", "scramble", "kneel"):
            tally.fd_rush += 1
        else:
            tally.fd_pass += 1
        p.tags.append("first_down")

    def _after_foul(self, foul: pen.Foul, s: Snap) -> str:
        """A dead-ball foul after the play: enforced from where the play ended."""
        st = self.state
        pen.enforce(foul, st.yardline, st.down, st.distance)
        fouling = s.offense if foul.against_offense else s.defense
        t = self.tallies[fouling]
        t.penalties += 1
        t.penalty_yds += abs(foul.yards)
        st.yardline = foul.new_yardline
        st.down, st.distance = foul.new_down, foul.new_distance
        if foul.first_down and not foul.against_offense:
            self.tallies[s.offense].fd_penalty += 1
        if foul.turnover:
            rules.new_series(self, s.defense, 100 - foul.new_yardline, "DOWNS")
        st.clock_mode = ON_SNAP if rules.in_last_two(self) else READY
        d = self.drive
        if d is not None and not d.result:
            d.end_yardline = foul.new_yardline
        return self._foul_text(foul, s, wiped=False)

    def _credit(self, res: Result, side: int) -> None:
        """The play's statistics, NCAA style (a sack is a rush for the quarterback)."""
        kind = res.kind
        y = res.yards
        if kind in ("run", "scramble", "kneel"):
            assert res.carrier is not None
            c = res.carrier.st
            c[RUSH_CAR] += 1
            c[RUSH_YDS] += y
            if y > c[RUSH_LONG]:
                c[RUSH_LONG] = y
            if res.td:
                c[RUSH_TD] += 1
            if kind == "run":
                self.carries[side] += 1
                self.run_yards[side] += y
        elif kind == "sack":
            assert res.carrier is not None and res.sacker is not None
            q = res.carrier.st
            q[RUSH_CAR] += 1
            q[RUSH_YDS] += y
            q[PASS_SACKED] += 1
            q[PASS_SACK_YDS] -= y
            sk = res.sacker.st
            sk[SACKS] += 1
            sk[TFL] += 1
        else:
            assert res.passer is not None
            q = res.passer.st
            q[PASS_ATT] += 1
            if res.target is not None:
                res.target.st[TGT] += 1
            if res.complete:
                assert res.carrier is not None
                q[PASS_COMP] += 1
                q[PASS_YDS] += y
                if y > q[PASS_LONG]:
                    q[PASS_LONG] = y
                r = res.carrier.st
                r[REC] += 1
                r[REC_YDS] += y
                if y > r[REC_LONG]:
                    r[REC_LONG] = y
                if res.td:
                    q[PASS_TD] += 1
                    r[REC_TD] += 1
            elif res.intercepted:
                assert res.interceptor is not None
                q[PASS_INT] += 1
                i = res.interceptor.st
                i[INTS] += 1
                i[PD] += 1
                if res.def_td:
                    i[DEF_TD] += 1
            if res.pbu is not None:
                res.pbu.st[PD] += 1
        if res.tackler is not None:
            if res.assist is not None:
                res.tackler.st[TKL_AST] += 1
                res.assist.st[TKL_AST] += 1
            else:
                res.tackler.st[TKL_SOLO] += 1
            if res.tfl and kind == "run":
                res.tackler.st[TFL] += 1
        if res.fumble and res.carrier is not None:
            res.carrier.st[FUMBLES] += 1
            if res.forcer is not None:
                res.forcer.st[FF] += 1
            if res.fumble_lost:
                res.carrier.st[FUM_LOST] += 1
                if res.recoverer is not None:
                    res.recoverer.st[FR] += 1

    def _injury(self, p: Play, s: Snap, res: Result) -> None:
        fb, st = self.fb, self.state
        if not hurt(fb, self.rng):
            return
        exposed: list[tuple[Man, str]] = []
        for m, role in ((res.carrier, "carrier"), (res.tackler, "tackler"),
                        (res.assist, "tackler"), (res.target, "target"),
                        (res.sacker or res.rusher, "rusher")):
            if m is not None:
                exposed.append((m, role))
        exposed += [(m, "blocker") for m in s.off_men[1:6]]
        exposed += [(m, "other") for m in s.def_men]
        exposed = [(m, role) for m, role in exposed if not m.out]
        if not exposed:
            return
        man, kind, weeks = injure(fb, self.rng, exposed)
        self.rosters[man.side].remove(man)
        self.injuries.append(Injury(man, man.side, st.period, None if st.ot else p.clock, kind,
                                    weeks))
        p.tags.append("injury")
        p.text += f" ({man.name} was injured)"

    # --- Kicks ---------------------------------------------------------------------------------

    def _kick_clock(self, seconds: float, side: int) -> None:
        st = self.state
        rules.run_clock(self, seconds, side, between=False)
        st.clock_mode = ON_SNAP
        if self.two_minute_due:
            self.two_minute_due = False
            if st.clock > 0:
                self.log_event("timeout", self.fb.rules.two_minute_name)

    def _return_stats(self, k: Kick, kickoff_return: bool) -> None:
        r = k.returner
        if r is None or (k.fair_catch or k.touchback or k.downed or k.muff):
            return
        s = r.st
        if kickoff_return:
            s[KR] += 1
            s[KR_YDS] += k.ret
        else:
            s[PR] += 1
            s[PR_YDS] += k.ret
        if k.ret > s[RET_LONG]:
            s[RET_LONG] = k.ret
        if k.td:
            s[RET_TD] += 1
        if k.tackler is not None:
            k.tackler.st[TKL_SOLO] += 1
        if k.fumble:
            s[FUMBLES] += 1
            if k.recovered:
                s[FUM_LOST] += 1
        if k.foul is not None:
            t = self.tallies[r.side]
            t.penalties += 1
            t.penalty_yds += abs(k.foul.yards)

    def _kickoff(self, u: Sequence[float]) -> None:
        fb, st = self.fb, self.state
        side = st.offense
        recv = 1 - side
        spot = fb.rules.safety_free_kick if st.free_kick else fb.rules.kickoff_spot
        kick_onside, surprise = (False, False) if st.free_kick else onside(fb, st, u[U_CHOICE])
        cmd = self._take("kickoff")
        if cmd is not None and not st.free_kick:
            kick_onside = cmd["choice"] == "onside"
            surprise = kick_onside and surprise
        aim: bool | None = None
        if fb.special.kickoff.style == "dynamic" and not st.free_kick and not kick_onside:
            aim = kick_aim(fb, st, u[U_CHOICE],
                           return_edge(self.rosters[side], self.rosters[recv]))
        k = kickoff(self, self.rosters[side], self.rosters[recv], spot, kick_onside, surprise,
                    aim)
        if self.tracing:
            self.trace = Trace("onside" if kick_onside else "kickoff", side, spot, self.rosters,
                               kick=k)
        p = self._entry("onside" if kick_onside else "kickoff", side, spot, st.clock)
        own, other = self.abbr[recv], self.abbr[side]
        kicker = k.kicker.name
        p.ids = [k.kicker.id]
        st.free_kick = False
        if kick_onside:
            if k.recovered:
                p.text = (f"{kicker} onside kick recovered by {self.abbr[side]} at the "
                          f"{spot_text(k.spot, self.abbr[side], other)}")
                p.tags.append("turnover")
            else:
                p.text = (f"{kicker} onside kick recovered by {own} at the "
                          f"{spot_text(k.spot, own, other)}")
            self._kick_clock(k.duration, recv)
            self._close(p)
            self._last = p
            if k.recovered:
                rules.new_series(self, side, k.spot, None)
            else:
                rules.new_series(self, recv, k.spot, None)
            return
        if k.touchback:
            p.text = f"{kicker} kickoff for {k.distance} yds for a touchback"
        elif k.short:
            p.text = (f"{kicker} kickoff for {k.distance} yds, short of the landing zone, ball "
                      f"on the {spot_text(k.spot, own, other)}")
        elif k.oob:
            p.text = f"{kicker} kickoff out of bounds, ball on the {spot_text(k.spot, own, other)}"
        elif k.fair_catch:
            p.text = (f"{kicker} kickoff for {k.distance} yds, fair catch by {_name(k.returner)} "
                      f"at the {spot_text(k.spot, own, other)}")
        else:
            assert k.returner is not None
            p.ids.append(k.returner.id)
            if k.tackler is not None:
                p.ids.append(k.tackler.id)
            if k.td:
                p.text = (f"{kicker} kickoff for {k.distance} yds, returned by {k.returner.name} "
                          f"for {k.ret} yds for a TD")
            else:
                p.text = (f"{kicker} kickoff for {k.distance} yds, returned by {k.returner.name} "
                          f"for {yds(k.ret)} to the {spot_text(k.spot, own, other)} "
                          f"({_name(k.tackler)})")
            if k.ret >= 30:
                p.tags.append("big")
            if k.foul is not None:
                p.text += " " + self._kick_foul_text(k.foul, recv)
                p.tags.append("penalty")
            if k.fumble:
                p.text += f" {k.returner.name} fumbled, recovered by " \
                          f"{self.abbr[side] if k.recovered else own}"
                if k.recovered:
                    p.tags.append("turnover")
        self._return_stats(k, True)
        self._kick_clock(k.duration, recv)
        self._last = p
        if k.td:
            assert k.returner is not None
            p.tags += ["td", "score"]
            rules.touchdown(self, recv, f"{k.returner.name} {k.ret} yd kickoff return",
                            by_defense=True)
        elif k.fumble and k.recovered:
            rules.new_series(self, side, 100 - k.spot, None)
        else:
            rules.new_series(self, recv, k.spot, None)
        self._close(p)

    def _punt(self) -> None:
        st = self.state
        side = st.offense
        recv = 1 - side
        drive = rules.drive_for_snap(self)
        drive.plays += 1
        yl = st.yardline
        k = punt(self, self.rosters[side], self.rosters[recv], yl)
        if self.tracing:
            self.trace = Trace("punt", side, yl, self.rosters, kick=k)
        p = self._entry("punt", side, yl, st.clock)
        p.drive = drive.n
        p.tags.append("punt")
        p.ids = [k.kicker.id]
        own, other = self.abbr[recv], self.abbr[side]
        punter = k.kicker.name
        ks = k.kicker.st
        if k.blocked:
            p.tags.append("blocked")
            p.text = f"{punter} punt blocked"
            ks[PUNTS] += 1
            self._kick_clock(k.duration, side)
            rules.close_drive(self, "BLOCKED_KICK")
            self._last = p
            if k.td:
                p.tags += ["td", "score"]
                p.text += f", returned for a TD by {own}"
                rules.touchdown(self, recv, f"{own} blocked punt return", by_defense=True)
            elif k.recovered:
                p.text += f", recovered by {self.abbr[side]}"
                rules.new_series(self, recv, k.spot, None)
            else:
                p.text += f", recovered by {own} at the {spot_text(k.spot, own, other)}"
                rules.new_series(self, recv, k.spot, None)
            self._close(p)
            return
        ks[PUNTS] += 1
        ks[PUNT_YDS] += k.distance
        if k.distance > ks[PUNT_LONG]:
            ks[PUNT_LONG] = k.distance
        if k.touchback:
            ks[PUNT_TB] += 1
            p.text = f"{punter} punt for {k.distance} yds for a touchback"
        elif k.spot <= 20 and not k.td:
            ks[PUNT_IN20] += 1
        p.yards = k.distance
        if k.fair_catch:
            p.text = (f"{punter} punt for {k.distance} yds, fair catch by {_name(k.returner)} at "
                      f"the {spot_text(k.spot, own, other)}")
        elif k.downed:
            p.text = f"{punter} punt for {k.distance} yds, downed at the " \
                     f"{spot_text(k.spot, own, other)}"
        elif k.muff:
            p.text = (f"{punter} punt for {k.distance} yds, muffed by {_name(k.returner)}, "
                      f"recovered by {self.abbr[side] if k.recovered else own} at the "
                      f"{spot_text(k.spot, own, other)}")
            if k.recovered:
                p.tags.append("turnover")
        elif not k.touchback:
            assert k.returner is not None
            p.ids.append(k.returner.id)
            if k.td:
                p.text = (f"{punter} punt for {k.distance} yds, returned by {k.returner.name} "
                          f"for {k.ret} yds for a TD")
            else:
                p.text = (f"{punter} punt for {k.distance} yds, returned by {k.returner.name} "
                          f"for {yds(k.ret)} to the {spot_text(k.spot, own, other)} "
                          f"({_name(k.tackler)})")
            if k.ret >= 30:
                p.tags.append("big")
            if k.foul is not None:
                p.text += " " + self._kick_foul_text(k.foul, recv)
                p.tags.append("penalty")
            if k.fumble:
                p.text += f" {k.returner.name} fumbled, recovered by " \
                          f"{self.abbr[side] if k.recovered else own}"
                if k.recovered:
                    p.tags.append("turnover")
        self._return_stats(k, False)
        self._kick_clock(k.duration, side)
        rules.close_drive(self, "PUNT")
        self._last = p
        if k.td:
            assert k.returner is not None
            p.tags += ["td", "score"]
            rules.touchdown(self, recv, f"{k.returner.name} {k.ret} yd punt return",
                            by_defense=True)
        elif (k.muff or k.fumble) and k.recovered:
            rules.new_series(self, side, 100 - k.spot, None)
        else:
            rules.new_series(self, recv, k.spot, None)
        self._close(p)

    def _field_goal(self) -> None:
        st = self.state
        side = st.offense
        drive = rules.drive_for_snap(self)
        drive.plays += 1
        yl = st.yardline
        k = field_goal(self, self.rosters[side], yl)
        if self.tracing:
            self.trace = Trace("fg", side, yl, self.rosters, kick=k)
        p = self._entry("fg", side, yl, st.clock)
        p.drive = drive.n
        p.ids = [k.kicker.id]
        p.yards = k.distance
        p.tags.append("fg")
        ks = k.kicker.st
        ks[FGA] += 1
        self._kick_clock(k.duration, side)
        self._last = p
        kicker = k.kicker.name
        if k.made:
            ks[FGM] += 1
            ks[KICK_PTS] += self.fb.rules.points.fg
            if k.distance > ks[FG_LONG]:
                ks[FG_LONG] = k.distance
            p.text = f"{kicker} {k.distance} yd field goal is GOOD"
            p.tags.append("score")
            rules.field_goal_made(self, side, f"{kicker} {k.distance} yd field goal")
        elif k.blocked:
            p.text = f"{kicker} {k.distance} yd field goal is BLOCKED"
            p.tags += ["blocked", "missed"]
            rules.close_drive(self, "BLOCKED_KICK")
            if k.td and not st.ot:
                p.tags += ["td", "score"]
                rules.touchdown(self, 1 - side, f"{self.abbr[1 - side]} blocked field goal "
                                                "return", by_defense=True)
            else:
                rules.new_series(self, 1 - side, k.spot, None)
        else:
            p.text = f"{kicker} {k.distance} yd field goal is NO GOOD"
            p.tags.append("missed")
            rules.close_drive(self, "MISSED_FG")
            rules.new_series(self, 1 - side, k.spot, None)
        self._close(p)

    # --- Tries ---------------------------------------------------------------------------------

    def _try(self, u: Sequence[float]) -> None:
        fb, st = self.fb, self.state
        side = st.offense
        pts = fb.rules.points
        two = self.try_two_only or two_point(fb, st, self.plans[side], u[U_CHOICE])
        cmd = self._take("try")
        if cmd is not None and not self.try_two_only:
            two = cmd["choice"] == "two"
        d = self.drive
        drive_n = d.n if d is not None and d.team == side and d.result == "TD" else None
        score = self.pending_score
        if not two:
            if fb.rules.kick_try_spot is not None:
                st.yardline = fb.rules.kick_try_spot  # a kicked try is snapped from farther out
            k = extra_point(self, self.rosters[side])
            if self.tracing:
                self.trace = Trace("xp", side, st.yardline, self.rosters, kick=k)
            p = self._entry("xp", side, st.yardline, st.clock)
            p.drive = drive_n
            p.ids = [k.kicker.id]
            ks = k.kicker.st
            ks[XPA] += 1
            if k.made:
                ks[XPM] += 1
                ks[KICK_PTS] += pts.xp
                rules.score(self, side, pts.xp)
                p.text = f"{k.kicker.name} extra point is GOOD"
                p.tags.append("score")
                suffix = f"({k.kicker.name} kick)"
            else:
                word = "BLOCKED" if k.blocked else "NO GOOD"
                p.text = f"{k.kicker.name} extra point is {word}"
                p.tags.append("blocked" if k.blocked else "missed")
                suffix = f"({k.kicker.name} kick {'blocked' if k.blocked else 'failed'})"
            if d is not None and drive_n is not None and k.made:
                d.points += pts.xp
            self._finish_try(p, score, suffix, side)
            return
        # a 2-point play from the 3
        tally = self.tallies[side]
        tally.two_att += 1
        # a try is untimed: with two_point.untimed both sides call it as an ordinary down (no
        # hurry-up calls, no prevent defense); else by the game clock (college football's)
        mode = CLOCK_NORMAL if fb.coord.two_point.untimed else clock_mode(st, side, fb)
        play, formation = self._offense_call(u, None, 4, 3, mode)
        if play.kind in ("kneel", "spike"):
            play = fb.play["quick-hitch"]
            formation = self._formation(play, u[U_FORMATION])
        call = self._defense_call(u, formation, 4, mode)
        st.down, st.distance = 1, 100 - st.yardline
        s = self._prepare(play, formation, call, mode, u)
        res = self._resolve(s)
        if self.tracing:
            self.trace = Trace("down", side, st.yardline, self.rosters, s, res)
        p = self._entry("two_point", side, st.yardline, st.clock)
        p.drive = drive_n
        p.call = (formation.name, play.name, call.front.name, call.coverage.name,
                  call.blitz.name)
        p.tags.append("two_point")
        p.ids = self._ids(res)
        good = res.td
        how = "pass" if res.kind == "pass" else "run"
        if good:
            tally.two_made += 1
            rules.score(self, side, pts.two)
            p.tags.append("score")
            if res.kind == "pass":
                desc = f"{_name(res.passer)} pass to {_name(res.carrier)}"
            else:
                desc = f"{_name(res.carrier)} run"
            p.text = f"Two-point conversion: {desc} is GOOD"
            suffix = f"({desc} for two-point conversion)"
            if d is not None and drive_n is not None:
                d.points += pts.two
        elif (res.intercepted and res.def_td) and not self.ot_two:
            rules.score(self, 1 - side, pts.defensive_two)
            p.text = f"Two-point conversion: {_name(res.passer)} pass intercepted, returned by " \
                     f"{_name(res.interceptor)} for a defensive two-point conversion"
            p.tags.append("score")
            self.scoring.append(ScoringPlay(st.period, None if st.ot else st.clock, 1 - side,
                                            "DEF_2PT", p.text, st.score))
            suffix = f"(two-point {how} failed)"
        else:
            p.text = f"Two-point conversion: {self._play_text(s, res, short=True)} FAILED"
            suffix = f"(two-point {how} failed)"
        if self.ot_two and good:
            self.scoring.append(ScoringPlay(st.period, None, side, "TWO_PT",
                                            f"{desc} two-point play", st.score))
        self._finish_try(p, score, suffix, side)

    def _finish_try(self, p: Play, score: ScoringPlay | None, suffix: str, side: int) -> None:
        st = self.state
        if score is not None:
            score.text = f"{score.text} {suffix}"
            score.home, score.away = st.score
        self._close(p)
        self._last = p
        rules.after_try(self, side)

    # --- Text ------------------------------------------------------------------------------------

    def _spot(self, side: int, yardline: int) -> str:
        return spot_text(yardline, self.abbr[side], self.abbr[1 - side])

    def _play_text(self, s: Snap, res: Result, short: bool = False) -> str:
        side = s.offense
        new = s.yardline + res.yards
        to = f" to the {self._spot(side, new)}"
        tk = f" ({_name(res.tackler)}{'; ' + res.assist.name if res.assist else ''})" \
            if res.tackler is not None and not short else ""
        kind = res.kind
        if kind in ("run", "scramble", "kneel"):
            who = _name(res.carrier)
            if res.td:
                return f"{who} run for {yds(res.yards)} for a TD"
            if res.safety:
                return f"{who} run for a loss of {yds(res.yards)}, tackled in the end zone " \
                       "for a safety"
            gain = (f"for {yds(res.yards)}" if res.yards > 0 else
                    "for no gain" if res.yards == 0 else f"for a loss of {yds(res.yards)}")
            text = f"{who} run {gain}{to}{tk}"
        elif kind == "sack":
            text = f"{_name(res.carrier)} sacked by {_name(res.sacker)} for a loss of " \
                   f"{yds(res.yards)}" + (" in the end zone for a safety" if res.safety else to)
        elif kind == "spike":
            return f"{_name(res.passer)} spiked the ball to stop the clock"
        elif res.intercepted:
            who = _name(res.interceptor)
            if res.turnover_spot >= 100:
                return f"{_name(res.passer)} pass intercepted by {who} in the end zone, " \
                       "touchback"
            catch = self._spot(1 - side, 100 - res.turnover_spot)
            if res.def_td:
                return f"{_name(res.passer)} pass intercepted by {who} at the {catch}, " \
                       f"returned {yds(res.ret)} for a TD"
            end = self._spot(1 - side, 100 - res.turnover_spot + res.ret)
            return f"{_name(res.passer)} pass intercepted by {who} at the {catch}, returned " \
                   f"{yds(res.ret)} to the {end}"
        elif res.complete:
            if res.td:
                return f"{_name(res.passer)} pass complete to {_name(res.carrier)} for " \
                       f"{yds(res.yards)} for a TD"
            gain = f"for {yds(res.yards)}" if res.yards > 0 else \
                "for no gain" if res.yards == 0 else f"for a loss of {yds(res.yards)}"
            text = f"{_name(res.passer)} pass complete to {_name(res.carrier)} {gain}{to}{tk}"
        elif res.throwaway:
            text = f"{_name(res.passer)} pass incomplete, thrown away"
        else:
            text = f"{_name(res.passer)} pass incomplete to {_name(res.target)}"
            if res.pbu is not None:
                text += f", broken up by {res.pbu.name}"
        if res.fumble and res.fumble_lost:
            spot = self._spot(1 - side, 100 - res.turnover_spot)
            text += f", fumbled, forced by {_name(res.forcer)}, recovered by " \
                    f"{self.abbr[1 - side]} {_name(res.recoverer)} at the {spot}"
        return text

    def _td_text(self, res: Result) -> str:
        if res.kind in ("run", "scramble"):
            return f"{_name(res.carrier)} {res.yards} yd run"
        return f"{_name(res.passer)} {res.yards} yd pass to {_name(res.carrier)}"

    def _foul_text(self, foul: pen.Foul, s: Snap, wiped: bool) -> str:
        side = s.offense if foul.against_offense else s.defense
        name = f"PENALTY {self.abbr[side]} {foul.penalty.name} ({foul.man.name})"
        if foul.declined:
            return f"{name} declined"
        text = f"{name} {abs(foul.yards)} yards to the {self._spot(s.offense, foul.new_yardline)}"
        if foul.first_down and not foul.against_offense:
            text += ", automatic first down"
        if foul.penalty.loss_of_down or foul.penalty is _GROUNDING:
            text += ", loss of down"
        if wiped:
            text = "(no play) " + text
        return text

    def _kick_foul_text(self, foul: pen.Foul, side: int) -> str:
        return f"PENALTY {self.abbr[side]} {foul.penalty.name} ({foul.man.name}) " \
               f"{abs(foul.yards)} yards"

    def _ids(self, res: Result) -> list[int]:
        out = []
        for m in (res.passer, res.carrier, res.target, res.sacker, res.interceptor,
                  res.tackler, res.assist, res.pbu, res.forcer, res.recoverer):
            if m is not None and m.id not in out:
                out.append(m.id)
        return out


def _name(m: Man | None) -> str:
    return m.name if m is not None else "TEAM"


def _offense_json(play: PlayDef, formation: Formation) -> dict[str, Any]:
    return {"play": play.key, "formation": formation.key, "play_name": play.name,
            "formation_name": formation.name,
            "tag": ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")[play.tag]}


def _defense_json(call: DefCall) -> dict[str, Any]:
    return {"front": call.front.key, "coverage": call.coverage.key, "blitz": call.blitz.key,
            "front_name": call.front.name, "coverage_name": call.coverage.name,
            "blitz_name": call.blitz.name}


def _seconds(value: Any) -> float:
    """A command's seconds of play clock: a number from 0 to 60."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 60:
        raise ValueError(f"used is seconds of the play clock (0-60), not {value!r}")
    return float(value)


# Intentional grounding isn't drawn at a rate: it comes from the quarterback throwing it away
# under pressure (resolve_pass.py), and is enforced as a loss of down from where he threw it.
_GROUNDING = Penalty(PenaltyDef(key="intentional-grounding", name="Intentional Grounding",
                                side="offense", when="live", plays="pass", rate=0.0, yards=5,
                                loss_of_down=True, who=("QB",)), -1, 1.0)
