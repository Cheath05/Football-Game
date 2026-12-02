"""The world build (world/build.py, ``cfbcoach build-world``) in a tiny made-up league: three FBS
teams and two FCS teams in a temporary config folder, rated by a made-up overall formula, from
generated rosters or from made-up EA pages (never EA's data)."""

import json
import shutil
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_ea_import import ea_item, write_raw
from test_generate import MODEL, PLAYERS

from cfbcoach.cli import main
from cfbcoach.core.paths import REPO_ROOT, data_dir
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.defs.loader import load_world
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_fetch import raw_dir
from cfbcoach.ratings.fit import fit_profiles, profiles_yaml
from cfbcoach.ratings.overall import load_overall
from cfbcoach.world.build import BuildError, BuildResult, build_world, content_hash
from cfbcoach.world.generate import DEV_TRAITS, load_generation, load_names, load_places

REAL_CONFIG = REPO_ROOT / "data" / "config"
SEASON = 2026
EA_IDS = {"QB": "QB", "RB": "HB", "FB": "FB", "WR": "WR", "TE": "TE", "OT": "LT", "OG": "RG",
          "C": "C", "EDGE": "LE", "DT": "DT", "LB": "MLB", "CB": "CB", "S": "FS", "K": "K",
          "P": "P"}


def _team(key: str, school: str, conference: str, state: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "school": school, "short_name": school[:10], "nickname": "Bears",
            "abbr": key[:3].upper(), "conference": conference, "state": state, "city": "Town",
            "latitude": 40.0, "longitude": -90.0, "colors": ["#112233", "#ffffff"], **extra}


FBS = [_team("alpha-state", "Alpha State", "east", "OH", prestige=90, ea_id=101,
             ea_label="Alpha State"),
       _team("beta-tech", "Beta Tech", "east", "TX", prestige=50, ea_id=102,
             ea_label="Beta Tech"),
       _team("gamma-u", "Gamma U", "west", "WY", prestige=20, ea_id=103, ea_label="Gamma U")]
FCS = [_team("delta", "Delta", "south", "MT", rating=60),
       _team("epsilon", "Epsilon", "south", "ND", rating=40)]


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tiny config folder: the real roster rules, generation settings, names and places, a
    made-up league and overall formula, and profiles of made-up players."""
    root = tmp_path / "config"
    world = root / "world"
    world.mkdir(parents=True)
    for name in ("roster.yaml", "generation.yaml", "names.yaml", "places.yaml"):
        shutil.copy(REAL_CONFIG / "world" / name, world / name)
    (world / "conferences.yaml").write_text(yaml.safe_dump({"season": SEASON, "conferences": [
        {"key": "east", "name": "East Conference", "short_name": "East", "level": "FBS",
         "tier": "P4", "teams": 2},
        {"key": "west", "name": "West Conference", "short_name": "West", "level": "FBS",
         "tier": "G6", "teams": 1},
        {"key": "south", "name": "South Conference", "short_name": "South", "level": "FCS",
         "tier": "FCS", "teams": 2}]}))
    (world / "teams_fbs.yaml").write_text(yaml.safe_dump({"teams": FBS}))
    (world / "teams_fcs.yaml").write_text(yaml.safe_dump({"teams": FCS}))
    ratings = root / "ratings"
    ratings.mkdir()
    (ratings / "overall.yaml").write_text(yaml.safe_dump(MODEL.definition.model_dump()))
    (ratings / "profiles.yaml").write_text(profiles_yaml(fit_profiles(MODEL, PLAYERS, "test")))
    fit = yaml.safe_load((REAL_CONFIG / "ratings" / "fit.yaml").read_text())
    fit.update(max_styles=1, restarts=1)
    (ratings / "fit.yaml").write_text(yaml.safe_dump(fit))
    monkeypatch.setenv("CFBCOACH_CONFIG_DIR", str(root))
    return root


def _rows(path: Path, query: str) -> list[sqlite3.Row]:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        return db.execute(query).fetchall()
    finally:
        db.close()


def _check_rosters(path: Path) -> list[sqlite3.Row]:
    """Every FBS roster's size, floors, long snappers and eligibility; returns the players."""
    rules = load_world().roster
    players = _rows(path, "SELECT p.*, t.key AS team_key FROM player p "
                          "JOIN team t ON t.id = p.team_id")
    attrs = {r["player_id"]: r for r in _rows(path, "SELECT * FROM player_attr")}
    model = load_overall()
    by_team: dict[str, Counter[str]] = {}
    for p in players:
        by_team.setdefault(p["team_key"], Counter())[p["position"]] += 1
        year = SEASON - p["enrolled_season"] + 1
        assert 1 <= year <= 5
        assert p["last_season"] == max(SEASON, p["enrolled_season"] + 4)
        if year == 5 and p["source"] == "generated":
            assert p["redshirted"] == 1
        assert p["overall"] <= p["potential"] <= 99
        assert p["dev_trait"] in DEV_TRAITS
        ratings = [attrs[p["id"]][k] for k in ATTRIBUTE_KEYS]
        assert all(0 <= r <= 99 for r in ratings)
        assert p["overall"] == model.overall(p["position"], ratings)
    assert set(by_team) == {t["key"] for t in FBS}  # FCS teams have no stored roster
    for counts in by_team.values():
        assert rules.min_players <= sum(counts.values()) <= rules.max_players
        assert all(counts[pos] >= n for pos, n in rules.floor.items())
        assert 1 <= counts["LS"] <= 2
    return players


