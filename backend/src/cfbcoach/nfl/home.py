"""An NFL user's pages (docs/NFL.md, N4a), in the shapes of the college career's where there is
one: the dashboard, the calendar and the season in brief; and his Home's own part (``home``: his
division, the playoff picture, the injury report, the leaders and the coordinators). Read only."""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career import coach as coaching
from cfbcoach.career.meta import CareerMeta
from cfbcoach.defs.nfl_coach import load_nfl_coach
from cfbcoach.nfl import coaches, job
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.queries import NflView, _row, _team_leaders, power
from cfbcoach.nfl.tables import nfl_game, nfl_player_state
from cfbcoach.nfl.teams import NflTeam
from cfbcoach.nfl.user import last_club
from cfbcoach.persistence.schema import champion, news, player
from cfbcoach.recruiting.hooks import calendar_of

PLACES = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}


def _club(conn: Connection, view: NflView) -> NflTeam:
    found = last_club(conn, view.meta)
    assert found is not None  # his league is the NFL
    return view.teams.by_id[found]


def _his_games(view: NflView, me: NflTeam) -> list[Any]:
    return sorted(view.games(or_(nfl_game.c.home_id == me.id, nfl_game.c.away_id == me.id)),
                  key=lambda r: (r.date, r.key))


def dashboard(conn: Connection, top25: list[dict[str, Any]],
              items: list[dict[str, Any]]) -> dict[str, Any]:
    """DashboardOut for an NFL user: his club's record and games; the college top 25 stays the
    poll's, and there is no conference table (``home`` has his division)."""
    from cfbcoach.career.pro_loop import game_day_game

    view = NflView(conn)
    me = _club(conn, view)
    games = _his_games(view, me)
    ahead = [r for r in games if r.status == "scheduled"]
    played = [r for r in games if r.status == "final"]
    record = view.standings().records[me.key]
    state = coaching.read_coach(conn)
    assert state is not None
    employed = state.status == "employed"
    return {
        "career": view.meta.model_dump(),
        "team": {**view.side(me, None), "conference_record": record.division.text(),
                 "ranks": {"ap": None, "coaches": None, "cfp": None}},
        "next_game": view.line(ahead[0]) if ahead else None,
        "last_game": view.line(played[-1]) if played else None,
        "top25": top25,
        "standings": {"conference": me.conference, "name": me.division, "ordered_by": "overall",
                      "rows": []},
        "news": items,
        "coach": {"status": state.status, "reputation": round(state.reputation, 1),
                  "hot_seat": job.hot_seat(conn, view.meta, state) if employed
                  else None,
                  "offers": len(coaching.open_offers(state))},
        "game_day": game_day_game(conn, view.meta) is not None,
    }


def home(conn: Connection) -> dict[str, Any]:
    """The NFL Home's own part."""
    view = NflView(conn)
    me = _club(conn, view)
    cfg = load_nfl_coach().home
    table = view.standings()
    clinched = view.state.clinched if view.state is not None else {}
    order = table.division_order(me.division)
    games = _his_games(view, me)
    ranks = power(view)
    rank = next((r for r in ranks if r["team"]["key"] == me.key), None)
    # A place means something once everyone in the division has played, a seed once the league has.
    started = all(table.records[k].overall.games for k in order)
    seeded = all(r.overall.games for r in table.records.values())
    place = order.index(me.key) + 1
    seeds = table.seeds(me.conference)
    week = nfl_season.weeks_played(conn, view.season)
    regular = [r for r in games if r.kind == "regular"]
    bye = sorted(set(range(1, nfl_calendar(view.season).weeks + 1))
                 - {int(r.week) for r in regular})
    hurt = [{"player": {"id": int(r.id), "name": f"{r.first_name} {r.last_name}",
                        "position": r.position}, "overall": int(r.overall),
             "injury": r.injury, "injury_weeks": int(r.injury_weeks)}
            for r in conn.execute(
                select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
                       player.c.overall, nfl_player_state.c.injury,
                       nfl_player_state.c.injury_weeks)
                .join(nfl_player_state, nfl_player_state.c.player_id == player.c.id)
                .where(player.c.team_id == me.id, player.c.status == "active",
                       nfl_player_state.c.injury_weeks > 0)
                .order_by(player.c.overall.desc(), player.c.id))]
    stops = _pending(conn, view.meta)
    return {
        "season": view.season, "phase": view.meta.phase, "week": view.meta.week,
        "team": view.side(me, None),
        "place": f"{PLACES[place]} in the {me.division}" if started else None,
        "power": None if rank is None else {"rank": rank["rank"], "previous": rank["previous"]},
        "seed": seeds.index(me.key) + 1 if seeded and me.key in seeds else None,
        "seeds_final": bool(view.state and view.state.seeds),
        "clinched": clinched.get(me.key),
        "bye_week": bye[0] if len(bye) == 1 else None,
        "weeks_played": len(week),
        "division": {"name": me.division, "rows": [_row(view, table, k, clinched)
                                                   for k in order]},
        "recent": [view.line(r) for r in [r for r in games if r.status == "final"]
                   [-cfg.recent:]][::-1],
        "upcoming": [view.line(r) for r in [r for r in games if r.status == "scheduled"][:4]],
        "injuries": hurt,
        "leaders": _team_leaders(conn, view, me),
        "staff": coaches.staff_view(conn, me.id)["coaches"],
        "office": [{"key": s.key, "label": s.label, "day": s.day.isoformat(), "page": s.page}
                   for s in stops],
        "key_dates": [d for d in key_dates(view.season) if d["end"] >= view.meta.game_date][:4],
    }


