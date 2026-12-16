"""The career pages' reads (docs/SEASON.md): dashboard, schedule, scoreboard, standings, rankings
and game reports, on one career played (with the fake simulator) through week 11."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Engine, select

from cfbcoach.career import queries
from cfbcoach.career.loop import advance
from cfbcoach.career.new import start_career
from cfbcoach.persistence.schema import game, team

THROUGH = 11  # the last week played


@pytest.fixture(scope="module")
def played(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    engine = open_copy(generated_world, tmp_path_factory.mktemp("played"))
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Test Coach", seed=SEED,
                     sim=FakeSim())
        conn.commit()
        while True:
            step = advance(conn, "week", sim=FakeSim())
            if step.weeks_played and step.weeks_played[-1] >= THROUGH:
                break
    yield engine
    engine.dispose()


def test_dashboard(played: Engine) -> None:
    with played.connect() as conn:
        d = queries.dashboard(conn)
    assert d["career"]["team"] == USER and d["career"]["week"] == THROUGH + 1
    t = d["team"]
    assert t["key"] == USER and t["conference"] == "big-ten" and t["level"] == "FBS"
    assert set(t["ranks"]) == {"ap", "coaches", "cfp"}
    wins, losses = (int(x) for x in t["record"].split("-"))
    conf_w, conf_l = (int(x) for x in t["conference_record"].split("-"))
    assert wins + losses == 11 or wins + losses == 10  # 12 games, one or two still to come
    assert conf_w + conf_l <= wins + losses
    assert d["next_game"]["status"] == "scheduled" and d["last_game"]["status"] == "final"
    assert len(d["top25"]) == 25 and [r["rank"] for r in d["top25"]] == list(range(1, 26))
    assert d["standings"]["conference"] == "big-ten" and len(d["standings"]["rows"]) == 18
    # Up to 8 news items a section, newest first within each.
    assert 1 <= len(d["news"]) <= 32
    for section in {n["section"] for n in d["news"]}:
        dates = [n["date"] for n in d["news"] if n["section"] == section]
        assert len(dates) <= 8 and dates == sorted(dates, reverse=True)


def test_schedule(played: Engine) -> None:
    with played.connect() as conn:
        mine = queries.schedule(conn)
        other = queries.schedule(conn, "michigan")
        with pytest.raises(queries.NotFound):
            queries.schedule(conn, "nowhere")
    assert mine["team"]["key"] == USER and mine["season"] == 2026
    assert len(mine["games"]) == 12
    weeks = [g["week"] for g in mine["games"]]
    assert weeks == sorted(weeks)
    for line in mine["games"]:
        assert USER in (line["home"]["key"], line["away"]["key"])
        final = line["status"] == "final"
        assert final == (line["week"] <= THROUGH)
        assert (line["home"]["score"] is not None) == final
    assert other["team"]["key"] == "michigan"


def test_scoreboard(played: Engine) -> None:
    with played.connect() as conn:
        board = queries.scoreboard(conn)
        first = queries.scoreboard(conn, week=0)
        with pytest.raises(queries.NotFound):
            queries.scoreboard(conn, week=14)  # no games that week in M3
    assert board["week"] == THROUGH  # the latest played week
    assert [w["week"] for w in board["weeks"]] == [*range(14), 15]
    assert all(w["played"] == (w["week"] <= THROUGH) for w in board["weeks"])
    assert board["weeks"][1]["label"] == "Week 1" and board["weeks"][1]["date"] == "2026-09-05"
    games = board["games"]
    levels = [any(s["level"] == "FBS" for s in (g["home"], g["away"])) for g in games]
    assert levels == sorted(levels, reverse=True)  # FBS games first
    ranked = [sum(s["rank"] is not None for s in (g["home"], g["away"])) for g in games
              if any(s["level"] == "FBS" for s in (g["home"], g["away"]))]
    assert ranked == sorted(ranked, reverse=True)  # top-25 matchups first
    assert all(g["status"] == "final" for g in games)
    assert first["week"] == 0 and len(first["games"]) >= 8  # the exempt FBS games and FCS


def test_standings(played: Engine) -> None:
    with played.connect() as conn:
        everything = queries.standings(conn)
        sun_belt = queries.standings(conn, conference_key="sun-belt")
        fcs = queries.standings(conn, conference_key="big-sky")
        with pytest.raises(queries.NotFound):
            queries.standings(conn, conference_key="nowhere")
    names = [t["conference"] for t in everything["tables"]]
    assert names[:4] == ["acc", "big-12", "big-ten", "sec"]  # Power Four, by name
    assert len(names) == 11 and "fbs-independents" in names and "big-sky" not in names
    for table in everything["tables"]:
        pcts = [(r["conf_w"] / (r["conf_w"] + r["conf_l"]) if r["conf_w"] + r["conf_l"] else 0.5)
                for r in table["rows"]]
        if table["rows"][0]["division"] is None and table["conference"] != "fbs-independents":
            assert pcts == sorted(pcts, reverse=True), table["conference"]
    rows = sun_belt["tables"][0]["rows"]
    assert [r["division"] for r in rows] == ["east"] * 7 + ["west"] * 7
    assert fcs["tables"][0]["name"] == "Big Sky" and len(fcs["tables"][0]["rows"]) == 13


def test_rankings(played: Engine) -> None:
    with played.connect() as conn:
        ap = queries.rankings(conn)
        coaches = queries.rankings(conn, poll_key="coaches", week=5)
        cfp = queries.rankings(conn, poll_key="cfp")
        preseason = queries.rankings(conn, week=0)
        with pytest.raises(queries.NotFound):
            queries.rankings(conn, week=40)
        with pytest.raises(queries.NotFound):
            queries.rankings(conn, poll_key="espn")
    assert ap["week"] == THROUGH + 1 and ap["weeks"] == list(range(THROUGH + 2))
    assert [r["rank"] for r in ap["rows"]] == list(range(1, 26))
    assert all(r["team"]["rank"] == r["rank"] for r in ap["rows"])  # AP ranks beside AP rows
    assert sum(r["first_place"] for r in ap["rows"]) == 69
    assert any(r["previous"] is not None for r in ap["rows"]) and ap["others"]
    assert coaches["week"] == 5 and sum(r["first_place"] for r in coaches["rows"]) == 72
    assert cfp["weeks"] == [10, 11, 12] and cfp["week"] == 12
    assert all(r["points"] is None and r["first_place"] is None for r in cfp["rows"])
    assert ap["week_labels"][0] == "Preseason" and ap["week_labels"][5] == "Week 5"
    assert ap["week_labels"][THROUGH + 1] == f"Week {THROUGH + 1}"  # not over yet: no "Final"
    assert queries.poll_labels([0, 1, 2], final=True) == {0: "Preseason", 1: "Week 1",
                                                          2: "Final"}
    assert preseason["week"] == 0 and all(r["previous"] is None for r in preseason["rows"])
    assert all(r["team"]["record"] == "0-0" for r in preseason["rows"])


def test_game_reports(played: Engine) -> None:
    with played.connect() as conn:
        user_id = conn.execute(select(team.c.id).where(team.c.key == USER)).scalar()
        rows = conn.execute(select(game.c.id, game.c.home_id, game.c.away_id, game.c.status,
                                   game.c.key)
                            .where(game.c.status == "final").order_by(game.c.id)).all()
        levels = {r.id: r.level for r in conn.execute(select(team.c.id, team.c.level))}
        mine = next(r for r in rows if user_id in (r.home_id, r.away_id))
        fbs = next(r for r in rows if user_id not in (r.home_id, r.away_id)
                   and levels[r.home_id] == levels[r.away_id] == "FBS")
        fcs = next(r for r in rows if levels[r.home_id] == levels[r.away_id] == "FCS")
        scheduled = conn.execute(select(game.c.id).where(game.c.status == "scheduled"))\
            .scalars().first()
        stored = queries.game_report(conn, mine.id)
        rebuilt = queries.game_report(conn, fbs.id)
        fast = queries.game_report(conn, fcs.id)
        with pytest.raises(queries.NotPlayed):
            queries.game_report(conn, int(scheduled or 0))
        with pytest.raises(queries.NotFound):
            queries.game_report(conn, 10**9)
    assert stored["fake"] is True and stored["key"] == mine.key  # the kept report, as it was
    assert rebuilt["key"] == fbs.key and rebuilt["seed"] == SEED and rebuilt["version"] == 1
    assert rebuilt["plays"] == rebuilt["drives"] == rebuilt["scoring"] == []
    assert rebuilt["team_stats"]["home"]["plays"] == 60
    assert rebuilt["players"]["home"]["passing"][0]["att"] == 25
    assert rebuilt["home"]["offense"] == "air-raid" and len(rebuilt["home"]["periods"]) >= 4
    assert rebuilt["winner"] in ("home", "away")
    assert fast["team_stats"]["home"]["plays"] == 0 and fast["players"]["home"]["passing"] == []


def test_game_lines(played: Engine) -> None:
    with played.connect() as conn:
        ids: list[int] = list(conn.execute(select(game.c.id).where(game.c.week == 3).limit(3))
                              .scalars())
        lines = queries.game_lines(conn, ids)
    assert [line["game_id"] for line in lines] == ids
    line = lines[0]
    assert set(line) == {"game_id", "season", "week", "date", "kind", "name", "neutral",
                         "conference_game", "status", "home", "away", "overtimes"}
    assert {"key", "school", "abbr", "nickname", "color_primary", "color_secondary", "level",
            "conference", "overall", "prestige", "rank", "record", "score"} == set(line["home"])
