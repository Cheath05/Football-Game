"""The NFL Draft (docs/NFL.md, N3): one draft for both leagues.

The class and the scouts' board are college football's (history/draft.py): the players it would
draft, as many as there are picks, are exactly the ones drafted here, so nothing about college
football depends on the NFL. What the NFL decides is **who takes whom, and when**:

- **The order** (``set_order``, after the Super Bowl): the clubs outside the playoffs by record (the
  worst first; ties by the weaker schedule), then the playoffs' losers round by round, the champion
  last; traded picks go to whoever holds them; compensatory picks at the end of rounds 3 to 7 for
  clubs that lost more in the last free agency than they signed.
- **The picks** (``DraftRoom``): each club takes the best of the next few on the board by its own
  view, what it needs and what it has already drafted; now and then one moves up. A user's club
  picks for itself (``choose``).
- **The college side** (``draft_pick``, the college pages) is written from the same picks.
- **After the college rollover** (``rookies_report``): the drafted players and the undrafted free
  agents the clubs sign become pros, on their clubs with their rookie deals.
"""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.core.rng import derive_random, normal, pick_weighted
from cfbcoach.defs.nfl_front import interpolate
from cfbcoach.history import draft as college
from cfbcoach.history.config import load_history
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.careers import Newcomer, turn_pro
from cfbcoach.nfl.market import winning
from cfbcoach.nfl.office import FrontOffice, Pick, Refused
from cfbcoach.nfl.standings import NflStandings, team_results
from cfbcoach.nfl.tables import nfl_game, nfl_pick, nfl_transaction
from cfbcoach.nfl.trades import move_up
from cfbcoach.persistence.schema import player, team

ROUND_OUT = {"wild-card": 1, "divisional": 2, "conference": 3, "super-bowl": 4}


# --- The order ------------------------------------------------------------------------------------


def draft_order(conn: Connection, office: FrontOffice, season: int) -> list[int]:
    """The clubs in the order they pick in each round of the draft after ``season``."""
    teams = office.teams
    rows = conn.execute(select(nfl_game).where(nfl_game.c.season == season,
                                               nfl_game.c.status == "final")).all()
    regular = [r for r in rows if r.kind == "regular"]
    if not regular:  # the career met the NFL after this season: the weakest rosters first
        return sorted(teams.by_id, key=lambda t: (teams.by_id[t].overall or 0, t))
    key_of = {t.id: t.key for t in teams.by_id.values()}
    table = NflStandings(teams.divisions, teams.conferences, team_results(regular, key_of),
                         seed=office.seed, season=season)
    keys = [t.key for t in teams.by_id.values()]
    schedule = table.strength_of_schedule(keys)
    out = dict.fromkeys(teams.by_id, 0)
    for r in rows:
        if r.round in ROUND_OUT:
            home_won = r.home_score > r.away_score
            loser, winner = (r.away_id, r.home_id) if home_won else (r.home_id, r.away_id)
            out[int(loser)] = ROUND_OUT[r.round]
            if r.round == "super-bowl":
                out[int(winner)] = 5
            else:
                out[int(winner)] = max(out[int(winner)], ROUND_OUT[r.round])
    return sorted(teams.by_id, key=lambda t: (out[t], table.pct(key_of[t]), schedule[key_of[t]], t))


def compensatory(conn: Connection, office: FrontOffice, season: int, count: int) -> list[int]:
    """The clubs given the draft's compensatory picks, the best pick first: for free agents lost in
    ``season``'s free agency over those signed, by what they were paid. Before a career's first
    free agency, and for what is left, clubs that won get them (as they usually do)."""
    lost: dict[int, list[int]] = defaultdict(list)
    signed: Counter[int] = Counter()
    for r in conn.execute(select(nfl_transaction).where(
            nfl_transaction.c.season == season, nfl_transaction.c.kind == "signed",
            nfl_transaction.c.other_id.is_not(None), nfl_transaction.c.minor.is_(False))):
        if r.other_id != r.team_id:
            lost[int(r.other_id)].append(int(r.amount or 0))
            signed[int(r.team_id)] += 1
    claims = sorted(((amount, t) for t, amounts in lost.items()
                     for amount in sorted(amounts, reverse=True)[: max(0, len(amounts)
                                                                       - signed[t])]),
                    key=lambda x: (-x[0], x[1]))
    most = office.defs.draft.max_compensatory
    held: Counter[int] = Counter()
    out: list[int] = []
    for _, t in claims:
        if len(out) < count and held[t] < most:
            out.append(t)
            held[t] += 1
    rng = derive_random(office.seed, "nfl-compensatory", season)
    clubs = sorted(office.rosters)
    while len(out) < count:
        t = pick_weighted(rng, clubs, [0.0 if held[c] >= most else 0.2 + winning(office, c)
                                       for c in clubs])
        out.append(t)
        held[t] += 1
    return out


