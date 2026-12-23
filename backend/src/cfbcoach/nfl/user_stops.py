"""What waits for the user as an NFL general manager (docs/NFL.md, N4b), for the career loop and
the Front office page.

``pending(conn, meta, day)``: the decisions due by ``day``. The loop calls it before the next event,
with that event's date, and stops on the morning of the day when it finds a stop it hasn't shown
yet: a stop's ``key`` names one decision of one season for good, so showing each key once is enough
and nobody is ever stuck. Running on is always safe: at each deadline his assistant does the least
the rules need (nfl/gm.py). Read only, and quick when nothing is due."""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.defs.nfl_front import load_front_office
from cfbcoach.nfl import gm, market, squads
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.gm import GmState, open_office, read_gm
from cfbcoach.nfl.office import FrontOffice, money, read_meta
from cfbcoach.nfl.offseason import CUTDOWN, WAIVERS, next_step
from cfbcoach.nfl.state import read_state
from cfbcoach.nfl.tables import nfl_game, nfl_pick, nfl_slot
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import player

OFFICE, MARKET, TRADES, DRAFT = "/nfl/office", "/nfl/market", "/nfl/trades", "/nfl/draft-room"


@dataclass(frozen=True, slots=True)
class UserStop:
    """A decision waiting for the user."""
    key: str  # names it for good: "wave-2027-1"
    label: str  # "The second wave of free agency: put in your bids"
    day: date  # the day to stop on: never past the day asked about
    page: str  # where he decides
    detail: str = ""
    area: str = ""  # the assistant's area it belongs to
    due: date | None = None  # when it is decided without him, when that isn't ``day``


def pending(conn: Connection, meta: CareerMeta, day: date) -> list[UserStop]:
    """The user's decisions due by ``day``, the most pressing first (none while he coaches in
    college, or for the areas his assistant runs)."""
    club = user_club(conn, meta)
    if club is None or not read_meta(conn):
        return []
    state = read_gm(conn, meta)
    today = date.fromisoformat(meta.game_date)
    out = [] if state.runs("trades") else [_offer_stop(o, today) for o in state.open_offers(today)]
    out += _step_stops(conn, meta, club, state, day)
    if not state.runs("squads"):
        out += _squad_stops(conn, meta, club, day)
    out = [replace(s, day=min(s.day, max(day, today)), due=s.due or s.day) for s in out]
    return sorted(out, key=lambda s: (s.day, s.due or s.day, s.key))


def _offer_stop(o: gm.TradeOffer, today: date) -> UserStop:
    return UserStop(f"offer-{o.club}-{o.about}-{o.date}", "A trade offer waits for your answer",
                    today, f"{TRADES}?view=offers", o.text, "trades",
                    date.fromisoformat(o.expires))


def _step_stops(conn: Connection, meta: CareerMeta, club: int, state: GmState,
                day: date) -> list[UserStop]:
    """What he decides before the front offices' next step."""
    season = meta.season
    league = read_state(conn, season)
    if league is None:
        return []
    step = next_step(conn, meta, league)
    dates = nfl_calendar(season).dates
    if step is None:
        return _rookies(conn, meta, club, state) + _undrafted(conn, meta, state)
    when, kind = step
    if when > day:
        return []
    year = season + 1
    out: list[UserStop] = []
    if kind == CUTDOWN and not state.runs("squads"):
        n = _active(conn, club)
        if n == 53 and not trouble(open_office(conn, meta, club), club):
            return []  # he is ready
        words = f"You have {n} players: {n - 53} must go." if n > 53 \
            else f"You have {n} players." if n < 53 else "Your 53 are ready."
        out.append(UserStop(f"cutdown-{season}", "Final cutdown: get down to 53 players", when,
                            f"{OFFICE}?tab=contracts", words, "squads"))
    elif kind == WAIVERS and not state.runs("squads"):
        out.append(UserStop(f"waivers-{season}", "The waiver wire: claims and your practice squad",
                            when, f"{MARKET}?view=waivers",
                            f"{len(state.wire)} players were cut across the league.", "squads"))
    elif kind in ("nfl_resign", "nfl_tags") and not state.runs("contracts"):
        out += _contract_stops(conn, meta, club, kind, when, dates)
    elif kind in ("nfl_free_agency", "nfl_wave") and not state.runs("free_agency"):
        n = _wave_number(conn)
        name = ("first", "second", "third", "fourth", "fifth", "sixth")[min(n, 5)]
        out.append(UserStop(f"wave-{year}-{n}", f"Free agency's {name} wave: put in your bids",
                            when, MARKET, _bids_words(state), "free_agency"))
    elif kind in ("nfl_draft", "nfl_draft_end") and not state.runs("draft"):
        out += _draft_stops(conn, year, club, when, kind)
    return out


def _wave_number(conn: Connection) -> int:
    return sum(str(s).startswith("wave-") for s in read_meta(conn).get("steps", []))


def _bids_words(state: GmState) -> str:
    n = len(state.bids)
    return "You have no bids in." if n == 0 else f"You have {n} {'bid' if n == 1 else 'bids'} in."


