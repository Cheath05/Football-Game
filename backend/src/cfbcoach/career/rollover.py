"""The rollover from one season to the next (the ``offseason``, ``advance {to: "next_season"}``):

1. Players' season totals are kept (``player_season_stat``), then the finished season's game lines
   are pruned (game rows, team seasons and the user's own box scores and reports stay).
2. Players whose last season (5-in-5) is over leave; the portal's transfers join their new teams
   and its unsigned players leave (career/portal.py).
3. Returning players progress: young ones toward their potential by development trait, older
   ones level off (data/config/development.yaml), helped by their position coaches, strength
   coach, training center and weight room.
4. Every FBS team gets a placeholder freshman class from the world build's player maker, sized to
   refill toward the roster minimum and kept under the maximum, positions below their floor
   first (M7 replaces it with recruiting).
5. Each position's starters are brought back to last season's level (league balance), injuries
   clear, chemistry is set from the returning starters, and prestige drifts a little with
   results.
6. AI staff budgets follow their payrolls; the user's depth chart is filled afresh. (The
   coaching carousel ran in December: career/loop.py's offseason steps.)
7. Money: the finished season's last months are posted; the new season's finance rows (the AD's
   budget, the NIL collective grown with results), revenue-share split and AI facility
   upgrades (money/).
8. The next season: its membership, schedule and preseason polls, and the career's meta on July 1.

Every draw comes from a stream keyed by the player or team and the season.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from sqlalchemy import Connection, and_, bindparam, delete, func, or_, select, update

from cfbcoach.career.coach import at_rollover as coach_rollover
from cfbcoach.career.depth import fill_depth
from cfbcoach.career.meta import CareerMeta, calendar_format_season, write_career
from cfbcoach.career.new import store_schedule
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.polls import preseason_polls
from cfbcoach.career.portal import sign_transfers
from cfbcoach.career.practice import set_chemistry, starters
from cfbcoach.career.season_start import record_season_start
from cfbcoach.career.sim import Simulator
from cfbcoach.career.staff import development_boosts, rebudget
from cfbcoach.career.teams import load_teams_info
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.development import DevelopmentDef, load_development
from cfbcoach.defs.loader import load_game, load_world
from cfbcoach.defs.season import load_season_config
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.history import hooks as history_hooks
from cfbcoach.money.finance import (
    ai_upgrades,
    cover_deficits,
    facility_boosts,
    post_months,
    season_finances,
)
from cfbcoach.money.pay import auto_allocate
from cfbcoach.persistence.schema import (
    STAT_GROUPS,
    champion,
    game,
    game_report,
    ledger,
    membership,
    news,
    player,
    player_attr,
    player_game_stat,
    player_pay,
    player_season_stat,
    player_state,
    portal_offer,
    season,
    team,
    team_game_stat,
    team_season,
)
from cfbcoach.ratings.overall import load_overall
from cfbcoach.ratings.profiles import load_profiles
from cfbcoach.recruiting import hooks as recruiting_hooks
from cfbcoach.recruiting.tables import (
    recruit,
    recruit_event,
    recruit_interest,
    recruit_offer,
    recruit_visit,
)
from cfbcoach.season.calendar import season_calendar
from cfbcoach.season.schedule import generate_schedule, schedule_teams
from cfbcoach.world.eligibility import SEASONS
from cfbcoach.world.generate import (
    PlayerMaker,
    Profiles,
    load_generation,
    load_names,
    load_places,
    potential_and_trait,
    shift_to,
)
from cfbcoach.world.leagues import college_player, next_college_player_id

_NOT_SUMMED = {"id", "name", "pos", "jersey", "long", "rating"}


def rollover(conn: Connection, meta: CareerMeta, sim: Simulator, desk: NewsDesk,
             headlines: list[str]) -> CareerMeta:
    """Move the career from its finished season to the next one's preseason."""
    done, year = meta.season, meta.season + 1
    dev = load_development()
    teams = load_teams_info(conn, done)
    user_id = teams.by_key[meta.team].id
    season_totals(conn, done)
    prune(conn, done, user_id)
    level = starter_levels(conn)  # the season's starters, before anyone leaves
    returning = starters(conn)
    history_hooks.at_rollover(conn, meta, desk)  # M9: the NFL Draft, the Hall of Fame
    left = graduate(conn, done)
    signed, gone = sign_transfers(conn, done)
    boosts = development_boosts(conn)
    for tid, lift in facility_boosts(conn).items():
        boosts[tid] = {p: v * lift for p, v in boosts.get(tid, {}).items()}
    before = _overalls(conn)
    progress(conn, done, meta.seed, dev, boosts)
    coach_rollover(conn, meta, None if meta.league == "nfl" else _growth(conn, before, user_id))
    arrived = recruiting_hooks.at_rollover(conn, meta, year, dev, headlines)  # M7: signees
    if dev.balance.starters:
        balance(conn, level, dev.balance.max_shift)
    conn.execute(update(player_state).where(player_state.c.player_id.in_(
        select(player.c.id).where(college_player())))
                 .values(injury=None, injury_weeks=0, season_ending=False, dev_points=0.0))
    set_chemistry(conn, returning)
    drift_prestige(conn, done, dev)
    rebudget(conn)

    conn.execute(season.insert(), [{"year": year, "label": str(year)}])
    conn.execute(membership.insert(), [
        {"season": year, "team_id": r.team_id, "conference_id": r.conference_id,
         "division": r.division}
        for r in conn.execute(select(membership).where(membership.c.season == done))])
    config = load_season_config()
    following = meta.model_copy(update={"season": year})
    calendar = season_calendar(config.calendar, year,
                               format_season=calendar_format_season(following))
    new_teams = load_teams_info(conn, year)
    schedule = generate_schedule(year, schedule_teams(load_world()), calendar, config.scheduling,
                                 config.rivalries, derive_random(meta.seed, "schedule", year))
    store_schedule(conn, schedule, new_teams, year)
    preseason_polls(conn, seed=meta.seed, season=year, teams=new_teams)
    if meta.league == "ncaa":
        fill_depth(conn, sim, meta.team, season=year)
    # Overalls as the season begins: before the offseason's growth (the freshmen as they came).
    record_season_start(conn, year, {pid: o for pid, (_, o) in before.items()})

    start = load_game().career_start.replace(year=year)
    post_months(conn, done, start - timedelta(days=1))
    cover_deficits(conn, done, start - timedelta(days=1))  # M9
    season_finances(conn, year, done)
    auto_allocate(conn, year)
    ai_upgrades(conn, year, start, user_id)
    meta = meta.model_copy(update={
        "season": year, "game_date": start.isoformat(), "phase": "preseason",
        "week": min(g.week for g in schedule), "record": "0-0 (0-0)"})
    if meta.league == "ncaa":
        school = meta.school
        from cfbcoach.career.goals import announce

        # The athletic director's goals for the season, then the season's opening story (the
        # last).
        announce(conn, meta, new_teams, desk)
        desk.post(meta.game_date, "season", new_teams.by_key[meta.team],
                  f"The {year} season begins at {school}",
                  f"{left.get(user_id, 0)} players left {school} after {done}, and "
                  f"{arrived.get(user_id, 0)} freshmen arrived. Across the FBS, {signed} "
                  f"transfers joined new teams and {gone} portal players went unsigned.")
    headlines.extend(desk.headlines)
    desk.headlines.clear()
    recruiting_hooks.start(conn, meta)  # M7: the next class
    write_career(conn, meta)
    return meta


