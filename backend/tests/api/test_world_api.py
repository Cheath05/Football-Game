"""Browsing the world (api/world.py): the world's summary, conferences, a team with its roster
and a player with his ratings, read from the base world (read only) with no career loaded and
from the career's own database with one.

Everything runs on a tiny world built here (three conferences and five teams) and its own small
config folder, so nothing depends on the real world being built or the real config's teams."""

import os
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.core.paths import REPO_ROOT
from cfbcoach.defs.loader import load_yaml
from cfbcoach.defs.world import RosterRules
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS, ATTRIBUTES, GROUPS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.database import create_database, open_database, write_meta
from cfbcoach.persistence.schema import (
    conference,
    membership,
    player,
    player_attr,
    season,
    team,
)
from cfbcoach.world.team_ratings import rate_lineup

NOT_BUILT = {"detail": "the world isn't built yet: run cfbcoach build-world"}
WORLD_RECORD = {"source": "ea", "iteration": "1-base", "players": 9, "teams": 5, "seed": 7,
                "built_at": "2026-12-01T22:30:00+00:00"}

# --- The config: a game file and a world small enough to read at a glance -------------------

GAME_YAML = """\
name: CFB Coach
first_season: 2026
career_start: "2026-07-01"
ratings_source: EA SPORTS College Football 27 (launch ratings)
"""
CONFERENCES_YAML = """\
season: 2026
conferences:
  - {key: sec, name: Southeastern Conference, short_name: SEC, level: FBS, tier: P4, teams: 1}
  - {key: big-sky, name: Big Sky Conference, short_name: Big Sky, level: FCS, tier: FCS, teams: 1}
"""
TEAMS_FBS_YAML = """\
teams:
  - {key: georgia, school: Georgia, short_name: Georgia, nickname: Bulldogs, abbr: UGA,
     conference: sec, state: GA, city: Athens, latitude: 33.95, longitude: -83.37,
     colors: ["#ba0c2f", "#000000"], prestige: 92, ea_id: 31, ea_label: Georgia}
"""
TEAMS_FCS_YAML = """\
teams:
  - {key: montana, school: Montana, short_name: Montana, nickname: Grizzlies, abbr: MONT,
     conference: big-sky, state: MT, city: Missoula, latitude: 46.86, longitude: -113.98,
     colors: ["#70002e", "#999999"], rating: 62}
"""
# Small, so the ratings below are easy to follow: a QB and a RB, an edge and a corner, a kicker.
ROSTER_YAML = """\
max_players: 105
min_players: 20
floor: {QB: 1, RB: 1, FB: 1, WR: 1, TE: 1, OT: 1, OG: 1, C: 1, EDGE: 1, DT: 1, LB: 1, CB: 1,
        S: 1, K: 1, P: 1, LS: 1}
lineup:
  offense: {QB: 1, RB: 1}
  defense: {EDGE: 1, CB: 1}
  special: {K: 1}
weights: {offense: 0.5, defense: 0.4, special: 0.1}
"""


@pytest.fixture(autouse=True)
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "config"
    (root / "world").mkdir(parents=True)
    (root / "game.yaml").write_text(GAME_YAML)
    for name, text in (("conferences", CONFERENCES_YAML), ("teams_fbs", TEAMS_FBS_YAML),
                       ("teams_fcs", TEAMS_FCS_YAML), ("roster", ROSTER_YAML)):
        (root / "world" / f"{name}.yaml").write_text(text)
    (root / "world" / "aliases.yaml").write_text(
        "teams: {alabama: [bama, roll tide]}\nconferences: {sec: [southeastern]}\n")
    monkeypatch.setenv("CFBCOACH_CONFIG_DIR", str(root))
    return root


# --- The world ------------------------------------------------------------------------------


def _team(id: int, key: str, school: str, nickname: str, abbr: str, level: str,
          **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": id, "key": key, "school": school, "short_name": school, "nickname": nickname,
        "abbr": abbr, "level": level, "state": "GA", "city": "Athens", "latitude": 33.9,
        "longitude": -83.4, "color_primary": "#ba0c2f", "color_secondary": "#000000",
        "stadium": None, "capacity": None, "prestige": 50, "fcs_rating": None,
        "ea_team_id": None, "ea_label": None}
    row.update(extra)
    return row


