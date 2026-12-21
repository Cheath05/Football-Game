"""The weekly flow: Home's to-do card, the scouting report, the summary after a game and undoing
the last sim. On a generated world with the fake simulator; saves in temporary folders only."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import USER, FakeSim
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.scout_report import _suggestions
from cfbcoach.career.sim import Played
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.weekly import ScoutingDef, ScoutRuleDef, load_weekly
from cfbcoach.persistence.schema import depth_chart, player_state, team

NEW = {"slot": 1, "mode": "classic", "team": USER, "coach": "Dale Pruitt"}


class ReportingSim(FakeSim):
    """The fake simulator, its stored reports carrying their injuries as the engine's do."""

    def play(self, home: object, away: object, **kwargs: Any) -> Played:
        played = super().play(home, away, **kwargs)
        if played.report is None:
            return played
        return replace(played, report={**played.report, "injuries": list(played.injuries)})


@pytest.fixture
def session(generated_world: Path, tmp_path: Path) -> Iterator[CareerSession]:
    s = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    yield s
    s.close()


@pytest.fixture
def api(session: CareerSession) -> Iterator[TestClient]:
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client


def _to_game_week(api: TestClient) -> dict[str, Any]:
    """On to the week of the user's first game: the dashboard there."""
    assert api.post("/api/career/new", json=NEW).status_code == 200
    for _ in range(4):
        d: dict[str, Any] = api.get("/api/dashboard").json()
        if d["next_game"] and d["career"]["phase"] == "regular" \
                and d["next_game"]["week"] == d["career"]["week"]:
            return d
        assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
    raise AssertionError("never reached a game week")


def _keys(api: TestClient) -> list[str]:
    return [i["key"] for i in api.get("/api/todo").json()["items"]]


@pytest.mark.parametrize("path", ["/api/todo", "/api/scouting", "/api/undo",
                                  "/api/games/1/summary"])
def test_the_routes_need_a_career(api: TestClient, path: str) -> None:
    assert api.get(path).status_code == 409


# --- The to-do card -------------------------------------------------------------------------------


def test_depth_holes_and_injured_starters(api: TestClient, session: CareerSession) -> None:
    _to_game_week(api)
    chart = api.get("/api/depth-chart").json()
    qbs = next(p for p in chart["positions"] if p["position"] == "QB")["players"]
    assert all(not k.startswith(("hole-", "injured-")) for k in _keys(api))
    with session.write() as conn:  # the starting QB hurt; a backup behind him
        conn.execute(insert(player_state).values(player_id=qbs[0]["id"], injury="ankle sprain",
                                                 injury_weeks=3))
    items = api.get("/api/todo").json()["items"]
    hurt = next(i for i in items if i["key"] == f"injured-QB-{qbs[0]['id']}")
    assert hurt["kind"] == "injury" and "out 3 weeks" in hurt["detail"]
    assert hurt["link"] == {"to": "/roster", "search": {"view": "depth"}}
    # Only him on the chart: now a hole, which says it all
    assert api.put("/api/depth-chart", json={"chart": {"QB": [qbs[0]["id"]]}}).status_code == 200
    keys = _keys(api)
    assert "hole-QB" in keys and not any(k.startswith("injured-QB") for k in keys)
    # The season over: no game to set the chart for, so no depth items
    assert api.post("/api/career/advance", json={"to": "season_end"}).status_code == 200
    assert not any(k.startswith(("hole-", "injured-")) for k in _keys(api))


def test_the_game_plan_item(api: TestClient) -> None:
    d = _to_game_week(api)
    items = api.get("/api/todo").json()["items"]
    plan = next(i for i in items if i["key"] == "plan")
    assert plan["action"] == "plan_checked" and plan["link"]["to"] == "/playbook"
    opponent = d["next_game"]["away" if d["next_game"]["home"]["key"] == USER else "home"]
    assert opponent["school"] in plan["title"]
    after = api.post("/api/todo/plan-checked").json()
    assert "plan" not in [i["key"] for i in after["items"]]
    # Changing the plan counts too; after the game it's wanted again for the next one
    api.post("/api/career/advance", json={"to": "user_game"})
    api.post("/api/career/advance", json={"to": "week"})
    nxt = api.get("/api/dashboard").json()["next_game"]
    if nxt is not None and nxt["week"] == api.get("/api/dashboard").json()["career"]["week"]:
        assert "plan" in _keys(api)
        assert api.put("/api/scheme", json={"plan": {"tempo": 60}}).status_code == 200
        assert "plan" not in _keys(api)


