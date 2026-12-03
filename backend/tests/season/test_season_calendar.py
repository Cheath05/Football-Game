"""The season calendar: dates worked out by rule match the announced ones, any future season
resolves, and mistakes in calendar.yaml are refused."""

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.defs.season import CalendarDef, load_season_config
from cfbcoach.season.calendar import nth_weekday, season_calendar


def _calendar() -> CalendarDef:
    return load_season_config().calendar


def test_2026_matches_the_announced_dates() -> None:
    cal = season_calendar(_calendar(), 2026)
    assert cal.cfp_teams == 12 and not cal.week0_open
    assert [w.number for w in cal.weeks] == list(range(14))
    assert cal.week(0).saturday == date(2026, 8, 29)  # Week 0
    assert cal.week(1).saturday == date(2026, 9, 5)  # Labor Day weekend
    assert cal.last_week.saturday == date(2026, 11, 28)  # after Thanksgiving
    assert cal.week(cal.fcs_last_week).saturday == date(2026, 11, 21)
    assert cal.preseason_coaches_poll == date(2026, 8, 4)
    assert cal.preseason_ap_poll == date(2026, 8, 17)
    assert cal.first_cfp_ranking == date(2026, 11, 3)
    assert cal.title_games == date(2026, 12, 5)
    assert cal.selection_day == date(2026, 12, 6)
    assert cal.army_navy == date(2026, 12, 12)
    assert cal.week_number(cal.army_navy) == 15
    assert (cal.bowls.start, cal.bowls.end) == (date(2026, 12, 15), date(2027, 1, 2))
    rounds = {r.key: r.days for r in cal.cfp_rounds}
    assert rounds == {
        "first-round": (date(2026, 12, 18), date(2026, 12, 19)),
        "quarterfinals": (date(2026, 12, 30), date(2027, 1, 1)),  # the override
        "semifinals": (date(2027, 1, 14), date(2027, 1, 15)),
        "final": (date(2027, 1, 25),),
    }
    assert (cal.early_signing.start, cal.early_signing.end) == (date(2026, 12, 2),
                                                               date(2026, 12, 4))
    assert (cal.portal.start, cal.portal.end) == (date(2027, 1, 4), date(2027, 1, 13))
    assert (cal.portal.end - cal.portal.start).days + 1 == 10
    assert cal.signing_day == date(2027, 2, 3)
    assert cal.season_start == date(2026, 7, 1) and cal.rollover == date(2027, 7, 1)


def test_2027_is_the_24_team_format() -> None:
    cal = season_calendar(_calendar(), 2027)
    assert cal.cfp_teams == 24 and cal.week0_open
    assert cal.week(0).saturday == date(2027, 8, 28)
    assert cal.last_week.saturday == date(2027, 11, 27)
    assert len(cal.weeks) == 14  # 12 games, two open dates
    assert cal.army_navy == date(2027, 12, 4)
    assert [(r.key, r.games) for r in cal.cfp_rounds] == [
        ("first-round", 8), ("second-round", 8), ("quarterfinals", 4), ("semifinals", 2),
        ("final", 1)]
    assert cal.cfp_round("quarterfinals").days == (date(2027, 12, 31), date(2028, 1, 1))
    assert cal.cfp_round("semifinals").days == (date(2028, 1, 13), date(2028, 1, 14))
    assert cal.cfp_round("final").days == (date(2028, 1, 24),)
    # The first round follows the open week; the regular season is over by then.
    assert cal.cfp_round("first-round").days[0] > cal.army_navy > cal.last_week.saturday


@pytest.mark.parametrize(("season", "first_thursday"), [
    (2027, date(2027, 8, 26)), (2028, date(2028, 8, 24)), (2029, date(2029, 8, 23)),
    (2030, date(2030, 8, 29)),
])
def test_week0_follows_the_new_bylaw(season: int, first_thursday: date) -> None:
    """Bylaw 17.13.4.1's published first playing dates (the Thursday of Week 0)."""
    cal = season_calendar(_calendar(), season)
    assert cal.week(0).saturday - timedelta(days=2) == first_thursday


@pytest.mark.parametrize(("season", "quarterfinals", "semifinals", "final"), [
    (2028, (date(2028, 12, 30), date(2029, 1, 1)), (date(2029, 1, 11), date(2029, 1, 12)),
     date(2029, 1, 22)),
    (2029, (date(2030, 1, 1), date(2030, 1, 2)), (date(2030, 1, 10), date(2030, 1, 11)), None),
    (2030, (date(2030, 12, 31), date(2031, 1, 1)), (date(2031, 1, 9), date(2031, 1, 10)), None),
    (2031, (date(2031, 12, 31), date(2032, 1, 1)), (date(2032, 1, 8), date(2032, 1, 9)), None),
])
def test_announced_playoff_dates(season: int, quarterfinals: tuple[date, date],
                                 semifinals: tuple[date, date], final: date | None) -> None:
    cal = season_calendar(_calendar(), season)
    assert cal.cfp_round("quarterfinals").days == quarterfinals
    assert cal.cfp_round("semifinals").days == semifinals
    if final is not None:
        assert cal.cfp_round("final").days == (final,)