def _verdicts(result: BuildResult) -> dict[str, bool | None]:
    return {c.name: c.passed for c in result.checks}


def test_a_generated_world(config: Path, tmp_path: Path) -> None:
    result = build_world(generated=True, seed=11, path=tmp_path / "world.sqlite",
                         log=lambda _m: None)
    path = result.path
    players = _check_rosters(path)
    assert len(players) == result.meta["players"] == result.meta["generated_players"]
    assert {p["source"] for p in players} == {"generated"}
    keys = [p["key"] for p in players]
    assert len(set(keys)) == len(keys) and all(k.startswith("gen-") for k in keys)
    names = load_names()
    assert all(p["first_name"] in names.first for p in players)
    assert all(p["home_town"] in load_places().towns[p["home_state"]] for p in players)

    teams = {r["key"]: r for r in _rows(path, "SELECT * FROM team")}
    assert teams["alpha-state"]["prestige"] == 90 and teams["alpha-state"]["ea_team_id"] == 101
    assert teams["alpha-state"]["fcs_rating"] is None
    gen = load_generation()
    assert teams["delta"]["fcs_rating"] == 60 and teams["delta"]["level"] == "FCS"
    assert teams["delta"]["prestige"] == round(gen.fcs_prestige.intercept
                                               + 60 * gen.fcs_prestige.per_rating)
    assert len(_rows(path, "SELECT * FROM membership WHERE season = 2026")) == 5
    assert [r["year"] for r in _rows(path, "SELECT * FROM season")] == [SEASON]
    (meta,) = _rows(path, "SELECT value FROM game_meta WHERE key = 'world'")
    world = json.loads(meta["value"])
    assert (world["source"], world["iteration"], world["seed"], world["teams"]) == \
        ("generated", None, 11, 5)
    assert world["built_at"]

    verdicts = _verdicts(result)
    assert verdicts["138 FBS teams in the right conferences"] is False  # a three-team league
    assert verdicts["0 unmapped EA team labels"] is None  # no EA data to map
    assert verdicts["world file at most 30 MB"] is True
    assert [v for name, v in verdicts.items() if name.startswith("every roster")] == [True]
    assert result.report == data_dir() / "reports" / "world-generated.md"
    assert "| Alpha State |" in result.report.read_text()
    # the stronger program has the stronger roster
    assert result.ratings["alpha-state"].overall > result.ratings["gamma-u"].overall


def test_the_same_seed_builds_the_same_world(config: Path, tmp_path: Path) -> None:
    def build(seed: int, name: str) -> Path:
        return build_world(generated=True, seed=seed, path=tmp_path / name,
                           log=lambda _m: None).path

    one, two, other = build(5, "one.sqlite"), build(5, "two.sqlite"), build(6, "six.sqlite")
    assert content_hash(one) == content_hash(two)
    assert content_hash(one) != content_hash(other)


def test_a_built_world_is_kept_unless_forced(config: Path, tmp_path: Path) -> None:
    path = tmp_path / "worlds" / "world.sqlite"
    build_world(generated=True, seed=1, path=path, log=lambda _m: None)
    first = content_hash(path)
    with pytest.raises(BuildError, match="--force"):
        build_world(generated=True, seed=2, path=path, log=lambda _m: None)
    assert content_hash(path) == first
    build_world(generated=True, seed=2, path=path, force=True, log=lambda _m: None)
    assert content_hash(path) != first
    assert sorted(p.name for p in path.parent.iterdir()) == ["world.sqlite"]  # nothing left


