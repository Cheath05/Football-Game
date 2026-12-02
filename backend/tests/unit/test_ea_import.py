"""The EA importer (importers/ea_cfb.py) and the 5-in-5 eligibility it feeds
(world/eligibility.py), on small made-up pages in EA's shape: the tests never use EA's data (the
repo is public, and CI hasn't any). ``ea_item`` and ``write_raw`` are shared with
test_build_world.py."""

import json
from pathlib import Path
from typing import Any

import pytest

from cfbcoach.core.rng import derive_random, randint
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS, ATTRIBUTES
from cfbcoach.importers.ea_cfb import (
    EaDataError,
    load_ea,
    match_teams,
    parse_player,
    state_code,
)
from cfbcoach.world.eligibility import class_year, eligibility


def ea_item(ea_id: int, *, team: tuple[int, str] = (72, "Ohio State"), position: str = "QB",
            overall: int = 70, ratings: list[int] | None = None, home_state: str = "Ohio",
            school_year: str = "Junior", redshirt: str = "Previous", first: str = "Test",
            last: str | None = None, height: int = 74, weight: int = 220) -> dict[str, Any]:
    """One player as EA's ratings pages give it (only the fields the importer reads, plus a
    few it ignores)."""
    values = ratings if ratings is not None else [50] * len(ATTRIBUTES)
    stats: dict[str, Any] = {a.ea: {"value": v, "diff": 0}
                             for a, v in zip(ATTRIBUTES, values, strict=True)}
    stats["overall"] = {"value": overall, "diff": 0}
    stats["runningStyle"] = {"value": 0, "diff": 0}
    return {
        "id": ea_id, "avatarUrl": "https://example.invalid/a.png", "firstName": first,
        "lastName": last or f"Player{ea_id}", "height": height, "weight": weight,
        "overallRating": overall, "homeTown": "Columbus", "homeState": home_state,
        "redShirtStatus": redshirt, "jerseyNum": ea_id % 100, "schoolYear": school_year,
        "stats": stats, "conference": {"id": "Big 10", "label": "Big Ten"},
        "team": {"id": team[0], "label": team[1]},
        "position": {"id": position, "shortLabel": position, "label": position,
                     "positionType": {"id": "offense", "name": "Offense"}},
        "iteration": {"id": "1-base", "label": "Launch Ratings"},
    }


def random_ratings(*parts: object) -> list[int]:
    """53 ratings from 25 to 95 (``release`` 0, as in EA's data), seeded by ``parts``."""
    rng = derive_random(0, "test-ratings", *parts)
    return [0 if key == "release" else randint(rng, 25, 95) for key in ATTRIBUTE_KEYS]


def write_raw(folder: Path, items: list[dict[str, Any]], teams: dict[int, str] | None = None,
              per_page: int = 100, iteration: str = "1-base", manifest: bool = True) -> Path:
    """``items`` saved as fetch-ratings saves EA's pages."""
    folder.mkdir(parents=True, exist_ok=True)
    pages = [items[i:i + per_page] for i in range(0, len(items), per_page)] or [[]]
    for number, chunk in enumerate(pages, start=1):
        (folder / f"page-{number:03d}.json").write_text(json.dumps(
            {"iteration": iteration, "page": number, "total": len(items), "items": chunk}))
    groups = [{"id": "Big 10", "label": "Big Ten",
               "teams": [{"id": tid, "label": label} for tid, label in (teams or {}).items()]}]
    (folder / "filters.json").write_text(json.dumps({"teamGroups": groups}))
    if manifest:
        (folder / "manifest.json").write_text(json.dumps(
            {"iteration": iteration, "total": len(items), "pages": len(pages),
             "players": len(items)}))
    return folder


def test_players_are_read_and_mapped(tmp_path: Path) -> None:
    ratings = random_ratings("qb")
    folder = write_raw(tmp_path / "1-base", [
        ea_item(3, position="QB", ratings=ratings, overall=81, home_state="Florida",
                first="  Jim ", last="Smith Jr."),
        ea_item(1, position="HB", home_state="D.C.", school_year="Freshman",
                redshirt="Eligible"),
        ea_item(2, position="LOLB", team=(10, "Ball State"), home_state="Non-US"),
    ], teams={72: "Ohio State", 10: "Ball State"}, per_page=2)
    data = load_ea(folder=folder)
    assert [p.ea_id for p in data.players] == [1, 2, 3]  # by EA id, from both pages
    qb = data.players[2]
    assert (qb.first_name, qb.last_name, qb.position, qb.ea_position) == \
        ("Jim", "Smith Jr.", "QB", "QB")
    assert qb.ratings == tuple(ratings) and qb.attrs()["release"] == 0
    assert (qb.ea_overall, qb.home_state, qb.ea_team_id, qb.ea_team) == \
        (81, "FL", 72, "Ohio State")
    assert qb.key == "ea-3"
    assert (data.players[0].position, data.players[0].home_state) == ("RB", "DC")
    assert (data.players[1].position, data.players[1].home_state) == ("LB", None)
    assert data.reported == 3 and data.repeats == 0
    assert data.teams == {10: "Ball State", 72: "Ohio State"}
    assert data.other_states == {"Non-US": 1}


