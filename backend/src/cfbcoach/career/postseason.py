"""The postseason in a career (M5), on the pure logic of ``cfbcoach.postseason``: the FCS field,
conference title games, the CFP field and the bowls on selection day, the brackets as their games
are decided, and the season's end (champions, team seasons, the final polls).

Each step runs on its date, from the loop (career/loop.py). The steps done, and what each bracket
was drawn from (the ranking, the champions and the format), are kept in the ``game_meta`` row
``postseason-<season>``, so a bracket is drawn again the same way whenever it's needed (past
seasons' too) and its results are read back from ``game`` rows. Postseason games are ``game``
rows like any other, of kind ``title``, ``cfp``, ``bowl`` or ``fcs_playoff``, keyed
"2026-cfp-quarterfinals-2", "2026-title-sec", "2026-bowl-rose", "2026-fcs-final-1" or
"2026-celebration-bowl".
"""

import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, cast

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.polls import latest_week, season_results, store_ranking
from cfbcoach.career.teams import Teams, priors
from cfbcoach.core.rng import derive_seed
from cfbcoach.defs.postseason import PostseasonDefs, load_postseason
from cfbcoach.defs.season import load_season_config
from cfbcoach.defs.world import Tier
from cfbcoach.history import hooks as history_hooks
from cfbcoach.persistence.schema import champion, game, game_meta, poll, team, team_season
from cfbcoach.postseason.bowls import select_bowls
from cfbcoach.postseason.bracket import Bracket
from cfbcoach.postseason.bracket import Game as BracketGame
from cfbcoach.postseason.bracket import advance as advance_bracket
from cfbcoach.postseason.cfp import Champion, Playoff, build_playoff, selection_day
from cfbcoach.postseason.fcs_playoff import FcsPostseason, build_fcs_playoff
from cfbcoach.postseason.title_games import title_games
from cfbcoach.season.calendar import SeasonCalendar
from cfbcoach.season.rankings import committee_rankings, power_ratings, resume_points
from cfbcoach.season.results import GameResult
from cfbcoach.season.standings import conference_standings, title_game_teams

STATE_KEY = "postseason"  # the row is "postseason-<season>", one a season
CFP_FORMATS = {"auto": None, "12": "twelve-team", "24": "twenty-four-team"}


@dataclass
class PostseasonState:
    season: int
    fcs: dict[str, Any] | None = None  # {"ranking": [...], "champions": {conference: team}}
    titles: bool = False
    cfp: dict[str, Any] | None = None  # {"ranking": [...], "champions": [[team, conf, tier]]}
    bowls: bool = False
    tick_week: int | None = None  # the last week injury clocks dropped for
    done: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def college_phase(conn: Connection, meta: CareerMeta) -> str:
    """Where college football's season is: ``meta.phase``, except for an NFL user, whose meta has
    the NFL's (career/pro_loop.py)."""
    if meta.league == "ncaa":
        return meta.phase
    if read_state(conn, meta.season).done:
        return "offseason"
    left = conn.execute(select(game.c.id).where(
        game.c.season == meta.season, game.c.kind == "regular", game.c.status == "scheduled")
        .limit(1)).first()
    return "regular" if left is not None else "postseason"


def read_state(conn: Connection, season: int) -> PostseasonState:
    key = f"{STATE_KEY}-{season}"
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == key)).scalar()
    return PostseasonState(**json.loads(raw)) if raw else PostseasonState(season)


def write_state(conn: Connection, state: PostseasonState) -> None:
    key = f"{STATE_KEY}-{state.season}"
    conn.execute(game_meta.delete().where(game_meta.c.key == key))
    conn.execute(game_meta.insert(), [{"key": key, "value": json.dumps(state.__dict__)}])


def cfp_override(meta: CareerMeta) -> str | None:
    """The CFP format the career's setting asks for (None: the season's own)."""
    return CFP_FORMATS[meta.settings.cfp_format]


# --- Dates ------------------------------------------------------------------------------------