def _player(id: int, team_id: int | None, first: str, last: str, position: str, overall: int,
            enrolled: int = 2025, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": id, "key": f"ea-{1000 + id}", "team_id": team_id, "first_name": first,
        "last_name": last, "position": position, "ea_position": position, "jersey": id,
        "height_in": 74, "weight_lb": 215, "home_town": "Atlanta", "home_state": "GA",
        "enrolled_season": enrolled, "last_season": enrolled + 4, "redshirted": False,
        "overall": overall, "ea_overall": overall + 1, "potential": 97, "dev_trait": "elite",
        "source": "ea", "ea_id": 1000 + id, "status": "active"}
    row.update(extra)
    return row


# Georgia (id 1): a full small lineup, and a backup QB, a WR, a generated long snapper, a
# player no longer on the roster (not active) and one without ratings rows.
GEORGIA = [
    _player(1, 1, "Gunner", "Stockton", "QB", 90, enrolled=2024, ea_position="QB", jersey=14,
            height_in=73, weight_lb=214, home_town="Tiger", home_state="GA", redshirted=True,
            last_season=2028),
    _player(2, 1, "Ryan", "Puglisi", "QB", 70, enrolled=2026, jersey=15),
    _player(3, 1, "Nate", "Frazier", "RB", 80, enrolled=2025, ea_position="HB", jersey=3),
    _player(4, 1, "Zachariah", "Branch", "WR", 75, enrolled=2023, jersey=1),
    _player(5, 1, "Monroe", "Freeling", "OT", 82, enrolled=2022, ea_position="LT", jersey=58),
    _player(6, 1, "Gabe", "Harris", "EDGE", 85, enrolled=2025, ea_position="REDG", jersey=4),
    _player(7, 1, "Ellis", "Robinson", "CB", 77, enrolled=2021, jersey=2),
    _player(8, 1, "Peyton", "Woodring", "K", 70, enrolled=2023, jersey=95),
    _player(9, 1, "Walk", "On", "LS", 41, enrolled=2026, ea_position=None, jersey=None,
            source="generated", key="gen-georgia-ls-1", ea_id=None, ea_overall=None),
    _player(10, 1, "Gone", "Away", "QB", 99, status="transferred"),
]
ALABAMA = [_player(20, 2, "Ty", "Simpson", "QB", 75)]
FREE_AGENT = _player(30, None, "No", "Team", "S", 60)


def _attributes(player_id: int, base: int) -> dict[str, Any]:
    """Distinct values, so a test can tell which rating went where."""
    return {"player_id": player_id,
            **{key: (base + i) % 100 for i, key in enumerate(ATTRIBUTE_KEYS)}}


