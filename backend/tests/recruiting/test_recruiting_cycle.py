"""The recruiting cycle on a generated world: AI classes by prestige (top programs land the
five-stars), the class cap and the roster limit, signing closes the class, and the same seed gives
the same cycle."""

import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy import Engine, func, select

from cfbcoach.defs.loader import load_world
from cfbcoach.defs.recruiting import load_recruiting
from cfbcoach.persistence.schema import news, player, team
from cfbcoach.recruiting.queries import rankings
from cfbcoach.recruiting.tables import recruit, recruit_event, recruit_interest, recruit_offer


def _classes(engine: Engine) -> tuple[list[dict[str, Any]], dict[str, int]]:
    with engine.connect() as conn:
        rows = rankings(conn, 2027)["rows"]
        prestige = {r.key: int(r.prestige) for r in conn.execute(
            select(team.c.key, team.c.prestige).where(team.c.level == "FBS"))}
    return rows, prestige


def _pearson(xs: list[float], ys: list[float]) -> float:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return float(sxy / (sxx * syy) ** 0.5)


def test_ai_class_quality_follows_prestige(signed_class: Engine) -> None:
    rows, prestige = _classes(signed_class)
    assert len(rows) >= 130  # nearly every FBS program signs a class
    points = {r["team"]["key"]: r["points"] for r in rows}
    keys = sorted(points)
    assert _pearson([prestige[k] for k in keys], [points[k] for k in keys]) > 0.7
    by_prestige = sorted(prestige, key=lambda k: (-prestige[k], k))
    top = statistics.fmean(points.get(k, 0.0) for k in by_prestige[:10])
    bottom = statistics.fmean(points.get(k, 0.0) for k in by_prestige[-30:])
    assert top > 2.5 * bottom
    # Top programs land the five-stars.
    five = Counter[str]()
    for r in rows:
        five[r["team"]["key"]] += r["five"]
    landed = sum(five.values())
    assert landed >= 30
    assert sum(five[k] for k in by_prestige[:20]) / landed >= 0.8
    assert all(five[k] == 0 for k in by_prestige[-60:])


def test_classes_keep_to_the_cap_and_the_roster_limit(signed_class: Engine) -> None:
    cap = load_recruiting().rules.programs.class_cap
    limit = load_world().roster.max_players
    with signed_class.connect() as conn:
        signed: dict[int, int] = dict(conn.execute(select(recruit.c.team_id, func.count()).where(
            recruit.c.class_year == 2027, recruit.c.status == "signed")
            .group_by(recruit.c.team_id)).all())
        returning: dict[int, int] = dict(conn.execute(select(player.c.team_id, func.count()).where(
            player.c.status == "active", player.c.team_id.is_not(None),
            player.c.last_season > 2026).group_by(player.c.team_id)).all())
    assert signed and max(signed.values()) <= cap
    assert all(returning.get(t, 0) + n <= limit for t, n in signed.items())
    assert statistics.fmean(signed.values()) >= 17


def test_signing_day_closes_the_class(signed_class: Engine) -> None:
    with signed_class.connect() as conn:
        status: Counter[str] = Counter(conn.execute(select(recruit.c.status)
                                      .where(recruit.c.class_year == 2027)).scalars())
        offers: Counter[str] = Counter(conn.execute(select(recruit_offer.c.status)).scalars())
        events: Counter[str] = Counter(conn.execute(select(recruit_event.c.kind)).scalars())
        stories = conn.execute(select(func.count()).select_from(news)
                               .where(news.c.kind == "recruiting")).scalar()
        unsigned_teams = conn.execute(select(func.count()).select_from(recruit).where(
            recruit.c.status == "signed", recruit.c.team_id.is_(None))).scalar()
    assert set(status) == {"signed", "gone"} and status["signed"] > 2400
    assert "open" not in offers and offers["accepted"] >= status["signed"] - 400
    assert events["sign"] == status["signed"] and events["commit"] > 0
    assert events["flip"] + events["decommit"] > 0  # the cycle has its drama
    assert stories and unsigned_teams == 0


def test_the_users_class_comes_from_the_assistant(signed_class: Engine) -> None:
    rows, prestige = _classes(signed_class)
    mine = next(r for r in rows if r["team"]["key"] == "ohio-state")
    assert mine["signed"] >= 15 and mine["rank"] <= 25


def _snapshot(engine: Engine) -> tuple[list[Any], list[Any]]:
    with engine.connect() as conn:
        recruits = conn.execute(select(recruit.c.key, recruit.c.status, recruit.c.team_id,
                                       recruit.c.readiness).order_by(recruit.c.key)).all()
        interest = conn.execute(select(recruit_interest.c.recruit_id, recruit_interest.c.team_id,
                                       recruit_interest.c.interest)
                                .order_by(recruit_interest.c.recruit_id,
                                          recruit_interest.c.team_id)).all()
    return [tuple(r) for r in recruits], [tuple(r) for r in interest]


def test_the_same_seed_gives_the_same_cycle(new_career: Callable[..., Engine],
                                            weeks: Callable[[Engine, int], list[Any]]) -> None:
    a, b = new_career(), new_career()
    weeks(a, 8)
    weeks(b, 4)  # in two runs: the same as in one
    weeks(b, 8)
    assert _snapshot(a) == _snapshot(b)
    committed: defaultdict[int, int] = defaultdict(int)
    for _, status, tid, _ in _snapshot(a)[0]:
        if status == "committed":
            committed[tid] += 1
    assert committed  # eight weeks in, prospects have committed
