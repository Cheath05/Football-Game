"""The NFL in the base world (world/nfl.py, docs/NFL.md N1): a generated league with the real
config, its build checks, and that adding it leaves every college row as it was; then the Madden
path on small made-up pages (never EA's data)."""

import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_madden import madden_item

from cfbcoach.defs.loader import load_world
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.madden_fetch import LATEST, raw_dir
from cfbcoach.world.build import BuildResult, build_world
from cfbcoach.world.nfl import (
    Colleges,
    StartIds,
    age_on,
    birth_for_age,
    build_nfl,
    college_fold,
    college_names,
    madden_cached,
)

SEED = 2026


@pytest.fixture(scope="module")
def worlds(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, BuildResult]]:
    """The real config's world, generated, with the NFL and without it."""
    folder = tmp_path_factory.mktemp("nfl-worlds")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CFBCOACH_DATA_DIR", str(folder / "nfl-data"))
        nfl = build_world(generated=True, seed=SEED, path=folder / "nfl.sqlite",
                          log=lambda _m: None)
        mp.setenv("CFBCOACH_DATA_DIR", str(folder / "college-data"))
        college = build_world(generated=True, seed=SEED, path=folder / "college.sqlite",
                              log=lambda _m: None, nfl=False)
        yield {"nfl": nfl, "college": college}


def _rows(path: Path, query: str) -> list[dict[str, Any]]:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute(query)]
    finally:
        db.close()


def _verdicts(result: BuildResult) -> dict[str, bool | None]:
    return {c.name: c.passed for c in result.checks}


def test_the_generated_nfl_passes_its_checks(worlds: dict[str, BuildResult]) -> None:
    result = worlds["nfl"]
    nfl = {name: v for name, v in _verdicts(result).items() if "NFL" in name or "Madden" in name}
    assert nfl == {
        "32 NFL teams in 8 divisions of 4": True,
        "every NFL roster has 69+ players (53 active and a practice squad), the floors, at most "
        "90": True,
        "0 unmapped Madden team labels": None,  # generated: no Madden data
        "the NFL overall within 2 of Madden's for 90%+": None,
        "0 unmapped NFL positions": True,
    }
    assert result.meta["nfl"]["source"] == "generated"
    assert result.meta["nfl"]["teams"] == 32
    assert result.meta["players"] == worlds["college"].meta["players"]  # college players only
    assert any(line.startswith("NFL: generated") for line in result.lines)
    assert "## The NFL" in result.report.read_text()


def test_the_nfl_teams_conferences_and_divisions(worlds: dict[str, BuildResult]) -> None:
    path = worlds["nfl"].path
    teams = _rows(path, "SELECT * FROM team WHERE league = 'nfl'")
    assert len(teams) == 32 and {t["level"] for t in teams} == {"NFL"}
    confs = _rows(path, "SELECT * FROM conference WHERE league = 'nfl'")
    assert sorted(c["key"] for c in confs) == ["afc", "nfc"]
    members = _rows(path, "SELECT m.division, c.key FROM membership m JOIN team t ON "
                          "t.id = m.team_id JOIN conference c ON c.id = m.conference_id "
                          "WHERE t.league = 'nfl'")
    divisions = Counter(m["division"] for m in members)
    assert len(divisions) == 8 and set(divisions.values()) == {4}
    assert all(m["division"].startswith(m["key"].upper()) for m in members)
    chiefs = next(t for t in teams if t["key"] == "kansas-city-chiefs")
    assert (chiefs["abbr"], chiefs["ea_team_id"], chiefs["fcs_rating"]) == ("KC", 9, None)
    saints = next(t for t in teams if t["key"] == "new-orleans-saints")
    assert saints["abbr"] == "NO"  # not YAML's false
    college = _rows(path, "SELECT DISTINCT league FROM team WHERE level != 'NFL'")
    assert college == [{"league": "ncaa"}]


def test_the_nfl_players(worlds: dict[str, BuildResult]) -> None:
    path = worlds["nfl"].path
    players = _rows(path, "SELECT * FROM player WHERE years_pro IS NOT NULL")
    rostered = [p for p in players if p["team_id"] is not None]
    free = [p for p in players if p["team_id"] is None]
    assert len(free) == 150 and {p["status"] for p in free} == {"free_agent"}
    assert {p["status"] for p in rostered} == {"active"}
    per_team = Counter(p["team_id"] for p in rostered)
    assert len(per_team) == 32 and min(per_team.values()) >= 69
    rules = load_world("nfl").roster
    for team_id in per_team:
        counts = Counter(p["position"] for p in rostered if p["team_id"] == team_id)
        assert all(counts[pos] >= n for pos, n in rules.floor.items()), counts
    assert {p["position"] for p in players} <= set(POSITION_KEYS)
    assert {p["source"] for p in players} == {"generated"}
    keys = [p["key"] for p in players]
    assert len(set(keys)) == len(keys) and all(k.startswith("gen-nfl-") for k in keys)
    ages = [age_on(date.fromisoformat(p["birth_date"]), date(2026, 7, 1)) for p in players]
    assert min(ages) >= 21 and max(ages) <= 36
    for p, age in zip(players, ages, strict=True):
        assert 0 <= p["years_pro"] <= age - 20
        # college eligibility used up: no college season counts him
        assert p["last_season"] == 2026 - p["years_pro"] - 1
        assert p["potential"] >= p["overall"]
    young = [p for p, a in zip(players, ages, strict=True) if a <= 23]
    old = [p for p, a in zip(players, ages, strict=True) if a >= 30]
    room = lambda group: sum(p["potential"] - p["overall"] for p in group) / len(group)  # noqa: E731
    assert room(young) > room(old) + 3  # the young have room to grow, the old little
    assert {p["dev_trait"] for p in players} == {"normal", "impact", "star", "elite"}
    assert all(p["college_key"] is not None for p in players)  # generated: from FBS programs


