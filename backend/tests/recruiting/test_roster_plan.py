"""The roster plan (career/rosterplan.py) and the portal assistant (career/portal_assistant.py):
the plan counts returners less likely departures, adds the class, and splits the needs between
the portal and high school; the recruiting assistant's needs come from it; the portal assistant
keeps whom the plan needs within its budget, with reasons, and acts only when switched on."""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import Engine, select

from cfbcoach.career import portal_assistant
from cfbcoach.career.loop import career_calendar
from cfbcoach.career.meta import read_career
from cfbcoach.career.rosterplan import cached, planned, reserved, roster_plan
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.money import load_money
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.money.pay import cap
from cfbcoach.persistence.schema import portal_offer
from cfbcoach.recruiting import cycle


def test_the_plan_counts_returners_less_departures_and_adds_the_class(career: Engine) -> None:
    cfg = load_money().plan
    with career.connect() as conn:
        meta = read_career(conn)
        plan = roster_plan(conn, meta, load_teams_info(conn, meta.season))
        assert plan["next_season"] == meta.season + 1
        assert [p["position"] for p in plan["positions"]] == list(POSITION_KEYS)
        for p in plan["positions"]:
            for x in p["returning"]:
                assert x["seasons_left"] >= 1 and 0 <= x["leave"] <= 1
                assert x["counted"] == (x["leave"] < cfg.leaving)
                assert x["leave"] >= max(x["draft"], x["portal"]) - 1e-9
            counted = sum(1 for x in p["returning"] if x["counted"]) + len(p["transfers"])
            assert p["counted"] == counted
            assert p["need"] == max(0, p["ideal"] - p["projected"])
            assert p["from_high_school"] == max(0, p["need"] - p["from_portal"])
            assert p["from_portal"] <= p["starters"]
            assert sum(1 for x in p["returning"] if x["starter"]) <= p["starters"]
        assert plan["leaving"] == sum(1 for p in plan["positions"] for x in p["returning"]
                                      if not x["counted"])


def test_the_recruiting_needs_come_from_the_plan(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        kept = cached(conn, meta.season)  # the career's start worked it out
        assert kept is not None
        plan = roster_plan(conn, meta, load_teams_info(conn, meta.season))
        assert kept["planned"] == planned(plan) and kept["from_portal"] == reserved(plan)
        board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                                 auto=False)
        me = board.user
        assert me.planned == planned(plan) and me.reserved == reserved(plan)
        # The class's size: the target roster less the players counted on.
        target = board.defs.rules.programs.target_roster - sum(planned(plan).values())
        assert me.target(board.defs) == max(board.defs.rules.programs.class_min,
                                            min(me.cap(board.defs), target))
        needs = me.needs(board.defs)
        assert sum(needs.values()) == me.target(board.defs)  # the class is empty
        gaps = {p["position"]: p["ideal"] - p["counted"] - p["from_portal"]
                for p in plan["positions"]}
        if sum(max(0, g) for g in gaps.values()) <= me.target(board.defs):
            assert all(needs.get(pos, 0) >= g for pos, g in gaps.items() if g > 0)


def test_the_portal_assistant_suggests_with_reasons_and_acts_when_on(career: Engine) -> None:
    cfg = load_money().plan
    with career.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        today = date.fromisoformat(meta.game_date)
        off = portal_assistant.advice(conn, meta, teams, today)
        assert not off["auto"] and off["window"] == "before"
        assert off["retention_used"] <= off["retention_budget"] == \
            round(cap(meta.season + 1) * cfg.retain_budget)
        assert all(k["reason"].startswith("Keep:") and k["revenue_share"] >= 0
                   for k in off["keep"])
        assert all(x["reason"] for x in off["let_go"])
        # Nobody who'd start next season is let go for depth (a weak starter is still kept).
        plan = roster_plan(conn, meta, teams)
        starters = {p["position"]: p["starters"] for p in plan["positions"]}
        for x in off["let_go"]:
            if x["reason"].startswith("Let go: ") and " ahead of him" in x["reason"]:
                assert int(x["reason"].split()[2]) >= starters[x["position"]], x
        assert all(not k["offered"] for k in off["keep"])
        opens = career_calendar(meta).portal.start
        user_id = teams.by_key[meta.team].id

        def retention() -> list[Any]:
            return list(conn.execute(select(portal_offer).where(
                portal_offer.c.team_id == user_id, portal_offer.c.kind == "retention")))

        # Off, it only suggests.
        assert portal_assistant.before_window(conn, meta, teams, opens) == 0
        assert retention() == []
        portal_assistant.set_auto(conn, True)
        made = portal_assistant.before_window(conn, meta, teams, opens)
        rows = retention()
        assert made == len(rows) == len(off["keep"])
        assert sum(int(r.revenue_share) for r in rows) <= off["retention_budget"]
        on = portal_assistant.advice(conn, meta, teams, opens - timedelta(days=1))
        assert on["auto"] and all(k["offered"] for k in on["keep"])


def test_the_portal_assistant_keeps_chasing_through_the_decision_rounds(career: Engine) -> None:
    # After the window closes, entrants still deciding can be offered until the last round:
    # the assistant keeps chasing them, by the same rules.
    from cfbcoach.career import portal
    from cfbcoach.career.news import NewsDesk

    with career.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        span = career_calendar(meta).portal
        portal.open_window(conn, meta, teams, span.start, NewsDesk(conn, meta.season))
        rounds = portal.round_dates(span.start)
        late = [d for d in rounds if d > span.end]
        assert late, "the decision rounds run past the window"
        day = late[0]
        assert portal.window_state(conn, meta, day)["state"] == "deciding"
        during = portal_assistant.advice(conn, meta, teams, span.end)
        after = portal_assistant.advice(conn, meta, teams, day)
        assert after["window"] == "deciding"
        assert [t["id"] for t in after["targets"]] == [t["id"] for t in during["targets"]]
        assert after["targets"], "the plan has places to fill from the portal"
        assert portal_assistant.each_round(conn, meta, teams, day) == 0  # off: suggests only
        portal_assistant.set_auto(conn, True)
        made = portal_assistant.each_round(conn, meta, teams, day)
        user_id = teams.by_key[meta.team].id
        offered = {int(r.player_id) for r in conn.execute(select(portal_offer).where(
            portal_offer.c.team_id == user_id, portal_offer.c.kind == "transfer"))}
        assert made == len(offered) > 0
        assert offered <= {t["id"] for t in after["targets"]}
