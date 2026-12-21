"""The season's awards (M9): the Heisman and its vote, the national position awards, Coach of the
Year and the Broyles, conference players of the year, and All-America and all-conference teams.
Also the Heisman watch, from the stats so far.

A player's score at his position mixes his production (season stats, in yards, history.yaml) and
his overall rating, each as standard deviations of the position's pool (every FBS player at the
position), with his team's success and a little narrative (a stream per player and season). The
Heisman scores production across positions (quarterbacks and backs weigh most) and leans harder on
winning; 870 voters then each rank three, as voters do, from their own noisy view.

The honours come on their real days in December (the season calendar): the national awards,
coaches' awards, All-America and all-conference teams and conference players of the year on the
awards show's day (``award_honours``), the Heisman two days later (``award_heisman``). Like the
real voters, every vote (and the watch) counts the regular season and the conference title games
only: bowls and the playoff come after.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import fmean, pstdev
from typing import Any

from sqlalchemy import Connection, and_, func, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.history.config import AwardsDef, HistoryDef, load_history
from cfbcoach.history.stats import flat, line_text, production, season_flats
from cfbcoach.history.tables import all_team, award
from cfbcoach.persistence.schema import game, player, poll, staff

VOTED_KINDS = ("regular", "title")  # the games the votes count
OFFENSE = ("QB", "RB", "WR", "TE")
DEFENSE = ("EDGE", "DT", "LB", "CB", "S")


@dataclass
class Candidate:
    id: int
    key: str
    first_name: str
    last_name: str
    position: str
    team_id: int
    overall: int
    games: int
    stats: dict[str, float]
    prod: float
    team_term: float = 0.0
    score: float = 0.0  # at his position
    heisman: float = 0.0
    rating_score: float = 0.0  # the rating and team only (linemen of every kind compare)
    line: str = ""
    extra: dict[str, float] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


def team_records(conn: Connection, season: int, kinds: Sequence[str] | None = None
                 ) -> dict[int, tuple[int, int]]:
    """Every team's wins and losses so far this season (every kind of game, or ``kinds``)."""
    out: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    query = select(game.c.home_id, game.c.away_id, game.c.home_score, game.c.away_score).where(
        game.c.season == season, game.c.status == "final")
    if kinds is not None:
        query = query.where(game.c.kind.in_(kinds))
    for r in conn.execute(query):
        home_won = r.home_score > r.away_score
        out[int(r.home_id)][0 if home_won else 1] += 1
        out[int(r.away_id)][1 if home_won else 0] += 1
    return {k: (v[0], v[1]) for k, v in out.items()}


def ap_ranks(conn: Connection, season: int, *, preseason: bool = False) -> dict[int, int]:
    """Team ids to their AP rank: the latest poll (or the preseason one)."""
    week = 0 if preseason else conn.execute(select(func.max(poll.c.week)).where(
        poll.c.season == season, poll.c.poll == "ap")).scalar()
    if week is None:
        return {}
    return {int(t): int(r) for t, r in conn.execute(select(poll.c.team_id, poll.c.rank).where(
        poll.c.season == season, poll.c.poll == "ap", poll.c.week == week,
        poll.c.rank.is_not(None)))}


def _team_term(cfg: AwardsDef, record: tuple[int, int], ap: int | None) -> float:
    w, l_ = record
    term = cfg.team.win * (w - l_) / 2  # a win above .500 at twelve games is a win above six
    if ap is not None:
        term += cfg.team.ap * max(0, 26 - ap) / 25
    return term


def _z(values: Sequence[float]) -> list[float]:
    if len(values) < 2:
        return [0.0 for _ in values]
    mu, sd = fmean(values), pstdev(values)
    return [(v - mu) / sd if sd > 0 else 0.0 for v in values]


