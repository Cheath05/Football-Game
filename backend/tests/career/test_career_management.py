"""Team management in a career (M6): staffs and the carousel, depth charts, playbooks and the game
plan, scheme fit, practice, morale, chemistry and season-ending injuries. On the fake simulator
(the engine's own side of depth charts is in test_career_depth_engine.py)."""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import depth, practice, staff
from cfbcoach.career.fit import player_fit, scheme_fit
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import ensure_management, start_career
from cfbcoach.defs.management import ROLES, load_management
from cfbcoach.persistence.schema import (
    depth_chart,
    news,
    player,
    player_state,
    staff_history,
    team,
    team_scheme,
    team_state,
)
from cfbcoach.persistence.schema import staff as staff_table


def _id(engine: Engine, key: str = USER) -> int:
    with engine.connect() as conn:
        return int(conn.execute(select(team.c.id).where(team.c.key == key)).scalar_one())


# --- Staff ------------------------------------------------------------------------------------


def test_every_fbs_team_gets_a_full_staff_and_the_pool_is_filled(career: Engine) -> None:
    cfg = load_management().staff
    with career.connect() as conn:
        fbs = int(conn.execute(select(func.count()).select_from(team)
                               .where(team.c.level == "FBS")).scalar_one())
        rows = conn.execute(select(staff_table)).all()
        budgets = {r.team_id: r.staff_budget for r in conn.execute(select(team_state))}
    employed = [r for r in rows if r.team_id is not None]
    assert len(employed) == fbs * len(ROLES)
    assert Counter(r.role for r in employed) == dict.fromkeys(ROLES, fbs)
    assert sum(r.team_id is None for r in rows) == cfg.free_agents
    me = [r for r in rows if r.is_user]
    assert len(me) == 1 and me[0].role == "HC" and me[0].team_id == _id(career)
    assert (me[0].first_name, me[0].last_name) == ("Test", "Coach")
    assert all(cfg.ratings.low <= r.play_calling <= cfg.ratings.high for r in rows)
    assert all(r.salary > 0 and r.salary % 1_000_000 == 0 for r in rows)
    with career.connect() as conn:
        payroll = staff._payrolls(conn)
    assert len(budgets) == fbs
    assert all(budgets[t] >= payroll[t] for t in payroll)


def test_bigger_programs_have_better_coordinators(career: Engine) -> None:
    with career.connect() as conn:
        rows = conn.execute(select(team.c.prestige, staff_table.c.play_calling)
                            .join(staff_table, staff_table.c.team_id == team.c.id)
                            .where(staff_table.c.role.in_(("OC", "DC")))).all()
    top = [r.play_calling for r in rows if r.prestige >= 75]
    bottom = [r.play_calling for r in rows if r.prestige <= 30]
    assert sum(top) / len(top) > sum(bottom) / len(bottom) + 10


def test_coordinators_and_the_practice_focus_reach_the_engine(career: Engine) -> None:
    sim = FakeSim()
    with career.connect() as conn:
        calls = staff.coordinators(conn, [USER])[USER]
        practice.set_focus(conn, _id(career), "game_prep")
        conn.commit()
        advance(conn, "user_game", sim=sim)
    focus = load_management().practice.options["game_prep"]
    given = [c[USER] for c in sim.coordinators if USER in c]
    assert given and given[-1] == (calls[0] + focus.oc, calls[1] + focus.dc, calls[2] + focus.st)
    others = [c for c in sim.coordinators[-1] if c != USER]
    assert others  # every staffed team that played had its own coordinators


def test_an_empty_coordinator_job_plays_at_the_vacant_rating(career: Engine) -> None:
    with career.connect() as conn:
        conn.execute(update(staff_table).where(staff_table.c.team_id == _id(career),
                                               staff_table.c.role == "OC")
                     .values(team_id=None))
        calls = staff.coordinators(conn, [USER, "montana"])
    assert calls[USER][0] == load_management().staff.vacant_rating
    assert "montana" not in calls  # FCS teams have no staff: the engine's default


