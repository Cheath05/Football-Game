"""Coaching in the NFL (docs/NFL.md, N4a): the season loop around the user's club, his job (the
owner's goals, the verdict, offers both ways) and his games, on the fake simulator except where a
watched game has to be the one the season plays."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import coach as coaching
from cfbcoach.career.depth import read_depth
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.new import openings, start_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.live.session import LiveGame
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import gm_actions, job, user_stops, watch
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.gm import AREA_WORDS
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import depth_chart, game_meta, player, staff

CLUB = "chicago-bears"
OTHER = "kansas-city-chiefs"


def _hand_over(conn: Connection) -> None:
    """His assistant runs the whole front office, so no decision of it stops the loop (those that
    do are in test_nfl_gm_career.py)."""
    for area in AREA_WORDS:
        gm_actions.switch(conn, area, True)


def _start(world: Path, folder: Path, *, mode: Any = "classic", team: str = CLUB,
           league: Any = "nfl") -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        if team == "opening":  # the first job a college coach career offers
            team = openings(conn)[0].key
        start_career(conn, mode=mode, team=team, coach="Coach", seed=SEED, sim=FakeSim(),
                     league=league)
        if league == "nfl":
            _hand_over(conn)
        conn.commit()
    return engine


def _dump(conn: Connection, *, skip: tuple[str, ...] = ()) -> dict[str, list[tuple[Any, ...]]]:
    names = [r[0] for r in conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"))]
    out = {}
    for n in sorted(names):
        rows = [tuple(r) for r in conn.execute(text(f'SELECT * FROM "{n}" ORDER BY 1, 2'))]
        out[n] = [r for r in rows if r[0] not in skip]
    return out


def _his_games(conn: Connection, meta: CareerMeta) -> list[Any]:
    club = user_club(conn, meta)
    return [r for r in conn.execute(select(nfl_game).where(
        nfl_game.c.season == 2026).order_by(nfl_game.c.date)).all()
        if clubs.side_of(r, club) is not None]


# --- The loop -------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
           ) -> Iterator[dict[str, Any]]:
    """The same career twice, to the Super Bowl: a Continue at a time, and in one go."""
    folder = tmp_path_factory.mktemp("nfl-user")
    out: dict[str, Any] = {"steps": []}
    engine = _start(generated_world, folder / "steps")
    with engine.connect() as conn:
        while (meta := read_career(conn)).phase != "offseason":
            step = advance(conn, "week", sim=FakeSim())
            now = read_career(conn)
            assert (now.game_date, now.phase, now.week) != (
                meta.game_date, meta.phase, meta.week) or step.user_game_ids, now
            out["steps"].append((now, step))
        out["games"] = _his_games(conn, read_career(conn))
        out["stepped"] = _dump(conn, skip=(job.KEY,))
        coach = coaching.read_coach(conn)
        out["coach"] = coach
        while True:  # the spring, to the end of the draft
            before = read_career(conn).game_date
            advance(conn, "week", sim=FakeSim())
            if read_career(conn).game_date == before:
                break
        out["spring"] = before
        advance(conn, "next_season", sim=FakeSim())
        out["next"] = read_career(conn)
        out["next_games"] = conn.execute(select(nfl_game.c.id).where(
            nfl_game.c.season == 2027)).all()
        club = user_club(conn, out["next"])
        assert club is not None
        out["chart"] = clubs.active_roster(conn, club), [
            i for ids in read_depth(conn, club).values() for i in ids]
    engine.dispose()
    engine = _start(generated_world, folder / "one-go")
    with engine.connect() as conn:
        advance(conn, "season_end", sim=FakeSim())
        out["at_once"] = _dump(conn, skip=(job.KEY,))
    engine.dispose()
    yield out


def test_continue_stops_on_every_game_day_of_his(season: dict[str, Any]) -> None:
    stops = {m.game_date for m, _ in season["steps"]}
    assert len([g for g in season["games"] if g.kind == "regular"]) == 17
    assert {str(g.date) for g in season["games"]} <= stops


def test_and_plays_each_of_his_games_once(season: dict[str, Any]) -> None:
    played = [i for _, step in season["steps"] for i in step.user_game_ids]
    assert sorted(played) == sorted(int(g.id) for g in season["games"])


def test_his_bye_week_is_played_to_its_end(season: dict[str, Any]) -> None:
    weeks = {int(g.week) for g in season["games"] if g.kind == "regular"}
    (bye,) = set(range(1, 19)) - weeks
    meta, step = next((m, step) for m, step in season["steps"] if bye in step.weeks_played)
    assert step.weeks_played[-1] == bye and meta.week == bye + 1
    assert meta.game_date not in {str(g.date) for g in season["games"]}


def test_the_phases_are_the_nfl_s(season: dict[str, Any]) -> None:
    metas = [m for m, _ in season["steps"]]
    assert metas[0].game_date == "2026-09-07" and metas[0].phase == "regular"
    assert metas[0].week == 1
    assert "postseason" in {m.phase for m in metas}
    assert metas[-1].phase == "offseason" and metas[-1].game_date == "2027-02-14"


def test_the_way_there_changes_nothing(season: dict[str, Any]) -> None:
    one, two = season["stepped"], season["at_once"]
    assert [n for n in one if one[n] != two[n]] == []


def test_the_season_is_in_his_history(season: dict[str, Any]) -> None:
    (entry,) = season["coach"].history
    assert (entry.season, entry.league, entry.team) == (2026, "nfl", CLUB)
    assert entry.wins + entry.losses + entry.ties == 17
    assert entry.expected_wins is not None and entry.goals


def test_the_spring_leads_to_the_next_season(season: dict[str, Any]) -> None:
    assert season["spring"] > "2027-04-20"  # the draft's end
    meta = season["next"]
    assert (meta.season, meta.phase, meta.league, meta.team) == (2027, "preseason", "nfl", CLUB)
    assert meta.game_date == "2027-07-01" and meta.record == "0-0"
    assert len(season["next_games"]) == 272


def test_the_depth_chart_keeps_only_his_players(season: dict[str, Any]) -> None:
    roster, chart = season["chart"]
    assert set(chart) <= set(roster)


def test_an_incomplete_chart_is_filled(generated_world: Path, tmp_path: Path) -> None:
    """The starter is gone and a position is empty: the next game is played all the same."""
    engine = _start(generated_world, tmp_path / "chart")
    with engine.connect() as conn:
        meta = read_career(conn)
        club = user_club(conn, meta)
        assert club is not None
        qb = read_depth(conn, club)["QB"][0]
        conn.execute(depth_chart.delete().where(depth_chart.c.team_id == club,
                                                depth_chart.c.position != "QB"))
        conn.execute(player.update().where(player.c.id == qb).values(team_id=None))
        conn.commit()
        for _ in range(3):
            advance(conn, "week", sim=FakeSim())
        chart = read_depth(conn, club)
        assert qb not in chart["QB"] and chart["QB"] and chart["WR"] and chart["CB"]
    engine.dispose()


def test_a_front_office_stop_stops_once(generated_world: Path, tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _start(generated_world, tmp_path / "stops")
    stop = user_stops.UserStop(key="cuts-2026", label="Cut to 53", day=date(2026, 8, 31),
                               page="/nfl/office")
    monkeypatch.setattr(user_stops, "pending",
                        lambda conn, meta, day: [stop] if day >= stop.day else [])
    with engine.connect() as conn:
        first = advance(conn, "week", sim=FakeSim())
        assert first.date == "2026-08-31" and "Cut to 53" in first.headlines
        assert advance(conn, "week", sim=FakeSim()).date == "2026-09-07"
    engine.dispose()


# --- The job --------------------------------------------------------------------------------------


def _to_verdict(conn: Connection) -> None:
    advance(conn, "regular_season_end", sim=FakeSim())


def _offer(conn: Connection, team: str, name: str, league: Any) -> None:
    state = coaching.read_coach(conn)
    assert state is not None
    state.offers = [coaching.Offer(team=team, school=name, league=league, prestige=60,
                                   salary=500_000_000, years=4, expires="2027-06-30")]
    coaching.write_coach(conn, state)


def test_fired_then_hired_by_a_college(generated_world: Path, tmp_path: Path) -> None:
    """Out of work, the NFL season goes on without him; the college he joins is his next season,
    and his history has both leagues."""
    engine = _start(generated_world, tmp_path / "fired", mode="coach")
    with engine.connect() as conn:
        _to_verdict(conn)
        meta = read_career(conn)
        state = coaching.read_coach(conn)
        assert state is not None and state.status == "employed"
        job.fire(conn, meta, state, NewsDesk(conn, meta.season))
        conn.commit()
        assert user_club(conn, meta) is None
        advance(conn, "week", sim=FakeSim())
        assert conn.execute(select(depth_chart).where(depth_chart.c.team_id == conn.execute(
            text("SELECT id FROM team WHERE key = :k"), {"k": CLUB}).scalar())).first() is None
        _offer(conn, "ohio-state", "Ohio State", "ncaa")
        meta = read_career(conn)
        moved = coaching.accept(conn, meta, load_teams_info(conn, meta.season), "ohio-state",
                                NewsDesk(conn, meta.season), FakeSim())
        conn.commit()
        assert (moved.league, moved.team) == ("ncaa", "ohio-state")
        advance(conn, "next_season", sim=FakeSim())
        meta = read_career(conn)
        assert (meta.season, meta.league, meta.team, meta.phase) == (
            2027, "ncaa", "ohio-state", "preseason")
        assert conn.execute(select(staff.c.id).where(
            staff.c.is_user.is_(True), staff.c.team_id.is_not(None))).first() is not None
        for _ in range(3):
            advance(conn, "week", sim=FakeSim())
        advance(conn, "season_end", sim=FakeSim())
        state = coaching.read_coach(conn)
        assert state is not None
        assert [(h.season, h.league, h.outcome) for h in state.history][:2] == [
            (2026, "nfl", "fired"), (2027, "ncaa", "coached")]
        summary = coaching.summary(state)
        assert {r["league"] for r in summary["leagues"]} == {"nfl", "ncaa"}
        assert summary["wins"] == sum(r["wins"] for r in summary["leagues"])
    engine.dispose()


def test_a_college_coach_goes_pro(generated_world: Path, tmp_path: Path) -> None:
    engine = _start(generated_world, tmp_path / "pro", mode="coach", team="opening",
                    league="ncaa")
    with engine.connect() as conn:
        school = read_career(conn).team
        while read_career(conn).phase != "offseason":  # a college's offer stops him first
            advance(conn, "season_end", sim=FakeSim())
        _offer(conn, OTHER, "Kansas City Chiefs", "nfl")
        meta = read_career(conn)
        moved = coaching.accept(conn, meta, load_teams_info(conn, meta.season), OTHER,
                                NewsDesk(conn, meta.season), FakeSim())
        conn.commit()
        assert (moved.league, moved.team) == ("nfl", OTHER)
        _hand_over(conn)
        advance(conn, "next_season", sim=FakeSim())
        meta = read_career(conn)
        assert (meta.season, meta.league, meta.team) == (2027, "nfl", OTHER)
        assert job.read_season(conn, 2027).expected is not None
        advance(conn, "week", sim=FakeSim())
        advance(conn, "week", sim=FakeSim())
        assert read_career(conn).phase == "regular"
        # the school he left has a head coach again
        old = load_teams_info(conn, 2027).by_key[school].id
        head = conn.execute(select(staff).where(staff.c.team_id == old, staff.c.role == "HC",
                                                staff.c.status == "active")).all()
        assert len(head) == 1 and not head[0].is_user
    engine.dispose()


def test_a_successful_college_coach_hears_from_the_nfl(
        generated_world: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(job, "chance", lambda _rng, _p: True)  # every club that may, does
    engine = _start(generated_world, tmp_path / "calls", mode="coach", team="opening",
                    league="ncaa")
    with engine.connect() as conn:
        state = coaching.read_coach(conn)
        assert state is not None
        state.reputation = 100.0
        coaching.write_coach(conn, state)
        conn.commit()
        for _ in range(60):  # an offer from a college stops him first
            advance(conn, "week", sim=FakeSim())
            if job.read_season(conn, 2026).verdict:
                break
        state = coaching.read_coach(conn)
        assert state is not None and job.read_season(conn, 2026).verdict
        meta = read_career(conn)
        teams = nfl_season.load_nfl_teams(conn, 2026)
        assert job.openings(conn, meta, teams)
        assert len([o for o in state.offers if o.league == "nfl"]) == 2
    engine.dispose()


# --- His games ------------------------------------------------------------------------------------


def test_a_watched_game_of_his_is_the_one_the_season_plays(generated_world: Path, tmp_path: Path
                                                           ) -> None:
    from cfbcoach.career.sim import EngineSim

    sim, dumps, plays = EngineSim(), [], []
    for watched in (True, False):
        engine = _start(generated_world, tmp_path / str(watched))
        with engine.connect() as conn:
            while (row := nfl_season.next_club_game(conn, read_career(conn), user_club(
                    conn, read_career(conn)) or 0)) is None \
                    or str(row.date) != read_career(conn).game_date:
                advance(conn, "week", sim=FakeSim())
            game_id = int(row.id)
            conn.commit()
            if watched:
                started = watch.start(conn, game_id, sim)

                def store(report: dict[str, Any], w: Any = started, c: Connection = conn,
                          g: int = game_id) -> int:
                    watch.finish(c, w, report, sim)
                    return g

                LiveGame("t", started.setup, on_end=store).finish()
                conn.commit()
                setup, commands = watch.again(conn, game_id)
                assert not commands
                replay = LiveGame("r", setup).finish()[-1]["report"]
                plays.append(replay["plays"])
            else:
                advance(conn, "user_game", sim=sim)
            report = conn.execute(select(game_meta.c.value).where(
                game_meta.c.key == f"bulk:nfl-report:2026:{game_id}")).scalar()
            assert report is not None
            dumps.append((conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).one(),
                          report))
        engine.dispose()
    assert dumps[0] == dumps[1]
    assert plays[0]


# --- The pages ------------------------------------------------------------------------------------


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def _new(api: TestClient, **more: Any) -> Any:
    return api.post("/api/career/new", json={"slot": 1, "mode": "classic", "league": "nfl",
                                             "team": CLUB, "coach": "Pat Smith", **more})


def test_starting_through_the_api(api: TestClient) -> None:
    listed = api.get("/api/career/nfl-clubs").json()
    every = [c for d in listed["divisions"] for c in d["clubs"]]
    assert len(listed["divisions"]) == 8 and len(every) == 32
    assert sorted(c["rank"] for c in every) == list(range(1, 33))
    openings = [c for c in every if c["opening"]]
    assert openings and min(c["rank"] for c in openings) > 16
    assert _new(api, team="ohio-state").status_code == 422
    best = min(every, key=lambda c: c["rank"])["team"]["key"]
    assert _new(api, mode="coach", team=None, opening=best).status_code == 422
    assert _new(api).status_code == 200
    home = api.get("/api/dashboard").json()
    assert home["career"]["league"] == "nfl" and home["team"]["key"] == CLUB
    assert home["next_game"]["league"] == "nfl"
    assert len(api.get("/api/schedule").json()["games"]) == 17


@pytest.mark.parametrize("assistant", [True, False])
def test_who_runs_the_front_office_is_chosen_at_the_start(api: TestClient, assistant: bool
                                                          ) -> None:
    assert _new(api, assistant=assistant).status_code == 200
    areas = api.get("/api/nfl/gm/office").json()["assistant"]["areas"]
    assert len(areas) == 5 and all(a["on"] == assistant for a in areas)


def test_the_pages_of_an_nfl_user(api: TestClient) -> None:
    assert _new(api).status_code == 200
    for area in AREA_WORDS:
        assert api.put("/api/nfl/gm/assistant", json={"area": area, "on": True}).status_code == 200
    api.post("/api/career/advance", json={"to": "week"})
    step = api.post("/api/career/advance", json={"to": "week"})
    assert step.status_code == 200, step.text
    for url in ("/api/dashboard", "/api/nfl/home", "/api/calendar", "/api/schedule",
                "/api/depth-chart", "/api/scheme", "/api/scheme/plans", "/api/undo",
                "/api/staff", "/api/practice", "/api/coach",
                "/api/history", "/api/scouting", "/api/standings",
                "/api/rankings", "/api/postseason", "/api/awards", "/api/settings/quick-results"):
        r = api.get(url)
        assert r.status_code == 200, (url, r.text[:300])
    for url in ("/api/finances", "/api/recruiting"):
        assert api.get(url).status_code in (404, 422), url  # a college coach's work
    home = api.get("/api/nfl/home").json()
    assert home["division"]["name"] == "NFC North" and len(home["division"]["rows"]) == 4
    assert api.get("/api/dashboard").json()["game_day"] is True


def test_undo_takes_back_an_nfl_week(api: TestClient) -> None:
    assert _new(api).status_code == 200
    before = api.get("/api/dashboard").json()["career"]["game_date"]
    api.post("/api/career/advance", json={"to": "week"})
    assert api.get("/api/dashboard").json()["career"]["game_date"] != before
    assert api.post("/api/undo").status_code == 200
    assert api.get("/api/dashboard").json()["career"]["game_date"] == before