def candidates(conn: Connection, meta: CareerMeta, teams: Teams,
               cfg: HistoryDef | None = None, *, watch: bool = False) -> list[Candidate]:
    """Every FBS player with his season so far, scored at his position and for the Heisman.
    ``watch`` (the Heisman watch): only the Heisman scores of those who have played are worked
    out (the same values; the position scores and the others' stories are left out)."""
    cfg = cfg or load_history()
    a = cfg.awards
    fbs = {t.id for t in teams.by_key.values() if t.level == "FBS"}
    flats, games, line_team = season_flats(conn, meta.season, VOTED_KINDS)
    records = team_records(conn, meta.season, VOTED_KINDS)
    ap = ap_ranks(conn, meta.season)
    zero = flat({})
    nothing = production(zero, a)
    terms: dict[int, float] = {}
    out: list[Candidate] = []
    for r in conn.execute(select(player.c.id, player.c.key, player.c.first_name,
                                 player.c.last_name, player.c.position, player.c.team_id,
                                 player.c.overall).where(player.c.status == "active",
                                                         player.c.team_id.in_(fbs))):
        pid = int(r.id)
        tid = line_team.get(pid, int(r.team_id))
        if tid not in fbs:
            continue
        kept = flats.get(pid)
        f = dict(kept if kept is not None else zero)
        term = terms.get(tid)
        if term is None:
            term = terms[tid] = _team_term(a, records.get(tid, (0, 0)), ap.get(tid))
        c = Candidate(pid, r.key, r.first_name, r.last_name, r.position, tid, int(r.overall),
                      games[pid], f, production(f, a) if kept is not None else nothing, term)
        if not watch:  # the watch writes only its leaders' lines (watch_list)
            c.line = line_text(c.position, f)
        out.append(c)
    by_pos: dict[str, list[Candidate]] = defaultdict(list)
    for c in out if not watch else ():
        by_pos[c.position].append(c)
    for pos, group in by_pos.items():
        w = a.weights.get(pos)
        if w is None:
            continue
        zp, zr = _z([c.prod for c in group]), _z([float(c.overall) for c in group])
        for c, p, q in zip(group, zp, zr, strict=True):
            story = normal(derive_random(meta.seed, "award-story", meta.season, c.key), 0, a.noise)
            c.score = w.production * p + w.rating * q + a.team.weight * c.team_term + story
            c.rating_score = q + a.team.weight * c.team_term + story
    h = a.heisman
    hv = [c.prod * h.position.get(c.position, h.position.get("default", 0.3))
          if c.games >= a.min_games or meta.phase in ("preseason", "regular") else 0.0
          for c in out]
    stories = _stories(meta, "heisman-story", a.noise)
    for c, z in zip(out, _z(hv), strict=True):
        if watch and c.games <= 0:
            continue
        told = stories.get(c.key)
        if told is None:
            told = stories[c.key] = normal(derive_random(
                meta.seed, "heisman-story", meta.season, c.key), 0, a.noise)
        tier = h.tier.get(teams.by_id[c.team_id].tier, 0.0)
        c.heisman = z + h.team_weight * c.team_term + tier + told
    return out


_STORIES: dict[tuple[int, int, str, float], dict[str, float]] = {}


def _stories(meta: CareerMeta, stream: str, noise: float) -> dict[str, float]:
    """Each player's narrative draw for the season (a stream per player, so the same whenever
    it's drawn), kept for the current career's season only."""
    key = (meta.seed, meta.season, stream, noise)
    if key not in _STORIES:
        _STORIES.clear()
        _STORIES[key] = {}
    return _STORIES[key]


def heisman_vote(meta: CareerMeta, pool: Sequence[Candidate], cfg: AwardsDef
                 ) -> list[tuple[Candidate, int, int]]:
    """The vote: (candidate, points, first-place votes), best first. Each voter ranks three
    from his own view of the leading candidates (3, 2 and 1 points)."""
    h = cfg.heisman
    ballot = sorted(pool, key=lambda c: (-c.heisman, c.id))[:h.candidates]
    rng = derive_random(meta.seed, "heisman-vote", meta.season)
    points: dict[int, int] = defaultdict(int)
    firsts: dict[int, int] = defaultdict(int)
    for _ in range(h.voters):
        view = sorted(ballot, key=lambda c: -(c.heisman + normal(rng, 0, h.voter_noise)))
        for place, c in enumerate(view[:3]):
            points[c.id] += 3 - place
        firsts[view[0].id] += 1
    ranked = sorted(ballot, key=lambda c: (-points[c.id], -firsts[c.id], c.id))
    return [(c, points[c.id], firsts[c.id]) for c in ranked if points[c.id] > 0][:h.shown]


def _pick(pool: Iterable[Candidate], meta: CareerMeta, key: str, score: str | None,
          noise: float) -> list[Candidate]:
    """An award's order: the score it goes by, with its own voters' view."""
    def value(c: Candidate) -> float:
        base = {"heisman": c.heisman, "rating": c.rating_score}.get(score or "", c.score)
        rng = derive_random(meta.seed, "award", key, meta.season, c.key)
        return base + normal(rng, 0, noise)
    return sorted(pool, key=lambda c: (-value(c), c.id))


