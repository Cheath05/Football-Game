"""The NFL's contract arithmetic (docs/NFL.md, N3): cap hits, dead money by date, trades, the
restructure, the market's curves and the rookie scale. No database."""

import pytest

from cfbcoach.defs.nfl_front import load_front_office
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.contracts import Contract, Terms

DEFS = load_front_office()


def _deal() -> Contract:
    """Four years from 2026: $20M to sign, $10M, $12M, $15M and $18M of salary, two years sure."""
    return Contract(id=1, player_id=7, team_id=3, kind="veteran", signed="2026-03-11", start=2026,
                    base=(10_000_000, 12_000_000, 15_000_000, 18_000_000),
                    bonus=(5_000_000,) * 4, guaranteed=(10_000_000, 12_000_000, 0, 0),
                    signing_bonus=20_000_000)


def test_a_cap_hit_is_the_salary_and_the_years_part_of_the_bonus() -> None:
    c = _deal()
    assert [c.hit(y) for y in range(2025, 2031)] == [0, 15_000_000, 17_000_000, 20_000_000,
                                                     23_000_000, 0]
    assert c.end == 2029 and c.total == 75_000_000 and c.average == 18_750_000
    assert c.guaranteed_total == 42_000_000


def test_a_cut_leaves_the_bonus_and_the_guarantees() -> None:
    c = _deal()
    # In March of the third year: the two bonus years left, at once.
    assert c.dead(2028, late=False) == (10_000_000, 0)
    # After June 1 the coming year's part waits for next year's cap.
    assert c.dead(2028, late=True) == (5_000_000, 5_000_000)
    # In the first year the guaranteed salaries count too.
    assert sum(c.dead(2026, late=False)) == 20_000_000 + 22_000_000
    # Half way through a season he has been paid half his salary.
    assert c.dead(2029, late=True, earned=0.5) == (5_000_000 + 9_000_000, 0)


def test_a_trade_leaves_only_the_bonus() -> None:
    c = _deal()
    assert c.traded_dead(2027, late=False) == (15_000_000, 0)
    taken = deals.taken_on(c, 9, 2027, "2027-03-20")
    assert taken.team_id == 9 and taken.start == 2027 and taken.end == 2029
    assert [taken.hit(y) for y in (2027, 2028, 2029)] == [12_000_000, 15_000_000, 18_000_000]


def test_a_restructure_moves_money_not_the_total() -> None:
    c = _deal()
    floor = deals.minimum_salary(6, 2027, DEFS)
    new = deals.restructured(c, 2027, DEFS.contracts.restructure, floor)
    assert new.hit(2027) < c.hit(2027)
    assert new.base_in(2027) >= floor
    assert new.total == c.total
    assert new.dead(2028, late=False)[0] > c.dead(2028, late=False)[0]


def test_the_market_pays_the_better_the_younger_and_the_quarterback() -> None:
    def share(position: str, overall: int, age: int = 26) -> float:
        return deals.market_share(position, overall, overall, age, DEFS)

    assert share("QB", 90) > share("EDGE", 90) > share("OG", 90) > share("K", 90)
    assert share("WR", 95) > share("WR", 85) > share("WR", 75)
    assert share("RB", 88, 24) > share("RB", 88, 31)


def test_a_deal_adds_up_and_pays_at_least_the_minimum() -> None:
    for years in range(1, 6):
        c = deals.veteran(7, 3, Terms(years, 9_000_000, 0.4, 0.5), start=2027, signed="",
                          years_pro=5, defs=DEFS)
        assert c.years == years
        assert c.total == pytest.approx(9_000_000 * years, abs=years * 2000)
        assert all(b >= deals.minimum_salary(5 + k, 2027 + k, DEFS) - 1000
                   for k, b in enumerate(c.base))
        assert c.guaranteed_total <= c.total


def test_the_minimum_rises_with_experience_and_the_cap() -> None:
    pay = [deals.minimum_salary(n, 2026, DEFS) for n in range(10)]
    assert pay == sorted(pay) and pay[0] < pay[-1]
    assert deals.minimum_salary(0, 2030, DEFS) > pay[0]


def test_the_rookie_scale_falls_down_the_draft() -> None:
    values = [deals.rookie(1, 1, pick, start=2026, signed="", defs=DEFS).total
              for pick in (1, 10, 32, 64, 100, 257)]
    assert values == sorted(values, reverse=True) and len(set(values)) == len(values)
    first = deals.rookie(1, 1, 1, start=2026, signed="", defs=DEFS)
    assert first.years == 4 and 40_000_000 < first.total < 75_000_000


def test_the_cap_starts_at_2026s_and_grows() -> None:
    assert DEFS.cap.cap(2026) == 301_200_000
    caps = [DEFS.cap.cap(y) for y in range(2026, 2036)]
    assert all(1.03 < b / a < 1.12 for a, b in zip(caps, caps[1:], strict=False))
