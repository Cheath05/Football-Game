# Adapted from footsim backend/tests/integration/test_phone.py @124b08b
# (with the saves-folder check from backend/tests/unit/test_smoke.py; the rest is new)
"""The M0 API exactly as the frontend uses it, the page it serves, and the phone's key."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import ASGIApp
from starlette.websockets import WebSocketDisconnect

from cfbcoach.api import app as app_module
from cfbcoach.api import routes
from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.core.build_info import build_info
from cfbcoach.persistence.database import create_database, open_database, write_meta
from cfbcoach.persistence.schema import SCHEMA_VERSION
from cfbcoach.phone import main as phone

EMPTY_SLOT: dict[str, Any] = {"has_save": False, "has_autosave": False, "saved_at": None,
                              "meta": {}}


def _career_in_slot(session: CareerSession, world: Path, slot: int, **meta: Any) -> None:
    """A career saved in ``slot``. The API starts careers from M3; until then tests make them."""
    working = session.saves.new_career(slot, world)
    engine = open_database(working)
    write_meta(engine, meta)
    engine.dispose()
    session.saves.save(slot)


# Health, the game and the world


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "version": build_info()["version"],
                               "commit": build_info()["commit"], "default_saves": False,
                               "world_built": False, "in_use": False}


def test_health_says_whether_saves_are_the_default(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    # Browser checks refuse a server on the default saves (the user's careers). Nothing here
    # touches the real folder: the default is pointed at a temporary one.
    real = tmp_path / "real"
    monkeypatch.setattr(routes, "DEFAULT_SAVES", real)
    for root, expected in ((real, True), (tmp_path / "throwaway", False)):
        client = TestClient(create_app(CareerSession(root, tmp_path / "world.sqlite"),
                                       frontend=None))
        assert client.get("/api/health").json()["default_saves"] is expected


def test_game(client: TestClient) -> None:
    response = client.get("/api/game")
    assert response.status_code == 200
    game = response.json()
    assert set(game) == {"name", "first_season", "career_start", "ratings_source", "roadmap"}
    assert (game["name"], game["first_season"], game["career_start"]) == (
        "CFB Coach", 2026, "2026-07-01")
    assert [m["id"] for m in game["roadmap"]] == [f"M{n}" for n in range(10)]
    for milestone in game["roadmap"]:
        assert set(milestone) == {"id", "title", "summary", "status"}
        assert milestone["status"] in ("done", "current", "planned")


def test_world_not_built(client: TestClient) -> None:
    response = client.get("/api/world")
    assert response.status_code == 200
    # What a built world holds is null until there is one (tests/api/test_world_api.py).
    assert response.json() == {"built": False, "file": "base-2026.sqlite", "season": 2026,
                               "source": None, "iteration": None, "teams_fbs": None,
                               "teams_fcs": None, "players": None, "built_at": None}


def test_a_built_world_is_seen(client: TestClient, base_world: Path) -> None:
    assert client.get("/api/world").json()["built"] is True
    assert client.get("/api/health").json()["world_built"] is True


# Saves and the career


def test_three_empty_slots(client: TestClient) -> None:
    response = client.get("/api/saves")
    assert response.status_code == 200
    assert response.json() == {"slots": [{"slot": n, **EMPTY_SLOT} for n in (1, 2, 3)]}


def test_no_career_loaded(client: TestClient) -> None:
    for response in (client.get("/api/career"), client.post("/api/career/save")):
        assert response.status_code == 409
        assert response.json() == {"detail": "no career loaded"}


def test_loading_an_empty_slot_is_a_404(client: TestClient) -> None:
    for url in ("/api/saves/1/load", "/api/saves/1/load?autosave=true"):
        response = client.post(url)
        assert response.status_code == 404
        assert response.json() == {"detail": "slot 1 is empty"}


@pytest.mark.parametrize(("slot", "status"), [("0", 400), ("4", 400), ("two", 422)])
def test_a_bad_slot_is_refused(client: TestClient, slot: str, status: int) -> None:
    for response in (client.post(f"/api/saves/{slot}/load"), client.delete(f"/api/saves/{slot}")):
        assert response.status_code == status
        assert isinstance(response.json()["detail"], str)  # a sentence, even for validation


def test_a_career_loads_saves_and_is_deleted(client: TestClient, session: CareerSession,
                                             base_world: Path) -> None:
    _career_in_slot(session, base_world, 1, school="Michigan")
    assert client.post("/api/saves/1/load").json() == {"ok": True}
    career = client.get("/api/career")
    assert career.status_code == 200
    assert career.json() == {"slot": 1, "meta": {"schema_version": SCHEMA_VERSION,
                                                 "game_date": "2026-07-01", "school": "Michigan"}}
    assert client.post("/api/career/save").json() == {"ok": True}
    first = client.get("/api/saves").json()["slots"][0]
    assert first["has_save"] and first["saved_at"] and first["meta"]["school"] == "Michigan"
    assert client.delete("/api/saves/1").json() == {"ok": True}
    assert client.get("/api/career").status_code == 409  # the career went with its slot
    assert client.get("/api/saves").json()["slots"][0] == {"slot": 1, **EMPTY_SLOT}


def test_the_autosave_loads(client: TestClient, session: CareerSession,
                            base_world: Path) -> None:
    _career_in_slot(session, base_world, 2, week=1)
    engine = open_database(session.saves.working_path(2))
    write_meta(engine, {"week": 2})
    engine.dispose()
    session.saves.autosave(2)
    assert client.post("/api/saves/2/load?autosave=true").json() == {"ok": True}
    assert client.get("/api/career").json()["meta"]["week"] == 2
    assert client.post("/api/saves/2/load").json() == {"ok": True}
    assert client.get("/api/career").json()["meta"]["week"] == 1


def test_a_failed_load_keeps_the_career_open(client: TestClient, session: CareerSession,
                                             base_world: Path) -> None:
    _career_in_slot(session, base_world, 1)
    client.post("/api/saves/1/load")
    assert client.post("/api/saves/2/load").status_code == 404
    assert client.get("/api/career").json()["slot"] == 1


def test_a_save_from_a_newer_build_is_refused(client: TestClient, session: CareerSession,
                                              base_world: Path) -> None:
    _career_in_slot(session, base_world, 1, schema_version=99)
    _career_in_slot(session, base_world, 2)
    client.post("/api/saves/2/load")
    response = client.post("/api/saves/1/load")
    assert response.status_code == 409
    assert "newer than this build" in response.json()["detail"]
    assert client.get("/api/career").json()["slot"] == 2  # still playing slot 2


def test_deleting_an_empty_slot_is_fine(client: TestClient) -> None:
    assert client.delete("/api/saves/3").json() == {"ok": True}


# Errors


def test_an_unknown_api_path_is_a_json_404(client: TestClient) -> None:
    for method in ("GET", "POST", "DELETE"):
        response = client.request(method, "/api/nothing/here")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}


def test_a_crash_is_a_json_500(session: CareerSession, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> None:
        raise RuntimeError("game.yaml went missing")

    monkeypatch.setattr(routes, "load_game", broken)
    client = TestClient(create_app(session=session, frontend=None),
                        raise_server_exceptions=False)
    response = client.get("/api/game")
    assert response.status_code == 500
    assert "game.yaml went missing" in response.json()["detail"]


def test_the_module_builds_the_configured_app_when_asked(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "_app", None)
    monkeypatch.setenv("CFBCOACH_SAVES_DIR", str(tmp_path / "saves"))
    built = app_module.app
    assert app_module.app is built  # once
    assert built.state.session.saves.root == tmp_path / "saves"
    with pytest.raises(AttributeError):
        _ = app_module.nothing


# The page (frontend/dist)


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>CFB Coach</title>")
    (dist / "assets" / "index-abc123.js").write_text("console.log('kickoff')")
    (dist / "icon-192.png").write_bytes(b"\x89PNG not really")
    (tmp_path / "private.txt").write_text("outside the page")
    return dist


def test_the_page_is_served_for_its_routes_and_files(session: CareerSession, dist: Path) -> None:
    client = TestClient(create_app(session=session, frontend=dist))
    for path in ("/", "/saves", "/some/page", "/apiary"):
        response = client.get(path)
        assert response.status_code == 200
        assert "<title>CFB Coach</title>" in response.text
    assert client.get("/assets/index-abc123.js").text == "console.log('kickoff')"
    assert client.get("/icon-192.png").content == b"\x89PNG not really"
    assert client.get("/assets/missing.js").status_code == 404  # never the page
    assert "outside the page" not in client.get("/%2e%2e/private.txt").text


def test_the_page_never_shadows_the_api(session: CareerSession, dist: Path) -> None:
    client = TestClient(create_app(session=session, frontend=dist))
    assert client.get("/api/health").json()["ok"] is True
    for method in ("GET", "POST", "DELETE"):
        for path in ("/api", "/api/", "/api/nothing/here"):
            response = client.request(method, path)
            assert response.status_code == 404
            assert response.json() == {"detail": "Not Found"}
    assert client.post("/api/health").status_code == 405  # a known path keeps its methods


# The phone: nothing answers without the launch's key

PORT, SECRET = 47681, "s3cret"


@pytest.fixture
def bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The app bundle's data folder; it has no world unless a test builds one."""
    monkeypatch.setenv("CFBCOACH_SAVES_DIR", str(tmp_path / "container" / "saves"))
    monkeypatch.setenv("CFBCOACH_DATA_DIR", str(tmp_path / "bundle" / "data"))
    return tmp_path / "bundle" / "data"


