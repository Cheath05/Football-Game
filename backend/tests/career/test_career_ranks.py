"""The "#12" before a ranked team's name (docs/SEASON.md, "Ranks before team names"): the AP top 25
as it stands (GET /api/ranks), last season's final poll before this season's first, and a game's
ranks going into its week."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import USER, FakeSim
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, delete, insert, select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import queries
from cfbcoach.career.loop import advance
from cfbcoach.persistence.schema import game, poll, team


def _preseason(conn: Connection) -> dict[int, int]:
    rows = conn.execute(select(poll.c.team_id, poll.c.rank).where(
        poll.c.season == 2026, poll.c.poll == "ap", poll.c.week == 0,
        poll.c.rank.is_not(None)))
    return {int(tid): int(rank) for tid, rank in rows}


def test_the_ranks_are_the_latest_ap_poll(career: Engine) -> None:
    with career.connect() as conn:
        preseason = _preseason(conn)
        keys = {int(r.id): str(r.key) for r in conn.execute(select(team.c.id, team.c.key))}
        out = queries.current_ranks(conn)
    assert (out["season"], out["week"], out["label"]) == (2026, 0, "Preseason")
    assert len(out["ranks"]) == 25
    assert out["ranks"] == {keys[tid]: rank for tid, rank in preseason.items()}
    assert list(out["ranks"].values()) == list(range(1, 26))  # best first


def test_before_the_seasons_first_poll_last_seasons_final_one(career: Engine) -> None:
    with career.connect() as conn:
        # Make the preseason poll last season's final one (week 16), and leave this season none.
        conn.execute(update(poll).where(poll.c.season == 2026).values(season=2025, week=16))
        conn.commit()
        last = {int(t): int(r) for t, r in conn.execute(
            select(poll.c.team_id, poll.c.rank).where(
                poll.c.season == 2025, poll.c.poll == "ap", poll.c.rank.is_not(None)))}
        out = queries.current_ranks(conn)
        found = queries.ap_poll(conn, 2026, 3)
        view_ranks = queries.View(conn).ap_ranks()
        schedule = queries.schedule(conn)
    assert (out["season"], out["week"], out["label"]) == (2025, 16, "2025 final")
    assert len(out["ranks"]) == 25
    assert found is not None and (found.season, found.week, found.ranks) == (2025, 16, last)
    assert view_ranks == out["ranks"]
    assert schedule["team"]["rank"] == out["ranks"].get(USER)


def test_no_poll_at_all(career: Engine) -> None:
    with career.connect() as conn:
        conn.execute(delete(poll))
        conn.commit()
        out = queries.current_ranks(conn)
        assert queries.ap_poll(conn, 2026) is None
    assert out == {"season": 2026, "week": None, "label": None, "ranks": {}}


def test_a_games_ranks_are_the_poll_going_into_its_week(career: Engine) -> None:
    with career.connect() as conn:
        preseason = _preseason(conn)
        ranked = next(iter(preseason))
        row = conn.execute(select(game.c.id, game.c.home_id, game.c.away_id).where(
            game.c.season == 2026, (game.c.home_id == ranked) | (game.c.away_id == ranked))
            .order_by(game.c.week)).first()
        assert row is not None
        ranks = queries.game_ranks(conn, int(row.id))
        # A later poll doesn't change the ranks a game went in with.
        conn.execute(insert(poll), [{"season": 2026, "poll": "ap", "week": 30, "rank": None,
                                     "team_id": ranked, "points": 1, "first_place": 0}])
        conn.commit()
        assert queries.game_ranks(conn, int(row.id)) == ranks
        assert queries.game_ranks(conn, 10**9) == {"home": None, "away": None}
    assert ranks == {"home": preseason.get(int(row.home_id)),
                     "away": preseason.get(int(row.away_id))}


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close_all()


def test_the_api(api: TestClient) -> None:
    assert api.get("/api/ranks").status_code == 409  # no career
    started = api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                "coach": "Pat Smith"})
    assert started.status_code == 200, started.text
    out = api.get("/api/ranks").json()
    assert set(out) == {"season", "week", "label", "ranks"} and len(out["ranks"]) == 25
    step = api.post("/api/career/advance", json={"to": "user_game"}).json()
    line = step["user_games"][0]
    report = api.get(f"/api/games/{line['game_id']}").json()
    # The user's game is next: the latest poll is the one going into its week.
    now = api.get("/api/ranks").json()["ranks"]
    for side in ("home", "away"):
        assert report[side]["rank"] == line[side]["rank"]
        assert report[side]["rank"] == now.get(report[side]["key"])


def test_advancing_keeps_the_game_ranks_as_they_were(career: Engine) -> None:
    with career.connect() as conn:
        advance(conn, "user_game", sim=FakeSim())
        played = conn.execute(select(game.c.id).where(game.c.status == "final")
                              .order_by(game.c.week, game.c.id)).scalars().first()
        assert played is not None
        before = queries.game_ranks(conn, int(played))
        for _ in range(3):
            advance(conn, "week", sim=FakeSim())
        assert queries.game_ranks(conn, int(played)) == before