def fcs_selection_date(calendar: SeasonCalendar) -> date:
    return calendar.week(calendar.fcs_last_week).saturday + timedelta(days=1)


def title_setup_date(calendar: SeasonCalendar) -> date:
    """The day after the regular season's last week: conference standings are final."""
    return calendar.last_week.saturday + timedelta(days=1)


def cfp_selection_date(meta: CareerMeta) -> date:
    return selection_day(load_postseason(), meta.season, cfp_override(meta))


# --- Standings and champions --------------------------------------------------------------------


@dataclass(frozen=True)
class Season:
    """What the postseason reads about the season so far."""

    teams: Teams
    results: list[GameResult]
    power: dict[str, float]
    seed: int
    year: int

    def standings(self, conference: str) -> list[str]:
        """A conference's teams in standings order (divisions: the winners first, better first)."""
        members = [t.key for t in self.teams.members(conference)]
        rule = load_season_config().scheduling.conference_rules(self.year).get(conference)
        divisions = rule.divisions if rule is not None and rule.games > 0 else None
        draw = derive_seed(self.seed, "standings", self.year, conference)
        rows = conference_standings(members, self.results, divisions=divisions,
                                    ratings=self.power, draw_seed=draw)
        order = [r.team for r in rows]
        if divisions is not None and len(divisions) == 2:
            first, second = title_game_teams(members, self.results, divisions=divisions,
                                             ratings=self.power, draw_seed=draw)
            return [first, second, *[t for t in order if t not in (first, second)]]
        return order

    def records(self) -> dict[str, tuple[int, int]]:
        out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in self.results:
            out[r.winner][0] += 1
            out[r.loser][1] += 1
        return {k: (v[0], v[1]) for k, v in out.items()}


def season_view(conn: Connection, meta: CareerMeta, teams: Teams) -> Season:
    results = season_results(conn, meta.season, teams)
    power = power_ratings(priors(teams), results, load_season_config().rankings.power)
    return Season(teams, results, power, meta.seed, meta.season)


def conference_champions(conn: Connection, view: Season) -> dict[str, str]:
    """Every conference's champion so far: its title game's winner once played, else its
    standings leader."""
    won = {r.key.rsplit("-title-", 1)[1]: (r.home_id if r.home_score > r.away_score
                                           else r.away_id)
           for r in conn.execute(select(game).where(
               game.c.season == view.year, game.c.kind == "title", game.c.status == "final"))}
    out: dict[str, str] = {}
    for conf, tier in view.teams.conference_tiers.items():
        if tier == "IND" or not view.teams.members(conf):
            continue
        if conf in won:
            out[conf] = view.teams.by_id[won[conf]].key
        elif load_season_config().scheduling.conference_rules(view.year)[conf].games > 0:
            out[conf] = view.standings(conf)[0]
    return out


# --- Storing postseason games -------------------------------------------------------------------


def _insert_game(conn: Connection, teams: Teams, *, key: str, season: int, day: date,
                 kind: str, name: str | None, home: str, away: str, neutral: bool,
                 site: str | None, calendar: SeasonCalendar) -> None:
    conn.execute(game.insert(), [{
        "key": key, "season": season, "week": calendar.week_number(day), "date": day.isoformat(),
        "kind": kind, "name": name, "home_id": teams.by_key[home].id,
        "away_id": teams.by_key[away].id, "neutral": neutral, "conference_game": False,
        "site": site, "status": "scheduled", "overtimes": 0}])


def _site_text(stadium: str | None, city: str | None, state: str | None) -> str | None:
    parts = [p for p in (stadium, ", ".join(x for x in (city, state) if x) or None) if p]
    return ", ".join(parts) or None


