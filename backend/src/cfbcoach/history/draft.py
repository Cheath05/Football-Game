"""The NFL Draft (M9). At the season's end the class is set: every FBS player out of eligibility,
and the underclassmen (third year or later) who declare: those the scouts rate among the best
prospects, most of them (a few seniors use their fifth year). At the rollover, dated late April,
seven rounds and 257 picks go by draft grade, as the scouts see it; drafted players and declared
underclassmen who went undrafted leave their schools.

A draft grade is the overall rating, plus the position's value, the potential still to come, and
speed and size against the position's norm (history.yaml). The board's order adds a scout's view
(a stream per player and draft). In a world with the NFL its clubs make the picks (nfl/draft.py):
the same players, in the order the clubs take them.
"""

from collections import Counter
from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy import Connection, select, update

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.core.rng import chance, derive_random, normal
from cfbcoach.history.config import DeclareDef, DraftDef, load_history
from cfbcoach.history.tables import draft_entry, draft_pick
from cfbcoach.persistence.schema import news, player, player_attr, portal_entry


def grade(cfg: DraftDef, position: str, overall: int, potential: int, speed: int,
          height_in: int) -> float:
    """A prospect's draft grade."""
    g = overall + cfg.position.get(position, 0.0) + cfg.potential * max(0, potential - overall)
    if position in cfg.speed.positions:
        g += cfg.speed.per_point * (speed - cfg.speed.center)
    norm = cfg.size.norms.get(position)
    if norm is not None:
        g += cfg.size.per_inch * (height_in - norm)
    return round(g, 2)


def _prospects(conn: Connection, teams: Teams) -> list[Any]:
    fbs = [t.id for t in teams.by_key.values() if t.level == "FBS"]
    return list(conn.execute(
        select(player.c.id, player.c.key, player.c.first_name, player.c.last_name,
               player.c.position, player.c.team_id, player.c.overall, player.c.potential,
               player.c.height_in, player.c.enrolled_season, player.c.last_season,
               player_attr.c.speed)
        .join(player_attr, player_attr.c.player_id == player.c.id)
        .where(player.c.status == "active", player.c.team_id.in_(fbs))))


def _in_portal(conn: Connection, season: int) -> set[int]:
    """Players in this offseason's transfer portal: they chose to transfer, not to turn pro."""
    return {int(row[0]) for row in conn.execute(
        select(portal_entry.c.player_id).where(portal_entry.c.season == season))}


def board(conn: Connection, teams: Teams, season: int) -> list[tuple[float, Any]]:
    """The season's prospects by draft grade, best first: every FBS player but this offseason's
    transfer portal entrants, with his grade."""
    cfg = load_history().draft
    portal = _in_portal(conn, season)
    rows = [r for r in _prospects(conn, teams) if int(r.id) not in portal]
    return sorted(((grade(cfg, r.position, int(r.overall), int(r.potential), int(r.speed or 0),
                          int(r.height_in)), r) for r in rows), key=lambda x: (-x[0], x[1].id))


def early_rule(cfg: DraftDef, season: int, enrolled: int, last: int) -> DeclareDef | None:
    """The declaration rule for a player with eligibility left after ``season`` (by his year in
    the program), or None: too young, or out of eligibility (he's in the class anyway)."""
    if last <= season or not cfg.declare:
        return None
    by_year = {d.class_year: d for d in cfg.declare}
    year = season - enrolled + 1
    if year < min(by_year):
        return None
    return by_year.get(min(year, max(by_year)))


def declarations(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                 stamp: str) -> int:
    """Set the season's draft class. Returns how many underclassmen declared. Those who agreed
    to stay (career/stay.py) don't."""
    from cfbcoach.career.stay import staying

    cfg = load_history().draft
    season = meta.season
    graded = board(conn, teams, season)
    kept = staying(conn, season)
    entries: list[dict[str, Any]] = []
    for rank, (g, r) in enumerate(graded, start=1):
        done = int(r.last_season) <= season
        declared = False
        if not done:
            rule = early_rule(cfg, season, int(r.enrolled_season), int(r.last_season))
            if rule is None or rank > rule.best:
                continue
            # The draw comes first, so agreeing to stay changes nobody else's.
            if not chance(derive_random(meta.seed, "declare", season, r.key), rule.chance) \
                    or int(r.id) in kept:
                continue
            declared = True
        entries.append({"season": season, "player_id": int(r.id), "team_id": int(r.team_id),
                        "grade": g, "declared": declared})
    conn.execute(draft_entry.delete().where(draft_entry.c.season == season))
    if entries:
        conn.execute(draft_entry.insert(), entries)
    user = teams.by_key[meta.team]
    names = {int(r.id): f"{r.first_name} {r.last_name}" for _, r in graded}
    mine = [e for e in entries if e["declared"] and e["team_id"] == user.id]
    if mine:
        who = ", ".join(names[e["player_id"]] for e in mine)
        desk.post(stamp, "draft", user,
                  f"{len(mine)} {user.school} "
                  f"{'player declares' if len(mine) == 1 else 'players declare'} for the NFL Draft",
                  f"{who} will skip {'his' if len(mine) == 1 else 'their'} remaining eligibility.")
    return sum(1 for e in entries if e["declared"])


