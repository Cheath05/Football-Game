"""``cfbcoach sim-season``: a career's seasons played in a temporary save (postseason and
rollover included), timed and checked, with a report per season (data/reports/season-<year>.md,
never committed): scoring, the home edge, FBS against FCS, the spread of margins, unbeaten and
winless teams, the AP top 25, the conference leaders, how well team ratings predict wins, the
postseason, and the checks (138 FBS teams, the playoff's size, title games, bowls, rosters after
the rollover).

The budget is a whole regular season in ``BUDGET_SECONDS`` on the Mac (docs/SEASON.md).
"""

import math
import statistics
import tempfile
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import Connection, Float, cast, func, select, text

from cfbcoach.career import history, queries
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import start_career, world_season
from cfbcoach.career.polls import season_results
from cfbcoach.career.portal import portal_counts
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.core.paths import data_dir
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.money.finance import reserves_all
from cfbcoach.money.pay import cap
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager
from cfbcoach.persistence.schema import (
    finance,
    game,
    membership,
    player,
    player_pay,
    portal_entry,
    team,
)
from cfbcoach.recruiting.actions import set_auto
from cfbcoach.recruiting.checks import recruiting_checks
from cfbcoach.recruiting.tables import ENROLLED, SIGNED, recruit
from cfbcoach.world.leagues import college_player

BUDGET_SECONDS = 15.0
REAL = {"points": 26.2, "home_win": "about 57-60%", "fcs": "92-95%", "margin_sd": "15-16"}


TIERS = ("P4", "G6", "FCS")
TERCILES = ("top", "middle", "bottom")  # FBS programs by prestige


@dataclass
class Health:
    """One season of a long run, as health-<n>.md tabulates it."""

    season: int
    points: float = 0.0  # per team-game, FBS against FBS
    fbs_over_fcs: float = 0.0
    games_fcs: int = 0
    ratings: dict[str, float] = field(default_factory=dict)  # tier: the mean team rating
    rating_sd: float = 0.0  # FBS team ratings' spread
    prestige: dict[str, float] = field(default_factory=dict)  # tier: the mean prestige
    champion: str = "-"
    user_record: str = "-"
    # After the rollover into the next season: by prestige tercile.
    transfers: dict[str, tuple[int, float]] = field(default_factory=dict)  # signed, mean overall
    recruits: dict[str, tuple[float, float]] = field(default_factory=dict)  # stars, freshman ovr
    in_red: int = 0  # programs with negative reserves
    lowest: float = 0.0  # the lowest reserves, $M
    median: float = 0.0
    red_streak: int = 0  # the longest run of seasons any program has ended in the red
    regular_seconds: float = 0.0
    postseason_seconds: float = 0.0
    rollover_seconds: float = 0.0
    save_mb: float = 0.0  # the working save after the season (and its rollover)


@dataclass
class SimSeason:
    season: int
    team: str
    seed: int
    start_seconds: float  # the career's start, or the rollover into this season
    weeks: list[tuple[int, int, float]] = field(default_factory=list)  # week, games, seconds
    postseason_seconds: float = 0.0
    checks: list[tuple[str, bool, str]] = field(default_factory=list)  # name, passed, detail
    lines: list[str] = field(default_factory=list)  # the report, markdown
    report: Path | None = None
    health: "Health | None" = None  # M9: the world's health, for health-<n>.md

    @property
    def season_seconds(self) -> float:
        """The regular season's."""
        return sum(s for _, _, s in self.weeks)

    @property
    def within_budget(self) -> bool:
        return self.season_seconds <= BUDGET_SECONDS

    @property
    def passed(self) -> bool:
        return self.within_budget and all(ok for _, ok, _ in self.checks)


