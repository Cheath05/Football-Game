"""What the play-test asked for: players' class and potential (the staff's estimate for the user's
own players, a range for everyone else's) on the depth chart, roster and player page; conference
titles in the history; and the projected playoff under the CFP rankings. On the fake simulator."""

from collections.abc import Iterator
from pathlib import Path
from statistics import mean
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.depth import depth_view
from cfbcoach.career.history import history
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import ensure_management, start_career
from cfbcoach.career.polls import latest_week
from cfbcoach.career.potential import load_potential, own_sd, potentials
from cfbcoach.career.projection import projection
from cfbcoach.career.teams import load_teams_info
from cfbcoach.persistence.schema import champion, player, team, team_season
from cfbcoach.world.generate import DEV_TRAITS


def _roster(conn: Connection, key: str) -> list[Any]:
    tid = conn.execute(select(team.c.id).where(team.c.key == key)).scalar_one()
    return list(conn.execute(select(player).where(player.c.team_id == tid,
                                                  player.c.status == "active")))


# --- Potential ------------------------------------------------------------------------------------


def test_the_staff_estimate_of_his_own_players_is_close_and_shows_the_trait(career: Engine
                                                                            ) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        mine = _roster(conn, USER)
        seen = potentials(conn, meta, [p.id for p in mine])
    assert len(seen) == len(mine) > 50
    errors = []
    for p in mine:
        v = seen[p.id]
        true = max(int(p.potential), int(p.overall))
        assert v["own"] and v["trait"] == p.dev_trait and v["trait"] in DEV_TRAITS
        assert int(p.overall) <= v["low"] <= v["value"] <= v["high"] <= 99
        assert v["high"] - v["low"] <= 6  # a small ±, useful for decisions
        errors.append(abs(v["value"] - true))
    assert mean(errors) <= 2.0
    assert max(errors) <= 8


def test_other_teams_players_get_a_range_without_the_trait(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        theirs = _roster(conn, "michigan")
        seen = potentials(conn, meta, [p.id for p in theirs])
    inside = 0
    for p in theirs:
        v = seen[p.id]
        assert not v["own"] and v["trait"] is None
        assert int(p.overall) <= v["low"] <= v["value"] <= v["high"] <= 99
        inside += v["low"] <= max(int(p.potential), int(p.overall)) <= v["high"]
    assert inside / len(theirs) >= 0.75  # a scouted range, not the truth


def test_the_estimate_narrows_with_time_in_the_program_and_a_better_coach() -> None:
    cfg = load_potential().own
    by_year = [own_sd(cfg, years, 60) for years in range(1, 6)]
    assert by_year == sorted(by_year, reverse=True) and by_year[0] > by_year[-1]
    assert own_sd(cfg, 1, 90) < own_sd(cfg, 1, 60) < own_sd(cfg, 1, 30)


def test_estimates_are_deterministic_and_none_outside_a_career(career: Engine,
                                                                generated_world: Path) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        ids = [p.id for p in _roster(conn, USER)]
        assert potentials(conn, meta, ids) == potentials(conn, meta, ids)
        later = potentials(conn, meta.model_copy(update={"season": meta.season + 1}), ids)
        assert later != potentials(conn, meta, ids)  # drawn afresh each season
        assert potentials(conn, None, ids) == {}


def test_the_depth_chart_shows_class_and_potential(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        ensure_management(conn, meta, FakeSim())
        conn.commit()
        tid = load_teams_info(conn, meta.season).by_key[USER].id
        view = depth_view(conn, tid)
    rows = [r for pos in view["positions"] for r in pos["players"]]
    assert rows
    for r in rows:
        assert r["class_label"] in ("Fr", "So", "Jr", "Sr", "5th")
        assert r["class_year"] >= 1 and 0 <= r["seasons_left"] <= 5
        assert r["potential"]["own"] and r["potential"]["value"] >= r["overall"]


def test_the_roster_player_and_depth_routes_carry_potential(generated_world: Path,
                                                             tmp_path: Path) -> None:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as api:
        base = api.get(f"/api/teams/{USER}").json()  # the base world: hidden
        assert all(p["potential"] is None for p in base["roster"])
        assert api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                 "coach": "Dale Pruitt"}).status_code == 200
        roster = api.get(f"/api/teams/{USER}").json()["roster"]
        assert all(p["potential"]["own"] and p["potential"]["trait"] for p in roster)
        assert all(0 <= p["seasons_left"] <= 5 for p in roster)
        other = api.get("/api/teams/michigan").json()["roster"]
        assert all(not p["potential"]["own"] and p["potential"]["trait"] is None for p in other)
        one = api.get(f"/api/players/{roster[0]['id']}").json()
        assert one["potential"] == roster[0]["potential"]
        chart = api.get("/api/depth-chart").json()
        row = chart["positions"][0]["players"][0]
        assert {"class_label", "seasons_left", "potential"} <= set(row)