def _build(path: Path, record: dict[str, Any] | None = WORLD_RECORD) -> None:
    """A tiny world, inserted out of order: the API sorts. The SEC (P4), the MAC (G6), the Big Sky
    (FCS) and an FCS conference with no members this season."""
    engine = create_database(path)
    with engine.begin() as conn:
        conn.execute(season.insert(), [{"year": 2026, "label": "2026"}])
        conn.execute(conference.insert(), [
            {"id": 1, "key": "big-sky", "name": "Big Sky Conference", "short_name": "Big Sky",
             "level": "FCS", "tier": "FCS"},
            {"id": 2, "key": "mac", "name": "Mid-American Conference", "short_name": "MAC",
             "level": "FBS", "tier": "G6"},
            {"id": 3, "key": "sec", "name": "Southeastern Conference", "short_name": "SEC",
             "level": "FBS", "tier": "P4"},
            {"id": 4, "key": "gone", "name": "Gone Conference", "short_name": "Gone",
             "level": "FCS", "tier": "FCS"},
        ])
        conn.execute(team.insert(), [
            _team(1, "georgia", "Georgia", "Bulldogs", "UGA", "FBS", city="Athens", state="GA",
                  stadium="Sanford Stadium", capacity=93033, prestige=92, ea_team_id=31,
                  ea_label="Georgia"),
            _team(2, "alabama", "Alabama", "Crimson Tide", "BAMA", "FBS",
                  color_primary="#9e1b32", color_secondary="#828a8f", prestige=95),
            _team(3, "toledo", "Toledo", "Rockets", "TOL", "FBS",
                  color_primary="#15397f", color_secondary="#ffcc00"),
            _team(4, "montana", "Montana", "Grizzlies", "MONT", "FCS", fcs_rating=62,
                  city="Missoula", state="MT", color_primary="#70002e",
                  color_secondary="#999999"),
            _team(5, "montana-state", "Montana State", "Bobcats", "MTST", "FCS", fcs_rating=66,
                  color_primary="#003875", color_secondary="#b9975b"),
        ])
        conn.execute(membership.insert(), [
            {"season": 2026, "team_id": 1, "conference_id": 3},
            {"season": 2026, "team_id": 2, "conference_id": 3},
            {"season": 2026, "team_id": 3, "conference_id": 2},
            {"season": 2026, "team_id": 4, "conference_id": 1},
            {"season": 2026, "team_id": 5, "conference_id": 1},
        ])
        conn.execute(player.insert(), [*GEORGIA, *ALABAMA, FREE_AGENT])
        conn.execute(player_attr.insert(), [
            _attributes(p["id"], p["id"] * 3) for p in [*GEORGIA, *ALABAMA, FREE_AGENT]
            if p["id"] != 9])  # the generated long snapper has no ratings rows
    if record is not None:
        write_meta(engine, {"world": record})
    engine.dispose()


@pytest.fixture
def world(tmp_path: Path) -> Path:
    path = tmp_path / "worlds" / "base-2026.sqlite"
    _build(path)
    return path


@pytest.fixture
def session(tmp_path: Path) -> Iterator[CareerSession]:
    session = CareerSession(tmp_path / "saves", tmp_path / "worlds" / "base-2026.sqlite")
    yield session
    session.close_all()


@pytest.fixture
def client(session: CareerSession) -> Iterator[TestClient]:
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client


def _expected_rating(players: list[dict[str, Any]]) -> dict[str, int]:
    """What the team ratings make of these players under the test's roster rules."""
    rules = load_yaml(Path(os.environ["CFBCOACH_CONFIG_DIR"]) / "world" / "roster.yaml",
                      RosterRules)
    by_position: dict[str, list[int]] = {}
    for p in players:
        if p["status"] == "active":
            by_position.setdefault(p["position"], []).append(p["overall"])
    ratings = rate_lineup(by_position, rules)
    return {"overall": ratings.overall, "offense": ratings.offense,
            "defense": ratings.defense, "special": ratings.special}


# --- /api/world -----------------------------------------------------------------------------


def test_the_world_summary(client: TestClient, world: Path) -> None:
    assert client.get("/api/world").json() == {
        "built": True, "file": "base-2026.sqlite", "season": 2026, "source": "ea",
        "iteration": "1-base", "teams_fbs": 3, "teams_fcs": 2,
        "players": 10,  # on a roster and active: Georgia's 9 and Alabama's 1
        "built_at": "2026-12-01T22:30:00+00:00", "teams_nfl": 0, "players_nfl": 0}


def test_the_summary_of_a_world_not_built(client: TestClient) -> None:
    assert client.get("/api/world").json() == {
        "built": False, "file": "base-2026.sqlite", "season": 2026, "source": None,
        "iteration": None, "teams_fbs": None, "teams_fcs": None, "players": None,
        "built_at": None, "teams_nfl": None, "players_nfl": None}


def test_a_world_without_its_build_record_still_counts(client: TestClient, tmp_path: Path) -> None:
    _build(tmp_path / "worlds" / "base-2026.sqlite", record=None)
    summary = client.get("/api/world").json()
    assert (summary["built"], summary["source"], summary["iteration"], summary["built_at"]) == (
        True, None, None, None)
    assert (summary["teams_fbs"], summary["teams_fcs"], summary["players"]) == (3, 2, 10)


# --- /api/conferences -----------------------------------------------------------------------


