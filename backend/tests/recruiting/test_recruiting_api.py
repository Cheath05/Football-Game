"""Recruiting's routes on a generated world with the fake simulator: they need a career, read the
class and board, and take the week's actions (bad ones are 422s with the reason)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.sim import Simulator


@pytest.fixture
def api(recruiting_world: Path, tmp_path: Path, fake_sim: Simulator) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", recruiting_world, sim=fake_sim)
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close()


def test_recruiting_needs_a_career(api: TestClient) -> None:
    assert api.get("/api/recruiting").status_code == 409


def test_the_recruiting_routes(api: TestClient) -> None:
    created = api.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                "team": "ohio-state", "coach": "Pat Smith"})
    assert created.status_code == 200, created.text
    over = api.get("/api/recruiting").json()
    assert over["class_year"] == 2027 and over["class"]["commits"] == 0
    assert over["contact"]["max_calls"] > 0 and over["contact"]["visit_hours"] > 0
    listed = api.get("/api/recruiting/prospects", params={"position": "QB", "limit": 5}).json()
    assert len(listed["rows"]) == 5 and all(r["position"] == "QB" for r in listed["rows"])
    rid = listed["rows"][0]["id"]
    texas = api.get("/api/recruiting/prospects", params={"state": "tx", "stars": 4}).json()
    assert texas["total"] > 0 and all(r["home_state"] == "TX" for r in texas["rows"])
    board = api.post("/api/recruiting/board", json={"recruit_id": rid}).json()
    assert [r["prospect"]["id"] for r in board["rows"]] == [rid]
    plan = api.post("/api/recruiting/plan", json={"recruit_id": rid, "calls": 2, "texts": 3})
    assert plan.status_code == 200 and plan.json()["rows"][0]["plan"]["calls"] == 2
    bad = api.post("/api/recruiting/plan", json={"recruit_id": rid, "calls": 99, "texts": 0})
    assert bad.status_code == 422 and "calls" in bad.json()["detail"]
    page = api.post("/api/recruiting/offers", json={"recruit_id": rid}).json()
    assert page["id"] == rid and page["offers"][0]["team"]["key"] == "ohio-state"
    assert page["offered"]
    assert set(page["factors"]) >= {"prestige", "proximity", "playing_time", "scheme_fit"}
    assert api.post("/api/recruiting/scout", json={"recruit_id": rid}).json()["knowledge"] > 0
    game = over["home_games"][0]["game_id"]
    visit = api.post("/api/recruiting/visits", json={"recruit_id": rid, "kind": "official",
                                                     "game_id": game})
    assert visit.status_code == 200 and visit.json()["visits"][0]["status"] == "scheduled"
    pulled = api.delete(f"/api/recruiting/offers/{rid}").json()
    assert pulled["offers"] == [] and not pulled["offered"]
    assert api.get("/api/recruiting/prospects/999999").status_code == 404
    helper = api.put("/api/recruiting/assistant", json={"auto": True}).json()
    assert helper["auto"] and helper["suggestions"]
    # To game week, then week 0: recruiting's July and August steps. A new career's seed is
    # random, and when the user plays in week 0 the first stop is his game day, before any
    # recruiting step: one more week then.
    for _ in range(4):
        assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
        ranks = api.get("/api/recruiting/rankings").json()
        if ranks["rows"]:
            break
    assert ranks["class_year"] == 2027 and ranks["rows"]
    mine = api.get("/api/recruiting/class").json()
    assert mine["team"]["key"] == "ohio-state"


def test_contact_top_targets_spends_the_week_on_the_best_chances(api: TestClient) -> None:
    created = api.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                "team": "ohio-state", "coach": "Pat Smith"})
    assert created.status_code == 200, created.text
    over = api.get("/api/recruiting").json()
    rules = over["rules"]
    assert rules["hours_base"] == 40 and rules["call_points"] > rules["text_points"] > 0
    assert set(rules["results"]) == {"big_win", "win", "loss", "big_loss"}
    rows = api.get("/api/recruiting/prospects", params={"limit": 30}).json()["rows"]
    for r in rows:
        assert api.post("/api/recruiting/board", json={"recruit_id": r["id"]}).status_code == 200
    offered = [r["id"] for r in rows[:3]]
    for rid in offered:
        assert api.post("/api/recruiting/offers", json={"recruit_id": rid}).status_code == 200
    board = api.post("/api/recruiting/plan/top").json()["rows"]
    over = api.get("/api/recruiting").json()
    assert 0 < over["hours"]["planned"] <= over["hours"]["budget"] + 1e-6
    planned = {r["prospect"]["id"]: r["plan"] for r in board}
    assert all(planned[rid]["calls"] == over["contact"]["max_calls"] for rid in offered)
    assert sum(1 for p in planned.values() if p["calls"] or p["texts"]) >= 10
    # More prospects than hours: some are left without contact this week.
    assert any(not (p["calls"] or p["texts"] or p["coach_visit"]) for p in planned.values())


def test_the_roster_plan_and_portal_assistant_routes(api: TestClient) -> None:
    created = api.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                "team": "ohio-state", "coach": "Pat Smith"})
    assert created.status_code == 200, created.text
    plan = api.get("/api/portal/plan").json()
    assert plan["next_season"] == plan["season"] + 1 and plan["positions"]
    assert plan["need"] == sum(p["need"] for p in plan["positions"])
    over = api.get("/api/recruiting").json()
    assert over["portal_needs"] == {p["position"]: p["from_portal"] for p in plan["positions"]
                                    if p["from_portal"]}
    advice = api.get("/api/portal/assistant").json()
    assert not advice["auto"] and advice["window"] == "before" and advice["targets"] == []
    assert all(k["reason"].startswith("Keep:") for k in advice["keep"])
    on = api.put("/api/portal/assistant", json={"auto": True}).json()
    assert on["auto"] and api.get("/api/portal/assistant").json()["auto"]
    assert api.put("/api/portal/assistant", json={"auto": "maybe"}).status_code == 422
