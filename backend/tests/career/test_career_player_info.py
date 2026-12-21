"""Player information: overalls as the season began, a player's seasons, the draft watch and asking
a player to stay (career/season_start.py, history/stats.py, career/stay.py). On the fake
simulator (a passer's and a runner's lines per team per game)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, insert, select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import start_career
from cfbcoach.career.rosterplan import roster_plan
from cfbcoach.career.season_start import start_overalls
from cfbcoach.career.stay import (
    LIKELY,
    STAYING,
    WATCH,
    ask_to_stay,
    draft_watch,
    pitch,
    staying,
)
from cfbcoach.career.teams import load_teams_info
from cfbcoach.history.config import load_history
from cfbcoach.history.draft import board, early_rule
from cfbcoach.history.stats import player_seasons
from cfbcoach.history.tables import draft_entry
from cfbcoach.persistence.schema import news, player, player_season_start, stay_pitch


def _career(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


def _user_id(conn: Connection) -> int:
    meta = read_career(conn)
    return load_teams_info(conn, meta.season).by_key[meta.team].id


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
           ) -> Iterator[dict[str, Any]]:
    """A career at its start (checked there), two weeks in, the season's end and the rollover."""
    engine = _career(generated_world, tmp_path_factory.mktemp("player-info"))
    out: dict[str, Any] = {"engine": engine}
    with engine.connect() as conn:
        meta = read_career(conn)
        uid = _user_id(conn)
        out["start_rows"] = {int(r.player_id): int(r.overall) for r in conn.execute(
            select(player_season_start).where(player_season_start.c.season == 2026))}
        out["active"] = {int(r.id): int(r.overall) for r in conn.execute(
            select(player.c.id, player.c.overall).where(player.c.status == "active",
                                                        player.c.team_id.is_not(None),
                                                        player.c.years_pro.is_(None)))}
        out["watch"] = draft_watch(conn, meta, uid)
        out["board"] = [(int(r.id), int(r.team_id), int(r.enrolled_season), int(r.last_season))
                        for _, r in board(conn, load_teams_info(conn, 2026), 2026)]
        likely = sorted(pid for pid, w in out["watch"].items() if w.status == LIKELY)
        assert len(likely) >= 2, "Ohio State should have underclassmen the draft wants"
        out["pitch"] = pitch(conn, meta, likely[0])
        out["stays"] = ask_to_stay(conn, meta, likely[0])
        out["asked"] = likely[0]
        # The second is told he agreed, whatever the draw, to see the rest follow.
        conn.execute(insert(stay_pitch), [{"season": 2026, "player_id": likely[1], "chance": 0.5,
                                           "stays": True, "date": meta.game_date}])
        out["kept"] = likely[1]
        out["plan"] = roster_plan(conn, meta, load_teams_info(conn, 2026))
        out["watch_after"] = draft_watch(conn, meta, uid)
        conn.commit()
        advance(conn, "week", sim=FakeSim())
        advance(conn, "week", sim=FakeSim())
        out["seasons_mid"] = {pid: player_seasons(conn, pid, 2026) for pid in out["active"]
                              if player_seasons(conn, pid, 2026)}
        advance(conn, "season_end", sim=FakeSim())
        out["news"] = [(r.kind, r.headline, r.body) for r in conn.execute(
            select(news).where(news.c.season == 2026))]
        out["entries"] = {int(r.player_id): bool(r.declared) for r in conn.execute(
            select(draft_entry).where(draft_entry.c.season == 2026))}
        out["before_rollover"] = {int(r.id): int(r.overall) for r in conn.execute(
            select(player.c.id, player.c.overall).where(player.c.status == "active",
                                                        player.c.team_id.is_not(None),
                                                        player.c.years_pro.is_(None)))}
        advance(conn, "next_season", sim=FakeSim())
        out["after"] = {int(r.id): int(r.overall) for r in conn.execute(
            select(player.c.id, player.c.overall).where(player.c.status == "active",
                                                        player.c.team_id.is_not(None),
                                                        player.c.years_pro.is_(None)))}
        out["start_2027"] = start_overalls(conn, 2027, list(out["after"]))
        out["seasons_after"] = {pid: player_seasons(conn, pid, 2027)
                                for pid in out["seasons_mid"]}
    yield out
    engine.dispose()


