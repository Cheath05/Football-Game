"""The high-school class (recruiting.yaml's ``prospects``): about 3,000 prospects who enroll at
``class_year``'s start, made during the season before.

A generated prospect gets a home state (weighted by talent production, states.yaml), a position,
a hidden talent (a normal draw, a little higher in the blue-chip states) that sets his true
overall as a freshman, and from world/generate.py's PlayerMaker his ratings, build, name and
hometown, then his potential and development trait the way every player gets them. The services'
grade is his talent plus his room to grow, with error; ranking the class by it gives his national,
position and state ranks, his stars (by rank: the class's best 35 are five-stars) and the
247-style composite rating. So the ranks are informed but not right: some five-stars bust and some
two-stars are better than their rating.

With CollegeFootballData's class cached (recruiting/cfbd.py), the real prospects come first: their
names, positions, hometowns, stars and ratings, with true talent drawn about their rank; generated
prospects fill the class below them.

What matters to him (3-4 of the interest factors, by recruiting.yaml's weights) and how fast he
gets ready to decide are drawn here too. Every draw comes from the prospect's own stream, keyed by
his content key ("hs-2027-0042").
"""

import json
import math
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.core.rng import derive_random, normal, pick_weighted, randint, uniform
from cfbcoach.defs.recruiting import FACTORS, ProspectsDef, RecruitingDefs, load_recruiting
from cfbcoach.ratings.overall import load_overall
from cfbcoach.ratings.profiles import load_profiles
from cfbcoach.recruiting.tables import OPEN, recruit
from cfbcoach.world.generate import (
    PlayerMaker,
    Profiles,
    load_generation,
    load_names,
    load_places,
    potential_and_trait,
)


@dataclass(frozen=True)
class RealProspect:
    """A prospect of the real class (CollegeFootballData), best first."""

    first_name: str
    last_name: str
    position: str  # ours
    stars: int
    rating: float | None
    home_town: str | None
    home_state: str | None
    height_in: int | None
    weight_lb: int | None


def along(curve: Sequence[tuple[float, float]], x: float) -> float:
    """The curve's value at ``x``: linear between its points, flat beyond them."""
    if x <= curve[0][0]:
        return float(curve[0][1])
    for (x0, y0), (x1, y1) in zip(curve, curve[1:], strict=False):
        if x <= x1:
            return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    return float(curve[-1][1])


def composite(p: ProspectsDef, rank: int) -> float | None:
    """The 247-style composite rating of the class's ``rank``-th prospect; None past the curve
    (unrated)."""
    if rank > p.rating_curve[-1][0]:
        return None
    return round(along(p.rating_curve, rank), 4)


def stars_for(p: ProspectsDef, rank: int) -> int:
    """Stars by national rank: the five-stars first, then the fours... 0 past the two-stars."""
    top = 0
    for stars in (5, 4, 3, 2):
        top += p.stars[stars]
        if rank <= top:
            return stars
    return 0


def maker_for(seed: int) -> PlayerMaker:
    model = load_overall()
    return PlayerMaker(model, Profiles(load_profiles(), model), load_generation(), load_names(),
                       load_places(), seed)


def _what_matters(rng: random.Random, p: ProspectsDef) -> list[str]:
    wm = p.what_matters
    count = randint(rng, *wm.count)
    left = list(FACTORS)
    picked: list[str] = []
    for _ in range(count):
        factor = pick_weighted(rng, left, [wm.picks[f] for f in left])  # type: ignore[index]
        left.remove(factor)
        picked.append(factor)
    return picked


