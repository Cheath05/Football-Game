"""The user's roster plan for next season (money.yaml's ``plan``), shared by the recruiting
assistant (its needs) and the portal assistant (whom to keep, whom to let go, whom to chase).

By position:

- **Returning:** the players with eligibility left next season (5-in-5: ``last_season`` after
  this one), each with his chance of leaving: an NFL Draft declaration (the draft's own rule:
  an underclassman of his year among the best prospects by draft grade declares with its chance;
  once the class is set, whether he did) and the transfer portal (his entry chance before the
  window; once it opens, whether he entered). A returner at least ``leaving`` likely to go isn't
  counted on.
- **Coming:** the class's commitments and signees, and the transfers committed to the team.
- **Ideal depth:** the recruiting's ideal roster at its target size, and the starters a position
  needs (the team rating's lineup).
- **Need:** places short of the ideal depth. **From the portal:** starting places nobody counted
  on can fill (nobody within ``starter_margin`` of the FBS starters' level at the position):
  freshmen rarely start. **From high school:** the rest.

Nothing here is random: the chances are the game's own (portal.entry_chances, the draft's
declaration rule).
"""

import json
from collections import defaultdict
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.potential import CLASS_LABELS
from cfbcoach.career.teams import Teams
from cfbcoach.defs.money import load_money
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.schema import game_meta, player, player_attr, portal_entry

CACHE_KEY = "roster_plan"  # game_meta: what the recruiting needs read (see ``refresh``)


def _draft_chances(conn: Connection, meta: CareerMeta, team_id: int
                   ) -> dict[int, tuple[float, str]]:
    """Each of the team's players' chance of declaring for the draft, and why."""
    from cfbcoach.history.config import load_history
    from cfbcoach.history.draft import grade
    from cfbcoach.history.tables import draft_entry, ensure_tables

    ensure_tables(conn)
    season = meta.season
    entries = conn.execute(select(draft_entry.c.player_id, draft_entry.c.declared)
                           .where(draft_entry.c.season == season)).all()
    if entries:
        return {int(r.player_id): (1.0, "declared for the NFL Draft") for r in entries
                if r.declared}
    cfg = load_history().draft
    rules = {d.class_year: d for d in cfg.declare}
    if not rules:
        return {}
    first, top = min(rules), max(rules)
    graded = []
    for pid, tid, position, overall, potential, height, enrolled, last, speed in conn.execute(
            select(player.c.id, player.c.team_id, player.c.position, player.c.overall,
                   player.c.potential, player.c.height_in, player.c.enrolled_season,
                   player.c.last_season, player_attr.c.speed)
            .join(player_attr, player_attr.c.player_id == player.c.id)
            .where(player.c.status == "active", player.c.team_id.is_not(None))):
        g = grade(cfg, position, int(overall), int(potential), int(speed or 0), int(height))
        graded.append((g, int(pid), int(tid), int(enrolled), int(last)))
    graded.sort(key=lambda x: (-x[0], x[1]))
    out = {}
    for rank, (_, pid, tid, enrolled, last) in enumerate(graded, start=1):
        if tid != team_id or last <= season:
            continue
        year = season - enrolled + 1
        rule = rules.get(min(year, top))
        if rule is not None and year >= first and rank <= rule.best:
            out[pid] = (rule.chance, f"a top-{rule.best} draft prospect")
    return out


def _portal_chances(conn: Connection, meta: CareerMeta, teams: Teams, team_id: int
                    ) -> dict[int, tuple[float, str]]:
    """Each of the team's players' chance of entering the portal: once the window has opened,
    whether he did."""
    from cfbcoach.career.portal import entry_chances

    entered = {int(r.player_id) for r in conn.execute(
        select(portal_entry.c.player_id).where(portal_entry.c.season == meta.season))}
    if entered:
        return {pid: (1.0, "in the transfer portal") for pid in entered}
    return entry_chances(conn, meta, teams, [team_id])


