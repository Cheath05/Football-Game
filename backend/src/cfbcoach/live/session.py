"""A live game (docs/LIVE.md): an engine ``Game`` stepped snap by snap as the viewer asks, with
the choreographer's pictures, the user's calls, the modes (full, highlights, scores), and the
messages of the game's WebSocket.

``LiveGame.handle(message)`` takes one client message and returns the server's messages for it;
``opening()`` is what a (re)connecting viewer gets first. Watching never changes a game: with no
user commands it ends exactly like the same game played instantly, and the commands the user does
give are logged ``(snap_no, command)`` and stored with the report, so watching it again replays
them.
"""

import threading
from collections.abc import Callable, Sequence
from typing import Any

from cfbcoach.engine.choreo import next_ball_x
from cfbcoach.engine.coordinator import (
    CLOCK_HURRY,
    clock_mode,
    dd_bucket,
    field_zone,
    top_defense,
    top_offense,
)
from cfbcoach.engine.game import Game
from cfbcoach.engine.inputs import GameSetup, TeamInput
from cfbcoach.engine.leagues import league_of_levels
from cfbcoach.engine.report import SIDES, Play, clock_text, spot_text
from cfbcoach.engine.state import END, KICKOFF, SCRIMMAGE, TRY
from cfbcoach.live import diagrams
from cfbcoach.live.kickoff import draw_snap

MODES = ("full", "highlights", "scores")
CALLERS = ("ai", "user")
# the commands that are the user's own call for a snap: that snap is always animated
CHOICES = frozenset({"offense", "defense", "fourth", "try", "kickoff"})
NO_HUDDLE_TEMPO = 80  # a game plan's tempo from which the offense skips the huddle
CRUNCH_SECONDS = 180  # crunch time: the last 3:00 of the 4th quarter (and overtime)...
ONE_SCORE = 8  # ...in a one-score game
BOTH_GET_IT = "Both teams get the ball"  # the NFL's overtime, until both have had it
PHASES = {KICKOFF: "kickoff", SCRIMMAGE: "down", TRY: "try", END: "end"}  # the state's phase
SCRIMMAGE_KINDS = ("run", "pass", "sack", "scramble", "penalty", "two_point", "kneel", "spike")

# Called when a game ends with its report (and commands); returns the stored game's id, if any.
OnEnd = Callable[[dict[str, Any]], int | None]


class LiveError(ValueError):
    """A client message the game can't take: the message says why."""


def _team_line(t: TeamInput) -> dict[str, Any]:
    return {"key": t.key, "school": t.school, "nickname": t.nickname, "abbr": t.abbr,
            "color_primary": t.color_primary, "color_secondary": t.color_secondary,
            "level": t.level, "offense": t.offense, "defense": t.defense}


def is_highlight(p: Play) -> bool:
    """docs/LIVE.md, "What's a highlight"."""
    tags = p.tags
    if any(t in tags for t in ("score", "turnover", "blocked", "safety", "big", "missed")):
        return True
    if p.kind == "fg" and p.yards >= 40:
        return True
    if p.kind == "sack" and (p.down or 0) >= 3:
        return True
    if p.kind == "two_point":
        return True
    return p.down == 4 and p.kind in ("run", "pass", "sack", "scramble")


