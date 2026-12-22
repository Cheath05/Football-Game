"""The NFL pages' API (N2b): /api/nfl/*, the Leaders page's NFL leaders, quick results' NFL
choice, Home's NFL news section, and a save from before the NFL gaining it when it loads."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import USER, FakeSim
from fastapi.testclient import TestClient

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def _start(api: TestClient) -> None:
    started = api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                "coach": "Pat Smith"})
    assert started.status_code == 200, started.text


def test_the_nfl_pages(api: TestClient) -> None:
    assert api.get("/api/nfl/scoreboard").status_code == 409  # no career
    _start(api)
    before = api.get("/api/nfl/around").json()
    assert before["results"] == [] and before["next_date"] == "2026-09-09"
    assert api.get("/api/nfl/scoreboard").json()["week"] == 1
    for _ in range(12):
        api.post("/api/career/advance", json={"to": "week"})
        board = api.get("/api/nfl/scoreboard").json()
        if any(g["status"] == "final" for g in board["games"]):
            break
    played = [g for g in board["games"] if g["status"] == "final"]
    assert played
    game = api.get(f"/api/nfl/games/{played[0]['game_id']}").json()
    assert game["league"] == "nfl" and game["home"]["level"] == "NFL"
    assert game["players"]["home"]["passing"]
    unplayed = [g for g in board["games"] if g["status"] != "final"]
    if unplayed:
        assert api.get(f"/api/nfl/games/{unplayed[0]['game_id']}").status_code == 409
    assert api.get("/api/nfl/games/999999").status_code == 404
    standings = api.get("/api/nfl/standings").json()
    assert [c["name"] for c in standings["conferences"]] == ["AFC", "NFC"]
    assert len(standings["power"]) == 32
    picture = api.get("/api/nfl/playoffs").json()
    assert picture["provisional"] and len(picture["seeds"]["afc"]) == 7
    assert picture["super_bowl"]["name"] == "Super Bowl LXI"
    team = api.get("/api/nfl/teams/kansas-city-chiefs").json()
    assert len([g for g in team["games"] if g["kind"] == "regular"]) == 17
    assert api.get("/api/nfl/teams/ohio-state").status_code == 404
    assert api.get("/api/nfl/leaders").json()["categories"]
    assert api.get("/api/nfl/awards").json()["awards"] == []
    around = api.get("/api/nfl/around").json()
    assert around["results"] and len(around["power"]) == 5
    news = api.get("/api/dashboard").json()["news"]
    assert all(n["section"] in {"team", "conference", "recruiting", "national", "nfl"}
               for n in news)


def test_quick_results_offer_the_nfl(api: TestClient) -> None:
    _start(api)
    quick = api.get("/api/settings/quick-results").json()
    assert quick["conferences"][-1]["key"] == "nfl"
    saved = api.put("/api/settings/quick-results", json={"on": True, "followed": ["nfl"]})
    assert saved.status_code == 200 and saved.json()["followed"] == ["nfl"]


def test_a_save_from_before_the_nfl_gains_it_on_load(generated_world: Path, college_world: Path,
                                                     tmp_path: Path) -> None:
    old = CareerSession(tmp_path / "saves", college_world, sim=FakeSim())
    with TestClient(create_app(session=old, frontend=None)) as client:
        _start(client)
        assert client.get("/api/nfl/standings").status_code == 404  # no NFL in that world
        assert client.get("/api/nfl/around").json() is None
    old.close_all()
    new = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=new, frontend=None)) as client:
        new.load(1)
        board = client.get("/api/nfl/scoreboard").json()
        assert board["week"] == 1 and len(board["games"]) == 16
    new.close_all()