def _store_bracket_games(conn: Connection, teams: Teams, bracket: Bracket, *, prefix: str,
                         kind: str, names: Mapping[str, str], season: int,
                         calendar: SeasonCalendar) -> list[BracketGame]:
    """Rows for the bracket's games whose teams are both known and that aren't stored yet."""
    known: set[str] = set(conn.execute(select(game.c.key)
                                       .where(game.c.key.like(f"{prefix}%"))).scalars())
    made = []
    for g in bracket.games:
        key = f"{prefix}{g.key}"
        if key in known or g.teams[0] is None or g.teams[1] is None:
            continue
        site = g.site
        if site.kind == "campus":
            host = site.host or g.teams[0]
            away = g.teams[1] if host == g.teams[0] else g.teams[0]
            home, neutral, where = host, False, None
        else:
            home, away, neutral = g.teams[0], g.teams[1], True
            where = _site_text(site.stadium, site.city, site.state)
        name = site.name if site.kind == "bowl" and site.name else names.get(g.round, g.round)
        assert home is not None and away is not None
        _insert_game(conn, teams, key=key, season=season, day=g.date, kind=kind, name=name,
                     home=home, away=away, neutral=neutral, site=where, calendar=calendar)
        made.append(g)
    return made


def _results(conn: Connection, prefix: str, teams: Teams) -> dict[str, str]:
    """Decided bracket games: the bracket's game key to the winner's key."""
    return {r.key[len(prefix):]: teams.by_id[r.home_id if r.home_score > r.away_score
                                             else r.away_id].key
            for r in conn.execute(select(game).where(game.c.key.like(f"{prefix}%"),
                                                     game.c.status == "final"))}


# --- The steps ---------------------------------------------------------------------------------


def fcs_ranking(view: Season) -> list[str]:
    """The FCS teams, best first: power rating plus what their results earned."""
    params = load_season_config().rankings.resume
    fcs = [t for t, row in view.teams.by_key.items() if row.level == "FCS"]
    order = sorted(fcs, key=lambda t: (-view.power[t], t))
    ranks = {t: i for i, t in enumerate(order, start=1)}
    value = {t: view.power[t] + resume_points(t, view.results, ranks, (), params) for t in fcs}
    return sorted(fcs, key=lambda t: (-value[t], t))


def fcs_selection(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
                  calendar: SeasonCalendar, desk: NewsDesk) -> None:
    defs = load_postseason()
    view = season_view(conn, meta, teams)
    champions = {c: t for c, t in conference_champions(conn, view).items()
                 if teams.conference_tiers[c] == "FCS"}
    ranking = fcs_ranking(view)
    state.fcs = {"ranking": ranking, "champions": champions}
    playoff = build_fcs_playoff(defs, meta.season, ranking, champions)
    _store_bracket_games(conn, teams, playoff.bracket, prefix=f"{meta.season}-fcs-",
                         kind="fcs_playoff", names=_fcs_names(defs, meta.season),
                         season=meta.season, calendar=calendar)
    bowl = playoff.celebration_bowl
    if bowl is not None:
        _insert_game(conn, teams, key=f"{meta.season}-celebration-bowl", season=meta.season,
                     day=bowl.date, kind="bowl", name=bowl.name, home=bowl.teams[0],
                     away=bowl.teams[1], neutral=True,
                     site=_site_text(bowl.site.stadium, bowl.site.city, bowl.site.state),
                     calendar=calendar)
    desk.post(fcs_selection_date(calendar).isoformat(), "postseason", None,
              f"The {len(playoff.entrants)}-team FCS playoff field is set",
              f"No. 1 seed: {teams.by_key[playoff.entrants[0].team].school}.")


def _fcs_names(defs: PostseasonDefs, season: int) -> dict[str, str]:
    fmt = defs.fcs.format_for(season)
    return {r.key: f"FCS {r.name or r.key.replace('-', ' ').title()}" for r in fmt.rounds}


def fcs_postseason(season: int, state: PostseasonState) -> FcsPostseason | None:
    if state.fcs is None:
        return None
    return build_fcs_playoff(load_postseason(), season, state.fcs["ranking"],
                             state.fcs["champions"])


def fcs_bracket(conn: Connection, season: int, teams: Teams,
                state: PostseasonState) -> Bracket | None:
    playoff = fcs_postseason(season, state)
    if playoff is None:
        return None
    return advance_bracket(playoff.bracket, _results(conn, f"{season}-fcs-", teams))