def sim_season(*, world: Path, seed: int, team: str | None = None, seasons: int = 1,
               log: Callable[[str], None] = print, keep: Path | None = None) -> list[SimSeason]:
    """Start a career from ``world`` in a temporary folder and play ``seasons`` whole seasons,
    postseason and rollover included, checking each (``season_checks``) and writing its report
    (data/reports/season-<year>.md). ``keep``: where to leave the finished save (vacuumed), to
    look into or profile."""
    runs: list[SimSeason] = []
    with tempfile.TemporaryDirectory(prefix="cfbcoach-sim-") as tmp:
        working = SaveManager(Path(tmp)).new_career(1, world)
        engine = open_database(working)
        try:
            migrate(engine)
            check_schema(engine)
            began = time.perf_counter()
            with engine.connect() as conn:
                chosen = team or _default_team(conn)
                meta = start_career(conn, mode="classic", team=chosen, coach="Sim Season",
                                    seed=seed)
                set_auto(conn, True)  # M7: the assistant recruits for the sim's team
                conn.commit()
            started = time.perf_counter() - began
            log(f"career started in {started:.2f}s: {meta.school}, seed {seed}")
            roster_checks: list[tuple[str, bool, str]] = []
            red: dict[int, int] = {}  # a program's current run of seasons in the red
            for n in range(seasons):
                with engine.connect() as conn:
                    year = read_career(conn).season
                    run = SimSeason(year, chosen, seed, started, checks=list(roster_checks))
                    advance(conn, "week")  # the preseason: to the first game week
                    while True:
                        began = time.perf_counter()
                        step = advance(conn, "week")
                        seconds = time.perf_counter() - began
                        for week in step.weeks_played:
                            games = _games_in(conn, year, week)
                            run.weeks.append((week, games, seconds))
                        if step.phase != "regular":
                            break
                    log(f"{year}: regular season {run.season_seconds:.1f}s")
                    run.lines = health_report(conn, run)
                    began = time.perf_counter()
                    advance(conn, "season_end")
                    run.postseason_seconds = time.perf_counter() - began
                    run.checks += season_checks(conn, year)
                    run.lines += postseason_report(conn, run)
                    run.health = season_health(conn, run)
                    log(f"{year}: postseason {run.postseason_seconds:.1f}s; checks "
                        f"{'PASS' if all(ok for _, ok, _ in run.checks) else 'FAIL'}")
                    runs.append(run)
                    assert run.health is not None
                    if n + 1 < seasons:
                        began = time.perf_counter()
                        advance(conn, "next_season")
                        started = time.perf_counter() - began
                        roster_checks = rollover_checks(conn, year + 1) + money_checks(conn, year)
                        roster_checks += recruiting_checks(conn, year + 1)  # M7
                        class_health(conn, run.health, red)
                        run.health.rollover_seconds = started
                        log(f"rollover to {year + 1} in {started:.1f}s")
                    else:
                        finance_health(conn, run.health, red)
                    run.health.save_mb = working.stat().st_size / 1e6
                    log(f"{year}: save {run.health.save_mb:.1f} MB")
            saved = Path(tmp) / "vacuumed.db"
            with engine.connect() as conn:
                conn.exec_driver_sql(f"VACUUM INTO '{saved}'")
            size = saved.stat().st_size / 1e6
            if keep is not None:
                keep.parent.mkdir(parents=True, exist_ok=True)
                saved.replace(keep)
            with engine.connect() as conn:
                tables = table_rows(conn)
        finally:
            engine.dispose()
    if seasons > 1:
        path = data_dir() / "reports" / f"health-{seasons}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(health_lines(runs, size, tables)) + "\n")
        log(f"health report {path}")
    for run in runs:
        path = data_dir() / "reports" / f"season-{run.season}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(run.lines) + "\n")
        run.report = path
    return runs


