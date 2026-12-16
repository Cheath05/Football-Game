"""Recruiting chances (recruiting/chances.py): every prospect's label from prestige, distance and
where the user stands, and the Prospects list's "Realistic for you" filter."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.sim import Simulator
from cfbcoach.recruiting.chances import Program, chance

LABELS = ("good", "reach", "long_shot", "out_of_reach")


@pytest.fixture
def api(recruiting_world: Path, tmp_path: Path, fake_sim: Simulator) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", recruiting_world, sim=fake_sim)
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close()


def _label(prestige: int, rank: int, state: str = "OH", standing: int | None = None,
           status: str = "open", team_id: int | None = None) -> str | None:
    columbus = Program(1, prestige, 40.0, -83.0, "midwest")
    found = chance(columbus, national_rank=rank, state=state, status=status, team_id=team_id,
                   standing=standing)
    return None if found is None else str(found["label"])


def test_the_labels_follow_prestige_distance_and_standing() -> None:
    assert _label(95, 5) == "good"  # a blue blood and a top recruit
    assert _label(35, 5) == "out_of_reach"  # a small program and a top recruit
    assert _label(35, 2900) == "good"  # ... and an unranked local one
    order = [LABELS.index(str(_label(70, 200, state=s))) for s in ("OH", "TX", "AK")]
    assert order == sorted(order)  # further away is never better
    behind, ahead = _label(70, 150, standing=9), _label(70, 150, standing=1)
    assert LABELS.index(str(ahead)) <= LABELS.index(str(behind))


def test_signed_prospects_have_no_label_and_his_commit_is_a_good_fit() -> None:
    assert _label(35, 5, status="signed", team_id=9) is None
    assert _label(35, 5, status="committed", team_id=1) == "good"
    elsewhere = _label(80, 60, status="committed", team_id=9)
    assert LABELS.index(str(elsewhere)) >= LABELS.index(str(_label(80, 60)))


def test_every_prospect_shows_a_chance_and_the_realistic_filter(api: TestClient) -> None:
    assert api.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                             "team": "boston-college",
                                             "coach": "Pat Smith"}).status_code == 200
    rows = api.get("/api/recruiting/prospects", params={"limit": 200}).json()["rows"]
    assert rows and all(r["chance"]["label"] in LABELS for r in rows)
    assert all(r["chance"]["prestige"] > 0 and r["chance"]["miles"] >= 0 for r in rows)
    everyone = api.get("/api/recruiting/prospects", params={"limit": 1}).json()["total"]
    real = api.get("/api/recruiting/prospects", params={"realistic": True, "limit": 50}).json()
    assert 0 < real["total"] < everyone
    assert all(r["chance"]["label"] in ("good", "reach") for r in real["rows"])
    ranks = [r["national_rank"] for r in real["rows"]]
    assert ranks == sorted(ranks)
    more = api.get("/api/recruiting/prospects",
                   params={"realistic": True, "limit": 50, "offset": 50}).json()
    assert not {r["id"] for r in more["rows"]} & {r["id"] for r in real["rows"]}
    rid = rows[0]["id"]
    page = api.get(f"/api/recruiting/prospects/{rid}").json()
    assert page["chance"]["label"] in LABELS and page["chance"]["standing"] is None
    board = api.post("/api/recruiting/board", json={"recruit_id": rid}).json()
    assert board["rows"][0]["chance"]["standing"] == board["rows"][0]["standing"]