def test_a_new_career_notes_every_overall_as_the_season_begins(season: dict[str, Any]) -> None:
    assert season["start_rows"] == season["active"]


def test_the_draft_watch_runs_the_drafts_own_rule(season: dict[str, Any]) -> None:
    cfg = load_history().draft
    watch = season["watch"]
    assert {w.status for w in watch.values()} <= {LIKELY, WATCH}
    for rank, (pid, _tid, enrolled, last) in enumerate(season["board"], start=1):
        if pid not in watch:
            continue
        rule = early_rule(cfg, 2026, enrolled, last)
        assert rule is not None and watch[pid].rank == rank
        if watch[pid].status == LIKELY:
            assert rank <= rule.best and watch[pid].chance == rule.chance
        else:
            assert rule.best < rank <= rule.best * cfg.watch and watch[pid].chance == 0
    assert any(w.status == WATCH for w in watch.values())


def test_asking_him_to_stay(season: dict[str, Any], generated_world: Path,
                            tmp_path: Path) -> None:
    spec = load_history().draft.stay
    p = season["pitch"]
    assert p.can_ask and spec.least <= p.chance <= spec.most and p.asked is None
    stays, chance = season["stays"]
    assert chance == p.chance
    # The answer is the career's: another copy of the same career gets the same one.
    engine = _career(generated_world, tmp_path / "again")
    with engine.connect() as conn:
        meta = read_career(conn)
        assert ask_to_stay(conn, meta, season["asked"]) == (stays, chance)
        # Once a season.
        again = pitch(conn, meta, season["asked"])
        assert not again.can_ask and again.asked == ("stays" if stays else "leaving")
        with pytest.raises(CareerError, match="asked him"):
            ask_to_stay(conn, meta, season["asked"])
        # Only a player who may leave.
        quiet = conn.execute(select(player.c.id).where(
            player.c.team_id == _user_id(conn), player.c.last_season == 2026)).scalar()
        assert not pitch(conn, meta, int(quiet)).can_ask
        with pytest.raises(CareerError):
            ask_to_stay(conn, meta, int(quiet))
    engine.dispose()


def test_a_player_who_agreed_stays_out_of_the_draft_and_in_the_plan(season: dict[str, Any]
                                                                     ) -> None:
    kept = season["kept"]
    assert season["watch_after"][kept].status == STAYING
    plan = {x["id"]: x for p in season["plan"]["positions"] for x in p["returning"]}
    assert plan[kept]["draft"] == 0
    assert plan[kept]["counted"] or plan[kept]["portal"] >= 0.5
    others = [pid for pid, w in season["watch_after"].items() if w.status == LIKELY]
    assert all(plan[pid]["draft"] > 0 for pid in others)
    assert kept not in season["entries"]  # he didn't declare
    if season["stays"][0]:
        assert season["asked"] not in season["entries"]


def test_the_news_warns_before_the_declarations(season: dict[str, Any]) -> None:
    warned = [n for n in season["news"] if n[1].startswith("Draft watch")]
    assert len(warned) == 1
    kind, headline, body = warned[0]
    assert kind == "draft" and "may leave early" in headline and "Ask" in body


def test_a_players_seasons(season: dict[str, Any]) -> None:
    mid = season["seasons_mid"]
    assert mid
    for _pid, lines in mid.items():
        [(year, _team, games, stats, current)] = lines
        assert year == 2026 and current and 1 <= games <= 2 and stats
    # After the rollover the season is stored, and reads the same.
    after = season["seasons_after"]
    for pid, lines in after.items():
        if not lines:
            continue  # he left (graduated, drafted)
        assert len(lines) == 1 and lines[0][0] == 2026 and not lines[0][4]
        assert lines[0][2] >= mid[pid][0][2]