def _row(defs: RecruitingDefs, maker: PlayerMaker, seed: int, key: str, class_year: int,
         names: set[tuple[str, str]], real: RealProspect | None, talent: float | None
         ) -> dict[str, Any]:
    """One prospect before the class is ranked (grade set, ranks not yet)."""
    p = defs.rules.prospects
    gen = maker.settings
    rng = derive_random(seed, "prospect", key)
    codes = sorted(defs.states)
    state = pick_weighted(rng, codes, [defs.states[s].weight for s in codes])
    position = pick_weighted(rng, sorted(p.positions), [p.positions[k]
                                                         for k in sorted(p.positions)])
    z = normal(rng) + defs.states[state].tilt
    error = normal(rng, 0.0, p.grade.error_sd)
    pace = max(0.3, 1.0 + normal(rng, 0.0, p.pace_sd))
    readiness = uniform(rng, *p.start_readiness)
    matters = _what_matters(rng, p)
    if real is not None:
        position = real.position
        if real.home_state in defs.states:
            state = real.home_state
        z = (talent if talent is not None else z) + error  # the services were about right
    a = p.ability
    point = maker.overall_point(position, a.base)
    overall = max(a.min_overall, min(a.max_overall, round(point + a.offset + a.per_sd * z)))
    body = maker.make(key, position, overall, state, 1.0, names, set())
    potential, trait = potential_and_trait(seed, key, body.overall, 1, gen)
    room = potential - body.overall - gen.potential.room[1]
    grade = z + p.grade.potential_weight * room / p.grade.room_sd + error
    first, last = body.first_name, body.last_name
    height, weight, town = body.height_in, body.weight_lb, body.home_town
    if real is not None:
        first, last = real.first_name, real.last_name
        height = real.height_in or height
        weight = real.weight_lb or weight
        town = real.home_town or town
    return {"key": key, "class_year": class_year, "first_name": first, "last_name": last,
            "position": position, "height_in": height, "weight_lb": weight, "home_town": town,
            "home_state": state, "overall": body.overall, "potential": potential,
            "dev_trait": trait, "ratings": json.dumps(list(body.ratings), separators=(",", ":")),
            "grade": round(grade, 4), "matters": json.dumps(matters), "pace": pace,
            "readiness": round(readiness, 4), "status": OPEN, "team_id": None,
            "committed_on": None, "signed_on": None,
            "source": "cfbd" if real is not None else "generated", "player_id": None,
            "_real": real}


def build_class(seed: int, class_year: int, real: Sequence[RealProspect] = (),
                defs: RecruitingDefs | None = None) -> list[dict[str, Any]]:
    """The class's rows, ranked (national rank 1 first)."""
    defs = defs or load_recruiting()
    p = defs.rules.prospects
    maker = maker_for(seed)
    names: set[tuple[str, str]] = set()
    size = max(p.size, len(real))
    rows = []
    for n in range(size):
        key = f"hs-{class_year}-{n + 1:04d}"
        known = real[n] if n < len(real) else None
        # A real prospect's talent: where his rank sits in a normal class.
        talent = NormalDist().inv_cdf(1 - (n + 0.5) / size) if known is not None else None
        rows.append(_row(defs, maker, seed, key, class_year, names, known, talent))
    # Real prospects keep their order (the services' ranking); generated ones are ranked by
    # their grade below them.
    real_rows = [r for r in rows if r["_real"] is not None]
    made = sorted((r for r in rows if r["_real"] is None), key=lambda r: (-r["grade"], r["key"]))
    by_position: Counter[str] = Counter()
    by_state: Counter[str] = Counter()
    out = []
    for rank, r in enumerate(real_rows + made, start=1):
        known = r.pop("_real")
        stars = stars_for(p, rank)
        rating = composite(p, rank)
        if known is not None:
            stars, rating = known.stars, known.rating
        by_position[r["position"]] += 1
        by_state[r["home_state"]] += 1
        r.update(national_rank=rank, position_rank=by_position[r["position"]],
                 state_rank=by_state[r["home_state"]], stars=stars, rating=rating,
                 pace=round(p.pace[stars if stars in p.pace else 0] * r["pace"], 4))
        out.append(r)
    return out


def make_class(conn: Connection, seed: int, class_year: int,
               real: Sequence[RealProspect] = ()) -> int:
    """Store the class enrolling at ``class_year`` (if it isn't there yet). Returns its size."""
    have = conn.execute(select(func.count()).select_from(recruit)
                        .where(recruit.c.class_year == class_year)).scalar()
    if have:
        return int(have)
    rows = build_class(seed, class_year, real)
    conn.execute(recruit.insert(), rows)
    return len(rows)


# --- What the user's staff know ---------------------------------------------------------------


def scouted(row: Any, knowledge: float, seed: int, team_key: str) -> dict[str, Any]:
    """The user's view of a prospect's hidden ratings, sharper with ``knowledge`` (0-1): ranges
    for his overall and potential about a biased estimate, the trait once well scouted."""
    s = load_recruiting().rules.scouting
    rng = derive_random(seed, "scouting", team_key, row.key)
    off = 1.0 - max(0.0, min(1.0, knowledge))
    overall = row.overall + normal(rng, 0.0, s.overall_sd) * off
    potential = row.potential + normal(rng, 0.0, s.potential_sd) * off
    half = s.width * off + 1.0

    def span(centre: float) -> list[int]:
        return [max(1, math.floor(centre - half)), min(99, math.ceil(centre + half))]

    pot = span(max(potential, overall))
    return {"knowledge": round(knowledge, 2), "overall": span(overall),
            "potential": [max(pot[0], span(overall)[0]), pot[1]],
            "dev_trait": row.dev_trait if knowledge >= s.trait_at else None}