def _ea_pages(per_position: int = 5, stray: bool = True) -> list[dict[str, Any]]:
    """Made-up EA pages: ``per_position`` players at every EA position for each of the three
    FBS teams, and (``stray``) two for a team the league doesn't have."""
    items = []
    teams = [(t["ea_id"], t["ea_label"]) for t in FBS]
    for t, (team_id, label) in enumerate(teams):
        for p, (ours, ea) in enumerate(EA_IDS.items()):
            for i in range(per_position):
                ea_id = 1000 * (t + 1) + 10 * p + i
                rng = derive_random(4, "ea-world-test", ea_id)
                quality = 55 + 5 * i - 4 * t
                ratings = [0 if k == "release" else max(1, min(99, quality + randint(rng, -8, 8)))
                           for k in ATTRIBUTE_KEYS]
                items.append(ea_item(ea_id, team=(team_id, label), position=ea, ratings=ratings,
                                     overall=MODEL.overall(ours, ratings),
                                     school_year=("Freshman", "Junior", "Senior")[i % 3],
                                     redshirt=("Eligible", "Previous")[i % 2]))
    if stray:
        for ea_id in (9001, 9002):
            ratings = [0 if k == "release" else 60 for k in ATTRIBUTE_KEYS]
            items.append(ea_item(ea_id, team=(999, "Nowhere U"), ratings=ratings,
                                 overall=MODEL.overall("QB", ratings)))
    return items


def test_an_ea_world(config: Path) -> None:
    write_raw(raw_dir("1-base"), _ea_pages(), teams={**{t["ea_id"]: t["ea_label"] for t in FBS},
                                                     999: "Nowhere U"})
    result = build_world(seed=3, log=lambda _m: None)
    assert result.path == data_dir() / "worlds" / "base-2026.sqlite"
    players = _check_rosters(result.path)
    ea = [p for p in players if p["source"] == "ea"]
    assert len(ea) == 3 * 15 * 5 == result.meta["ea_players"]
    assert all(p["key"] == f"ea-{p['ea_id']}" and p["ea_position"] in EA_IDS.values()
               and p["overall"] == p["ea_overall"] for p in ea)
    by_id = {p["ea_id"]: p for p in ea}
    for ea_id, expected in ((1000, (2026, 2030, 0)),  # a freshman
                            (1001, (2023, 2027, 1)),  # a junior who had a redshirt year
                            (1002, (2023, 2027, 0))):  # a senior: 5-in-5 gives him 2027
        p = by_id[ea_id]
        assert (p["enrolled_season"], p["last_season"], p["redshirted"]) == expected
    walk_ons = [p for p in players if p["source"] == "generated"]
    assert walk_ons and all(p["ea_id"] is None and p["ea_overall"] is None for p in walk_ons)

    checks = {c.name: c for c in result.checks}
    unmapped = checks["0 unmapped EA team labels"]
    assert unmapped.passed is False and "Nowhere U (999, 2 players)" in unmapped.detail
    assert checks["every FBS team has 70+ EA-rated players"].passed is True
    assert checks["our overall within 2 of EA's for 90%+"].passed is True
    assert result.meta["source"] == "ea" and result.meta["iteration"] == "1-base"
    report = result.report.read_text()
    assert result.report.name == "world-ea-1-base.md"
    assert "Our overall against EA's" in report and "served twice" in report


def test_fit_then_build_from_the_command_line(config: Path,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    write_raw(raw_dir("1-base"), _ea_pages(per_position=6, stray=False))
    assert main(["fit-overall"]) == 0
    out = capsys.readouterr().out
    assert "PASS  our overall within 2 of EA's" in out
    fitted = yaml.safe_load((config / "ratings" / "overall.yaml").read_text())
    assert fitted["positions"]["LS"][0]["hand_made"] is True

    assert main(["build-world", "--seed", "9"]) == 1  # a three-team league fails the 138 check
    out = capsys.readouterr().out
    assert "FAIL  138 FBS teams in the right conferences" in out
    assert "PASS  0 unmapped EA team labels" in out
    assert "team ratings, top 25:" in out
    assert main(["build-world", "--generated"]) == 1
    assert "exists: pass --force" in capsys.readouterr().out
    assert main(["build-world", "--generated", "--force"]) == 1
    assert "world: generated (no EA data)" in capsys.readouterr().out


def test_the_real_world_config_loads() -> None:
    if not (REAL_CONFIG / "world" / "teams_fbs.yaml").exists():
        pytest.skip("teams_fbs.yaml isn't written yet")
    world = load_world()  # the conftest leaves the config folder alone: the repo's own
    assert len(world.fbs) == 138
    sizes = Counter(t.conference for t in world.fbs)
    assert {c.key: c.teams for c in world.conferences if c.level == "FBS"} == dict(sizes)
    gen = load_generation()
    assert set(gen.roster_shape) <= set(POSITION_KEYS)
    assert sum(gen.roster_shape.values()) + 1 >= sum(world.roster.floor.values())
    assert {t.state for t in world.fbs} <= set(load_places().towns)
