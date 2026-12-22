"""The season's honours (M9): awards and All-Americans at the season's end, the NFL Draft and the
Hall of Fame at the rollover, and records. On the fake simulator (a passer's and a runner's lines
per team per game)."""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from statistics import median
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, func, select

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import start_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.history import records, stats, views
from cfbcoach.history.awards import candidates, watch_list
from cfbcoach.history.config import load_history
from cfbcoach.history.hall import player_case
from cfbcoach.history.stats import flat, production, season_lines
from cfbcoach.history.tables import (
    all_team,
    award,
    draft_entry,
    draft_pick,
    hall_of_fame,
    record_entry,
)
from cfbcoach.persistence.schema import news, player, player_game_stat, team


def _rows(conn: Connection, table: Any, *where: Any) -> list[Any]:
    return list(conn.execute(select(table).where(*where)))


def _career(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


def _snapshot(conn: Connection) -> dict[str, Any]:
    """What the season's end and the rollover decided."""
    return {
        "awards": [tuple(r) for r in conn.execute(select(award.c.award, award.c.conference,
                                                         award.c.rank, award.c.player_id,
                                                         award.c.staff_id, award.c.points)
                                                  .order_by(award.c.id))],
        "teams": [tuple(r) for r in conn.execute(select(all_team).order_by(
            all_team.c.scope, all_team.c.team_no, all_team.c.slot, all_team.c.place))],
        "draft": list(conn.execute(select(draft_pick).order_by(draft_pick.c.overall))),
        "records": [tuple(r) for r in conn.execute(select(record_entry).order_by(
            record_entry.c.scope, record_entry.c.kind, record_entry.c.stat, record_entry.c.rank))],
    }


@pytest.fixture(scope="module")
def honours(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
            ) -> Iterator[dict[str, Any]]:
    """A season to its end (checked there), then the rollover."""
    with pytest.MonkeyPatch.context() as mp:  # no real NFL schedule, as in the tests themselves
        mp.setenv("CFBCOACH_DATA_DIR", str(tmp_path_factory.mktemp("honours-data")))
        yield from _honours(generated_world, tmp_path_factory.mktemp("honours"))


def _honours(world: Path, folder: Path) -> Iterator[dict[str, Any]]:
    engine = _career(world, folder)
    out: dict[str, Any] = {"engine": engine}
    with engine.connect() as conn:
        advance(conn, "week", sim=FakeSim())
        advance(conn, "week", sim=FakeSim())
        meta = read_career(conn)
        out["watch"] = watch_list(conn, meta, load_teams_info(conn, meta.season))
        out["pool"] = candidates(conn, meta, load_teams_info(conn, meta.season))
        advance(conn, "season_end", sim=FakeSim())
        out["lines"] = season_lines(conn, 2026)
        out["game_max"] = _game_max(conn)
        out["entries"] = _rows(conn, draft_entry, draft_entry.c.season == 2026)
        out["active_before"] = {int(r.id) for r in _rows(conn, player, player.c.status == "active")}
        advance(conn, "next_season", sim=FakeSim())
        out["snapshot"] = _snapshot(conn)
    yield out
    engine.dispose()


def _game_max(conn: Connection) -> float:
    best = 0.0
    for r in conn.execute(select(player_game_stat.c.passing).where(
            player_game_stat.c.passing.is_not(None))):
        best = max(best, float(json.loads(r.passing)["yds"]))
    return best


def test_the_heisman_watch_mid_season(honours: dict[str, Any]) -> None:
    watch = honours["watch"]
    assert len(watch) == 10
    assert all(c.games > 0 for c in watch)
    assert [c.heisman for c in watch] == sorted((c.heisman for c in watch), reverse=True)


def test_home_keeps_the_watch_until_the_season_moves(generated_world: Path,
                                                     tmp_path: Path) -> None:
    """Home's Heisman watch is kept per state of the season, and the season's stat lines are
    added to as games come in: the same as working everything out afresh, before and after a
    week is played."""
    engine = _career(generated_world, tmp_path)
    with engine.connect() as conn:
        for _ in range(4):  # the season's start, then three weeks
            advance(conn, "week", sim=FakeSim())
        first = views.watch(conn)
        assert first["players"] and views.watch(conn) == first
        views._WATCH_CACHE.clear()
        assert views._watch(conn) == first
        advance(conn, "week", sim=FakeSim())
        kept = views.watch(conn)  # its lines added to the ones already read
        assert kept != first
        views._WATCH_CACHE.clear()
        stats._RUNNING.clear()
        assert views._watch(conn) == kept
    engine.dispose()


def test_the_watch_matches_the_full_scoring(honours: dict[str, Any]) -> None:
    """The watch works out only the Heisman scores it shows: the same as the full scoring's."""
    full = sorted((c for c in honours["pool"] if c.games > 0), key=lambda c: (-c.heisman, c.id))
    assert [(c.id, c.heisman) for c in honours["watch"]] == [(c.id, c.heisman) for c in full[:10]]


def test_every_award_has_a_winner(honours: dict[str, Any]) -> None:
    with honours["engine"].connect() as conn:
        winners = {r.award: r for r in _rows(conn, award, award.c.season == 2026,
                                             award.c.rank == 1, award.c.conference == "")}
        for d in load_history().awards.list:
            assert d.key in winners, d.key
        assert winners["coach_of_the_year"].staff_id is not None
        assert winners["broyles"].staff_id is not None
        positions = {int(r.id): r.position
                     for r in conn.execute(select(player.c.id, player.c.position))}
        for d in load_history().awards.list:
            if d.positions:
                assert positions[winners[d.key].player_id] in d.positions, d.key
        poy = _rows(conn, award, award.c.season == 2026, award.c.award.like("poy-%"))
        assert len({r.conference for r in poy}) >= 9


def test_the_heisman_vote(honours: dict[str, Any]) -> None:
    cfg = load_history().awards
    with honours["engine"].connect() as conn:
        vote = sorted(_rows(conn, award, award.c.season == 2026, award.c.award == "heisman"),
                      key=lambda r: r.rank)
        assert 4 <= len(vote) <= cfg.heisman.shown
        assert [r.points for r in vote] == sorted((r.points for r in vote), reverse=True)
        assert sum(r.first_place for r in vote) <= cfg.heisman.voters
        finalists = [r for r in vote if r.finalist]
        assert len(finalists) == cfg.heisman.finalists and vote[0].finalist
        # The winner's stats beat the median finalist's.
        lines = honours["lines"][0]
        made = {r.player_id: production(flat(lines.get(r.player_id, {})), cfg) for r in finalists}
        assert made[vote[0].player_id] >= median(made.values())
        assert any(n.kind == "award" and "Heisman" in n.headline
                   for n in _rows(conn, news, news.c.season == 2026))


def test_all_america_and_all_conference_teams(honours: dict[str, Any]) -> None:
    slots = load_history().all_teams.slots
    with honours["engine"].connect() as conn:
        aa = _rows(conn, all_team, all_team.c.season == 2026, all_team.c.scope == "all-america")
        # The fake simulator has no return men: every other slot is filled on all three teams.
        size = sum(n for slot, n in slots.items() if slot != "RET")
        assert Counter(r.team_no for r in aa if r.slot != "RET") == {1: size, 2: size, 3: size}
        assert len({r.player_id for r in aa}) == len(aa)  # nobody twice
        conf = _rows(conn, all_team, all_team.c.season == 2026, all_team.c.scope != "all-america")
        assert {r.team_no for r in conf} == {1, 2}


def test_the_draft(honours: dict[str, Any]) -> None:
    cfg = load_history().draft
    picks = honours["snapshot"]["draft"]
    assert len(picks) == 257 == cfg.picks
    assert Counter(p.round for p in picks) == dict(enumerate(cfg.rounds, start=1))
    assert [p.overall for p in picks] == list(range(1, 258))
    entries = honours["entries"]
    assert any(e.declared for e in entries) and any(not e.declared for e in entries)
    with honours["engine"].connect() as conn:
        drafted = [p.player_id for p in picks]
        rows = {int(r.id): r for r in _rows(conn, player, player.c.id.in_(drafted))}
        # Drafted players are rookies in the NFL now (cut, some of them), and never at a college.
        pros: set[int] = set(conn.execute(
            select(team.c.id).where(team.c.league == "nfl")).scalars())
        wrong = [(p, rows[p].status, rows[p].team_id) for p in drafted
                 if rows[p].years_pro != 0 or rows[p].team_id not in {None, *pros}]
        assert not wrong, wrong[:5]
        undrafted_early = [e.player_id for e in entries
                           if e.declared and e.player_id not in drafted]
        assert all(r.team_id in {None, *pros}
                   for r in _rows(conn, player, player.c.id.in_(undrafted_early)))
        assert conn.execute(select(func.count()).select_from(news).where(
            news.c.kind == "draft", news.c.season == 2027)).scalar()


def test_records(honours: dict[str, Any]) -> None:
    keep = load_history().records.keep
    with honours["engine"].connect() as conn:
        lists: dict[tuple[str, str, str], list[Any]] = {}
        for r in conn.execute(select(record_entry).order_by(record_entry.c.rank)):
            lists.setdefault((r.scope, r.kind, r.stat), []).append(r)
    for rows in lists.values():
        assert len(rows) <= keep
        assert [r.value for r in rows] == sorted((r.value for r in rows), reverse=True)
    fbs_game = lists[("fbs", "game", "pass_yds")]
    assert fbs_game[0].value == honours["game_max"]
    assert ("fbs", "season", "rush_yds") in lists and ("fbs", "career", "pass_yds") in lists
    assert (USER, "game", "pass_yds") in lists


def test_a_record_falls(honours: dict[str, Any]) -> None:
    """A later season's better line breaks a list's record, with news."""
    with honours["engine"].connect() as conn:
        top = conn.execute(select(record_entry).where(
            record_entry.c.scope == "fbs", record_entry.c.kind == "season",
            record_entry.c.stat == "pass_yds", record_entry.c.rank == 1)).first()
        assert top is not None
        better = records.Entry(top.value + 1, int(top.player_id) + 1, int(top.team_id), 2027,
                               None, "2027-12-01")
        headlines = records._apply(conn, "season", {("fbs", "pass_yds"): [better]}, 2027,
                                   "2027-12-01", USER, None)
        assert headlines and "FBS single-season record" in headlines[0]
        conn.rollback()


def test_the_hall_of_fame(honours: dict[str, Any]) -> None:
    cfg = load_history().hall_of_fame
    with honours["engine"].connect() as conn:
        for r in _rows(conn, hall_of_fame):
            assert r.score >= cfg.bar and r.summary
        heisman = conn.execute(select(award.c.player_id).where(
            award.c.award == "heisman", award.c.rank == 1, award.c.season == 2026)).scalar()
        case = player_case(conn, [int(heisman)], cfg, 2027)
        assert case[int(heisman)][0] >= cfg.heisman


def test_the_honours_are_deterministic(honours: dict[str, Any], generated_world: Path,
                                       tmp_path: Path) -> None:
    engine = _career(generated_world, tmp_path / "again")
    with engine.connect() as conn:
        advance(conn, "next_season", sim=FakeSim())
        again = _snapshot(conn)
    engine.dispose()
    assert again == honours["snapshot"]


def test_the_honours_routes(generated_world: Path, tmp_path: Path) -> None:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as api:
        for path in ("/api/awards", "/api/awards/watch", "/api/draft", "/api/records",
                     "/api/hall-of-fame"):
            assert api.get(path).status_code == 409, path
        assert api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                 "coach": "Dale Pruitt"}).status_code == 200
        assert api.get("/api/awards/watch").json()["players"] == []  # nothing played yet
        defaults = api.get("/api/scheme").json()["defaults"]
        assert all(isinstance(v, int) for v in defaults.values())
        for _ in range(8):  # to the first game week, then until the watch opens (week 3)
            assert api.post("/api/career/advance", json={"to": "week"}).status_code == 200
            watch = api.get("/api/awards/watch").json()
            if watch["players"]:
                break
        assert not watch["final"] and len(watch["players"]) == 10
        assert api.post("/api/career/advance", json={"to": "next_season"}).status_code == 200

        awards = api.get("/api/awards").json()
        assert awards["season"] == 2026 and awards["seasons"] == [2026]
        assert awards["heisman"][0]["points"] > 0 and awards["heisman"][0]["finalist"]
        assert all(a["winner"] for a in awards["awards"])
        assert len(awards["all_america"]) == 3 and awards["all_conference"]["teams"]
        assert api.get("/api/awards/watch").json()["players"] == []  # a new season
        draft = api.get("/api/draft").json()
        assert draft["year"] == 2027 and sum(len(r["picks"]) for r in draft["rounds"]) == 257
        assert draft["team"]["key"] == USER and draft["upcoming"] is None
        assert api.get("/api/draft?year=1999").status_code == 404
        fbs = api.get("/api/records?scope=fbs").json()
        assert fbs["scope"] == "fbs" and fbs["since"] == 2026
        assert {k["kind"] for k in fbs["kinds"]} == {"game", "season", "career"}
        assert api.get("/api/records").json()["team"]["key"] == USER
        hall = api.get("/api/hall-of-fame").json()
        assert hall["your_coach"]["name"] == "Dale Pruitt" and hall["bar"] > 0