# --- History and pruning ------------------------------------------------------------------------


def season_totals(conn: Connection, done: int) -> None:
    """Each player's lines summed over the season, per team (longest plays kept, the passer
    rating worked out again)."""
    totals: dict[tuple[int, int], dict[str, Any]] = {}
    games: Counter[tuple[int, int]] = Counter()
    rows = conn.execute(select(player_game_stat).join(game, game.c.id == player_game_stat.c.game_id)
                        .where(game.c.season == done))
    for r in rows:
        key = (int(r.player_id), int(r.team_id))
        games[key] += 1
        groups = totals.setdefault(key, {})
        for group in STAT_GROUPS:
            raw = getattr(r, group)
            if raw is None:
                continue
            line = json.loads(raw)
            total = groups.setdefault(group, {k: 0 for k in line if k not in _NOT_SUMMED
                                              or k == "long"})
            for k, v in line.items():
                if k == "long":
                    total["long"] = max(total.get("long", 0), v)
                elif k not in _NOT_SUMMED and isinstance(v, int | float):
                    total[k] = total.get(k, 0) + v
    out = []
    for (pid, tid), groups in totals.items():
        passing = groups.get("passing")
        if passing and passing.get("att"):
            att = passing["att"]
            passing["rating"] = round((8.4 * passing.get("yds", 0) + 330 * passing.get("td", 0)
                                       + 100 * passing.get("comp", 0)
                                       - 200 * passing.get("int", 0)) / att, 1)
        out.append({"season": done, "player_id": pid, "team_id": tid, "games": games[(pid, tid)],
                    **{g: json.dumps(groups[g], separators=(",", ":")) if g in groups else None
                       for g in STAT_GROUPS}})
    conn.execute(player_season_stat.delete().where(player_season_stat.c.season == done))
    if out:
        conn.execute(player_season_stat.insert(), out)


