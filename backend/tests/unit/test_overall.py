"""Our overall (ratings/overall.py) and its fit to EA's (ratings/fit.py), on made-up players
rated by known formulas (never EA's data)."""

import itertools
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, randint
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import EaPlayer
from cfbcoach.ratings import fit as F
from cfbcoach.ratings.overall import (
    OverallDef,
    OverallModel,
    StyleDef,
    load_overall,
    overall_path,
    to_overall,
)
from cfbcoach.ratings.profiles import load_profiles, profiles_path

INDEX = {key: i for i, key in enumerate(ATTRIBUTE_KEYS)}
Formula = tuple[float, dict[str, float]]
PASSER: Formula = (-40.0, {"throw_power": 0.3, "throw_accuracy_short": 0.35,
                           "awareness": 0.25, "play_action": 0.1})
RUNNER: Formula = (-75.0, {"speed": 0.45, "carrying": 0.3, "awareness": 0.25,
                           "throw_power": 0.1, "juke_move": 0.25})
SETTINGS = F.FitSettings(max_styles=3, restarts=3, min_style_players=20, min_style_share=0.05,
                         holdout=0.2, standard_errors=1.0, min_weight=0.02, weight_decimals=4,
                         seed=1)


def rate(formula: Formula, ratings: list[int]) -> float:
    intercept, weights = formula
    return intercept + sum(w * ratings[INDEX[k]] for k, w in weights.items())


def made_up(count: int, position: str, *formulas: Formula, start: int = 1) -> list[EaPlayer]:
    """``count`` players with ratings from 30 to 95 (``release`` 0), rated by the best of
    ``formulas``."""
    players = []
    for n in range(start, start + count):
        rng = derive_random(1, "overall-test", position, n)
        ratings = [0 if k == "release" else randint(rng, 30, 95) for k in ATTRIBUTE_KEYS]
        players.append(EaPlayer(
            ea_id=n, first_name="Test", last_name=f"Name{n}", ea_team_id=1, ea_team="Team",
            ea_position=position, position=position, height_in=70 + n % 8,
            weight_lb=200 + n % 40, home_town=None, home_state=None, school_year="Junior",
            redshirt_status="Eligible", jersey=n % 100,
            ea_overall=to_overall(max(rate(f, ratings) for f in formulas)),
            ratings=tuple(ratings)))
    return players


def hand_made(*positions: str) -> dict[str, F.HandMade]:
    return {p: F.HandMade(note="made up for the test", styles=(
        StyleDef(name=f"{p.lower()}-1", intercept=10.0, weights={"awareness": 0.8}),))
        for p in positions}


def settings_for(rated: set[str]) -> F.FitSettings:
    return SETTINGS.model_copy(update={"hand_made": hand_made(*(set(POSITION_KEYS) - rated))})


@pytest.mark.parametrize(("raw", "overall"), [
    (72.5, 73), (72.4999, 72), (-3.0, 0), (0.49, 0), (99.4, 99), (150.0, 99)])
def test_to_overall_rounds_halves_up_and_clamps(raw: float, overall: int) -> None:
    assert to_overall(raw) == overall


def test_nnls() -> None:
    assert F.nnls(np.eye(3), np.array([1.0, -2.0, 3.0])).tolist() == [1.0, 0.0, 3.0]
    rng = np.random.default_rng(3)  # test data only (the fit itself draws through core.rng)
    a = rng.normal(size=(60, 6))
    truth = np.array([0.0, 1.5, 0.0, 0.7, 2.0, 0.0])
    b = a @ truth
    assert np.allclose(F.nnls(a.T @ a, a.T @ b), truth, atol=1e-8)
    assert np.allclose(F.nnls(a.T @ a, a.T @ b, start=np.array([1, 1, 1, 0, 0, 0], bool)),
                       truth, atol=1e-8)
    # with noise, it matches the best of every support's unconstrained fit that stays >= 0
    b = a @ np.array([1.0, -1.0, 0.5, 0.0, -0.3, 0.2]) + rng.normal(scale=0.1, size=60)
    x = F.nnls(a.T @ a, a.T @ b)
    assert (x >= 0).all()
    best = np.inf
    for size in range(7):
        for cols in itertools.combinations(range(6), size):
            trial = np.zeros(6)
            if cols:
                trial[list(cols)] = np.linalg.lstsq(a[:, cols], b, rcond=None)[0]
            if (trial >= 0).all():
                best = min(best, float(np.sum((a @ trial - b) ** 2)))
    assert float(np.sum((a @ x - b) ** 2)) == pytest.approx(best, rel=1e-9)


def _definition(styles: dict[str, tuple[StyleDef, ...]]) -> OverallDef:
    one = (StyleDef(name="x", intercept=0.0, weights={"awareness": 1.0}),)
    return OverallDef(positions={p: styles.get(p) or tuple(
        s.model_copy(update={"name": f"{p}-{s.name}"}) for s in one) for p in POSITION_KEYS})


def test_a_players_overall_is_his_best_style() -> None:
    model = OverallModel(_definition({"QB": (
        StyleDef(name="qb-1", intercept=PASSER[0], weights=PASSER[1]),
        StyleDef(name="qb-2", intercept=RUNNER[0], weights=RUNNER[1]))}))
    ratings = [50] * len(ATTRIBUTE_KEYS)
    ratings[INDEX["speed"]] = ratings[INDEX["carrying"]] = 99
    passer, runner = rate(PASSER, ratings), rate(RUNNER, ratings)
    assert runner > passer
    assert model.style_raws("QB", ratings) == pytest.approx([passer, runner])
    assert model.raw("QB", ratings) == pytest.approx(runner)
    assert model.best_style("QB", ratings) == 1
    assert model.overall("QB", ratings) == to_overall(runner)
    intercept, weights = model.dense("QB")[1]
    assert intercept == RUNNER[0] and weights[INDEX["juke_move"]] == 0.25
    assert model.overall("WR", ratings) == 50  # the one-style default above: awareness


