"""``cfbcoach sim-season``'s recruiting checks after a rollover: the freshmen came from recruiting
(walk-ons only filled gaps), no class went past the cap, and the best classes went to the best
programs (class points follow prestige; the five-stars go to the top 25)."""

import statistics

from sqlalchemy import Connection, func, select

from cfbcoach.defs.recruiting import load_recruiting
from cfbcoach.persistence.schema import player, team
from cfbcoach.recruiting.queries import class_points
from cfbcoach.recruiting.tables import ENROLLED, recruit
from cfbcoach.world.leagues import college_player


def recruiting_checks(conn: Connection, year: int) -> list[tuple[str, bool, str]]:
    """The class that enrolled at ``year``'s start."""
    rules = load_recruiting().rules
    enrolled = int(conn.execute(select(func.count()).select_from(recruit).where(
        recruit.c.class_year == year, recruit.c.status == ENROLLED)).scalar() or 0)
    walk_ons = int(conn.execute(select(func.count()).select_from(player).where(
        player.c.enrolled_season == year, player.c.source == "generated",
        college_player())).scalar() or 0)
    prestige = {int(r.id): int(r.prestige) for r in conn.execute(
        select(team.c.id, team.c.prestige).where(team.c.level == "FBS"))}
    ratings: dict[int, list[float | None]] = {t: [] for t in prestige}
    five: dict[int, int] = dict.fromkeys(prestige, 0)
    for tid, rating, stars in conn.execute(select(recruit.c.team_id, recruit.c.rating,
                                                  recruit.c.stars).where(
            recruit.c.class_year == year, recruit.c.status == ENROLLED)):
        ratings[int(tid)].append(rating)
        five[int(tid)] += stars == 5
    sizes = [len(v) for v in ratings.values()]
    points = {t: class_points(v) for t, v in ratings.items()}
    keys = sorted(prestige)
    r = _pearson([float(prestige[k]) for k in keys], [points[k] for k in keys])
    top = sorted(keys, key=lambda k: (-prestige[k], k))[:25]
    landed = sum(five.values())
    share = sum(five[k] for k in top) / landed if landed else 0.0
    return [
        ("freshmen from recruiting", enrolled > 0 and walk_ons < enrolled / 4,
         f"{enrolled} signees enrolled, {walk_ons} walk-ons"),
        (f"classes within the cap ({rules.programs.class_cap})",
         max(sizes, default=0) <= rules.programs.class_cap,
         f"{min(sizes, default=0)}-{max(sizes, default=0)}, "
         f"mean {statistics.fmean(sizes) if sizes else 0:.1f}"),
        ("top classes to top programs", r > 0.6 and share >= 0.75,
         f"prestige v class points r = {r:.2f}; {share:.0%} of {landed} five-stars to the "
         "top 25"),
    ]


def _pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else 0.0
