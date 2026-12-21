"""The wider world: national leaders and the Heisman watch's reasons, rivalry trophies, the
athletic director's goals (and the hot seat they feed), and quick results for conferences the
user doesn't follow. On the fake simulator (its engine games give a passer's and a runner's
lines; quick games make up every line)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import coach, goals, quick, trophies
from cfbcoach.career.loop import advance, career_calendar
from cfbcoach.career.meta import CareerSettings, read_career
from cfbcoach.career.new import start_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.coach import load_coach
from cfbcoach.history.leaders import leaders
from cfbcoach.persistence.schema import game, player_game_stat, team

SKIPPED = "sec"  # a conference Ohio State's coach doesn't follow


@pytest.fixture(scope="module")
def quick_season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
                 ) -> Iterator[dict[str, Any]]:
    """A season with quick results on, to its end, then over to the next one."""
    engine = open_copy(generated_world, tmp_path_factory.mktemp("quick"))
    sim = FakeSim()
    out: dict[str, Any] = {"engine": engine, "sim": sim}
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Quick Coach", seed=SEED, sim=sim,
                     settings=CareerSettings(quick_results=True, followed=["acc"]))
        conn.commit()
        advance(conn, "week", sim=sim)
        advance(conn, "week", sim=sim)
        meta = read_career(conn)
        out["early_goals"] = goals.progress(conn, meta, load_teams_info(conn, meta.season))
        advance(conn, "season_end", sim=sim)
        meta = read_career(conn)
        out["leaders_2026"] = leaders(conn, 2026, SKIPPED)
        out["coach"] = coach.read_coach(conn)
        out["trophies"] = trophies.trophies_view(conn)
        out["lines_by_game"] = {}
        for r in conn.execute(select(player_game_stat)):
            out["lines_by_game"].setdefault(int(r.game_id), []).append(r)
        advance(conn, "next_season", sim=sim)
        out["stored_leaders"] = leaders(conn, 2026, SKIPPED)
        out["goals_2027"] = goals.season_goals(conn, read_career(conn),
                                               load_teams_info(conn, 2027))
    yield out
    engine.dispose()


def test_quick_games_skip_the_engine_and_still_make_lines(quick_season: dict[str, Any]) -> None:
    engine: Engine = quick_season["engine"]
    played = set(quick_season["sim"].played)
    with engine.connect() as conn:
        teams = load_teams_info(conn, 2026)
        rows = list(conn.execute(select(game).where(game.c.season == 2026,
                                                    game.c.kind == "regular")))
        sec = [r for r in rows if teams.by_id[r.home_id].conference == SKIPPED
               and teams.by_id[r.away_id].conference == SKIPPED]
        followed = [r for r in rows if "big-ten" in (teams.by_id[r.home_id].conference,
                                                     teams.by_id[r.away_id].conference)
                    and teams.by_id[r.home_id].level == teams.by_id[r.away_id].level == "FBS"]
        assert sec and followed
        assert not {r.key for r in sec} & played  # quick: never on the engine
        assert {r.key for r in followed} <= played  # the user's conference: always the engine
        assert all(r.status == "final" for r in sec)
        lines = quick_season["lines_by_game"][sec[0].id]  # before the rollover pruned them
        groups = {g for r in lines for g in ("passing", "rushing", "receiving", "defense",
                                             "kicking") if getattr(r, g) is not None}
        assert groups == {"passing", "rushing", "receiving", "defense", "kicking"}
        # The lines add up to the score's touchdowns and the passer's yards.
        home_lines = [r for r in lines if r.team_id == sec[0].home_id]
        passing = [json.loads(r.passing) for r in home_lines if r.passing]
        receiving = [json.loads(r.receiving) for r in home_lines if r.receiving]
        assert sum(p["yds"] for p in passing) == sum(r["yds"] for r in receiving)
        assert sum(p["comp"] for p in passing) == sum(r["rec"] for r in receiving)


def test_a_skipped_conference_has_leaders(quick_season: dict[str, Any]) -> None:
    for out in (quick_season["leaders_2026"], quick_season["stored_leaders"]):
        assert out["season"] == 2026 and out["conference"] == SKIPPED
        by_key = {c["key"]: c["leaders"] for c in out["categories"]}
        for key in ("pass_yds", "rush_yds", "rec_yds", "rec", "tkl", "sacks", "pass_rating"):
            assert by_key[key], key
            assert all(x["team"]["conference"] == SKIPPED for x in by_key[key])
            values = [x["value"] for x in by_key[key]]
            assert values == sorted(values, reverse=True)
    # The stored season totals (after the rollover) agree with the game lines.
    assert ([x["player"]["id"] for x in quick_season["leaders_2026"]["categories"][0]["leaders"]]
            == [x["player"]["id"]
                for x in quick_season["stored_leaders"]["categories"][0]["leaders"]])
    assert not quick_season["stored_leaders"]["current"]


def test_quick_lines_are_deterministic_and_score_shaped() -> None:
    for points in (0, *range(2, 80)):
        td, xp, two, fg, safety = quick.scoring(points)
        assert 6 * td + xp + 2 * two + 3 * fg + 2 * safety == points
    squad = {"QB": [quick.Man(1, "A B", "QB", 1)], "RB": [quick.Man(2, "C D", "RB", 2)],
             "WR": [quick.Man(3, "E F", "WR", 3)], "K": [quick.Man(4, "G H", "K", 4)],
             "LB": [quick.Man(5, "I J", "LB", 5)], "CB": [quick.Man(6, "K L", "CB", 6)]}
    a = quick.make_lines(SEED, "2026-W03-a@b", (31, 17), (squad, squad))
    b = quick.make_lines(SEED, "2026-W03-a@b", (31, 17), (squad, squad))
    assert a == b
    stats, lines = a
    assert stats[0]["rush_td"] + stats[0]["pass_td"] == quick.scoring(31)[0]
    kick = lines[0]["kicking"][0]
    assert 3 * kick["fgm"] + kick["xpm"] + 6 * quick.scoring(31)[0] + 2 * quick.scoring(31)[2] \
        + 2 * quick.scoring(31)[4] == 31


def test_quick_results_off_changes_nothing(generated_world: Path, tmp_path: Path) -> None:
    engine = open_copy(generated_world, tmp_path / "saves")
    with engine.connect() as conn:
        meta = start_career(conn, mode="classic", team=USER, coach="Off", seed=SEED,
                            sim=FakeSim())
        teams = load_teams_info(conn, meta.season)
        follow = quick.followed(meta, teams)
        rows = list(conn.execute(select(game).where(game.c.season == meta.season)))
        assert not any(quick.is_quick(meta, teams, r, follow) for r in rows)
        on = meta.model_copy(update={"settings": CareerSettings(quick_results=True)})
        assert any(quick.is_quick(on, teams, r, quick.followed(on, teams)) for r in rows)
        conn.rollback()
    engine.dispose()


def test_trophies_follow_the_games(quick_season: dict[str, Any]) -> None:
    view = quick_season["trophies"]
    played = [t for t in view["trophies"] if t["meetings"]]
    assert played, "no trophy game was played"
    for t in played:
        latest = t["meetings"][0]
        assert t["holder"]["key"] == latest["winner"]
        assert sum(s["wins"] for s in t["series"]) == len(t["meetings"])
        assert t["held_since"] <= latest["season"]
    bunyan = next(t for t in view["trophies"] if t["key"] == "paul-bunyan-trophy")
    assert bunyan["rivalry"] is None and len(bunyan["meetings"]) == 1
    mine = {t["key"] for t in view["trophies"] if USER in (x["key"] for x in t["teams"])}
    assert set(view["yours"]) == mine
    won = {w["key"] for s in view["won"] for w in s["trophies"]}
    assert won == {k for k in view["holding"]}


def test_the_ads_goals(quick_season: dict[str, Any]) -> None:
    early = quick_season["early_goals"]
    kinds = [p.goal.kind for p in early]
    assert 2 <= len(early) <= load_coach().goals.most
    assert kinds[0] == "wins" and "playoff" in kinds  # Ohio State: a playoff program
    assert all(p.progress for p in early)
    assert all(p.status in get_args(goals.Status) for p in early)
    state = quick_season["coach"]
    season = state.history[-1]
    assert season.season == 2026 and [g.text for g in season.goals] == [p.goal.text
                                                                       for p in early]
    wins_goal = season.goals[0]
    assert wins_goal.met == (season.wins >= int(wins_goal.text.split()[1]))
    assert quick_season["goals_2027"]  # new goals with the new season


def test_goals_wait_for_evidence(generated_world: Path, tmp_path: Path) -> None:
    # On July 1 nothing has been played or signed: no goal can be behind yet, and none of them
    # heats the seat. A small program's AD asks for a top-60 class: "Not started".
    engine = open_copy(generated_world, tmp_path / "small")
    try:
        with engine.connect() as conn:
            small = conn.execute(select(team.c.key).where(team.c.level == "FBS")
                                 .order_by(team.c.prestige, team.c.key).limit(1)).scalar()
            assert small is not None
            start_career(conn, mode="coach", team=str(small), coach="Small Coach", seed=SEED,
                         sim=FakeSim())
            conn.commit()
            meta = read_career(conn)
            teams = load_teams_info(conn, meta.season)
            items = goals.progress(conn, meta, teams)
            by_kind = {p.goal.kind: p for p in items}
            assert "recruiting" in by_kind
            assert by_kind["recruiting"].status == "not_started"
            assert by_kind["recruiting"].progress == "No commitments yet"
            assert by_kind["wins"].status == "not_started"
            assert all(p.status in ("not_started", "open") for p in items), items
            assert goals.heat(items) == 0
            # One modest commit, and a better class elsewhere: short of a top-1 mark, but too
            # young to judge until the early signing period.
            from cfbcoach.recruiting.tables import recruit

            ids = [int(r) for r in conn.scalars(select(recruit.c.id).where(
                recruit.c.class_year == meta.season + 1, recruit.c.team_id.is_(None))
                .order_by(recruit.c.rating, recruit.c.id))]
            user_id, other = teams.by_key[meta.team].id, teams.by_key[USER].id
            conn.execute(recruit.update().where(recruit.c.id == ids[0])
                         .values(team_id=user_id, status="committed"))
            conn.execute(recruit.update().where(recruit.c.id.in_(ids[-3:]))
                         .values(team_id=other, status="committed"))
            top1 = [goals.Goal("recruiting", "Sign the top recruiting class", target=1)]
            young = goals.progress(conn, meta, teams, top1)[0]
            assert young.status == "in_progress" and young.progress.startswith("#")
            signing = career_calendar(meta).early_signing.start
            later = meta.model_copy(update={"game_date": signing.isoformat()})
            assert goals.progress(conn, later, teams, top1)[0].status == "behind"
    finally:
        engine.dispose()


def test_goals_heat_is_bounded() -> None:
    cfg = load_coach().goals
    g = goals.Goal("wins", "Win 9 games", target=9)
    many = [goals.GoalProgress(g, "missed", "") for _ in range(10)]
    assert goals.heat(many, cfg) == cfg.effects.heat_cap
    assert goals.heat([goals.GoalProgress(g, "met", "")] * 10, cfg) == -cfg.effects.heat_cap
    assert goals.last_heat(0, 10, cfg) == cfg.effects.last_cap
    assert goals.settled([goals.GoalProgress(g, "on_track", "x")])[0].status == "missed"


def test_the_routes(generated_world: Path, tmp_path: Path) -> None:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as api:
        for path in ("/api/leaders", "/api/trophies", "/api/settings/quick-results"):
            assert api.get(path).status_code == 409, path
        assert api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                 "coach": "Route Coach"}).status_code == 200
        quick_out = api.get("/api/settings/quick-results").json()
        assert quick_out["on"] is False and quick_out["own"] == "big-ten"
        assert any(c["key"] == SKIPPED for c in quick_out["conferences"])
        put = api.put("/api/settings/quick-results", json={"on": True, "followed": ["acc"]})
        assert put.status_code == 200 and put.json()["followed"] == ["acc"]
        assert api.put("/api/settings/quick-results",
                       json={"on": True, "followed": ["nope"]}).status_code == 422
        # The playoff setting keeps quick results as they are.
        api.put("/api/settings", json={"cfp_format": "12"})
        assert api.get("/api/settings/quick-results").json()["on"] is True

        coach_out = api.get("/api/coach").json()
        assert coach_out["goals"]["goals"] and coach_out["goals"]["season"] == 2026
        assert "goals_heat" in coach_out["hot_seat"]
        watch = api.get("/api/awards/watch").json()
        assert watch["players"] == [] and watch["starts_after"] == 2
        for _ in range(8):  # to game week, then until two weeks of games are played
            assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
            watch = api.get("/api/awards/watch").json()
            if watch["players"]:
                break
        assert watch["weeks_played"] >= 2 and len(watch["players"]) == 10
        assert all(" · " in p["reason"] for p in watch["players"])
        board = api.get("/api/leaders").json()
        assert board["current"] and board["seasons"] == [2026]
        assert {c["key"] for c in board["categories"]} >= {"pass_yds", "tkl", "def_int"}
        assert api.get("/api/leaders?season=1999").status_code == 404
        assert api.get("/api/leaders?conference=nope").status_code == 404
        assert api.get("/api/trophies").json()["team"]["key"] == USER