def roster_plan(conn: Connection, meta: CareerMeta, teams: Teams) -> dict[str, Any]:
    """docs/SEASON.md's RosterPlanOut for the user's team."""
    from cfbcoach.career.rollover import starter_levels
    from cfbcoach.defs.recruiting import load_recruiting
    from cfbcoach.recruiting.programs import ideal_roster, starters
    from cfbcoach.recruiting.tables import COMMITTED, SIGNED, ensure_tables, recruit

    ensure_tables(conn)
    cfg = load_money().plan
    season = meta.season
    user = teams.by_key[meta.team]
    ideal = ideal_roster(load_recruiting().rules.programs.target_roster)
    lineup = starters()
    levels = starter_levels(conn)
    draft = _draft_chances(conn, meta, user.id)
    portal = _portal_chances(conn, meta, teams, user.id)
    returning: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                 player.c.position, player.c.overall, player.c.potential,
                                 player.c.enrolled_season, player.c.last_season)
                          .where(player.c.team_id == user.id, player.c.status == "active",
                                 player.c.last_season > season)
                          .order_by(player.c.overall.desc(), player.c.id)):
        d, why_d = draft.get(int(r.id), (0.0, ""))
        p, why_p = portal.get(int(r.id), (0.0, ""))
        leave = 1 - (1 - d) * (1 - p)
        reason = (why_d if d >= p else f"portal: {why_p}") if leave > 0 else None
        returning[r.position].append({
            "id": int(r.id), "first_name": r.first_name, "last_name": r.last_name,
            "overall": int(r.overall), "potential": int(r.potential),
            "class_label": CLASS_LABELS[max(0, min(4, season + 1 - int(r.enrolled_season)))],
            "seasons_left": int(r.last_season) - season, "draft": round(d, 3),
            "portal": round(p, 3), "leave": round(leave, 3), "reason": reason,
            "counted": leave < cfg.leaving, "starter": False})
    transfers: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                 player.c.position, player.c.overall)
                          .join(portal_entry, portal_entry.c.player_id == player.c.id)
                          .where(portal_entry.c.season == season,
                                 portal_entry.c.to_team_id == user.id)
                          .order_by(player.c.overall.desc(), player.c.id)):
        transfers[r.position].append({"id": int(r.id), "first_name": r.first_name,
                                      "last_name": r.last_name, "overall": int(r.overall)})
    commits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute(select(recruit.c.id, recruit.c.first_name, recruit.c.last_name,
                                 recruit.c.position, recruit.c.stars, recruit.c.status)
                          .where(recruit.c.class_year == season + 1,
                                 recruit.c.team_id == user.id,
                                 recruit.c.status.in_((COMMITTED, SIGNED)))
                          .order_by(recruit.c.national_rank)):
        commits[r.position].append({"id": int(r.id), "name": f"{r.first_name} {r.last_name}",
                                    "stars": int(r.stars), "signed": r.status == SIGNED})
    positions: list[dict[str, Any]] = []
    for position in POSITION_KEYS:
        back = returning.get(position, [])
        level = levels.get(position)
        starting = lineup.get(position, 1)
        # Next season's starters: the best counted-on returners and transfers who are good enough.
        bodies = sorted([x for x in back if x["counted"]] + transfers.get(position, []),
                        key=lambda x: -int(x["overall"]))
        good = [x for x in bodies[:starting]
                if level is None or x["overall"] >= level - cfg.starter_margin]
        for x in good:
            x["starter"] = True
        staying = len(bodies)
        coming = len(commits.get(position, []))
        need = max(0, ideal[position] - staying - coming)
        # Without a starters' level (fullback, long snapper) high school fills it.
        from_portal = 0 if level is None else max(0, starting - len(good))
        positions.append({
            "position": position, "ideal": ideal[position], "starters": starting,
            "level": None if level is None else round(level, 1),
            "returning": back, "transfers": transfers.get(position, []),
            "commits": commits.get(position, []), "counted": staying,
            "projected": staying + coming, "need": need, "from_portal": from_portal,
            "from_high_school": max(0, need - from_portal)})
    return {"season": season, "next_season": season + 1, "positions": positions,
            "need": sum(p["need"] for p in positions),
            "from_portal": sum(p["from_portal"] for p in positions),
            "from_high_school": sum(p["from_high_school"] for p in positions),
            "leaving": sum(1 for p in positions for x in p["returning"] if not x["counted"])}


def planned(plan: dict[str, Any]) -> dict[str, int]:
    """Next season's players counted on by position, before this class (the class's size is
    the target roster less these)."""
    return {p["position"]: p["counted"] for p in plan["positions"]}


def reserved(plan: dict[str, Any]) -> dict[str, int]:
    """The starting places the portal is to fill, by position (the recruiting needs at a
    position are its ideal depth less those counted on, these and the class)."""
    return {p["position"]: p["from_portal"] for p in plan["positions"] if p["from_portal"]}


REFRESH_DAYS = 28  # the plan's chances move slowly between the portal's and the draft's events


def _signature(conn: Connection, meta: CareerMeta) -> list[int]:
    """What changes the plan at once: the portal's entrants and the transfers to the user, and
    the draft class."""
    from sqlalchemy import func

    from cfbcoach.career.teams import load_teams_info
    from cfbcoach.history.tables import draft_entry, ensure_tables

    ensure_tables(conn)
    user_id = load_teams_info(conn, meta.season).by_key[meta.team].id
    entrants = conn.execute(select(func.count()).select_from(portal_entry).where(
        portal_entry.c.season == meta.season)).scalar() or 0
    coming = conn.execute(select(func.count()).select_from(portal_entry).where(
        portal_entry.c.season == meta.season, portal_entry.c.to_team_id == user_id)).scalar() or 0
    drafted = conn.execute(select(func.count()).select_from(draft_entry).where(
        draft_entry.c.season == meta.season)).scalar() or 0
    return [int(entrants), int(coming), int(drafted)]


def refresh(conn: Connection, meta: CareerMeta, *, force: bool = False) -> None:
    """Keep what the recruiting needs read up to date (game_meta ``roster_plan``): worked out
    again when the portal or the draft class has changed, or every ``REFRESH_DAYS``."""
    from datetime import date

    from cfbcoach.career.teams import load_teams_info

    sign = _signature(conn, meta)
    kept = cached(conn, meta.season)
    if (not force and kept is not None and kept.get("signature") == sign
            and (date.fromisoformat(meta.game_date)
                 - date.fromisoformat(kept["date"])).days < REFRESH_DAYS):
        return
    plan = roster_plan(conn, meta, load_teams_info(conn, meta.season))
    value = {"date": meta.game_date, "season": meta.season, "planned": planned(plan),
             "from_portal": reserved(plan), "signature": sign}
    conn.execute(game_meta.delete().where(game_meta.c.key == CACHE_KEY))
    conn.execute(game_meta.insert(), [{"key": CACHE_KEY, "value": json.dumps(value)}])


def cached(conn: Connection, season: int) -> dict[str, Any] | None:
    """The plan's counts for the recruiting needs, if worked out this season."""
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == CACHE_KEY)).scalar()
    if raw is None:
        return None
    value: dict[str, Any] = json.loads(raw)
    return value if value.get("season") == season else None
