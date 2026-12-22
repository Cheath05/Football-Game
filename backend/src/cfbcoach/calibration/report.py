"""A calibration batch summed up against its targets (data/config/calibration/game_targets.yaml):
each stat's value and band, the extras, and how often the better-rated team wins by the gap in
team rating. Written to ``data/reports/calibration-<games>.md`` (git-ignored) by
``cfbcoach calibrate``.

By playbook (``cfbcoach calibrate --by-playbook``, ``data/reports/playbooks-<games>.md``): each
offense's play mix (the calls by tag, and the snaps that were dropbacks) and efficiency, and each
defense's calls and what it allowed, over the team-games it was played in.
"""

import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cfbcoach.calibration.batch import Batch, GameRecord, TargetsDef
from cfbcoach.core.paths import data_dir
from cfbcoach.engine.config import TAGS

REGULATION_SECONDS = 3600


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    value: float
    low: float
    high: float
    real: float | None

    @property
    def ok(self) -> bool:
        return self.low <= self.value <= self.high


def _ratio(a: float, b: float) -> float:
    return a / b if b else 0.0


def stats(games: list[GameRecord]) -> dict[str, float]:
    """The target stats over FBS team-games (ratios over the whole batch)."""
    sides = [s for g in games for s in g.stats]
    n = len(sides) or 1

    def total(k: str) -> float:
        return float(sum(s[k] for s in sides))

    plays = total("plays")
    return {
        "points": sum(g.score[0] + g.score[1] for g in games) / n,
        "plays": plays / n,
        "yards_per_play": _ratio(total("total_yards"), plays),
        "pass_att": total("pass_att") / n,
        "completion_pct": 100 * _ratio(total("pass_comp"), total("pass_att")),
        "yards_per_rush": _ratio(total("rush_yds"), total("rush_att")),
        "sacks": total("sacked") / n,
        "giveaways": total("turnovers") / n,
        "penalties": total("penalties") / n,
        "third_down_pct": 100 * _ratio(total("third_conv"), total("third_att")),
        "fourth_down_att": total("fourth_att") / n,
        "fg_pct": 100 * _ratio(total("fg_made"), total("fg_att")),
        "seconds_per_play": _ratio(REGULATION_SECONDS * len(games), plays),
        # context, not targets
        "plays_20": sum(g.big20 for g in games) / n,
        "pass_yds": total("pass_yds") / n,
        "rush_att": total("rush_att") / n,
        "rush_yds": total("rush_yds") / n,
        "fg_att": total("fg_att") / n,
        "punts": total("punts") / n,
        "third_att": total("third_att") / n,
        "xp_att": total("xp_att") / n,
        "two_att": total("two_att") / n,
        "first_downs": total("first_downs") / n,
        "red_zone_td_pct": 100 * _ratio(total("red_zone_td"), total("red_zone_att")),
        "penalty_yds": total("penalty_yds") / n,
        "int": total("pass_int") / n,
        "fumbles_lost": total("fumbles_lost") / n,
        "kick_return_avg": _ratio(total("kick_return_yds"), total("kick_returns")),
        "punt_avg": _ratio(total("punt_yds"), total("punts")),
        # the NFL's conventions (a sack is a pass play, not a rush) and the NFL's targets
        "rushes": (total("rush_att") - total("sacked")) / n,
        "yards_per_rush_nfl": _ratio(total("rush_yds") + total("sacked_yds"),
                                     total("rush_att") - total("sacked")),
        "yards_per_attempt": _ratio(total("pass_yds"), total("pass_att")),
        "dropback_pct": 100 * _ratio(total("pass_att") + total("sacked"), plays),
        "fourth_down_pct": 100 * _ratio(total("fourth_conv"), total("fourth_att")),
        "drives": sum(d for g in games for d in g.drives) / n,
        "xp_pct": 100 * _ratio(total("xp_made"), total("xp_att")),
        "two_pct": 100 * _ratio(total("two_made"), total("two_att")),
        "kick_return_pct": 100 * _ratio(total("kick_returns"),
                                        sum(k for g in games for k in g.kickoffs)),
    }