def draft_board(conn: Connection, meta: CareerMeta) -> tuple[list[Any], list[tuple[float, Any]]]:
    """The class of the draft after ``meta.season`` (set now if it never was), and the scouts'
    board: (each prospect's grade as they see it, his row), best first. The players still in it:
    active, and not in the transfer portal. The first as many as there are picks are drafted,
    whoever takes them (nfl/draft.py)."""
    cfg = load_history().draft
    season, year = meta.season, meta.season + 1
    if conn.execute(select(draft_entry.c.player_id).where(draft_entry.c.season == season)
                    .limit(1)).first() is None:
        declarations(conn, meta, load_teams_info(conn, season), NewsDesk(conn, season),
                     f"{year}-01-15")
    entries = list(conn.execute(
        select(draft_entry, player.c.key, player.c.position, player.c.first_name,
               player.c.last_name, player.c.status, player.c.overall)
        .join(player, player.c.id == draft_entry.c.player_id)
        .where(draft_entry.c.season == season)))
    portal = _in_portal(conn, season)
    entries = [e for e in entries if e.status == "active" and int(e.player_id) not in portal]

    def seen(e: Any) -> float:
        rng = derive_random(meta.seed, "draft-board", year, e.key)
        return float(e.grade) + normal(rng, 0, cfg.noise)

    return entries, sorted(((seen(e), e) for e in entries),
                           key=lambda x: (-x[0], int(x[1].player_id)))


def _plain_order(board: list[tuple[float, Any]]) -> list[dict[str, Any]]:
    """The picks straight down the board: a world without the NFL."""
    out: list[dict[str, Any]] = []
    for rnd, size in enumerate(load_history().draft.rounds, start=1):
        for k in range(size):
            if len(out) < len(board):
                out.append({"overall": len(out) + 1, "round": rnd, "round_pick": k + 1,
                            "player_id": int(board[len(out)][1].player_id), "nfl_team_id": None})
    return out


def store_draft(conn: Connection, year: int, entries: list[Any],
                made: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``draft_pick``: the college side of a draft's picks (nfl/draft.py's, or straight down the
    board)."""
    by_id = {int(e.player_id): e for e in entries}
    picks = [{"year": year, "overall": m["overall"], "round": m["round"],
              "round_pick": m["round_pick"], "player_id": m["player_id"], "team_id": int(e.team_id),
              "position": e.position, "grade": float(e.grade), "declared": bool(e.declared)}
             for m in made if (e := by_id.get(m["player_id"])) is not None]
    conn.execute(draft_pick.delete().where(draft_pick.c.year == year))
    if picks:
        conn.execute(draft_pick.insert(), picks)
    return picks


def draft_stories(desk: NewsDesk, meta: CareerMeta, teams: Teams, entries: list[Any],
                  picks: list[dict[str, Any]], stamp: str,
                  clubs: Mapping[int, str] | None = None) -> None:
    """The draft in the news: its first pick, and the user's players (``clubs``: who took each
    player, when the world has the NFL)."""
    year = meta.season + 1
    names = {int(e.player_id): f"{e.first_name} {e.last_name}" for e in entries}
    user = teams.by_key[meta.team]
    if not picks:
        return
    first = picks[0]
    t = teams.by_id[first["team_id"]]
    schools = Counter(teams.by_id[p["team_id"]].school for p in picks if p["round"] == 1)
    most = schools.most_common(1)[0] if schools else None
    taken = "" if clubs is None else f" to the {clubs[first['player_id']]}"
    desk.post(stamp, "draft", t, f"{t.school} {first['position']} {names[first['player_id']]} goes "
                                 f"first{taken} in the {year} NFL Draft",
              f"{len(picks)} players were drafted in {len(load_history().draft.rounds)} rounds."
              + (f" {most[0]} had the most first-rounders ({most[1]})." if most else ""))
    mine = [p for p in picks if p["team_id"] == user.id]
    if not mine:
        return
    best = mine[0]
    headline = f"{len(mine)} {user.school} {'player' if len(mine) == 1 else 'players'} drafted"
    if clubs is None:
        desk.post(stamp, "draft", user, headline,
                  f"The first was {names[best['player_id']]}, pick {best['overall']} "
                  f"(round {best['round']}).")
        return
    lines = [f"{p['position']} {names[p['player_id']]} to the {clubs[p['player_id']]} (round "
             f"{p['round']}, pick {p['overall']})" for p in mine]
    desk.post(stamp, "draft", user, f"{headline}: {names[best['player_id']]} goes to the "
                                    f"{clubs[best['player_id']]}", "; ".join(lines) + ".")


def run_draft(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk) -> set[int]:
    """The draft after the season ``meta.season``: the picks, and the players who leave (drafted,
    and declared underclassmen who weren't). Returns the drafted players' ids. When the NFL held
    it (nfl/draft.py, in late April) the picks are the ones its clubs made."""
    from cfbcoach.nfl.draft import college_picks

    cfg = load_history().draft
    year = meta.season + 1
    entries, board = draft_board(conn, meta)
    held = college_picks(conn, year)
    picks = store_draft(conn, year, entries, held or _plain_order(board))
    drafted = {p["player_id"] for p in picks}
    leaving_early = [int(e.player_id) for e in entries
                     if e.declared and int(e.player_id) not in drafted]
    if drafted:
        conn.execute(update(player).where(player.c.id.in_(sorted(drafted)))
                     .values(status="drafted", team_id=None))
    if leaving_early:
        conn.execute(update(player).where(player.c.id.in_(leaving_early))
                     .values(status="departed", team_id=None))
    if held:  # the news came on the night: it moves on to the new season's
        conn.execute(update(news).where(news.c.season == meta.season, news.c.kind == "draft",
                                        news.c.date >= f"{year}-04-01").values(season=year))
    else:
        draft_stories(desk, meta, teams, entries, picks,
                      date.fromisoformat(f"{year}-{cfg.day}").isoformat())
    return drafted
