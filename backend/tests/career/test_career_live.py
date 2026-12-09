"""Watching games live through the API (docs/LIVE.md): POST /api/live and the game's WebSocket,
for an exhibition, the user's career game (stored when it ends, the career busy while it's open,
``advance`` then playing the rest of the week) and a stored game watched again."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, open_copy
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.sim import EngineSim


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=EngineSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def _until(ws: WebSocketTestSession, kind: str) -> list[dict[str, Any]]:
    out = []
    while True:
        m = ws.receive_json()
        out.append(m)
        if m["type"] == kind:
            return out


def test_an_exhibition_over_the_socket(api: TestClient) -> None:
    assert api.post("/api/live", json={}).status_code == 422
    assert api.post("/api/live", json={"replay": 1, "game_id": 2}).status_code == 422
    started = api.post("/api/live", json={"exhibition": {"home": "georgia", "away": "kent-state",
                                                         "seed": 7}, "user_side": "home"})
    assert started.status_code == 200, started.text
    live_id = started.json()["live_id"]
    with api.websocket_connect(f"/api/live/{live_id}/ws") as ws:
        init = ws.receive_json()
        assert init["type"] == "init" and init["user_side"] == "home"
        assert init["home"]["key"] == "georgia" and init["state"]["snap"] == 0
        ws.send_json({"type": "caller", "offense": "user", "defense": "ai"})
        ws.send_json({"type": "next"})
        answer = _until(ws, "done")
        assert any(m["type"] == "play" and m["anim"] for m in answer)
        assert all("tempo" in m for m in answer if m["type"] == "play")
        ws.send_json({"type": "timeout", "side": "away"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "mode", "mode": "highlights"})
        for _ in range(6):
            ws.send_json({"type": "next"})
            answer = _until(ws, "done")
            decision = [m for m in answer if m["type"] == "decision"]
            if decision and "offense" in decision[0]["need"]:
                pick = decision[0]["offense"]["playbook"][0]
                ws.send_json({"type": "call", "offense": {"play": pick["key"],
                                                          "formation": pick["formation"]}})
        ws.send_json({"type": "finish"})
        end = _until(ws, "end")[-1]
        assert end["game_id"] is None and end["report"]["home"]["key"] == "georgia"
        assert isinstance(end["report"]["commands"], list)
    with api.websocket_connect(f"/api/live/{live_id}/ws") as ws:  # back again: it has ended
        assert [ws.receive_json()["type"], ws.receive_json()["type"]] == ["init", "end"]
    with api.websocket_connect("/api/live/nothing/ws") as ws:
        assert ws.receive_json()["type"] == "error"


def test_the_users_game_watched_and_stored(api: TestClient) -> None:
    new = api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                            "coach": "Pat Smith"})
    assert new.status_code == 200, new.text
    for _ in range(3):  # to the week of the user's next game
        step = api.post("/api/career/advance", json={"to": "week"}).json()
        upcoming = api.get("/api/dashboard").json()["next_game"]
        if step["week"] == upcoming["week"]:
            break
    game_id = upcoming["game_id"]
    week = upcoming["week"]
    assert api.post("/api/live", json={"game_id": 999999}).status_code == 400
    started = api.post("/api/live", json={"game_id": game_id})
    assert started.status_code == 200, started.text
    assert api.get("/api/health").json()["in_use"] is True
    # the career is held while its game is watched
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 409
    assert api.post("/api/saves/1/load").status_code == 409
    assert api.delete("/api/saves/1").status_code == 409
    assert api.post("/api/career/new", json={"slot": 2, "mode": "classic", "team": USER,
                                             "coach": "Pat Smith"}).status_code == 409
    with api.websocket_connect(f"/api/live/{started.json()['live_id']}/ws") as ws:
        init = ws.receive_json()
        assert init["user_side"] in ("home", "away")
        for _ in range(3):
            ws.send_json({"type": "next"})
            _until(ws, "done")
        ws.send_json({"type": "finish"})
        end = _until(ws, "end")[-1]
    assert end["game_id"] == game_id
    assert api.get("/api/health").json()["in_use"] is False
    stored = api.get(f"/api/games/{game_id}").json()
    assert stored["home"]["score"] == end["report"]["home"]["score"]
    assert stored["commands"] == [] and stored["watchable"] is True and "live_setup" not in stored
    dash = api.get("/api/dashboard").json()
    assert dash["last_game"]["game_id"] == game_id
    assert dash["news"][0]["kind"] in ("result", "injury")
    # advance plays the rest of the week, and not the user's game again
    step = api.post("/api/career/advance", json={"to": "week"}).json()
    assert week in step["weeks_played"] and game_id not in [g["game_id"] for g in
                                                           step["user_games"]]
    board = api.get("/api/scoreboard", params={"week": week}).json()
    assert board["games"] and all(g["status"] == "final" for g in board["games"])
    assert api.get(f"/api/games/{game_id}").json()["home"]["score"] == stored["home"]["score"]
    assert api.post("/api/live", json={"game_id": game_id}).status_code == 400  # played
    # watched again: the same game
    again = api.post("/api/live", json={"replay": game_id})
    assert again.status_code == 200, again.text
    with api.websocket_connect(f"/api/live/{again.json()['live_id']}/ws") as ws:
        init = ws.receive_json()
        assert init["user_side"] is None
        ws.send_json({"type": "call", "offense": {"play": "power"}})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "finish"})
        replayed = _until(ws, "end")[-1]
    assert replayed["game_id"] is None
    assert replayed["report"]["plays"] == end["report"]["plays"]


def test_watched_is_the_game_advance_plays(generated_world: Path, tmp_path: Path) -> None:
    """The user's game watched live (no commands) and stored is the game ``advance`` would have
    played: the same score, and the same record after the week."""
    from sqlalchemy import select

    from cfbcoach.career import live as career_live
    from cfbcoach.career.loop import advance
    from cfbcoach.career.meta import read_career
    from cfbcoach.career.new import start_career
    from cfbcoach.live.session import LiveGame
    from cfbcoach.persistence.schema import game

    results = []
    for watched in (False, True):
        engine = open_copy(generated_world, tmp_path / f"saves-{watched}")
        sim = EngineSim()
        with engine.connect() as conn:
            start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=sim)
            conn.commit()
            advance(conn, "week", sim=sim)
            for _ in range(3):  # to the week of the user's next game
                meta = read_career(conn)
                gid = _users_next(conn, meta)
                try:
                    started = career_live.start(conn, gid, sim)
                    break
                except career_live.LiveCareerError:
                    advance(conn, "week", sim=sim)
            if watched:
                def store(report: dict[str, Any], s: Any = started, g: int = gid) -> int:
                    career_live.finish(conn, s, report)
                    return g

                live = LiveGame("t", started.setup, user_side=started.user_side, on_end=store)
                end = live.finish()[-1]
                assert end["game_id"] == gid
            advance(conn, "week", sim=sim)  # watched: the rest of the day, to the next game day
            while conn.execute(select(game.c.status).where(game.c.id == gid)).scalar() != "final":
                advance(conn, "week", sim=sim)  # not watched: stopped on game day, then played
            meta = read_career(conn)
            gid = _users_last(conn, meta)
            row = conn.execute(select(game).where(game.c.id == gid)).first()
            results.append((gid, row.home_score, row.away_score, meta.record))
        engine.dispose()
    assert results[0] == results[1]


def _users_next(conn: Any, meta: Any) -> int:
    from sqlalchemy import select

    from cfbcoach.persistence.schema import game, team

    uid = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar()
    return int(conn.execute(select(game.c.id).where(
        game.c.status == "scheduled", game.c.season == meta.season,
        (game.c.home_id == uid) | (game.c.away_id == uid)).order_by(game.c.date)).scalar())


def _users_last(conn: Any, meta: Any) -> int:
    from sqlalchemy import select

    from cfbcoach.persistence.schema import game, team

    uid = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar()
    return int(conn.execute(select(game.c.id).where(
        game.c.status == "final", game.c.season == meta.season,
        (game.c.home_id == uid) | (game.c.away_id == uid)).order_by(game.c.date.desc()))
        .scalar())