def all_teams(pool: Sequence[Candidate], slots: Mapping[str, int], teams_n: int
              ) -> list[tuple[int, str, int, Candidate]]:
    """AP-style teams: (team number, slot, place, player). A player is on one slot at most; the
    returner comes last, from the best return men left."""
    chosen: set[int] = set()
    out: list[tuple[int, str, int, Candidate]] = []
    for slot, n in slots.items():
        if slot == "RET":
            group = sorted((c for c in pool if c.id not in chosen
                            and c.stats["kr_yds"] + c.stats["pr_yds"] > 0),
                           key=lambda c: (-(c.stats["kr_yds"] * 0.5 + c.stats["pr_yds"]
                                            + 60 * c.stats["ret_td"]), c.id))
        else:
            group = sorted((c for c in pool if c.position == slot and c.id not in chosen),
                           key=lambda c: (-c.score, c.id))
        for i, c in enumerate(group[:n * teams_n]):
            chosen.add(c.id)
            out.append((i // n + 1, slot, i % n + 1, c))
    return out


def _coach_rows(conn: Connection, fbs: set[int], roles: Sequence[str]) -> list[Any]:
    return list(conn.execute(select(staff.c.id, staff.c.key, staff.c.first_name, staff.c.last_name,
                                    staff.c.team_id, staff.c.role, staff.c.play_calling)
                             .where(and_(staff.c.status == "active", staff.c.role.in_(roles),
                                         staff.c.team_id.in_(fbs)))))


def _row(meta: CareerMeta, name: str, rank: int, c: Candidate | None = None,
         **extra: Any) -> dict[str, Any]:
    return {"season": meta.season, "award": name, "conference": extra.pop("conference", ""),
            "rank": rank, "player_id": c.id if c else None, "staff_id": None,
            "team_id": c.team_id if c else None, "points": None, "first_place": None,
            "finalist": False, "line": c.line if c else None, **extra}


def given(conn: Connection, season: int, heisman: bool) -> bool:
    """Whether the season's Heisman (``heisman``) or its other honours have been given."""
    which = award.c.award == "heisman" if heisman else award.c.award != "heisman"
    return conn.execute(select(award.c.id).where(award.c.season == season, which)
                        .limit(1)).first() is not None


def award_heisman(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                  stamp: str) -> None:
    """The Heisman vote (the Saturday after the conference championship games), and news."""
    cfg = load_history()
    a = cfg.awards
    pool = candidates(conn, meta, teams, cfg)
    played = [c for c in pool if c.games >= a.min_games]
    conn.execute(award.delete().where(award.c.season == meta.season,
                                      award.c.award == "heisman"))
    vote = heisman_vote(meta, played or pool, a)
    finalists = {c.id for c, _, _ in vote[:a.heisman.finalists]}
    rows = [_row(meta, "heisman", i + 1, c, points=pts, first_place=first,
                 finalist=c.id in finalists) for i, (c, pts, first) in enumerate(vote)]
    if rows:
        conn.execute(award.insert(), rows)
    if vote:
        hw = vote[0][0]
        t = teams.by_id[hw.team_id]
        desk.post(stamp, "award", t, f"{t.school}'s {hw.name} wins the Heisman Trophy",
                  f"The {hw.position} ({hw.line}) won the vote with {vote[0][1]:,} points; "
                  f"{', '.join(c.name for c, _, _ in vote[1:a.heisman.finalists])} were the other "
                  f"finalists.")


def award_honours(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                  stamp: str) -> None:
    """The season's other honours (the awards show's week in December): the national position
    awards, Coach of the Year and the Broyles, conference players of the year, the All-America
    and all-conference teams, and news."""
    cfg = load_history()
    a = cfg.awards
    pool = [c for c in candidates(conn, meta, teams, cfg)]
    played = [c for c in pool if c.games >= a.min_games]
    conn.execute(award.delete().where(award.c.season == meta.season,
                                      award.c.award != "heisman"))
    conn.execute(all_team.delete().where(all_team.c.season == meta.season))
    rows: list[dict[str, Any]] = []
    user = teams.by_key[meta.team]

    def row(name: str, rank: int, c: Candidate | None = None, **extra: Any) -> dict[str, Any]:
        return _row(meta, name, rank, c, **extra)

    winners: dict[str, Candidate] = {}
    for d in a.list:
        if not d.positions or d.key == "heisman":
            continue
        # Those who played a season at the positions; linemen have no lines, so all of them.
        group = [c for c in played if c.position in d.positions] \
            or [c for c in pool if c.position in d.positions]
        order = _pick(group, meta, d.key, d.score, a.noise)
        for i, c in enumerate(order[:1 + a.finalists]):
            rows.append(row(d.key, i + 1, c, finalist=True))
        if order:
            winners[d.key] = order[0]

    fbs = {t.id for t in teams.by_key.values() if t.level == "FBS"}
    records = team_records(conn, meta.season, VOTED_KINDS)
    final_ap = ap_ranks(conn, meta.season)
    pre_ap = ap_ranks(conn, meta.season, preseason=True)
    coach = a.coach

    def expected(tid: int) -> float:
        r = pre_ap.get(tid)
        if r is not None:
            return coach.expected_ranked[0] - coach.expected_ranked[1] * r
        return coach.expected_unranked[0] + coach.expected_unranked[1] * teams.by_id[tid].prestige

    def coach_value(r: Any, key: str, value: float) -> float:
        return value + normal(derive_random(meta.seed, "award", key, meta.season, r.key), 0, 0.3)

    heads = _coach_rows(conn, fbs, ("HC",))
    cy = sorted(heads, key=lambda r: (-coach_value(r, "coach_of_the_year", records.get(
        r.team_id, (0, 0))[0] - expected(r.team_id) + a.team.ap * max(
            0, 26 - final_ap.get(r.team_id, 26)) / 25), r.id))
    assistants = _coach_rows(conn, fbs, ("OC", "DC"))

    def assistant(r: Any) -> float:
        team_term = _team_term(a, records.get(r.team_id, (0, 0)), final_ap.get(r.team_id))
        return coach_value(r, "broyles", (r.play_calling - 50) / 10 + 2 * team_term)

    br = sorted(assistants, key=lambda r: (-assistant(r), r.id))
    for key, coaches in (("coach_of_the_year", cy), ("broyles", br)):
        for i, hc in enumerate(coaches[:1 + a.finalists]):
            won, lost = records.get(hc.team_id, (0, 0))
            rows.append({"season": meta.season, "award": key, "conference": "", "rank": i + 1,
                         "player_id": None, "staff_id": int(hc.id), "team_id": int(hc.team_id),
                         "points": None, "first_place": None, "finalist": True,
                         "line": f"{hc.role} · {won}-{lost}" if key == "broyles"
                         else f"{won}-{lost}"})

    # Conference players of the year and all-conference teams.
    by_conf: dict[str, list[Candidate]] = defaultdict(list)
    for c in pool:
        t = teams.by_id[c.team_id]
        if t.tier != "IND":
            by_conf[t.conference].append(c)
    team_rows: list[dict[str, Any]] = []
    for conf, group in sorted(by_conf.items()):
        regular = [c for c in group if c.games >= a.min_games] or group
        for side, positions in (("poy-offense", OFFENSE), ("poy-defense", DEFENSE)):
            order = sorted((c for c in regular if c.position in positions),
                           key=lambda c: (-(c.score + 0.5 * c.team_term), c.id))
            if order:
                rows.append(row(side, 1, order[0], conference=conf))
        conference_teams = all_teams(group, cfg.all_teams.slots, cfg.all_teams.all_conference)
        for no, slot, place, c in conference_teams:
            team_rows.append({"season": meta.season, "scope": conf, "team_no": no, "slot": slot,
                              "place": place, "player_id": c.id, "team_id": c.team_id,
                              "line": c.line})
    for no, slot, place, c in all_teams(pool, cfg.all_teams.slots, cfg.all_teams.all_america):
        team_rows.append({"season": meta.season, "scope": "all-america", "team_no": no,
                          "slot": slot, "place": place, "player_id": c.id, "team_id": c.team_id,
                          "line": c.line})
    if rows:
        conn.execute(award.insert(), rows)
    if team_rows:
        conn.execute(all_team.insert(), team_rows)

    mine = [(d.name, winners[d.key]) for d in a.list if d.key in winners
            and d.key != "heisman" and winners[d.key].team_id == user.id]
    aa = [c for no, _, _, c in all_teams(pool, cfg.all_teams.slots, cfg.all_teams.all_america)
          if c.team_id == user.id and no == 1]
    if mine or aa:
        parts = [f"{c.name} won the {name}" for name, c in mine]
        if aa:
            parts.append(f"{', '.join(c.name for c in aa)} made the All-America first team")
        desk.post(stamp, "award", user, f"Awards for {user.school}", "; ".join(parts) + ".")


def watch_list(conn: Connection, meta: CareerMeta, teams: Teams, n: int = 10
               ) -> list[Candidate]:
    """The Heisman watch: the leading candidates on the stats so far."""
    pool = [c for c in candidates(conn, meta, teams, watch=True) if c.games > 0]
    leaders = sorted(pool, key=lambda c: (-c.heisman, c.id))[:n]
    for c in leaders:
        c.line = line_text(c.position, c.stats)
    return leaders
