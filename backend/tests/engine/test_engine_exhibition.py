"""The public API (cfbcoach.engine): exhibitions between FBS and FCS teams, loading teams for a
season's week, the playbook catalog, FCS lineups and the FCS-against-FCS score model."""

import statistics

import pytest
from sqlalchemy import Connection

from cfbcoach.engine import (
    TeamInput,
    load_teams,
    play_exhibition,
    play_fast,
    playbook_catalog,
)
from cfbcoach.engine.fcs import fcs_lineup, load_fcs
from cfbcoach.engine.load import season_of


def test_an_fbs_exhibition(conn: Connection) -> None:
    report = play_exhibition(conn, "ohio-state", "michigan", seed=7)
    j = report.to_json()
    assert j["key"] == f"exh-{season_of(conn)}-michigan@ohio-state"
    assert j["seed"] == 7 and not j["neutral"]
    assert (j["home"]["school"], j["away"]["school"]) == ("Ohio State", "Michigan")
    assert j["home"]["level"] == j["away"]["level"] == "FBS"
    assert all(p["id"] > 0 for p in j["players"]["home"]["passing"])


def test_an_exhibition_against_an_fcs_team(conn: Connection) -> None:
    j = play_exhibition(conn, "georgia", "montana-state", seed=2, neutral=True).to_json()
    assert j["key"].endswith("montana-statevsgeorgia") and j["neutral"]
    assert j["away"]["level"] == "FCS"
    ids = [line["id"] for group in j["players"]["away"].values() for line in group]
    assert ids and all(i < 0 for i in ids)


def test_exhibition_playbooks_and_errors(conn: Connection) -> None:
    j = play_exhibition(conn, "kent-state", "georgia", seed=1,
                        playbooks={"home_offense": "air-raid", "away_defense": "3-4"}).to_json()
    assert j["home"]["offense"] == "air-raid" and j["away"]["defense"] == "3-4"
    with pytest.raises(ValueError, match="unknown team"):
        play_exhibition(conn, "ohio-state", "hogwarts", seed=1)
    with pytest.raises(ValueError, match="itself"):
        play_exhibition(conn, "georgia", "georgia", seed=1)
    with pytest.raises(ValueError, match="playbook"):
        play_exhibition(conn, "georgia", "michigan", seed=1,
                        playbooks={"home_offense": "wishbone"})
    with pytest.raises(ValueError, match="slots"):
        play_exhibition(conn, "georgia", "michigan", seed=1, playbooks={"home_o": "air-raid"})


def test_the_playbook_catalog() -> None:
    catalog = playbook_catalog()
    assert {b["key"] for b in catalog["offense"]} >= {"spread-rpo", "pro-style", "air-raid",
                                                      "power-i", "flexbone", "run-and-shoot"}
    assert {b["key"] for b in catalog["defense"]} >= {"4-3", "3-4", "4-2-5", "3-3-5-tite",
                                                      "46-bear", "3-2-6-dime"}
    assert len(catalog["offense"]) == len(catalog["defense"]) == 8
    for book in catalog["offense"] + catalog["defense"]:
        assert set(book) == {"key", "name", "summary"} and book["summary"].endswith(".")


def test_load_teams(conn: Connection) -> None:
    season = season_of(conn)
    teams = load_teams(conn, ["ohio-state", "montana-state", "michigan"], season=season,
                       playbooks={"michigan": ("power-i", None)})
    assert list(teams) == ["ohio-state", "montana-state", "michigan"]
    osu = teams["ohio-state"]
    assert osu.level == "FBS" and osu.rating is not None and len(osu.players) >= 85
    assert teams["michigan"].offense == "power-i"
    assert teams["montana-state"].level == "FCS"
    hurt = {osu.players[0].id, osu.players[1].id}
    again = load_teams(conn, ["ohio-state"], season=season, unavailable=hurt)["ohio-state"]
    assert len(again.players) == len(osu.players) - 2
    assert not hurt & {p.id for p in again.players}
    with pytest.raises(ValueError, match="unknown team"):
        load_teams(conn, ["ohio-state", "nowhere-u"], season=season)
    with pytest.raises(ValueError, match="playbook"):
        load_teams(conn, ["ohio-state"], season=season, playbooks={"ohio-state": ("x", None)})


def test_default_playbooks_follow_the_team(conn: Connection,
                                           teams: dict[str, TeamInput]) -> None:
    season = season_of(conn)
    again = load_teams(conn, list(teams), season=season)
    for key, team in teams.items():
        assert (again[key].offense, again[key].defense) == (team.offense, team.defense)


def test_fcs_lineups_stay_the_same_all_season(conn: Connection) -> None:
    season = season_of(conn)
    first = load_teams(conn, ["weber-state"], season=season)["weber-state"]
    again = load_teams(conn, ["weber-state"], season=season)["weber-state"]
    assert first.players == again.players
    assert all(p.id < 0 for p in first.players)
    positions = {p.pos for p in first.players}
    assert positions == {"QB", "RB", "FB", "WR", "TE", "OT", "OG", "C", "EDGE", "DT", "LB", "CB",
                         "S", "K", "P", "LS"}
    next_year = fcs_lineup(9999, "weber-state", "UT", first.rating or 50, season + 1, 2026)
    assert [p.name for p in next_year] != [p.name for p in first.players]
    # the starters play at the rating plus fcs.yaml's level offset (M1's FCS scale is stretched)
    starters = [p.overall for p in first.players if p.pos in ("QB", "OT", "DT", "CB")][:4]
    assert abs(statistics.mean(starters) - (first.rating or 0) - load_fcs().level) < 8


def test_the_fast_model() -> None:
    results = [play_fast("montana-state", "idaho-state", home_rating=60, away_rating=48,
                         key=f"fast-{i}", seed=3) for i in range(400)]
    assert all(r.home != r.away for r in results)  # no ties
    assert all(sum(r.periods[0]) == r.home and sum(r.periods[1]) == r.away for r in results)
    assert all(len(r.periods[0]) == 4 + r.overtimes for r in results)
    mean = statistics.mean(r.home + r.away for r in results) / 2
    assert 18 < mean < 34
    wins = sum(1 for r in results if r.home > r.away) / len(results)
    assert 0.75 < wins < 0.99  # the better team, at home, wins most
    even = [play_fast("a", "b", home_rating=50, away_rating=50, key=f"even-{i}", seed=3,
                      neutral=True) for i in range(400)]
    assert 0.4 < sum(1 for r in even if r.home > r.away) / len(even) < 0.6
    assert any(r.overtimes for r in even)
    same = play_fast("a", "b", home_rating=55, away_rating=50, key="k", seed=9)
    assert same == play_fast("a", "b", home_rating=55, away_rating=50, key="k", seed=9)
    assert same.home_key == "a" and same.away_key == "b"