def extras(batch: Batch) -> dict[str, float]:
    games = batch.games
    margins = [g.score[0] - g.score[1] for g in games]
    fcs_wins = sum(1 for g in batch.fcs if g.score[0] > g.score[1])
    return {
        "margin_sd": statistics.pstdev(margins) if len(margins) > 1 else 0.0,
        "home_edge": statistics.mean(margins) if margins else 0.0,
        "fbs_beat_fcs": 100 * _ratio(fcs_wins, len(batch.fcs)),
        "overtime_pct": 100 * _ratio(sum(1 for g in games if g.overtimes), len(games)),
        "tie_pct": 100 * _ratio(sum(1 for g in games if g.score[0] == g.score[1]), len(games)),
    }


def gap_rates(games: list[GameRecord],
              buckets: tuple[tuple[float, float], ...]) -> list[tuple[str, int, float]]:
    """(bucket, games, the better-rated team's win %) for each rating-gap bucket."""
    out = []
    for low, high in buckets:
        rows = [g for g in games if low <= abs(g.home_rating - g.away_rating) < high
                and g.home_rating != g.away_rating]
        wins = sum(1 for g in rows
                   if (g.score[0] > g.score[1]) == (g.home_rating > g.away_rating))
        label = f"{low:g}-{high:g}" if high < 100 else f"{low:g}+"
        out.append((label, len(rows), 100 * _ratio(wins, len(rows))))
    return out


def rows(batch: Batch, targets: TargetsDef) -> tuple[list[Row], list[Row]]:
    values = stats(batch.games)
    more = {**values, **extras(batch)}  # an extra can be any stat
    bands = [Row(k, b.label, values[k], b.low, b.high, b.real) for k, b in targets.bands.items()]
    extra = [Row(k, b.label, more[k], b.low, b.high, b.real) for k, b in targets.extras.items()
             if k != "fbs_beat_fcs" or batch.fcs]
    return bands, extra


def lines(batch: Batch, targets: TargetsDef) -> list[str]:
    bands, extra = rows(batch, targets)
    n = len(batch.games)
    snaps = sum(g.snaps for g in batch.games + batch.fcs)
    played = len(batch.games) + len(batch.fcs)
    what = f"{n} NFL games" if batch.league == "nfl" else \
        f"{n} FBS games ({len(batch.fcs)} against FCS)"
    out = [f"{what}, seed {batch.seed}: "
           f"{1000 * batch.wall / max(1, played):.2f} ms a game, "
           f"{1e6 * batch.wall / max(1, snaps):.1f} µs a snap",
           "", f"{'stat':<26}{'value':>8}  {'band':<13}",]
    for r in bands:
        out.append(f"{r.label:<26}{r.value:>8.2f}  {r.low:g}-{r.high:g}"
                   f"{'':<{13 - len(f'{r.low:g}-{r.high:g}')}}{'ok' if r.ok else 'OUT'}")
    out += ["", "extras (not tuned to):"]
    for r in extra:
        out.append(f"{r.label:<30}{r.value:>8.2f}  ({r.low:g}-{r.high:g})")
    out += ["", "the better-rated team's wins by rating gap:"]
    for label, count, pct in gap_rates(batch.games, targets.gap_buckets):
        out.append(f"  gap {label:<6} {count:>5} games  {pct:5.1f}%")
    context = stats(batch.games)
    if batch.league == "nfl":
        out += ["", "context: " + ", ".join(
            f"{k} {context[k]:.2f}" for k in ("dropback_pct", "rush_att", "pass_yds", "plays_20",
                                              "first_downs", "third_att", "red_zone_td_pct",
                                              "punt_avg", "kick_return_avg", "two_att",
                                              "penalty_yds"))]
        return out
    out += ["", "context: " + ", ".join(
        f"{k} {context[k]:.2f}" for k in ("plays_20", "pass_yds", "rush_att", "rush_yds",
                                          "first_downs",
                                          "third_att", "fg_att", "punts", "punt_avg", "int",
                                          "fumbles_lost", "two_att", "red_zone_td_pct",
                                          "penalty_yds", "kick_return_avg"))]
    return out