def test_hire_and_fire_within_the_budget(career: Engine) -> None:
    from cfbcoach.career.news import NewsDesk
    from cfbcoach.career.teams import load_teams_info

    with career.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        desk = NewsDesk(conn, meta.season)
        mine = staff.team_staff(conn, _id(career))
        oc = next(j["coach"] for j in mine["coaches"] if j["role"] == "OC")
        pool = staff.candidates(conn, "OC")
        assert pool and pool == sorted(pool, key=lambda c: -c["play_calling"])
        with pytest.raises(CareerError, match="isn't open"):
            staff.hire(conn, meta, pool[-1]["id"], desk, teams)
        staff.fire(conn, meta, oc["id"], desk, teams)
        with pytest.raises(CareerError, match="yourself"):
            me = next(j["coach"] for j in mine["coaches"] if j["role"] == "HC")
            staff.fire(conn, meta, me["id"], desk, teams)
        # Too dear: the budget's room is set below the cheapest candidate.
        conn.execute(update(team_state).where(team_state.c.team_id == _id(career))
                     .values(staff_budget=staff.team_staff(conn, _id(career))["payroll"]))
        with pytest.raises(CareerError, match="budget"):
            staff.hire(conn, meta, pool[-1]["id"], desk, teams)
        conn.execute(update(team_state).where(team_state.c.team_id == _id(career))
                     .values(staff_budget=10**12))
        hired = staff.hire(conn, meta, pool[0]["id"], desk, teams)
        assert hired["team"] == USER and hired["role"] == "OC"
        events = [r.event for r in conn.execute(select(staff_history.c.event)
                                                .order_by(staff_history.c.id))]
        assert events == ["fired", "hired"] and len(desk.headlines) == 2


@pytest.fixture(scope="module")
def rolled(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """A career through its first season and the rollover."""
    engine = open_copy(generated_world, tmp_path_factory.mktemp("rolled"))
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
        advance(conn, "next_season", sim=FakeSim())
    yield engine
    engine.dispose()


def test_the_carousel(rolled: Engine) -> None:
    cfg = load_management().staff
    with rolled.connect() as conn:
        events: Counter[str] = Counter(conn.execute(select(staff_history.c.event)).scalars())
        rows = conn.execute(select(staff_table).where(staff_table.c.status == "active")).all()
        user_id = int(conn.execute(select(team.c.id).where(team.c.key == USER)).scalar_one())
        fbs = int(conn.execute(select(func.count()).select_from(team)
                               .where(team.c.level == "FBS")).scalar_one())
    assert events["coached"] == fbs * len(ROLES)
    assert events["hired"] > 0 and events["retired"] + events["fired"] + events["left"] > 0
    by_team = Counter(r.team_id for r in rows if r.team_id is not None)
    # Every AI team's staff is full again; the user fills his own openings.
    assert all(n == len(ROLES) for t, n in by_team.items() if t != user_id)
    assert len(by_team) == fbs
    assert sum(r.team_id is None for r in rows) >= cfg.free_agents
    for t in by_team:
        roles = Counter(r.role for r in rows if r.team_id == t)
        assert max(roles.values()) == 1, t  # one coach per job
    assert all(r.age >= cfg.age[0] + 1 or r.key.startswith("staff-2027") for r in rows)


def test_the_rollover_sets_chemistry_and_refills_the_users_chart(rolled: Engine) -> None:
    with rolled.connect() as conn:
        chemistry: list[int] = list(conn.execute(select(team_state.c.chemistry)).scalars())
        user_id = int(conn.execute(select(team.c.id).where(team.c.key == USER)).scalar_one())
        chart = depth.read_depth(conn, user_id)
        players: set[int] = set(conn.execute(select(player.c.id).where(
            player.c.team_id == user_id, player.c.status == "active")).scalars())
        flags = conn.execute(select(func.count()).select_from(player_state).where(
            player_state.c.season_ending.is_(True))).scalar()
    assert all(0 <= c <= 100 for c in chemistry) and len(set(chemistry)) > 5
    assert 30 < sum(chemistry) / len(chemistry) < 90
    assert chart and all(i in players for ids in chart.values() for i in ids)
    assert flags == 0


def test_the_carousel_is_deterministic(generated_world: Path, tmp_path: Path,
                                       rolled: Engine) -> None:
    def snapshot(engine: Engine) -> list[tuple[str, int | None, str]]:
        with engine.connect() as conn:
            return [(r.key, r.team_id, r.role) for r in conn.execute(
                select(staff_table.c.key, staff_table.c.team_id, staff_table.c.role)
                .order_by(staff_table.c.key))]

    other = open_copy(generated_world, tmp_path / "again")
    with other.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
        advance(conn, "next_season", sim=FakeSim())
    assert snapshot(other) == snapshot(rolled)
    other.dispose()


# --- Depth chart ------------------------------------------------------------------------------


def test_the_users_chart_is_filled_and_played_from(career: Engine) -> None:
    sim = FakeSim()
    with career.connect() as conn:
        chart = depth.read_depth(conn, _id(career))
        advance(conn, "user_game", sim=sim)
    assert set(chart) == set(depth.CHART_KEYS)
    assert any(USER in d and d[USER] == chart for d in sim.depth)
    assert all(set(d) <= {USER} for d in sim.depth)  # AI teams have no stored chart


def test_edits_are_validated_and_out_of_position_is_flagged(career: Engine) -> None:
    with career.connect() as conn:
        tid = _id(career)
        chart = depth.read_depth(conn, tid)
        qb, wr = chart["QB"], chart["WR"]
        with pytest.raises(CareerError, match="isn't a depth chart position"):
            depth.validate(conn, tid, {"QB9": qb})
        with pytest.raises(CareerError, match="listed twice"):
            depth.validate(conn, tid, {"QB": [qb[0], qb[0]]})
        with pytest.raises(CareerError, match="not on the team"):
            depth.validate(conn, tid, {"QB": [999999]})
        with pytest.raises(CareerError, match="the chart holds 3"):
            depth.validate(conn, tid, {"QB": qb + wr[:1]})
        flags = depth.validate(conn, tid, {"QB": [wr[0], *qb[:2]], "KR": [qb[0]]})
        assert flags == [{"position": "QB", "player": wr[0], "plays": "WR"}]  # KR: anyone


def test_injured_players_move_down(career: Engine) -> None:
    with career.connect() as conn:
        tid = _id(career)
        starter = depth.read_depth(conn, tid)["QB"][0]
        conn.execute(player_state.insert(), [{"player_id": starter, "injury": "knee",
                                              "injury_weeks": 3}])
        view = depth.depth_view(conn, tid)
    qbs = next(p for p in view["positions"] if p["position"] == "QB")["players"]
    assert qbs[-1]["id"] == starter and qbs[-1]["slot"] is None and qbs[-1]["depth"] == 1
    assert qbs[0]["slot"] == "QB1" and qbs[0]["depth"] == 2


# --- The API ----------------------------------------------------------------------------------


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        response = client.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                        "team": USER, "coach": "Pat Smith"})
        assert response.status_code == 200, response.text
        yield client
    session.close_all()


