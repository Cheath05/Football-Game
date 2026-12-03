"""The postseason's definition files: they load with the researched facts, their date rules give
the published dates, schedules repeat past the last one announced, and mistakes are refused with
the folder named."""

import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.loader import DefinitionError
from cfbcoach.defs.postseason import DateRule, load_postseason


def test_the_files_load_with_both_playoff_formats_and_the_2026_lineup() -> None:
    defs = load_postseason()
    assert [(f.key, f.first_season, f.teams, f.byes) for f in defs.cfp.formats] == [
        ("twelve-team", 2026, 12, 4), ("twenty-four-team", 2027, 24, 8)]
    assert defs.cfp.format_for(2026).bids.notre_dame_top == 12
    assert defs.cfp.format_for(2031).bids.notre_dame_top == 0
    assert {b.key for b in defs.bowls.cfp_bowls} == {"cotton", "fiesta", "orange", "peach",
                                                      "rose", "sugar"}
    lineup = defs.bowls.lineup_for(2030)
    assert lineup.first_season == 2026 and len(lineup.bowls) == 36  # 72 places beside the CFP's
    assert lineup.date_of(lineup.bowls[0], 2028) == date(2029, 1, 2)
    assert len(defs.fcs.format_for(2026).automatic_bids) == 11
    assert len(defs.title_games.held(2026)) == 10


def test_the_date_rules_give_the_published_dates() -> None:
    defs = load_postseason()
    assert defs.cfp.format_for(2026).selection.date(2026) == date(2026, 12, 6)
    assert defs.cfp.format_for(2027).selection.date(2027) == date(2027, 11, 28)  # reported
    fcs = defs.fcs.format_for(2026)
    assert fcs.selection.date(2026) == date(2026, 11, 22)
    assert fcs.final.when.date(2026) == date(2027, 1, 11)
    assert defs.fcs.celebration_bowl.when.date(2026) == date(2026, 12, 12)
    assert defs.title_games.weekend.date(2026) == date(2026, 12, 5)
    thanksgiving = DateRule(month=11, weekday="thursday", nth=4, days=(2, 9))
    assert thanksgiving.dates(2027, 3) == (date(2027, 11, 27), date(2027, 12, 4),
                                           date(2027, 11, 27))


def test_each_season_has_its_bowls_and_a_final_date() -> None:
    cfp = load_postseason().cfp
    first = cfp.schedule_for(2026)
    assert [(s.bowl, s.date) for s in first.bowls["semifinals"]] == [
        ("orange", date(2027, 1, 14)), ("sugar", date(2027, 1, 15))]
    assert (first.final.date, first.final.city) == (date(2027, 1, 25), "Las Vegas")
    assert cfp.schedule_for(2027).final.city == "New Orleans"
    unannounced = cfp.schedule_for(2028)
    assert unannounced.final.date == date(2029, 1, 22) and unannounced.final.stadium is None
    # Past 2031 the rotation repeats from six seasons before.
    repeat = cfp.schedule_for(2032)
    assert [(s.bowl, s.date) for s in repeat.bowls["quarterfinals"]] == [
        (s.bowl, s.date.replace(year=s.date.year + 6))
        for s in first.bowls["quarterfinals"]]
    assert repeat.final.date == date(2033, 1, 25)
    with pytest.raises(ValueError, match="before 2026"):
        cfp.schedule_for(2025)


def config_copy(tmp_path: Path) -> Path:
    root = tmp_path / "config"
    for folder in ("world", "postseason"):
        shutil.copytree(config_dir() / folder, root / folder)
    return root


def lines(raw: dict[str, Any]) -> None:
    raw["formats"][0]["lines"][0]["first_round"] = [8, 8]


def short_schedule(raw: dict[str, Any]) -> None:
    raw["schedules"][0]["bowls"]["quarterfinals"].pop()


def unknown_bowl(raw: dict[str, Any]) -> None:
    raw["schedules"][1]["bowls"]["semifinals"][0]["bowl"] = "bluebonnet"


def fcs_tie_in(raw: dict[str, Any]) -> None:
    raw["lineups"][0]["bowls"][0]["sides"][0] = ["big-sky"]


def unknown_team(raw: dict[str, Any]) -> None:
    raw["lineups"][0]["groups"]["pac-12-legacy"]["teams"].append("pacific")


def no_tier(raw: dict[str, Any]) -> None:
    raw["lineups"][0]["bowls"][-1]["tier"] = 9


def no_venue(raw: dict[str, Any]) -> None:
    raw["conferences"][0].pop("stadium")


def fbs_bid(raw: dict[str, Any]) -> None:
    raw["formats"][0]["automatic_bids"][0] = "sec"


@pytest.mark.parametrize(("name", "change", "message"), [
    ("cfp.yaml", lines, "once each"),
    ("cfp.yaml", short_schedule, "needs 4 bowls"),
    ("cfp.yaml", unknown_bowl, "bluebonnet"),
    ("bowls.yaml", fcs_tie_in, "unknown tie-ins"),
    ("bowls.yaml", unknown_team, "pacific"),
    ("bowls.yaml", no_tier, "tier"),
    ("title_games.yaml", no_venue, "needs its venue"),
    ("fcs_playoff.yaml", fbs_bid, "unknown FCS conferences"),
])
def test_mistakes_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str,
                              change: Callable[[dict[str, Any]], None], message: str) -> None:
    root = config_copy(tmp_path)
    path = root / "postseason" / name
    raw = yaml.safe_load(path.read_text())
    change(raw)
    path.write_text(yaml.safe_dump(raw))
    monkeypatch.setenv("CFBCOACH_CONFIG_DIR", str(root))
    with pytest.raises(DefinitionError, match=message) as refused:
        load_postseason()
    assert str(root / "postseason") in str(refused.value)  # the error names the folder