def write(batch: Batch, targets: TargetsDef) -> Path:
    """The report as markdown in data/reports/calibration-<games>.md."""
    bands, extra = rows(batch, targets)
    nfl = batch.league == "nfl"
    md = [f"# Engine calibration: {len(batch.games)} {'NFL ' if nfl else ''}games", "",
          f"World `{batch.world.name}`, seed {batch.seed}, "
          f"{1000 * batch.wall / max(1, len(batch.games) + len(batch.fcs)):.2f} ms a game.", "",
          "| Stat | Value | Band | Real | In band |", "|---|---|---|---|---|"]
    md += [f"| {r.label} | {r.value:.2f} | {r.low:g}-{r.high:g} | "
           f"{'' if r.real is None else f'{r.real:g}'} | {'yes' if r.ok else '**no**'} |"
           for r in bands]
    md += ["", "## Extras (reported, not tuned to)", "", "| Stat | Value | Expected |",
           "|---|---|---|"]
    md += [f"| {r.label} | {r.value:.2f} | {r.low:g}-{r.high:g} |" for r in extra]
    md += ["", "## The better-rated team's win rate by rating gap", "",
           "| Gap | Games | Win % |", "|---|---|---|"]
    md += [f"| {label} | {count} | {pct:.1f} |"
           for label, count, pct in gap_rates(batch.games, targets.gap_buckets)]
    context = stats(batch.games)
    md += ["", "## Context", "", "| Stat | Per team-game |", "|---|---|"]
    md += [f"| {k} | {v:.2f} |" for k, v in context.items()]
    path = data_dir() / "reports" / f"calibration-{'nfl-' if nfl else ''}{len(batch.games)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return path


