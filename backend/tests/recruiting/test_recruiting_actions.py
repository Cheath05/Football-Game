"""The user's week: the board, the contact plan within his hours, offers, visits, scouting and
the assistant; and what the pages read."""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.defs.recruiting import load_recruiting
from cfbcoach.persistence.schema import game, team
from cfbcoach.recruiting import actions, queries
from cfbcoach.recruiting.tables import recruit, recruit_interest, recruit_visit

RULES = load_recruiting().rules


def _ids(engine: Engine, n: int, offset: int = 100) -> list[int]:
    with engine.connect() as conn:
        return list(conn.execute(select(recruit.c.id).where(recruit.c.class_year == 2027)
                                 .order_by(recruit.c.national_rank).offset(offset)
                                 .limit(n)).scalars())


def test_a_new_career_has_its_class(career: Engine) -> None:
    with career.connect() as conn:
        out = queries.overview(conn)
        listed = queries.prospects(conn, stars=5)
    assert out["class_year"] == 2027 and out["signing_day"] == "2027-02-03"
    assert out["early_signing"] == {"start": "2026-12-02", "end": "2026-12-04"}
    assert out["period"] == "open" and out["next_step"] == "2026-07-05"
    assert out["hours"]["planned"] == 0 and out["hours"]["budget"] > 0
    assert out["scouting"]["left"] > 0 and out["class"]["commits"] == 0
    assert sum(out["needs"].values()) >= RULES.programs.class_min
    assert out["home_games"]  # official visits can be booked
    assert listed["total"] == 35 and len(listed["rows"]) == 35
    assert all(r["scouted"]["dev_trait"] is None for r in listed["rows"])


def test_board_plan_and_hours(career: Engine) -> None:
    a = RULES.actions
    first, second, *rest = _ids(career, 12)
    with career.connect() as conn:
        actions.set_board(conn, first, True)
        actions.set_plan(conn, first, a.calls.max, a.texts.max, True)
        board = queries.user_board(conn)
        with pytest.raises(CareerError, match="at most"):
            actions.set_plan(conn, second, a.calls.max + 1, 0, False)
        with pytest.raises(CareerError, match="hours"):  # coach visits to all: too many hours
            for rid in rest:
                actions.set_plan(conn, rid, a.calls.max, a.texts.max, True)
        over = queries.overview(conn)
        actions.set_board(conn, first, False)
        after = queries.user_board(conn)
        conn.commit()
    row = next(r for r in board["rows"] if r["prospect"]["id"] == first)
    assert row["plan"] == {"calls": a.calls.max, "texts": a.texts.max, "coach_visit": True}
    assert row["coach_visits_left"] == a.coach_visit.per_recruit
    assert over["hours"]["planned"] <= over["hours"]["budget"]
    assert first not in [r["prospect"]["id"] for r in after["rows"]]


def test_effort_raises_interest(career: Engine,
                                weeks: Callable[[Engine, int], list[Any]]) -> None:
    worked, ignored = _ids(career, 2, offset=40)
    with career.connect() as conn:
        actions.set_board(conn, ignored, True)
        actions.set_plan(conn, worked, 3, 5, True)
        before = {r: _interest(conn, r) for r in (worked, ignored)}
        conn.commit()
    weeks(career, 1)
    with career.connect() as conn:
        after = {r: _interest(conn, r) for r in (worked, ignored)}
        row = conn.execute(select(recruit_interest).where(
            recruit_interest.c.recruit_id == worked,
            recruit_interest.c.team_id == _user_id(conn))).one()
    assert after[worked] > before[worked]
    assert after[ignored] < before[ignored]  # no effort: it fades
    assert row.coach_visits == 1 and not row.coach_visit  # the coach visit was this week's
    assert row.knowledge > 0  # calls teach the staff about him


def _interest(conn: Any, rid: int) -> float:
    return float(conn.execute(select(recruit_interest.c.interest).where(
        recruit_interest.c.recruit_id == rid,
        recruit_interest.c.team_id == _user_id(conn))).scalar())


