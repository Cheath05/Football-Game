"""Comparing two people side by side (docs/SEASON.md, "Player information"): any two of the
world's players (the user's roster, the transfer portal's entrants, anyone else's) and the
recruiting class's prospects, as the user sees them.

A person is named by a reference: ``p<id>`` for a player, ``r<id>`` for a recruit. Each side
shows what the game already shows of him and nothing more:

- **a player:** his overall and ratings (the player page shows them for anyone), his potential
  as the user's staff see it (career/potential.py: an estimate for his own players, a scouted
  range for anyone else's), his fit in the user's playbooks and his latest season's stats;
- **a recruit:** the user's scouting of him (recruiting/prospects.py ``scouted``: ranges for his
  overall and potential, the trait once well scouted), his stars and rank and his fit in the
  user's playbooks (as his prospect page has it). His ratings stay hidden.

The ratings set side by side are those the position's overall leans on most (the formula's
weights in ratings/overall.yaml), ``key_attributes`` of them (roster_tools.yaml).
"""

import re
from typing import Any

from sqlalchemy import Connection, and_, or_, select

from cfbcoach.career.fit import player_fit, scheme_fit, side_of
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.potential import CLASS_LABELS, potentials
from cfbcoach.career.queries import NotFound
from cfbcoach.career.teams import Teams
from cfbcoach.defs.roster_tools import load_roster_tools
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS, ATTRIBUTES
from cfbcoach.domain.positions import BY_KEY as POSITIONS
from cfbcoach.persistence.schema import player, player_attr, portal_entry, team_scheme
from cfbcoach.world.eligibility import class_year

PLAYER, RECRUIT = "player", "recruit"
_REF = re.compile(r"^([pr])(\d+)$")
_KINDS = {"p": PLAYER, "r": RECRUIT}
_BY_KEY = {a.key: a for a in ATTRIBUTES}


def parse_ref(ref: str) -> tuple[str, int]:
    """``p123`` -> ("player", 123); ``r45`` -> ("recruit", 45). ``CareerError`` otherwise."""
    m = _REF.match(ref.strip())
    if m is None:
        raise CareerError(f"not a player or recruit: {ref!r} (p<id> or r<id>)")
    return _KINDS[m.group(1)], int(m.group(2))


def key_attributes(position: str, n: int | None = None) -> list[str]:
    """The ratings ``position``'s overall leans on most, heaviest first: each rating's weight
    summed over the position's styles (ratings/overall.yaml)."""
    from cfbcoach.ratings.overall import load_overall

    count = load_roster_tools().compare.key_attributes if n is None else n
    total = dict.fromkeys(ATTRIBUTE_KEYS, 0.0)
    try:
        styles = load_overall().styles(position)
    except KeyError:
        return []
    for style in styles:
        for key, weight in style.weights.items():
            total[key] += weight
    order = {k: i for i, k in enumerate(ATTRIBUTE_KEYS)}
    ranked = sorted((k for k, w in total.items() if w > 0), key=lambda k: (-total[k], order[k]))
    return ranked[:count]


def _schemes(conn: Connection, team_id: int) -> tuple[str, str] | None:
    row = conn.execute(select(team_scheme.c.offense, team_scheme.c.defense)
                       .where(team_scheme.c.team_id == team_id)).first()
    return None if row is None else (str(row.offense), str(row.defense))


def _with_tier(potential: dict[str, Any] | None) -> dict[str, Any] | None:
    if potential is None:
        return None
    return {**potential, "tier": load_roster_tools().tier(int(potential["value"]))}


def _latest_stats(conn: Connection, player_id: int, season: int) -> dict[str, Any] | None:
    """His latest season with a stat line: the season, games and every group's totals (summed
    over the schools he played for that season)."""
    from cfbcoach.history.stats import add_line, player_seasons

    lines = player_seasons(conn, player_id, season)
    if not lines:
        return None
    last = max(s for s, *_ in lines)
    total: dict[str, dict[str, float]] = {}
    games = 0
    current = False
    for s, _, n, groups, live in lines:
        if s == last:
            add_line(total, groups)
            games += n
            current = current or live
    return {"season": last, "games": games, "current": current, "stats": total}


