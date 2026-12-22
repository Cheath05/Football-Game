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


def test_the_front_office_pages(api: TestClient) -> None:
    _start(api)
    books = api.get("/api/nfl/teams/kansas-city-chiefs/books").json()
    assert books["season"] == 2026 and books["cap"]["limit"] >= 301_200_000
    assert len(books["players"]) == books["roster"]["active"]
    assert len(books["picks"]) == 21
    assert api.get("/api/nfl/teams/ohio-state/books").status_code == 404
    star = books["players"][0]["player"]["id"]
    deal = api.get(f"/api/nfl/players/{star}/contract").json()
    assert deal["contract"]["hit"] == books["players"][0]["contract"]["hit"]
    assert [y["season"] for y in deal["years"]] == list(range(deal["contract"]["start"],
                                                              deal["contract"]["end"] + 1))
    team = api.get("/api/teams/kansas-city-chiefs").json()
    on_page = next(p for p in team["roster"] if p["id"] == star)
    assert on_page["contract"]["hit"] == deal["contract"]["hit"]
    page = api.get(f"/api/players/{star}").json()
    assert page["nfl_seasons"] == [] and page["nfl_honours"] == []
    college = api.get("/api/teams/ohio-state").json()["roster"][0]
    assert college["contract"] is None
    assert api.get(f"/api/nfl/players/{college['id']}/contract").json() is None
    assert api.get("/api/nfl/players/99999999/contract").status_code == 404
    agents = api.get("/api/nfl/free-agents").json()
    assert agents["total"] == sum(agents["counts"].values())
    position = agents["players"][0]["player"]["position"]
    few = api.get("/api/nfl/free-agents", params={"position": position}).json()
    assert few["total"] == agents["counts"][position]
    assert api.get("/api/nfl/draft").json()["year"] is None  # its order comes in March
    assert api.get("/api/nfl/draft", params={"year": 2030}).status_code == 404
    api.post("/api/career/advance", json={"to": "date", "date": "2026-09-08"})
    moves = api.get("/api/nfl/transactions", params={"everything": True}).json()
    assert moves["total"] >= len(moves["moves"]) > 0
    cuts = api.get("/api/nfl/transactions", params={"group": "cuts"}).json()
    assert all(m["kind"] in ("released", "waived") for m in cuts["moves"])
    assert api.get("/api/nfl/transactions", params={"group": "nonsense"}).status_code == 404
    former = api.get("/api/nfl/former").json()
    assert [s["key"] for s in former["schools"]] == [USER]


def test_every_page_answers_once_drafted_players_are_pros(api: TestClient) -> None:
    """After a draft and the rollover, the user's drafted players are pros under their old ids:
    every page that lists players still answers (Alumni and the Draft name their NFL clubs)."""
    _start(api)
    moved = api.post("/api/career/advance", json={"to": "next_season"})
    assert moved.status_code == 200, moved.text
    paths = api.get("/openapi.json").json()["paths"]
    plain = [p for p, how in sorted(paths.items()) if "get" in how and "{" not in p
             and not any(q.get("required") for q in how["get"].get("parameters", []))]
    assert len(plain) > 40
    for path in plain:
        got = api.get(path)
        assert got.status_code < 500, (path, got.text)
    picks = [p for r in api.get("/api/draft", params={"year": 2027}).json()["rounds"]
             for p in r["picks"]]
    assert len(picks) == 257 and all(p["nfl_team"]["level"] == "NFL" for p in picks)
    ours = {p["player"]["id"] for p in picks if p["team"] and p["team"]["key"] == USER}
    of_player = [p for p, how in sorted(paths.items()) if "get" in how
                 and p.count("{") == 1 and "{player_id}" in p]
    assert of_player
    for pid in [p["player"]["id"] for p in picks[:3]] + sorted(ours)[:2]:
        assert api.get(f"/api/players/{pid}").json()["years_pro"] == 0
        for path in of_player:
            got = api.get(path.replace("{player_id}", str(pid)))
            assert got.status_code < 500, (path, got.text)
    alumni = {a["player"]["id"]: a for a in api.get("/api/alumni").json()["alumni"]}
    assert ours
    for pid in ours & set(alumni):
        assert alumni[pid]["now"]["text"].startswith("NFL: ")
    former = api.get("/api/nfl/former").json()["players"]
    assert ours <= {p["player"]["id"] for p in former if p["yours"]}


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
