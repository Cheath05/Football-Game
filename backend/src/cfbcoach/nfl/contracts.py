"""Contracts and the market (docs/NFL.md, N3), all in whole US dollars, from
data/config/leagues/nfl/front_office.yaml.

- **The market** (``market_share``, ``market_value``): what a player's play is worth a year, as a
  share of the cap: his position's top share x a curve at his overall x his age, never under the
  minimum salary for his years.
- **A contract** is a base salary and a part of the signing bonus for each year: their sum is the
  year's cap hit. A player who goes takes the bonus not yet counted with him as **dead money**,
  with whatever of his base was guaranteed; from June 1 on, only this year's share counts this
  year and the rest the next.
- **Builders:** a veteran's deal (``veteran``), the rookie scale by draft slot (``rookie``), an
  undrafted rookie's (``undrafted``), the minimum (``minimum_deal``), the franchise tag and the
  fifth-year option (``one_year``) and the practice squad (``practice``).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from cfbcoach.defs.nfl_front import FrontOfficeDef, interpolate, load_front_office

ROUND = 1000  # deals are rounded to whole thousands


@dataclass(frozen=True, slots=True)
class Terms:
    """What a veteran is offered: years, the average a year, and the shares of the whole deal paid
    as a signing bonus and guaranteed (the bonus included)."""

    years: int
    average: int
    bonus_share: float = 0.0
    guaranteed_share: float = 0.0

    @property
    def total(self) -> int:
        return self.average * self.years


@dataclass(frozen=True, slots=True)
class Contract:
    id: int  # 0 until stored
    player_id: int
    team_id: int
    kind: str  # veteran, minimum, rookie, udfa, tag, option, practice
    signed: str
    start: int
    base: tuple[int, ...]
    bonus: tuple[int, ...]  # the signing bonus's part in each year's cap hit
    guaranteed: tuple[int, ...]  # the part of each base he is paid whatever happens
    signing_bonus: int = 0
    pick: int | None = None

    @property
    def years(self) -> int:
        return len(self.base)

    @property
    def end(self) -> int:
        """Its last league year."""
        return self.start + len(self.base) - 1

    @property
    def total(self) -> int:
        return sum(self.base) + sum(self.bonus)

    @property
    def average(self) -> int:
        return round(self.total / len(self.base))

    @property
    def guaranteed_total(self) -> int:
        return sum(self.bonus) + sum(self.guaranteed)

    def _at(self, values: Sequence[int], year: int) -> int:
        i = year - self.start
        return values[i] if 0 <= i < len(values) else 0

    def base_in(self, year: int) -> int:
        return self._at(self.base, year)

    def bonus_in(self, year: int) -> int:
        return self._at(self.bonus, year)

    def guaranteed_in(self, year: int) -> int:
        return self._at(self.guaranteed, year)

    def hit(self, year: int) -> int:
        """His cap hit in a league year."""
        return self.base_in(year) + self.bonus_in(year)

    def years_left(self, year: int) -> int:
        """Seasons still to play on it, ``year``'s included."""
        return max(0, self.end - max(year, self.start) + 1)

    def bonus_after(self, year: int) -> int:
        """The bonus still to count after ``year``."""
        return sum(self.bonus[max(0, year - self.start + 1):])

    def dead(self, year: int, *, late: bool, earned: float = 0.0) -> tuple[int, int]:
        """The dead money if he is cut in ``year``: (this year's, next year's). ``late``: from June
        1 on. ``earned``: the share of the season already paid (cut in the season)."""
        base = self.base_in(year)
        now = self.bonus_in(year) + max(self.guaranteed_in(year), round(base * earned))
        after = self.bonus_after(year) + sum(self.guaranteed[max(0, year - self.start + 1):])
        return (now, after) if late else (now + after, 0)

    def traded_dead(self, year: int, *, late: bool, earned: float = 0.0) -> tuple[int, int]:
        """What stays behind when he is traded: his bonus, and the salary already ``earned``
        (the rest of his salaries go with him)."""
        now = self.bonus_in(year) + round(self.base_in(year) * earned)
        after = self.bonus_after(year)
        return (now, after) if late else (now + after, 0)


def _round(value: float) -> int:
    return round(value / ROUND) * ROUND