def prune(conn: Connection, done: int, user_id: int) -> None:
    """Keep a long career's save small (M9): the finished season's game lines go (the user's own
    box scores stay); game reports and news from before the last two seasons; money detail from
    before the finished season; the recruiting of classes already enrolled; departed players'
    morale and injuries."""
    finished = select(game.c.id).where(game.c.season == done)
    mine = select(game.c.id).where(game.c.season == done,
                                   or_(game.c.home_id == user_id, game.c.away_id == user_id))
    conn.execute(delete(player_game_stat).where(player_game_stat.c.game_id.in_(finished)))
    conn.execute(delete(team_game_stat).where(and_(team_game_stat.c.game_id.in_(finished),
                                                   team_game_stat.c.game_id.not_in(mine))))
    # M9: a long career's save stays small. Play-by-play reports and news are kept for the last
    # two seasons only (the box scores, results and histories stay for good).
    old = select(game.c.id).where(game.c.season <= done - 2)
    conn.execute(delete(game_report).where(game_report.c.game_id.in_(old)))
    conn.execute(delete(news).where(news.c.season <= done - 2))
    # Money from before the finished season: the ledger as one line a kind a season (the reserves,
    # its sum, are the same); players' pay and portal offers go.
    compact_ledger(conn, done - 1)
    conn.execute(delete(player_pay).where(player_pay.c.season <= done - 1))
    conn.execute(delete(portal_offer).where(portal_offer.c.season <= done - 1))
    # Classes that enrolled before this rollover: the recruits stay, their recruiting goes.
    gone = select(recruit.c.id).where(recruit.c.class_year <= done)
    for table in (recruit_interest, recruit_offer, recruit_visit, recruit_event):
        conn.execute(delete(table).where(table.c.recruit_id.in_(gone)))
    conn.execute(delete(player_state).where(player_state.c.player_id.in_(
        select(player.c.id).where(player.c.status != "active"))))


