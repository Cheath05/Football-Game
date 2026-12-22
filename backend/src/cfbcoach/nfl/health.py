"""``cfbcoach nfl-health``: the NFL's front offices over a long career, played in a temporary save
(docs/NFL.md, N3): a season a row, whether every club was legal (roster sizes and the cap) at every
stage of the year, whether ratings hold their level, and whether contracts, trades, retirements and
the draft stay near real life. The report is data/reports/nfl-health-<n>.md (never committed).

``quick``: both leagues on the score model, for a fast look at the front offices alone.
"""

import statistics
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import Connection, func, select

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerSettings, read_career, write_career
from cfbcoach.career.new import start_career
from cfbcoach.core.paths import data_dir
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.careers import levels
from cfbcoach.nfl.office import PRACTICE, FrontOffice, money
from cfbcoach.nfl.season import records
from cfbcoach.nfl.tables import nfl_pick, nfl_transaction
from cfbcoach.nfl.teams import load_nfl_teams
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager
from cfbcoach.persistence.schema import champion, team
from cfbcoach.recruiting.actions import set_auto

GROUPS = {"QB": ("QB",), "RB": ("RB",), "WR/TE": ("WR", "TE"), "OL": ("OT", "OG", "C"),
          "DL": ("EDGE", "DT"), "LB": ("LB",), "DB": ("CB", "S")}


@dataclass
class Year:
    season: int
    problems: list[str] = field(default_factory=list)
    cap_used: tuple[float, float, float] = (0.0, 0.0, 0.0)  # least, mean, most (share of limit)
    dead: float = 0.0  # mean dead money, as a share of the cap
    overall: float = 0.0  # every player on a 53
    starters: dict[str, float] = field(default_factory=dict)
    age: float = 0.0
    ages: dict[str, float] = field(default_factory=dict)
    over_90: int = 0
    ratings_sd: float = 0.0  # the clubs' ratings' spread
    moves: Counter[str] = field(default_factory=Counter)
    top: dict[str, int] = field(default_factory=dict)  # the dearest deal a year by position
    first_round: float = 0.0  # the class's mean overall as rookies: round 1, and rounds 2-7
    later: float = 0.0
    undrafted: float = 0.0
    champion: str = "-"
    wins_sd: float = 0.0
    best: str = "-"
    worst: str = "-"
    seconds: dict[str, float] = field(default_factory=dict)


def _office(conn: Connection) -> FrontOffice:
    meta = read_career(conn)
    return FrontOffice.load(conn, seed=meta.seed, season=meta.season,
                            day=date.fromisoformat(meta.game_date),
                            teams=load_nfl_teams(conn, meta.season))


def illegal(office: FrontOffice) -> list[str]:
    """Clubs outside the rules as things stand: too many players, a practice squad too big, or over
    the cap; and in the season, too few to play."""
    r = office.defs.roster
    out = []
    for t in sorted(office.rosters):
        name = office.teams.by_id[t].abbr
        active = len(office.active(t))
        squad = sum(office.pros[i].slot == PRACTICE for i in office.rosters[t])
        if active > office.roster_limit():
            out.append(f"{name}: {active} players")
        if not office.offseason and active < 46:
            out.append(f"{name}: only {active} players")
        if squad > r.practice:
            out.append(f"{name}: {squad} on the practice squad")
        if office.room(t) < 0:
            out.append(f"{name}: {money(-office.room(t))} over the cap")
        for i in office.rosters[t]:
            if office.pros[i].contract is None:
                out.append(f"{name}: {office.pros[i].name} has no contract")
    return out


def _check(year: Year, conn: Connection, stage: str) -> FrontOffice:
    office = _office(conn)
    year.problems += [f"{stage}: {p}" for p in illegal(office)]
    return office


def health(*, world: Path, seed: int, seasons: int, quick: bool = False,
           log: Callable[[str], None] = print, keep: Path | None = None) -> list[Year]:
    out: list[Year] = []
    with tempfile.TemporaryDirectory(prefix="cfbcoach-nfl-") as tmp:
        engine = open_database(SaveManager(Path(tmp)).new_career(1, world))
        try:
            migrate(engine)
            check_schema(engine)
            with engine.connect() as conn:
                best: str = conn.execute(select(team.c.key).where(team.c.level == "FBS").order_by(
                    team.c.prestige.desc(), team.c.key).limit(1)).scalar_one()
                meta = start_career(conn, mode="classic", team=best, coach="Health", seed=seed,
                                    settings=CareerSettings(quick_results=quick))
                write_career(conn, meta)
                set_auto(conn, True)
                conn.commit()
            for _ in range(seasons):
                with engine.connect() as conn:
                    out.append(_season(conn, log))
            if keep is not None:
                with engine.connect() as conn:
                    conn.exec_driver_sql("VACUUM INTO ?", (str(keep),))
        finally:
            engine.dispose()
    return out