def test_the_depth_chart_routes(api: TestClient) -> None:
    got = api.get("/api/depth-chart").json()
    assert got["stored"] and [p["position"] for p in got["positions"]] == list(depth.CHART_KEYS)
    wr = next(p for p in got["positions"] if p["position"] == "WR")
    assert [p["slot"] for p in wr["players"][:4]] == ["X", "Z", "SLOT", "Y"]
    qb = [p["id"] for p in next(p for p in got["positions"] if p["position"] == "QB")["players"]]
    put = api.put("/api/depth-chart", json={"chart": {"QB": [qb[1], qb[0]]}})
    assert put.status_code == 200 and put.json()["flags"] == []
    order = next(p for p in put.json()["positions"] if p["position"] == "QB")["players"]
    assert [p["id"] for p in order] == [qb[1], qb[0]]
    bad = api.put("/api/depth-chart", json={"chart": {"QB": [qb[0], qb[0]]}})
    assert bad.status_code == 422 and "listed twice" in bad.json()["detail"]
    reset = api.post("/api/depth-chart/auto").json()
    assert reset == got


def test_the_scheme_routes(api: TestClient) -> None:
    got = api.get("/api/scheme").json()
    assert set(got["plan"]) == {"run_pass", "tempo", "deep_shots", "blitz_rate", "shell",
                                "man_zone", "press", "fourth_down", "two_point"}
    assert all(v is None for v in got["plan"].values())
    assert got["coordinators"]["offense"]["prefers"] == got["offense"]
    put = api.put("/api/scheme", json={"offense": "power-i", "plan": {"run_pass": 30}})
    assert put.status_code == 200, put.text
    assert put.json()["offense"] == "power-i" and put.json()["plan"]["run_pass"] == 30
    again = api.put("/api/scheme", json={"plan": {"tempo": 80}}).json()
    assert again["plan"]["run_pass"] == 30 and again["plan"]["tempo"] == 80
    cleared = api.put("/api/scheme", json={"plan": {"run_pass": None}}).json()
    assert cleared["plan"]["run_pass"] is None and cleared["plan"]["tempo"] == 80
    assert api.put("/api/scheme", json={"offense": "wishbone"}).status_code == 422
    assert api.put("/api/scheme", json={"plan": {"tempo": 101}}).status_code == 422
    assert api.put("/api/scheme", json={"plan": {"speed": 5}}).status_code == 422


def test_the_game_plan_reaches_the_engine(career: Engine) -> None:
    from cfbcoach.career.scheme import set_scheme

    sim = FakeSim()
    with career.connect() as conn:
        set_scheme(conn, _id(career), offense=None, defense=None, plan={"run_pass": 25})
        conn.commit()
        advance(conn, "user_game", sim=sim)
    assert any(p.get(USER) == {"run_pass": 25} for p in sim.plans)


