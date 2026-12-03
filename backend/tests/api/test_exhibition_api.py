"""Exhibition games (api/exhibition.py): the playbooks a side can be given, and a game between two
teams played in the loaded career's world, else in the base world (read only).

The engine is never run here: its two seams (``_play_exhibition`` and ``_catalog``) are replaced by
a fake that records what it was asked and reads the world it was handed, so these tests cover the
API layer alone (the request, the seed, the world, the errors) whatever state the engine is in. The
seams themselves are run once against a stand-in for the engine's public API."""

import secrets
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, select, update

from cfbcoach.api import exhibition
from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.persistence.database import create_database, open_database
from cfbcoach.persistence.schema import conference, membership, season, team

NOT_BUILT = {"detail": "the world isn't built yet: run cfbcoach build-world"}
CATALOG: dict[str, list[dict[str, Any]]] = {
    "offense": [
        {"key": "air-raid", "name": "Air Raid", "summary": "Four wide, throw it everywhere."},
        {"key": "flexbone", "name": "Flexbone", "summary": "The triple option, under center."},
    ],
    "defense": [
        {"key": "4-3", "name": "4-3", "summary": "Four down linemen, three linebackers."},
        {"key": "3-4", "name": "3-4", "summary": "Three down linemen, pressure from anywhere."},
    ],
}
GEORGIA_AT_HOME = {"home": "georgia", "away": "montana-state"}


class FakeEngine:
    """Stands in for the engine: records each game it's asked for and answers with a small
    report naming the teams as the world it was handed has them."""

    def __init__(self) -> None:
        self.games: list[dict[str, Any]] = []
        self.catalogs = 0
        self.error: Exception | None = None

    def play(self, conn: Connection, home: str, away: str, *, seed: int, neutral: bool,
             playbooks: dict[str, str]) -> dict[str, Any]:
        self.games.append({"home": home, "away": away, "seed": seed, "neutral": neutral,
                           "playbooks": dict(playbooks)})
        if self.error is not None:
            raise self.error
        schools = {key: school for key, school in conn.execute(select(team.c.key, team.c.school))}
        return {"version": 1, "key": f"exh-2026-{away}{'vs' if neutral else '@'}{home}",
                "seed": seed, "neutral": neutral,
                "home": {"key": home, "school": schools[home]},
                "away": {"key": away, "school": schools[away]},
                "read_only": bool(conn.exec_driver_sql("PRAGMA query_only").scalar())}

    def catalog(self) -> dict[str, list[dict[str, Any]]]:
        self.catalogs += 1
        return CATALOG


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
    fake = FakeEngine()
    monkeypatch.setattr(exhibition, "_play_exhibition", fake.play)
    monkeypatch.setattr(exhibition, "_catalog", fake.catalog)
    return fake


def _build(path: Path) -> None:
    """A two-team world: Georgia (FBS, in the SEC) and Montana State (FCS, in the Big Sky)."""
    engine = create_database(path)
    with engine.begin() as conn:
        conn.execute(season.insert(), [{"year": 2026, "label": "2026"}])
        conn.execute(conference.insert(), [
            {"id": 1, "key": "sec", "name": "Southeastern Conference", "short_name": "SEC",
             "level": "FBS", "tier": "P4"},
            {"id": 2, "key": "big-sky", "name": "Big Sky Conference", "short_name": "Big Sky",
             "level": "FCS", "tier": "FCS"},
        ])
        common = {"latitude": 40.0, "longitude": -100.0, "stadium": None, "capacity": None,
                  "ea_team_id": None, "ea_label": None}
        conn.execute(team.insert(), [
            {"id": 1, "key": "georgia", "school": "Georgia", "short_name": "Georgia",
             "nickname": "Bulldogs", "abbr": "UGA", "level": "FBS", "state": "GA",
             "city": "Athens", "color_primary": "#ba0c2f", "color_secondary": "#000000",
             "prestige": 92, "fcs_rating": None, **common},
            {"id": 2, "key": "montana-state", "school": "Montana State",
             "short_name": "Montana St.", "nickname": "Bobcats", "abbr": "MTST", "level": "FCS",
             "state": "MT", "city": "Bozeman", "color_primary": "#00205b",
             "color_secondary": "#b9975b", "prestige": 30, "fcs_rating": 67, **common},
        ])
        conn.execute(membership.insert(), [{"season": 2026, "team_id": 1, "conference_id": 1},
                                           {"season": 2026, "team_id": 2, "conference_id": 2}])
    engine.dispose()