def _player_side(conn: Connection, meta: CareerMeta, teams: Teams, player_id: int,
                 user_id: int, mine: tuple[str, str] | None) -> dict[str, Any]:
    p = conn.execute(select(player).where(player.c.id == player_id)).first()
    if p is None:
        raise NotFound(f"no player {player_id}")
    season = meta.season
    attrs = conn.execute(select(player_attr).where(player_attr.c.player_id == player_id)).first()
    ratings: dict[str, int] = {} if attrs is None else {
        k: int(getattr(attrs, k)) for k in ATTRIBUTE_KEYS}
    entry = conn.execute(select(portal_entry.c.status, portal_entry.c.from_team_id)
                         .where(portal_entry.c.season == season,
                                portal_entry.c.player_id == player_id)).first()
    club = teams.by_id.get(int(p.team_id)) if p.team_id is not None else None
    if entry is not None and entry.status == "open":
        left = teams.by_id.get(int(entry.from_team_id))
        where = "Transfer portal" + (f" · from {left.school}" if left is not None else "")
    elif club is not None and club.id == user_id:
        where = "Your roster"
    elif club is not None:
        where = club.school
    else:
        where = "Not on a roster"
    fit = player_fit(p.position, int(p.overall), ratings, mine) if ratings else None
    in_program = max(1, class_year(season, int(p.enrolled_season)))
    position = POSITIONS.get(p.position)
    return {
        "ref": f"p{player_id}", "kind": PLAYER, "id": player_id,
        "name": f"{p.first_name} {p.last_name}", "position": p.position,
        "position_label": position.label if position else p.position,
        "where": where, "team": None if club is None else club.brief(),
        "class_label": CLASS_LABELS[min(in_program, len(CLASS_LABELS)) - 1],
        "seasons_left": max(0, int(p.last_season) - season + 1),
        "class_year": None, "height_in": int(p.height_in), "weight_lb": int(p.weight_lb),
        "overall": [int(p.overall), int(p.overall)], "knowledge": None,
        "potential": _with_tier(potentials(conn, meta, [player_id]).get(player_id)),
        "stars": None, "national_rank": None,
        "fit": None if fit is None else fit["fit"],
        "attributes": ratings or None,
        "stats": _latest_stats(conn, player_id, season)}


def _recruit_side(conn: Connection, meta: CareerMeta, teams: Teams, recruit_id: int,
                  user_id: int, mine: tuple[str, str] | None) -> dict[str, Any]:
    from cfbcoach.recruiting.prospects import scouted
    from cfbcoach.recruiting.tables import ensure_tables, recruit, recruit_interest

    ensure_tables(conn)
    r = conn.execute(select(recruit).where(recruit.c.id == recruit_id)).first()
    if r is None:
        raise NotFound(f"no prospect {recruit_id}")
    if r.player_id is not None:  # enrolled: he is a player now
        return _player_side(conn, meta, teams, int(r.player_id), user_id, mine)
    knowledge = conn.execute(select(recruit_interest.c.knowledge).where(
        recruit_interest.c.recruit_id == recruit_id,
        recruit_interest.c.team_id == user_id)).scalar()
    seen = scouted(r, float(knowledge or 0.0), meta.seed, meta.team)
    low, high = seen["potential"]
    committed = teams.by_id.get(int(r.team_id)) if r.team_id is not None else None
    side = side_of(r.position)
    book = None if mine is None else mine[0] if side == "offense" else \
        mine[1] if side == "defense" else None
    ratings = dict(zip(ATTRIBUTE_KEYS, _ratings(r.ratings), strict=True))
    position = POSITIONS.get(r.position)
    status = {"committed": "committed to", "signed": "signed with"}.get(r.status)
    where = f"Recruit · class of {r.class_year}" + (
        f" · {status} {committed.school}" if status and committed is not None else "")
    return {
        "ref": f"r{recruit_id}", "kind": RECRUIT, "id": recruit_id,
        "name": f"{r.first_name} {r.last_name}", "position": r.position,
        "position_label": position.label if position else r.position,
        "where": where, "team": None if committed is None else committed.brief(),
        "class_label": "HS", "seasons_left": None, "class_year": int(r.class_year),
        "height_in": int(r.height_in), "weight_lb": int(r.weight_lb),
        "overall": list(seen["overall"]), "knowledge": seen["knowledge"],
        "potential": _with_tier({"value": round((low + high) / 2), "low": low, "high": high,
                                 "trait": seen["dev_trait"], "own": False}),
        "stars": int(r.stars), "national_rank": int(r.national_rank),
        "fit": None if book is None else scheme_fit(r.position, int(r.overall), ratings, book),
        "attributes": None, "stats": None}


def _ratings(raw: str) -> list[int]:
    import json

    return [int(x) for x in json.loads(raw)]


def side(conn: Connection, meta: CareerMeta, teams: Teams, ref: str) -> dict[str, Any]:
    """One person, as the compare view shows him (see the module's notes)."""
    kind, ident = parse_ref(ref)
    user_id = teams.by_key[meta.team].id
    mine = _schemes(conn, user_id)
    if kind == PLAYER:
        return _player_side(conn, meta, teams, ident, user_id, mine)
    return _recruit_side(conn, meta, teams, ident, user_id, mine)