def set_order(conn: Connection, office: FrontOffice, season: int) -> None:
    """Number every pick of the draft after ``season``, its compensatory picks added."""
    year = season + 1
    sizes = load_history().draft.rounds
    place = {t: i for i, t in enumerate(draft_order(conn, office, season), start=1)}
    own = [k for k in office.picks.values() if k.year == year]
    if not own:  # a league whose picks were never made
        own = [office.add_pick(year=year, rnd=rnd, original=t)
               for rnd in range(1, len(sizes) + 1) for t in sorted(office.rosters)]
    extra = [max(0, size - len(place)) for size in sizes]
    if not any(k.compensatory for k in own):
        given = iter(compensatory(conn, office, season, sum(extra)))
        for rnd, n in enumerate(extra, start=1):
            own += [office.add_pick(year=year, rnd=rnd, original=next(given), compensatory=True)
                    for _ in range(n)]
    overall = 0
    for rnd in range(1, len(sizes) + 1):
        order = sorted((k for k in own if k.round == rnd),
                       key=lambda k: (k.compensatory, k.id if k.compensatory else 0,
                                      place[k.original]))
        for n, pick in enumerate(order, start=1):
            overall += 1
            pick.round_pick, pick.overall = n, overall
            office.touch_pick(pick)


# --- The draft ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Prospect:
    id: int
    key: str
    name: str
    position: str
    college: int  # his college team's id
    overall: int
    grade: float
    seen: float  # as the scouts' board has him
    declared: bool


