"""The NFL season in a career (N2b), on the fake simulator: a whole season beside college
football's (its 272 games, the playoffs, the Super Bowl, the awards and news), the same for a
seed; quick results for the NFL unless it is followed; and a career saved before the NFL gaining
it on load (scheduled when the date allows, else from the next season)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Connection, Engine, func, select, text

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career, write_career
from cfbcoach.career.new import start_career
from cfbcoach.nfl import queries
from cfbcoach.nfl.season import FOLLOW_KEY, ensure
from cfbcoach.nfl.state import read_state
from cfbcoach.nfl.tables import nfl_award, nfl_game, nfl_player_game_stat
from cfbcoach.nfl.upgrade import add_nfl
from cfbcoach.persistence.schema import champion, news, team


def _start(world: Path, folder: Path, sim: FakeSim | None = None) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED,
                     sim=sim or FakeSim())
        conn.commit()
    return engine


def _nfl_dump(conn: Connection) -> dict[str, list[tuple[Any, ...]]]:
    out = {}
    for name in ("nfl_game", "nfl_team_game_stat", "nfl_player_game_stat", "nfl_award",
                 "nfl_player_state"):
        out[name] = [tuple(r) for r in conn.execute(text(f"SELECT * FROM {name} ORDER BY 1, 2"))]
    out["news"] = [tuple(r) for r in conn.execute(text(
        "SELECT date, headline FROM news WHERE kind = 'nfl' ORDER BY id"))]
    return out


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
           ) -> Iterator[dict[str, Any]]:
    """Two careers on the same seed, through a season and its rollover."""
    folder = tmp_path_factory.mktemp("nfl-season")
    out: dict[str, Any] = {"dumps": []}
    for name in ("one", "two"):
        engine = _start(generated_world, folder / name)
        with engine.connect() as conn:
            advance(conn, "season_end", sim=FakeSim())
            if name == "one":
                out["at_season_end"] = {
                    "state": read_state(conn, 2026),
                    "standings": queries.standings(conn),
                    "playoffs": queries.playoffs(conn),
                    "scoreboard": queries.scoreboard(conn),
                    "team": queries.team_season(conn, "kansas-city-chiefs"),
                    "leaders": queries.leaders(conn),
                    "date": read_career(conn).game_date,
                }
            advance(conn, "next_season", sim=FakeSim())
            out["dumps"].append(_nfl_dump(conn))
            if name == "one":
                out["awards"] = queries.awards(conn, 2026)
                out["playoffs_after"] = queries.playoffs(conn, 2026)
                out["around"] = queries.around(conn)
                out["state_2027"] = read_state(conn, 2027)
                out["games_2027"] = conn.execute(select(func.count()).select_from(nfl_game)
                                                 .where(nfl_game.c.season == 2027)).scalar()
                out["champion"] = conn.execute(select(champion.c.team_id).where(
                    champion.c.kind == "nfl", champion.c.season == 2026)).scalar()
                out["news"] = list(conn.execute(select(news.c.headline).where(
                    news.c.kind == "nfl")).scalars())
        engine.dispose()
    yield out


def test_a_whole_nfl_season_is_played(season: dict[str, Any]) -> None:
    games = season["dumps"][0]["nfl_game"]
    regular = [g for g in games if g[1].startswith("nfl-2026-W")]
    playoff = [g for g in games if g[1].startswith("nfl-2026-") and g not in regular]
    assert len(regular) == 272 and len(playoff) == 13
    assert all(g[14] == "final" for g in regular + playoff)  # status
    assert season["champion"] is not None
    assert season["dumps"][0]["nfl_player_game_stat"]  # player lines, as for college


def test_the_regular_season_ends_in_seeds_and_a_bracket(season: dict[str, Any]) -> None:
    end = season["at_season_end"]
    assert end["date"] == "2027-01-25"  # the CFP final: the NFL's championships are still to come
    state = end["state"]
    assert len(state.seeds["afc"]) == 7 and len(state.seeds["nfc"]) == 7
    rounds = {r["key"]: r for r in end["playoffs"]["rounds"]}
    assert len(rounds["wild-card"]["games"]) == 6
    assert len(rounds["divisional"]["games"]) == 4
    top = {state.seeds["afc"][0], state.seeds["nfc"][0]}
    wild = {g[side]["key"] for g in rounds["wild-card"]["games"] for side in ("home", "away")}
    assert not top & wild  # only the top seeds have a bye
    divisional = {g["home"]["key"] for g in rounds["divisional"]["games"]}
    assert top <= divisional
    seeds = end["standings"]["conferences"][0]["seeds"]
    assert [s["seed"] for s in seeds] == [1, 2, 3, 4, 5, 6, 7]


def test_the_pages_answer(season: dict[str, Any]) -> None:
    end = season["at_season_end"]
    assert end["scoreboard"]["weeks"][0]["label"] == "Week 1"
    assert len(end["standings"]["power"]) == 32
    for conf in end["standings"]["conferences"]:
        assert len(conf["divisions"]) == 4
        for d in conf["divisions"]:
            assert len(d["rows"]) == 4
    team = end["team"]
    assert len([g for g in team["games"] if g["kind"] == "regular"]) == 17
    assert team["place"].endswith("in the AFC West")
    assert team["stats"] and team["leaders"]
    assert end["leaders"]["categories"][0]["leaders"]
    after = season["playoffs_after"]
    assert after["champion"] is not None and after["mvp"]
    assert after["history"][0]["name"] == "Super Bowl LXI"
    assert season["around"]["champion"]["season"] == 2026


def test_awards_and_all_pro_teams_are_given(season: dict[str, Any]) -> None:
    keys = [a["key"] for a in season["awards"]["awards"]]
    assert keys == ["mvp", "opoy", "dpoy", "oroy", "droy", "sb_mvp"]
    teams = season["awards"]["all_pro"]
    assert [t["team"] for t in teams] == [1, 2]
    assert len(teams[0]["players"]) == 24


def test_the_news_covers_the_nfl(season: dict[str, Any]) -> None:
    headlines = season["news"]
    assert any("clinch" in h for h in headlines)
    assert any("Super Bowl LXI" in h for h in headlines)
    assert any("Super Bowl MVP" in h for h in headlines)


def test_the_next_season_is_scheduled_at_the_rollover(season: dict[str, Any]) -> None:
    assert season["state_2027"].scheduled and season["state_2027"].source == "formula"
    assert season["games_2027"] == 272


def test_the_nfl_season_is_the_same_for_a_seed(season: dict[str, Any]) -> None:
    one, two = season["dumps"]
    assert one == two


# --- Quick results ------------------------------------------------------------------------------


def _first_nfl_day(world: Path, folder: Path, followed: list[str]) -> tuple[FakeSim, int]:
    sim = FakeSim()
    engine = _start(world, folder, sim)
    with engine.connect() as conn:
        meta = read_career(conn)
        write_career(conn, meta.model_copy(update={"settings": meta.settings.model_copy(
            update={"quick_results": True, "followed": followed})}))
        conn.commit()
        while not conn.execute(select(func.count()).select_from(nfl_game).where(
                nfl_game.c.status == "final")).scalar():
            advance(conn, "week", sim=sim)
        lines = conn.execute(select(func.count()).select_from(nfl_player_game_stat)).scalar()
    engine.dispose()
    return sim, int(lines or 0)


def test_quick_results_cover_the_nfl_unless_it_is_followed(generated_world: Path,
                                                           tmp_path: Path) -> None:
    quick, lines = _first_nfl_day(generated_world, tmp_path / "quick", [])
    assert not [k for k in quick.played if k.startswith("nfl-")]
    assert lines > 0  # made-up lines from the score
    full, _ = _first_nfl_day(generated_world, tmp_path / "full", [FOLLOW_KEY])
    assert [k for k in full.played if k.startswith("nfl-")]


# --- A career saved before the NFL --------------------------------------------------------------


def test_an_old_save_gains_the_nfl_and_its_season(generated_world: Path, college_world: Path,
                                                  tmp_path: Path) -> None:
    engine = _start(college_world, tmp_path / "old")
    with engine.connect() as conn:
        assert not conn.execute(select(func.count()).select_from(team).where(
            team.c.league == "nfl")).scalar()
    base = open_copy(generated_world, tmp_path / "base")
    assert add_nfl(engine, base)
    assert not add_nfl(engine, base)  # once
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(team).where(
            team.c.league == "nfl")).scalar() == 32
        assert ensure(conn, read_career(conn))
        conn.commit()
        state = read_state(conn, 2026)
        assert state is not None and state.scheduled and not state.skipped
        assert len(queries.standings(conn)["power"]) == 32
    engine.dispose()
    base.dispose()


def test_a_save_from_before_v11_takes_the_nfl_in_spite_of_its_old_unique_ids(
        generated_world: Path, college_world: Path, tmp_path: Path) -> None:
    """Migrated saves keep a UNIQUE on EA's ids alone, and Madden's overlap College Football's."""
    engine = _start(college_world, tmp_path / "old")
    base = open_copy(generated_world, tmp_path / "base")
    with engine.connect() as conn:
        conn.execute(text("CREATE UNIQUE INDEX old_team ON team (ea_team_id)"))
        conn.execute(text("CREATE UNIQUE INDEX old_player ON player (ea_id)"))
        conn.execute(text("UPDATE player SET ea_id = 77 WHERE id = (SELECT MIN(id) FROM player)"))
        conn.commit()
        college = set(conn.execute(select(team.c.ea_team_id).where(
            team.c.ea_team_id.is_not(None))).scalars())
    with base.connect() as conn:
        conn.execute(text("UPDATE player SET ea_id = 77 WHERE id = (SELECT MAX(id) FROM player)"))
        conn.commit()
        assert college & set(conn.execute(select(team.c.ea_team_id).where(
            team.c.league == "nfl")).scalars())  # they do overlap
    assert add_nfl(engine, base)
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(team).where(
            team.c.league == "nfl")).scalar() == 32
        assert conn.execute(text("SELECT COUNT(*) FROM player WHERE ea_id = 77")).scalar() == 1
    engine.dispose()
    base.dispose()


def test_an_old_save_met_mid_season_starts_the_nfl_next_season(
        generated_world: Path, college_world: Path, tmp_path: Path) -> None:
    engine = _start(college_world, tmp_path / "old")
    with engine.connect() as conn:
        advance(conn, "regular_season_end", sim=FakeSim())
    base = open_copy(generated_world, tmp_path / "base")
    assert add_nfl(engine, base)
    with engine.connect() as conn:
        assert ensure(conn, read_career(conn))
        conn.commit()
        state = read_state(conn, 2026)
        assert state is not None and state.skipped and state.note
        assert not conn.execute(select(func.count()).select_from(nfl_game)).scalar()
        assert queries.scoreboard(conn)["note"] == state.note
        advance(conn, "next_season", sim=FakeSim())
        later = read_state(conn, 2027)
        assert later is not None and later.scheduled
        assert not conn.execute(select(func.count()).select_from(nfl_award)).scalar()
    engine.dispose()
    base.dispose()