def test_recruiting_items(api: TestClient) -> None:
    _to_game_week(api)
    keys = _keys(api)
    recruiting = api.get("/api/recruiting").json()
    if recruiting["board"]["count"] == 0:
        assert "board-empty" in keys
    if recruiting["scouting"]["left"] >= recruiting["scouting"]["cost"]:
        assert "scouting" in keys
    # The assistant running the board: no recruiting items
    assert api.put("/api/recruiting/assistant", json={"auto": True}).status_code == 200
    kinds = {i["kind"] for i in api.get("/api/todo").json()["items"]}
    assert not kinds & {"recruiting", "deadline"}


# --- The scouting report --------------------------------------------------------------------------


def test_the_scouting_report(api: TestClient, session: CareerSession) -> None:
    d = _to_game_week(api)
    report = api.get("/api/scouting").json()
    game = d["next_game"]
    assert report["game"]["game_id"] == game["game_id"]
    them = game["away"] if game["home"]["key"] == USER else game["home"]
    assert report["opponent"]["key"] == them["key"]
    cfg = load_weekly().scouting
    assert len(report["players"]) <= cfg.top_players
    assert report["players"] or them["level"] == "FCS"  # FCS rosters aren't real players
    overalls = [p["overall"] for p in report["players"]]
    assert overalls == sorted(overalls, reverse=True)
    assert 1 <= len(report["suggestions"]) <= cfg.suggestions
    # An FBS opponent later on: its playbooks' tendencies and its best players
    fbs = next(g for g in api.get("/api/schedule").json()["games"]
               if g["home"]["level"] == g["away"]["level"] == "FBS" and g["status"] == "scheduled")
    later = api.get(f"/api/scouting?game_id={fbs['game_id']}").json()
    offense = {line["key"]: line["value"] for line in later["offense"]}
    assert {"playbook", "pass_share", "formations", "concepts"} <= set(offense)
    assert {line["key"] for line in later["defense"]} >= {"blitz_share", "coverages"}
    assert later["players"] and later["suggestions"][0]["text"]
    # by id, the same; someone else's game is refused
    assert api.get(f"/api/scouting?game_id={game['game_id']}").json() == report
    with session.read() as conn:
        teams = load_teams_info(conn, d["career"]["season"])
        user_id = teams.by_key[USER].id
        other = int(conn.execute(select(team.c.id).where(team.c.id != user_id)).scalar() or 0)
    sched = api.get(f"/api/schedule?team={teams.by_id[other].key}").json()["games"]
    foreign = [g for g in sched if USER not in (g["home"]["key"], g["away"]["key"])]
    assert api.get(f"/api/scouting?game_id={foreign[0]['game_id']}").status_code == 422


def test_tips_follow_the_rules() -> None:
    base = load_weekly().scouting
    rules = (ScoutRuleDef(metric="blitz_share", above=30, coach="OC", text="Blitz {value}%"),
             ScoutRuleDef(metric="pass_share", below=40, coach="DC", text="Run {value}"),
             ScoutRuleDef(metric="sacks_per_game", above=2, coach="OC", text="Sacks {value}"),
             ScoutRuleDef(metric="tempo", above=60, coach="OC", text="Fast"))
    cfg = ScoutingDef(**{**base.model_dump(), "rules": rules, "suggestions": 3, "per_coach": 2})

    class _Empty:
        def execute(self, *_a: object) -> list[object]:
            return []

    class _User:
        id = 1

    tips = _suggestions(_Empty(), _User(), {"blitz_share": 41, "pass_share": 35,  # type: ignore[arg-type]
                                            "sacks_per_game": 3.25, "tempo": 80}, cfg)
    assert [t["text"] for t in tips] == ["Blitz 41%", "Run 35", "Sacks 3.2"]  # 2 OC at most
    quiet = _suggestions(_Empty(), _User(), {"blitz_share": 10}, cfg)  # type: ignore[arg-type]
    assert [t["text"] for t in quiet] == [base.quiet]
    with pytest.raises(ValueError):
        ScoutRuleDef(metric="x", coach="OC", text="neither bound")