def test_unknown_positions_are_all_listed(tmp_path: Path) -> None:
    folder = write_raw(tmp_path / "raw", [ea_item(1, position="XX"), ea_item(2, position="YY"),
                                          ea_item(3)])
    with pytest.raises(EaDataError, match=r"\['XX', 'YY'\]"):
        load_ea(folder=folder)


@pytest.mark.parametrize(("change", "message"), [
    (lambda item: item["stats"].pop("speed"), "no speed rating"),
    (lambda item: item["stats"]["catching"].update(value=100), "catching is 100"),
    (lambda item: item["stats"]["tackle"].update(value=-1), "tackle is -1"),
    (lambda item: item.update(schoolYear="Graduate"), "unknown class"),
    (lambda item: item.update(redShirtStatus="Medical"), "unknown redshirt status"),
    (lambda item: item.update(height=7), "height is 7"),
    (lambda item: item.update(lastName="  "), "blank name"),
    (lambda item: item.update(team=None), "'team'"),
])
def test_bad_records_are_refused(tmp_path: Path, change: Any, message: str) -> None:
    item = ea_item(5)
    change(item)
    with pytest.raises(EaDataError, match=message):
        load_ea(folder=write_raw(tmp_path / "raw", [item, ea_item(6)]))


def test_repeats_across_pages_are_dropped(tmp_path: Path) -> None:
    folder = write_raw(tmp_path / "raw", [ea_item(1), ea_item(2), ea_item(2), ea_item(3)],
                       per_page=2)
    data = load_ea(folder=folder)
    assert [p.ea_id for p in data.players] == [1, 2, 3]
    assert data.repeats == 1


def test_an_id_with_two_different_players_is_refused(tmp_path: Path) -> None:
    folder = write_raw(tmp_path / "raw", [ea_item(1), ea_item(1, team=(10, "Ball State"))])
    with pytest.raises(EaDataError, match="appears twice"):
        load_ea(folder=folder)


def test_an_unfinished_download_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EaDataError, match="fetch-ratings"):
        load_ea(folder=tmp_path / "nothing-here")
    folder = write_raw(tmp_path / "raw", [ea_item(1)], manifest=False)
    with pytest.raises(EaDataError, match="manifest"):
        load_ea(folder=folder)


def test_load_ea_reads_the_data_folder_by_default() -> None:
    from cfbcoach.importers.ea_fetch import raw_dir  # the tests' temporary data folder

    write_raw(raw_dir("1-base"), [ea_item(1)])
    assert [p.ea_id for p in load_ea("1-base").players] == [1]


@pytest.mark.parametrize(("name", "code"), [
    ("Florida", "FL"), ("New  York", "NY"), ("north carolina", "NC"), ("D.C.", "DC"),
    ("District of Columbia", "DC"), ("Washington, D.C.", "DC"), ("Washington", "WA"),
    ("tx", "TX"), ("Non-US", None), ("", None), (None, None), ("Puerto Rico", None),
    ("Ontario", None),
])
def test_state_codes(name: str | None, code: str | None) -> None:
    assert state_code(name) == code


@pytest.mark.parametrize(("school_year", "redshirt", "expected"), [
    # (class year, enrolled, last season, redshirted) in 2026
    ("Freshman", "Eligible", (1, 2026, 2030, False)),
    ("Freshman", "Previous", (2, 2025, 2029, True)),
    ("Sophomore", "Eligible", (2, 2025, 2029, False)),
    ("Sophomore", "Previous", (3, 2024, 2028, True)),
    ("Junior", "Eligible", (3, 2024, 2028, False)),
    ("Junior", "Previous", (4, 2023, 2027, True)),
    ("Senior", "Eligible", (4, 2023, 2027, False)),  # 5-in-5 gives him a fifth season
    ("Senior", "Previous", (5, 2022, 2026, True)),  # his fifth year: this is his last
    ("Senior", "InEligible", (4, 2023, 2027, False)),
    ("Junior", "Current", (3, 2024, 2028, False)),
])
def test_eligibility_from_class_and_redshirt(school_year: str, redshirt: str,
                                             expected: tuple[int, int, int, bool]) -> None:
    player = parse_player(ea_item(1, school_year=school_year, redshirt=redshirt))
    e = player.eligibility(2026)
    assert (e.class_year, e.enrolled_season, e.last_season, e.redshirted) == expected
    assert class_year(2026, e.enrolled_season) == e.class_year


def test_eligibility_rule() -> None:
    assert eligibility(2027, 1, False).last_season == 2031
    for years in (0, 6):
        with pytest.raises(ValueError, match="1-5"):
            eligibility(2026, years, False)


def test_teams_are_matched_to_ours(tmp_path: Path) -> None:
    folder = write_raw(tmp_path / "raw", [ea_item(1), ea_item(2, team=(10, "Ball State")),
                                          ea_item(3, team=(99, "Somewhere Tech"))],
                       teams={72: "Ohio State", 10: "Ball State", 99: "Somewhere Tech"})
    data = load_ea(folder=folder)
    match = match_teams(data, {72: ("ohio-state", "Ohio State"),
                               10: ("ball-state", "Ball St."), 5: ("akron", "Akron")})
    assert match.unmapped == {99: "Somewhere Tech"}
    assert match.missing == {5: "akron"}
    assert match.renamed == {10: ("Ball St.", "Ball State")}
    assert match.players[72] == 1