def _spread(total: int, years: int) -> tuple[int, ...]:
    """A bonus counted evenly over at most five years."""
    n = min(years, 5)
    each = total // n
    return (*([each] * (n - 1)), total - each * (n - 1), *([0] * (years - n)))


# --- The market ---------------------------------------------------------------------------------


def minimum_salary(years_pro: int, season: int, defs: FrontOfficeDef | None = None) -> int:
    """The least a player with ``years_pro`` seasons behind him can be paid in ``season``."""
    defs = defs or load_front_office()
    step = max(y for y in defs.minimum if y <= max(0, years_pro))
    return round(defs.minimum[step] * defs.cap.scale(season) / 5000) * 5000


def market_share(position: str, overall: float, potential: float, age: int,
                 defs: FrontOfficeDef | None = None) -> float:
    """What he is worth a year, as a share of the cap (0 for a minimum player)."""
    defs = defs or load_front_office()
    m = defs.market
    x = overall + 95.0 - m.at[position]
    if age < m.upside.until:
        x += m.upside.per_point * max(0.0, potential - overall)
    share = m.top_share[position] * interpolate(m.curve, x)
    over = age - m.age.positions.get(position, m.age.start) + 1
    return share * max(0.15, 1.0 - m.age.per_year * over) if over > 0 else share


def market_value(share: float, years_pro: int, season: int,
                 defs: FrontOfficeDef | None = None) -> int:
    """The average a year of a deal at a market ``share``, in ``season``'s dollars."""
    defs = defs or load_front_office()
    return max(minimum_salary(years_pro, season, defs), _round(share * defs.cap.cap(season)))


def max_years(position: str, age: int, defs: FrontOfficeDef | None = None) -> int:
    defs = defs or load_front_office()
    c = defs.contracts
    limits = [n for a, n in c.max_years_by_age.items() if age >= a]
    longest = min(limits) if limits else 5
    return min(5, longest + 1) if position in c.long_age_exempt else longest


def usual_terms(position: str, age: int, average: int, season: int, roll: float,
                defs: FrontOfficeDef | None = None) -> Terms:
    """The usual shape of a deal at that average: its length (``roll``, 0-1, picks from the
    weights), signing bonus and guarantees."""
    defs = defs or load_front_office()
    c = defs.contracts
    share = average / defs.cap.cap(season)
    row = [r for r in c.years if r.share <= share][-1]
    total = sum(row.weights)
    years, run = 1, 0.0
    for n, w in enumerate(row.weights, start=1):
        run += w
        years = n
        if roll * total < run:
            break
    years = min(years, max_years(position, age, defs))
    return Terms(years, average, interpolate(c.bonus, share), interpolate(c.guaranteed, share))


# --- Building deals -----------------------------------------------------------------------------


def veteran(player_id: int, team_id: int, terms: Terms, *, start: int, signed: str, years_pro: int,
            kind: str = "veteran", defs: FrontOfficeDef | None = None) -> Contract:
    """A veteran's deal: the bonus spread over its years, the bases rising, none under the
    minimum."""
    defs = defs or load_front_office()
    n = terms.years
    total = terms.total
    minimums = [minimum_salary(years_pro + i, start + i, defs) for i in range(n)]
    signing = max(0, min(_round(total * terms.bonus_share), total - sum(minimums)))
    weights = [1.0 + defs.contracts.escalator * i for i in range(n)]
    rest = total - signing
    base = [max(m, _round(rest * w / sum(weights)))
            for m, w in zip(minimums, weights, strict=True)]
    left = max(0, _round(total * terms.guaranteed_share) - signing)
    guaranteed = []
    for b in base:
        guaranteed.append(min(b, left))
        left -= guaranteed[-1]
    return Contract(0, player_id, team_id, kind, signed, start, tuple(base), _spread(signing, n),
                    tuple(guaranteed), signing)


def minimum_deal(player_id: int, team_id: int, *, start: int, signed: str, years_pro: int,
                 years: int = 1, share: float = 1.0,
                 defs: FrontOfficeDef | None = None) -> Contract:
    """A minimum deal, nothing guaranteed. ``share``: the part of the first season still to play."""
    base = [minimum_salary(years_pro + i, start + i, defs) for i in range(years)]
    base[0] = round(base[0] * share)
    none = (0,) * years
    return Contract(0, player_id, team_id, "minimum", signed, start, tuple(base), none, none)