def compact_ledger(conn: Connection, through: int) -> None:
    """Seasons up to ``through``: their ledger lines summed into one a team a kind a season."""
    seasons = [int(s) for (s,) in conn.execute(
        select(ledger.c.season).where(ledger.c.season <= through).distinct())]
    for year in seasons:
        lines = conn.execute(select(func.count()).select_from(ledger).where(
            ledger.c.season == year)).scalar() or 0
        sums = conn.execute(
            select(ledger.c.team_id, ledger.c.kind, func.sum(ledger.c.amount),
                   func.max(ledger.c.date))
            .where(ledger.c.season == year).group_by(ledger.c.team_id, ledger.c.kind)
            .order_by(ledger.c.team_id, ledger.c.kind)).all()
        if len(sums) >= lines:
            continue  # already one a kind
        conn.execute(delete(ledger).where(ledger.c.season == year))
        conn.execute(ledger.insert(), [
            {"season": year, "team_id": int(t), "kind": k, "amount": int(a), "date": d,
             "note": f"the {year} season's {k.replace('_', ' ')}"} for t, k, a, d in sums])


# --- Players ----------------------------------------------------------------------------------


def graduate(conn: Connection, done: int) -> dict[int, int]:
    """Players out of eligibility leave their teams. Returns how many left each team."""
    leaving = conn.execute(select(player.c.team_id, func.count()).where(
        player.c.status == "active", player.c.team_id.is_not(None), college_player(),
        player.c.last_season <= done).group_by(player.c.team_id)).all()
    conn.execute(update(player).where(player.c.status == "active", college_player(),
                                      player.c.last_season <= done)
                 .values(status="departed", team_id=None))
    return {int(tid): int(n) for tid, n in leaving}


def progress(conn: Connection, done: int, seed: int, dev: DevelopmentDef,
             boosts: Mapping[int, Mapping[str, float]] | None = None) -> None:
    """Returning players' offseason growth (career/rollover.py's docstring); a team's
    position coaches and strength coach scale its players' expected gains (``boosts``)."""
    model = load_overall()
    p = dev.progression
    boosts = boosts or {}
    cols = [player_attr.c[k] for k in ATTRIBUTE_KEYS]
    rows = conn.execute(select(player.c.id, player.c.key, player.c.position, player.c.overall,
                               player.c.potential, player.c.dev_trait, player.c.enrolled_season,
                               player.c.team_id, *cols)
                        .join(player_attr, player_attr.c.player_id == player.c.id)
                        .where(player.c.status == "active", player.c.team_id.is_not(None),
                               college_player())
                        .order_by(player.c.id)).all()
    overall_rows, attr_rows = [], []
    for r in rows:
        year = max(1, min(SEASONS, done - int(r.enrolled_season) + 1))
        rng = derive_random(seed, "progression", done, r.key)
        boost = boosts.get(int(r.team_id), {}).get(r.position, 1.0)
        gain = normal(rng, p.gain.get(year, 0.0) * p.trait.get(r.dev_trait, 1.0) * boost, p.sd)
        target = max(int(r.overall) - 1, min(int(r.potential), int(r.overall) + round(gain)))
        if target == r.overall:
            continue
        # The overall moves about 1.7 points for every point on all the ratings, so the ratings
        # are moved by exactly what reaches the new overall.
        ratings = shift_to(model, r.position, [float(v) for v in r[8:]], target)
        overall = model.overall(r.position, ratings)
        overall_rows.append({"pid": r.id, "overall": overall})
        attr_rows.append({"pid": r.id, **dict(zip(ATTRIBUTE_KEYS, ratings, strict=True))})
    if overall_rows:
        conn.execute(update(player).where(player.c.id == bindparam("pid"))
                     .values(overall=bindparam("overall")), overall_rows)
        conn.execute(update(player_attr).where(player_attr.c.player_id == bindparam("pid"))
                     .values({k: bindparam(k) for k in ATTRIBUTE_KEYS}), attr_rows)


def _overalls(conn: Connection) -> dict[int, tuple[int, int]]:
    """Every rostered player's (team, overall)."""
    return {int(pid): (int(tid), int(o)) for pid, tid, o in conn.execute(
        select(player.c.id, player.c.team_id, player.c.overall).where(
            player.c.status == "active", player.c.team_id.is_not(None), college_player()))}


