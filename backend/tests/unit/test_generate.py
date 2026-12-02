"""Generated players (world/generate.py): they get exactly the overall asked for, from EA-style
templates or from position profiles; names, hometowns and numbers come from the config files;
potentials and development traits follow generation.yaml; and everything is repeatable."""

from collections import Counter
from pathlib import Path
from statistics import mean

import pytest
import yaml

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import STATE_CODES, EaPlayer
from cfbcoach.ratings.fit import fit_profiles
from cfbcoach.ratings.overall import OverallDef, OverallModel, StyleDef
from cfbcoach.world.generate import (
    DEV_TRAITS,
    GenerationDef,
    PlayerMaker,
    Profiles,
    RatingSource,
    Templates,
    class_and_redshirt,
    load_generation,
    load_names,
    load_places,
    potential_and_trait,
    shift_to,
)

INDEX = {key: i for i, key in enumerate(ATTRIBUTE_KEYS)}
# A made-up model: every position rated on three things (quarterbacks in two styles).
KEYS = {"QB": ("throw_power", "throw_accuracy_short", "awareness"),
        "K": ("kick_power", "kick_accuracy", "awareness"),
        "P": ("kick_power", "kick_accuracy", "awareness"),
        "LS": ("awareness", "pass_block", "strength")}


def _style(name: str, keys: tuple[str, ...], intercept: float = -20.0) -> StyleDef:
    return StyleDef(name=name, intercept=intercept, weights={k: 0.42 for k in keys})


MODEL = OverallModel(OverallDef(positions={
    p: (_style(f"{p.lower()}-1", KEYS.get(p, ("speed", "strength", "awareness"))),)
    + ((_style("qb-2", ("speed", "carrying", "awareness"), -24.0),) if p == "QB" else ())
    for p in POSITION_KEYS}))


def _players() -> list[EaPlayer]:
    """Made-up EA players: 40 at each position EA rates, overalls spread by quality."""
    players = []
    for n, position in enumerate(p for p in POSITION_KEYS if p != "LS"):
        for i in range(40):
            rng = derive_random(2, "generate-test", position, i)
            quality = 35 + i * 1.5
            ratings = tuple(0 if k == "release" else
                            max(1, min(99, round(quality + 12 * (rng.random() - 0.5))))
                            for k in ATTRIBUTE_KEYS)
            ea_id = n * 100 + i
            players.append(EaPlayer(
                ea_id=ea_id, first_name="Ea", last_name=f"Player{ea_id}", ea_team_id=1,
                ea_team="Team", ea_position=position, position=position, height_in=72 + i % 6,
                weight_lb=200 + 3 * i, home_town=None, home_state=None, school_year="Junior",
                redshirt_status="Eligible", jersey=i, ea_overall=MODEL.overall(position, ratings),
                ratings=ratings))
    return players


PLAYERS = _players()


def _sources() -> dict[str, RatingSource]:
    gen = load_generation()
    return {"templates": Templates(PLAYERS, MODEL, gen),
            "profiles": Profiles(fit_profiles(MODEL, PLAYERS, "test"), MODEL)}


def _maker(source: str, seed: int = 7) -> PlayerMaker:
    return PlayerMaker(MODEL, _sources()[source], load_generation(), load_names(),
                       load_places(), seed)


def test_the_config_files_load() -> None:
    gen, names, places = load_generation(), load_names(), load_places()
    assert set(gen.jerseys) == set(POSITION_KEYS)
    assert len(names.first) >= 200 and len(names.last) >= 200
    assert set(places.towns) == STATE_CODES and len(STATE_CODES) == 51


def test_bad_generation_settings_are_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load((config_dir() / "world" / "generation.yaml").read_text())
    raw["jerseys"].pop("LS")
    raw["class_offset"].pop(5)
    path = tmp_path / "generation.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(DefinitionError, match="jerseys must list every position") as refused:
        load_yaml(path, GenerationDef)
    assert "class_offset must list years 1-5" in str(refused.value)


@pytest.mark.parametrize("target", range(40, 97, 4))
def test_shift_to_hits_the_target(target: int) -> None:
    base = [0.0 if k == "release" else 60.0 for k in ATTRIBUTE_KEYS]  # ties: all step at once
    ratings = shift_to(MODEL, "QB", base, target)
    assert MODEL.overall("QB", ratings) == target
    assert ratings[INDEX["release"]] == 0  # a rating EA gives no one stays 0
    assert all(0 <= r <= 99 for r in ratings)