def rookie(player_id: int, team_id: int, pick: int, *, start: int, signed: str,
           defs: FrontOfficeDef | None = None) -> Contract:
    """A drafted player's four years on the rookie scale: the first year's hit is a set share of the
    whole, each later one a quarter of it more; the bonus is what the salaries don't cover."""
    defs = defs or load_front_office()
    r = defs.rookies
    total = r.average(pick) * defs.cap.scale(start) * r.years
    first = total * r.first_year_share
    minimums = [minimum_salary(i, start + i, defs) for i in range(r.years)]
    signing = max(0, _round((first - minimums[0]) * r.years))
    bonus = _spread(signing, r.years)
    base = tuple(max(m, _round(first * (1 + 0.25 * i)) - b)
                 for i, (m, b) in enumerate(zip(minimums, bonus, strict=True)))
    sure = base if pick <= r.guaranteed_picks else (0,) * r.years
    return Contract(0, player_id, team_id, "rookie", signed, start, base, bonus, sure, signing,
                    pick)


def undrafted(player_id: int, team_id: int, *, start: int, signed: str,
              defs: FrontOfficeDef | None = None) -> Contract:
    """An undrafted rookie's three years at the minimum, with a small bonus."""
    defs = defs or load_front_office()
    n = defs.rookies.udfa_years
    base = tuple(minimum_salary(i, start + i, defs) for i in range(n))
    signing = _round(defs.rookies.udfa_bonus * defs.cap.scale(start))
    return Contract(0, player_id, team_id, "udfa", signed, start, base, _spread(signing, n),
                    (0,) * n, signing)


def one_year(player_id: int, team_id: int, amount: int, kind: str, *, start: int,
             signed: str) -> Contract:
    """The franchise tag: one guaranteed season."""
    return Contract(0, player_id, team_id, kind, signed, start, (amount,), (0,), (amount,))


def with_option(contract: Contract, amount: int) -> Contract:
    """A first-rounder's fifth-year option picked up: a guaranteed year more."""
    return replace(contract, base=(*contract.base, amount), bonus=(*contract.bonus, 0),
                   guaranteed=(*contract.guaranteed, amount))


def practice(player_id: int, team_id: int, *, start: int, signed: str, share: float = 1.0,
             defs: FrontOfficeDef | None = None) -> Contract:
    """A practice-squad season."""
    defs = defs or load_front_office()
    pay = round(defs.practice_salary * defs.cap.scale(start) * share / ROUND) * ROUND
    return Contract(0, player_id, team_id, "practice", signed, start, (pay,), (0,), (0,))


def restructured(contract: Contract, year: int, share: float, floor: int) -> Contract:
    """``share`` of this year's salary over ``floor`` turned into bonus, counted over the years
    left: room now, more dead money later."""
    i = year - contract.start
    left = min(5, contract.end - year + 1)
    moved = _round(max(0, contract.base[i] - floor) * share)
    base, bonus, sure = list(contract.base), list(contract.bonus), list(contract.guaranteed)
    base[i] -= moved
    sure[i] = min(sure[i], base[i])
    for k, part in enumerate(_spread(moved, left)):
        bonus[i + k] += part
    return replace(contract, base=tuple(base), bonus=tuple(bonus), guaranteed=tuple(sure),
                   signing_bonus=contract.signing_bonus + moved)


def taken_on(contract: Contract, team_id: int, year: int, signed: str,
             rest: float = 1.0) -> Contract:
    """The deal as a trade's (or a waiver claim's) new club takes it: the salaries left (this
    year's for the ``rest`` of the season), none of the old bonus."""
    i = max(0, year - contract.start)
    base, sure = contract.base[i:], contract.guaranteed[i:]
    base = (round(base[0] * rest), *base[1:])
    return replace(contract, id=0, team_id=team_id, start=contract.start + i, signed=signed,
                   base=base, bonus=(0,) * len(base),
                   guaranteed=(min(sure[0], base[0]), *sure[1:]), signing_bonus=0)
