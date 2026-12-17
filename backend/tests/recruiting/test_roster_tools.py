"""The roster's tools: comparing two people (career/compare.py) shows what the game already
shows of each (a recruit's scouting, never his hidden ratings), the picker lists the roster,
the portal and the board, position first; the depth chart's thin-position warnings come from the
roster plan; the potential tiers come from roster_tools.yaml. Their routes need a career."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.compare import candidates, compare, key_attributes, parse_ref
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.potential import potentials
from cfbcoach.career.queries import NotFound
from cfbcoach.career.sim import Simulator
from cfbcoach.career.teams import load_teams_info
from cfbcoach.career.thin import thin_positions, thin_view
from cfbcoach.core.paths import config_dir
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.defs.management import load_management
from cfbcoach.defs.roster_tools import RosterToolsDef, load_roster_tools
from cfbcoach.persistence.schema import player
from cfbcoach.recruiting import actions
from cfbcoach.recruiting.queries import prospect, prospects


def _user_players(conn: Any, team_id: int, position: str) -> list[int]:
    return [int(r.id) for r in conn.execute(
        select(player.c.id).where(player.c.team_id == team_id, player.c.status == "active",
                                  player.c.position == position)
        .order_by(player.c.overall.desc(), player.c.id))]


def test_references_and_key_ratings() -> None:
    assert parse_ref("p12") == ("player", 12) and parse_ref("r7") == ("recruit", 7)
    for bad in ("12", "x3", "p", "p-1", "r1.5"):
        with pytest.raises(CareerError):
            parse_ref(bad)
    n = load_roster_tools().compare.key_attributes
    qb = key_attributes("QB")
    assert len(qb) == n and "throw_power" in qb and len(set(qb)) == n
    assert key_attributes("K", 2) == key_attributes("K")[:2]


def test_a_player_and_a_recruit_side_by_side(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        me = teams.by_key[meta.team].id
        qb = _user_players(conn, me, "QB")[0]
        rid = prospects(conn, position="QB", limit=1)["rows"][0]["id"]
        actions.scout(conn, rid)  # a little knowledge: still ranges
        out = compare(conn, meta, teams, f"p{qb}", f"r{rid}")
        a, b = out["a"], out["b"]
        assert a["kind"] == "player" and a["where"] == "Your roster"
        assert a["overall"][0] == a["overall"][1] and a["attributes"]
        assert a["potential"]["own"] and a["potential"]["trait"]
        mine = potentials(conn, meta, [qb])[qb]
        assert (a["potential"]["value"], a["potential"]["low"]) == (mine["value"], mine["low"])
        assert a["potential"]["tier"] == load_roster_tools().tier(mine["value"])
        # The recruit: as his prospect page shows him, his ratings hidden.
        page = prospect(conn, rid)
        assert b["kind"] == "recruit" and b["attributes"] is None and b["stats"] is None
        assert b["overall"] == page["scouted"]["overall"]
        assert [b["potential"]["low"], b["potential"]["high"]] == page["scouted"]["potential"]
        assert b["potential"]["trait"] == page["scouted"]["dev_trait"] and not b["potential"]["own"]
        assert b["fit"] == page["fit"] and b["stars"] == page["stars"]
        assert b["class_label"] == "HS" and b["seasons_left"] is None
        assert [x["key"] for x in out["attributes"]] == key_attributes("QB")
        # Different positions: the first's key ratings, then the second's.
        wr = _user_players(conn, me, "WR")[0]
        mixed = compare(conn, meta, teams, f"p{qb}", f"p{wr}")
        keys = [x["key"] for x in mixed["attributes"]]
        assert keys[:len(key_attributes("QB"))] == key_attributes("QB")
        assert set(key_attributes("WR")) <= set(keys) and len(keys) == len(set(keys))
        assert compare(conn, meta, teams, f"p{qb}", None)["b"] is None
        with pytest.raises(NotFound):
            compare(conn, meta, teams, "p99999999", None)
        with pytest.raises(NotFound):
            compare(conn, meta, teams, "r99999999", None)


def test_the_picker_lists_the_position_first(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        me = teams.by_key[meta.team].id
        rid = prospects(conn, position="QB", limit=1)["rows"][0]["id"]
        actions.set_board(conn, rid, True)
        qb = _user_players(conn, me, "QB")[0]
        rows = candidates(conn, meta, teams, position="QB", exclude=f"p{qb}", limit=200)
        refs = [r["ref"] for r in rows]
        assert f"p{qb}" not in refs and f"r{rid}" in refs
        positions = [r["position"] for r in rows]
        firsts = positions[:positions.index(next(p for p in positions if p != "QB"))]
        assert firsts and all(p == "QB" for p in firsts) and "QB" not in positions[len(firsts):]
        assert next(r for r in rows if r["ref"] == f"r{rid}")["where"] == "Recruiting board"
        # The roster before the recruits, the best first, at the position.
        qbs = [r for r in rows if r["position"] == "QB"]
        kinds = [r["kind"] for r in qbs]
        assert kinds == sorted(kinds, key=lambda k: k != "player")
        overalls = [r["overall"][0] for r in qbs if r["kind"] == "player"]
        assert overalls == sorted(overalls, reverse=True)
        # A name search finds anyone in the class, not just the board.
        other = prospects(conn, position="WR", limit=1)["rows"][0]
        found = candidates(conn, meta, teams, q=other["name"].split()[-1].upper())
        assert f"r{other['id']}" in [r["ref"] for r in found]
        assert len(candidates(conn, meta, teams, limit=3)) == 3


def test_thin_positions_count_returners_transfers_and_commits() -> None:
    def pos(position: str, counted: int, leaving: int, transfers: int, commits: int,
            from_portal: int = 0) -> dict[str, Any]:
        returning = [{"counted": True}] * counted + [{"counted": False}] * leaving
        return {"position": position, "starters": 1, "returning": returning,
                "transfers": [{}] * transfers, "commits": [{}] * commits,
                "projected": counted + transfers + commits, "from_portal": from_portal}

    slots = load_management().depth.slots
    backups = load_roster_tools().backups
    need_qb = len(slots["QB"]) + backups["QB"]
    plan = {"positions": [pos("QB", need_qb - 2, 2, 0, 1, from_portal=1),
                          pos("WR", 9, 0, 0, 0), pos("K", 0, 1, 0, 0)]}
    thin = thin_positions(plan)
    assert [t["position"] for t in thin] == ["QB", "K"]
    qb = thin[0]
    assert qb["needed"] == need_qb and qb["projected"] == need_qb - 1 and qb["short"] == 1
    assert (qb["returning"], qb["leaving"], qb["commits"]) == (need_qb - 2, 2, 1)
    assert qb["no_starter"] and qb["label"] == "Quarterback"
    assert thin[1]["short"] == len(slots["K"]) + backups["K"]


def test_the_thin_view_on_a_career(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
        view = thin_view(conn, meta, load_teams_info(conn, meta.season))
        assert view["next_season"] == meta.season + 1 and view["portal_open"] is False
        for t in view["positions"]:
            assert t["short"] == t["needed"] - t["projected"] > 0
            assert t["projected"] == t["returning"] + t["transfers"] + t["commits"]


def test_the_definitions_are_checked(tmp_path: Path) -> None:
    raw = yaml.safe_load((config_dir() / "roster_tools.yaml").read_text())
    tools = RosterToolsDef.model_validate(raw)
    assert [tools.tier(v) for v in (99, 85, 84, 70, 69, 0)] == \
        ["elite", "elite", "high", "solid", "limited", "limited"]
    for change in ({"potential_tiers": raw["potential_tiers"][:-1]},  # no tier from 0
                   {"potential_tiers": list(reversed(raw["potential_tiers"]))},
                   {"backups": {**raw["backups"], "QB": -1}},
                   {"backups": {k: v for k, v in raw["backups"].items() if k != "QB"}}):
        path = tmp_path / "roster_tools.yaml"
        path.write_text(yaml.safe_dump({**raw, **change}))
        with pytest.raises(DefinitionError):
            load_yaml(path, RosterToolsDef)


@pytest.fixture
def api(recruiting_world: Path, tmp_path: Path, fake_sim: Simulator) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", recruiting_world, sim=fake_sim)
    with TestClient(create_app(session=session, frontend=None)) as client:
        yield client
    session.close()


def test_the_routes(api: TestClient) -> None:
    assert api.get("/api/compare", params={"a": "p1"}).status_code == 409
    assert api.get("/api/roster/thin").status_code == 409
    tiers = api.get("/api/potential-tiers").json()["tiers"]
    assert [t["key"] for t in tiers] == [t.key for t in load_roster_tools().potential_tiers]
    created = api.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                "team": "ohio-state", "coach": "Pat Smith"})
    assert created.status_code == 200, created.text
    roster = api.get("/api/teams/ohio-state").json()["roster"]
    assert all(p["potential"]["tier"] in {t["key"] for t in tiers} for p in roster)
    qb = next(p for p in roster if p["position"] == "QB")
    rid = api.get("/api/recruiting/prospects", params={"position": "QB", "limit": 1}
                  ).json()["rows"][0]["id"]
    out = api.get("/api/compare", params={"a": f"p{qb['id']}", "b": f"r{rid}"})
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["a"]["name"] == f"{qb['first_name']} {qb['last_name']}"
    assert body["b"]["attributes"] is None and body["attributes"]
    assert api.get("/api/compare", params={"a": "q1"}).status_code == 422
    assert api.get("/api/compare", params={"a": "p99999999"}).status_code == 404
    picked = api.get("/api/compare/candidates",
                     params={"position": "QB", "exclude": f"p{qb['id']}"}).json()["rows"]
    assert picked and picked[0]["position"] == "QB"
    assert f"p{qb['id']}" not in [r["ref"] for r in picked]
    thin = api.get("/api/roster/thin")
    assert thin.status_code == 200, thin.text
    assert thin.json()["next_season"] == 2027
