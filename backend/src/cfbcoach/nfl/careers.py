"""Pros' careers (front_office.yaml's ``careers`` and ``rookie_scale``; docs/NFL.md, N3): each
offseason they age, the young toward their potential by development trait and the old past their
peak by position; the league's talent at each position is kept where it was (as the college
rollover does); some retire; and college players come in, their ratings moved to the NFL's scale.

Every draw is from an NFL stream keyed by the player and the season (``nfl-progress``,
``nfl-retire``, ``nfl-rookie``).
"""

import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache

from sqlalchemy import Connection, bindparam, select, update

from cfbcoach.core.rng import derive_random, normal, randint
from cfbcoach.defs.nfl_front import interpolate, load_front_office
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.nfl.office import FrontOffice, Pro
from cfbcoach.persistence.schema import player, player_attr
from cfbcoach.ratings.overall import OverallModel, load_overall
from cfbcoach.ratings.profiles import ProfilesDef, load_profiles
from cfbcoach.world.generate import shift_to
from cfbcoach.world.nfl import birth_for_age

_COLS = [player_attr.c[k] for k in ATTRIBUTE_KEYS]
_PHYSICAL_START = 18  # a college player's age on July 1 of the season he enrolled


# --- Growth and decline ---------------------------------------------------------------------------


def mean_change(position: str, trait: str, age: int) -> float:
    """A pro's mean change in overall over an offseason at the end of which he is ``age``."""
    c = load_front_office().careers
    ages = sorted(c.change)
    at = min(ages[-1], max(ages[0], age + c.shift.get(position, 0)))
    change = c.change[at]
    return change * c.trait.get(trait, 1.0) if change > 0 else change


def club_effect(seed: int, club: str, season: int) -> float:
    """How much better (or worse) a club develops its players this season, in overall points a
    player: its coaches and scouts, good or bad for a few years at a time. A sum of each recent
    season's draw, so nothing needs storing."""
    c = load_front_office().careers
    keep = c.club_lasts
    total = sum(keep ** k * normal(derive_random(seed, "nfl-club", club, season - k))
                for k in range(8))
    return c.club_sd * total * math.sqrt(1 - keep ** 2)


def levels(office: FrontOffice) -> dict[str, float]:
    """Each position's starters' average overall across the league (the clubs' best, as many as
    start)."""
    out: dict[str, float] = {}
    for position, n in office.defs.starters.items():
        count = max(1, n)
        best = [p.overall for t in office.rosters for p in office.depth(t, position)[:count]]
        if best:
            out[position] = sum(best) / len(best)
    return out


def _ratings(conn: Connection, ids: Sequence[int]) -> dict[int, list[float]]:
    out: dict[int, list[float]] = {}
    for i in range(0, len(ids), 900):
        for r in conn.execute(select(player_attr.c.player_id, *_COLS)
                              .where(player_attr.c.player_id.in_(ids[i:i + 900]))):
            out[int(r[0])] = [float(v) for v in r[1:]]
    return out