def _pending(conn: Connection, meta: CareerMeta) -> list[Any]:
    from cfbcoach.nfl import user_stops

    return user_stops.pending(conn, meta, date.fromisoformat(meta.game_date))


# --- The calendar ---------------------------------------------------------------------------------


def key_dates(season: int) -> list[dict[str, Any]]:
    """The NFL's year for its coach, in order (CalendarOut's KeyDate)."""
    cal = nfl_calendar(season)
    d = cal.dates
    out: list[dict[str, Any]] = []

    def add(key: str, label: str, kind: str, start: date, end: date | None = None) -> None:
        out.append({"key": key, "label": label, "kind": kind, "start": start.isoformat(),
                    "end": (end or start).isoformat()})

    add("cutdown", "Rosters cut to 53", "season", d["final_cutdown"])
    add("kickoff", "NFL season kicks off", "season", cal.kickoff)
    add("trade-deadline", "Trade deadline", "portal", d["trade_deadline"])
    add("last-week", "Regular season ends", "season", cal.last_regular)
    add("all-pro", "All-Pro teams", "awards", cal.all_pro)
    for r in cal.rounds[:-1]:
        name = "Conference championships" if r.key == "conference" else r.name
        add(r.key, name, "postseason", r.days[0], r.days[-1])
    add("honors", "NFL Honors", "awards", cal.honors)
    add("super-bowl", cal.super_bowl_name, "bowls", cal.super_bowl)
    add("franchise-tag", "Franchise tag window", "recruiting", d["franchise_tag_opens"],
        d["franchise_tag_closes"])
    add("free-agency", "Free agency opens", "recruiting", d["free_agency"])
    add("draft", "NFL Draft", "draft", d["draft_opens"], d["draft_closes"])
    add("rollover", "Next season starts", "season", date(season + 1, 7, 1))
    return sorted(out, key=lambda e: (e["start"], e["end"]))