def _season(conn: Connection, log: Callable[[str], None]) -> Year:
    meta = read_career(conn)
    y = Year(meta.season)
    calendar = nfl_calendar(meta.season)

    def timed(name: str, to: str, until: date | None = None) -> None:
        began = time.process_time()
        advance(conn, to, until=until)  # type: ignore[arg-type]
        y.seconds[name] = time.process_time() - began

    _check(y, conn, "July")
    timed("to-september", "date", calendar.kickoff - timedelta(days=1))
    office = _check(y, conn, "cutdown")
    used = [office.used(t) / office.limit(t) for t in office.rosters]
    y.cap_used = (min(used), statistics.mean(used), max(used))
    y.dead = statistics.mean(office.dead[(office.year, t)] / office.defs.cap.cap(office.year)
                             for t in office.rosters)
    men = [p for t in office.rosters for p in office.active(t)]
    y.overall = statistics.mean(p.overall for p in men)
    y.age = statistics.mean(office.age(p) for p in men)
    y.ratings_sd = statistics.pstdev(t.overall or 0 for t in office.teams.by_id.values())
    y.over_90 = sum(p.overall >= 90 for p in men)
    by = levels(office)
    y.starters = {g: statistics.mean(by[p] for p in ps) for g, ps in GROUPS.items()}
    y.ages = {g: statistics.mean(office.age(p) for p in men if p.position in ps)
              for g, ps in GROUPS.items()}
    for p in sorted(men, key=lambda p: -(p.contract.average if p.contract else 0)):
        if p.contract is not None:
            y.top.setdefault(p.position, p.contract.average)
    rookies = {int(r.player_id): int(r.overall) for r in conn.execute(select(nfl_pick).where(
        nfl_pick.c.year == meta.season, nfl_pick.c.player_id.is_not(None)))}
    news = [p for p in office.pros.values() if p.years_pro == 0]
    if rookies:
        def mean(xs: list[int]) -> float:
            return statistics.mean(xs) if xs else 0.0

        y.first_round = mean([p.overall for p in news if rookies.get(p.id, 999) <= 32])
        y.later = mean([p.overall for p in news if 32 < rookies.get(p.id, 999) < 999])
        y.undrafted = mean([p.overall for p in news if p.id not in rookies])
    timed("to-december", "regular_season_end")
    _check(y, conn, "December")
    timed("to-january", "season_end")
    timed("offseason", "next_event")
    while read_career(conn).phase == "offseason" and advance(conn, "next_event") \
            and _office(conn).meta.get("drafted") != meta.season + 1:
        _check(y, conn, read_career(conn).game_date)
    _check(y, conn, "draft")
    timed("next-season", "next_season")
    tally = records(conn, meta.season, load_nfl_teams(conn, meta.season))
    wins = {k: int(v.split("-")[0]) for k, v in tally.items()}
    y.wins_sd = statistics.pstdev(wins.values())
    y.best, y.worst = max(tally.items(), key=lambda x: wins[x[0]])[1], min(
        tally.items(), key=lambda x: wins[x[0]])[1]
    y.champion = str(conn.execute(select(team.c.abbr).join(
        champion, champion.c.team_id == team.c.id).where(
        champion.c.season == meta.season, champion.c.kind == "nfl")).scalar() or "-")
    for kind, day, n in conn.execute(select(
            nfl_transaction.c.kind, nfl_transaction.c.date, func.count()).where(
            nfl_transaction.c.date >= f"{meta.season}-07-02",
            nfl_transaction.c.team_id.is_not(None),
            (nfl_transaction.c.kind != "traded") | (nfl_transaction.c.detail != ""))
            .group_by(nfl_transaction.c.kind, nfl_transaction.c.date)):
        y.moves["deadline" if kind == "traded" and day < f"{meta.season + 1}-01-01"
                else kind] += int(n)
    log(f"{y.season}: {len(y.problems)} problems, overall {y.overall:.1f}, age {y.age:.1f}, cap "
        f"{y.cap_used[1]:.0%}, champion {y.champion}")
    return y


def report(years: list[Year]) -> str:
    def table(head: list[str], rows: list[list[str]]) -> list[str]:
        return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
                *("| " + " | ".join(r) + " |" for r in rows), ""]

    lines = [f"# The NFL's front offices over {len(years)} seasons", ""]
    lines += table(["Season", "Illegal", "Cap used (least, mean, most)", "Dead", "Overall (53s)",
                    "Age", "90+", "Club ratings sd", "Champion", "Wins sd", "Best", "Worst"],
                   [[str(y.season), str(len(y.problems)),
                     " ".join(f"{v:.0%}" for v in y.cap_used), f"{y.dead:.1%}",
                     f"{y.overall:.1f}", f"{y.age:.1f}", str(y.over_90),
                     f"{y.ratings_sd:.1f}", y.champion,
                     f"{y.wins_sd:.1f}", y.best, y.worst] for y in years])
    lines += table(["Season", *(f"{g}" for g in GROUPS)],
                   [[str(y.season), *(f"{y.starters[g]:.1f} ({y.ages[g]:.1f})" for g in GROUPS)]
                    for y in years])
    kinds = ["retired", "resigned", "tagged", "option", "signed", "released", "waived", "claimed",
             "traded", "drafted", "undrafted", "deadline"]
    lines += table(["Season", *kinds, "Round 1", "Rounds 2-7", "Undrafted"],
                   [[str(y.season), *(str(y.moves[k]) for k in kinds), f"{y.first_round:.1f}",
                     f"{y.later:.1f}", f"{y.undrafted:.1f}"] for y in years])
    tops = ["QB", "EDGE", "WR", "DT", "CB", "OT", "C", "S", "RB", "OG", "LB", "TE", "K"]
    lines += table(["Season", *tops],
                   [[str(y.season), *(money(y.top.get(p, 0)) for p in tops)] for y in years])
    lines += table(["Season", *years[0].seconds], [
        [str(y.season), *(f"{v:.1f}" for v in y.seconds.values())] for y in years])
    problems = [f"- {y.season} {p}" for y in years for p in y.problems]
    return "\n".join([*lines, *(problems or ["Every club was legal at every check."])]) + "\n"


def write_report(years: list[Year]) -> Path:
    path = data_dir() / "reports" / f"nfl-health-{len(years)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report(years))
    return path
