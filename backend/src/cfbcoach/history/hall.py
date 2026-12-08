"""The Hall of Fame (M9). Each rollover inducts a class:

- **players** whose college careers just ended (out of eligibility, drafted, or declared), by
  their awards (the Heisman most), All-America and all-conference teams, and career stats;
- **head coaches** who retired, by their seasons in the career: wins, titles and playoffs. The
  user's coach is judged every year while he coaches, and goes in once his record is enough.

Points are in history.yaml (``hall_of_fame``); ``bar`` of them gets a man in.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Connection, and_, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams
from cfbcoach.history.config import HallDef, load_history
from cfbcoach.history.stats import flat, stored_totals
from cfbcoach.history.tables import all_team, award, hall_of_fame
from cfbcoach.persistence.schema import (
    champion,
    player,
    player_season_stat,
    staff,
    staff_history,
    team_season,
)

STAT_WORDS = {"pass_yds": "passing yards", "rush_yds": "rushing yards",
              "rec_yds": "receiving yards", "tkl": "tackles", "sacks": "sacks",
              "def_int": "interceptions"}


def _times(n: int, what: str) -> str:
    return what if n == 1 else f"{n}× {what}"


def player_case(conn: Connection, pids: Iterable[int], cfg: HallDef, before: int
                ) -> dict[int, tuple[float, list[str]]]:
    """Each player's points and what earned them."""
    ids = list(pids)
    points: dict[int, float] = defaultdict(float)
    notes: dict[int, list[str]] = defaultdict(list)
    names = {a.key: a.name for a in load_history().awards.list}
    for r in conn.execute(select(award.c.season, award.c.award, award.c.rank, award.c.finalist,
                                 award.c.player_id).where(award.c.player_id.in_(ids))
                          .order_by(award.c.season)):
        pid = int(r.player_id)
        if r.award == "heisman":
            if r.rank == 1:
                points[pid] += cfg.heisman
                notes[pid].append(f"Heisman Trophy {r.season}")
            elif r.finalist:
                points[pid] += cfg.heisman_finalist
                notes[pid].append(f"Heisman finalist {r.season}")
        elif r.rank == 1 and r.award.startswith("poy-"):
            points[pid] += cfg.conference_poy
            side = "offensive" if r.award.endswith("offense") else "defensive"
            notes[pid].append(f"Conference {side} player of the year {r.season}")
        elif r.rank == 1:
            points[pid] += cfg.award
            notes[pid].append(f"{names.get(r.award, r.award)} {r.season}")
    aa: dict[int, Counter[int]] = defaultdict(Counter)
    for r in conn.execute(select(all_team.c.player_id, all_team.c.scope, all_team.c.team_no)
                          .where(all_team.c.player_id.in_(ids))):
        pid = int(r.player_id)
        if r.scope == "all-america":
            points[pid] += cfg.all_america[int(r.team_no) - 1]
            aa[pid][int(r.team_no)] += 1
        elif r.team_no == 1:
            points[pid] += cfg.all_conference
    for pid, teams_ in aa.items():
        if teams_[1]:
            notes[pid].append(_times(teams_[1], "first-team All-American"))
        elif teams_[2] or teams_[3]:
            notes[pid].append(_times(teams_[2] + teams_[3], "All-American"))
    totals = stored_totals(conn, before)
    for pid in ids:
        f = flat(totals.get(pid, {}))
        for key, bar in cfg.stats.items():
            if bar > 0 and f.get(key, 0) >= bar:
                points[pid] += cfg.stat_points * f[key] / bar
                notes[pid].append(f"{round(f[key]):,} career {STAT_WORDS.get(key, key)}")
    return {pid: (round(points[pid], 2), notes[pid]) for pid in ids}