def progress(conn: Connection, office: FrontOffice) -> None:
    """The offseason's growth and decline for every pro still in the game, then the league's
    balance: every position's starters back to the level the career's league began with
    (``nfl-front``'s ``levels``), everyone at the position moved by the same amount. Writes the
    ratings; ``office`` must be saved for its own part."""
    c = office.defs.careers
    model = load_overall("nfl")
    pros = [office.pros[i] for i in sorted(office.pros)
            if office.pros[i].status in ("active", "free_agent")]
    clubs = {t.id: club_effect(office.seed, t.key, office.season)
             for t in office.teams.by_id.values()}
    target: dict[int, int] = {}
    for p in pros:
        if p.years_pro == 0:  # just in from college
            target[p.id] = p.overall
            continue
        rng = derive_random(office.seed, "nfl-progress", office.season, p.key)
        mean = mean_change(p.position, p.trait, office.age(p))
        if mean > 0:  # the further from his potential, the faster he grows
            room = c.pull[0] + c.pull[1] * max(0, p.potential - p.overall)
            mean *= max(c.pull_range[0], min(c.pull_range[1], room))
        if mean < 0 and p.overall >= c.great:
            mean *= c.great_decline
        if p.team is not None:
            mean += clubs[p.team]
        gain = round(normal(rng, mean, c.sd))
        if gain > 0 and office.age(p) < 28 and rng.random() < c.late_bloom:
            p.potential = min(99, max(p.potential, p.overall + min(gain, 3)))
        top = max(p.potential, p.overall) if gain > 0 else 99
        target[p.id] = max(40, min(top, p.overall + gain))
    was = {p.id: p.overall for p in pros}
    for p in pros:
        p.overall = target[p.id]
    office.rerated()
    base: dict[str, float] = office.meta.get("levels") or {}
    now = levels(office)
    shift = {pos: max(-c.balance_max, min(c.balance_max, round(level - now.get(pos, level))))
             for pos, level in base.items()}
    moved = [p for p in pros if target[p.id] + shift.get(p.position, 0) != was[p.id]]
    ratings = _ratings(conn, [p.id for p in moved])
    people, attrs = [], []
    for p in moved:
        base_row = ratings.get(p.id)
        if base_row is None:
            p.overall = was[p.id]
            continue
        wanted = max(35, min(99, target[p.id] + shift.get(p.position, 0)))
        row = shift_to(model, p.position, base_row, wanted)
        p.overall = model.overall(p.position, row)
        p.potential = max(p.overall, p.potential if office.age(p) < 29 else p.overall)
        people.append({"pid": p.id, "ov": p.overall, "po": p.potential})
        attrs.append({"pid": p.id, **dict(zip(ATTRIBUTE_KEYS, row, strict=True))})
    if people:
        conn.execute(update(player).where(player.c.id == bindparam("pid")).values(
            overall=bindparam("ov"), potential=bindparam("po")), people)
        conn.execute(update(player_attr).where(player_attr.c.player_id == bindparam("pid"))
                     .values({k: bindparam(k) for k in ATTRIBUTE_KEYS}), attrs)
    office.rerated()


# --- Retirement -----------------------------------------------------------------------------------


def retires(office: FrontOffice, p: Pro) -> bool:
    """Whether he retires after the season just played (his age next season counts)."""
    r = office.defs.careers.retire
    age = office.age(p) + 1
    if age >= r.always:
        return True
    at = age + r.shift.get(p.position, 0)
    ages = sorted(r.base)
    if at < ages[0]:
        return False
    odds = r.base[min(at, ages[-1])]
    odds *= max(0.1, 1.0 - r.good_cut * max(0, p.overall - r.good))
    if p.team is None:
        odds = min(1.0, odds + 0.25)
    return derive_random(office.seed, "nfl-retire", office.season, p.key).random() < odds


# --- Rookies --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Newcomer:
    """A college player coming into the league."""
    id: int
    key: str
    name: str
    position: str
    overall: int
    potential: int
    enrolled: int
    jersey: int | None
    trait: str
    college: str | None
    college_key: str | None


@cache
def _means(league: str, position: str) -> tuple[tuple[float, float], ...] | None:
    """The position's typical rating as a line in overall, (a, b) for each rating: the styles'
    mixed by their shares."""
    profiles: ProfilesDef = load_profiles(league)
    profile = profiles.positions.get(position)
    if profile is None:
        return None
    out = []
    for k in ATTRIBUTE_KEYS:
        a = sum(s.share * s.ratings[k][0] for s in profile.styles.values())
        b = sum(s.share * s.ratings[k][1] for s in profile.styles.values())
        out.append((a, b))
    return tuple(out)