@pytest.mark.parametrize("season", [2026, 2027, 2035, 2049])
def test_any_season_resolves_in_order(season: int) -> None:
    cal = season_calendar(_calendar(), season)
    steps = [cal.season_start, cal.preseason_coaches_poll, cal.preseason_ap_poll,
             cal.weeks[0].saturday, cal.first_cfp_ranking, cal.last_week.saturday,
             cal.selection_day, cal.bowls.start, cal.cfp_round("final").days[0],
             cal.signing_day, cal.spring_practice.start, cal.spring_practice.end, cal.rollover]
    assert steps == sorted(steps)
    assert cal.season_start < cal.camp_opens < cal.weeks[0].saturday
    assert cal.rollover == date(season + 1, 7, 1)
    assert all(w.saturday.weekday() == 5 for w in cal.weeks)
    assert len(cal.weeks) == 14  # Week 0 to the Saturday after Thanksgiving
    assert cal.early_signing.start.weekday() == 2 and cal.signing_day.weekday() == 2
    assert cal.portal.start.weekday() < 5 and cal.portal.start.month == 1
    assert cal.last_week.saturday + timedelta(days=7) == nth_weekday(season, 12, 5, 1)


def test_nth_weekday() -> None:
    assert nth_weekday(2026, 9, 0, 1) == date(2026, 9, 7)  # Labor Day
    assert nth_weekday(2026, 11, 3, 4) == date(2026, 11, 26)  # Thanksgiving
    assert nth_weekday(2026, 10, 5, -1) == date(2026, 10, 31)  # last Saturday
    with pytest.raises(ValueError):
        nth_weekday(2026, 2, 0, 5)


def test_week_number_counts_past_the_regular_season() -> None:
    cal = season_calendar(_calendar(), 2026)
    assert cal.week_number(date(2026, 9, 3)) == 1  # a Thursday belongs to its Saturday
    assert cal.week_number(date(2026, 11, 28)) == 13
    with pytest.raises(ValueError):
        cal.week(14)


# ---------------------------------------------------------------------------- refused files


def _raw() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load((config_dir() / "season" / "calendar.yaml").read_text())
    return raw


def _write(tmp_path: Path, raw: dict[str, Any]) -> Path:
    path = tmp_path / "calendar.yaml"
    path.write_text(yaml.safe_dump(raw))
    return path


def test_the_calendar_file_loads_on_its_own(tmp_path: Path) -> None:
    assert load_yaml(_write(tmp_path, _raw()), CalendarDef).formats[0].first_season == 2026


@pytest.mark.parametrize(("change", "message"), [
    (lambda raw: raw["formats"][0]["dates"].pop("army_navy"), "missing dates"),
    (lambda raw: raw["formats"][0]["dates"].update(week1={"ref": "nowhere"}), "unknown date"),
    (lambda raw: raw["formats"][0]["dates"].update(
        week1={"ref": "first_week"}), "loop"),
    (lambda raw: raw["overrides"].update({2026: {"no_such_date": "2026-12-01"}}), "unknown"),
    (lambda raw: raw["formats"][0]["dates"].update(
        season_start={"month": 2, "day": 30}), "no such day"),
    (lambda raw: raw["formats"][0]["dates"].update(
        season_start={"month": 7, "day": 1, "weekday": "sat", "nth": 1}), "exactly one"),
    (lambda raw: raw["formats"][1].update(first_season=2026), "order"),
    (lambda raw: raw["formats"][0]["cfp_rounds"][0].update(days=["nope"]), "unknown dates"),
])
def test_mistakes_are_refused(tmp_path: Path, change: Any, message: str) -> None:
    raw = _raw()
    change(raw)
    with pytest.raises(DefinitionError, match=message):
        load_yaml(_write(tmp_path, raw), CalendarDef)


def test_a_setting_can_keep_the_12_team_format() -> None:
    cal = season_calendar(_calendar(), 2027, format_season=2026)
    assert cal.cfp_teams == 12 and not cal.week0_open
    assert cal.week(1).saturday == date(2027, 9, 4)  # still Labor Day weekend
    assert cal.title_games == date(2027, 12, 4) and cal.army_navy == date(2027, 12, 11)
    assert cal.cfp_round("final").days == (date(2028, 1, 24),)
