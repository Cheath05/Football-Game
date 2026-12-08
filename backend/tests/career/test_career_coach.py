"""The coach career (M9): reputation, the contract, the hot seat, getting fired, job offers and
moving schools, classic mode's setting, history and retiring. On the fake simulator."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import coach
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerError, CareerSettings, read_career, write_career
from cfbcoach.career.new import openings, start_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.coach import load_coach
from cfbcoach.persistence.schema import depth_chart, finance, ledger, news, staff, team


def _coach_career(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        job = openings(conn)[0].key
        start_career(conn, mode="coach", team=job, coach="Hot Seat", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


def _expect(conn: Connection, wins: float) -> None:
    meta = read_career(conn)
    tid: int = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar_one()
    conn.execute(update(finance).where(finance.c.season == meta.season,
                                       finance.c.team_id == tid).values(expected_wins=wins))
    conn.commit()


def _reputation(conn: Connection, value: float) -> None:
    state = coach.read_coach(conn)
    assert state is not None
    state.reputation = value
    coach.write_coach(conn, state)
    conn.commit()


def test_a_new_coach(generated_world: Path, tmp_path: Path) -> None:
    engine = _coach_career(generated_world, tmp_path / "new")
    c = load_coach()
    with engine.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        view = coach.coach_view(conn, meta, teams)
        salary: int = conn.execute(select(staff.c.salary)
                                   .where(staff.c.is_user.is_(True))).scalar_one()
    assert view["status"] == "employed" and view["reputation"] == c.reputation.coach_start
    assert view["contract"]["years"] == c.contract.years.coach
    assert view["contract"]["salary"] == salary > 0
    assert view["firing"] and view["hot_seat"]["label"] == "Secure"  # first-season grace
    assert view["history"] == [] and view["offers"] == []
    engine.dispose()


@pytest.fixture(scope="module")
def fired(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """A coach-mode career whose AD expected twelve wins: fired after the regular season."""
    engine = _coach_career(generated_world, tmp_path_factory.mktemp("fired"))
    with engine.connect() as conn:
        _expect(conn, 15)
        step = advance(conn, "season_end", sim=FakeSim())
        assert read_career(conn).phase != "offseason"  # it stopped at the verdict
        assert any("fires" in h for h in step.headlines)
    yield engine
    engine.dispose()


def test_a_bad_season_gets_the_coach_fired(fired: Engine) -> None:
    with fired.connect() as conn:
        meta = read_career(conn)
        state = coach.read_coach(conn)
        old: int = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar_one()
        me = conn.execute(select(staff).where(staff.c.is_user.is_(True))).one()
        head = conn.execute(select(staff).where(staff.c.team_id == old,
                                                staff.c.role == "HC")).one()
        buyout = conn.execute(select(ledger.c.amount).where(ledger.c.team_id == old,
                                                            ledger.c.kind == "buyout")).scalar()
        chart = conn.execute(select(depth_chart).where(depth_chart.c.team_id == old)).first()
    assert state is not None and state.status == "unemployed" and state.contract is None
    assert state.history[-1].outcome == "fired"
    assert state.reputation < load_coach().reputation.coach_start
    assert me.team_id is None and not head.is_user  # an AI coach took the job
    assert buyout is not None and buyout < 0 and chart is None


def test_out_of_work_he_can_change_nothing_and_can_retire(fired: Engine) -> None:
    with fired.connect() as conn:
        with pytest.raises(CareerError, match="not coaching"):
            coach.require_job(conn)
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        view = coach.coach_view(conn, meta, teams)
        assert view["hot_seat"] is None and view["team"] is None
        summary = coach.retire(conn, meta, teams)
        assert summary["fired"] == 1 and summary["seasons"] == 1
        with pytest.raises(CareerError, match="over"):
            advance(conn, "week", sim=FakeSim())
        conn.rollback()


def test_a_job_offer_is_taken(generated_world: Path, tmp_path: Path) -> None:
    engine = _coach_career(generated_world, tmp_path / "offers")
    with engine.connect() as conn:
        _reputation(conn, 95)
        advance(conn, "season_end", sim=FakeSim())
        meta = read_career(conn)
        state = coach.read_coach(conn)
        offers = coach.open_offers(state)
        assert offers and meta.phase != "offseason"  # it stopped for the offers
        assert len(offers) <= load_coach().offers.max
        here = load_teams_info(conn, meta.season).by_key[meta.team].prestige
        assert all(o.prestige >= here + load_coach().offers.step_up for o in offers)
        held: list[int] = [conn.execute(select(team.c.id).where(team.c.key == o.team)).scalar_one()
                for o in offers]
        assert all(conn.execute(select(staff.c.id).where(
            staff.c.team_id == t, staff.c.role == "HC")).first() is None for t in held)
        old = meta.team
        teams = load_teams_info(conn, meta.season)
        moved = coach.accept(conn, meta, teams, offers[0].team, coach_desk(conn, meta),
                             FakeSim())
        conn.commit()
        new_id = teams.by_key[moved.team].id
        me = conn.execute(select(staff).where(staff.c.is_user.is_(True))).one()
        state = coach.read_coach(conn)
        heads = {t: conn.execute(select(staff.c.id).where(
            staff.c.team_id == t, staff.c.role == "HC")).first() for t in held}
        old_head = conn.execute(select(staff).where(staff.c.team_id == teams.by_key[old].id,
                                                    staff.c.role == "HC")).one()
        chart = conn.execute(select(depth_chart).where(depth_chart.c.team_id == new_id)).first()
        with pytest.raises(CareerError, match="no open offer"):
            coach.accept(conn, read_career(conn), teams, offers[0].team,
                         coach_desk(conn, meta), FakeSim())
        advance(conn, "next_season", sim=FakeSim())
        after = coach.read_coach(conn)
    assert moved.team == offers[0].team and read_meta_team(engine) == offers[0].team
    assert me.team_id == new_id and me.salary == offers[0].salary
    assert all(h is not None for h in heads.values())  # the rest went to AI coaches
    assert not old_head.is_user and chart is not None
    assert state is not None and state.history[-1].outcome == "left"
    assert state.contract is not None
    assert state.contract.years == load_coach().contract.years.new_job
    assert after is not None and after.contract is not None
    assert after.contract.years == load_coach().contract.years.new_job - 1
    assert [h.season for h in after.history] == [2026]  # his season counts for his old school
    engine.dispose()


def coach_desk(conn: Connection, meta: object) -> NewsDesk:
    return NewsDesk(conn, read_career(conn).season)


def read_meta_team(engine: Engine) -> str:
    with engine.connect() as conn:
        return read_career(conn).team


def test_classic_mode_fires_nobody_unless_asked(generated_world: Path, tmp_path: Path) -> None:
    for allow, folder in ((False, "safe"), (True, "risky")):
        engine = open_copy(generated_world, tmp_path / folder)
        with engine.connect() as conn:
            start_career(conn, mode="classic", team="kent-state", coach="C", seed=SEED,
                         sim=FakeSim(), settings=CareerSettings(allow_firing=allow))
            conn.commit()
            _expect(conn, 15)
            advance(conn, "season_end", sim=FakeSim())
            state = coach.read_coach(conn)
            meta = read_career(conn)
        assert state is not None
        assert state.status == ("unemployed" if allow else "employed")
        assert (meta.phase == "offseason") is not allow
        assert state.offers == []  # classic mode gets no offers
        engine.dispose()


def test_a_season_is_written_into_the_history(career: Engine) -> None:
    with career.connect() as conn:
        advance(conn, "season_end", sim=FakeSim())
        meta = read_career(conn)
        state = coach.read_coach(conn)
        start = load_coach().reputation.classic_base + \
            load_coach().reputation.classic_per_prestige * load_teams_info(
                conn, meta.season).by_key[USER].prestige
    assert state is not None and len(state.history) == 1
    entry = state.history[0]
    assert (entry.season, entry.team, entry.outcome) == (2026, USER, "coached")
    assert entry.wins + entry.losses >= 12 and entry.expected_wins is not None
    assert entry.reputation == state.reputation != round(start, 1)


def test_declining_gives_the_job_to_an_ai_coach(generated_world: Path, tmp_path: Path) -> None:
    engine = _coach_career(generated_world, tmp_path / "decline")
    with engine.connect() as conn:
        _reputation(conn, 95)
        advance(conn, "season_end", sim=FakeSim())
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        offer = coach.open_offers(coach.read_coach(conn))[0]
        coach.decline(conn, meta, teams, offer.team, coach_desk(conn, meta), FakeSim())
        head = conn.execute(select(staff).where(staff.c.team_id == teams.by_key[offer.team].id,
                                                staff.c.role == "HC")).first()
        left = coach.open_offers(coach.read_coach(conn))
        conn.commit()
        advance(conn, "season_end", sim=FakeSim())  # the rest expire
        expired = coach.read_coach(conn)
        hires: list[str] = list(conn.execute(select(news.c.headline).where(news.c.kind == "staff"))
                     .scalars())
    assert head is not None and offer.team not in [o.team for o in left]
    assert expired is not None and coach.open_offers(expired) == []
    assert hires
    engine.dispose()


# --- The API ------------------------------------------------------------------------------------


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        job = client.get("/api/career/openings").json()["openings"][0]["key"]
        response = client.post("/api/career/new", json={"slot": 1, "mode": "coach",
                                                        "opening": job, "coach": "Pat Smith"})
        assert response.status_code == 200, response.text
        yield client
    session.close_all()


def test_the_coach_routes(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    got = api.get("/api/coach").json()
    assert got["status"] == "employed" and got["mode"] == "coach" and got["firing"]
    assert api.get("/api/dashboard").json()["coach"]["hot_seat"]["label"] == "Secure"
    assert api.post("/api/coach/test", json={"expected_wins": 12}).status_code == 404
    monkeypatch.setenv("CFBCOACH_TEST_HOOKS", "1")
    hooked = api.post("/api/coach/test", json={"expected_wins": 15, "reputation": 0}).json()
    assert hooked["hot_seat"]["expected_wins"] == 15 and hooked["reputation"] == 0
    assert api.post("/api/coach/retire").status_code == 422  # still coaching
    assert api.post("/api/coach/offers/ohio-state/accept").status_code == 422
    step = api.post("/api/career/advance", json={"to": "season_end"})
    assert step.status_code == 200, step.text
    fired = api.get("/api/coach").json()
    assert fired["status"] == "unemployed" and fired["history"][0]["outcome"] == "fired"
    assert api.put("/api/practice", json={"focus": "offense"}).status_code == 422
    assert api.get("/api/dashboard").json()["coach"]["status"] == "unemployed"
    assert api.post("/api/coach/retire").json()["status"] == "retired"
    assert api.post("/api/career/advance", json={"to": "week"}).status_code == 422


def test_coach_settings_hold(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        write_career(conn, meta.model_copy(update={"settings": CareerSettings(allow_firing=True)}))
        assert coach.firing_on(read_career(conn))
        conn.rollback()
    assert SEED
