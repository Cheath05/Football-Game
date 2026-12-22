"""The postseason in a career (M5): title games, the CFP in both formats, bowls, the FCS playoff,
the season's end and history, and the rollover to the next season. On the fake simulator."""

from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Engine, func, select

from cfbcoach.career import history
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerSettings, read_career
from cfbcoach.career.new import start_career
from cfbcoach.defs.loader import load_world
from cfbcoach.persistence.schema import (
    champion,
    game,
    player,
    player_game_stat,
    player_season_stat,
    player_state,
    poll,
    team,
    team_season,
)


def _season(generated_world: Path, folder: Path, cfp_format: str = "auto") -> Engine:
    engine = open_copy(generated_world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim(),
                     settings=CareerSettings(cfp_format=cfp_format))  # type: ignore[arg-type]
        conn.commit()
        advance(conn, "season_end", sim=FakeSim())
    return engine


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    engine = _season(generated_world, tmp_path_factory.mktemp("season"))
    yield engine
    engine.dispose()


def _kinds(engine: Engine, year: int = 2026) -> Counter[str]:
    with engine.connect() as conn:
        return Counter(conn.execute(select(game.c.kind).where(game.c.season == year)).scalars())


def test_the_season_ends_with_every_game_played(season: Engine) -> None:
    with season.connect() as conn:
        meta = read_career(conn)
        left = conn.execute(select(func.count()).select_from(game)
                            .where(game.c.status != "final")).scalar()
    assert (meta.phase, meta.week, meta.season) == ("offseason", None, 2026)
    assert meta.game_date == "2027-01-25"  # the CFP final
    assert left == 0
    assert _kinds(season) == {"regular": 1532, "title": 10, "cfp": 11, "bowl": 37,
                              "fcs_playoff": 23}


def test_title_games(season: Engine) -> None:
    with season.connect() as conn:
        rows = conn.execute(select(game).where(game.c.kind == "title")).all()
    assert {r.key.split("-title-")[1] for r in rows} == {
        "acc", "big-12", "big-ten", "sec", "american", "cusa", "mac", "mountain-west", "pac-12",
        "sun-belt"}
    assert {r.date for r in rows} <= {"2026-12-04", "2026-12-05"}
    assert all(r.week == 14 and not r.conference_game and r.name.endswith("Championship")
               for r in rows)


def test_the_twelve_team_playoff(season: Engine) -> None:
    with season.connect() as conn:
        out = history.postseason(conn)
        champs = {k: t for k, t in conn.execute(select(champion.c.kind, team.c.key)
                                                 .join(team, team.c.id == champion.c.team_id))}
    cfp = out["cfp"]
    assert cfp["format"] == "twelve-team" and cfp["teams"] == 12
    assert [e["seed"] for e in cfp["field"]] == list(range(1, 13))
    assert sum(e["bye"] for e in cfp["field"]) == 4
    assert sum(e["bid"] == "power-four-champion" for e in cfp["field"]) == 4
    assert [r["key"] for r in cfp["rounds"]] == ["first-round", "quarterfinals", "semifinals",
                                                 "final"]
    assert all(g["game"]["status"] == "final" and g["winner"] for r in cfp["rounds"]
               for g in r["games"])
    assert cfp["champion"] == champs["national"] == out["champions"]["national"]["key"]
    # The final polls, after the CFP final: the champion first on every ballot.
    with season.connect() as conn:
        last = conn.execute(select(func.max(poll.c.week)).where(poll.c.poll == "ap")).scalar()
        rows = conn.execute(select(poll.c.poll, team.c.key)
                            .join(team, team.c.id == poll.c.team_id)
                            .where(poll.c.week == last, poll.c.rank == 1)).all()
    tops = {r[0]: r[1] for r in rows}
    assert tops == {"ap": cfp["champion"], "coaches": cfp["champion"]}
    final = cfp["rounds"][-1]["games"][0]
    assert final["date"] == "2027-01-25" and final["game"]["neutral"]
    first = cfp["rounds"][0]["games"][0]
    assert not first["game"]["neutral"]  # the better seed hosts on campus
    assert first["game"]["home"]["key"] == first["teams"][0]["key"]


def test_the_twenty_four_team_playoff(generated_world: Path, tmp_path: Path) -> None:
    """The career setting plays 2026 in the 2027 format: 24 teams, no Power Four title games."""
    engine = _season(generated_world, tmp_path / "24", cfp_format="24")
    with engine.connect() as conn:
        out = history.postseason(conn)
    kinds = _kinds(engine)
    assert kinds["cfp"] == 23 and kinds["title"] == 6
    cfp = out["cfp"]
    assert cfp["format"] == "twenty-four-team" and cfp["teams"] == 24
    assert sum(e["bye"] for e in cfp["field"]) == 8
    assert len(cfp["rounds"]) == 5 and cfp["champion"] is not None
    assert {g["conference"] for g in out["champions"]["conferences"]} >= {"sec", "big-ten"}
    engine.dispose()


def test_bowls(season: Engine) -> None:
    with season.connect() as conn:
        out = history.postseason(conn)
        cfp_teams = {e["team"]["key"] for e in out["cfp"]["field"]}
        levels = {r.key: r.level for r in conn.execute(select(team.c.key, team.c.level))}
    bowls = out["bowls"]
    assert len(bowls) == 36
    teams = [s["key"] for b in bowls for s in (b["home"], b["away"])]
    assert len(teams) == len(set(teams))  # nobody in two bowls
    assert not set(teams) & cfp_teams and all(levels[t] == "FBS" for t in teams)
    assert all(b["neutral"] and b["status"] == "final" for b in bowls)
    celebration = out["celebration_bowl"]
    assert celebration is not None and {celebration["home"]["conference"],
                                        celebration["away"]["conference"]} == {"meac", "swac"}