def test_the_staff_routes(api: TestClient) -> None:
    got = api.get("/api/staff").json()
    assert [j["role"] for j in got["coaches"]] == list(ROLES)
    assert got["room"] == got["budget"] - got["payroll"] and got["room"] >= 0
    qb_coach = next(j["coach"] for j in got["coaches"] if j["role"] == "QB")
    fired = api.post("/api/staff/fire", json={"staff_id": qb_coach["id"]})
    assert fired.status_code == 200
    assert next(j for j in fired.json()["coaches"] if j["role"] == "QB")["coach"] is None
    pool = api.get("/api/staff/candidates", params={"role": "QB"}).json()["candidates"]
    assert qb_coach["id"] in [c["id"] for c in pool]
    cheapest = min(pool, key=lambda c: c["salary"])
    hired = api.post("/api/staff/hire", json={"staff_id": cheapest["id"]}).json()
    assert next(j for j in hired["coaches"] if j["role"] == "QB")["coach"]["id"] == cheapest["id"]
    detail = api.get(f"/api/staff/{cheapest['id']}").json()
    assert [e["event"] for e in detail["history"]] == ["hired"]
    assert api.get("/api/staff/candidates", params={"role": "HC"}).status_code == 422
    assert api.post("/api/staff/hire", json={"staff_id": qb_coach["id"]}).status_code == 422
    news = api.get("/api/dashboard").json()["news"]
    assert any("hires" in n["headline"] for n in news)


def test_the_practice_routes(api: TestClient) -> None:
    got = api.get("/api/practice").json()
    assert got["focus"] == "balanced"
    assert [o["key"] for o in got["options"]] == list(load_management().practice.options)
    assert api.put("/api/practice", json={"focus": "conditioning"}).json()["focus"] == \
        "conditioning"
    assert api.put("/api/practice", json={"focus": "naps"}).status_code == 422


def test_rosters_show_morale_injuries_and_scheme_fit(api: TestClient) -> None:
    roster = api.get(f"/api/teams/{USER}").json()["roster"]
    assert all(p["morale"] == 70 for p in roster)
    qb = next(p for p in roster if p["position"] == "QB")
    assert 0 <= qb["scheme_fit"] <= 100
    kicker = next(p for p in roster if p["position"] == "K")
    assert kicker["scheme_fit"] is None
    detail = api.get(f"/api/players/{qb['id']}").json()
    assert detail["morale"] == 70 and detail["scheme_fit"]["fit"] == qb["scheme_fit"]
    assert detail["scheme_fit"]["best"] is not None


# --- Scheme fit ---------------------------------------------------------------------------------


def test_scheme_fit_reads_what_the_playbook_leans_on() -> None:
    runner = {"speed": 92, "throw_accuracy_mid": 60, "throw_accuracy_deep": 55}
    passer = {"speed": 70, "throw_accuracy_mid": 92, "throw_accuracy_deep": 90}
    assert scheme_fit("QB", 80, runner, "spread-rpo") > scheme_fit("QB", 80, passer,  # type: ignore[operator]
                                                                   "spread-rpo")
    assert scheme_fit("QB", 80, passer, "air-raid") > scheme_fit("QB", 80, runner,  # type: ignore[operator]
                                                                 "air-raid")
    assert scheme_fit("TE", 80, {}, "air-raid") is None  # the air raid doesn't lean on him
    assert scheme_fit("LB", 90, {}, "4-3") > scheme_fit("LB", 60, {}, "4-3")  # type: ignore[operator]
    assert player_fit("K", 80, {}, ("air-raid", "4-3")) is None
    fit = player_fit("QB", 80, runner, ("air-raid", "4-3"))
    # A running quarterback fits an option or RPO offense best, not the air raid.
    assert fit is not None and fit["playbook"] == "air-raid" and fit["best"] != "air-raid"
    assert fit["best_fit"] > fit["fit"]


# --- Practice, morale and injuries --------------------------------------------------------------