def compare(conn: Connection, meta: CareerMeta, teams: Teams, a: str,
            b: str | None) -> dict[str, Any]:
    """CompareOut: the two sides (``b`` may be left out while the user picks him) and the
    ratings to set side by side: the first's position's key ratings, then the second's."""
    first = side(conn, meta, teams, a)
    second = side(conn, meta, teams, b) if b else None
    keys = key_attributes(first["position"])
    if second is not None:
        keys += [k for k in key_attributes(second["position"]) if k not in keys]
    return {"a": first, "b": second, "attributes": [
        {"key": k, "abbr": _BY_KEY[k].abbr, "label": _BY_KEY[k].label} for k in keys]}


def candidates(conn: Connection, meta: CareerMeta, teams: Teams, *, q: str | None = None,
               position: str | None = None, exclude: str | None = None,
               limit: int | None = None) -> list[dict[str, Any]]:
    """Whom the compare picker offers: the user's roster, the portal's entrants still deciding,
    and the class's prospects on the user's board or committed to him (with a search, any of
    the class). ``position``'s first, then the roster, the portal and the recruits; the best
    first. A name search (``q``) matches any part of the name."""
    from cfbcoach.recruiting.hooks import read_state
    from cfbcoach.recruiting.prospects import scouted
    from cfbcoach.recruiting.tables import (
        COMMITTED,
        SIGNED,
        ensure_tables,
        recruit,
        recruit_interest,
    )

    n = load_roster_tools().compare.candidates if limit is None else max(1, min(limit, 200))
    user_id = teams.by_key[meta.team].id
    words = [w for w in (q or "").lower().split() if w]

    def named(first: str, last: str) -> bool:
        name = f"{first} {last}".lower()
        return all(w in name for w in words)

    out: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def add(order: int, strength: float, row: dict[str, Any]) -> None:
        if row["ref"] == exclude:
            return
        same = position is not None and row["position"] == position
        out.append(((0 if same else 1, order, -strength, row["name"], row["ref"]), row))

    season = meta.season
    entrants = {int(r.player_id): int(r.from_team_id) for r in conn.execute(
        select(portal_entry.c.player_id, portal_entry.c.from_team_id).where(
            portal_entry.c.season == season, portal_entry.c.status == "open"))}
    query = (select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
                    player.c.overall, player.c.enrolled_season, player.c.team_id)
             .where(player.c.status == "active",
                    or_(player.c.team_id == user_id, player.c.id.in_(sorted(entrants)))))
    for p in conn.execute(query):
        if not named(p.first_name, p.last_name):
            continue
        portal = int(p.id) in entrants and p.team_id != user_id
        in_program = max(1, class_year(season, int(p.enrolled_season)))
        label = CLASS_LABELS[min(in_program, len(CLASS_LABELS)) - 1]
        left = teams.by_id.get(entrants.get(int(p.id), -1))
        where = ("Portal" + (f" · {left.abbr}" if left is not None else "") if portal
                 else "Your roster")
        add(1 if portal else 0, float(p.overall), {
            "ref": f"p{p.id}", "kind": PLAYER, "name": f"{p.first_name} {p.last_name}",
            "position": p.position, "where": where, "class_label": label,
            "overall": [int(p.overall), int(p.overall)], "stars": None})
    state = read_state(conn)
    if state is not None:
        ensure_tables(conn)
        mine = recruit_interest.alias("mine")
        query = (select(recruit, mine.c.knowledge, mine.c.on_board)
                 .outerjoin(mine, and_(mine.c.recruit_id == recruit.c.id,
                                       mine.c.team_id == user_id))
                 .where(recruit.c.class_year == state.class_year,
                        recruit.c.player_id.is_(None)))
        if not words:
            query = query.where(or_(mine.c.on_board.is_(True),
                                    and_(recruit.c.team_id == user_id,
                                         recruit.c.status.in_((COMMITTED, SIGNED)))))
        for r in conn.execute(query.order_by(recruit.c.national_rank)):
            if not named(r.first_name, r.last_name):
                continue
            seen = scouted(r, float(r.knowledge or 0.0), meta.seed, meta.team)
            ours = r.team_id == user_id and r.status in (COMMITTED, SIGNED)
            add(2, -float(r.national_rank), {
                "ref": f"r{r.id}", "kind": RECRUIT, "name": f"{r.first_name} {r.last_name}",
                "position": r.position,
                "where": "Your class" if ours else "Recruiting board" if r.on_board
                else f"Recruit · #{r.national_rank}",
                "class_label": "HS", "overall": list(seen["overall"]), "stars": int(r.stars)})
    out.sort(key=lambda x: x[0])
    return [row for _, row in out[:n]]
