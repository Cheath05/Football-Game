"""The projected College Football Playoff (Rankings → CFP): the field and bracket as they would be
if the season ended today. The committee's latest ranking orders the teams, each conference's
current leader (its title game's winner once played) takes the automatic bid, and the real
seeding code (postseason/cfp.py's build_playoff, as selection day calls it) draws the bracket in
the season's format. Once selection day has chosen the real field, the page links to it."""

from typing import Any, cast

from sqlalchemy import Connection, select

from cfbcoach.career.history import _bracket
from cfbcoach.career.polls import latest_week
from cfbcoach.career.postseason import (
    _locations,
    cfp_override,
    conference_champions,
    read_state,
    season_view,
)
from cfbcoach.career.queries import View
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.defs.world import Tier
from cfbcoach.persistence.schema import poll
from cfbcoach.postseason.cfp import Champion, build_playoff


def projection(conn: Connection) -> dict[str, Any]:
    """docs/SEASON.md's CfpProjectionOut: ``selected`` once the real field is chosen; else the
    projected field and bracket from the latest committee ranking (``cfp`` null before the first
    one)."""
    view = View(conn)
    year, teams = view.season, view.teams
    out: dict[str, Any] = {"season": year, "selected": read_state(conn, year).cfp is not None,
                           "week": None, "cfp": None, "champions": []}
    week = latest_week(conn, year, "cfp")
    if out["selected"] or week is None:
        return out
    ranking = [teams.by_id[int(row[0])].key for row in conn.execute(
        select(poll.c.team_id).where(poll.c.season == year, poll.c.poll == "cfp",
                                     poll.c.week == week, poll.c.rank.is_not(None))
        .order_by(poll.c.rank))]
    leaders = conference_champions(conn, season_view(conn, view.meta, teams))
    fbs = {c: t for c, t in leaders.items() if teams.conference_tiers[c] in ("P4", "G6")}
    champions = [Champion(t, c, cast(Tier, teams.conference_tiers[c]))
                 for c, t in sorted(fbs.items())]
    tiers = {k: cast(Tier, t.tier) for k, t in teams.by_key.items() if t.level == "FBS"}
    defs = load_postseason()
    try:
        playoff = build_playoff(defs, year, ranking, champions, tiers,
                                override=cfp_override(view.meta), locations=_locations(conn))
    except ValueError:  # a ranking too short for the field: no projection
        return {**out, "week": week}
    ranks, records = view.ap_ranks(), view.records()
    seeds = {e.team: e.seed for e in playoff.entrants}
    names = {r.key: r.name for r in defs.cfp.format_for(year, playoff.format).rounds}
    champion_of = {t: teams.by_key[t].conference_name for t in fbs.values()}
    out["week"] = week
    out["champions"] = [{"conference": c, "name": teams.by_key[t].conference_name,
                         "team": teams.by_key[t].brief()} for c, t in sorted(fbs.items())]
    out["cfp"] = {
        "format": playoff.format, "teams": len(playoff.entrants),
        "field": [{"seed": e.seed, "team": view.ranked(teams.by_key[e.team], ranks, records),
                   "bid": e.bid, "bye": e.bye, "rank": e.rank,
                   "champion_of": champion_of.get(e.team)} for e in playoff.entrants],
        **_bracket(view, playoff.bracket, f"{year}-cfp-", names, seeds, lambda _key: None)}
    return out