class DraftRoom:
    """A draft under way: the picks still to come and the prospects still there. Made anew from the
    save at any point (picks made are on their rows)."""

    def __init__(self, office: FrontOffice, year: int, prospects: list[Prospect],
                 made: list[Pick], user: int | None = None) -> None:
        self.office, self.year, self.user = office, year, user
        self.everyone = {p.id: p for p in prospects}
        self.made = made
        gone = {k.player for k in made}
        self.left = [p for p in prospects if p.id not in gone]
        self.coming = sorted((k for k in office.picks.values()
                              if k.year == year and k.player is None and k.overall is not None),
                             key=lambda k: k.overall or 0)
        self.drafted: dict[int, Counter[str]] = defaultdict(Counter)
        for k in made:
            if k.player in self.everyone:
                self.drafted[k.team][self.everyone[k.player].position] += 1
        self._need: dict[tuple[int, str], float] = {}
        self._level: dict[str, float] = {}

    @classmethod
    def load(cls, conn: Connection, office: FrontOffice, meta: CareerMeta,
             user: int | None = None) -> "DraftRoom":
        """The draft after ``meta.season``, as far as it has gone."""
        from cfbcoach.nfl.office import pick_of

        year = meta.season + 1
        _, board = college.draft_board(conn, meta)
        prospects = [Prospect(id=int(e.player_id), key=e.key, position=e.position,
                              name=f"{e.first_name} {e.last_name}", college=int(e.team_id),
                              overall=int(e.overall), grade=float(e.grade), seen=seen,
                              declared=bool(e.declared)) for seen, e in board]
        made = [pick_of(r) for r in conn.execute(select(nfl_pick).where(
            nfl_pick.c.year == year, nfl_pick.c.player_id.is_not(None))
            .order_by(nfl_pick.c.overall))]
        return cls(office, year, prospects, made, user)

    @property
    def on_clock(self) -> Pick | None:
        return self.coming[0] if self.coming and self.left else None

    def pool(self) -> list[Prospect]:
        """The prospects worth a pick: as many as there are picks left. They are the ones the
        college draft would take, so those a club may choose from are too: whoever picks whom, the
        same players leave college football."""
        return self.left[: len(self.coming)]

    def need(self, club: int, position: str) -> float:
        """Grade points for a club's need at a position: its starters against the league's."""
        found = self._need.get((club, position))
        if found is not None:
            return found
        office, d = self.office, self.office.defs.draft
        n = max(1, office.defs.starters[position])

        def level(t: int) -> float:
            best = [p.overall - (3 if office.age(p) >= 31 else 0)
                    for p in office.depth(t, position)[: n + 1]]
            best += [58] * (n + 1 - len(best))
            return sum(best) / len(best)

        if position not in self._level:
            levels = [level(t) for t in sorted(office.rosters)]
            self._level[position] = sum(levels) / len(levels)
        value = max(-d.need_max, min(d.need_max, d.need * (self._level[position] - level(club))))
        if position == "QB":
            starter = office.depth(club, "QB")[:1]
            if not starter or starter[0].overall < 78:
                value += d.qb_need
            elif starter[0].overall >= 86 and office.age(starter[0]) < 34:
                value -= 2 * d.need_max
        if position in ("K", "P", "LS", "FB") and office.depth(club, position):
            value -= 4.0
        self._need[(club, position)] = value
        return value

    def view(self, club: int, p: Prospect) -> float:
        """A prospect's grade as a club's own scouts see him."""
        rng = derive_random(self.office.seed, "nfl-draft-view", self.year, club, p.key)
        return p.seen + normal(rng, 0.0, self.office.defs.draft.view)

    def score(self, club: int, p: Prospect) -> float:
        """What a club thinks of a prospect, its needs in it."""
        return (self.view(club, p) + self.need(club, p.position)
                - self.office.defs.draft.repeat * self.drafted[club][p.position])

    def best(self, club: int) -> Prospect:
        look = self.pool()[: self.office.defs.draft.look]
        return max(look, key=lambda p: (self.score(club, p), -p.id))

    def choose(self, club: int, player_id: int) -> Pick:
        """A club makes the pick on the clock (``Refused``: not its turn, or not in the draft)."""
        pick = self.on_clock
        if pick is None:
            raise Refused("the draft is over")
        if pick.team != club:
            raise Refused(f"the {self.office.name(pick.team)} are on the clock")
        found = next((p for p in self.pool() if p.id == player_id), None)
        if found is None:
            raise Refused("he isn't available in this draft")
        self.left.remove(found)
        self.coming.pop(0)
        self.made.append(pick)
        pick.player = found.id
        self.drafted[club][found.position] += 1
        office = self.office
        office.touch_pick(pick)
        office.log("drafted", team=club, player=found.id, amount=round(
            office.defs.rookies.average(pick.overall or 1) * office.defs.cap.scale(self.year)),
            years=office.defs.rookies.years,
            detail=f"Round {pick.round}, pick {pick.round_pick} (No. {pick.overall})")
        return pick

    def run(self, through_round: int, picks: int | None = None) -> Pick | None:
        """The AI's picks through a round (or the next ``picks`` of them). Stops, with the pick,
        when the user's club is up."""
        office = self.office
        d = office.defs.draft
        total = max(1, sum(load_history().draft.rounds))
        while (pick := self.on_clock) is not None and pick.round <= through_round:
            if pick.team == self.user:
                return pick
            if picks is not None:
                if picks <= 0:
                    return None
                picks -= 1
            rng = derive_random(office.seed, "nfl-draft-swap", self.year, pick.overall)
            if rng.random() < d.swaps * 2.2 / total and pick.round <= 5:
                target = self.pool()[0]
                mine = self.score(pick.team, target)
                buyers = [k.team for k in self.coming[2:14]
                          if k.team not in (pick.team, self.user)
                          and self.score(k.team, target) > mine + 0.5]
                move_up(office, pick, list(dict.fromkeys(buyers)))
                if pick.team == self.user:
                    return pick
            self.choose(pick.team, self.best(pick.team).id)
        return None


def finish_rounds(room: DraftRoom, club: int, through_round: int) -> int:
    """The draft played through a round, the user's club's picks made as the AI would make its
    own. Returns how many of its picks that was."""
    made = 0
    while (pick := room.run(through_round)) is not None:
        room.choose(pick.team, room.best(club).id)
        made += 1
    return made


def college_picks(conn: Connection, year: int) -> list[dict[str, Any]]:
    """The NFL's picks of a draft, for the college side's ``draft_pick`` (empty: the NFL held
    none)."""
    return [{"overall": int(r.overall), "round": int(r.round), "round_pick": int(r.round_pick),
             "player_id": int(r.player_id), "nfl_team_id": int(r.team_id)}
            for r in conn.execute(select(nfl_pick).where(
                nfl_pick.c.year == year, nfl_pick.c.player_id.is_not(None))
                .order_by(nfl_pick.c.overall))]


# --- Rookies report -------------------------------------------------------------------------------


def _newcomers(conn: Connection, meta_season: int, ids: list[int]) -> list[Newcomer]:
    from cfbcoach.history.tables import draft_entry

    schools = {int(r.id): (r.school, r.key) for r in conn.execute(
        select(team.c.id, team.c.school, team.c.key).where(team.c.league == "ncaa"))}
    out = []
    for i in range(0, len(ids), 900):
        for r in conn.execute(select(player, draft_entry.c.team_id.label("college_id")).join(
                draft_entry, (draft_entry.c.player_id == player.c.id)
                & (draft_entry.c.season == meta_season)).where(player.c.id.in_(ids[i:i + 900]))):
            school, key = schools.get(int(r.college_id), (None, None))
            out.append(Newcomer(
                id=int(r.id), key=r.key, name=f"{r.first_name} {r.last_name}",
                position=r.position, overall=int(r.overall), potential=int(r.potential),
                enrolled=int(r.enrolled_season),
                jersey=None if r.jersey is None else int(r.jersey), trait=r.dev_trait,
                college=school, college_key=key))
    return out