def test_college_rows_are_the_same_with_the_nfl(worlds: dict[str, BuildResult]) -> None:
    """The NFL's rows come after college football's: every college id and row is unchanged."""
    with_nfl, without = worlds["nfl"].path, worlds["college"].path
    for table, where in (("conference", "league = 'ncaa'"), ("team", "league = 'ncaa'"),
                         ("player", "years_pro IS NULL"),
                         ("player_attr", "player_id IN (SELECT id FROM player WHERE "
                                         "years_pro IS NULL)"),
                         ("membership", "team_id IN (SELECT id FROM team WHERE "
                                        "league = 'ncaa')")):
        query = f"SELECT * FROM {table} WHERE {where} ORDER BY 1, 2"  # noqa: S608 (own tables)
        assert _rows(with_nfl, query) == _rows(without, query), table
    assert _rows(without, "SELECT COUNT(*) n FROM team WHERE league = 'nfl'") == [{"n": 0}]
    assert _rows(without, "SELECT COUNT(*) n FROM player WHERE years_pro IS NOT NULL") == \
        [{"n": 0}]
    assert worlds["college"].ratings.keys() <= worlds["nfl"].ratings.keys()
    assert {k: r.overall for k, r in worlds["college"].ratings.items()} == \
        {k: worlds["nfl"].ratings[k].overall for k in worlds["college"].ratings}


def test_the_nfl_is_deterministic(tmp_path: Path, worlds: dict[str, BuildResult]) -> None:
    again = build_world(generated=True, seed=SEED, path=tmp_path / "again.sqlite",
                        log=lambda _m: None)
    query = "SELECT * FROM player WHERE years_pro IS NOT NULL ORDER BY id"
    assert _rows(again.path, query) == _rows(worlds["nfl"].path, query)


def test_college_names_link_to_world_teams() -> None:
    colleges = Colleges(college_names())
    assert colleges.key("Ohio State") == "ohio-state"
    assert colleges.key("Texas AM") == "texas-am"  # "&" left out, as EA writes it
    assert colleges.key("Mississippi St.") == "mississippi-state"
    assert colleges.key("USC") == "usc"  # its own name, before anyone's alias
    assert colleges.key("Miami (FL)") == "miami"
    assert colleges.key("Miami Univ.") == "miami-oh"  # leagues/nfl/colleges.yaml
    assert colleges.key("No College") is None
    assert colleges.key(None) is None
    assert college_fold("Florida A&M University") == "florida am"


def test_birth_dates_for_an_age() -> None:
    for offset in (0, 100, 364):
        born = birth_for_age(25, 2026, offset)
        assert age_on(born, date(2026, 7, 1)) == 25


# --- From Madden (made-up pages) ----------------------------------------------------------------


def _save(folder: Path, iteration: str, items: list[dict[str, Any]], total: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for item in items:
        item["iteration"] = {"id": iteration}
    (folder / "page-001.json").write_text(json.dumps({"iteration": iteration, "items": items}))
    (folder / "manifest.json").write_text(json.dumps({"iteration": iteration, "total": total}))


def test_an_nfl_from_madden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CFBCOACH_DATA_DIR", str(tmp_path))
    assert not madden_cached()
    teams = load_world("nfl").teams
    items, n = [], 1
    for t in teams:  # a quarterback and a receiver for each club
        for position in ("QB", "WR"):
            items.append(madden_item(n, team=(t.ea_id, t.nickname), position=position,
                                     college="Texas Tech" if n % 2 else "Nowhere State"))
            n += 1
    rostered = list(items)
    _save(raw_dir(LATEST), LATEST, items, len(items))
    launch = [madden_item(m["id"], team=(9, "Chiefs")) for m in rostered[:3]]
    launch += [madden_item(5000 + i, team=None, age=33, years_pro=11) for i in range(5)]
    _save(raw_dir("1-base"), "1-base", launch, len(launch))
    assert madden_cached()

    build = build_nfl(2026, StartIds(conference=10, team=300, player=20000), seed=SEED,
                      generated=False, log=lambda _m: None)
    players = build.rows["player"]
    assert build.source == "madden" and build.launch == "1-base"
    assert not build.unmapped and not build.missing
    madden = [p for p in players if p["source"] == "madden"]
    assert len(madden) == 2 * 32 + 5
    assert {p["key"] for p in madden} >= {"madden-1", "madden-5000"}
    assert {p["ea_id"] for p in madden if p["team_id"] is None} == set(range(5000, 5005))
    assert all(p["status"] == "free_agent" for p in players if p["team_id"] is None)
    tech = next(p for p in madden if p["college"] == "Texas Tech")
    assert tech["college_key"] == "texas-tech" and tech["birth_date"] == "1995-09-17"
    assert next(p for p in madden if p["college"] == "Nowhere State")["college_key"] is None
    # the rest of each roster is generated depth, up to the floors and the minimum
    per_team = Counter(p["team_id"] for p in players if p["team_id"] is not None)
    assert min(per_team.values()) >= 69
    assert [r["id"] for r in build.rows["team"]] == list(range(300, 332))
    assert min(p["id"] for p in players) == 20000
    assert [r["id"] for r in build.rows["conference"]] == [10, 11]