# --- A season: the projected playoff, then conference titles in the history -----------------------


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
           ) -> Iterator[dict[str, Any]]:
    """Weeks until the committee's first ranking (the projection there), then the season's end."""
    engine = open_copy(generated_world, tmp_path_factory.mktemp("scouting"))
    out: dict[str, Any] = {"engine": engine}
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Dale Pruitt", seed=SEED,
                     sim=FakeSim())
        conn.commit()
        out["before"] = projection(conn)
        for _ in range(30):
            if latest_week(conn, 2026, "cfp") is not None:
                break
            advance(conn, "week", sim=FakeSim())
        out["projected"] = projection(conn)
        out["again"] = projection(conn)
        advance(conn, "season_end", sim=FakeSim())
        out["selected"] = projection(conn)
        out["history"] = history(conn)
        out["seasons"] = list(conn.execute(select(team_season).where(team_season.c.season == 2026)))
        out["champions"] = {str(k): int(t) for k, t in conn.execute(
            select(champion.c.kind, champion.c.team_id).where(champion.c.season == 2026))}
        teams = load_teams_info(conn, 2026)
        out["teams"] = teams
    yield out
    engine.dispose()


def test_no_projection_before_the_committee_ranks(season: dict[str, Any]) -> None:
    assert season["before"]["cfp"] is None and not season["before"]["selected"]


def test_the_projected_bracket_seeds_twelve_with_the_leaders_bids(season: dict[str, Any]
                                                                  ) -> None:
    p = season["projected"]
    assert not p["selected"] and p["week"] is not None
    cfp = p["cfp"]
    assert cfp is not None and cfp["format"] == "twelve-team" and cfp["teams"] == 12
    field = cfp["field"]
    assert [e["seed"] for e in field] == list(range(1, 13))
    assert sum(e["bye"] for e in field) == 4 and all(e["bye"] == (e["seed"] <= 4) for e in field)
    teams = season["teams"]
    p4 = {c["team"]["key"] for c in p["champions"]
          if teams.conference_tiers[c["conference"]] == "P4"}
    keys = {e["team"]["key"] for e in field}
    assert len(p4) == 4 and p4 <= keys  # the Power Four leaders take their automatic bids
    assert {e["team"]["key"] for e in field if e["bid"] == "power-four-champion"} == p4
    assert all(e["champion_of"] for e in field if e["bid"] == "power-four-champion")
    assert sum(e["bid"] == "group-of-six" for e in field) == 1
    # The real bracket code: first round 5-12, 6-11, 7-10, 8-9 on campus, then the byes.
    first = cfp["rounds"][0]["games"]
    assert len(first) == 4
    assert sorted(sorted(t["seed"] for t in g["teams"]) for g in first) == [
        [5, 12], [6, 11], [7, 10], [8, 9]]
    assert [len(r["games"]) for r in cfp["rounds"]] == [4, 4, 2, 1]
    assert season["again"] == p  # deterministic


def test_the_projection_steps_aside_once_the_field_is_chosen(season: dict[str, Any]) -> None:
    assert season["selected"]["selected"] and season["selected"]["cfp"] is None


def test_the_history_marks_conference_titles_and_title_games(season: dict[str, Any]) -> None:
    h = season["history"]
    mine = h["seasons"]
    assert len(mine) == 1
    s = mine[0]
    user_id = season["teams"].by_key[USER].id
    row = next(r for r in season["seasons"] if r.team_id == user_id)
    assert s["conference_champion"] == bool(row.conference_champion)
    assert s["conference_name"] and s["conference"]
    summary = h["summary"]
    assert summary["seasons"] == 1
    assert summary["conference_titles"] == int(s["conference_champion"])
    assert summary["title_games"] == int(s["title_game"] is not None)
    if s["title_game"] is not None:
        g = s["title_game"]
        assert g["result"] in ("W", "L") and "Championship" in (g["name"] or "")
        assert (g["result"] == "W") == s["conference_champion"]
    # Every conference's champion is in the league history's row for the season.
    row_2026 = h["champions"][0]
    assert row_2026["season"] == 2026
    listed = {c["conference"]: c["team"]["key"] for c in row_2026["conferences"]}
    by_id = season["teams"].by_id
    expected = {k: by_id[t].key for k, t in season["champions"].items()
                if k not in ("national", "fcs")}
    assert listed == expected and len(listed) >= 10


def test_a_title_game_winner_is_its_conference_champion(season: dict[str, Any]) -> None:
    """Across the league, the team-seasons list agrees with the champions table."""
    winners = {by: k for k, by in season["champions"].items() if k not in ("national", "fcs")}
    flagged = {r.team_id for r in season["seasons"] if r.conference_champion}
    assert flagged == set(winners)
