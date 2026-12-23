"""The season in brief (docs/SEASON.md, "GET /api/season-summary"): the pop-up when a season
ends. The user's season in a few lines, then short sections: his conference (its champion, the
top of its table and its notable news), the nation (the champion, the playoff and the final
top 10) and every conference's champion.
"""

from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.history import postseason
from cfbcoach.career.meta import read_career
from cfbcoach.career.queries import Record, View, _tables
from cfbcoach.persistence.schema import game, news, team_season

TOP_TABLE = 3  # the user's conference table's teams shown
TOP_POLL = 10  # the final AP poll's teams shown
NEWS = 5  # the conference's stories shown
# The stories worth a line in a season's summary (not every result or injury).
NOTABLE = ("upset", "champion", "postseason", "coach", "career")


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def season_summary(conn: Connection, season: int | None = None) -> dict[str, Any]:
    if read_career(conn).league == "nfl":
        from cfbcoach.nfl.home import season_summary as pro

        return pro(conn, season)
    view = View(conn, season)
    year, meta = view.season, view.meta
    user = view.team(meta.team)
    records, ranks = view.records(), view.ap_ranks()
    post = postseason(conn, year)
    final = conn.execute(select(team_season).where(
        team_season.c.season == year, team_season.c.team_id == user.id)).first()

    table = _tables(view, [user.conference], records, ranks)[0]
    place = next((i + 1 for i, r in enumerate(table["rows"]) if r["team"]["key"] == user.key),
                 None)
    record = records.get(user.key, Record())
    lines = [f"{record.overall} ({record.conference} {user.conference_name})"
             + (f", {_ordinal(place)} in the {user.conference_name}" if place else "")
             + (f", final AP #{ranks[user.key]}" if user.key in ranks else "") + "."]
    post_games = [r for r in view.games(game.c.kind != "regular", game.c.status == "final",
                                        or_(game.c.home_id == user.id,
                                            game.c.away_id == user.id))]
    results = []
    for r in post_games:
        home = r.home_id == user.id
        ours, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        other = view.teams.by_id[r.away_id if home else r.home_id]
        results.append(f"{'Won' if ours > theirs else 'Lost'} the {r.name or 'game'} "
                       f"{ours}-{theirs} {'over' if ours > theirs else 'to'} {other.school}")
    if results:
        lines.append("; ".join(results) + ".")
    elif final is not None:
        lines.append("No bowl this season.")
    if final is not None and final.cfp_result == "champion":
        lines.append("National champions!")

    champions = post["champions"]
    conference_champion = next((c["team"] for c in champions["conferences"]
                                if c["conference"] == user.conference), None)
    members = [t.id for t in view.teams.members(user.conference)]
    stories = [{"date": n.date, "kind": n.kind, "headline": n.headline} for n in conn.execute(
        select(news.c.date, news.c.kind, news.c.headline).where(
            news.c.season == year, news.c.team_id.in_(members), news.c.kind.in_(NOTABLE))
        .order_by(news.c.id.desc()).limit(NEWS))]
    top = table["rows"][:TOP_TABLE]
    leader = conference_champion or (top[0]["team"] if top else None)
    conference_line = (f"{leader['school']} won the {user.conference_name}" if leader else
                       f"The {user.conference_name}") + (
        f"; you finished {_ordinal(place)}" if place else "")

    cfp = post["cfp"]
    final_game = None
    if cfp is not None and cfp["rounds"]:
        last = cfp["rounds"][-1]["games"]
        final_game = last[0]["game"] if last else None
    national = champions["national"]
    national_line = (f"{national['school']} won the national title" if national
                     else "The national title is still to be decided")
    if cfp is not None:
        national_line += f"; {cfp['teams']}-team playoff"
    top10 = [view.ranked(view.teams.by_key[k], ranks, records)
             for k, _rank in sorted(ranks.items(), key=lambda kv: kv[1])[:TOP_POLL]]

    conference_champions = sorted((c for c in champions["conferences"]
                                   if c["team"]["level"] == "FBS"), key=lambda c: c["name"])
    return {
        "season": year,
        "over": final is not None,
        "team": view.ranked(user, ranks, records),
        "lines": lines,
        "conference": {"name": user.conference_name, "summary": conference_line,
                       "champion": conference_champion, "place": place,
                       "top": top, "news": stories},
        "national": {"summary": national_line, "champion": national,
                     "cfp": None if cfp is None else [
                         {"seed": f["seed"], "team": f["team"]} for f in cfp["field"]],
                     "final": final_game, "top10": top10},
        "champions": {"summary": f"{len(conference_champions)} conference champions",
                      "teams": [{"conference": c["name"], "team": c["team"]}
                               for c in conference_champions]},
    }