def _book_rows(games: list[GameRecord]) -> tuple[list[list[str]], list[list[str]]]:
    """The offense and defense tables: one row per playbook, its team-games and stats."""
    off: dict[str, list[tuple[GameRecord, int]]] = {}
    dfn: dict[str, list[tuple[GameRecord, int]]] = {}
    for g in games:
        for side in (0, 1):
            off.setdefault(g.books[side][0], []).append((g, side))
            dfn.setdefault(g.books[side][1], []).append((g, side))
    orows = []
    for book, items in sorted(off.items()):
        n = len(items)
        st = [g.stats[side] for g, side in items]
        calls: dict[str, int] = {}
        for g, side in items:
            for k, v in g.calls[side].items():
                calls[k] = calls.get(k, 0) + v
        called = sum(calls.get(t, 0) for t in TAGS)

        def tot(k: str, rows: list[dict[str, Any]] = st) -> float:
            return float(sum(r[k] for r in rows))

        drop = tot("pass_att") + tot("sacked")
        orows.append([
            book, str(n), f"{100 * _ratio(drop, drop + tot('rush_att')):.0f}",
            *(f"{100 * _ratio(calls.get(t, 0), called):.0f}"
              for t in ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")),
            f"{tot('plays') / n:.1f}", f"{_ratio(tot('total_yards'), tot('plays')):.2f}",
            f"{_ratio(tot('rush_yds'), tot('rush_att')):.2f}",
            f"{_ratio(tot('pass_yds'), tot('pass_att')):.2f}",
            f"{100 * _ratio(tot('third_conv'), tot('third_att')):.1f}",
            f"{tot('turnovers') / n:.2f}",
            f"{sum(g.score[side] for g, side in items) / n:.1f}"])
    drows = []
    for book, items in sorted(dfn.items()):
        n = len(items)
        st = [g.stats[1 - side] for g, side in items]  # what the other team did against it
        calls = {}
        for g, side in items:
            for k, v in g.calls[side].items():
                calls[k] = calls.get(k, 0) + v

        def tot(k: str, rows: list[dict[str, Any]] = st) -> float:
            return float(sum(r[k] for r in rows))

        drop = tot("pass_att") + tot("sacked")
        drows.append([
            book, str(n), f"{100 * _ratio(calls.get('blitz', 0), calls.get('calls', 0)):.0f}",
            f"{100 * _ratio(calls.get('man', 0), calls.get('calls', 0)):.0f}",
            f"{100 * _ratio(drop, drop + tot('rush_att')):.0f}",
            f"{_ratio(tot('total_yards'), tot('plays')):.2f}",
            f"{_ratio(tot('rush_yds'), tot('rush_att')):.2f}",
            f"{_ratio(tot('pass_yds'), tot('pass_att')):.2f}",
            f"{tot('sacked') / n:.2f}", f"{tot('turnovers') / n:.2f}",
            f"{sum(g.score[1 - side] for g, side in items) / n:.1f}"])
    return orows, drows


OFFENSE_COLUMNS = ("offense", "games", "pass%", "RUN%", "RPO%", "PASS%", "PA%", "SCRN%", "SHOT%",
                   "plays", "yds/pl", "yds/rush", "yds/att", "3rd%", "TO", "pts")
DEFENSE_COLUMNS = ("defense", "games", "blitz%", "man%", "opp pass%", "yds/pl", "yds/rush",
                   "yds/att", "sacks", "takeaways", "pts allowed")


def playbook_lines(batch: Batch) -> list[str]:
    """The by-playbook tables as text (team-games of FBS games)."""
    orows, drows = _book_rows(batch.games)
    how = "rotating playbooks" if batch.rotated else "the AI's playbooks"
    out = [f"by playbook ({how}; pass% is dropbacks of snaps, RUN%..SHOT% the calls by tag):"]
    for cols, rows_ in ((OFFENSE_COLUMNS, orows), (DEFENSE_COLUMNS, drows)):
        widths = [max(len(c), *(len(r[i]) for r in rows_)) + 2 for i, c in enumerate(cols)]
        out.append("".join(c.rjust(w) if i else c.ljust(w)
                           for i, (c, w) in enumerate(zip(cols, widths, strict=True))))
        for r in rows_:
            out.append("".join(v.rjust(w) if i else v.ljust(w)
                               for i, (v, w) in enumerate(zip(r, widths, strict=True))))
        out.append("")
    return out


def write_playbooks(batch: Batch) -> Path:
    """The by-playbook tables as markdown in data/reports/playbooks-<games>.md."""
    orows, drows = _book_rows(batch.games)
    how = "every playbook in rotation" if batch.rotated else "the AI's playbooks"
    md = [f"# Playbooks: {len(batch.games)} games", "",
          f"World `{batch.world.name}`, seed {batch.seed}, {how}. Team-games of FBS games; "
          "pass% is the share of snaps that were dropbacks (passes and sacks), RUN% to SHOT% the "
          "share of calls by tag. The defense's columns are what offenses did against it.", ""]
    for title, cols, rows_ in (("Offense", OFFENSE_COLUMNS, orows),
                               ("Defense", DEFENSE_COLUMNS, drows)):
        md += [f"## {title}", "", "| " + " | ".join(cols) + " |",
               "|" + "---|" * len(cols)]
        md += ["| " + " | ".join(r) + " |" for r in rows_]
        md.append("")
    league = "nfl-" if batch.league == "nfl" else ""
    path = data_dir() / "reports" / f"playbooks-{league}{len(batch.games)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(md), encoding="utf-8")
    return path
