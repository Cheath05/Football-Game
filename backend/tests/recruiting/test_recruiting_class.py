"""The high-school class: its size and star counts, where prospects come from, how the hidden
ratings line up with the public ones, determinism, and the real class from CollegeFootballData."""

import json
import statistics
from collections import Counter
from pathlib import Path

import pytest

from cfbcoach.defs.recruiting import FACTORS, load_recruiting
from cfbcoach.recruiting.cfbd import cached_class, parse
from cfbcoach.recruiting.prospects import RealProspect, build_class, composite, stars_for

SEED = 4242


@pytest.fixture(scope="module")
def made() -> list[dict[str, object]]:
    return build_class(SEED, 2027)


def test_size_and_stars(made: list[dict[str, object]]) -> None:
    p = load_recruiting().rules.prospects
    stars = Counter(r["stars"] for r in made)
    assert len(made) == p.size == 3000
    assert (stars[5], stars[4], stars[3], stars[2]) == (35, 350, 1400, 900)
    assert stars[0] == 3000 - 35 - 350 - 1400 - 900
    assert [r["national_rank"] for r in made] == list(range(1, 3001))
    # The composite follows 247's star lines.
    for r in made:
        rating = r["rating"]
        if r["stars"] == 5:
            assert isinstance(rating, float) and rating >= 0.9834
        elif r["stars"] == 4:
            assert isinstance(rating, float) and 0.89 <= rating < 0.9834
        elif r["stars"] == 0:
            assert rating is None


def test_where_they_come_from(made: list[dict[str, object]]) -> None:
    states = Counter(str(r["home_state"]) for r in made)
    assert {s for s, _ in states.most_common(4)} == {"TX", "FL", "GA", "CA"}
    assert states.most_common(1)[0][0] == "TX"
    blue = Counter(str(r["home_state"]) for r in made if int(str(r["stars"])) >= 4)
    big_four = sum(blue[s] for s in ("TX", "FL", "GA", "CA"))
    assert big_four / sum(blue.values()) > 0.3
    positions = Counter(str(r["position"]) for r in made)
    assert positions["WR"] > positions["QB"] > positions["K"] > positions["LS"] > 0


def test_ratings_follow_stars_with_misses(made: list[dict[str, object]]) -> None:
    def mean(stars: int, field: str) -> float:
        return statistics.fmean(float(str(r[field])) for r in made if r["stars"] == stars)

    overall = [mean(s, "overall") for s in (5, 4, 3, 2, 0)]
    potential = [mean(s, "potential") for s in (5, 4, 3, 2, 0)]
    assert overall == sorted(overall, reverse=True)
    assert potential == sorted(potential, reverse=True)
    assert 70 <= overall[0] <= 80 and 50 <= overall[-1] <= 60
    # The services aren't always right: some three-stars are better than some five-stars.
    best_three = max(int(str(r["overall"])) for r in made if r["stars"] == 3)
    worst_five = min(int(str(r["overall"])) for r in made if r["stars"] == 5)
    assert best_three > worst_five
    for r in made[:50]:
        assert int(str(r["potential"])) >= int(str(r["overall"]))
        assert len(json.loads(str(r["ratings"]))) == 53
        matters = json.loads(str(r["matters"]))
        assert 3 <= len(matters) <= 4 and set(matters) <= set(FACTORS)


def test_the_same_seed_makes_the_same_class(made: list[dict[str, object]]) -> None:
    again = build_class(SEED, 2027)
    assert again == made
    other = build_class(SEED + 1, 2027)
    assert [r["key"] for r in other[:20]] != [r["key"] for r in made[:20]]


def test_stars_and_composite_by_rank() -> None:
    p = load_recruiting().rules.prospects
    assert [stars_for(p, n) for n in (1, 35, 36, 385, 386, 1785, 1786, 2685, 2686)] == \
        [5, 5, 4, 4, 3, 3, 2, 2, 0]
    assert composite(p, 1) == 1.0 and composite(p, 35) == 0.9834 and composite(p, 2686) is None


def test_the_real_class_comes_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = [
        {"recruitType": "HighSchool", "ranking": 2, "name": "Second Best", "position": "WR",
         "stars": 5, "rating": 0.995, "city": "Miami", "stateProvince": "FL", "height": 73,
         "weight": 185},
        {"recruitType": "HighSchool", "ranking": 1, "name": "Top Guy", "position": "DL",
         "stars": 5, "rating": 0.9999, "city": "Houston", "stateProvince": "TX", "height": 76,
         "weight": 290},
        {"recruitType": "JUCO", "ranking": 3, "name": "Not Here", "position": "QB", "stars": 4},
        {"recruitType": "HighSchool", "ranking": 4, "name": "Ath Lete", "position": "ATH",
         "stars": 4, "rating": 0.95, "city": "Atlanta", "stateProvince": "GA", "height": 72,
         "weight": 180},
    ]
    real = parse(data)
    assert [(r.first_name, r.position) for r in real] == [("Top", "DT"), ("Second", "WR"),
                                                          ("Ath", "CB")]
    monkeypatch.setenv("CFBCOACH_DATA_DIR", str(tmp_path))
    assert cached_class(2027) == []
    folder = tmp_path / "raw" / "cfbd"
    folder.mkdir(parents=True)
    (folder / "recruits-2027.json").write_text(json.dumps(data))
    assert cached_class(2027) == real
    rows = build_class(SEED, 2027, real)
    assert [(r["first_name"], r["source"], r["stars"]) for r in rows[:3]] == [
        ("Top", "cfbd", 5), ("Second", "cfbd", 5), ("Ath", "cfbd", 4)]
    assert rows[0]["home_state"] == "TX" and rows[0]["home_town"] == "Houston"
    assert len(rows) == 3000 and rows[3]["source"] == "generated"


def test_real_prospect_is_a_value() -> None:
    a = RealProspect("A", "B", "QB", 3, 0.85, None, None, None, None)
    assert a == RealProspect("A", "B", "QB", 3, 0.85, None, None, None, None)