def _phone(app: ASGIApp, key: str | None = SECRET,
           host: str = f"127.0.0.1:{PORT}") -> TestClient:
    client = TestClient(app, base_url=f"http://{host}")
    if key is not None:
        client.cookies.set(phone.COOKIE, key)
    return client


def test_the_key_opens_the_game(bundle: Path) -> None:
    app = phone.build(PORT, SECRET)
    for host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
        assert _phone(app, host=host).get("/api/saves").status_code == 200
    assert _phone(app).get("/api/world").json()["built"] is False  # no world in the bundle yet


def test_nothing_answers_without_the_key(bundle: Path) -> None:
    app = phone.build(PORT, SECRET)
    strangers = [(None, f"127.0.0.1:{PORT}"), ("wrong", f"127.0.0.1:{PORT}"),
                 (SECRET, "evil.example"), (SECRET, f"127.0.0.1:{PORT + 1}")]
    for key, host in strangers:
        stranger = _phone(app, key=key, host=host)
        for path in ("/api/saves", "/api/game", "/", "/api/nothing"):
            response = stranger.get(path)
            assert response.status_code == 403  # never 401, which a page reads as signed out
            assert response.json() == {"detail": "forbidden"}
        assert stranger.post("/api/saves/1/load").status_code == 403
        with pytest.raises(WebSocketDisconnect), stranger.websocket_connect(
                f"ws://{host}/api/live"):
            pass
    assert _phone(app, key=None).get("/api/health").status_code == 200  # the host's own check
    assert _phone(app, key=None, host="evil.example").get("/api/health").status_code == 403