@pytest.fixture
def world(world_path: Path) -> Path:
    _build(world_path)
    return world_path


@pytest.fixture
def session(saves_root: Path, world_path: Path) -> Iterator[CareerSession]:
    session = CareerSession(saves_root, world_path)
    yield session
    session.close_all()


@pytest.fixture
def client(session: CareerSession) -> Iterator[TestClient]:
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client


# --- The seams -----------------------------------------------------------------------------


def test_the_seams_use_the_engines_public_api(client: TestClient, world: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """``play_exhibition(...).to_json()`` and ``playbook_catalog()``, as docs/ENGINE.md has them."""
    games: list[tuple[Any, ...]] = []

    class Report:
        def __init__(self, seed: int) -> None:
            self.seed = seed

        def to_json(self) -> dict[str, Any]:
            return {"version": 1, "seed": self.seed}

    def play_exhibition(conn: Connection, home: str, away: str, *, seed: int,
                        neutral: bool = False, playbooks: dict[str, str] | None = None) -> Report:
        games.append((home, away, seed, neutral, playbooks))
        return Report(seed)

    stand_in = SimpleNamespace(play_exhibition=play_exhibition, playbook_catalog=lambda: CATALOG)
    monkeypatch.setattr(exhibition, "_engine", lambda: stand_in)
    assert client.get("/api/playbooks").json() == CATALOG
    body = {**GEORGIA_AT_HOME, "seed": 11, "away_offense": "flexbone"}
    assert client.post("/api/exhibition", json=body).json() == {"version": 1, "seed": 11}
    assert games == [("georgia", "montana-state", 11, False, {"away_offense": "flexbone"})]


# --- /api/playbooks -------------------------------------------------------------------------


def test_the_playbooks_are_the_engines_and_need_no_world(client: TestClient,
                                                          engine: FakeEngine) -> None:
    response = client.get("/api/playbooks")
    assert response.status_code == 200
    assert response.json() == CATALOG


# --- /api/exhibition ------------------------------------------------------------------------


def test_a_game_is_the_engines_report(client: TestClient, engine: FakeEngine,
                                      world: Path) -> None:
    response = client.post("/api/exhibition", json={**GEORGIA_AT_HOME, "seed": 7})
    assert response.status_code == 200
    assert response.json() == {
        "version": 1, "key": "exh-2026-montana-state@georgia", "seed": 7, "neutral": False,
        "home": {"key": "georgia", "school": "Georgia"},
        "away": {"key": "montana-state", "school": "Montana State"}, "read_only": True}
    # Home field unless the request says otherwise, and each team's own playbooks.
    assert engine.games == [{"home": "georgia", "away": "montana-state", "seed": 7,
                             "neutral": False, "playbooks": {}}]
    assert engine.catalogs == 0  # no playbooks given, so none to check


def test_the_site_and_the_playbooks_given_are_passed_on(client: TestClient, engine: FakeEngine,
                                                        world: Path) -> None:
    body = {"home": "montana-state", "away": "georgia", "neutral": True, "seed": 0,
            "home_offense": "flexbone", "away_defense": "3-4"}
    response = client.post("/api/exhibition", json=body)
    assert response.status_code == 200
    assert response.json()["key"] == "exh-2026-georgiavsmontana-state"
    # Only the playbooks the request names: the other two stay the teams' own.
    assert engine.games == [{"home": "montana-state", "away": "georgia", "seed": 0,
                             "neutral": True,
                             "playbooks": {"home_offense": "flexbone", "away_defense": "3-4"}}]


def test_the_same_seed_is_handed_on_every_time(client: TestClient, engine: FakeEngine,
                                               world: Path) -> None:
    body = {**GEORGIA_AT_HOME, "seed": exhibition.MAX_SEED, "home_offense": "air-raid"}
    first, again = (client.post("/api/exhibition", json=body).json() for _ in range(2))
    assert first == again
    assert first["seed"] == exhibition.MAX_SEED  # still exact as a JavaScript number
    assert engine.games[0] == engine.games[1]


def test_without_a_seed_the_api_picks_one(client: TestClient, engine: FakeEngine, world: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def randbelow(n: int) -> int:
        asked.append(n)
        return 424242

    monkeypatch.setattr(secrets, "randbelow", randbelow)
    response = client.post("/api/exhibition", json=GEORGIA_AT_HOME)
    assert response.status_code == 200
    assert response.json()["seed"] == 424242  # the report says which seed it was
    assert asked == [2**31]
    assert engine.games[0]["seed"] == 424242


def test_seeds_picked_by_the_api_are_in_range(client: TestClient, engine: FakeEngine,
                                              world: Path) -> None:
    seeds = [client.post("/api/exhibition", json=GEORGIA_AT_HOME).json()["seed"]
             for _ in range(5)]
    assert all(isinstance(s, int) and 0 <= s < 2**31 for s in seeds)
    assert [g["seed"] for g in engine.games] == seeds


@pytest.mark.parametrize("message", ["no team 'nowhere-state'", "a team can't play itself"])
def test_the_engines_value_error_is_a_400(client: TestClient, engine: FakeEngine, world: Path,
                                          message: str) -> None:
    engine.error = ValueError(message)
    response = client.post("/api/exhibition", json={"home": "georgia", "away": "nowhere-state"})
    assert response.status_code == 400
    assert response.json() == {"detail": message}


@pytest.mark.parametrize(("slot", "key", "kind"), [
    ("home_offense", "wishbone", "offense"),  # not a playbook at all
    ("home_offense", "4-3", "offense"),  # a defense, given as the offense
    ("away_defense", "air-raid", "defense"),
])
def test_a_playbook_that_isnt_one_is_a_400(client: TestClient, engine: FakeEngine, world: Path,
                                           slot: str, key: str, kind: str) -> None:
    response = client.post("/api/exhibition", json={**GEORGIA_AT_HOME, slot: key})
    assert response.status_code == 400
    assert response.json() == {"detail": f"{slot}: no {kind} playbook {key!r}"}
    assert engine.games == []


@pytest.mark.parametrize("body", [
    {"home": "georgia"},  # no opponent
    {"home": "", "away": "georgia"},
    {**GEORGIA_AT_HOME, "seed": -1},
    {**GEORGIA_AT_HOME, "seed": 2**53},  # past what the page can send back exactly
    {**GEORGIA_AT_HOME, "seed": 1.5},
    {**GEORGIA_AT_HOME, "seed": "lucky"},
    {**GEORGIA_AT_HOME, "neutral": "maybe"},
    {**GEORGIA_AT_HOME, "home_offense": ""},
    {**GEORGIA_AT_HOME, "home_offence": "air-raid"},  # misspelt: an error, not ignored
])
def test_a_malformed_request_is_a_422(client: TestClient, engine: FakeEngine, world: Path,
                                      body: dict[str, Any]) -> None:
    response = client.post("/api/exhibition", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert engine.games == []


def test_without_a_world_it_is_a_409(client: TestClient, engine: FakeEngine) -> None:
    response = client.post("/api/exhibition", json=GEORGIA_AT_HOME)
    assert response.status_code == 409
    assert response.json() == NOT_BUILT
    assert engine.games == []


def test_the_base_world_is_only_read(client: TestClient, engine: FakeEngine, world: Path) -> None:
    before = (world.read_bytes(), world.stat().st_mtime_ns)
    response = client.post("/api/exhibition", json=GEORGIA_AT_HOME)
    assert response.json()["read_only"] is True  # the engine is handed a read-only connection
    assert (world.read_bytes(), world.stat().st_mtime_ns) == before
    assert sorted(p.name for p in world.parent.iterdir()) == [world.name]  # no -wal or -shm


def test_with_a_career_loaded_its_world_is_played_in(client: TestClient, engine: FakeEngine,
                                                     session: CareerSession,
                                                     world: Path) -> None:
    session.saves.new_career(1, world)
    career = open_database(session.saves.working_path(1))
    with career.begin() as conn:
        conn.execute(update(team).where(team.c.key == "georgia")
                     .values(school="Georgia (career)"))
    career.dispose()
    session.saves.save(1)
    assert client.post("/api/saves/1/load").json() == {"ok": True}
    world.unlink()  # the career has its own copy of the world
    response = client.post("/api/exhibition", json=GEORGIA_AT_HOME)
    assert response.status_code == 200
    assert response.json()["home"] == {"key": "georgia", "school": "Georgia (career)"}
