"""Watching NFL games (docs/LIVE.md, "NFL games"): a watched game is the game the season loop
plays (the whole database is the same after the week, college football's tables included), it can
be watched again, a quick result can't and says so; the favourite team; and the Super Bowl in
Sim to."""

import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import calendar_view
from cfbcoach.career.loop import advance, check_until
from cfbcoach.career.meta import CareerError, read_career, write_career
from cfbcoach.career.new import start_career
from cfbcoach.career.sim import EngineSim
from cfbcoach.live.session import LiveGame
from cfbcoach.nfl import favorite, queries, replays, watch
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.persistence.database import open_database, read_meta

CHIEFS = "kansas-city-chiefs"


def _dump(conn: Connection) -> dict[str, list[tuple[Any, ...]]]:
    names = [r[0] for r in conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"))]
    return {n: [tuple(r) for r in conn.execute(text(f'SELECT * FROM "{n}" ORDER BY 1, 2'))]
            for n in sorted(names)}


def _same(one: dict[str, Any], two: dict[str, Any]) -> None:
    assert one.keys() == two.keys()
    assert [n for n in one if one[n] != two[n]] == []


def _start(world: Path, folder: Path, day: str | None = None) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        if day is not None:  # only the NFL's events are run in these tests
            write_career(conn, read_career(conn).model_copy(update={"game_date": day}))
        conn.commit()
    return engine


def _events(conn: Connection, sim: Any, until: date) -> None:
    meta = read_career(conn)
    while (event := nfl_season.next_event(conn, meta)) is not None and event[0] <= until:
        nfl_season.run_event(conn, meta, sim, *event)
    conn.commit()


def _watch(conn: Connection, game_id: int, sim: Any) -> dict[str, Any]:
    started = watch.start(conn, game_id, sim)

    def store(report: dict[str, Any]) -> int:
        watch.finish(conn, started, report, sim)
        return game_id

    report: dict[str, Any] = LiveGame("t", started.setup, on_end=store).finish()[-1]["report"]
    return report


def _coming(conn: Connection) -> list[int]:
    day = watch.game_day(conn, read_career(conn))
    assert day is not None
    conn.rollback()
    ids = list(conn.execute(select(nfl_game.c.id).where(
        nfl_game.c.season == 2026, nfl_game.c.date == day.isoformat(),
        nfl_game.c.status == "scheduled").order_by(nfl_game.c.key)).scalars())
    conn.rollback()
    return ids


@pytest.fixture(scope="module")
def week_one(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
             ) -> Iterator[dict[str, Any]]:
    """Week 1 played by the season loop, and the same with games watched: the opener (alone on
    its day, so watching it ends the day) and one in the middle of the Sunday."""
    folder = tmp_path_factory.mktemp("nfl-watch")
    sim = EngineSim()
    last = date(2026, 9, 14)
    plain = _start(generated_world, folder / "plain", "2026-09-09")
    with plain.connect() as conn:
        _events(conn, sim, last)
        one = _dump(conn)
    plain.dispose()
    engine = _start(generated_world, folder / "watched", "2026-09-09")
    reports: dict[int, dict[str, Any]] = {}
    with engine.connect() as conn:
        opener = _coming(conn)
        before = _dump(conn)
        conn.rollback()
        watch.start(conn, opener[0], sim)
        left = _dump(conn)  # started and left: nothing changed
        conn.rollback()
        reports[opener[0]] = _watch(conn, opener[0], sim)
        _events(conn, sim, date(2026, 9, 12))
        sunday = _coming(conn)
        reports[sunday[4]] = _watch(conn, sunday[4], sim)
        _events(conn, sim, last)
        two = _dump(conn)
    yield {"engine": engine, "one": one, "two": two, "before": before, "left": left,
           "reports": reports, "opener": opener, "sunday": sunday}
    engine.dispose()


def test_a_watched_game_is_the_one_the_season_plays(week_one: dict[str, Any]) -> None:
    assert len(week_one["opener"]) == 1 and len(week_one["sunday"]) > 5
    _same(week_one["before"], week_one["left"])
    _same(week_one["one"], week_one["two"])  # every table: the NFL's and college football's


def test_and_can_be_watched_again(week_one: dict[str, Any]) -> None:
    with week_one["engine"].connect() as conn:
        for game_id, report in week_one["reports"].items():
            setup, commands = watch.again(conn, game_id)
            assert commands == []  # nobody's calls: he coaches a college
            again = LiveGame("r", setup, replay=commands).finish()[-1]["report"]
            assert again["plays"] == report["plays"]
            assert again["players"] == report["players"]
        # a game nobody watched, too: the engine played it
        other = week_one["sunday"][0]
        row = conn.execute(select(nfl_game).where(nfl_game.c.id == other)).one()
        setup, commands = watch.again(conn, other)
        end = LiveGame("r", setup, replay=commands).finish()[-1]["report"]
        assert (end["home"]["score"], end["away"]["score"]) == (row.home_score, row.away_score)
        assert queries.game_report(conn, other)["watchable"] is True
        with pytest.raises(watch.NflWatchError, match="has been played"):
            watch.start(conn, other, EngineSim())
        conn.rollback()
        later = conn.execute(select(nfl_game.c.id).where(nfl_game.c.week == 5)).scalars().first()
        with pytest.raises(watch.NflWatchError, match="coming game day"):
            watch.start(conn, later, EngineSim())


def test_a_changed_engine_is_noticed(week_one: dict[str, Any]) -> None:
    """The replay is played again from its setup: if that no longer gives the stored score, it
    isn't shown as if it were that game."""
    with week_one["engine"].connect() as conn:
        game_id = week_one["opener"][0]
        conn.execute(nfl_game.update().where(nfl_game.c.id == game_id).values(home_score=99))
        with pytest.raises(watch.NflWatchError, match="engine has changed"):
            watch.again(conn, game_id)
        conn.rollback()


def test_the_setups_stay_out_of_the_metadata_and_are_pruned(week_one: dict[str, Any]) -> None:
    with week_one["engine"].connect() as conn:
        assert len(replays.kept(conn, 2026)) == 16
        assert not [k for k in read_meta(week_one["engine"]) if k.startswith("bulk:")]
        replays.prune(conn, 2027)  # last season's stay
        assert len(replays.kept(conn, 2026)) == 16
        replays.prune(conn, 2028)
        assert not conn.execute(text(
            "SELECT count(*) FROM game_meta WHERE key LIKE 'bulk:%'")).scalar()
        row = conn.execute(select(nfl_game).where(nfl_game.c.id == week_one["opener"][0])).one()
        assert replays.why_not(row, 2028) == replays.OLD
        assert replays.why_not(row, 2027) == replays.BEFORE
        conn.rollback()


def test_quick_results_and_the_favourite(generated_world: Path, tmp_path: Path) -> None:
    """With quick results on, the favourite's games are still the engine's, and a quick game says
    why it can't be watched."""
    engine = _start(generated_world, tmp_path / "quick", "2026-09-09")
    with engine.connect() as conn:
        meta = read_career(conn)
        write_career(conn, meta.model_copy(update={"settings": meta.settings.model_copy(
            update={"quick_results": True, "followed": []})}))
        with pytest.raises(CareerError):
            favorite.choose(conn, USER)
        assert favorite.choose(conn, CHIEFS) is not None
        conn.commit()
        sim = FakeSim()
        _events(conn, sim, date(2026, 9, 14))
        fav = favorite.favorite(conn, read_career(conn))
        assert fav is not None
        rows = conn.execute(select(nfl_game).where(
            nfl_game.c.season == 2026, nfl_game.c.week == 1)).all()
        mine = [r for r in rows if fav.id in (r.home_id, r.away_id)]
        assert [r.key for r in mine] == sim.played  # the engine's only game
        for r in rows:
            assert (replays.why_not(r, 2026) == replays.QUICK) == (r not in mine)
        other = next(r for r in rows if r not in mine)
        report = queries.game_report(conn, int(other.id))
        assert report["watchable"] is False and "quick result" in report["watch_note"]
        with pytest.raises(watch.NflWatchError, match="quick result"):
            watch.again(conn, int(other.id))
        card = queries.around(conn)["favorite"]
        assert card["team"]["key"] == CHIEFS
        assert card["last"]["week"] == 1 and card["next"]["week"] == 2
        targets = {t["key"]: t for t in calendar_view.calendar(conn)["targets"]}
        assert targets["nfl-team"]["label"] == "Chiefs' next game"
        assert targets["nfl-team"]["date"] == card["next"]["date"]
        assert favorite.is_about(fav, None, "The Bills stun the Chiefs")
        assert not favorite.is_about(fav, None, "The Bills stun the Jets")
        favorite.choose(conn, None)
        assert queries.around(conn)["favorite"] is None
    engine.dispose()


def test_sim_to_the_super_bowl_and_watch_it(generated_world: Path, tmp_path: Path) -> None:
    """The Super Bowl comes after National Signing Day: Sim to stops on its morning, and watching
    it crowns the champion as playing it does."""
    engine = _start(generated_world, tmp_path / "bowl")
    with engine.connect() as conn:
        step = advance(conn, "date", sim=FakeSim(), until=date(2027, 2, 14))
        meta = read_career(conn)
        assert meta.game_date == "2027-02-14", step
        with pytest.raises(CareerError, match="Super Bowl LXI"):
            check_until(conn, meta, date(2027, 2, 15))
    engine.dispose()
    folder = tmp_path / "bowl" / "working"
    found = [p for p in (tmp_path / "bowl").rglob("*.sqlite")]
    assert len(found) == 1, (folder, found)
    twin = tmp_path / "twin.sqlite"
    shutil.copy(found[0], twin)
    dumps = []
    for path, watched in ((found[0], True), (twin, False)):
        engine = open_database(path)
        with engine.connect() as conn:
            sim = EngineSim()
            if watched:
                (game_id,) = _coming(conn)
                assert _watch(conn, game_id, sim)["home"]["score"] is not None
            _events(conn, sim, date(2027, 2, 14))
            assert nfl_season.super_bowl_day(conn, read_career(conn)) is None
            assert queries.playoffs(conn, 2026)["champion"] is not None
            dumps.append(_dump(conn))
        engine.dispose()
    _same(*dumps)


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=EngineSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def _until(ws: Any, kind: str) -> list[dict[str, Any]]:
    out = []
    while True:
        out.append(ws.receive_json())
        if out[-1]["type"] == kind:
            return out


def test_through_the_api(api: TestClient) -> None:
    assert api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                             "coach": "Pat Smith"}).status_code == 200
    choice = api.get("/api/nfl/favorite").json()
    assert choice["team"] is None and len(choice["teams"]) == 32
    assert api.put("/api/nfl/favorite", json={"team": "ohio-state"}).status_code == 422
    assert api.put("/api/nfl/favorite", json={"team": CHIEFS}).json()["team"] == CHIEFS
    board = api.get("/api/nfl/scoreboard").json()
    assert board["coming"] is None and board["favorite"] == CHIEFS
    assert board["game_of_week"] in [g["game_id"] for g in board["games"]]
    first = min(board["games"], key=lambda g: g["date"])
    early = api.post("/api/live", json={"league": "nfl", "game_id": first["game_id"]})
    assert early.status_code == 400 and "coming game day" in early.json()["detail"]
    api.post("/api/career/advance", json={"to": "date", "date": "2026-09-07"})
    board = api.get("/api/nfl/scoreboard").json()
    assert board["coming"] == {"date": "2026-09-09", "week": 1}
    assert [g["game_id"] for g in board["games"] if g["watch"] == "live"] == [first["game_id"]]
    assert api.post("/api/live", json={"league": "nfl", "game_id": first["game_id"],
                                       "user_side": "home"}).status_code == 422
    started = api.post("/api/live", json={"league": "nfl", "game_id": first["game_id"]})
    assert started.status_code == 200, started.text
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 409  # held
    with api.websocket_connect(f"/api/live/{started.json()['live_id']}/ws") as ws:
        init = ws.receive_json()
        assert init["league"] == "nfl" and init["user_side"] is None
        assert init["state"]["phase"] == "kickoff" and init["state"]["overtime"] is None
        ws.send_json({"type": "finish"})
        end = _until(ws, "end")[-1]
    assert end["game_id"] == first["game_id"]
    assert api.get("/api/health").json()["in_use"] is False
    stored = api.get(f"/api/nfl/games/{first['game_id']}").json()
    assert stored["watchable"] is True and stored["watch_note"] is None
    assert stored["home"]["score"] == end["report"]["home"]["score"]
    again = api.post("/api/live", json={"league": "nfl", "replay": first["game_id"]})
    with api.websocket_connect(f"/api/live/{again.json()['live_id']}/ws") as ws:
        assert ws.receive_json()["league"] == "nfl"
        ws.send_json({"type": "finish"})
        replayed = _until(ws, "end")[-1]
    assert replayed["game_id"] is None and replayed["report"]["plays"] == end["report"]["plays"]