def test_conferences_power_four_first_and_teams_strongest_first(client: TestClient,
                                                                world: Path) -> None:
    response = client.get("/api/conferences")
    assert response.status_code == 200
    data = response.json()
    assert data["season"] == 2026
    # P4, then G6, then FCS; the FCS conference with no members this season isn't listed.
    assert [c["key"] for c in data["conferences"]] == ["sec", "mac", "big-sky"]
    sec, mac, big_sky = data["conferences"]
    assert {k: v for k, v in sec.items() if k != "teams"} == {
        "key": "sec", "name": "Southeastern Conference", "short_name": "SEC", "level": "FBS",
        "tier": "P4", "aliases": ["southeastern"]}
    assert [t["key"] for t in sec["teams"]] == ["georgia", "alabama"]
    georgia = sec["teams"][0]
    assert georgia == {
        "key": "georgia", "school": "Georgia", "short_name": "Georgia", "nickname": "Bulldogs",
        "abbr": "UGA", "colors": ["#ba0c2f", "#000000"], "rating": _expected_rating(GEORGIA),
        "fcs_rating": None, "prestige": 92, "players": 9, "aliases": [], "division": None}
    assert georgia["rating"] == {"overall": 82, "offense": 85, "defense": 81, "special": 70}
    assert sec["teams"][1]["rating"] == _expected_rating(ALABAMA)
    assert sec["teams"][1]["players"] == 1
    assert sec["teams"][1]["aliases"] == ["bama", "roll tide"]  # what fans call it, for the search
    # An FBS team with nobody on its roster has no rating yet.
    assert mac["teams"] == [{
        "key": "toledo", "school": "Toledo", "short_name": "Toledo", "nickname": "Rockets",
        "abbr": "TOL", "colors": ["#15397f", "#ffcc00"], "rating": None, "fcs_rating": None,
        "prestige": 50, "players": 0, "aliases": [], "division": None}]
    # FCS teams have a strength rating instead of a roster; the stronger first.
    assert [(t["key"], t["rating"], t["fcs_rating"], t["players"]) for t in big_sky["teams"]] == [
        ("montana-state", None, 66, 0), ("montana", None, 62, 0)]


# --- /api/teams/{key} -----------------------------------------------------------------------


def test_a_team_and_its_roster(client: TestClient, world: Path) -> None:
    response = client.get("/api/teams/georgia")
    assert response.status_code == 200
    data = response.json()
    assert {k: v for k, v in data.items() if k not in ("roster", "position_counts")} == {
        "key": "georgia", "school": "Georgia", "short_name": "Georgia", "nickname": "Bulldogs",
        "abbr": "UGA", "level": "FBS",
        "conference": {"key": "sec", "short_name": "SEC", "name": "Southeastern Conference"},
        "city": "Athens", "state": "GA", "stadium": "Sanford Stadium", "capacity": 93033,
        "colors": ["#ba0c2f", "#000000"], "prestige": 92, "rating": _expected_rating(GEORGIA),
        "fcs_rating": None, "league": "ncaa", "division": None}
    # By position (QB, RB, WR, OT, EDGE, CB, K, LS), the best first; not the transferred QB.
    roster = data["roster"]
    assert [p["id"] for p in roster] == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert roster[0] == {
        "contract": None, "slot": "active",  # an NFL player's
        "id": 1, "first_name": "Gunner", "last_name": "Stockton", "position": "QB",
        "ea_position": "QB", "jersey": 14, "class_year": 3, "class_label": "Jr",
        "seasons_left": 3, "redshirted": True, "overall": 90, "height_in": 73,
        "weight_lb": 214, "home_town": "Tiger", "home_state": "GA", "source": "ea",
        # Career state, the staff's view of his potential, his change since the season began
        # and the draft watch: none in the base world.
        "morale": None, "injury": None, "injury_weeks": 0, "season_ending": False,
        "scheme_fit": None, "potential": None, "overall_start": None, "draft_watch": None,
        # A pro's age, experience and college: not a college player's.
        "age": None, "years_pro": None, "college": None}
    # Class by year in the program: enrolled 2026 is a freshman, 2022 a fifth-year, 2021 too.
    assert [(p["id"], p["class_year"], p["class_label"]) for p in roster] == [
        (1, 3, "Jr"), (2, 1, "Fr"), (3, 2, "So"), (4, 4, "Sr"), (5, 5, "5th"), (6, 2, "So"),
        (7, 6, "5th"), (8, 4, "Sr"), (9, 1, "Fr")]
    assert (roster[4]["position"], roster[4]["ea_position"]) == ("OT", "LT")
    assert (roster[8]["source"], roster[8]["ea_position"], roster[8]["jersey"]) == (
        "generated", None, None)
    for p in roster:
        assert p["potential"] is None  # the staff's view: none in the base world
        assert "dev_trait" not in p and "ea_overall" not in p
    counts = data["position_counts"]
    assert list(counts) == list(POSITION_KEYS)
    assert {k: v for k, v in counts.items() if v} == {
        "QB": 2, "RB": 1, "WR": 1, "OT": 1, "EDGE": 1, "CB": 1, "K": 1, "LS": 1}