def test_the_fcs_playoff(season: Engine) -> None:
    with season.connect() as conn:
        out = history.postseason(conn)
    fcs = out["fcs"]
    assert len(fcs["field"]) == 24 and sum(e["seed"] is not None for e in fcs["field"]) == 16
    assert all(e["team"]["level"] == "FCS" for e in fcs["field"])
    conferences = {e["team"]["conference"] for e in fcs["field"]}
    assert "meac" not in conferences or "swac" not in conferences  # those champions are away
    assert fcs["champion"] == out["champions"]["fcs"]["key"]
    assert fcs["rounds"][0]["games"][0]["date"] == "2026-11-28"  # with FBS week 13


def test_history_and_team_seasons(season: Engine) -> None:
    with season.connect() as conn:
        past = history.history(conn)
        mine = history.team_seasons(conn, USER)
        rows = conn.execute(select(func.count()).select_from(team_season)).scalar()
        national = conn.execute(select(team.c.key).join(
            champion, champion.c.team_id == team.c.id).where(champion.c.kind == "national"))\
            .scalar()
    assert rows == 266
    assert past["champions"] == [{"season": 2026, "national": past["champions"][0]["national"],
                                  "fcs": past["champions"][0]["fcs"],
                                  "conferences": past["champions"][0]["conferences"]}]
    assert len(past["champions"][0]["conferences"]) >= 10  # every conference's champion
    assert past["summary"]["seasons"] == 1
    assert past["champions"][0]["national"]["key"] == national
    seasons = mine["seasons"]
    assert len(seasons) == 1 and seasons[0]["season"] == 2026
    s = seasons[0]
    assert s["w"] + s["l"] >= 12 and s["conference"] == "Big Ten"
    assert (s["bowl"] is None) or (s["cfp_seed"] is None)  # a bowl or the playoff, not both
    assert past["seasons"] == seasons


def test_the_rollover(generated_world: Path, tmp_path: Path) -> None:
    engine = _season(generated_world, tmp_path / "two")
    with engine.connect() as conn:
        leaving: list[int] = list(conn.execute(select(player.c.id).where(
            player.c.status == "active", player.c.last_season <= 2026,
            player.c.years_pro.is_(None))).scalars())  # college players: pros stay as they are
        returning = {r.id: r.overall for r in conn.execute(select(player.c.id, player.c.overall)
            .where(player.c.status == "active", player.c.last_season > 2026))}
        step = advance(conn, "next_season", sim=FakeSim())
        meta = read_career(conn)
        sizes = conn.execute(select(player.c.team_id, player.c.position, func.count())
                             .where(player.c.status == "active", player.c.team_id.is_not(None),
                                    player.c.years_pro.is_(None))  # college rosters
                             .group_by(player.c.team_id, player.c.position)).all()
        gone = conn.execute(select(func.count()).select_from(player).where(
            player.c.id.in_(leaving), player.c.status == "active",
            player.c.years_pro.is_(None))).scalar()  # not those now in the NFL
        after = {r.id: r.overall for r in conn.execute(select(player.c.id, player.c.overall)
            .where(player.c.id.in_(list(returning))))}
        freshmen = conn.execute(select(func.count()).select_from(player).where(
            player.c.enrolled_season == 2027)).scalar()
        hurt = conn.execute(select(func.count()).select_from(player_state)
                            .where(player_state.c.injury_weeks > 0)).scalar()
        lines = conn.execute(select(func.count()).select_from(player_game_stat)).scalar()
        totals = conn.execute(select(func.count()).select_from(player_season_stat)).scalar()
        schedule = conn.execute(select(func.count()).select_from(game)
                                .where(game.c.season == 2027)).scalar()
        polls = conn.execute(select(poll.c.poll, func.count()).where(
            poll.c.season == 2027, poll.c.rank.is_not(None)).group_by(poll.c.poll)).all()
    assert (meta.season, meta.phase, meta.game_date, meta.record) == (
        2027, "preseason", "2027-07-01", "0-0 (0-0)")
    assert step.headlines and "2027 season begins" in step.headlines[-1]
    assert leaving and gone == 0  # 5-in-5: their eligibility is over
    assert freshmen and freshmen > 1000
    rules = load_world().roster
    per_team: Counter[int] = Counter()
    for tid, position, n in sizes:
        per_team[tid] += n
        assert n >= rules.floor[position], (tid, position)
    assert len(per_team) == 138
    assert all(rules.min_players <= n <= rules.max_players for n in per_team.values())
    grew = sum(after[p] > o for p, o in returning.items())
    assert grew > len(returning) / 2  # most returning players improve
    assert hurt == 0 and lines == 0  # injuries healed, game lines pruned
    assert totals and totals > 250  # the fake gives each team two players' lines
    assert schedule == 1532 and dict(polls) == {"ap": 25, "coaches": 25}
    engine.dispose()


def test_the_postseason_is_deterministic(generated_world: Path, tmp_path: Path) -> None:
    one = _season(generated_world, tmp_path / "one")
    two = _season(generated_world, tmp_path / "two")

    def snapshot(engine: Engine) -> list[tuple[str, int | None, int | None]]:
        with engine.connect() as conn:
            return [(r.key, r.home_score, r.away_score) for r in conn.execute(
                select(game.c.key, game.c.home_score, game.c.away_score)
                .where(game.c.kind != "regular").order_by(game.c.key))]

    assert snapshot(one) == snapshot(two) and len(snapshot(one)) == 81
    one.dispose()
    two.dispose()