def test_development_focus_grows_young_players_slowly(career: Engine) -> None:
    cfg = load_management().practice
    with career.connect() as conn:
        tid = _id(career)
        practice.set_focus(conn, tid, "development")
        young = {r.id: r.overall for r in conn.execute(select(player.c.id, player.c.overall)
                 .where(player.c.team_id == tid, player.c.enrolled_season >= 2025,
                        player.c.overall < player.c.potential))}
        conn.commit()
        advance(conn, "regular_season_end", sim=FakeSim())
        after = {r.id: r.overall for r in conn.execute(select(player.c.id, player.c.overall)
                 .where(player.c.id.in_(list(young))))}
        points: list[float] = list(conn.execute(select(player_state.c.dev_points)
                                   .where(player_state.c.player_id.in_(list(young)))).scalars())
    games = 12
    most = games * cfg.points_per_week * cfg.options["development"].development
    assert young and points
    gained = [after[i] - o for i, o in young.items()]
    assert max(gained) <= most // cfg.points_per_overall + 1
    assert sum(g > 0 for g in gained) > len(young) / 2


def test_recovery_scales_the_users_injuries() -> None:
    focus = load_management().practice.options["conditioning"]
    injuries = [{"team": "home", "weeks": 4}, {"team": "away", "weeks": 4},
                {"team": "home", "weeks": 0}]
    assert [i["weeks"] for i in practice.recovered(injuries, "home", focus)] == [3, 4, 0]


def test_a_long_injury_ends_the_season(career: Engine) -> None:
    with career.connect() as conn:
        qb = depth.read_depth(conn, _id(career))["QB"][0]
        advance(conn, "user_game", sim=FakeSim(injuries={USER: (qb, 20)}))
        advance(conn, "week", sim=FakeSim())  # the rest of the day: the week's clocks drop
        row = conn.execute(select(player_state).where(player_state.c.player_id == qb)).one()
        stories: list[str] = list(conn.execute(select(news.c.body).where(news.c.kind == "injury"))
                       .scalars())
    assert row.injury_weeks == 20 and row.season_ending
    assert any("ends his season" in body for body in stories)


def test_morale_follows_results_and_playing_time(career: Engine) -> None:
    with career.connect() as conn:
        tid = _id(career)
        other = _id(career, "michigan")
        chart = depth.read_depth(conn, tid)
        benched = chart["QB"][0]
        depth.write_depth(conn, tid, {"QB": chart["QB"][1:] + [benched]})
        practice.update_morale(conn, {tid: True, other: False}, tid)
        morale = {int(r.player_id): int(r.morale) for r in conn.execute(select(player_state))}
        backup = chart["QB"][1]
        theirs: list[int] = list(conn.execute(select(player.c.id).where(player.c.team_id == other))
                      .scalars())
    start = load_management().morale.start
    assert morale[backup] > start  # a win, and starting
    assert morale[benched] < morale[backup]  # the best QB, benched
    assert all(morale[i] < start for i in theirs)  # a loss


def test_a_career_from_before_m6_gets_its_management(career: Engine) -> None:
    from cfbcoach.persistence.schema import staff_history as history

    with career.connect() as conn:
        for table in (history, staff_table, team_state, depth_chart):
            conn.execute(table.delete())
        conn.commit()
        meta = read_career(conn)
        assert ensure_management(conn, meta, FakeSim())
        assert not ensure_management(conn, meta, FakeSim())
        n = conn.execute(select(func.count()).select_from(staff_table)).scalar()
        schemes: list[str] = list(conn.execute(select(team_scheme.c.plan)).scalars())
    assert n and all(json.loads(p) == {} for p in schemes)


def test_ai_teams_choose_playbooks_that_fit_leaning_to_their_coordinators(career: Engine) -> None:
    # The fake's fits: air raid 0.2 and spread RPO 0.1; 4-3 0.1 and 3-4 0.0.
    tid = _id(career, "michigan")
    with career.connect() as conn:
        conn.execute(update(team_scheme).where(team_scheme.c.team_id == tid)
                     .values(plan=json.dumps({"tempo": 70})))
        for role, column, book in (("OC", "offense", "spread-rpo"), ("DC", "defense", "4-3")):
            conn.execute(update(staff_table).where(staff_table.c.team_id == tid,
                                                   staff_table.c.role == role)
                         .values({column: book}))
        staff.choose_schemes(conn, FakeSim(), ["michigan"], season=2026)
        liked = conn.execute(select(team_scheme).where(team_scheme.c.team_id == tid)).one()
        conn.execute(update(staff_table).where(staff_table.c.team_id == tid,
                                               staff_table.c.role.in_(("HC", "OC")))
                     .values(offense="power-i"))
        staff.choose_schemes(conn, FakeSim(), ["michigan"], season=2026)
        fitted = conn.execute(select(team_scheme).where(team_scheme.c.team_id == tid)).one()
    assert (liked.offense, liked.defense) == ("spread-rpo", "4-3")
    assert fitted.offense == "air-raid"  # his favourite isn't on offer: the best fit
    assert json.loads(fitted.plan) == {"tempo": 70}