def title_setup(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
                calendar: SeasonCalendar, desk: NewsDesk) -> None:
    """The conference title games, from the final standings."""
    defs = load_postseason()
    view = season_view(conn, meta, teams)
    standings = {c: view.standings(c) for c, tier in teams.conference_tiers.items()
                 if tier in ("P4", "G6")}
    busy = {(r.home_id, r.date) for r in conn.execute(select(game.c.home_id, game.c.date)
                                                      .where(game.c.season == meta.season))}
    busy |= {(r.away_id, r.date) for r in conn.execute(select(game.c.away_id, game.c.date)
                                                       .where(game.c.season == meta.season))}
    for tg in title_games(defs, meta.season, standings, cfp_format=cfp_override(meta)):
        day = tg.date
        # Army-Navy shares the open week from 2027: a service academy in the American's title
        # game plays it the day before.
        while any((teams.by_key[t].id, day.isoformat()) in busy for t in tg.teams):
            day -= timedelta(days=1)
        first, second = tg.teams
        neutral = tg.site.kind == "neutral"
        home = tg.site.host if not neutral and tg.site.host else first
        away = second if home == first else first
        name = f"{teams.by_key[first].conference_name} Championship"
        _insert_game(conn, teams, key=f"{meta.season}-title-{tg.conference}", season=meta.season,
                     day=day, kind="title", name=name, home=home, away=away, neutral=neutral,
                     site=_site_text(tg.site.stadium, tg.site.city, tg.site.state)
                     if neutral else None, calendar=calendar)
        if meta.team in tg.teams:
            other = second if meta.team == first else first
            desk.post(title_setup_date(calendar).isoformat(), "postseason", teams.by_key[meta.team],
                      f"{meta.school} will play {teams.by_key[other].school} for the {name}",
                      f"The {name} is on {day:%A, %B} {day.day}.")
    state.titles = True


def cfp_selection(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
                  calendar: SeasonCalendar, desk: NewsDesk) -> None:
    """Selection day: the committee's final ranking, the playoff field and bracket, and the
    bowls."""
    defs = load_postseason()
    config = load_season_config()
    view = season_view(conn, meta, teams)
    day = cfp_selection_date(meta)
    champs = conference_champions(conn, view)
    fbs_champs = {c: t for c, t in champs.items() if teams.conference_tiers[c] in ("P4", "G6")}
    week = calendar.week_number(day)
    committee = committee_rankings(priors(teams), view.results, config.rankings,
                                   season=meta.season, week=week,
                                   champions=set(fbs_champs.values()))
    store_ranking(conn, committee, season=meta.season, week=week, teams=teams)
    ranking = [e.team for e in committee.entries]
    champions = [[t, c, teams.conference_tiers[c]] for c, t in sorted(fbs_champs.items())]
    state.cfp = {"ranking": ranking, "champions": champions, "override": cfp_override(meta)}
    playoff = _playoff(conn, meta.season, teams, state)
    names = {r.key: f"CFP {r.name}" for r in defs.cfp.format_for(meta.season,
                                                                 cfp_override(meta)).rounds}
    _store_bracket_games(conn, teams, playoff.bracket, prefix=f"{meta.season}-cfp-", kind="cfp",
                         names=names, season=meta.season, calendar=calendar)

    standings = {c: view.standings(c) for c, tier in teams.conference_tiers.items()
                 if tier in ("P4", "G6", "IND") and teams.members(c)}
    opponents: dict[str, set[str]] = defaultdict(set)
    for r in view.results:
        opponents[r.home].add(r.away)
        opponents[r.away].add(r.home)
    lineup = defs.bowls.lineup_for(meta.season)
    picks = select_bowls(lineup, meta.season, standings=standings,
                         records={k: v for k, v in view.records().items()
                                  if teams.by_key[k].level == "FBS"},
                         ranking=ranking, cfp_teams=playoff.teams, seed=meta.seed,
                         opponents=opponents, locations=_locations(conn))
    venues = {b.key: b for b in lineup.bowls}
    for bowl in picks.games:
        venue = venues[bowl.bowl]
        _insert_game(conn, teams, key=f"{meta.season}-bowl-{bowl.bowl}", season=meta.season,
                     day=bowl.date, kind="bowl", name=bowl.name, home=bowl.teams[0],
                     away=bowl.teams[1], neutral=True,
                     site=_site_text(venue.stadium, venue.city, venue.state), calendar=calendar)
    state.bowls = True
    stamp = day.isoformat()
    user = teams.by_key[meta.team]
    if meta.team in playoff.teams:
        desk.post(stamp, "postseason", user,
                  f"{meta.school} is the No. {playoff.seed(meta.team)} seed in the College "
                  "Football Playoff", f"The {len(playoff.entrants)}-team field is set.")
    else:
        mine = picks.bowl_of(meta.team)
        if mine is not None:
            other = mine.teams[1] if mine.teams[0] == meta.team else mine.teams[0]
            desk.post(stamp, "postseason", user,
                      f"{meta.school} heads to the {mine.name} against "
                      f"{teams.by_key[other].school}", f"The {mine.name} is on "
                      f"{mine.date:%A, %B} {mine.date.day}.")
    top = teams.by_key[playoff.entrants[0].team].school
    desk.post(stamp, "postseason", None, f"{top} is the No. 1 seed in the College Football "
              "Playoff", f"{len(picks.games)} bowls are set as well.")


