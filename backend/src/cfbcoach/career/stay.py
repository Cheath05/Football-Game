# Adapted from footsim backend/src/footsim/world/college/stay.py @124b08b
"""The draft watch and asking a player to stay (history.yaml's ``draft.watch`` and ``draft.stay``).

At the season's end the NFL Draft's class is set (history/draft.py ``declarations``): an
underclassman whose year's rule covers him and who ranks within its mark on the board declares
with its chance. The draft watch runs the same rule all season, so the user can plan: those of his
players who would be within the mark if the season ended today "may leave" (``likely``); those
ranked past it, up to ``watch`` times it, are on the "draft watch" (``watch``). Once the class is
set, those who declared are ``declared``. He hears of his own on the day after the regular
season (``watch_news``).

He may ask each player who may leave to stay, once a season, until the class is set. The chance
(``stay``) grows with his playing time and the program's prestige and shrinks the higher he ranks
on the board. If he agrees he won't declare this season (``staying``); the roster plan and the
portal assistant count him. The answer is drawn from the career's seed, keyed by the player and
the season, so asking can't be repeated for another answer.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.core.rng import chance, derive_random
from cfbcoach.persistence.schema import game, player, player_game_stat, stay_pitch

LIKELY = "likely"  # "May leave": within his year's mark on the board
WATCH = "watch"  # "Draft watch": next in line
DECLARED = "declared"  # the class is set and he declared
STAYING = "staying"  # he agreed to stay this season


@dataclass(frozen=True)
class Watch:
    status: str
    chance: float  # of declaring: his year's rule's for ``likely``, 1 once declared, else 0
    rank: int  # his place on the board (0 once the class is set)
    best: int  # his year's mark (0 once the class is set)


@dataclass(frozen=True)
class Pitch:
    """What the user knows before asking: whether he can, and the chance."""

    can_ask: bool
    chance: float
    asked: str | None  # "stays" or "leaving" once asked this season
    reason: str | None  # why he can't be asked, when he can't


def staying(conn: Connection, season: int) -> set[int]:
    """The players who agreed this season to stay."""
    return {int(r[0]) for r in conn.execute(select(stay_pitch.c.player_id).where(
        stay_pitch.c.season == season, stay_pitch.c.stays.is_(True)))}


def draft_watch(conn: Connection, meta: CareerMeta, team_id: int,
                teams: Teams | None = None) -> dict[int, Watch]:
    """The team's players who may leave early for the draft (``likely``), are next in line
    (``watch``), agreed to stay (``staying``) or, once the class is set, declared."""
    from cfbcoach.history.config import load_history
    from cfbcoach.history.draft import board, early_rule
    from cfbcoach.history.tables import draft_entry, ensure_tables

    ensure_tables(conn)
    season = meta.season
    kept = staying(conn, season)
    entries = conn.execute(select(draft_entry.c.player_id, draft_entry.c.declared)
                           .where(draft_entry.c.season == season,
                                  draft_entry.c.team_id == team_id)).all()
    out: dict[int, Watch] = {pid: Watch(STAYING, 0.0, 0, 0) for pid in kept}
    if entries or _class_set(conn, season):
        out.update({int(r.player_id): Watch(DECLARED, 1.0, 0, 0) for r in entries if r.declared})
        return {pid: w for pid, w in out.items() if _on_team(conn, pid, team_id)}
    cfg = load_history().draft
    for rank, (_, r) in enumerate(board(conn, teams or load_teams_info(conn, season), season),
                                  start=1):
        if int(r.team_id) != team_id or int(r.id) in kept:
            continue
        rule = early_rule(cfg, season, int(r.enrolled_season), int(r.last_season))
        if rule is None or rank > rule.best * cfg.watch:
            continue
        likely = rank <= rule.best
        out[int(r.id)] = Watch(LIKELY if likely else WATCH, rule.chance if likely else 0.0,
                               rank, rule.best)
    return {pid: w for pid, w in out.items() if _on_team(conn, pid, team_id)}


def _class_set(conn: Connection, season: int) -> bool:
    from cfbcoach.history.tables import draft_entry

    return conn.execute(select(draft_entry.c.player_id).where(draft_entry.c.season == season)
                        .limit(1)).first() is not None


def _on_team(conn: Connection, player_id: int, team_id: int) -> bool:
    return conn.execute(select(player.c.team_id).where(player.c.id == player_id)).scalar() \
        == team_id


def _playing_time(conn: Connection, meta: CareerMeta, team_id: int, player_id: int,
                  position: str, backup_share: float) -> float:
    """1 for a starter on the depth chart; a backup, ``backup_share`` x his share of the team's
    games this season with a stat line."""
    from cfbcoach.career.depth import read_depth
    from cfbcoach.defs.management import load_management

    chart = read_depth(conn, team_id).get(position, [])
    starting = len(load_management().depth.slots.get(position, ()))
    if player_id in chart[:starting]:
        return 1.0
    played = conn.execute(select(func.count()).select_from(game).where(
        game.c.season == meta.season, game.c.status == "final",
        (game.c.home_id == team_id) | (game.c.away_id == team_id))).scalar() or 0
    if not played:
        return 0.0
    lines = conn.execute(select(func.count()).select_from(player_game_stat)
                         .join(game, game.c.id == player_game_stat.c.game_id)
                         .where(game.c.season == meta.season,
                                player_game_stat.c.player_id == player_id,
                                player_game_stat.c.team_id == team_id)).scalar() or 0
    return backup_share * min(1.0, int(lines) / int(played))


def pitch(conn: Connection, meta: CareerMeta, player_id: int,
          watch: Watch | None = None) -> Pitch:
    """Whether the user can ask ``player_id`` to stay this season, and the chance he agrees.
    ``watch`` is his draft watch, when the caller has it."""
    from cfbcoach.career.coach import employed
    from cfbcoach.history.config import load_history

    asked_row = conn.execute(select(stay_pitch.c.stays, stay_pitch.c.chance).where(
        stay_pitch.c.season == meta.season, stay_pitch.c.player_id == player_id)).first()
    if asked_row is not None:
        return Pitch(False, round(float(asked_row.chance), 2),
                     "stays" if asked_row.stays else "leaving", "You've asked him this season.")
    teams = load_teams_info(conn, meta.season)
    user = teams.by_key[meta.team]
    row = conn.execute(select(player.c.team_id, player.c.position)
                       .where(player.c.id == player_id)).first()
    if row is None or row.team_id != user.id or not employed(conn):
        return Pitch(False, 0.0, None, "Only your own players can be asked to stay.")
    if watch is None:
        watch = draft_watch(conn, meta, user.id, teams).get(player_id)
    if watch is None or watch.status != LIKELY:
        reason = ("The draft class is set: it's too late to ask." if _class_set(conn, meta.season)
                  else "Only players who may leave early for the NFL Draft can be asked.")
        return Pitch(False, 0.0, None, reason)
    spec = load_history().draft.stay
    share = _playing_time(conn, meta, user.id, player_id, row.position, spec.backup_share)
    height = max(0.0, 1.0 - (watch.rank - 1) / watch.best) if watch.best else 0.0
    value = (spec.base + spec.playing_time * share
             + spec.prestige * (user.prestige - spec.prestige_par) / 10.0
             - spec.talent * height)
    return Pitch(True, round(min(spec.most, max(spec.least, value)), 2), None, None)


def ask_to_stay(conn: Connection, meta: CareerMeta, player_id: int) -> tuple[bool, float]:
    """Ask him to stay; (whether he agrees, his chance). If he agrees he won't declare this
    season. ``CareerError`` when he can't be asked."""
    from cfbcoach.career import rosterplan

    p = pitch(conn, meta, player_id)
    if not p.can_ask:
        raise CareerError(p.reason or "he can't be asked to stay")
    key = conn.execute(select(player.c.key).where(player.c.id == player_id)).scalar()
    stays = chance(derive_random(meta.seed, "stay", meta.season, key), p.chance)
    conn.execute(stay_pitch.insert(), [{"season": meta.season, "player_id": player_id,
                                        "chance": p.chance, "stays": stays,
                                        "date": meta.game_date}])
    rosterplan.refresh(conn, meta, force=True)  # the recruiting needs count him (or not)
    return stays, p.chance