def coach_case(conn: Connection, staff_id: int, cfg: HallDef) -> tuple[float, str, int | None]:
    """A coach's points from his seasons as a head coach, his record, and his main program."""
    c = cfg.coach
    wins = losses = titles = confs = playoffs = 0
    programs: Counter[int] = Counter()
    for r in conn.execute(select(staff_history.c.season, staff_history.c.team_id).where(and_(
            staff_history.c.staff_id == staff_id, staff_history.c.event == "coached",
            staff_history.c.role == "HC"))):
        if r.team_id is None:
            continue
        ts = conn.execute(select(team_season).where(team_season.c.season == r.season,
                                                    team_season.c.team_id == r.team_id)).first()
        if ts is None:
            continue
        programs[int(r.team_id)] += 1
        wins += int(ts.wins)
        losses += int(ts.losses)
        confs += bool(ts.conference_champion)
        playoffs += ts.cfp_seed is not None
        titles += conn.execute(select(champion.c.team_id).where(
            champion.c.season == r.season, champion.c.kind == "national",
            champion.c.team_id == r.team_id)).first() is not None
    score = c.per_win * wins + c.national_title * titles + c.conference_title * confs \
        + c.playoff * playoffs
    parts = [f"{wins}-{losses}"]
    if titles:
        parts.append(_times(titles, "national champion"))
    if confs:
        parts.append(_times(confs, "conference champion"))
    main = programs.most_common(1)[0][0] if programs else None
    return round(score, 2), " · ".join(parts), main


def induct(conn: Connection, meta: CareerMeta, leaving: Iterable[int], teams: Teams,
           desk: NewsDesk, stamp: str) -> list[str]:
    """The class of the year after ``meta.season``. Returns the inductees' names."""
    cfg = load_history().hall_of_fame
    year = meta.season + 1
    inducted_players = _ids(conn.execute(
        select(hall_of_fame.c.player_id).where(hall_of_fame.c.player_id.is_not(None))))
    inducted_coaches = _ids(conn.execute(
        select(hall_of_fame.c.staff_id).where(hall_of_fame.c.staff_id.is_not(None))))
    rows: list[dict[str, Any]] = []
    names: list[str] = []
    cases = player_case(conn, [p for p in leaving if p not in inducted_players], cfg, year)
    who = {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position)
        .where(player.c.id.in_(list(cases))))}
    for pid, (score, notes) in sorted(cases.items()):
        if score < cfg.bar:
            continue
        main = conn.execute(select(player_season_stat.c.team_id)
                            .where(player_season_stat.c.player_id == pid)
                            .order_by(player_season_stat.c.games.desc(),
                                      player_season_stat.c.season.desc()).limit(1)).scalar()
        rows.append({"year": year, "kind": "player", "player_id": pid, "staff_id": None,
                     "team_id": main, "score": score, "summary": " · ".join(notes)})
        names.append(f"{who[pid].first_name} {who[pid].last_name}")
    for r in conn.execute(select(staff.c.id, staff.c.first_name, staff.c.last_name,
                                 staff.c.status, staff.c.is_user).where(
            (staff.c.status == "retired") | staff.c.is_user)):
        if int(r.id) in inducted_coaches:
            continue
        score, summary, main = coach_case(conn, int(r.id), cfg)
        if score < cfg.bar:
            continue
        rows.append({"year": year, "kind": "coach", "player_id": None, "staff_id": int(r.id),
                     "team_id": main, "score": score,
                     "summary": summary + (" · inducted while still coaching" if r.is_user
                                           and r.status != "retired" else "")})
        names.append(f"Coach {r.first_name} {r.last_name}")
    if rows:
        conn.execute(hall_of_fame.insert(), rows)
        user = teams.by_key[meta.team]
        desk.post(stamp, "hall", None, f"The Hall of Fame's class of {year}",
                  f"{len(rows)} inducted: {', '.join(names)}.")
        if any(r["team_id"] == user.id for r in rows):
            ours = [n for n, r in zip(names, rows, strict=True) if r["team_id"] == user.id]
            desk.post(stamp, "hall", user, f"{user.school} in the Hall of Fame",
                      f"{', '.join(ours)} {'goes' if len(ours) == 1 else 'go'} into the Hall.")
    return names


def _ids(result: Iterable[Any]) -> set[int]:
    """The ints of a one-column result."""
    return {int(row[0]) for row in result}