def _playoff(conn: Connection, season: int, teams: Teams, state: PostseasonState) -> Playoff:
    assert state.cfp is not None
    tiers: dict[str, Tier] = {k: cast(Tier, t.tier) for k, t in teams.by_key.items()
                              if t.level == "FBS"}
    champions = [Champion(t, c, tier) for t, c, tier in state.cfp["champions"]]
    return build_playoff(load_postseason(), season, state.cfp["ranking"], champions,
                         tiers, override=state.cfp.get("override"), locations=_locations(conn))


def cfp_bracket(conn: Connection, season: int, teams: Teams,
                state: PostseasonState) -> tuple[Playoff, Bracket] | None:
    """The playoff and its bracket with the results so far, once the field is chosen."""
    if state.cfp is None:
        return None
    playoff = _playoff(conn, season, teams, state)
    return playoff, advance_bracket(playoff.bracket, _results(conn, f"{season}-cfp-", teams))


def _locations(conn: Connection) -> dict[str, tuple[float, float]]:
    return {r.key: (float(r.latitude), float(r.longitude))
            for r in conn.execute(select(team.c.key, team.c.latitude, team.c.longitude))}


def progress_brackets(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
                      calendar: SeasonCalendar) -> None:
    """Store the next rounds' games whose teams are now known."""
    defs = load_postseason()
    fcs = fcs_bracket(conn, meta.season, teams, state)
    if fcs is not None:
        _store_bracket_games(conn, teams, fcs, prefix=f"{meta.season}-fcs-", kind="fcs_playoff",
                             names=_fcs_names(defs, meta.season), season=meta.season,
                             calendar=calendar)
    cfp = cfp_bracket(conn, meta.season, teams, state)
    if cfp is not None:
        names = {r.key: f"CFP {r.name}" for r in defs.cfp.format_for(meta.season,
                                                                     cfp_override(meta)).rounds}
        _store_bracket_games(conn, teams, cfp[1], prefix=f"{meta.season}-cfp-", kind="cfp",
                             names=names, season=meta.season, calendar=calendar)


def finished(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState) -> bool:
    """The season is over: the CFP has a champion and no game is left to play."""
    cfp = cfp_bracket(conn, meta.season, teams, state)
    if cfp is None or cfp[1].champion is None:
        return False
    left = conn.execute(select(game.c.id).where(game.c.season == meta.season,
                                                game.c.status == "scheduled").limit(1)).first()
    return left is None