# --- The summary after a game ---------------------------------------------------------------------


def test_the_game_summary(generated_world: Path, tmp_path: Path) -> None:
    sim = ReportingSim()
    session = CareerSession(tmp_path / "saves", generated_world, sim=sim)
    with TestClient(create_app(session=session, frontend=None)) as api:
        d = _to_game_week(api)
        game = d["next_game"]
        assert api.get(f"/api/games/{game['game_id']}/summary").status_code == 409  # unplayed
        qb = next(p for p in api.get("/api/depth-chart").json()["positions"]
                  if p["position"] == "QB")["players"][0]["id"]
        sim.injuries[USER] = (qb, 2)
        step = api.post("/api/career/advance", json={"to": "user_game"}).json()
        played = step["user_games"][0]
        s = api.get(f"/api/games/{played['game_id']}/summary").json()
        mine = played["home"] if played["home"]["key"] == USER else played["away"]
        theirs = played["away"] if mine is played["home"] else played["home"]
        assert s["score"] == f"{mine['score']}-{theirs['score']}"
        assert s["result"] == ("W" if mine["score"] > theirs["score"] else "L")
        assert s["player_of_game"] is not None and s["player_of_game"]["line"]
        assert len(s["key_stats"]) == load_weekly().postgame.key_stats_shown
        assert s["ranking"]["status"] in {"pending", "unranked", "entered", "left", "up", "down",
                                          "same"}
        assert s["ranking"]["text"]
        [hurt] = s["injuries"]
        assert hurt["player"]["id"] == qb and hurt["weeks"] == 2 and "2 weeks" in hurt["text"]
        # Once the week's poll is out, the ranking is known
        api.post("/api/career/advance", json={"to": "week"})
        later = api.get(f"/api/games/{played['game_id']}/summary").json()
        assert later["ranking"]["status"] != "pending"
        others = [g for g in api.get("/api/scoreboard").json()["games"]
                  if USER not in (g["home"]["key"], g["away"]["key"]) and g["status"] == "final"]
        if others:
            assert api.get(f"/api/games/{others[0]['game_id']}/summary").status_code == 422
    session.close()


# --- Undo last sim --------------------------------------------------------------------------------


def test_undo_last_sim(api: TestClient, session: CareerSession, tmp_path: Path) -> None:
    assert api.post("/api/career/new", json=NEW).status_code == 200
    state = api.get("/api/undo").json()
    assert state["available"] is False and state["reason"]
    before = api.get("/api/dashboard").json()["career"]
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
    after = api.get("/api/dashboard").json()["career"]
    assert after["game_date"] != before["game_date"]
    state = api.get("/api/undo").json()
    assert state["available"] and state["date"] == before["game_date"]
    assert list((tmp_path / "saves" / "slot_1").glob("presim/presim-*.sqlite"))
    # Not while a game is watched live
    session.hold_live("watching")
    assert api.get("/api/undo").json()["reason"].startswith("a game is being watched")
    assert api.post("/api/undo").status_code == 409
    session.release_live("watching")
    assert api.post("/api/undo").status_code == 200
    back = api.get("/api/dashboard").json()["career"]
    assert back["game_date"] == before["game_date"] and back["phase"] == before["phase"]
    assert api.get("/api/undo").json()["available"] is False  # one kept: nothing further back
    assert api.post("/api/undo").status_code == 404
    # The autosave agrees with the restored career, and the game goes on from there
    assert api.post("/api/saves/1/load?autosave=true").status_code == 200
    assert api.get("/api/dashboard").json()["career"]["game_date"] == before["game_date"]
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
    assert api.get("/api/dashboard").json()["career"]["game_date"] == after["game_date"]


def test_loading_a_manual_save_forgets_the_backups(api: TestClient) -> None:
    assert api.post("/api/career/new", json=NEW).status_code == 200
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
    assert api.get("/api/undo").json()["available"]
    assert api.post("/api/saves/1/load").status_code == 200
    assert api.get("/api/undo").json()["available"] is False


def test_a_depth_chart_without_holes_has_no_items(api: TestClient,
                                                  session: CareerSession) -> None:
    _to_game_week(api)
    with session.read() as conn:
        assert conn.execute(select(depth_chart.c.position)).first() is not None
    assert not [k for k in _keys(api) if k.startswith("hole-")]
