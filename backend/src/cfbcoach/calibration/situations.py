"""Game management by situation: how the AI head coaches and coordinators handle the clock, 4th
downs, tries, onside kicks and the ends of halves, over a seeded batch of FBS games.

    cd backend && .venv/bin/python -m cfbcoach.calibration.situations --games 200 [--seed 1]

It steps each game snap by snap, keeps the state before every snap and reads what was called from
the play log, then prints situational rates next to the real college-football norms in
``coordinators.yaml``'s comments (the norms are approximate: see there). Read only, nothing
written; the same seed gives the same report.
"""

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from cfbcoach.engine import GameSetup, TeamInput, load_teams
from cfbcoach.engine.game import Game
from cfbcoach.engine.load import season_of
from cfbcoach.engine.state import SCRIMMAGE

SCRIMMAGE_KINDS = frozenset({"run", "pass", "sack", "scramble", "kneel", "spike", "penalty"})
RUNS = frozenset({"run", "kneel"})
PASSES = frozenset({"pass", "sack", "scramble", "spike"})
QUARTER = 900


@dataclass
class Pre:
    """The state before a snap."""

    period: int
    clock: float
    phase: int
    offense: int
    down: int
    distance: int
    yardline: int
    score: tuple[int, int]
    timeouts: tuple[int, int]
    ot: int

    def lead(self, side: int) -> int:
        return self.score[side] - self.score[1 - side]

    @property
    def half_left(self) -> float:
        return self.clock + (QUARTER if self.period in (1, 3) else 0)

    @property
    def game_left(self) -> float:
        return self.clock + QUARTER * max(0, 4 - self.period)