def watch_news(conn: Connection, meta: CareerMeta, desk: NewsDesk, day: date) -> None:
    """The user's players who may leave early, as the regular season ends (before the
    declarations at the season's end)."""
    from cfbcoach.career.coach import employed

    if not employed(conn):
        return
    teams = load_teams_info(conn, meta.season)
    user = teams.by_key[meta.team]
    watch = draft_watch(conn, meta, user.id, teams)
    likely = [pid for pid, w in watch.items() if w.status == LIKELY]
    later = [pid for pid, w in watch.items() if w.status == WATCH]
    if not likely and not later:
        return
    names = {int(r.id): f"{r.first_name} {r.last_name} ({r.position})" for r in conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position)
        .where(player.c.id.in_(sorted(likely + later))))}

    def listed(ids: list[int]) -> str:
        who = [names[i] for i in sorted(ids, key=lambda i: watch[i].rank)]
        return who[0] if len(who) == 1 else f"{', '.join(who[:-1])} and {who[-1]}"

    parts = []
    if likely:
        parts.append(f"{listed(likely)} {'is' if len(likely) == 1 else 'are'} likely to declare "
                     "early for the NFL Draft when the season ends. Ask "
                     f"{'him' if len(likely) == 1 else 'them'} to stay on "
                     f"{'his' if len(likely) == 1 else 'their'} page before then.")
    if later:
        parts.append(f"On the draft watch: {listed(later)}.")
    count = len(likely) or len(later)
    headline = (f"Draft watch: {count} {user.school} "
                f"{'player' if count == 1 else 'players'} may leave early" if likely
                else f"Draft watch: {count} {user.school} "
                     f"{'player' if count == 1 else 'players'} to keep an eye on")
    desk.post(day.isoformat(), "draft", user, headline, " ".join(parts))
