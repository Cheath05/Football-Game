"""The season definition files load, agree with the world, and refuse rules a conference
can't meet."""

from typing import Any

import pytest

from cfbcoach.defs.loader import load_world
from cfbcoach.defs.season import (
    ConferenceRulesDef,
    RivalriesDef,
    SeasonConfig,
    check_against_world,
    load_season_config,
)


def test_the_season_files_load_and_agree_with_the_world() -> None:
    config = load_season_config()
    assert check_against_world(config, load_world()) == []
    assert config.rankings.polls["ap"].voters == 69
    assert config.rankings.polls["coaches"].voters == 72
    assert len(config.rivalries) >= 40


def test_conference_rules_change_by_era() -> None:
    sched = load_season_config().scheduling
    r2026, r2027, r2028 = (sched.conference_rules(s) for s in (2026, 2027, 2028))
    assert r2026["sec"].games == 9 and r2026["sec"].title_game
    assert len(r2026["sec"].protected) == 24 and len(r2026["big-ten"].protected) == 12
    assert len(r2026["acc"].protected) == 16
    assert r2026["acc"].fewer is not None and len(r2026["acc"].fewer.teams) == 5
    # The 24-team playoff: no Power Four title games; the Group of Six keep theirs.
    assert not any(r2027[c].title_game for c in ("sec", "big-ten", "big-12", "acc"))
    assert all(r2027[c].title_game for c in ("american", "mac", "sun-belt", "pac-12"))
    assert r2027["acc"].fewer is not None and r2027["acc"].fewer.count == 1
    assert r2027["acc"].protected == r2026["acc"].protected
    assert r2027["mac"].games == 8 and r2028["mac"].games == 9
    assert r2026["pac-12"].games == 7 and r2026["pac-12"].flex_week
    with pytest.raises(ValueError):
        sched.conference_rules(2025)


def test_every_protected_pair_is_a_pair_of_members() -> None:
    world = load_world()
    conference = {t.key: t.conference for t in (*world.fbs, *world.fcs)}
    for key, rule in load_season_config().scheduling.conference_rules(2026).items():
        for a, b in rule.protected:
            assert conference[a] == conference[b] == key


def _with_rule(conf: str, **changes: Any) -> SeasonConfig:
    config = load_season_config()
    era = config.scheduling.eras[0]
    rule = era.conferences[conf].model_copy(update=changes)
    eras = (era.model_copy(update={"conferences": {**era.conferences, conf: rule}}),
            *config.scheduling.eras[1:])
    return config.model_copy(update={
        "scheduling": config.scheduling.model_copy(update={"eras": eras})})


@pytest.mark.parametrize(("conf", "changes", "message"), [
    ("pac-12", {"games": 8}, "only 7 opponents"),
    ("sec", {"protected": (("alabama", "ohio-state"),)}, "not members"),
    ("mac", {"games": 7}, "odd total"),
    ("sun-belt", {"divisions": {"east": ("troy",), "west": ("louisiana",)}}, "every member"),
])
def test_rules_a_conference_cant_meet_are_refused(conf: str, changes: dict[str, Any],
                                                   message: str) -> None:
    problems = check_against_world(_with_rule(conf, **changes), load_world())
    assert any(message in p for p in problems), problems


def test_unknown_rivals_are_refused() -> None:
    config = load_season_config()
    bad = RivalriesDef.model_validate({"rivalries": [
        {"key": "made-up", "name": "Made Up", "teams": ["alabama", "nowhere-tech"]}]})
    problems = check_against_world(config.model_copy(update={"rivalries": bad.rivalries}),
                                   load_world())
    assert any("nowhere-tech" in p for p in problems)


def test_a_rivalry_and_a_protected_pair_must_agree_on_the_host() -> None:
    config = load_season_config()
    flipped = RivalriesDef.model_validate({"rivalries": [
        {"key": "iron-bowl", "name": "Iron Bowl", "teams": ["auburn", "alabama"]}]})
    problems = check_against_world(config.model_copy(update={"rivalries": flipped.rivalries}),
                                   load_world())
    assert any("disagree" in p for p in problems)


def test_rivalry_lists_refuse_repeats() -> None:
    with pytest.raises(ValueError, match="listed twice"):
        RivalriesDef.model_validate({"rivalries": [
            {"key": "a", "name": "A", "teams": ["iowa", "iowa-state"]},
            {"key": "b", "name": "B", "teams": ["iowa-state", "iowa"]}]})


def test_conference_rules_refuse_bad_fewer_games() -> None:
    with pytest.raises(ValueError, match="fewer"):
        ConferenceRulesDef.model_validate({"games": 8, "fewer": {"games": 8, "count": 1}})
    with pytest.raises(ValueError, match="not both"):
        ConferenceRulesDef.model_validate(
            {"games": 9, "fewer": {"games": 8, "count": 1, "teams": ["duke"]}})


def test_rivalries_know_their_seasons() -> None:
    rivalries = {r.key: r for r in load_season_config().rivalries}
    civil = rivalries["oregon-oregon-state"]
    assert [s for s in range(2026, 2033) if civil.played_in(s)] == [2028, 2029, 2031, 2032]
    cocktail = rivalries["florida-georgia"]
    assert cocktail.site_in(2026) == "Mercedes-Benz Stadium, Atlanta"
    assert cocktail.site_in(2030) == "EverBank Stadium, Jacksonville"