def test_shift_to_gets_as_close_as_it_can() -> None:
    weak = OverallModel(OverallDef(positions={
        p: (StyleDef(name=f"{p}-1", intercept=-60.0, weights={"speed": 1.0}),)
        for p in POSITION_KEYS}))
    ratings = shift_to(weak, "QB", [50.0] * len(ATTRIBUTE_KEYS), 60)
    assert weak.overall("QB", ratings) == 39  # 99 speed is the most there is


@pytest.mark.parametrize("source", ["templates", "profiles"])
def test_made_players_have_the_overall_asked_for(source: str) -> None:
    maker = _maker(source)
    for position in POSITION_KEYS:
        for target in (45, 60, 75, 88):
            made = maker.make(f"gen-test-{position.lower()}-{target}", position, target, "OH",
                              0.5, set(), set())
            assert made.overall == target == MODEL.overall(position, made.ratings)
            assert made.position == position
            low, high = load_generation().physique_bounds.height
            assert low <= made.height_in <= high


@pytest.mark.parametrize("source", ["templates", "profiles"])
def test_made_players_are_repeatable(source: str) -> None:
    one = _maker(source).make("gen-a-qb-1", "QB", 70, "TX", 0.4, set(), set())
    assert _maker(source).make("gen-a-qb-1", "QB", 70, "TX", 0.4, set(), set()) == one
    other = _maker(source).make("gen-a-qb-2", "QB", 70, "TX", 0.4, set(), set())
    assert other.ratings != one.ratings
    assert _maker(source, seed=8).make("gen-a-qb-1", "QB", 70, "TX", 0.4, set(),
                                       set()).ratings != one.ratings


def test_names_hometowns_and_numbers() -> None:
    maker = _maker("templates")
    names, places, gen = load_names(), load_places(), load_generation()
    taken_names: set[tuple[str, str]] = set()
    taken_numbers: set[int] = set()
    made = [maker.make(f"gen-t-qb-{n}", "QB", 60, "GA", 0.5, taken_names, taken_numbers)
            for n in range(1, 31)]
    assert len({(m.first_name, m.last_name) for m in made}) == 30  # never two the same
    for m in made:
        assert m.first_name in names.first
        assert m.last_name.split(" ")[0] in names.last
        assert m.home_town in places.towns[m.home_state]
    numbers = [m.jersey for m in made]
    assert len(set(numbers)) == 30  # free numbers first...
    assert set(numbers[:19]) == set(range(1, 20))  # ...a quarterback's while there are some
    states = Counter(m.home_state for m in made)
    assert states["GA"] >= 8 and set(states) <= set(gen.hotbeds) | {"GA"}
    at_home = [maker.make(f"gen-h-k-{n}", "K", 60, "WY", 1.0, set(), set()) for n in range(10)]
    assert {m.home_state for m in at_home} == {"WY"}


def test_long_snappers_are_shaped_like_tight_ends() -> None:
    gen = load_generation()
    made = [_maker("templates").make(f"gen-l-ls-{n}", "LS", 58, "OH", 0.5, set(), set())
            for n in range(20)]
    assert all(m.overall == 58 for m in made)
    assert abs(mean(m.height_in for m in made) - gen.long_snappers.height.mean) < 1.5
    assert all(40 <= m.jersey <= 69 for m in made)


def test_potential_and_development_traits() -> None:
    gen = load_generation()
    rooms: dict[int, list[int]] = {year: [] for year in range(1, 6)}
    traits: Counter[str] = Counter()
    draws = 20_000
    for n in range(draws):
        year = 1 + n % 5
        potential, trait = potential_and_trait(5, f"p-{n}", 70, year, gen)
        assert 70 <= potential <= 99
        rooms[year].append(potential - 70)
        traits[trait] += 1
    means = [mean(rooms[year]) for year in range(1, 6)]
    assert means == sorted(means, reverse=True)  # younger players have more room
    for trait in DEV_TRAITS:
        assert traits[trait] / draws == pytest.approx(gen.dev_traits.shares[trait], abs=0.015)
    assert potential_and_trait(5, "p-1", 70, 1, gen) == potential_and_trait(5, "p-1", 70, 1, gen)
    assert potential_and_trait(5, "p-1", 99, 1, gen)[0] == 99


def test_class_years_and_redshirts() -> None:
    weights = {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0}
    seen: Counter[tuple[int, bool]] = Counter()
    for n in range(2000):
        seen[class_and_redshirt(derive_random(3, "class", n), weights, 0.45)] += 1
    assert seen[(1, True)] == 0 and seen[(5, False)] == 0
    assert seen[(5, True)] > 300 and seen[(3, True)] > 100 and seen[(3, False)] > 100