def _contract_stops(conn: Connection, meta: CareerMeta, club: int, kind: str, when: date,
                    dates: dict[str, date]) -> list[UserStop]:
    office = open_office(conn, meta, club)
    up = [p for p in market.expiring(office, club) if office.share(p) > 0]
    options = [office.pros[i] for i in sorted(office.rosters[club])
               if market.option_due(office, office.pros[i])]
    out = []
    page = f"{OFFICE}?tab=contracts&show=expiring"
    if kind == "nfl_resign" and (up or options):
        words = [f"{len(up)} of your players' deals run out: "
                 f"{', '.join(f'{p.position} {p.name}' for p in up[:3])}"
                 f"{' and others' if len(up) > 3 else ''}." if up else "",
                 f"{len(options)} fifth-year {'option' if len(options) == 1 else 'options'} to "
                 "decide." if options else ""]
        out.append(UserStop(f"resign-{meta.season + 1}", "Re-sign your players before free agency",
                            when, page, " ".join(w for w in words if w), "contracts",
                            dates["free_agency"]))
    if kind == "nfl_tags" and up and office.tagged(club) is None:
        best = up[0]
        out.append(UserStop(f"tag-{meta.season + 1}", "The franchise tag window closes",
                            when, page,
                            f"Your best player without a deal is {best.position} {best.name} "
                            f"({best.overall}).", "contracts"))
    return out


def _draft_stops(conn: Connection, year: int, club: int, when: date, kind: str) -> list[UserStop]:
    rounds = load_front_office().draft.day_rounds
    done = sum(str(s).startswith("draft-") for s in read_meta(conn).get("steps", []))
    last = rounds[min(done, len(rounds) - 1)]
    first = rounds[done - 1] + 1 if done else 1
    mine = [int(r.overall) for r in conn.execute(select(nfl_pick.c.overall).where(
        nfl_pick.c.year == year, nfl_pick.c.team_id == club, nfl_pick.c.round <= last,
        nfl_pick.c.overall.is_not(None), nfl_pick.c.player_id.is_(None))
        .order_by(nfl_pick.c.overall))]
    if not mine:
        return []
    span = f"Round {first}" if first == last else f"Rounds {first} to {last}"
    words = f"You pick {'at' if len(mine) == 1 else 'first at'} No. {mine[0]}" \
        + (f", with {len(mine)} picks today." if len(mine) > 1 else ".")
    return [UserStop(f"draft-{year}-{done + 1}", f"The {year} NFL Draft: {span.lower()}", when,
                     DRAFT, words, "draft")]


def _rookies(conn: Connection, meta: CareerMeta, club: int, state: GmState) -> list[UserStop]:
    """After the draft: his picks' deals won't fit under the cap on July 1."""
    year = meta.season + 1
    if state.runs("contracts") or read_meta(conn).get("drafted") != year:
        return []
    bill = gm.rookie_bill(conn, open_office(conn, meta, club), club)
    if bill is None or bill["room_after"] >= 0:
        return []
    return [UserStop(f"rookies-{year}", "Make room for your draft picks",
                     date.fromisoformat(meta.game_date), f"{OFFICE}?tab=contracts",
                     f"Their deals add {money(bill['cost'])} to the cap on July 1: you are "
                     f"{money(-bill['room_after'])} short.", "contracts", date(year, 7, 1))]


def _undrafted(conn: Connection, meta: CareerMeta, state: GmState) -> list[UserStop]:
    year = meta.season + 1
    if state.runs("draft") or state.undrafted or read_meta(conn).get("drafted") != year:
        return []
    today = date.fromisoformat(meta.game_date)
    return [UserStop(f"undrafted-{year}", "Pick the undrafted players you want",
                     today, f"{DRAFT}?view=undrafted",
                     "They sign when the rookies report on July 1.", "draft", date(year, 7, 1))]


# --- The squad ------------------------------------------------------------------------------------


def _active(conn: Connection, club: int) -> int:
    off = select(nfl_slot.c.player_id)
    return int(conn.execute(select(func.count()).select_from(player).where(
        player.c.team_id == club, player.c.status == "active",
        player.c.id.not_in(off))).scalar() or 0)


def _squad_stops(conn: Connection, meta: CareerMeta, club: int, day: date) -> list[UserStop]:
    """Before one of his games: too many players, too few healthy ones at a position, or over the
    cap."""
    front = read_meta(conn)
    if front.get("offseason", True) or front.get("wire"):
        return []
    row = conn.execute(select(nfl_game.c.date, nfl_game.c.week).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled",
        (nfl_game.c.home_id == club) | (nfl_game.c.away_id == club))
        .order_by(nfl_game.c.date).limit(1)).first()
    if row is None or date.fromisoformat(row.date) - timedelta(days=4) > day:
        return []
    office = open_office(conn, meta, club)
    words = trouble(office, club)
    if not words:
        return []
    return [UserStop(f"squad-{meta.season}-{int(row.week)}", "Your squad isn't ready to play",
                     date.fromisoformat(row.date), f"{OFFICE}?tab=contracts", words, "squads")]


def trouble(office: FrontOffice, club: int) -> str:
    """What is wrong with the squad now, in a sentence or two ("": nothing)."""
    out = []
    n = len(office.active(club))
    if n > office.roster_limit():
        out.append(f"You have {n} players: {office.roster_limit()} is the most.")
    if office.room(club) < 0:
        out.append(f"You are {money(-office.room(club))} over the salary cap.")
    if not office.offseason:
        short = squads.short_at(office, club)
        if short:
            out.append("Not enough healthy players at " + ", ".join(sorted(short)) + ".")
    return " ".join(out)
