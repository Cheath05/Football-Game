"""Management extras: saved game plans, the program's alumni and favourites, a team's recent
moves and the news in sections. On a generated world with the fake simulator."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.news import section_of
from cfbcoach.persistence.schema import player, team

NEW = {"slot": 1, "mode": "classic", "team": USER, "coach": "Dale Pruitt"}


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close()


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
           ) -> Iterator[dict[str, Any]]:
    """A career played through a rollover: its alumni, moves and news."""
    session = CareerSession(tmp_path_factory.mktemp("manage") / "saves", generated_world,
                            sim=FakeSim())
    out: dict[str, Any] = {}
    with TestClient(create_app(session=session, frontend=None)) as client:
        with pytest.MonkeyPatch.context() as mp:  # (in a few random careers nobody has left yet)
            mp.setattr("cfbcoach.api.career.secrets.randbelow", lambda _limit: SEED)
            assert client.post("/api/career/new", json=NEW).status_code == 200
        for _ in range(4):  # to week 0, its games, the user's game day, then his game
            assert client.post("/api/career/advance", json={"to": "week"}).status_code == 200
        out["mid_alumni"] = client.get("/api/alumni").json()
        out["mid_news"] = client.get("/api/dashboard").json()["news"]
        assert client.post("/api/career/advance", json={"to": "next_season"}).status_code == 200
        out["alumni"] = client.get("/api/alumni").json()
        out["moves"] = client.get(f"/api/teams/{USER}/moves").json()
        out["news"] = client.get("/api/dashboard").json()["news"]
        out["client"] = client
        yield out
    session.close()


def test_routes_need_a_career(api: TestClient) -> None:
    for path in ("/api/scheme/plans", "/api/alumni", f"/api/teams/{USER}/moves"):
        assert api.get(path).status_code == 409, path


def test_saved_plans(api: TestClient) -> None:
    assert api.post("/api/career/new", json=NEW).status_code == 200
    assert api.get("/api/scheme/plans").json() == []
    first = api.put("/api/scheme", json={"offense": "air-raid", "defense": "4-3",
                                         "plan": {"tempo": 80, "blitz_rate": 20}}).json()
    assert first["plan"]["tempo"] == 80
    saved = api.post("/api/scheme/plans", json={"name": "  Fast   start ", "with_depth": False})
    assert saved.status_code == 200
    plans = saved.json()
    assert [p["name"] for p in plans] == ["Fast start"]
    assert plans[0]["sliders"] == 2 and not plans[0]["with_depth"]
    # Change everything, then load it back: the sliders it didn't set go back to the books'.
    api.put("/api/scheme", json={"offense": "spread-rpo", "defense": "3-4",
                                 "plan": {"tempo": 10, "run_pass": 90}})
    loaded = api.post(f"/api/scheme/plans/{plans[0]['id']}/load").json()
    s = loaded["scheme"]
    assert (s["offense"], s["defense"]) == ("air-raid", "4-3")
    assert s["plan"]["tempo"] == 80 and s["plan"]["blitz_rate"] == 20
    assert s["plan"]["run_pass"] is None and loaded["dropped"] == 0
    # The same name replaces it; bad names and a full list are refused.
    api.put("/api/scheme", json={"plan": {"tempo": 55}})
    again = api.post("/api/scheme/plans", json={"name": "Fast start"}).json()
    assert len(again) == 1 and again[0]["sliders"] == 2
    assert api.post("/api/scheme/plans", json={"name": "   "}).status_code == 422
    assert api.post("/api/scheme/plans", json={"name": "x" * 41}).status_code == 422
    for n in range(19):
        assert api.post("/api/scheme/plans", json={"name": f"Plan {n:02d}"}).status_code == 200
    full = api.post("/api/scheme/plans", json={"name": "One too many"})
    assert full.status_code == 422 and "20" in full.json()["detail"]
    assert api.post("/api/scheme/plans", json={"name": "Plan 00"}).status_code == 200
    gone = api.delete(f"/api/scheme/plans/{again[0]['id']}").json()
    assert len(gone) == 19 and "Fast start" not in {p["name"] for p in gone}
    assert api.post("/api/scheme/plans/999999/load").status_code == 422


def test_a_saved_depth_chart_drops_players_who_left(api: TestClient,
                                                    tmp_path: Path) -> None:
    assert api.post("/api/career/new", json=NEW).status_code == 200
    chart = api.get("/api/depth-chart").json()
    room = next(x for x in chart["positions"] if x["position"] == "QB")
    qbs = [p["id"] for p in room["players"]][:room["size"]]
    assert len(qbs) >= 2
    # The backup first, then save with the chart.
    order = [qbs[1], qbs[0], *qbs[2:]]
    assert api.put("/api/depth-chart", json={"chart": {"QB": order}}).status_code == 200
    plans = api.post("/api/scheme/plans", json={"name": "Backup starts",
                                                "with_depth": True}).json()
    assert plans[0]["with_depth"]
    assert api.post("/api/depth-chart/auto").status_code == 200
    # He leaves the team.
    session = api.app.state.session  # type: ignore[attr-defined]
    with session.write() as conn:
        conn.execute(update(player).where(player.c.id == qbs[1]).values(
            team_id=None, status="departed"))
    loaded = api.post(f"/api/scheme/plans/{plans[0]['id']}/load").json()
    assert loaded["dropped"] >= 1 and loaded["kept"] > 0
    after = api.get("/api/depth-chart").json()
    now = [p["id"] for p in next(x for x in after["positions"] if x["position"] == "QB")["players"]]
    assert now[0] == qbs[0] and qbs[1] not in now
    assert all(qbs[1] not in [p["id"] for p in x["players"]] for x in after["positions"])


def test_news_sections() -> None:
    conference = frozenset({2, 3})
    assert section_of("recruiting", None, 1, conference) == "recruiting"
    assert section_of("portal", 1, 1, conference) == "recruiting"
    assert section_of("result", 1, 1, conference) == "team"
    assert section_of("staff", 3, 1, conference) == "conference"
    assert section_of("upset", None, 1, conference) == "national"
    assert section_of("draft", 9, 1, conference) == "national"


def test_the_dashboard_news_has_sections(season: dict[str, Any]) -> None:
    for items in (season["mid_news"], season["news"]):
        assert items
        assert {n["section"] for n in items} <= {"team", "conference", "recruiting", "national",
                                              "nfl"}
        for section in {n["section"] for n in items}:
            assert sum(1 for n in items if n["section"] == section) <= 8
        dates = [n["date"] for n in items]
        assert dates == sorted(dates, reverse=True)
    assert any(n["section"] == "team" for n in season["mid_news"])


def test_the_alumni(season: dict[str, Any]) -> None:
    mid = season["mid_alumni"]
    assert mid["team"]["key"] == USER and mid["alumni"]
    assert all(a["games"] >= 1 and a["now"]["status"] == "roster" for a in mid["alumni"])
    after = season["alumni"]["alumni"]
    ids = {a["player"]["id"] for a in mid["alumni"]}
    assert ids <= {a["player"]["id"] for a in after}  # nobody drops off
    assert all(a["first_season"] == 2026 and a["line"] for a in after)
    assert {a["now"]["status"] for a in after} <= {"roster", "transferred", "drafted",
                                                   "declared", "graduated", "left", "nfl"}
    # Where he is now follows him: out of eligibility, or at another school.
    client: TestClient = season["client"]
    session = client.app.state.session  # type: ignore[attr-defined]
    first, second = after[0]["player"]["id"], after[1]["player"]["id"]
    with session.write() as conn:
        conn.execute(update(player).where(player.c.id == first).values(
            team_id=None, status="departed", last_season=2026))
        texas = conn.execute(select(team.c.id).where(team.c.key == "texas")).scalar_one()
        conn.execute(update(player).where(player.c.id == second).values(team_id=texas))
    now = {a["player"]["id"]: a["now"] for a in client.get("/api/alumni").json()["alumni"]}
    assert now[first]["status"] == "graduated"
    assert now[second]["status"] == "transferred" and now[second]["team"]["key"] == "texas"
    for a in after:
        if a["drafted"]:
            assert a["now"]["status"] in ("drafted", "nfl", "roster", "transferred")
            assert 1 <= a["drafted"]["round"] <= 7
    assert not any(a["favourite"] for a in after)


def test_favourites(season: dict[str, Any]) -> None:
    client: TestClient = season["client"]
    someone = season["alumni"]["alumni"][0]["player"]["id"]
    starred = client.put(f"/api/alumni/{someone}/favourite", json={"on": True}).json()
    assert [a["player"]["id"] for a in starred["alumni"] if a["favourite"]] == [someone]
    assert client.put(f"/api/alumni/{someone}/favourite", json={"on": True}).status_code == 200
    session = client.app.state.session  # type: ignore[attr-defined]
    with session.read() as conn:
        stranger = conn.execute(select(player.c.id).where(
            player.c.team_id.is_not(None), player.c.id.not_in(
                [a["player"]["id"] for a in starred["alumni"]])).limit(1)).scalar_one()
    refused = client.put(f"/api/alumni/{stranger}/favourite", json={"on": True})
    assert refused.status_code == 422
    off = client.put(f"/api/alumni/{someone}/favourite", json={"on": False}).json()
    assert not any(a["favourite"] for a in off["alumni"])


def test_a_teams_recent_moves(season: dict[str, Any]) -> None:
    out = season["moves"]
    assert out["team"]["key"] == USER
    moves = out["moves"]
    assert moves
    dates = [m["date"] for m in moves]
    assert dates == sorted(dates, reverse=True)
    assert {m["kind"] for m in moves} & {"transfer_out", "declared", "coach"}
    for m in moves:
        assert (m["player"] is None) == (m["kind"] == "coach")
        assert m["date"] <= "2027-07-01"  # nothing dated after today
    client: TestClient = season["client"]
    assert client.get("/api/teams/no-such-team/moves").status_code == 404
    # The user recruited nobody; an AI program signed a class.
    other = client.get("/api/teams/texas/moves").json()
    assert other["team"]["key"] == "texas"
    signed = [m for m in other["moves"] if m["kind"] == "signed"]
    assert signed and all(m["stars"] is not None and m["recruit_id"] for m in signed)
    assert all(m["player"]["id"] for m in signed)  # enrolled: his player page
    assert json.dumps(other)
