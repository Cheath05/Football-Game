"""The game's record (docs/ENGINE.md, "GameReport JSON"): the box score, player lines, drives,
scoring, the play log with its ESPN-style text, and injuries.

Statistics follow the NCAA's conventions: a sack is a rush for the quarterback (and listed as a
sack taken), kneels and scrambles are rushes, a spike is an incomplete pass, plays are rushes
plus pass attempts. A team's totals are the sums of its players' lines, so they always agree;
only what belongs to the team alone (first downs, third downs, penalties, possession, tries) is
kept apart, in a ``Tally``.
"""

from collections.abc import Callable
from typing import Any

from cfbcoach.engine.lineup import Man
from cfbcoach.engine.state import (
    DEF_TD,
    FF,
    FG_LONG,
    FGA,
    FGM,
    FR,
    FUM_LOST,
    FUMBLES,
    INTS,
    KICK_PTS,
    KR,
    KR_YDS,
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
    TFL,
    TGT,
    TKL_AST,
    TKL_SOLO,
    XPA,
    XPM,
)

SIDES = ("home", "away")
VERSION = 1
ORDINALS = ("1st", "2nd", "3rd", "4th")


def clock_text(seconds: float | None) -> str | None:
    """'4:12' (whole seconds, rounded up so 0:00.4 shows as 0:01), or None (overtime)."""
    if seconds is None:
        return None
    s = int(seconds) + (1 if seconds - int(seconds) > 1e-9 else 0)
    return f"{s // 60}:{s % 60:02d}"


def spot_text(yardline: int, own: str, other: str) -> str:
    """A yard line (from ``own``'s goal) as the scoreboard says it: "MICH 34", "50"."""
    if yardline == 50:
        return "50"
    if yardline < 50:
        return f"{own} {max(0, yardline)}"
    return f"{other} {max(0, 100 - yardline)}"


def period_name(period: int, quarters: int = 4) -> str:
    if period <= quarters:
        return f"{ORDINALS[period - 1]} Quarter"
    ot = period - quarters
    return "Overtime" if ot == 1 else f"{ot}{_suffix(ot)} Overtime"