def test_the_phone_plays_from_its_copy_of_the_bundled_world(bundle: Path, tmp_path: Path) -> None:
    create_database(bundle / "worlds" / "base-2026.sqlite").dispose()
    app = phone.build(PORT, SECRET)
    assert (tmp_path / "container" / "worlds" / "base-2026.sqlite").exists()
    assert _phone(app).get("/api/world").json()["built"] is True


def test_the_bundled_world_is_copied_when_new_or_changed(tmp_path: Path) -> None:
    bundled, container = tmp_path / "bundle" / "base-2026.sqlite", tmp_path / "container"
    target = phone._world(bundled, container)
    assert target == container / "worlds" / "base-2026.sqlite"
    assert not target.exists()  # no world in the bundle: nothing copied
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b"world 1")
    assert phone._world(bundled, container).read_bytes() == b"world 1"
    target.write_bytes(b"opened read-write")
    assert phone._world(bundled, container).read_bytes() == b"opened read-write"  # kept
    bundled.write_bytes(b"world 2, from an update")
    assert phone._world(bundled, container).read_bytes() == b"world 2, from an update"


def test_the_phone_refuses_to_serve_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CFBCOACH_PHONE_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="no key"):
        phone.main(port=PORT)


def test_the_server_stops_listening_and_starts_again() -> None:
    phone.pause()
    assert phone.state() == {"awake": False, "serving": False}
    phone.resume()
    assert phone.state()["awake"]