def rookies_report(conn: Connection, office: FrontOffice, meta: CareerMeta,
                   user: int | None = None, wanted: Sequence[int] = ()) -> tuple[int, int]:
    """After the college rollover (``meta`` is the new season's): the drafted players join their
    clubs, and each club signs undrafted free agents, a man a round; the user's club those he
    ``wanted``, in his order, as far as they are still there. Returns how many of each."""
    year = meta.season
    done = year - 1
    d = office.defs
    drafted = {int(r.player_id): pick_row for r in conn.execute(select(nfl_pick).where(
        nfl_pick.c.year == year, nfl_pick.c.player_id.is_not(None))) if (pick_row := r) is not None}
    undrafted = _undrafted(conn, office, done, set(drafted))
    camp = d.roster.camp
    order = [t for t in sorted(office.rosters, key=lambda t: (winning(office, t), t))
             if t != user or wanted]
    counts = {t: Counter(office.pros[i].position for i in office.rosters[t]) for t in order}
    for r in drafted.values():
        if int(r.team_id) in counts:
            counts[int(r.team_id)][_position(conn, int(r.player_id))] += 1
    chosen: dict[int, int] = {}
    taken = dict.fromkeys(order, 0)
    waiting = list(undrafted)
    for _ in range(d.draft.udfa):
        for t in order:
            size = sum(counts[t].values())
            if size >= d.roster.offseason:
                continue
            rank = {pid: n for n, pid in enumerate(wanted)} if t == user else {}
            look = sorted(((i, w) for i, w in enumerate(waiting) if w[1] in rank),
                          key=lambda x: rank[x[1][1]]) if t == user \
                else list(enumerate(waiting[:80]))
            for i, (_, pid, position) in look:
                if t == user or counts[t][position] < camp[position]:
                    chosen[pid] = t
                    counts[t][position] += 1
                    taken[t] += 1
                    waiting.pop(i)
                    break
    newcomers = _newcomers(conn, done, sorted({*drafted, *chosen}))
    pros = {p.id: p for p in turn_pro(conn, office, newcomers)}
    calendar = nfl_calendar(done)
    signed = (calendar.dates["draft_closes"] + timedelta(days=1)).isoformat()
    today, office.day = office.day, date.fromisoformat(signed)
    for pid, r in sorted(drafted.items()):
        if pid in pros:
            office.give(pros[pid], int(r.team_id), deals.rookie(
                pid, int(r.team_id), int(r.overall), start=year, signed=signed, defs=d))
    for pid, t in sorted(chosen.items()):
        if pid in pros:
            office.give(pros[pid], t, deals.undrafted(pid, t, start=year, signed=signed, defs=d))
            office.log("undrafted", team=t, player=pid, years=d.rookies.udfa_years, minor=True)
    office.day = today
    return sum(p in pros for p in drafted), sum(p in pros for p in chosen)


def _position(conn: Connection, pid: int) -> str:
    return str(conn.execute(select(player.c.position).where(player.c.id == pid)).scalar())


def _undrafted(conn: Connection, office: FrontOffice, season: int,
               drafted: set[int]) -> list[tuple[float, int, str]]:
    """The class's undrafted players, best first as the clubs see them."""
    from cfbcoach.history.tables import draft_entry

    d = office.defs
    points = d.rookie_scale.points
    found = []
    for r in conn.execute(select(draft_entry.c.player_id, player.c.key, player.c.position,
                                 player.c.overall, player.c.potential)
                          .join(player, player.c.id == draft_entry.c.player_id)
                          .where(draft_entry.c.season == season, player.c.status == "departed",
                                 player.c.years_pro.is_(None))):
        if int(r.player_id) in drafted:
            continue
        worth = interpolate(points.get(r.position, points["default"]), float(r.overall))
        found.append((worth + 0.2 * max(0, int(r.potential) - int(r.overall)), int(r.overall),
                      int(r.player_id), r.key, r.position))
    found.sort(key=lambda x: (-x[0], -x[1], x[2]))
    out = []
    for worth, overall, pid, key, position in found[:900]:
        rng = derive_random(office.seed, "nfl-undrafted", season, key)
        out.append((worth + 0.1 * overall + normal(rng, 0.0, d.draft.udfa_grade_sd), pid, position))
    out.sort(key=lambda x: (-x[0], x[1]))
    return out