def season_end(conn: Connection, meta: CareerMeta, teams: Teams, state: PostseasonState,
               desk: NewsDesk) -> None:
    """Champions and every team's season, written once the last game is played."""
    view = season_view(conn, meta, teams)
    cfp = cfp_bracket(conn, meta.season, teams, state)
    assert cfp is not None and cfp[1].champion is not None
    playoff, bracket = cfp
    assert bracket.champion is not None
    fcs = fcs_bracket(conn, meta.season, teams, state)
    titles = dict(conference_champions(conn, view))
    national = bracket.champion
    kinds: dict[str, str] = {"national": national, **titles}
    if fcs is not None and fcs.champion is not None:
        kinds["fcs"] = fcs.champion
    conn.execute(champion.delete().where(champion.c.season == meta.season,
                                         champion.c.kind != "nfl"))  # the Super Bowl's stays
    conn.execute(champion.insert(), [{"season": meta.season, "kind": k,
                                      "team_id": teams.by_key[t].id}
                                     for k, t in sorted(kinds.items())])

    record: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for r in view.results:
        for t in (r.home, r.away):
            won = r.winner == t
            record[t][0 if won else 1] += 1
            if r.conference:
                record[t][2 if won else 3] += 1
    ap = _final_ranks(conn, meta.season, "ap")
    cfp_ranks = _final_ranks(conn, meta.season, "cfp")
    bowls: dict[str, tuple[str, str]] = {}
    for row in conn.execute(select(game).where(game.c.season == meta.season,
                                               game.c.kind == "bowl")):
        home, away = teams.by_id[row.home_id].key, teams.by_id[row.away_id].key
        bowl_winner = home if row.home_score > row.away_score else away
        for side in (home, away):
            bowls[side] = (str(row.name), "W" if side == bowl_winner else "L")
    out_in: dict[str, str] = {}
    for g in bracket.games:
        if g.winner is None:
            continue
        for entrant in g.teams:
            if entrant is not None and entrant != g.winner:
                out_in[entrant] = g.round
    out_in[national] = "champion"
    champs = set(titles.values())
    conn.execute(team_season.delete().where(team_season.c.season == meta.season))
    rows = []
    for key, info in teams.by_key.items():
        w, l_, cw, cl = record.get(key, [0, 0, 0, 0])
        bowl = bowls.get(key)
        seed = playoff.seed(key) if key in playoff.teams else None
        rows.append({"season": meta.season, "team_id": info.id, "wins": w, "losses": l_,
                     "conf_wins": cw, "conf_losses": cl, "ap_rank": ap.get(key),
                     "cfp_rank": cfp_ranks.get(key), "conference_champion": key in champs,
                     "bowl": bowl[0] if bowl else None, "bowl_result": bowl[1] if bowl else None,
                     "cfp_seed": seed, "cfp_result": out_in.get(key) if seed else None})
    conn.execute(team_season.insert(), rows)
    title = teams.by_key[national]
    final = bracket.final
    loser = final.teams[1] if final.teams[0] == bracket.champion else final.teams[0]
    stamp = final.date.isoformat()
    desk.post(stamp, "champion", title, f"{title.school} wins the national championship",
              f"{title.school} beat {teams.by_key[str(loser)].school} in the final. The "
              f"{meta.season} season is over.")
    history_hooks.at_season_end(conn, meta, teams, desk, stamp)  # M9: draft class, records
    state.done = True


def _final_ranks(conn: Connection, season: int, key: str) -> dict[str, int]:
    week = latest_week(conn, season, key)
    if week is None:
        return {}
    teams = {r.id: r.key for r in conn.execute(select(team.c.id, team.c.key))}
    return {teams[tid]: int(rank) for tid, rank in conn.execute(
        select(poll.c.team_id, poll.c.rank).where(poll.c.season == season, poll.c.poll == key,
                                                  poll.c.week == week,
                                                  poll.c.rank.is_not(None)))}


def mark_ticked(state: PostseasonState, week: int) -> bool:
    """Whether injury clocks should drop for ``week`` (once a week, however many game days)."""
    if state.tick_week is not None and week <= state.tick_week:
        return False
    state.tick_week = week
    return True