def _growth(conn: Connection, before: dict[int, tuple[int, int]], team_id: int) -> float | None:
    """How much more the team's returning players grew than the league's (overall points)."""
    after = _overalls(conn)
    mine = [after[p][1] - o for p, (t, o) in before.items() if p in after and t == team_id]
    league = [after[p][1] - o for p, (_, o) in before.items() if p in after]
    if not mine or not league:
        return None
    return sum(mine) / len(mine) - sum(league) / len(league)


def starter_levels(conn: Connection) -> dict[str, float]:
    """Each position's starters' average overall across the FBS: every team's best at the
    position, as many as the team rating's lineup counts (roster.yaml)."""
    counts = {p: n for unit in load_world().roster.lineup.values() for p, n in unit.items()}
    by_team: dict[tuple[int, str], list[int]] = defaultdict(list)
    for tid, position, overall in conn.execute(
            select(player.c.team_id, player.c.position, player.c.overall)
            .where(player.c.status == "active", player.c.team_id.is_not(None), college_player())):
        by_team[(int(tid), position)].append(int(overall))
    sums: dict[str, list[int]] = defaultdict(list)
    for (_, position), values in by_team.items():
        if position in counts:
            sums[position].extend(sorted(values, reverse=True)[:counts[position]])
    return {p: sum(v) / len(v) for p, v in sums.items() if v}


def balance(conn: Connection, before: dict[str, float], max_shift: int) -> None:
    """Move every player at a position by the same amount, so its starters are back at their
    level ``before`` (development.yaml's ``balance``)."""
    after = starter_levels(conn)
    model = load_overall()
    cols = [player_attr.c[k] for k in ATTRIBUTE_KEYS]
    for position, level in sorted(before.items()):
        shift = max(-max_shift, min(max_shift, round(level - after.get(position, level))))
        if shift == 0:
            continue
        rows = conn.execute(select(player.c.id, player.c.potential, *cols)
                            .join(player_attr, player_attr.c.player_id == player.c.id)
                            .where(player.c.status == "active", player.c.team_id.is_not(None),
                                   college_player(),
                                   player.c.position == position)).all()
        overall_rows, attr_rows = [], []
        for r in rows:
            base = [float(v) for v in r[2:]]
            ratings = shift_to(model, position, base, model.overall(position, base) + shift)
            overall = model.overall(position, ratings)
            overall_rows.append({"pid": r.id, "overall": overall,
                                 "potential": max(int(r.potential), overall)})
            attr_rows.append({"pid": r.id, **dict(zip(ATTRIBUTE_KEYS, ratings, strict=True))})
        if overall_rows:
            conn.execute(update(player).where(player.c.id == bindparam("pid"))
                         .values(overall=bindparam("overall"),
                                 potential=bindparam("potential")), overall_rows)
            conn.execute(update(player_attr).where(player_attr.c.player_id == bindparam("pid"))
                         .values({k: bindparam(k) for k in ATTRIBUTE_KEYS}), attr_rows)