def test_the_rollover_notes_overalls_before_the_offseasons_growth(season: dict[str, Any]
                                                                  ) -> None:
    before, after, start = season["before_rollover"], season["after"], season["start_2027"]
    assert set(start) == set(after)
    returning = [pid for pid in after if pid in before]
    assert returning and all(start[pid] == before[pid] for pid in returning)
    assert any(after[pid] != start[pid] for pid in returning)  # the offseason's growth shows
    new = [pid for pid in after if pid not in before]
    assert new and all(start[pid] == after[pid] for pid in new)  # freshmen as they came
    with season["engine"].connect() as conn:
        assert staying(conn, 2027) == set()


def test_the_player_routes(generated_world: Path, tmp_path: Path) -> None:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as api:
        assert api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                 "coach": "Dale Pruitt"}).status_code == 200
        roster = api.get(f"/api/teams/{USER}").json()["roster"]
        assert all(p["overall_start"] == p["overall"] for p in roster)
        likely = [p for p in roster if p["draft_watch"] == "likely"]
        assert likely and any(p["draft_watch"] == "watch" for p in roster)
        other = api.get("/api/teams/michigan").json()["roster"]
        assert all(p["draft_watch"] is None for p in other)  # the user's own only
        pid = likely[0]["id"]
        page = api.get(f"/api/players/{pid}").json()
        assert page["draft_watch"]["status"] == "likely" and page["stay"]["can_ask"]
        assert page["overall_start"] == page["overall"] and page["seasons"] == []
        assert page["career_stats"] is None
        asked = api.post(f"/api/players/{pid}/stay")
        assert asked.status_code == 200, asked.text
        body = asked.json()
        assert body["chance"] == page["stay"]["chance"] and isinstance(body["stays"], bool)
        again = api.post(f"/api/players/{pid}/stay")
        assert again.status_code == 422 and "asked him" in again.json()["detail"]
        page = api.get(f"/api/players/{pid}").json()
        assert page["stay"]["asked"] == ("stays" if body["stays"] else "leaving")
        assert page["draft_watch"]["status"] == ("staying" if body["stays"] else "likely")
        assert api.post("/api/players/999999999/stay").status_code == 404
        depth = api.get("/api/depth-chart").json()
        assert all(p["overall_start"] == p["overall"]
                   for pos in depth["positions"] for p in pos["players"])
        for to in ("week", "user_game"):  # his first game played
            assert api.post("/api/career/advance", json={"to": to}).status_code == 200
        ids = sorted(p["id"] for p in roster)  # the fake's passer and runner: the first, the last
        lines = [api.get(f"/api/players/{i}").json() for i in (ids[0], ids[-1])]
        played = [x for x in lines if x["seasons"]]
        assert played
        line = played[0]["seasons"][0]
        assert line["season"] == 2026 and line["current"] and line["team"]["key"] == USER
        assert played[0]["career_stats"]["games"] == line["games"]


def test_a_save_under_way_starts_its_season_from_todays_overalls(generated_world: Path,
                                                                 tmp_path: Path) -> None:
    from cfbcoach.persistence.database import write_meta
    from cfbcoach.persistence.migrations import migrate

    engine = _career(generated_world, tmp_path / "old")
    with engine.begin() as conn:
        conn.execute(update(player).where(player.c.id == select(player.c.id).where(
            player.c.status == "active").limit(1).scalar_subquery()).values(overall=99))
        player_season_start.drop(conn)
    write_meta(engine, {"schema_version": 9})
    migrate(engine)
    with engine.connect() as conn:
        rows = {int(r.player_id): int(r.overall) for r in conn.execute(
            select(player_season_start).where(player_season_start.c.season == 2026))}
        now = {int(r.id): int(r.overall) for r in conn.execute(
            select(player.c.id, player.c.overall).where(player.c.status == "active",
                                                        player.c.team_id.is_not(None)))}
    assert rows == now and 99 in rows.values()
    engine.dispose()
