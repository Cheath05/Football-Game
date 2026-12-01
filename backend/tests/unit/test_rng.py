"""Random streams: keyed by content, reproducible, and drawn only through random()."""

import math
import random
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cfbcoach.core import rng

GAME = ("game", "2026-W05-michigan@ohio-state")


class Strict(random.Random):
    """Counts the random() calls, and fails the test on any other way of drawing: Python
    promises random()'s sequence across versions, and nothing else."""

    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        self.draws = 0

    def random(self) -> float:
        self.draws += 1
        return super().random()

    def __getattribute__(self, name: str) -> Any:
        if not name.startswith("_") and name not in ("random", "seed", "draws"):
            raise AssertionError(f"drew with {name}(), which Python may change")
        return super().__getattribute__(name)


class Fixed(random.Random):
    """random() always gives ``value``: the ends of its range, [0, 1)."""

    def __init__(self, value: float) -> None:
        super().__init__(0)
        self.value = value

    def random(self) -> float:
        return self.value


def test_the_same_seed_and_parts_give_the_same_stream() -> None:
    a, b = rng.derive_random(2026, *GAME), rng.derive_random(2026, *GAME)
    assert [a.random() for _ in range(20)] == [b.random() for _ in range(20)]


def test_other_parts_or_another_seed_give_another_stream() -> None:
    first = rng.derive_random(2026, *GAME).random()
    others = [rng.derive_random(2026, "game", "2026-W06-michigan@ohio-state"),
              rng.derive_random(2026, "game", "2026-W05-ohio-state@michigan"),
              rng.derive_random(2026, "injury", "2026-W05-michigan@ohio-state"),
              rng.derive_random(2026, *reversed(GAME)),
              rng.derive_random(2027, *GAME)]
    assert all(other.random() != first for other in others)


def test_golden_values() -> None:
    """One stream's first values. They change only if the recipe here does: random() keeps its
    sequence across Python versions, and the helpers use nothing else."""
    assert rng.derive_seed(2026, *GAME) == 7990602617950978728
    stream = rng.derive_random(2026, *GAME)
    assert [stream.random() for _ in range(3)] == [
        0.9648232191381494, 0.4900796412530699, 0.10558134652213491]
    stream = rng.derive_random(2026, *GAME)
    assert rng.uniform(stream, 10, 20) == 19.648232191381496
    # normal() goes through the platform's log and cos, which may differ in the last bit
    assert rng.normal(stream, 100, 15) == pytest.approx(113.71678845598075, rel=1e-12)
    assert rng.chance(stream, 0.5) is True
    assert rng.randint(stream, 1, 6) == 3
    assert rng.pick_weighted(stream, ["run", "pass", "punt"], [0.5, 0.4, 0.1]) == "run"


@pytest.mark.parametrize(("draw", "values"), [
    (lambda r: rng.uniform(r, -3.0, 3.0), 1),
    (lambda r: rng.normal(r, 50.0, 10.0), 2),
    (lambda r: rng.chance(r, 0.0), 1),  # draws even when the answer is certain
    (lambda r: rng.chance(r, 1.0), 1),
    (lambda r: rng.randint(r, 1, 6), 1),
    (lambda r: rng.pick_weighted(r, "abc", [1.0, 0.0, 2.0]), 1),
])
def test_helpers_draw_only_through_random_and_a_fixed_number_of_times(
        draw: Callable[[random.Random], object], values: int) -> None:
    stream = Strict(7)
    for _ in range(100):
        draw(stream)
    assert stream.draws == 100 * values


def test_the_strict_generator_catches_other_draws() -> None:
    with pytest.raises(AssertionError, match="gauss"):
        Strict(7).gauss(0.0, 1.0)


def test_the_ends_of_randoms_range_stay_inside() -> None:
    low, high = Fixed(0.0), Fixed(1.0 - 2.0**-53)
    assert rng.randint(low, 1, 6) == 1 and rng.randint(high, 1, 6) == 6
    assert rng.uniform(low, 2.0, 4.0) == 2.0 and rng.uniform(high, 2.0, 4.0) <= 4.0
    assert rng.normal(low, 5.0, 2.0) == 5.0  # log(1) = 0
    assert math.isfinite(rng.normal(high, 5.0, 2.0))
    # Items weighted 0 are skipped at either end
    assert rng.pick_weighted(low, "abc", [0.0, 1.0, 1.0]) == "b"
    assert rng.pick_weighted(high, "abc", [1.0, 1.0, 0.0]) == "b"
    # Rounding can reach the end of the range: with tiny weights, or over 2**53 values apart
    assert rng.pick_weighted(high, "ab", [5e-324, 0.0]) == "a"
    assert rng.randint(high, 0, 2**60 + 254) <= 2**60 + 254


@given(st.integers(0, 2**64), st.integers(-1000, 1000), st.integers(0, 1000))
def test_randint_stays_in_range(seed: int, low: int, width: int) -> None:
    assert low <= rng.randint(random.Random(seed), low, low + width) <= low + width


@given(st.integers(0, 2**64),
       st.lists(st.floats(0.0, 100.0), min_size=1, max_size=8).filter(lambda w: sum(w) > 0))
def test_pick_weighted_never_picks_a_zero_weight(seed: int, weights: list[float]) -> None:
    picked = rng.pick_weighted(random.Random(seed), range(len(weights)), weights)
    assert weights[picked] > 0


@pytest.mark.parametrize(("items", "weights"), [
    ("ab", [1.0]),  # lengths differ
    ("ab", [1.0, -1.0]),
    ("ab", [1.0, math.nan]),
    ("ab", [1.0, math.inf]),
    ("ab", [0.0, 0.0]),
    ("ab", [1e308, 1e308]),  # the total overflows
    ("", []),
])
def test_pick_weighted_refuses_bad_weights(items: str, weights: list[float]) -> None:
    with pytest.raises(ValueError):
        rng.pick_weighted(random.Random(1), items, weights)


def test_randint_refuses_an_empty_range() -> None:
    with pytest.raises(ValueError):
        rng.randint(random.Random(1), 6, 1)