def test_an_fcs_team_has_no_roster(client: TestClient, world: Path) -> None:
    data = client.get("/api/teams/montana").json()
    assert (data["level"], data["rating"], data["fcs_rating"], data["roster"]) == (
        "FCS", None, 62, [])
    assert data["conference"] == {"key": "big-sky", "short_name": "Big Sky",
                                  "name": "Big Sky Conference"}
    assert data["position_counts"] == dict.fromkeys(POSITION_KEYS, 0)
    assert (data["city"], data["state"], data["stadium"], data["capacity"]) == (
        "Missoula", "MT", None, None)


def test_an_unknown_team_is_a_404(client: TestClient, world: Path) -> None:
    response = client.get("/api/teams/nowhere-state")
    assert response.status_code == 404
    assert response.json() == {"detail": "no team 'nowhere-state'"}


# --- /api/players/{id} ----------------------------------------------------------------------


def test_a_player_and_his_ratings(client: TestClient, world: Path) -> None:
    response = client.get("/api/players/1")
    assert response.status_code == 200
    data = response.json()
    assert {k: v for k, v in data.items() if k != "attributes"} == {
        "nfl_career": None, "nfl_honours": [], "nfl_seasons": [],
        "id": 1, "first_name": "Gunner", "last_name": "Stockton", "position": "QB",
        "position_label": "Quarterback", "ea_position": "QB", "jersey": 14,
        "team": {"key": "georgia", "school": "Georgia", "abbr": "UGA",
                 "colors": ["#ba0c2f", "#000000"]},
        "class_year": 3, "class_label": "Jr", "redshirted": True, "enrolled_season": 2024,
        "last_season": 2028, "seasons_left": 3, "height_in": 73, "weight_lb": 214,
        "home_town": "Tiger", "home_state": "GA", "overall": 90, "source": "ea",
        "morale": None, "injury": None, "injury_weeks": 0, "season_ending": False,
        "scheme_fit": None, "potential": None,
        # His seasons (none stored in the base world), and the career's own: none.
        "overall_start": None, "seasons": [], "career_stats": None, "draft_watch": None,
        "stay": None, "league": "ncaa", "free_agent": False, "birth_date": None, "age": None,
        "years_pro": None, "college": None, "college_team": None}
    # The true potential and trait stay hidden (the staff's view is null in the base world), and
    # EA's own overall and ids stay out of it.
    assert data["potential"] is None
    for hidden in ("dev_trait", "ea_overall", "ea_id", "key", "status"):
        assert hidden not in data
    groups = data["attributes"]
    assert [(g["group"], g["label"]) for g in groups] == list(GROUPS)
    assert [item["key"] for g in groups for item in g["items"]] == [
        a.key for g, _ in GROUPS for a in ATTRIBUTES if a.group == g]
    speed = groups[0]["items"][0]
    assert speed == {"key": "speed", "abbr": "SPD", "label": "Speed", "value": 3}
    kick_return = groups[-1]["items"][-1]
    assert kick_return == {"key": "kick_return", "abbr": "RET", "label": "Kick return",
                           "value": (3 + ATTRIBUTE_KEYS.index("kick_return")) % 100}