def season_checks(conn: Connection, year: int) -> list[tuple[str, bool, str]]:
    """The finished season against the rules it was played under."""
    out: list[tuple[str, bool, str]] = []
    fbs = conn.execute(select(func.count()).select_from(membership)
                       .join(team, team.c.id == membership.c.team_id)
                       .where(membership.c.season == year, team.c.level == "FBS")).scalar()
    out.append(("138 FBS teams", fbs == 138, f"{fbs}"))
    post = history.postseason(conn, year)
    want = 12 if year < 2027 else 24
    size = post["cfp"]["teams"] if post["cfp"] else 0
    out.append((f"a {want}-team playoff", size == want, f"{size} teams, champion "
                f"{post['cfp']['champion'] if post['cfp'] else None}"))
    titles = {g["home"]["conference"] for g in post["title_games"]}
    p4 = sorted(titles & {"acc", "big-ten", "big-12", "sec"})
    if year >= 2027:
        out.append(("no Power Four title games", not p4, ", ".join(p4) or "none"))
    else:
        out.append(("Power Four title games", len(p4) == 4, ", ".join(p4)))
    bowls = post["bowls"]
    lineup = len(load_postseason().bowls.lineup_for(year).bowls)
    wins: dict[str, int] = {}
    for r in conn.execute(select(game).where(game.c.season == year, game.c.kind != "bowl",
                                             game.c.kind != "cfp", game.c.status == "final")):
        winner = r.home_id if r.home_score > r.away_score else r.away_id
        wins[str(winner)] = wins.get(str(winner), 0) + 1
    ids = {r.key: str(r.id) for r in conn.execute(select(team.c.key, team.c.id))}
    short = [s["key"] for b in bowls for s in (b["home"], b["away"])
             if wins.get(ids[s["key"]], 0) < 6]
    out.append(("every bowl filled", len(bowls) == lineup, f"{len(bowls)} of {lineup}"))
    out.append(("bowl teams eligible (6 wins; 5-win fill-ins allowed)",
                all(wins.get(ids[k], 0) >= 5 for k in short),
                f"{len(short)} five-win fill-ins"))
    return out


def rollover_checks(conn: Connection, year: int) -> list[tuple[str, bool, str]]:
    """Rosters after the rollover into ``year``: within the limits, the floors kept, and nobody
    past his last season."""
    rules = load_world().roster
    rows = conn.execute(select(player.c.team_id, player.c.position, func.count())
                        .where(player.c.status == "active", player.c.team_id.is_not(None),
                               college_player())
                        .group_by(player.c.team_id, player.c.position)).all()
    size: dict[int, int] = {}
    below = 0
    for tid, position, n in rows:
        size[tid] = size.get(tid, 0) + n
        below += n < rules.floor[position]
    stale = conn.execute(select(func.count()).select_from(player).where(
        player.c.status == "active", player.c.last_season < year, college_player())).scalar()
    low, high = min(size.values()), max(size.values())
    return [(f"rosters within {rules.min_players}-{rules.max_players} after the rollover",
             rules.min_players <= low and high <= rules.max_players, f"{low}-{high}"),
            ("position floors kept", below == 0, f"{below} short"),
            ("5-in-5: nobody past his last season", stale == 0, f"{stale}")]