def calendar(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """CalendarOut for an NFL user: his club's games and the NFL's key dates, with college
    football's big days."""
    from cfbcoach.career.pro_loop import game_day_game, last_stop

    view = NflView(conn, season)
    meta = view.meta
    me = _club(conn, view)
    current = view.season == meta.season
    cal = nfl_calendar(view.season)
    college = calendar_of(meta, view.season)
    lines = [view.line(r) for r in _his_games(view, me)]
    dates = key_dates(view.season)
    dates += [{"key": "college-kickoff", "label": "College football kicks off", "kind": "poll",
               "start": college.weeks[0].saturday.isoformat(),
               "end": college.weeks[0].saturday.isoformat()},
              {"key": "cfp-final", "label": "College football's title game", "kind": "cfp",
               "start": college.cfp_rounds[-1].days[-1].isoformat(),
               "end": college.cfp_rounds[-1].days[-1].isoformat()}]
    dates.sort(key=lambda e: (e["start"], e["end"]))
    stop = last_stop(conn, meta)[0] if current else None
    targets: list[dict[str, Any]] = []
    if stop is not None:
        today = meta.game_date
        ahead = [x["date"] for x in lines if x["status"] == "scheduled" and x["date"] > today]
        wanted = [("next-game", "My next game day", ahead[0] if ahead else None),
                  ("kickoff", "Week 1", (cal.kickoff - timedelta(days=1)).isoformat()),
                  ("trade-deadline", "Trade deadline", cal.dates["trade_deadline"].isoformat()),
                  ("playoffs", "The playoffs", cal.rounds[0].days[0].isoformat()),
                  ("super-bowl", cal.super_bowl_name, cal.super_bowl.isoformat()),
                  ("free-agency", "Free agency", cal.dates["free_agency"].isoformat()),
                  ("draft", "The NFL Draft", cal.dates["draft_opens"].isoformat())]
        targets = sorted(({"key": k, "label": label, "date": d} for k, label, d in wanted
                          if d is not None and today < d <= stop.isoformat()),
                         key=lambda t: (t["date"], t["key"]))
    return {"season": view.season, "today": meta.game_date, "phase": meta.phase,
            "start": date(view.season, 7, 1).isoformat(),
            "end": date(view.season + 1, 7, 1).isoformat(),
            "last_stop": stop.isoformat() if stop is not None else None,
            "game_day": game_day_game(conn, meta) if current else None,
            "games": lines, "dates": dates, "targets": targets}


# --- The season in brief --------------------------------------------------------------------------


def season_summary(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """SeasonSummaryOut for an NFL user: his club's season, its division, the Super Bowl and the
    division winners."""
    view = NflView(conn, season)
    me = _club(conn, view)
    table = view.standings()
    clinched = view.state.clinched if view.state is not None else {}
    record = table.records[me.key]
    place = table.division_order(me.division).index(me.key) + 1
    over = bool(view.state and view.state.done)
    seed = view.seeds().get(me.key)
    lines = [f"{record.overall.text()} ({record.division.text()} in the division), "
             f"{PLACES[place]} in the {me.division}" + (f", the No. {seed} seed" if seed else "")
             + "."]
    results = []
    for r in _his_games(view, me):
        if r.kind != "playoff" or r.status != "final":
            continue
        home = r.home_id == me.id
        ours, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        other = view.teams.by_id[r.away_id if home else r.home_id]
        results.append(f"{'Won' if ours > theirs else 'Lost'} the {r.name} {ours}-{theirs} "
                       f"{'over' if ours > theirs else 'to'} the {other.nickname}")
    if results:
        lines.append("; ".join(results) + ".")
    elif view.seeds():
        lines.append("No playoffs this season." if seed is None else "In the playoffs.")
    champ = conn.execute(select(champion.c.team_id).where(
        champion.c.season == view.season, champion.c.kind == nfl_season.NEWS_KIND)).scalar()
    title = None if champ is None else view.teams.by_id[int(champ)]
    if title is not None and title.id == me.id:
        lines.append("Super Bowl champions!")
    order = [view.teams.by_key[k] for k in table.division_order(me.division)]
    ids = [t.id for t in order]
    stories = [{"date": n.date, "kind": n.kind, "headline": n.headline} for n in conn.execute(
        select(news.c.date, news.c.kind, news.c.headline).where(
            news.c.season == view.season, news.c.kind == nfl_season.NEWS_KIND,
            news.c.team_id.in_(ids)).order_by(news.c.id.desc()).limit(5))]
    rows = []
    for t in order:
        row = _row(view, table, t.key, clinched)
        div = table.records[t.key].division
        rows.append({"team": view.side(t, None), "conf_w": div.w, "conf_l": div.l, "w": row["w"],
                     "l": row["l"], "t": row["t"], "pf": row["pf"], "pa": row["pa"],
                     "streak": row["streak"], "division": None})
    winners = [(d, view.teams.by_key[table.division_order(d)[0]])
               for d in view.teams.divisions if view.seeds()]
    final = next((r for r in view.games(nfl_game.c.round == "super-bowl")), None)
    name = nfl_calendar(view.season).super_bowl_name
    return {
        "season": view.season, "over": over, "league": "nfl", "team": view.side(me, None),
        "lines": lines,
        "conference": {"name": me.division, "summary":
                       f"The {order[0].nickname} won the {me.division}"
                       + (f"; you finished {PLACES[place]}" if order[0].id != me.id else ""),
                       "champion": order[0].brief(), "place": place, "top": rows,
                       "news": stories},
        "national": {"summary": f"The {title.name} won {name}" if title is not None
                     else f"{name} is still to be played",
                     "champion": None if title is None else title.brief(), "cfp": None,
                     "final": None if final is None else view.line(final),
                     "top10": [view.side(view.teams.by_key[r["team"]["key"]], None)
                               for r in power(view)[:10]]},
        "champions": {"summary": f"{len(winners)} division winners",
                      "teams": [{"conference": d, "team": t.brief()} for d, t in winners]},
    }
