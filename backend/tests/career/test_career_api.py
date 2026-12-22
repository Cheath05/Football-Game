"""The career routes (docs/SEASON.md, "API") on a generated world with the fake simulator:
starting a career, advancing it with autosaves, the pages' reads, settings, the mistakes refused,
and the older career routes still working alongside."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import USER, FakeSim
from fastapi.testclient import TestClient

from cfbcoach.api.app import create_app
from cfbcoach.api.career import SEED_LIMIT
from cfbcoach.api.session import CareerSession

BRIEF = {"key", "school", "abbr", "nickname", "color_primary", "color_secondary", "level",
         "conference", "overall", "prestige"}


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def _new(api: TestClient, slot: int = 1, **body: object) -> dict[str, object]:
    response = api.post("/api/career/new", json={"slot": slot, "mode": "classic", "team": USER,
                                                 "coach": "Pat Smith", **body})
    assert response.status_code == 200, response.text
    result: dict[str, object] = response.json()
    return result


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/api/dashboard"), ("get", "/api/schedule"), ("get", "/api/scoreboard"),
    ("get", "/api/standings"), ("get", "/api/rankings"), ("get", "/api/games/1"),
    ("get", "/api/settings"), ("put", "/api/settings"), ("post", "/api/career/advance"),
])
def test_the_routes_need_a_career(api: TestClient, method: str, path: str) -> None:
    body = {"to": "week"} if "advance" in path else {"cfp_format": "12"}
    response = api.request(method, path, json=body if method != "get" else None)
    assert response.status_code == 409
    assert response.json()["detail"] == "no career loaded"


def test_openings_need_no_career(api: TestClient) -> None:
    response = api.get("/api/career/openings")
    assert response.status_code == 200
    openings = response.json()["openings"]
    assert len(openings) == 5 and all(set(o) == BRIEF for o in openings)
    assert all(o["level"] == "FBS" for o in openings)


def test_a_career_from_start_to_week_two(api: TestClient) -> None:
    started = _new(api)
    career = started["meta"]["career"]  # type: ignore[index]
    assert started["slot"] == 1 and career["school"] == "Ohio State"
    assert 0 <= career["seed"] < SEED_LIMIT and career["phase"] == "preseason"
    slots = api.get("/api/saves").json()["slots"]
    assert slots[0]["has_save"] and slots[0]["meta"]["career"]["coach"] == "Pat Smith"
    assert api.get("/api/career").json()["meta"]["career"]["team"] == USER

    step = api.post("/api/career/advance", json={"to": "week"}).json()
    assert (step["phase"], step["week"], step["weeks_played"]) == ("regular", 0, [])
    step = api.post("/api/career/advance", json={"to": "user_game"}).json()
    assert step["weeks_played"] and len(step["user_games"]) == 1
    line = step["user_games"][0]
    assert line["status"] == "final" and USER in (line["home"]["key"], line["away"]["key"])
    assert line["home"]["score"] is not None and set(line["home"]) == BRIEF | {"rank", "record",
                                                                                "score"}
    assert step["headlines"] and step["season_over"] is None
    assert api.get("/api/saves").json()["slots"][0]["has_autosave"]

    dash = api.get("/api/dashboard").json()
    assert dash["career"]["record"] in ("1-0 (0-0)", "0-1 (0-0)", "1-0 (1-0)", "0-1 (0-1)")
    assert dash["last_game"]["game_id"] == line["game_id"] and dash["next_game"]
    assert len(dash["top25"]) == 25 and dash["standings"]["conference"] == "big-ten"
    assert dash["news"][0]["kind"] in ("result", "ranking", "upset", "injury")

    schedule = api.get("/api/schedule").json()
    assert schedule["team"]["key"] == USER and len(schedule["games"]) == 12
    assert api.get("/api/schedule", params={"team": "nowhere"}).status_code == 404
    board = api.get("/api/scoreboard").json()
    assert board["week"] == line["week"] and board["games"]
    tables = api.get("/api/standings").json()["tables"]
    assert len(tables) == 11
    ranks = api.get("/api/rankings").json()
    assert ranks["poll"] == "ap" and len(ranks["rows"]) == 25
    assert api.get("/api/rankings", params={"poll": "cfp"}).json()["rows"] == []
    assert api.get("/api/rankings", params={"poll": "espn"}).status_code == 422
    report = api.get(f"/api/games/{line['game_id']}").json()
    assert report["fake"] is True  # the user's game: the report kept
    upcoming = dash["next_game"]["game_id"]
    assert api.get(f"/api/games/{upcoming}").status_code == 409  # not played yet
    assert api.get("/api/games/999999").status_code == 404

    assert api.get("/api/dashboard").json()["game_day"] is False  # played: the rest of the day
    step = api.post("/api/career/advance", json={"to": "week"}).json()
    # Continue: the day's other games, then on to the next game day. The career's seed is drawn
    # at random and sets the schedule: when a bye comes next (about 1 seed in 40), Continue stops
    # at the bye week's end first, and the next Continue stops on the game day.
    if step["game_day"] is None:
        assert not step["user_games"] and len(step["weeks_played"]) == 2  # his week, the bye
        step = api.post("/api/career/advance", json={"to": "week"}).json()
        assert step["weeks_played"] == []  # straight to the game day: nothing played
    waiting = step["game_day"]
    assert waiting and waiting["status"] == "scheduled" and not step["user_games"]
    stop = api.get("/api/dashboard").json()
    assert stop["game_day"] is True and stop["next_game"]["game_id"] == waiting["game_id"]
    step = api.post("/api/career/advance", json={"to": "user_game"}).json()  # Sim on game day
    assert [g["game_id"] for g in step["user_games"]] == [waiting["game_id"]]


def test_settings(api: TestClient) -> None:
    _new(api)
    classic = {"allow_firing": False, "mode": "classic"}
    assert api.get("/api/settings").json() == {"cfp_format": "auto", **classic}
    assert api.put("/api/settings", json={"cfp_format": "12"}).json() == {"cfp_format": "12",
                                                                         **classic}
    assert api.get("/api/settings").json() == {"cfp_format": "12", **classic}
    assert api.get("/api/career").json()["meta"]["career"]["settings"] == {
        "cfp_format": "12", "allow_firing": False, "quick_results": False, "nfl_team": None,
        "followed": []}
    fire = api.put("/api/settings", json={"cfp_format": "12", "allow_firing": True}).json()
    assert fire["allow_firing"] is True
    assert api.put("/api/settings", json={"cfp_format": "auto"}).json()["allow_firing"] is True
    assert api.put("/api/settings", json={"cfp_format": "16"}).status_code == 422


def test_starting_mistakes_are_refused(api: TestClient) -> None:
    def post(**body: object) -> int:
        payload = {"slot": 2, "mode": "classic", "team": USER, "coach": "Pat", **body}
        return api.post("/api/career/new", json=payload).status_code

    assert post(team="montana") == 422  # an FCS team
    assert post(team=None) == 422
    assert post(mode="coach", team=None, opening=USER) == 422  # not an opening
    assert post(slot=4) == 422
    assert post(coach="  ") == 422
    assert api.get("/api/saves").json()["slots"][1]["has_save"] is False  # still empty
    opening = api.get("/api/career/openings").json()["openings"][0]["key"]
    assert post(mode="coach", team=None, opening=opening) == 200
    assert post(mode="coach", team=None, opening=opening) == 400  # the slot is taken now
    assert api.get("/api/career").json()["meta"]["career"]["mode"] == "coach"


def test_save_and_load_keep_working(api: TestClient) -> None:
    _new(api)
    api.post("/api/career/advance", json={"to": "user_game"})
    before = api.get("/api/dashboard").json()
    assert api.post("/api/career/save").json() == {"ok": True}
    api.post("/api/career/advance", json={"to": "week"})
    assert api.post("/api/saves/1/load").json() == {"ok": True}  # back to the save
    after = api.get("/api/dashboard").json()
    assert after["career"] == before["career"]
    assert api.delete("/api/saves/1").json() == {"ok": True}
    assert api.get("/api/dashboard").status_code == 409


def test_conference_teams_carry_prestige(api: TestClient) -> None:
    conferences = api.get("/api/conferences").json()["conferences"]  # no career: the base world
    teams = {t["key"]: t for c in conferences for t in c["teams"]}
    assert 1 <= teams[USER]["prestige"] <= 100 and "prestige" in teams["montana"]


def test_poll_weeks_have_labels(api: TestClient) -> None:
    _new(api)
    assert api.get("/api/rankings").json()["week_labels"] == {"0": "Preseason"}
    api.post("/api/career/advance", json={"to": "regular_season_end"})
    labels = api.get("/api/rankings").json()["week_labels"]
    assert labels["0"] == "Preseason" and labels["5"] == "Week 5" and labels["14"] == "Week 14"
    api.post("/api/career/advance", json={"to": "season_end"})
    ranking = api.get("/api/rankings").json()
    assert ranking["week_labels"][str(ranking["week"])] == "Final"  # after the CFP final
    cfp = api.get("/api/rankings", params={"poll": "cfp"}).json()
    assert cfp["week_labels"]["10"] == "Week 10" and cfp["week"] == 15  # selection day


def test_postseason_history_and_the_next_season(api: TestClient) -> None:
    _new(api)
    early = api.get("/api/postseason").json()
    assert early["cfp"] is None and early["title_games"] == [] and early["bowls"] == []
    assert api.post("/api/career/advance", json={"to": "next_event"}).json()["weeks_played"] == []
    step = api.post("/api/career/advance", json={"to": "season_end"}).json()
    assert step["phase"] == "offseason" and step["week"] is None
    assert step["season_over"] == 2026 and step["game_day"] is None
    summary = api.get("/api/season-summary").json()
    assert summary["over"] and summary["season"] == 2026 and 2 <= len(summary["lines"]) <= 3
    assert summary["team"]["key"] == USER and summary["conference"]["place"] >= 1
    assert len(summary["conference"]["top"]) == 3 and summary["conference"]["champion"]
    assert len(summary["national"]["top10"]) == 10 and len(summary["national"]["cfp"]) == 12
    assert summary["national"]["final"]["status"] == "final"
    assert len(summary["champions"]["teams"]) == 10
    assert all(s for s in (summary["conference"]["summary"], summary["national"]["summary"],
                           summary["champions"]["summary"]))
    post = api.get("/api/postseason").json()
    assert post["cfp"]["teams"] == 12 and len(post["bowls"]) == 36
    assert post["champions"]["national"]["key"] == post["cfp"]["champion"]
    assert len(post["title_games"]) == 10 and post["fcs"]["champion"]
    game = post["cfp"]["rounds"][-1]["games"][0]
    assert game["game"]["status"] == "final" and len(game["teams"]) == 2
    past = api.get("/api/history").json()
    assert past["champions"][0]["season"] == 2026 and past["team"]["key"] == USER
    seasons = api.get(f"/api/teams/{USER}/seasons").json()
    assert seasons["seasons"][0]["season"] == 2026
    assert api.get("/api/teams/nowhere/seasons").status_code == 404
    rolled = api.post("/api/career/advance", json={"to": "next_season"}).json()
    assert rolled["phase"] == "preseason"
    assert api.get("/api/dashboard").json()["career"]["season"] == 2027
    assert api.get("/api/postseason", params={"season": 2026}).json()["cfp"]["champion"]
    assert api.get("/api/postseason").json()["season"] == 2027
