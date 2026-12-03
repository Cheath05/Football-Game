"""A calibration batch summed up against its targets (data/config/calibration/game_targets.yaml):
each stat's value and band, the extras, and how often the better-rated team wins by the gap in
team rating. Written to ``data/reports/calibration-<games>.md`` (git-ignored) by
``cfbcoach calibrate``.
"""

import statistics
from dataclasses import dataclass
from pathlib import Path

from cfbcoach.calibration.batch import Batch, GameRecord, TargetsDef
from cfbcoach.core.paths import data_dir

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
    more = extras(batch)
    bands = [Row(k, b.label, values[k], b.low, b.high, b.real) for k, b in targets.bands.items()]
    extra = [Row(k, b.label, more[k], b.low, b.high, b.real) for k, b in targets.extras.items()
             if k != "fbs_beat_fcs" or batch.fcs]
    return bands, extra


def lines(batch: Batch, targets: TargetsDef) -> list[str]:
    bands, extra = rows(batch, targets)
    n = len(batch.games)
    snaps = sum(g.snaps for g in batch.games + batch.fcs)
    played = len(batch.games) + len(batch.fcs)
    out = [f"{n} FBS games ({len(batch.fcs)} against FCS), seed {batch.seed}: "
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
    md = [f"# Engine calibration: {len(batch.games)} games", "",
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
    path = data_dir() / "reports" / f"calibration-{len(batch.games)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return path