def test_a_player_without_ratings_rows_or_a_team(client: TestClient, world: Path) -> None:
    walk_on = client.get("/api/players/9").json()
    assert (walk_on["source"], walk_on["attributes"], walk_on["seasons_left"]) == (
        "generated", [], 5)
    free = client.get("/api/players/30").json()
    assert free["team"] is None
    assert free["position_label"] == "Safety"


def test_an_unknown_player_is_a_404(client: TestClient, world: Path) -> None:
    response = client.get("/api/players/999")
    assert response.status_code == 404
    assert response.json() == {"detail": "no player 999"}
    bad = client.get("/api/players/stockton")
    assert bad.status_code == 422
    assert isinstance(bad.json()["detail"], str)


# --- No world, another world, and the career's world ----------------------------------------


@pytest.mark.parametrize("path", ["/api/conferences", "/api/teams/georgia", "/api/players/1"])
def test_browsing_without_a_world_is_a_409(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 409
    assert response.json() == NOT_BUILT


def test_the_base_world_is_read_without_writing_anything(client: TestClient,
                                                         world: Path) -> None:
    before = (world.read_bytes(), world.stat().st_mtime_ns)
    for path in ("/api/world", "/api/conferences", "/api/teams/georgia", "/api/players/1"):
        assert client.get(path).status_code == 200
    assert (world.read_bytes(), world.stat().st_mtime_ns) == before
    assert sorted(p.name for p in world.parent.iterdir()) == ["base-2026.sqlite"]  # no -wal/-shm


def test_a_rebuilt_world_is_read_again(client: TestClient, world: Path) -> None:
    assert client.get("/api/teams/georgia").json()["school"] == "Georgia"
    world.unlink()
    assert client.get("/api/teams/georgia").json() == NOT_BUILT
    _build(world)
    engine = open_database(world)
    with engine.begin() as conn:
        conn.execute(update(team).where(team.c.key == "georgia").values(nickname="Dawgs"))
    engine.dispose()
    assert client.get("/api/teams/georgia").json()["nickname"] == "Dawgs"


def test_a_world_being_written_is_read_through_its_log(client: TestClient, world: Path) -> None:
    # A writer that hasn't finished (or crashed) leaves committed changes in the -wal file;
    # the read-only view reads through it then, rather than taking the file as unchanging.
    writer = sqlite3.connect(world)
    try:
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute("PRAGMA wal_autocheckpoint = 0")  # keep the change in the log
        writer.execute("UPDATE team SET nickname = 'Dawgs' WHERE key = 'georgia'")
        writer.commit()
        assert Path(f"{world}-wal").stat().st_size > 0
        assert client.get("/api/teams/georgia").json()["nickname"] == "Dawgs"
    finally:
        writer.close()


def test_a_world_from_another_schema_version_is_refused(client: TestClient,
                                                        world: Path) -> None:
    engine = open_database(world)
    write_meta(engine, {"schema_version": 1})
    engine.dispose()
    response = client.get("/api/conferences")
    assert response.status_code == 409
    assert "rebuild the world" in response.json()["detail"]
    summary = client.get("/api/world").json()
    assert summary["built"] is True and summary["teams_fbs"] is None  # the start page still shows


def test_a_file_that_isnt_a_world_is_refused(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "worlds" / "base-2026.sqlite"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a database at all, just some bytes " * 200)
    response = client.get("/api/teams/georgia")
    assert response.status_code == 409
    assert response.json()["detail"].startswith("the world can't be read")
    assert client.get("/api/world").json()["players"] is None


def _engine_for_slot(session: CareerSession, slot: int) -> Engine:
    return open_database(session.saves.working_path(slot))


def test_with_a_career_loaded_its_own_world_is_browsed(client: TestClient,
                                                       session: CareerSession,
                                                       world: Path) -> None:
    session.saves.new_career(1, world)
    engine = _engine_for_slot(session, 1)
    with engine.begin() as conn:
        conn.execute(update(team).where(team.c.key == "georgia").values(school="Georgia (career)"))
    engine.dispose()
    session.saves.save(1)
    assert client.post("/api/saves/1/load").json() == {"ok": True}
    assert client.get("/api/teams/georgia").json()["school"] == "Georgia (career)"
    assert client.get("/api/players/1").json()["team"]["school"] == "Georgia (career)"
    # The summary is the base world's, which the career didn't change.
    assert client.get("/api/world").json()["teams_fbs"] == 3
    world.unlink()  # the career has its own copy
    assert client.get("/api/conferences").status_code == 200



# --- The NFL (docs/NFL.md) ------------------------------------------------------------------


def _add_nfl(path: Path, config: Path) -> None:
    """The Chiefs in the AFC West with a quarterback who played at Georgia, and a free agent;
    the real NFL config (its roster rules rate the team)."""
    shutil.copytree(REPO_ROOT / "data" / "config" / "leagues", config / "leagues")
    engine = open_database(path)
    with engine.begin() as conn:
        conn.execute(conference.insert(), [
            {"id": 10, "key": "afc", "name": "American Football Conference", "short_name": "AFC",
             "level": "NFL", "tier": "NFL", "league": "nfl"}])
        conn.execute(team.insert(), [
            _team(10, "kansas-city-chiefs", "Kansas City", "Chiefs", "KC", "NFL",
                  league="nfl", ea_team_id=9, city="Kansas City", state="MO")])
        conn.execute(membership.insert(), [
            {"season": 2026, "team_id": 10, "conference_id": 10, "division": "AFC West"}])
        pros = [
            _player(100, 10, "Pat", "Passer", "QB", 94, key="madden-100", source="madden",
                    years_pro=9, birth_date="1995-09-17", college="Georgia",
                    college_key="georgia", home_town=None, home_state=None, last_season=2016),
            _player(101, None, "Free", "Agent", "WR", 70, key="madden-101", source="madden",
                    years_pro=0, birth_date="2004-01-02", college="Nowhere State",
                    college_key=None, status="free_agent")]
        conn.execute(player.insert(), pros)
        conn.execute(player_attr.insert(), [_attributes(p["id"], 5) for p in pros])
    engine.dispose()


def test_the_nfl_has_its_own_league(client: TestClient, world: Path, config: Path) -> None:
    _add_nfl(world, config)
    college = client.get("/api/conferences").json()
    assert [c["key"] for c in college["conferences"]] == ["sec", "mac", "big-sky"]
    nfl = client.get("/api/conferences", params={"league": "nfl"}).json()
    (afc,) = nfl["conferences"]
    assert (afc["key"], afc["level"], afc["tier"]) == ("afc", "NFL", "NFL")
    (chiefs,) = afc["teams"]
    assert (chiefs["key"], chiefs["division"], chiefs["players"]) == (
        "kansas-city-chiefs", "AFC West", 1)
    assert chiefs["rating"] is not None
    assert client.get("/api/conferences", params={"league": "xfl"}).status_code == 422
    summary = client.get("/api/world").json()
    assert (summary["teams_nfl"], summary["players_nfl"], summary["players"]) == (1, 1, 10)


def test_an_nfl_team_and_its_players(client: TestClient, world: Path, config: Path) -> None:
    _add_nfl(world, config)
    data = client.get("/api/teams/kansas-city-chiefs").json()
    assert (data["level"], data["league"], data["division"]) == ("NFL", "nfl", "AFC West")
    (qb,) = data["roster"]
    assert (qb["age"], qb["years_pro"], qb["college"], qb["class_label"], qb["seasons_left"]) \
        == (30, 9, "Georgia", "Pro", 0)  # 30 on July 1, 2026
    pro = client.get("/api/players/100").json()
    assert (pro["league"], pro["age"], pro["years_pro"], pro["birth_date"], pro["free_agent"]) \
        == ("nfl", 30, 9, "1995-09-17", False)
    assert pro["college_team"] == {"key": "georgia", "school": "Georgia", "abbr": "UGA",
                                   "colors": ["#ba0c2f", "#000000"]}
    free = client.get("/api/players/101").json()
    assert (free["free_agent"], free["team"], free["college"], free["college_team"]) == (
        True, None, "Nowhere State", None)
    college = client.get("/api/players/1").json()
    assert (college["league"], college["age"], college["years_pro"]) == ("ncaa", None, None)
    assert client.get("/api/teams/georgia").json()["league"] == "ncaa"