def _suffix(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def yds(n: int) -> str:
    return "1 yd" if abs(n) == 1 else f"{abs(n)} yds"


class Play:
    """One entry of the play log (a snap, a penalty, a timeout or a period's end)."""

    __slots__ = ("away", "ball_on", "call", "clock", "distance", "down", "drive", "home", "ids",
                 "kind", "n", "offense", "period", "tags", "text", "yardline", "yards")

    def __init__(self, n: int, kind: str, period: int, clock: float | None, offense: int,
                 yardline: int, ball_on: str) -> None:
        self.n = n
        self.kind = kind
        self.drive: int | None = None
        self.period = period
        self.clock = clock
        self.offense = offense
        self.down: int | None = None
        self.distance: int | None = None
        self.yardline = yardline
        self.ball_on = ball_on
        self.text = ""
        self.yards = 0
        self.home = 0
        self.away = 0
        self.tags: list[str] = []
        self.call: tuple[str, str, str, str, str] | None = None
        self.ids: list[int] = []

    def to_json(self) -> dict[str, Any]:
        call = None
        if self.call is not None:
            call = dict(zip(("formation", "play", "front", "coverage", "blitz"), self.call,
                            strict=True))
        return {"n": self.n, "drive": self.drive, "period": self.period,
                "clock": clock_text(self.clock), "offense": SIDES[self.offense],
                "down": self.down, "distance": self.distance, "ball_on": self.ball_on,
                "yardline": self.yardline, "kind": self.kind, "text": self.text,
                "yards": self.yards, "home": self.home, "away": self.away,
                "tags": list(self.tags), "call": call, "ids": list(self.ids)}


class Drive:
    __slots__ = ("end_yardline", "n", "period", "plays", "points", "red_zone", "result",
                 "seconds", "start", "start_clock", "start_elapsed", "start_yardline", "team")

    def __init__(self, n: int, team: int, period: int, clock: float | None, yardline: int,
                 start: str, elapsed: float) -> None:
        self.n = n
        self.team = team
        self.period = period
        self.start_clock = clock
        self.start_yardline = yardline
        self.end_yardline = yardline
        self.start = start
        self.start_elapsed = elapsed
        self.plays = 0
        self.seconds = 0.0
        self.result = ""
        self.points = 0
        self.red_zone = False

    def to_json(self) -> dict[str, Any]:
        return {"n": self.n, "team": SIDES[self.team], "period": self.period,
                "start_clock": clock_text(self.start_clock), "start": self.start,
                "plays": self.plays, "yards": self.end_yardline - self.start_yardline,
                "seconds": int(round(self.seconds)), "result": self.result or "GAME",
                "points": self.points}


class ScoringPlay:
    __slots__ = ("away", "clock", "home", "kind", "period", "team", "text")

    def __init__(self, period: int, clock: float | None, team: int, kind: str, text: str,
                 score: list[int]) -> None:
        self.period = period
        self.clock = clock
        self.team = team
        self.kind = kind
        self.text = text
        self.home, self.away = score

    def to_json(self) -> dict[str, Any]:
        return {"period": self.period, "clock": clock_text(self.clock), "team": SIDES[self.team],
                "kind": self.kind, "text": self.text, "home": self.home, "away": self.away}


class Injury:
    __slots__ = ("clock", "kind", "period", "player", "team", "weeks")

    def __init__(self, player: Man, team: int, period: int, clock: float | None, kind: str,
                 weeks: int) -> None:
        self.player = player
        self.team = team
        self.period = period
        self.clock = clock
        self.kind = kind
        self.weeks = weeks

    def to_json(self) -> dict[str, Any]:
        return {"player": self.player.ref(), "team": SIDES[self.team], "period": self.period,
                "clock": clock_text(self.clock), "kind": self.kind, "weeks": self.weeks}


class Tally:
    """What a team keeps that isn't the sum of its players' lines."""

    __slots__ = ("fd_pass", "fd_penalty", "fd_rush", "fourth_att", "fourth_conv", "penalties",
                 "penalty_yds", "possession", "rz_att", "rz_td", "third_att", "third_conv",
                 "two_att", "two_made")

    def __init__(self) -> None:
        self.fd_rush = self.fd_pass = self.fd_penalty = 0
        self.third_att = self.third_conv = self.fourth_att = self.fourth_conv = 0
        self.rz_att = self.rz_td = 0
        self.penalties = self.penalty_yds = 0
        self.two_att = self.two_made = 0
        self.possession = 0.0


def _ref(m: Man) -> dict[str, Any]:
    return {"id": m.id, "name": m.name, "pos": m.pos, "jersey": m.jersey}


def passer_rating(comp: int, att: int, yards: int, td: int, ints: int) -> float:
    """The NCAA's passing efficiency."""
    if att == 0:
        return 0.0
    return round((8.4 * yards + 330 * td + 100 * comp - 200 * ints) / att, 1)


def _lines(men: list[Man], keep: Callable[[list[int]], bool],
           make: Callable[[Man, list[int]], dict[str, Any]],
           order: Callable[[dict[str, Any]], tuple[Any, ...]]) -> list[dict[str, Any]]:
    rows = [make(m, m.st) for m in men if keep(m.st)]
    rows.sort(key=order)
    return rows


def player_lines(men: list[Man]) -> dict[str, list[dict[str, Any]]]:
    """A team's player lines (the contract's PlayerLines)."""
    return {
        "passing": _lines(
            men, lambda s: s[PASS_ATT] > 0 or s[PASS_SACKED] > 0,
            lambda m, s: {**_ref(m), "comp": s[PASS_COMP], "att": s[PASS_ATT],
                          "yds": s[PASS_YDS], "td": s[PASS_TD], "int": s[PASS_INT],
                          "sacked": s[PASS_SACKED], "long": s[PASS_LONG],
                          "rating": passer_rating(s[PASS_COMP], s[PASS_ATT], s[PASS_YDS],
                                                  s[PASS_TD], s[PASS_INT])},
            lambda r: (-r["att"], -r["yds"], r["id"])),
        "rushing": _lines(
            men, lambda s: s[RUSH_CAR] > 0 or s[FUM_LOST] > 0,
            lambda m, s: {**_ref(m), "car": s[RUSH_CAR], "yds": s[RUSH_YDS], "td": s[RUSH_TD],
                          "long": s[RUSH_LONG], "fum_lost": s[FUM_LOST]},
            lambda r: (-r["yds"], -r["car"], r["id"])),
        "receiving": _lines(
            men, lambda s: s[TGT] > 0,
            lambda m, s: {**_ref(m), "rec": s[REC], "tgt": s[TGT], "yds": s[REC_YDS],
                          "td": s[REC_TD], "long": s[REC_LONG]},
            lambda r: (-r["yds"], -r["rec"], r["id"])),
        "defense": _lines(
            men, lambda s: any(s[i] for i in (TKL_SOLO, TKL_AST, TFL, SACKS, INTS, PD, FF, FR,
                                               DEF_TD)),
            lambda m, s: {**_ref(m), "tkl": s[TKL_SOLO] + s[TKL_AST], "solo": s[TKL_SOLO],
                          "ast": s[TKL_AST], "tfl": s[TFL], "sacks": s[SACKS], "int": s[INTS],
                          "pd": s[PD], "ff": s[FF], "fr": s[FR], "td": s[DEF_TD]},
            lambda r: (-r["tkl"], -r["sacks"], -r["int"], r["id"])),
        "kicking": _lines(
            men, lambda s: s[FGA] > 0 or s[XPA] > 0,
            lambda m, s: {**_ref(m), "fgm": s[FGM], "fga": s[FGA], "long": s[FG_LONG],
                          "xpm": s[XPM], "xpa": s[XPA], "pts": s[KICK_PTS]},
            lambda r: (-r["pts"], r["id"])),
        "punting": _lines(
            men, lambda s: s[PUNTS] > 0,
            lambda m, s: {**_ref(m), "punts": s[PUNTS], "yds": s[PUNT_YDS],
                          "long": s[PUNT_LONG], "in20": s[PUNT_IN20], "tb": s[PUNT_TB]},
            lambda r: (-r["punts"], r["id"])),
        "returns": _lines(
            men, lambda s: s[KR] > 0 or s[PR] > 0,
            lambda m, s: {**_ref(m), "kr": s[KR], "kr_yds": s[KR_YDS], "pr": s[PR],
                          "pr_yds": s[PR_YDS], "long": s[RET_LONG], "td": s[RET_TD]},
            lambda r: (-(r["kr_yds"] + r["pr_yds"]), r["id"])),
    }


def team_stats(men: list[Man], tally: Tally) -> dict[str, Any]:
    """A team's box score (the contract's TeamStats): its players' lines summed, plus its
    tally."""
    t = [0] * len(men[0].st) if men else []
    for m in men:
        for i, v in enumerate(m.st):
            if v:
                t[i] += v
    plays = t[RUSH_CAR] + t[PASS_ATT]
    total = t[RUSH_YDS] + t[PASS_YDS]
    return {
        "first_downs": tally.fd_rush + tally.fd_pass + tally.fd_penalty,
        "first_downs_rush": tally.fd_rush, "first_downs_pass": tally.fd_pass,
        "first_downs_penalty": tally.fd_penalty,
        "plays": plays, "total_yards": total,
        "yards_per_play": round(total / plays, 1) if plays else 0.0,
        "rush_att": t[RUSH_CAR], "rush_yds": t[RUSH_YDS], "rush_td": t[RUSH_TD],
        "pass_comp": t[PASS_COMP], "pass_att": t[PASS_ATT], "pass_yds": t[PASS_YDS],
        "pass_td": t[PASS_TD], "pass_int": t[PASS_INT],
        "sacked": t[PASS_SACKED], "sacked_yds": t[PASS_SACK_YDS],
        "third_conv": tally.third_conv, "third_att": tally.third_att,
        "fourth_conv": tally.fourth_conv, "fourth_att": tally.fourth_att,
        "red_zone_att": tally.rz_att, "red_zone_td": tally.rz_td,
        "penalties": tally.penalties, "penalty_yds": tally.penalty_yds,
        "fumbles": t[FUMBLES], "fumbles_lost": t[FUM_LOST],
        "turnovers": t[PASS_INT] + t[FUM_LOST],
        "punts": t[PUNTS], "punt_yds": t[PUNT_YDS],
        "kick_returns": t[KR], "kick_return_yds": t[KR_YDS],
        "punt_returns": t[PR], "punt_return_yds": t[PR_YDS],
        "fg_made": t[FGM], "fg_att": t[FGA], "xp_made": t[XPM], "xp_att": t[XPA],
        "two_made": tally.two_made, "two_att": tally.two_att,
        "possession_seconds": int(round(tally.possession)),
    }


class TeamInfo:
    """The parts of a TeamInput the report shows."""

    __slots__ = ("abbr", "color_primary", "color_secondary", "defense", "key", "level",
                 "nickname", "offense", "school")

    def __init__(self, key: str, school: str, nickname: str, abbr: str, primary: str,
                 secondary: str, level: str, offense: str, defense: str) -> None:
        self.key, self.school, self.nickname, self.abbr = key, school, nickname, abbr
        self.color_primary, self.color_secondary = primary, secondary
        self.level, self.offense, self.defense = level, offense, defense


class GameReport:
    """A finished game (``to_json()`` is the contract's GameReport). The box score and lines are
    worked out when asked for, so a season that only keeps scores never pays for them."""

    __slots__ = ("drives", "injuries", "key", "men", "neutral", "overtimes", "periods", "plays",
                 "score", "scoring", "season", "seed", "tallies", "teams")

    def __init__(self, key: str, seed: int, season: int, neutral: bool,
                 teams: tuple[TeamInfo, TeamInfo], score: tuple[int, int],
                 periods: tuple[list[int], list[int]], overtimes: int,
                 men: tuple[list[Man], list[Man]], tallies: tuple[Tally, Tally],
                 scoring: list[ScoringPlay], drives: list[Drive], plays: list[Play],
                 injuries: list[Injury]) -> None:
        self.key, self.seed, self.season, self.neutral = key, seed, season, neutral
        self.teams = teams
        self.score = score
        self.periods = periods
        self.overtimes = overtimes
        self.men = men
        self.tallies = tallies
        self.scoring = scoring
        self.drives = drives
        self.plays = plays
        self.injuries = injuries

    @property
    def winner(self) -> str | None:
        """"home" or "away"; None for a tie (only an NFL regular-season game can end level)."""
        if self.score[0] == self.score[1]:
            return None
        return "home" if self.score[0] > self.score[1] else "away"

    @property
    def tied(self) -> bool:
        return self.score[0] == self.score[1]

    def team_stats(self, side: int) -> dict[str, Any]:
        return team_stats(self.men[side], self.tallies[side])

    def player_lines(self, side: int) -> dict[str, list[dict[str, Any]]]:
        return player_lines(self.men[side])

    def _team_line(self, side: int) -> dict[str, Any]:
        t = self.teams[side]
        return {"key": t.key, "school": t.school, "nickname": t.nickname, "abbr": t.abbr,
                "color_primary": t.color_primary, "color_secondary": t.color_secondary,
                "level": t.level, "score": self.score[side], "periods": list(self.periods[side]),
                "offense": t.offense, "defense": t.defense}

    def to_json(self) -> dict[str, Any]:
        return {
            "version": VERSION,
            "key": self.key,
            "seed": self.seed,
            "season": self.season,
            "neutral": self.neutral,
            "home": self._team_line(0),
            "away": self._team_line(1),
            "overtimes": self.overtimes,
            "winner": self.winner,
            "team_stats": {"home": self.team_stats(0), "away": self.team_stats(1)},
            "players": {"home": self.player_lines(0), "away": self.player_lines(1)},
            "scoring": [s.to_json() for s in self.scoring],
            "drives": [d.to_json() for d in self.drives],
            "plays": [p.to_json() for p in self.plays],
            "injuries": [i.to_json() for i in self.injuries],
        }


def boxscore_lines(report: GameReport) -> list[str]:
    """A plain-text box score: the line score, team stats, scoring and the leaders."""
    j = report.to_json()
    home, away = j["home"], j["away"]
    n = max(4, len(home["periods"]))
    heads = [str(i + 1) if i < 4 else f"OT{i - 3}" if n > 5 else "OT" for i in range(n)]
    width = max(len(away["school"]), len(home["school"]), 12)
    out = [f"{away['school']} {away['score']}, {home['school']} {home['score']}"
           + (" (OT)" if j["overtimes"] == 1 else f" ({j['overtimes']} OT)" if j["overtimes"]
              else "") + f"   [{j['key']}, seed {j['seed']}]", "",
           f"{'':<{width}} " + " ".join(f"{h:>4}" for h in heads) + "     T"]
    for t in (away, home):
        periods = t["periods"] + [0] * (n - len(t["periods"]))
        out.append(f"{t['school']:<{width}} " + " ".join(f"{p:>4}" for p in periods)
                   + f"  {t['score']:>4}")
    a, h = j["team_stats"]["away"], j["team_stats"]["home"]
    rows = [
        ("First downs", "first_downs", None), ("Plays", "plays", None),
        ("Total yards", "total_yards", None), ("Yards per play", "yards_per_play", None),
        ("Rushing", None, lambda s: f"{s['rush_att']}-{s['rush_yds']}"),
        ("Passing", None, lambda s: f"{s['pass_comp']}-{s['pass_att']}-{s['pass_int']}, "
                                    f"{s['pass_yds']}"),
        ("Sacked", None, lambda s: f"{s['sacked']}-{s['sacked_yds']}"),
        ("3rd down", None, lambda s: f"{s['third_conv']}-{s['third_att']}"),
        ("4th down", None, lambda s: f"{s['fourth_conv']}-{s['fourth_att']}"),
        ("Red zone", None, lambda s: f"{s['red_zone_td']}-{s['red_zone_att']}"),
        ("Penalties", None, lambda s: f"{s['penalties']}-{s['penalty_yds']}"),
        ("Turnovers", "turnovers", None),
        ("Field goals", None, lambda s: f"{s['fg_made']}-{s['fg_att']}"),
        ("Punts", None, lambda s: f"{s['punts']}-{s['punt_yds']}"),
        ("Possession", None, lambda s: clock_text(float(s["possession_seconds"])) or ""),
    ]
    out += ["", f"{'':<16}{away['abbr']:>14}{home['abbr']:>14}"]
    for label, key, fmt in rows:
        values = [str(s[key]) if key else fmt(s) for s in (a, h)]  # type: ignore[misc]
        out.append(f"{label:<16}{values[0]:>14}{values[1]:>14}")
    out += ["", "Scoring:"]
    for s in j["scoring"]:
        team = home["abbr"] if s["team"] == "home" else away["abbr"]
        when = f"{period_name(s['period'])[:3]} {s['clock']}" if s["clock"] else \
            period_name(s["period"])
        out.append(f"  {when:<10} {team:<5} {s['kind']:<6} {s['text']}  "
                   f"({away['abbr']} {s['away']}, {home['abbr']} {s['home']})")
    out += ["", "Leaders:"]
    for side, t in (("away", away), ("home", home)):
        p = j["players"][side]
        if p["passing"]:
            q = p["passing"][0]
            out.append(f"  {t['abbr']:<5} passing   {q['name']} {q['comp']}-{q['att']}, "
                       f"{q['yds']} yds, {q['td']} TD, {q['int']} INT")
        if p["rushing"]:
            r = p["rushing"][0]
            out.append(f"  {t['abbr']:<5} rushing   {r['name']} {r['car']}-{r['yds']}, "
                       f"{r['td']} TD")
        if p["receiving"]:
            c = p["receiving"][0]
            out.append(f"  {t['abbr']:<5} receiving {c['name']} {c['rec']}-{c['yds']}, "
                       f"{c['td']} TD")
        if p["defense"]:
            d = p["defense"][0]
            out.append(f"  {t['abbr']:<5} tackles   {d['name']} {d['tkl']}"
                       + (f", {d['sacks']} sacks" if d["sacks"] else ""))
    if j["injuries"]:
        out += ["", "Injuries:"]
        for i in j["injuries"]:
            team = home["abbr"] if i["team"] == "home" else away["abbr"]
            out.append(f"  {team} {i['player']['name']} ({i['player']['pos']}): {i['kind']}, "
                       f"{i['weeks']} weeks")
    return out