@pytest.mark.parametrize(("weights", "message"), [
    ({"speed": -0.1, "awareness": 1.0}, "not negative"),
    ({"speedd": 0.5}, "unknown ratings"),
    ({"speed": 0.0}, "at least one weight"),
])
def test_bad_styles_are_refused(weights: dict[str, float], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        StyleDef(name="x", intercept=0.0, weights=weights)


def test_every_position_needs_a_formula() -> None:
    style = (StyleDef(name="a", intercept=0.0, weights={"speed": 1.0}),)
    with pytest.raises(ValidationError, match="positions missing"):
        OverallDef(positions={"QB": style})
    with pytest.raises(ValidationError, match="repeat"):
        OverallDef(positions={p: style for p in POSITION_KEYS})


def test_the_fit_recovers_a_known_formula() -> None:
    players = made_up(300, "QB", PASSER)
    result = F.fit_overall(players, settings_for({"QB"}), "test", log=lambda _m: None)
    (style,) = result.definition.positions["QB"]
    assert set(style.weights) == set(PASSER[1])  # nothing else survives the pruning
    for key, weight in PASSER[1].items():
        assert style.weights[key] == pytest.approx(weight, abs=0.01)
    a = result.agreement["QB"]
    assert a.within1 == 1.0 and a.exact >= 0.95
    assert result.definition.positions["LS"][0].hand_made


def test_the_fit_finds_two_styles() -> None:
    players = made_up(600, "QB", PASSER, RUNNER)
    result = F.fit_overall(players, settings_for({"QB"}), "test", log=lambda _m: None)
    assert len(result.definition.positions["QB"]) == 2
    assert result.agreement["QB"].within1 >= 0.99
    assert result.fits["QB"].tried[2] < result.fits["QB"].tried[1]
    lines = F.summary_lines(result)
    assert lines[-1].startswith("PASS")


def test_a_poor_fit_says_fail() -> None:
    players = made_up(100, "QB", PASSER)
    wrong = OverallModel(_definition({}))  # awareness alone
    fit = F.OverallFit(definition=wrong.definition, fits={},
                       agreement=F.compare(wrong, players))
    assert F.summary_lines(fit)[-1].startswith("FAIL")


def test_positions_without_players_need_hand_made_formulas() -> None:
    players = made_up(60, "QB", PASSER)
    with pytest.raises(ValueError, match="no EA players and no hand-made formula"):
        F.fit_overall(players, SETTINGS, "test", log=lambda _m: None)
    clash = SETTINGS.model_copy(update={"hand_made": hand_made(*POSITION_KEYS)})
    with pytest.raises(ValueError, match="positions EA rates"):
        F.fit_overall(players, clash, "test", log=lambda _m: None)


def test_the_files_read_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    players = made_up(200, "QB", PASSER) + made_up(200, "WR", RUNNER, start=1001)
    settings = settings_for({"QB", "WR"})
    result = F.fit_overall(players, settings, "test", log=lambda _m: None)
    profiles = F.fit_profiles(OverallModel(result.definition), players, "test")
    model_file, profiles_file = F.write_fit(result, profiles, settings, root=tmp_path)
    assert (model_file, profiles_file) == (overall_path(tmp_path), profiles_path(tmp_path))
    monkeypatch.setenv("CFBCOACH_CONFIG_DIR", str(tmp_path))
    model = load_overall()
    assert model.definition == result.definition
    assert all(model.overall(p.position, p.ratings) == OverallModel(result.definition).overall(
        p.position, p.ratings) for p in players)
    assert load_profiles() == profiles
    text = model_file.read_text()
    assert "# Against EA's overall, all 400 players" in text and "hand-made (fit.yaml)" in text
    assert "Name1" not in profiles_file.read_text()  # summary statistics only


def test_profiles() -> None:
    players = made_up(300, "QB", PASSER, RUNNER)
    result = F.fit_overall(players, settings_for({"QB"}), "test", log=lambda _m: None)
    profiles = F.fit_profiles(OverallModel(result.definition), players, "test")
    qb = profiles.positions["QB"]
    assert set(profiles.positions) == {"QB"}
    assert sum(s.share for s in qb.styles.values()) == pytest.approx(1.0)
    assert set(qb.styles) == {s.name for s in result.definition.positions["QB"]}
    assert qb.players == 300 and qb.overall.p10 <= qb.overall.p50 <= qb.overall.p90
    assert qb.height.mean == pytest.approx(np.mean([p.height_in for p in players]), abs=0.01)
    for style in qb.styles.values():
        assert style.ratings["release"] == (0.0, 0.0, 0.0)
        assert style.ratings["awareness"][1] > 0  # it raises the overall in every style


def test_the_shipped_model_loads() -> None:
    path = overall_path(config_dir())
    if not path.exists():
        pytest.skip("data/config/ratings/overall.yaml isn't fitted yet")
    model = load_overall()
    settings = F.load_fit_settings()
    for position in POSITION_KEYS:
        for style in model.styles(position):
            assert style.hand_made == (position in settings.hand_made)
            if not style.hand_made:
                assert min(style.weights.values()) >= settings.min_weight
    assert load_profiles().positions.keys() == set(POSITION_KEYS) - set(settings.hand_made)
