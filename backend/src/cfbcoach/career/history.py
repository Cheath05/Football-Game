"""The postseason and history reads (docs/SEASON.md, "M5"): a season's title games, brackets,
bowls and champions; past champions and the user's seasons; a team's year-by-year results.

Brackets are drawn again from what selection day kept (career/postseason.py), with every result
so far, so a bracket shows its later rounds before their teams are known.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.postseason import cfp_bracket, fcs_bracket, fcs_postseason, read_state
from cfbcoach.career.queries import NotFound, View
from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.persistence.schema import champion, conference, game, membership, team_season
from cfbcoach.postseason.bracket import Bracket


def postseason(conn: Connection, season: int | None = None) -> dict[str, Any]:
    view = View(conn, season)
    year = view.season
    state = read_state(conn, year)
    ranks, records = view.ap_ranks(), view.records()
    rows = {r.key: r for r in view.games(game.c.kind != "regular")}

    def line(key: str) -> dict[str, Any] | None:
        row = rows.get(key)
        return None if row is None else view.line(row, ranks, records)

    title_games = [view.line(r, ranks, records) for r in rows.values() if r.kind == "title"]
    bowls = [view.line(r, ranks, records) for r in rows.values()
             if r.kind == "bowl" and not r.key.endswith("-celebration-bowl")]
    defs = load_postseason()
    out: dict[str, Any] = {"season": year, "title_games": title_games, "cfp": None,
                           "bowls": sorted(bowls, key=lambda g: (g["date"], g["game_id"])),
                           "fcs": None,
                           "celebration_bowl": line(f"{year}-celebration-bowl")}
    cfp = cfp_bracket(conn, year, view.teams, state)
    if cfp is not None:
        playoff, bracket = cfp
        seeds = {e.team: e.seed for e in playoff.entrants}
        names = {r.key: r.name for r in defs.cfp.format_for(year, playoff.format).rounds}
        out["cfp"] = {
            "format": playoff.format, "teams": len(playoff.entrants),
            "field": [{"seed": e.seed, "team": view.ranked(view.teams.by_key[e.team], ranks,
                                                           records),
                       "bid": e.bid, "bye": e.bye, "rank": e.rank} for e in playoff.entrants],
            **_bracket(view, bracket, f"{year}-cfp-", names, seeds, line)}
    fcs = fcs_postseason(year, state)
    fcs_now = fcs_bracket(conn, year, view.teams, state)
    if fcs is not None and fcs_now is not None:
        seeds = {e.team: e.seed for e in fcs.entrants if e.seed is not None}
        names = {r.key: r.name or r.key for r in defs.fcs.format_for(year).rounds}
        out["fcs"] = {
            "field": [{"slot": e.slot, "seed": e.seed, "team": view.teams.by_key[e.team].brief(),
                       "bid": e.bid} for e in fcs.entrants],
            **_bracket(view, fcs_now, f"{year}-fcs-", names, seeds, line)}
    titles = {kind: view.teams.by_id[tid] for kind, tid in conn.execute(
        select(champion.c.kind, champion.c.team_id).where(champion.c.season == year,
                                                           champion.c.kind != "nfl"))}
    national = titles.get("national") or _champion_of(view, out["cfp"])
    out["champions"] = {
        "national": national.brief() if national is not None else None,
        "fcs": titles["fcs"].brief() if "fcs" in titles else None,
        "conferences": [{"conference": kind, "name": t.conference_name, "team": t.brief()}
                        for kind, t in sorted(titles.items())
                        if kind not in ("national", "fcs")]}
    return out


def _champion_of(view: View, cfp: dict[str, Any] | None) -> TeamRow | None:
    if cfp is None or cfp["champion"] is None:
        return None
    return view.teams.by_key[cfp["champion"]]


def _bracket(view: View, bracket: Bracket, prefix: str, names: Mapping[str, str],
             seeds: Mapping[str, int], line: Any) -> dict[str, Any]:
    """A bracket's rounds, each game with its teams so far (the better slot first), its winner
    and its game line once it's scheduled."""
    rounds = []
    for key in bracket.rounds:
        games = []
        for g in bracket.round_games(key):
            site = g.site
            venue = ", ".join(x for x in (site.stadium, site.city) if x) or None
            games.append({
                "key": g.key, "round": g.round, "date": g.date.isoformat(),
                "name": site.name if site.kind == "bowl" and site.name else names.get(key, key),
                "site": venue,
                "teams": [None if t is None else {**view.teams.by_key[t].brief(),
                                                  "seed": seeds.get(t)} for t in g.teams],
                "winner": g.winner, "game": line(f"{prefix}{g.key}")})
        rounds.append({"key": key, "name": names.get(key, key), "games": games})
    return {"rounds": rounds, "champion": bracket.champion}