def _user_id(conn: Any) -> int:
    return int(conn.execute(select(team.c.id).where(
        team.c.key == read_career(conn).team)).scalar())


def test_offers_and_pulls(career: Engine) -> None:
    rid = _ids(career, 1)[0]
    with career.connect() as conn:
        actions.offer(conn, rid)
        page = queries.prospect(conn, rid)
        with pytest.raises(CareerError, match="no offer"):
            actions.pull_offer(conn, _ids(career, 1, offset=500)[0])
        actions.pull_offer(conn, rid)
        pulled = queries.prospect(conn, rid)
    assert page["on_board"] and any(o["team"]["key"] == "ohio-state" for o in page["offers"])
    assert page["factors"] is not None and page["appeal"] is not None
    assert not any(o["team"]["key"] == "ohio-state" for o in pulled["offers"])


def test_visits(career: Engine, weeks: Callable[[Engine, int], list[Any]]) -> None:
    official, unofficial = _ids(career, 2, offset=60)
    with career.connect() as conn:
        home = queries.overview(conn)["home_games"][0]["game_id"]
        with pytest.raises(CareerError, match="home games"):
            actions.schedule_visit(conn, official, "official", 999_999)
        actions.schedule_visit(conn, official, "official", home)
        with pytest.raises(CareerError, match="already"):
            actions.schedule_visit(conn, official, "official", home)
        actions.schedule_visit(conn, unofficial, "unofficial")
        conn.commit()
    weeks(career, 1)
    with career.connect() as conn:
        visits = {r.recruit_id: r for r in conn.execute(select(recruit_visit))
                  if r.recruit_id in (official, unofficial)}
        game_date = conn.execute(select(game.c.date).where(game.c.id == home)).scalar()
    assert visits[unofficial].status == "done" and visits[unofficial].boost > 0
    assert visits[official].status == "scheduled" and visits[official].date == game_date


def test_scouting_sharpens_the_view(career: Engine) -> None:
    rid = _ids(career, 1, offset=5)[0]
    s = RULES.scouting
    with career.connect() as conn:
        points = queries.overview(conn)["scouting"]["left"]
        before = queries.prospect(conn, rid)["scouted"]
        for _ in range(4):
            actions.scout(conn, rid)
        after = queries.prospect(conn, rid)["scouted"]
        true = conn.execute(select(recruit.c.overall, recruit.c.dev_trait)
                            .where(recruit.c.id == rid)).one()
        left = queries.overview(conn)["scouting"]["left"]
    width = before["overall"][1] - before["overall"][0]
    assert after["overall"][1] - after["overall"][0] < width
    assert after["overall"][0] <= true.overall <= after["overall"][1]
    assert after["dev_trait"] == true.dev_trait and before["dev_trait"] is None
    assert left == points - 4 * s.cost


def test_the_assistant(career: Engine, weeks: Callable[[Engine, int], list[Any]]) -> None:
    with career.connect() as conn:
        out = queries.assistant(conn)
        needs = queries.overview(conn)["needs"]
        actions.set_auto(conn, True)
        conn.commit()
    assert not out["auto"] and len(out["suggestions"]) == RULES.assistant.suggestions
    assert all(s["prospect"]["position"] in needs and s["prospect"]["status"] == "open"
               for s in out["suggestions"])
    weeks(career, 2)
    with career.connect() as conn:
        board = queries.user_board(conn)
        over = queries.overview(conn)
    assert over["auto"] and len(board["rows"]) > 20 and over["offers"]["open"] > 0


def test_class_and_rankings_pages(signed_class: Engine) -> None:
    with signed_class.connect() as conn:
        mine = queries.team_class(conn)
        table = queries.rankings(conn)
        other = queries.team_class(conn, "kent-state")
    assert mine["team"]["key"] == "ohio-state" and mine["recruits"]
    assert sum(mine["stars"].values()) == len(mine["recruits"])
    assert [r["rank"] for r in table["rows"]] == list(range(1, len(table["rows"]) + 1))
    points = [r["points"] for r in table["rows"]]
    assert points == sorted(points, reverse=True)
    assert other["rank"] is not None and other["rank"] > mine["rank"]