def freshmen(conn: Connection, year: int, seed: int, dev: DevelopmentDef) -> dict[int, int]:
    """Placeholder freshman classes for every FBS team. Returns how many each team got."""
    rules = load_world().roster
    gen = load_generation()
    model = load_overall()
    maker = PlayerMaker(model, Profiles(load_profiles(), model), gen, load_names(),
                        load_places(), seed)
    f = dev.freshmen
    shape, size = gen.roster_shape, sum(gen.roster_shape.values())
    fbs = conn.execute(select(team.c.id, team.c.key, team.c.state, team.c.prestige)
                       .where(team.c.level == "FBS").order_by(team.c.key)).all()
    roster: dict[int, list[Any]] = defaultdict(list)
    for r in conn.execute(select(player.c.team_id, player.c.position, player.c.first_name,
                                 player.c.last_name, player.c.jersey)
                          .where(player.c.status == "active", player.c.team_id.is_not(None),
                                 college_player())):
        roster[int(r.team_id)].append(r)
    players, attrs, made = [], [], {}
    next_id = next_college_player_id(conn)
    for t in fbs:
        current = roster.get(int(t.id), [])
        counts = Counter(r.position for r in current)
        names = {(r.first_name, r.last_name) for r in current}
        jerseys = {int(r.jersey) for r in current if r.jersey is not None}
        room = rules.max_players - len(current)
        need = rules.min_players - len(current)  # the minimum always comes first
        wanted = min(max(need, f.class_min), max(need, f.class_max), room)
        positions: list[str] = []
        for _ in range(max(0, wanted)):
            short = [p for p in POSITION_KEYS if counts[p] < rules.floor[p]]
            if short:
                position = short[0]
            else:
                total = len(current) + len(positions)
                position = max(shape, key=lambda p: (shape[p] * max(total, 1) / size - counts[p],
                                                     -POSITION_KEYS.index(p)))
            positions.append(position)
            counts[position] += 1
        for n, position in enumerate(positions, start=1):
            key = f"fr-{year}-{t.key}-{n:02d}"
            rng = derive_random(seed, "freshman", key)
            start = (maker.overall_point(position, f.base) - f.drop
                     + f.prestige_lift * (int(t.prestige) - 50) + normal(rng, 0.0, f.sd))
            overall = max(f.min_overall, min(99, round(start)))
            body = maker.make(key, position, overall, t.state, f.home_state_share, names, jerseys)
            potential, trait = potential_and_trait(seed, key, body.overall, 1, gen)
            players.append({
                "id": next_id, "key": key, "team_id": t.id, "first_name": body.first_name,
                "last_name": body.last_name, "position": position, "ea_position": None,
                "jersey": body.jersey, "height_in": body.height_in, "weight_lb": body.weight_lb,
                "home_town": body.home_town, "home_state": body.home_state,
                "enrolled_season": year, "last_season": year + SEASONS - 1, "redshirted": False,
                "overall": body.overall, "ea_overall": None, "potential": potential,
                "dev_trait": trait, "source": "generated", "ea_id": None, "status": "active"})
            attrs.append({"player_id": next_id, **dict(zip(ATTRIBUTE_KEYS, body.ratings,
                                                            strict=True))})
            next_id += 1
        made[int(t.id)] = len(positions)
    if players:
        conn.execute(player.insert(), players)
        conn.execute(player_attr.insert(), attrs)
    return made


# --- Programs ---------------------------------------------------------------------------------


def drift_prestige(conn: Connection, done: int, dev: DevelopmentDef) -> None:
    """FBS programs' prestige moves a little with the season just played."""
    p = dev.prestige
    titles: set[int] = set(conn.execute(select(champion.c.team_id).where(
        champion.c.season == done, champion.c.kind != "national", champion.c.kind != "fcs",
        champion.c.kind != "nfl"))
        .scalars())
    national: set[int] = set(conn.execute(select(champion.c.team_id).where(
        champion.c.season == done, champion.c.kind == "national")).scalars())
    seasons = {int(r.team_id): r for r in conn.execute(select(team_season)
                                                       .where(team_season.c.season == done))}
    changes = []
    for t in conn.execute(select(team.c.id, team.c.prestige).where(team.c.level == "FBS")):
        s = seasons.get(int(t.id))
        if s is None:
            continue
        played = s.wins + s.losses
        pct = s.wins / played if played else 0.5
        delta = (p.win_pct * (pct - 0.5) + p.regression * (50 - int(t.prestige))
                 + (p.conference_title if t.id in titles else 0.0)
                 + (p.playoff if s.cfp_seed is not None else 0.0)
                 + (p.national_title if t.id in national else 0.0))
        step = max(-p.max_change, min(p.max_change, round(delta)))
        if step:
            changes.append((int(t.id), max(1, min(100, int(t.prestige) + step))))
    for tid, value in changes:
        conn.execute(update(team).where(team.c.id == tid).values(prestige=value))