def _seasons(conn: Connection, team_id: int, teams: Teams) -> list[dict[str, Any]]:
    """A team's finished seasons, newest first, with the conference it played in and its title
    game, if it played one."""
    conference_of = {int(season_year): (short, name) for season_year, short, name in conn.execute(
        select(membership.c.season, conference.c.short_name, conference.c.name)
        .join(conference, conference.c.id == membership.c.conference_id)
        .where(membership.c.team_id == team_id))}
    title_games = _title_games(conn, team_id, teams)
    return [{"season": r.season, "conference": conference_of.get(int(r.season), (None, None))[0],
             "conference_name": conference_of.get(int(r.season), (None, None))[1],
             "title_game": title_games.get(int(r.season)),
             "w": r.wins, "l": r.losses, "conf_w": r.conf_wins, "conf_l": r.conf_losses,
             "ap_rank": r.ap_rank, "cfp_rank": r.cfp_rank,
             "conference_champion": bool(r.conference_champion), "bowl": r.bowl,
             "bowl_result": r.bowl_result, "cfp_seed": r.cfp_seed, "cfp_result": r.cfp_result}
            for r in conn.execute(select(team_season).where(team_season.c.team_id == team_id)
                                  .order_by(team_season.c.season.desc()))]


def _title_games(conn: Connection, team_id: int, teams: Teams) -> dict[int, dict[str, Any]]:
    """The team's conference title games by season, once played: the opponent, the result and
    the score (the team's first)."""
    out: dict[int, dict[str, Any]] = {}
    for r in conn.execute(select(game.c.id, game.c.season, game.c.name, game.c.home_id,
                                 game.c.away_id, game.c.home_score, game.c.away_score)
                          .where(game.c.kind == "title", game.c.status == "final",
                                 or_(game.c.home_id == team_id, game.c.away_id == team_id))):
        home = r.home_id == team_id
        mine, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        other = teams.by_id[r.away_id if home else r.home_id]
        out[int(r.season)] = {"game_id": int(r.id), "name": r.name, "opponent": other.brief(),
                              "result": "W" if mine > theirs else "L",
                              "score": f"{mine}-{theirs}"}
    return out


def _summary(seasons: list[dict[str, Any]], national: int) -> dict[str, Any]:
    """The program's totals over the career's finished seasons."""
    return {"seasons": len(seasons), "wins": sum(s["w"] for s in seasons),
            "losses": sum(s["l"] for s in seasons),
            "conference_titles": sum(1 for s in seasons if s["conference_champion"]),
            "title_games": sum(1 for s in seasons if s["title_game"] is not None),
            "bowl_wins": sum(1 for s in seasons if s["bowl_result"] == "W"),
            "playoffs": sum(1 for s in seasons if s["cfp_seed"] is not None),
            "national_titles": national}


def history(conn: Connection) -> dict[str, Any]:
    view = View(conn)
    by_season: dict[int, dict[str, Any]] = {}
    names = {str(k): str(n) for k, n in conn.execute(select(conference.c.key, conference.c.name))}
    for season, kind, tid in conn.execute(select(champion.c.season, champion.c.kind,
                                                 champion.c.team_id)
                                          .where(champion.c.kind != "nfl")  # the NFL's: nfl/
                                          .order_by(champion.c.season, champion.c.kind)):
        entry = by_season.setdefault(int(season), {"season": int(season), "national": None,
                                                   "fcs": None, "conferences": []})
        brief = view.teams.by_id[tid].brief()
        if kind in ("national", "fcs"):
            entry[kind] = brief
        else:
            entry["conferences"].append({"conference": kind, "name": names.get(kind, kind),
                                         "team": brief})
    user = view.team(view.meta.team)
    seasons = _seasons(conn, user.id, view.teams)
    national = sum(1 for e in by_season.values()
                   if e["national"] is not None and e["national"]["key"] == user.key)
    return {"champions": [by_season[s] for s in sorted(by_season, reverse=True)],
            "team": user.brief(), "seasons": seasons, "summary": _summary(seasons, national)}


def team_seasons(conn: Connection, key: str) -> dict[str, Any]:
    view = View(conn)
    found = view.teams.by_key.get(key)
    if found is None:
        raise NotFound(f"no team {key!r}")
    return {"team": view.ranked(found, view.ap_ranks(), view.records()),
            "seasons": _seasons(conn, found.id, view.teams)}