def _offense_line(play: Any, formation: Any) -> dict[str, Any]:
    return {"play": play.key, "formation": formation.key, "play_name": play.name,
            "formation_name": formation.name,
            "tag": ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")[play.tag]}


def _defense_line(call: Any) -> dict[str, Any]:
    return {"front": call.front.key, "coverage": call.coverage.key, "blitz": call.blitz.key,
            "front_name": call.front.name, "coverage_name": call.coverage.name,
            "blitz_name": call.blitz.name}


class LiveGame:
    """One live game (see the module's docstring). ``user_side`` is "home", "away" or None
    (just watching); ``replay`` is a stored game's command log (no commands are taken then);
    ``on_end`` stores a career game when it ends."""

    def __init__(self, live_id: str, setup: GameSetup, *, user_side: str | None = None,
                 replay: Sequence[Sequence[Any]] | None = None, on_end: OnEnd | None = None,
                 mode: str = "full", callers: dict[str, str] | None = None) -> None:
        if user_side not in (None, *SIDES):
            raise LiveError(f"user_side is home, away or null, not {user_side!r}")
        self.live_id = live_id
        self.setup = setup
        self.game = Game(setup)
        self.game.tracing = True
        self.user_side = None if replay is not None else user_side
        self.replay = [(int(n), dict(cmd)) for n, cmd in replay] if replay is not None else None
        self._replay_i = 0
        self.on_end = on_end
        self.callers = dict(callers) if callers and self.user_side is not None else \
            {"offense": "ai", "defense": "ai"}
        if any(v not in CALLERS for v in self.callers.values()):
            raise LiveError(f"callers are ai or user, not {self.callers}")
        self._chosen = False  # the user made a call for the coming snap: it's always shown
        self.ask = {"fourth": True, "try": True}
        self.mode = mode
        self.lock = threading.Lock()
        self._logged = 0  # play-log entries sent
        self._drives: set[int] = set()  # drives sent
        self._ball_x: float | None = None
        self._timeout: str | None = None  # a timeout called for the coming snap
        self._end: dict[str, Any] | None = None
        self.game_id: int | None = None
        self.store_error: str | None = None
        self._shown = False
        self._formation: str | None = None  # the formation the last defense sheet was drawn against
        fb = self.game.fb
        self._menus = {side: self._menu(fb, team) for side, team in
                       (("home", setup.home), ("away", setup.away))}

    # --- What the viewer is sent ------------------------------------------------------------

    @property
    def ended(self) -> bool:
        return self._end is not None

    def opening(self) -> list[dict[str, Any]]:
        """``init`` (and the end, or the decision owed): what a viewer gets when it connects."""
        with self.lock:
            out = [self._init()]
            if self._end is not None:
                out.append(self._end)
            else:
                d = self._decision()
                if d is not None:
                    out.append(d)
            return out

    def _init(self) -> dict[str, Any]:
        roster: dict[str, dict[str, Any]] = {}
        for side, r in zip(SIDES, self.game.rosters, strict=True):
            for m in r.men:
                roster[str(m.id)] = {"name": m.name, "pos": m.pos, "jersey": m.jersey,
                                     "side": side}
        setup = self.setup
        league = setup.league or league_of_levels(setup.home.level, setup.away.level)
        return {"type": "init", "live_id": self.live_id, "key": setup.key, "league": league,
                "home": _team_line(self.setup.home), "away": _team_line(self.setup.away),
                "user_side": self.user_side, "callers": dict(self.callers),
                "ask": dict(self.ask), "mode": self.mode, "roster": roster,
                "state": self.state(),
                "gameplan": None if self.user_side is None else
                self.game.plan_of(SIDES.index(self.user_side))}

    def state(self) -> dict[str, Any]:
        g = self.game
        st = g.state
        side = st.offense
        timeouts = {"home": st.timeouts[0], "away": st.timeouts[1]}
        if self._timeout is not None:
            timeouts[self._timeout] -= 1
        down = st.down if st.phase == SCRIMMAGE else None
        plan = g.play_clock_plan() if not g.done else None
        return {"period": st.period, "clock": None if st.ot else clock_text(st.clock),
                "home": st.score[0], "away": st.score[1], "offense": SIDES[side],
                "down": down, "distance": st.distance if down is not None else None,
                "ball_on": spot_text(st.yardline, g.abbr[side], g.abbr[1 - side]),
                "yardline": st.yardline, "timeouts": timeouts, "snap": g.snaps,
                "seconds": None if st.ot else round(st.clock, 1),
                "phase": PHASES[st.phase], "overtime": self._overtime(),
                "play_clock": plan["play_clock"] if plan else None,
                "clock_mode": plan["mode"] if plan else None,
                "next_used": round(plan["used"], 1) if plan else None,
                "stop_at": self._stop_at()}

    def _stop_at(self) -> int | None:
        """Where a running clock stops before the next snap: the two-minute warning (or college
        football's timeout) still to come this half (engine/rules.py ``run_clock``)."""
        st, rules = self.game.state, self.game.fb.rules
        late = st.period in (rules.quarters // 2, rules.quarters) or st.period > rules.quarters
        if st.ot or not late or st.two_minute or st.clock <= rules.two_minute:
            return None
        return int(rules.two_minute)

    def _overtime(self) -> dict[str, Any] | None:
        """The NFL's overtime (None otherwise): the timeouts a team has in it, who has had the
        ball, and what that means now. College football's possessions are untimed periods of
        their own, which the period and the spot already tell."""
        st = self.game.state
        if not st.xt or st.phase == END:
            return None
        had, (home, away) = st.xt_had, st.score
        if home != away:
            behind = self.game.abbr[0 if home < away else 1]
            note = f"{behind} must score"
        else:
            note = "Next score wins" if all(had) else BOTH_GET_IT
        ot = self.game.fb.rules.overtime
        return {"had": {"home": had[0], "away": had[1]}, "note": note,
                "timeouts": ot.playoff_timeouts if self.setup.playoff else ot.timeouts}

    def tempo(self) -> str:
        """The coming snap's tempo: no huddle in a hurry or for a no-huddle game plan."""
        g = self.game
        st = g.state
        if st.phase != SCRIMMAGE:
            return "huddle"
        side = st.offense
        tempo = g.plans[side].tempo or 0
        if clock_mode(st, side, g.fb) == CLOCK_HURRY or tempo >= NO_HUDDLE_TEMPO:
            return "no_huddle"
        return "huddle"

    def need(self, decision: dict[str, Any]) -> list[str]:
        """What the user owes for the coming snap, by his callers and his "ask me"."""
        user = self.user_side
        kind = decision.get("kind")
        if user is None or kind in (None, "none"):
            return []
        mine = decision.get("team") == user
        calls_off = self.callers["offense"] == "user"
        calls_def = self.callers["defense"] == "user"
        if kind == "kickoff":
            return ["kickoff"] if mine and calls_off else []
        out = []
        if kind == "try" and mine and (calls_off or self.ask["try"]):
            out.append("try")
        if kind == "fourth" and mine and (calls_off or self.ask["fourth"]):
            out.append("fourth")
        if mine and calls_off:
            out.append("offense")
        if not mine and calls_def:
            out.append("defense")
        return out

    def _decision(self) -> dict[str, Any] | None:
        if self.game.done or self.user_side is None:
            return None
        d = self.game.next_decision()
        need = self.need(d)
        if not need:
            return None
        menus = self._menus[self.user_side]
        if "offense" in need and "offense" in d:
            d["offense"]["playbook"] = menus["playbook"]
            d["offense"]["intents"] = self._offense_intents()
        if "defense" in need and "defense" in d:
            d["defense"]["options"] = menus["options"]
            self._defense_pictures(d)
        d["play_clock"] = self.game.play_clock_plan()
        return {"type": "decision", **d, "need": need}

    def _situation(self) -> tuple[int, int, int]:
        """The coming snap's down-distance bucket, field zone and clock mode (as the
        coordinators read them for the sheet's suggestions)."""
        g = self.game
        st = g.state
        if st.phase == TRY:
            return 4, 3, clock_mode(st, st.offense, g.fb)
        return (dd_bucket(st.down, st.distance), field_zone(st.yardline),
                clock_mode(st, st.offense, g.fb))

    def _offense_intents(self) -> dict[str, Any]:
        """For each of the sheet's simple intents, the OC's likeliest call of that kind now."""
        g = self.game
        side = g.state.offense
        dd, zone, mode = self._situation()
        out: dict[str, Any] = {}
        for play, formation in top_offense(g.fb, g.callers[side], dd, zone, mode, n=1000):
            intent = diagrams.intent_of(play)
            if intent not in out:
                out[intent] = _offense_line(play, formation)
        return out

    def _defense_pictures(self, d: dict[str, Any]) -> None:
        """The DC's calls drawn against the formation coming out, and for each of the sheet's
        simple intents the DC's likeliest call of that kind."""
        g = self.game
        st = g.state
        fb = g.fb
        formation = fb.formation[d["offense"]["suggested"]["formation"]]
        dd, _, mode = self._situation()
        short = st.yardline >= 96 or (st.phase == SCRIMMAGE and st.down >= 3
                                      and st.distance <= 2)
        defense = d["defense"]
        for c in (defense["suggested"], *defense["top"]):
            c["picture"] = diagrams.picture_for(fb, c["front"], c["coverage"], c["blitz"],
                                                formation.key)
        intents: dict[str, Any] = {}
        for call in top_defense(fb, g.callers[1 - st.offense], formation.personnel, short, dd,
                                mode, n=1000):
            intent = diagrams.defense_intent(call)
            if intent not in intents:
                intents[intent] = {**_defense_line(call),
                                   "picture": diagrams.defense_picture(call, formation)}
        defense["intents"] = intents
        self._formation = formation.key

    def defense_picture(self, front: str, coverage: str, blitz: str) -> dict[str, Any]:
        """Any defensive call drawn against the coming formation (the sheet's own call)."""
        with self.lock:
            fb = self.game.fb
            if front not in fb.front or coverage not in fb.coverage or blitz not in fb.blitz:
                raise LiveError("unknown front, coverage or blitz")
            formation = self._formation or fb.formations[0].key
            return diagrams.picture_for(fb, front, coverage, blitz, formation)

    @staticmethod
    def _menu(fb: Any, team: TeamInput) -> dict[str, Any]:
        """The team's whole playbook (every play from every formation it's run from) and its
        defense's fronts, coverages and blitzes."""
        tags = ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")
        book = fb.offense_books[team.offense]
        playbook = []
        for play, _ in book.plays:
            formations = book.play_formations.get(play.index, ((), ()))[0]
            for f in formations:
                playbook.append({"key": play.key, "name": play.name, "formation": f.key,
                                 "formation_name": f.name, "tags": [tags[play.tag]]})
        dbook = fb.defense_books[team.defense]
        fronts: dict[str, str] = {}
        for group, _ in dbook.fronts.values():
            for f in group:
                fronts.setdefault(f.key, f.name)
        options = {
            "fronts": [{"key": k, "name": n} for k, n in fronts.items()],
            "coverages": [{"key": c.key, "name": c.name} for c, _ in dbook.coverages],
            "blitzes": [{"key": b.key, "name": b.name} for b, _ in dbook.blitzes],
        }
        return {"playbook": playbook, "options": options}

    # --- Client messages -------------------------------------------------------------------------

    def handle(self, message: Any) -> list[dict[str, Any]]:
        """One client message: the server's messages in answer (an ``error`` for one it can't
        take)."""
        with self.lock:
            try:
                return self._handle(message)
            except LiveError as exc:
                out: list[dict[str, Any]] = [{"type": "error", "message": str(exc)}]
                if isinstance(message, dict) and message.get("type") == "next":
                    out.append({"type": "done"})
                return out

    def _handle(self, message: Any) -> list[dict[str, Any]]:
        if not isinstance(message, dict) or not isinstance(message.get("type"), str):
            raise LiveError("a message is a JSON object with a type")
        kind = message["type"]
        if kind == "next":
            return self.next()
        if kind == "finish":
            return self.finish()
        if kind == "mode":
            mode = message.get("mode")
            if mode not in MODES:
                raise LiveError(f"mode is one of {', '.join(MODES)}")
            self.mode = mode
            return []
        if self.replay is not None:
            raise LiveError("this game is being watched again: it takes no commands")
        if self.user_side is None:
            raise LiveError("you're watching this game, not coaching it")
        if self._end is not None:
            raise LiveError("the game is over")
        if kind == "caller":
            for role in ("offense", "defense"):
                value = message.get(role)
                if value not in CALLERS:
                    raise LiveError(f"{role} is called by ai or user, not {value!r}")
            self.callers = {"offense": message["offense"], "defense": message["defense"]}
            return self._decision_list(clear=True)
        if kind == "ask":
            for flag in ("fourth", "try"):
                if not isinstance(message.get(flag), bool):
                    raise LiveError(f"ask needs {flag} as true or false")
            self.ask = {"fourth": message["fourth"], "try": message["try"]}
            return self._decision_list(clear=True)
        if kind == "call":
            return self._call(message)
        if kind == "choice":
            return self._choice(message)
        if kind == "timeout":
            return self._timeout_call(message)
        if kind == "gameplan":
            sliders = {k: v for k, v in message.items() if k != "type"}
            self._apply({"type": "gameplan", "team": self.user_side, **sliders})
            return [{"type": "gameplan",
                     **self.game.plan_of(SIDES.index(self.user_side))}, *self._decision_list()]
        raise LiveError(f"unknown message type {kind!r}")

    def _decision_list(self, clear: bool = False) -> list[dict[str, Any]]:
        """The decision owed for the coming snap. With ``clear`` (the callers or the "ask me"
        just changed), an empty one (``need: []``) when nothing is owed now, so the viewer drops
        the sheet it was showing (a kickoff choice the user no longer makes)."""
        d = self._decision()
        if d is None and clear and not self.game.done and self.user_side is not None:
            return [{"type": "decision", "need": []}]
        return [d] if d is not None else []

    def _apply(self, command: dict[str, Any]) -> None:
        try:
            self.game.apply(command)
        except ValueError as exc:
            raise LiveError(str(exc)) from exc
        if command["type"] in CHOICES:
            self._chosen = True

    def _call(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        st = self.game.state
        if st.phase == END or st.phase == KICKOFF:
            raise LiveError("there's no play to call before a kickoff")
        mine = SIDES[st.offense] == self.user_side
        offense, defense = message.get("offense"), message.get("defense")
        elapsed, delay = message.get("elapsed"), message.get("delay", False)
        if offense is None and defense is None and elapsed is None and not delay:
            raise LiveError("a call has an offense or a defense")
        if (elapsed is not None or delay) and mine:
            # called in real time: the snap comes when the user called it (the engine keeps it
            # between when the offense can line up and the play clock)
            used = elapsed if elapsed is not None else 0.0
            if isinstance(used, bool) or not isinstance(used, int | float):
                raise LiveError("elapsed is seconds of the play clock")
            self._apply({"type": "clock", "used": min(60.0, max(0.0, float(used))),
                         "delay": bool(delay)})
        if offense is not None:
            if not mine:
                raise LiveError("your team is on defense")
            if not isinstance(offense, dict):
                raise LiveError("offense is {play, formation}")
            self._apply({"type": "offense", "play": offense.get("play"),
                         "formation": offense.get("formation")})
        if defense is not None:
            if mine:
                raise LiveError("your team is on offense")
            if not isinstance(defense, dict):
                raise LiveError("defense is {front, coverage, blitz}")
            self._apply({"type": "defense", "front": defense.get("front"),
                         "coverage": defense.get("coverage"), "blitz": defense.get("blitz")})
        return []

    def _choice(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        kind = message.get("kind")
        if kind not in ("fourth", "try", "kickoff"):
            raise LiveError("a choice's kind is fourth, try or kickoff")
        if SIDES[self.game.state.offense] != self.user_side:
            raise LiveError(f"the {kind} isn't yours to choose")
        self._apply({"type": kind, "choice": message.get("choice")})
        return []

    def _timeout_call(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        side = message.get("side")
        st = self.game.state
        if side != self.user_side:
            raise LiveError("you can only call your own team's timeouts")
        if st.phase != SCRIMMAGE or st.ot:
            raise LiveError("a timeout is called before a down in regulation")
        if self._timeout is not None:
            raise LiveError("a timeout is already called")
        if st.timeouts[SIDES.index(side)] <= 0:
            raise LiveError("No timeouts left")
        command: dict[str, Any] = {"type": "timeout", "team": side}
        elapsed = message.get("elapsed")
        if elapsed is not None:
            if isinstance(elapsed, bool) or not isinstance(elapsed, int | float):
                raise LiveError("elapsed is seconds of the play clock")
            command["used"] = min(60.0, max(0.0, float(elapsed)))
        self._apply(command)
        self._timeout = side
        return [{"type": "state", **self.state()}]

    # --- Playing ------------------------------------------------------------------------------

    def _crunch(self) -> bool:
        st = self.game.state
        close = abs(st.score[0] - st.score[1]) <= ONE_SCORE
        quarters = self.game.fb.rules.quarters
        return close and (st.ot > 0 or st.xt > 0
                          or (st.period == quarters and st.clock <= CRUNCH_SECONDS))

    def _replay_commands(self) -> None:
        if self.replay is None:
            return
        g = self.game
        while self._replay_i < len(self.replay) and self.replay[self._replay_i][0] <= g.snaps:
            n, cmd = self.replay[self._replay_i]
            self._replay_i += 1
            if n == g.snaps:
                g.apply(cmd)
                if cmd.get("type") in CHOICES:
                    self._chosen = True

    def _snap(self, animate_all: bool) -> list[dict[str, Any]]:
        """One snap, as messages: the log entries it made (timeouts and period ends without a
        picture), its play, and any drive that ended."""
        g = self.game
        crunch = self._crunch()
        self._replay_commands()
        side, free_kick = g.state.offense, g.state.free_kick
        chosen, self._chosen = self._chosen, False
        before = self.state()
        play = g.snap()
        self._timeout = None
        out: list[dict[str, Any]] = []
        entries = g.log[self._logged:]
        self._logged = len(g.log)
        shown = played = False
        for e in entries:
            if e is not play:
                # what comes before the snap (a timeout, the end of a quarter, the two-minute
                # warning) doesn't give away the play that follows it
                state = self.state() if played else self._up_to(before, play)
                out.append({"type": "play", "snap": g.snaps, "play": e.to_json(), "anim": None,
                            "highlight": False, "state": state, "tempo": self.tempo()})
                continue
            played = True
            hl = is_highlight(play)
            if animate_all or self.mode == "full" or crunch or chosen:
                shown = True
            elif self.mode == "highlights":
                shown = hl
            else:
                shown = "score" in play.tags
            anim = draw_snap(g, play, free_kick=free_kick, snap_no=g.snaps,
                             ball_x=self._ball_x) if shown else None
            same = g.state.offense == side and play.kind in SCRIMMAGE_KINDS \
                and "score" not in play.tags
            self._ball_x = next_ball_x(anim) if (same and anim is not None) else None
            out.append({"type": "play", "snap": g.snaps, "play": play.to_json(), "anim": anim,
                        "highlight": hl, "state": self.state(), "tempo": self.tempo(),
                        "used": None if g.last_used is None else round(g.last_used, 1)})
        out.extend(self._drive_messages(final=g.done))
        self._shown = shown
        return out

    def _up_to(self, before: dict[str, Any], play: Play) -> dict[str, Any]:
        """The state when ``play`` was about to be snapped: ``before`` (as it stood after the last
        one) with the period, clock, ball and timeouts the play started from."""
        p, now = play.to_json(), self.state()
        overtime = before["overtime"]
        if overtime is None and now["overtime"] is not None:  # overtime starts with this snap
            overtime = {**now["overtime"], "had": {"home": False, "away": False},
                        "note": BOTH_GET_IT}
        new_half = p["period"] != before["period"]
        phase = {"kickoff": "kickoff", "onside": "kickoff", "xp": "try", "two_point": "try"}
        minutes, _, secs = (p["clock"] or "").partition(":")
        seconds = float(int(minutes) * 60 + int(secs)) if secs else None
        return {**before, **{k: p[k] for k in ("period", "clock", "offense", "down", "distance",
                                               "ball_on", "yardline")},
                "timeouts": now["timeouts"] if new_half else {
                    s: min(before["timeouts"][s], now["timeouts"][s]) for s in SIDES},
                "snap": now["snap"], "seconds": seconds, "clock_mode": "stopped",
                "next_used": None, "stop_at": None, "phase": phase.get(p["kind"], "down"),
                "overtime": overtime}

    def _drive_messages(self, final: bool) -> list[dict[str, Any]]:
        out = []
        for d in self.game.drives:
            if d.n in self._drives or (not d.result and not final):
                continue
            self._drives.add(d.n)
            out.append({"type": "drive", **d.to_json()})
        return out

    def next(self) -> list[dict[str, Any]]:
        """Resolve the next snap (full mode), or snaps up to a highlight or a call owed."""
        out: list[dict[str, Any]] = []
        if self._end is None:
            while not self.game.done:
                out.extend(self._snap(False))
                if self.game.done or self._shown or self._owed():
                    break
        if self.game.done:
            out.extend(self._ending())
        else:
            out.extend(self._decision_list())
        out.append({"type": "done"})
        return out

    def _owed(self) -> bool:
        return self.user_side is not None and bool(self.need(self.game.next_decision()))

    def finish(self) -> list[dict[str, Any]]:
        """Play the rest instantly with no more commands (a replay keeps its own), then end."""
        g = self.game
        if self._end is None:
            self._timeout = None
            while not g.done:
                self._replay_commands()
                g.snap()
            self._logged = len(g.log)
        return self._ending()

    def _finish_game(self) -> dict[str, Any]:
        if self._end is None:
            report = self.game.report().to_json()
            report["commands"] = [[n, cmd] for n, cmd in self.game.commands]
            game_id = None
            if self.on_end is not None and self.replay is None:
                try:
                    game_id = self.on_end(report)
                except Exception as exc:  # the game is over all the same: say it wasn't stored
                    self.store_error = str(exc)
            self.game_id = game_id
            self._end = {"type": "end", "report": report, "game_id": game_id}
        return self._end

    def _ending(self) -> list[dict[str, Any]]:
        end = self._finish_game()
        if self.store_error:
            return [{"type": "error", "message": self.store_error}, end]
        return [end]