@dataclass
class Stats:
    games: int = 0
    team_games: int = 0
    c: Counter[str] = field(default_factory=Counter)
    # 4th downs: (zone, distance bucket) -> Counter(go/punt/fg)
    fourth: dict[tuple[str, str], Counter[str]] = field(
        default_factory=lambda: defaultdict(Counter))
    fourth_sit: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    two_by_margin: dict[int, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    timeouts_when: Counter[str] = field(default_factory=Counter)
    comeback: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    late_lead_runs: Counter[str] = field(default_factory=Counter)
    late_lead_gaps: list[float] = field(default_factory=list)
    leftover: list[float] = field(default_factory=list)
    examples: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    def example(self, key: str, text: str) -> None:
        if len(self.examples[key]) < 4:
            self.examples[key].append(text)


def _zone(yl: int) -> str:
    if yl < 30:
        return "own 1-29"
    if yl < 40:
        return "own 30-39"
    if yl < 50:
        return "own 40-49"
    if yl < 60:
        return "opp 50-41"
    if yl < 70:
        return "opp 40-31"
    if yl < 80:
        return "opp 30-21"
    return "opp 20-1"


def _dist(d: int) -> str:
    return "1" if d <= 1 else "2-3" if d <= 3 else "4-6" if d <= 6 else "7+"


def _clock(sec: float) -> str:
    s = int(sec)
    return f"{s // 60}:{s % 60:02d}"


def _choice(kind: str) -> str:
    return "punt" if kind == "punt" else "fg" if kind == "fg" else "go"


def step(game: Game) -> Iterator[tuple[Pre, list]]:  # type: ignore[type-arg]
    """Each snap's state before it and the log entries it added."""
    st = game.state
    while not game.done:
        pre = Pre(st.period, st.clock, st.phase, st.offense, st.down, st.distance, st.yardline,
                  (st.score[0], st.score[1]), (st.timeouts[0], st.timeouts[1]), st.ot)
        n = len(game.log)
        game.snap()
        yield pre, game.log[n:]


def analyse(game: Game, s: Stats) -> None:
    setup = game.setup
    schools = (setup.home.school, setup.away.school)
    s.games += 1
    s.team_games += 2
    q4_start: tuple[int, int] | None = None
    q4_poss = [0.0, 0.0]
    prev_play: tuple[int, int, float] | None = None  # (drive, period, clock) of the last snap
    used = {(side, half): 0 for side in (0, 1) for half in (1, 2)}
    for pre, entries in step(game):
        for p in entries:
            if p.kind == "timeout":
                if p.text.startswith("Two-minute"):
                    continue
                side = 0 if p.text.startswith(f"Timeout {schools[0]}") else 1
                if pre.ot:
                    s.c["timeouts_ot"] += 1
                    continue
                half = 1 if p.period <= 2 else 2
                used[(side, half)] += 1
                hl = (p.clock or 0) + (QUARTER if p.period in (1, 3) else 0)
                when = (">5:00" if hl > 300 else "2:00-5:00" if hl > 120 else "0:30-2:00"
                        if hl > 30 else "<0:30")
                who = "offense" if side == p.offense else "defense"
                s.timeouts_when[f"H{half} {when} {who}"] += 1
                if hl > 600:
                    s.c["timeouts_early"] += 1
        plays = [p for p in entries if p.kind not in ("timeout", "period_end")]
        if not plays:
            continue
        p = plays[0]
        side = p.offense
        if pre.period == 4 and q4_start is None and not pre.ot:
            q4_start = pre.score
        if pre.ot:
            continue
        lead = pre.lead(side)
        gl, hl = pre.game_left, pre.half_left
        late = pre.period == 4
        # --- tries --------------------------------------------------------------------------
        if p.kind in ("xp", "two_point"):
            two = p.kind == "two_point"
            s.c["tries"] += 1
            s.c["two_att"] += two
            if late:
                s.two_by_margin[lead]["two" if two else "kick"] += 1
            elif two:
                s.c["two_early"] += 1
            continue
        if p.kind == "onside":
            s.c["onside"] += 1
            if late and lead < 0:
                s.c["onside_late_trailing"] += 1
            continue
        if p.kind == "kickoff":
            if late and lead < 0 and -lead <= 16 and gl <= 150:
                s.c["no_onside_needed"] += 1
                s.example("no onside, trailing late",
                          f"down {-lead}, {_clock(pre.clock)} left, kicked deep")
            continue
        if pre.phase != SCRIMMAGE:
            continue
        # --- the clock's own plays ------------------------------------------------------------
        if p.kind == "kneel":
            s.c["kneels"] += 1
            if lead < 0:
                s.c["kneel_trailing"] += 1
        if p.kind == "spike":
            s.c["spikes"] += 1
        if p.call is not None and p.call[1] == "Hail Mary":
            s.c["hail"] += 1
        # --- 4th down ---------------------------------------------------------------------------
        if pre.down == 4 and p.kind in SCRIMMAGE_KINDS | {"punt", "fg"} and p.kind not in (
                "kneel", "spike"):
            ch = _choice(p.kind)
            if p.kind == "penalty":
                ch = "go"  # (a pre-snap foul on a punt or kick is logged as a penalty too)
            neutral = pre.period <= 3 or (abs(lead) <= 7 and gl > 600)
            if neutral and hl > 120:
                s.fourth[(_zone(pre.yardline), _dist(pre.distance))][ch] += 1
            sit = None
            if late and lead < 0 and gl <= 300:
                sit = "trailing, under 5:00"
            elif late and lead <= -9 and gl <= 600:
                sit = "trailing 9+, under 10:00"
            elif late and lead > 0 and gl <= 300:
                sit = "leading, under 5:00"
            elif pre.period == 2 and hl <= 60:
                sit = "end of 1st half, under 1:00"
            if sit is not None:
                s.fourth_sit[sit][ch] += 1
            if ch == "punt" and pre.yardline >= 60:
                s.c["punt_opp_territory"] += 1
                s.example("punt in opp territory",
                          f"Q{pre.period} {_clock(pre.clock)} 4th-{pre.distance} at {p.ball_on}, "
                          f"lead {lead}")
            if ch == "punt" and pre.distance <= 2 and 45 <= pre.yardline < 60:
                s.c["punt_short_midfield"] += 1
            if ch == "punt" and late and lead < 0 and gl <= 300:
                s.c["punt_trailing_late"] += 1
                s.example("punt trailing late",
                          f"{_clock(pre.clock)} down {-lead} 4th-{pre.distance} at {p.ball_on}")
            if ch == "fg" and late and lead < -3 and gl <= 120:
                s.c["fg_trailing_4plus_late"] += 1
                s.example("FG trailing by 4+ late",
                          f"{_clock(pre.clock)} down {-lead} 4th-{pre.distance} at {p.ball_on}")
            s.c["fourth_go" if ch == "go" else "fourth_" + ch] += 1
        # --- play calling late --------------------------------------------------------------------
        if p.kind in RUNS | PASSES and p.kind != "kneel" and p.kind != "spike":
            is_run = p.kind == "run"
            if late and lead <= -17 and pre.down < 4:
                s.c["big_deficit_plays"] += 1
                s.c["big_deficit_runs"] += is_run
            if late and 0 < lead <= 16 and gl <= 300 and pre.down < 4:
                s.late_lead_runs["plays"] += 1
                s.late_lead_runs["runs"] += is_run
            if late and -8 <= lead < 0 and gl <= 120 and pre.down < 4:
                s.c["two_min_plays"] += 1
                s.c["two_min_runs"] += is_run
            if pre.period == 2 and hl <= 120 and pre.down < 4:
                s.c["h1_2min_plays"] += 1
        # seconds between snaps on the same drive when leading late
        if p.drive is not None and p.clock is not None and prev_play is not None:
            d, per, clk = prev_play
            if d == p.drive and per == pre.period and late and 0 < lead <= 16 \
                    and 120 < gl <= 300:
                s.late_lead_gaps.append(clk - p.clock)
        if p.drive is not None and p.clock is not None:
            prev_play = (p.drive, pre.period, p.clock)
    # --- after the game ---------------------------------------------------------------------
    st = game.state
    for (_, half), n in used.items():
        s.c[f"timeouts_h{half}"] += n
    final = (st.score[0], st.score[1])
    for side in (0, 1):
        if st.ot == 0:
            margin = final[side] - final[1 - side]
            if -8 <= margin < 0:
                s.c["close_losses"] += 1
                left = game.fb.rules.timeouts_per_half - used[(side, 2)]
                s.c["close_loss_timeouts_left"] += left
                if left >= 2:
                    s.example("close loss, timeouts left",
                              f"{game.setup.key}: lost by {-margin}, {left} timeouts unused")
        if q4_start is not None:
            m = q4_start[side] - q4_start[1 - side]
            if m < 0:
                b = "down 1-3" if m >= -3 else "down 4-8" if m >= -8 else "down 9-16" \
                    if m >= -16 else "down 17+"
                won = final[side] > final[1 - side]
                s.comeback[b]["won" if won else "lost"] += 1
    # possession by the team leading entering the 4th, and the last kneel
    if q4_start is not None and q4_start[0] != q4_start[1]:
        leader = 0 if q4_start[0] > q4_start[1] else 1
        if abs(q4_start[0] - q4_start[1]) <= 16:
            for dr in game.drives:
                if dr.period == 4:
                    q4_poss[dr.team] += dr.seconds
            tot = q4_poss[0] + q4_poss[1]
            if tot > 0:
                s.c["q4_lead_poss"] += int(round(100 * q4_poss[leader] / tot))
                s.c["q4_lead_games"] += 1
    last = [p for p in game.log if p.kind not in ("timeout", "period_end")]
    if st.ot == 0 and last:
        if last[-1].kind == "kneel":
            s.c["ended_kneel"] += 1
        if abs(final[0] - final[1]) <= 8:
            s.c["close_games"] += 1
    # scores in the last 2:00 of each half, and the time a late go-ahead score left
    for sp in game.scoring:
        if sp.clock is None:
            continue
        left = sp.clock
        if sp.period == 2 and left <= 120:
            s.c["h1_last2_points"] += 1
        if sp.period == 4 and left <= 180:
            side = sp.team
            now = (sp.home, sp.away)
            if now[side] > now[1 - side] and sp.kind in ("TD", "FG"):
                before_lead = now[side] - now[1 - side] - (6 if sp.kind == "TD" else 3)
                if before_lead <= 0:
                    s.leftover.append(left)


def _pct(a: float, b: float) -> str:
    return f"{100 * a / b:5.1f}%" if b else "   - "


def report(s: Stats) -> str:
    c, tg, g = s.c, s.team_games, s.games
    out = [f"# Game management: {g} FBS games ({tg} team-games)", ""]
    out.append("## Clock")
    out.append(f"timeouts per team-game: {(c['timeouts_h1'] + c['timeouts_h2']) / tg:.2f} "
               f"(1st half {c['timeouts_h1'] / tg:.2f}, 2nd half {c['timeouts_h2'] / tg:.2f}); "
               f"with over 10:00 left in a half: {c['timeouts_early'] / tg:.2f}")
    for k in sorted(s.timeouts_when):
        out.append(f"  {k:28s} {s.timeouts_when[k] / tg:.2f} per team-game")
    out.append(f"timeouts left by teams losing by 1-8 (2nd half): "
               f"{c['close_loss_timeouts_left'] / max(1, c['close_losses']):.2f} per game "
               f"({c['close_losses']} close losses)")
    out.append(f"kneels per game {c['kneels'] / g:.2f}; games ending in a kneel "
               f"{_pct(c['ended_kneel'], g)}; spikes per game {c['spikes'] / g:.2f}; "
               f"Hail Marys per game {c['hail'] / g:.3f}")
    out.append(f"scores in the last 2:00 of the 1st half per game {c['h1_last2_points'] / g:.2f}")
    if s.leftover:
        lo = sorted(s.leftover)
        out.append(f"late go-ahead scores (last 3:00): {len(lo)}, time left median "
                   f"{_clock(lo[len(lo) // 2])}, over 1:00 left "
                   f"{_pct(sum(x > 60 for x in lo), len(lo))}")
    if s.late_lead_gaps:
        gaps = s.late_lead_gaps
        runs = _pct(s.late_lead_runs['runs'], s.late_lead_runs['plays'])
        out.append(f"leading by 1-16, last 5:00: runs {runs} "
                   f"of plays, {sum(gaps) / len(gaps):.1f} s between snaps on a drive (5:00-2:00)")
    out.append(f"Q4 possession share of the team leading by 1-16 entering the 4th: "
               f"{c['q4_lead_poss'] / max(1, c['q4_lead_games']):.1f}%")
    out.append(f"down 1-8, last 2:00: runs {_pct(c['two_min_runs'], c['two_min_plays'])} of "
               f"{c['two_min_plays']} plays; down 17+ in the 4th: runs "
               f"{_pct(c['big_deficit_runs'], c['big_deficit_plays'])} of {c['big_deficit_plays']}")
    out.append("")
    out.append("## 4th down")
    att = c["fourth_go"]
    out.append(f"go-for-it per team-game {att / tg:.2f}; punts {c['fourth_punt'] / tg:.2f}; "
               f"field goals {c['fourth_fg'] / tg:.2f}")
    out.append(f"punts in opponent territory {c['punt_opp_territory'] / tg:.3f} per team-game; "
               f"punts on 4th and 1-2 from own 45 to opp 41: {c['punt_short_midfield']}")
    out.append(f"punts trailing in the last 5:00: {c['punt_trailing_late']}; field goals down 4+ "
               f"in the last 2:00: {c['fg_trailing_4plus_late']}")
    out.append("neutral 4th downs (go / punt / fg) by field and distance:")
    zones = ["own 1-29", "own 30-39", "own 40-49", "opp 50-41", "opp 40-31", "opp 30-21",
             "opp 20-1"]
    dists = ["1", "2-3", "4-6", "7+"]
    out.append("  " + " " * 16 + "".join(f"{d:>18s}" for d in dists))
    for z in zones:
        row = []
        for d in dists:
            ct = s.fourth.get((z, d), Counter())
            n = sum(ct.values())
            row.append(f"{_pct(ct['go'], n)} n={n:<5d}" if n else " " * 16)
        out.append(f"  {z:16s}" + "".join(f"{r:>18s}" for r in row))
    for sit, ct in sorted(s.fourth_sit.items()):
        n = sum(ct.values())
        out.append(f"  {sit:30s} go {_pct(ct['go'], n)} punt {_pct(ct['punt'], n)} "
                   f"fg {_pct(ct['fg'], n)} (n={n})")
    out.append("")
    out.append("## Tries and kickoffs")
    out.append(f"2-point attempts per team-game {c['two_att'] / tg:.3f} "
               f"({_pct(c['two_att'], c['tries'])} of tries); before the 4th quarter "
               f"{c['two_early']}")
    row = []
    for m in sorted(s.two_by_margin):
        ct = s.two_by_margin[m]
        n = ct["two"] + ct["kick"]
        if n >= 3:
            row.append(f"{m:+d}:{100 * ct['two'] / n:.0f}%({n})")
    out.append("  4th quarter, go for two by margin after the TD: " + " ".join(row))
    out.append(f"onside kicks per team-game {c['onside'] / tg:.3f} (trailing in the 4th: "
               f"{c['onside_late_trailing']}); deep kicks trailing by 1-16 inside 2:30: "
               f"{c['no_onside_needed']}")
    out.append("")
    out.append("## Comebacks (entering the 4th quarter)")
    for b in ("down 1-3", "down 4-8", "down 9-16", "down 17+"):
        ct = s.comeback.get(b, Counter())
        n = ct["won"] + ct["lost"]
        out.append(f"  {b:10s} won {_pct(ct['won'], n)} (n={n})")
    out.append("")
    out.append("## Examples")
    for k, v in s.examples.items():
        for t in v:
            out.append(f"  {k}: {t}")
    return "\n".join(out)


def run(world: Path, games: int, seed: int) -> Stats:
    from cfbcoach.api.session import open_read_only
    from cfbcoach.calibration.batch import _fbs_and_fcs, load_targets, matchups

    engine = open_read_only(world)
    try:
        with engine.connect() as conn:
            season_year = season_of(conn)
            fbs, conf, _ = _fbs_and_fcs(conn, season_year)
            pairs = matchups(fbs, conf, games, seed, load_targets().conference_share)
            teams: dict[str, TeamInput] = load_teams(
                conn, sorted({k for pair in pairs for k in pair}), season=season_year)
    finally:
        engine.dispose()
    s = Stats()
    for i, (home, away) in enumerate(pairs):
        game = Game(GameSetup(teams[home], teams[away], f"cal-{i}-{away}@{home}", seed))
        analyse(game, s)
    return s


def main() -> None:
    from cfbcoach.api.session import default_base_world

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--world")
    args = ap.parse_args()
    world = Path(args.world) if args.world else default_base_world()
    print(report(run(world, args.games, args.seed)))


if __name__ == "__main__":
    main()