def nfl_ratings(position: str, overall: int, ratings: Sequence[float], target: int,
                model: OverallModel) -> tuple[int, ...]:
    """A college player's ratings on the NFL's scale at ``target`` overall: the NFL's typical
    ratings for the position and overall, plus what set him apart in college (physical ratings
    nearly in full: they mean the same in both games), moved together until the NFL's formula gives
    ``target``."""
    r = load_front_office().rookie_scale
    college, pro = _means("ncaa", position), _means("nfl", position)
    if college is None or pro is None:
        return shift_to(model, position, ratings, target)
    physical = set(r.physical)
    mixed = []
    for k, v, (ca, cb), (pa, pb) in zip(ATTRIBUTE_KEYS, ratings, college, pro, strict=True):
        carry = r.physical_carry if k in physical else r.carry
        mixed.append(max(1.0, min(99.0, pa + pb * target + carry * (v - (ca + cb * overall)))))
    return shift_to(model, position, mixed, target)


def nfl_overall(position: str, overall: int, rng: random.Random) -> int:
    """What a college overall is worth in the NFL, give or take."""
    r = load_front_office().rookie_scale
    points = r.points.get(position, r.points["default"])
    first, last = points[0], points[-1]
    slope = (last[1] - first[1]) / (last[0] - first[0])
    centre = interpolate(points, overall)
    if overall < first[0]:
        centre = first[1] + slope * (overall - first[0])
    elif overall > last[0]:
        centre = last[1] + slope * (overall - last[0])
    return max(r.low, min(r.high, round(normal(rng, centre, r.sd))))


def turn_pro(conn: Connection, office: FrontOffice, newcomers: Sequence[Newcomer]) -> list[Pro]:
    """College players made pros: rookies (``years_pro`` 0) with their college kept, a birth date,
    and their ratings on the NFL's scale. They come in as free agents; whoever drafted or signed
    them gives them a deal. The rows are written; the office learns of them."""
    r = office.defs.rookie_scale
    model = load_overall("nfl")
    rows = _ratings(conn, sorted(n.id for n in newcomers))
    people, attrs, out = [], [], []
    for n in sorted(newcomers, key=lambda x: x.id):
        have = rows.get(n.id)
        if have is None:
            continue
        rng = derive_random(office.seed, "nfl-rookie", office.season, n.key)
        age = max(20, _PHYSICAL_START + office.season - n.enrolled)
        target = nfl_overall(n.position, n.overall, rng)
        new = nfl_ratings(n.position, n.overall, have, target, model)
        overall = model.overall(n.position, new)
        ages = sorted(r.room)
        room = r.room[max(ages[0], age)] if age <= ages[-1] else 0.0
        seen = r.college_room * max(0, n.potential - n.overall)
        grow = max(0.0, normal(rng, room, r.room_sd) + seen)
        potential = min(99, overall + round(grow))
        born: date = birth_for_age(age, office.season, randint(rng, 0, 364))
        people.append({"pid": n.id, "ov": overall, "po": potential, "bd": born.isoformat(),
                       "co": n.college, "ck": n.college_key})
        attrs.append({"pid": n.id, **dict(zip(ATTRIBUTE_KEYS, new, strict=True))})
        p = Pro(id=n.id, key=n.key, name=n.name, position=n.position, team=None, overall=overall,
                potential=potential, trait=n.trait, born=born, years_pro=0, status="free_agent",
                jersey=n.jersey)
        office.joins(p)
        out.append(p)
    if people:
        conn.execute(update(player).where(player.c.id == bindparam("pid")).values(
            overall=bindparam("ov"), potential=bindparam("po"), birth_date=bindparam("bd"),
            years_pro=0, status="free_agent", team_id=None, college=bindparam("co"),
            college_key=bindparam("ck")), people)
        conn.execute(update(player_attr).where(player_attr.c.player_id == bindparam("pid"))
                     .values({k: bindparam(k) for k in ATTRIBUTE_KEYS}), attrs)
    office.rerated()
    return out


def by_position(pros: Sequence[Pro]) -> Mapping[str, list[Pro]]:
    out: dict[str, list[Pro]] = defaultdict(list)
    for p in pros:
        out[p.position].append(p)
    return out