def money_checks(conn: Connection, done: int) -> list[tuple[str, bool, str]]:
    """After the rollover out of ``done``: its portal window (entry rate, transfers signed) and
    every program's money (the cap kept, reserves in a sane range, next season's books set)."""
    year = done + 1
    counts = portal_counts(conn, done)
    entered = sum(counts.values())
    # Of the players with eligibility left at the window: those still on FBS rosters (not this
    # year's freshmen) and those who left unsigned.
    returning = conn.execute(select(func.count()).select_from(player).join(
        team, team.c.id == player.c.team_id).where(
        team.c.level == "FBS", player.c.status == "active",
        player.c.enrolled_season < year)).scalar() or 0
    rate = entered / max(1, returning + counts.get("unsigned", 0))
    over = [t for t, total in conn.execute(
        select(player_pay.c.team_id, func.sum(player_pay.c.revenue_share))
        .where(player_pay.c.season == year).group_by(player_pay.c.team_id))
        if total > cap(year)]
    held = sorted(reserves_all(conn).values())
    middle = held[len(held) // 2] if held else 0
    books = conn.execute(select(func.count()).select_from(finance)
                         .where(finance.c.season == year)).scalar()
    return [("portal entrants 8-18% of FBS rosters", 0.08 <= rate <= 0.18,
             f"{entered} ({rate:.1%}); {counts.get('signed', 0)} signed, "
             f"{counts.get('unsigned', 0)} unsigned"),
            ("transfers signed", counts.get("signed", 0) > 0, f"{counts.get('signed', 0)}"),
            ("revenue share within the cap", not over, f"{len(over)} over"),
            ("reserves sane (median -$20M to $150M)", -2e9 <= middle <= 1.5e10,
             f"median ${middle / 1e8:.1f}M, low ${held[0] / 1e8:.1f}M, high "
             f"${held[-1] / 1e8:.1f}M" if held else "none"),
            ("next season's finances", books == 138, f"{books} programs")]


def postseason_report(conn: Connection, run: SimSeason) -> list[str]:
    post = history.postseason(conn, run.season)
    champs = post["champions"]
    lines = ["", "## Postseason", "",
             f"National champion: **{champs['national']['school'] if champs['national'] else '-'}**"
             f"; FCS champion: {champs['fcs']['school'] if champs['fcs'] else '-'}.", ""]
    if post["cfp"]:
        lines.append(f"CFP ({post['cfp']['format']}): " + ", ".join(
            f"{e['seed']}. {e['team']['school']}" for e in post["cfp"]["field"]))
    lines += ["", f"Title games {len(post['title_games'])}, bowls {len(post['bowls'])}; "
              f"postseason {run.postseason_seconds:.1f}s.", "", "## Checks", "",
              "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |"
              for name, ok, detail in run.checks]
    return lines


def _default_team(conn: Connection) -> str:
    """The FBS program with the highest prestige (its games keep full reports)."""
    teams = load_teams_info(conn, world_season(conn))
    return max((t for t in teams.by_key.values() if t.level == "FBS"),
               key=lambda t: (t.prestige, t.key)).key


def _games_in(conn: Connection, season: int, week: int) -> int:
    return int(conn.execute(select(func.count()).select_from(game).where(
        game.c.season == season, game.c.week == week, game.c.status == "final")).scalar() or 0)


def health_report(conn: Connection, run: SimSeason) -> list[str]:
    teams: Teams = load_teams_info(conn, run.season)
    results = season_results(conn, run.season, teams)
    level = {k: t.level for k, t in teams.by_key.items()}
    fbs_games = [r for r in results if level[r.home] == level[r.away] == "FBS"]
    mixed = [r for r in results if {level[r.home], level[r.away]} == {"FBS", "FCS"}]
    points = statistics.fmean([p for r in fbs_games for p in (r.home_points, r.away_points)]) \
        if fbs_games else 0.0
    at_home = [r for r in fbs_games if not r.neutral]
    home_win = sum(r.winner == r.home for r in at_home) / len(at_home) if at_home else 0.0
    fbs_win = sum(level[r.winner] == "FBS" for r in mixed) / len(mixed) if mixed else 0.0
    margins = [r.home_points - r.away_points for r in fbs_games]
    margin_sd = statistics.pstdev(margins) if margins else 0.0
    overtime = float(conn.execute(select(func.avg(cast(game.c.overtimes > 0, Float))).where(
        game.c.season == run.season, game.c.status == "final")).scalar() or 0.0)

    records: dict[str, list[int]] = {k: [0, 0] for k, t in teams.by_key.items()
                                     if t.level == "FBS"}
    for r in results:
        for key in (r.home, r.away):
            if key in records:
                records[key][0 if r.winner == key else 1] += 1
    unbeaten = sorted(k for k, (won, lost) in records.items() if lost == 0 and won > 0)
    winless = sorted(k for k, (won, lost) in records.items() if won == 0 and lost > 0)
    rated = [(float(rating), float(won)) for k, (won, _) in records.items()
             if (rating := teams.by_key[k].overall) is not None]
    correlation = _pearson([x for x, _ in rated], [y for _, y in rated])

    lines = [f"# Season health: {run.season} (seed {run.seed})", "",
             f"A career's regular season on the snap engine, {run.team}'s save, "
             f"{len(results)} games ({len(fbs_games)} FBS against FBS, {len(mixed)} FBS against "
             f"FCS, the rest FCS against FCS on the score model).", "",
             "## The games", "", "| Measure | This season | Real |", "|---|---|---|",
             f"| Points per team-game (FBS v FBS) | {points:.1f} | {REAL['points']} |",
             f"| Home win % (FBS v FBS, not neutral) | {home_win:.1%} | {REAL['home_win']} |",
             f"| FBS beats FCS | {fbs_win:.1%} | {REAL['fcs']} |",
             f"| Margin SD (FBS v FBS) | {margin_sd:.1f} | {REAL['margin_sd']} |",
             f"| Overtime games | {overtime:.1%} | 4-6% |",
             f"| Team rating against wins (Pearson r, FBS) | {correlation:.2f} | |", "",
             f"**Unbeaten ({len(unbeaten)}):** "
             + (", ".join(f"{teams.by_key[k].school} {records[k][0]}-0" for k in unbeaten)
                or "none"),
             "",
             f"**Winless ({len(winless)}):** "
             + (", ".join(f"{teams.by_key[k].school} 0-{records[k][1]}" for k in winless)
                or "none"), ""]

    ranking = queries.rankings(conn, run.season, None, "ap")
    lines += [f"## Final AP Top 25 (poll week {ranking['week']})", "",
              "| # | Team | Record | Points | 1st |", "|---|---|---|---|---|"]
    lines += [f"| {row['rank']} | {row['team']['school']} | {row['team']['record']} | "
              f"{row['points']} | {row['first_place']} |" for row in ranking["rows"]]
    standings = queries.standings(conn, run.season, None)
    lines += ["", "## Conference leaders", "", "| Conference | Leader | Conf | Overall |",
              "|---|---|---|---|"]
    for table in standings["tables"]:
        seen: set[str | None] = set()
        for row in table["rows"]:  # the first of the table, or of each division
            if row["division"] in seen:
                continue
            seen.add(row["division"])
            label = table["name"] + (f" ({row['division']})" if row["division"] else "")
            lines.append(f"| {label} | {row['team']['school']} | {row['conf_w']}-{row['conf_l']} "
                         f"| {row['w']}-{row['l']} |")
    budget = "PASS" if run.within_budget else "OVER"
    lines += ["", "## Time", "",
              f"Career start {run.start_seconds:.2f}s; the regular season "
              f"{run.season_seconds:.1f}s ({budget}: the budget is {BUDGET_SECONDS:.0f}s).", "",
              "| Week | Games | Seconds |", "|---|---|---|"]
    lines += [f"| {w} | {n} | {s:.2f} |" for w, n, s in run.weeks]
    return lines


def _pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0


# --- M9: the long run's health (data/reports/health-<n>.md) -----------------------------------


def season_health(conn: Connection, run: SimSeason) -> Health:
    """The finished season: scoring, FBS against FCS, the talent by tier, the champion."""
    teams = load_teams_info(conn, run.season)
    results = season_results(conn, run.season, teams)
    level = {k: t.level for k, t in teams.by_key.items()}
    fbs = [r for r in results if level[r.home] == level[r.away] == "FBS"]
    mixed = [r for r in results if {level[r.home], level[r.away]} == {"FBS", "FCS"}]
    h = Health(run.season)
    h.points = statistics.fmean([p for r in fbs for p in (r.home_points, r.away_points)]) \
        if fbs else 0.0
    h.games_fcs = len(mixed)
    h.fbs_over_fcs = sum(level[r.winner] == "FBS" for r in mixed) / len(mixed) if mixed else 0.0
    by_tier: dict[str, list[int]] = defaultdict(list)
    prestige: dict[str, list[int]] = defaultdict(list)
    for t in teams.by_key.values():
        if t.tier in TIERS and t.overall is not None:
            by_tier[t.tier].append(t.overall)
            prestige[t.tier].append(t.prestige)
    h.ratings = {k: statistics.fmean(v) for k, v in by_tier.items()}
    h.prestige = {k: statistics.fmean(v) for k, v in prestige.items()}
    fbs_ratings = [t.overall for t in teams.by_key.values()
                   if t.level == "FBS" and t.overall is not None]
    h.rating_sd = statistics.pstdev(fbs_ratings) if len(fbs_ratings) > 1 else 0.0
    national = history.postseason(conn, run.season)["champions"]["national"]
    h.champion = national["school"] if national else "-"
    won = lost = 0
    for r in results:
        if run.team in (r.home, r.away):
            won, lost = won + (r.winner == run.team), lost + (r.winner != run.team)
    h.user_record = f"{won}-{lost}"
    h.regular_seconds, h.postseason_seconds = run.season_seconds, run.postseason_seconds
    return h


def _terciles(conn: Connection) -> dict[int, str]:
    """FBS programs by prestige, in thirds."""
    ids = [int(row.id) for row in conn.execute(
        select(team.c.id).where(team.c.level == "FBS")
        .order_by(team.c.prestige.desc(), team.c.id))]
    third = math.ceil(len(ids) / 3)
    return {tid: TERCILES[min(2, n // third)] for n, tid in enumerate(ids)}


def class_health(conn: Connection, h: Health, red: dict[int, int]) -> None:
    """After the rollover out of ``h.season``: the transfers signed and the class enrolled, by
    the prestige of the program they joined; and every program's money."""
    year = h.season + 1
    third = _terciles(conn)
    moved: dict[str, list[int]] = defaultdict(list)
    for tid, overall in conn.execute(
            select(portal_entry.c.to_team_id, player.c.overall)
            .join(player, player.c.id == portal_entry.c.player_id)
            .where(portal_entry.c.season == h.season, portal_entry.c.status == "signed")):
        if tid in third:
            moved[third[tid]].append(int(overall))
    stars: dict[str, list[int]] = defaultdict(list)
    for tid, n in conn.execute(select(recruit.c.team_id, recruit.c.stars).where(
            recruit.c.class_year == year, recruit.c.status.in_((SIGNED, ENROLLED)),
            recruit.c.team_id.is_not(None))):
        if tid in third:
            stars[third[tid]].append(int(n))
    fresh: dict[str, list[int]] = defaultdict(list)
    for tid, overall in conn.execute(select(player.c.team_id, player.c.overall).where(
            player.c.status == "active", player.c.enrolled_season == year,
            player.c.team_id.is_not(None), college_player())):
        if tid in third:
            fresh[third[tid]].append(int(overall))
    h.transfers = {k: (len(moved[k]), statistics.fmean(moved[k]) if moved[k] else 0.0)
                   for k in TERCILES}
    h.recruits = {k: (statistics.fmean(stars[k]) if stars[k] else 0.0,
                      statistics.fmean(fresh[k]) if fresh[k] else 0.0) for k in TERCILES}
    finance_health(conn, h, red)


def finance_health(conn: Connection, h: Health, red: dict[int, int]) -> None:
    """Every program's reserves (ledger cents), and how long any has stayed in the red."""
    held = reserves_all(conn)
    for tid, cents in held.items():
        red[tid] = red.get(tid, 0) + 1 if cents < 0 else 0
    values = sorted(held.values())
    h.in_red = sum(v < 0 for v in values)
    h.lowest = values[0] / 1e8 if values else 0.0
    h.median = values[len(values) // 2] / 1e8 if values else 0.0
    h.red_streak = max(red.values(), default=0)


def table_rows(conn: Connection) -> list[tuple[str, int]]:
    """Every table's rows, the largest first: where a long career's save grows."""
    names = [str(row[0]) for row in conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"))]
    counts = [(n, int(conn.execute(text(f'SELECT count(*) FROM "{n}"')).scalar() or 0))
              for n in names]
    return sorted(counts, key=lambda c: -c[1])


def _drift(runs: Sequence[SimSeason], tier: str) -> float:
    rated = [r.health.ratings[tier] for r in runs if r.health and tier in r.health.ratings]
    return rated[-1] - rated[0] if len(rated) > 1 else 0.0


def health_lines(runs: Sequence[SimSeason], size: float,
                 tables: Sequence[tuple[str, int]]) -> list[str]:
    """health-<n>.md: the run's verdicts, then a table a season for each measure."""
    rows = [r.health for r in runs if r.health is not None]
    if not rows:
        return ["# World health", "", "No season finished."]
    champions = [h.champion for h in rows]
    drift = {k: _drift(runs, k) for k in TIERS}
    slowest = max(h.regular_seconds for h in rows)
    streak = max(h.red_streak for h in rows)
    verdicts = [
        ("talent by tier holds (mean rating within 3 of the first season)",
         all(abs(d) <= 3 for d in drift.values()),
         ", ".join(f"{k} {d:+.1f}" for k, d in drift.items())),
        ("scoring stays near 26 points (22-31 every season)",
         all(22 <= h.points <= 31 for h in rows),
         f"{min(h.points for h in rows):.1f}-{max(h.points for h in rows):.1f}"),
        ("FBS beats FCS 85-98%", all(0.85 <= h.fbs_over_fcs <= 0.98 for h in rows),
         f"{min(h.fbs_over_fcs for h in rows):.0%}-{max(h.fbs_over_fcs for h in rows):.0%}"),
        ("champions vary (no team more than 40% of titles)",
         max(champions.count(c) for c in champions) <= max(1, 0.4 * len(champions)),
         f"{len(set(champions))} different in {len(champions)}"),
        ("no program sinks for good (reserves above -$15M every season)",
         all(h.lowest >= -15 for h in rows),
         f"lowest ${min(h.lowest for h in rows):.1f}M; longest run in the red {streak}"),
        ("the save under 60 MB", size < 60, f"{size:.1f} MB (vacuumed)"),
        (f"each regular season within {BUDGET_SECONDS:.0f}s", slowest <= BUDGET_SECONDS,
         f"slowest {slowest:.1f}s"),
    ]
    first, last = rows[0].season, rows[-1].season
    lines = [f"# World health: {len(rows)} seasons ({first}-{last}, seed {runs[0].seed})", "",
             f"`cfbcoach sim-season --seasons {len(runs)}` on the real world, {runs[0].team}'s "
             "save with the assistant recruiting. The checks of each season are in "
             "season-<year>.md.", "", "## Verdicts", "", "| Check | Result | Detail |",
             "|---|---|---|"]
    lines += [f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |"
              for name, ok, detail in verdicts]
    lines += ["", "## Games and talent", "",
              "Team ratings and prestige are the tier's mean after the season (independents "
              "left out).", "",
              "| Season | Points | FBS beats FCS | P4 | G6 | FCS | FBS SD | Prestige P4 / G6 "
              "| Champion | User |", "|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {h.season} | {h.points:.1f} | {h.fbs_over_fcs:.0%} ({h.games_fcs}) | "
              + " | ".join(f"{h.ratings.get(k, 0):.1f}" for k in TIERS)
              + f" | {h.rating_sd:.1f} | {h.prestige.get('P4', 0):.0f} / "
              f"{h.prestige.get('G6', 0):.0f} | {h.champion} | {h.user_record} |" for h in rows]
    lines += ["", "## Transfers and recruits by prestige", "",
              "After the rollover out of each season: transfers signed (how many, their mean "
              "overall), the signed class's mean stars and the freshmen's mean overall, by the "
              "prestige third of the FBS program they joined.", "",
              "| Season | Transfers top | middle | bottom | Stars top | middle | bottom "
              "| Freshmen top | middle | bottom |", "|---|---|---|---|---|---|---|---|---|---|"]
    for h in rows:
        if not h.transfers:
            continue
        lines.append(f"| {h.season} | "
                     + " | ".join(f"{n} ({o:.1f})" for n, o in
                                  (h.transfers[k] for k in TERCILES)) + " | "
                     + " | ".join(f"{h.recruits[k][0]:.2f}" for k in TERCILES) + " | "
                     + " | ".join(f"{h.recruits[k][1]:.1f}" for k in TERCILES) + " |")
    lines += ["", "## Money", "", "Reserves after each season's rollover (the last, after its "
              "postseason).", "",
              "| Season | In the red | Lowest | Median | Longest run in the red |",
              "|---|---|---|---|---|"]
    lines += [f"| {h.season} | {h.in_red} | ${h.lowest:.1f}M | ${h.median:.1f}M | "
              f"{h.red_streak} |" for h in rows]
    lines += ["", "## Time and size", "",
              "| Season | Regular season | Postseason | Rollover | Working save |",
              "|---|---|---|---|---|"]
    lines += [f"| {h.season} | {h.regular_seconds:.1f}s | {h.postseason_seconds:.1f}s | "
              f"{h.rollover_seconds:.1f}s | {h.save_mb:.1f} MB |" for h in rows]
    lines += ["", f"The save after {len(rows)} seasons: {size:.1f} MB vacuumed. Largest tables "
              "(rows):", "", "| Table | Rows |", "|---|---|"]
    lines += [f"| {name} | {n:,} |" for name, n in tables[:15]]
    return lines
