"""The NFL's front offices (docs/NFL.md, N3) on a generated world and the fake simulator: every club
legal through a year, the actions' rules, one draft shown in both leagues, the user's club left
alone, trades with a reason when refused, and a save from before them (v12) gaining them."""

from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import start_career
from cfbcoach.history.tables import draft_pick
from cfbcoach.history.views import draft as college_draft
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl import front_queries, market, squads, trades
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.health import illegal
from cfbcoach.nfl.office import (
    FranchiseTag,
    FrontOffice,
    PickUpOption,
    PracticeSquad,
    Refused,
    Release,
    ReSign,
    Restructure,
    Sign,
    Trade,
)
from cfbcoach.nfl.season import ensure
from cfbcoach.nfl.tables import nfl_pick, nfl_transaction
from cfbcoach.nfl.teams import load_nfl_teams
from cfbcoach.persistence.database import check_schema, open_database, write_meta
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.schema import news, player


def _office(conn: Connection) -> FrontOffice:
    meta = read_career(conn)
    return FrontOffice.load(conn, seed=meta.seed, season=meta.season,
                            day=date.fromisoformat(meta.game_date),
                            teams=load_nfl_teams(conn, meta.season))


def _start(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


@pytest.fixture(scope="module")
def july(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """A new career on July 1: read only (each test loads its own office and never saves it)."""
    engine = _start(generated_world, tmp_path_factory.mktemp("nfl-july"))
    yield engine
    engine.dispose()


@pytest.fixture
def office(july: Engine) -> Iterator[FrontOffice]:
    with july.connect() as conn:
        yield _office(conn)


# --- Setup ---------------------------------------------------------------------------------------


def test_every_club_starts_legal_with_a_spread_of_room(office: FrontOffice) -> None:
    assert illegal(office) == []
    assert all(p.contract is not None for p in office.pros.values() if p.team is not None)
    rooms = sorted(office.room(t) for t in office.rosters)
    assert rooms[0] >= 0 and rooms[-1] - rooms[0] > 20_000_000
    kinds = Counter(p.contract.kind for p in office.pros.values() if p.contract is not None)
    assert kinds["rookie"] > 400 and kinds["veteran"] > 400
    held = Counter((k.team, k.year) for k in office.picks.values())
    assert all(held[(t, y)] == 7 for t in office.rosters for y in (2027, 2028))


def test_the_setup_is_the_same_for_a_seed(generated_world: Path, tmp_path: Path) -> None:
    dumps = []
    for name in ("one", "two"):
        engine = open_copy(generated_world, tmp_path / name)
        with engine.connect() as conn:
            _strip(conn)
            start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
            dumps.append([tuple(r) for r in conn.execute(text(
                "SELECT * FROM nfl_contract ORDER BY id"))])
        engine.dispose()
    assert dumps[0] and dumps[0] == dumps[1]


# --- The actions ---------------------------------------------------------------------------------


def _someone(office: FrontOffice, left: int | None = None, kind: str | None = None
             ) -> tuple[int, int]:
    """The league's best player on a deal of this ``kind`` with ``left`` seasons: (club, him)."""
    for p in sorted(office.pros.values(), key=lambda p: (-p.overall, p.id)):
        c = p.contract
        if c is not None and p.team is not None and kind in (None, c.kind) \
                and left in (None, c.years_left(office.year)):
            return p.team, p.id
    raise AssertionError(f"nobody on a {kind} deal with {left} seasons")


def test_a_free_agent_signs_for_what_he_asks_and_not_less(office: FrontOffice) -> None:
    office.offseason = True
    office.ask_level = 1.0
    team = max(office.rosters, key=office.room)
    i = min(office.rosters[team], key=lambda x: office.pros[x].overall)
    office.apply(Release(team, i))
    star = max((office.pros[x] for x in office.free), key=office.ask)
    low = office.propose(Sign(team, star.id, Terms(1, 100_000)))
    assert not low.ok and "wants about" in str(low.reason)
    long = office.propose(Sign(team, star.id, Terms(6, office.ask(star))))
    assert not long.ok and "1 to 5 years" in str(long.reason)
    before = office.used(team)
    verdict = office.apply(Sign(team, star.id, Terms(1, office.ask(star))))
    assert star.team == team and star.id not in office.free
    assert office.used(team) - before == verdict.cap_change
    again = office.propose(Sign(team, star.id))
    assert not again.ok and "plays for" in str(again.reason)


def test_nobody_goes_over_the_cap(office: FrontOffice) -> None:
    team = min(office.rosters, key=office.room)
    office.offseason = True
    i = min(office.rosters[team], key=lambda x: office.pros[x].overall)
    office.apply(Release(team, i))
    p = office.pros[max(office.free, key=lambda x: office.pros[x].overall)]
    terms = Terms(1, office.room(team) + 60_000_000)
    refused = office.propose(Sign(team, p.id, terms))
    assert not refused.ok and "over the salary cap" in str(refused.reason)
    with pytest.raises(Refused):
        office.apply(Sign(team, p.id, terms))


def test_a_cut_costs_its_dead_money(office: FrontOffice) -> None:
    team, pid = _someone(office, kind="veteran", left=2)
    contract = office.pros[pid].contract
    assert contract is not None
    now, after = contract.dead(office.year, late=True)
    verdict = office.apply(Release(team, pid))
    assert verdict.dead_money == now + after
    assert office.dead[(office.year, team)] >= now and office.pros[pid].team is None
    assert not office.propose(Release(team, pid)).ok


def test_a_restructure_makes_room_now(office: FrontOffice) -> None:
    team, pid = _someone(office, kind="veteran", left=3)
    room = office.room(team)
    office.apply(Restructure(team, pid))
    assert office.room(team) > room
    club, last = _someone(office, left=1)
    assert "last year" in str(office.propose(Restructure(club, last)).reason)


def test_re_signing_the_tag_and_the_option_have_their_rules(office: FrontOffice) -> None:
    club, longer = _someone(office, left=2)
    assert "signed through" in str(office.propose(FranchiseTag(club, longer)).reason)
    team = max(office.rosters, key=lambda t: office.defs.cap.cap(2027) - office.committed(t, 2027))
    p = max((q for i in office.rosters[team] if (q := office.pros[i]).contract is not None
             and q.contract.years_left(2026) == 1), key=lambda q: (q.overall, q.id))
    own = p.id
    terms = Terms(1, max(office.ask(p), office.market(p)))
    assert office.propose(ReSign(team, own, terms)).ok
    office.apply(FranchiseTag(team, own))
    assert p.contract is not None and p.contract.kind == "tag" and p.contract.end == 2027
    other = next(i for i in sorted(office.rosters[team]) if i != own
                 and (c := office.pros[i].contract) is not None and c.years_left(2026) == 1)
    assert "one a year" in str(office.propose(FranchiseTag(team, other)).reason)
    club, veteran = _someone(office, kind="veteran")
    assert "first-round" in str(office.propose(PickUpOption(club, veteran)).reason)


def test_practice_squads_wait_for_the_season(office: FrontOffice) -> None:
    team = min(office.rosters)
    pid = min(office.free)
    assert "final cutdown" in str(office.propose(PracticeSquad(team, pid)).reason)
    squads.cutdown(office)
    assert illegal(office) == []
    squad = [i for i in office.rosters[team] if office.pros[i].slot == "practice"]
    assert 13 <= len(squad) <= 16 and len(office.active(team)) <= 53
    best = office.defs.roster.practice_best
    assert all(p.overall <= best for p in office.pros.values() if p.slot == "practice")
    young = [i for i in sorted(office.free)
             if office.pros[i].years_pro <= 2 and office.pros[i].overall <= best]
    for i in young[: 16 - len(squad)]:
        office.apply(PracticeSquad(team, i))
    assert "full" in str(office.propose(PracticeSquad(team, young[-1])).reason)


def test_a_trade_offer_gets_an_answer_and_a_reason(office: FrontOffice) -> None:
    a, b = sorted(office.rosters)[:2]
    star = max((office.pros[i] for i in office.rosters[b] if office.pros[i].position != "QB"),
               key=lambda p: trades.player_points(office, p))
    late = [k for k in office.picks.values() if k.team == a and k.round == 7 and k.year == 2027]
    poor = trades.evaluate_trade(office, Trade(a, b, picks=(late[0].id,), other_players=(star.id,)))
    assert not poor.ok and poor.reason
    nothing = trades.evaluate_trade(office, Trade(a, b, other_players=(star.id,)))
    assert "both clubs must give something" in nothing.reason.lower()
    theirs = trades.evaluate_trade(office, Trade(b, a, picks=(late[0].id,)
                                                 , other_players=(min(office.rosters[a]),)))
    assert "don't hold that pick" in theirs.reason
    first = next(k for k in office.picks.values() if k.team == a and k.round == 1)
    seventh = next(k for k in office.picks.values() if k.team == b and k.round == 7)
    gift = Trade(a, b, picks=(first.id,), other_picks=(seventh.id,))
    assert trades.evaluate_trade(office, gift).ok
    office.apply(gift)
    assert first.team == b and seventh.team == a


def test_the_ai_leaves_the_users_club_alone(office: FrontOffice) -> None:
    mine = sorted(office.rosters)[4]
    before = {i: office.pros[i].contract for i in sorted(office.rosters[mine])}
    picks = {k.id for k in office.picks.values() if k.team == mine}
    market.options(office, mine)
    market.resign(office, mine)
    market.tags(office, mine)
    trades.ai_trades(office, 30, "test", mine)
    market.comply(office, mine)
    assert {i: office.pros[i].contract for i in sorted(office.rosters[mine])} == before
    assert {k.id for k in office.picks.values() if k.team == mine} == picks
    # Free agency: only a deal he offers himself reaches his club.
    office.offseason = True
    market.wave(office, 0, mine)
    assert set(before) == office.rosters[mine]


# --- A year ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def year(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
         ) -> Iterator[dict[str, Any]]:
    """A career through a season and its offseason: what was wrong at each stop, the draft on the
    pages before and after the rollover, and the new season."""
    engine = _start(generated_world, tmp_path_factory.mktemp("nfl-year"))
    out: dict[str, Any] = {"illegal": {}}
    with engine.connect() as conn:
        advance(conn, "date", until=date(2026, 9, 8), sim=FakeSim())
        out["illegal"]["cutdown"] = illegal(_office(conn))
        advance(conn, "season_end", sim=FakeSim())
        out["illegal"]["january"] = illegal(_office(conn))
        out["levels"] = dict(_office(conn).meta["levels"])
        stops = []
        for _ in range(12):
            if read_career(conn).game_date >= "2027-05-01":
                break
            advance(conn, "week", sim=FakeSim())
            stops.append(read_career(conn).game_date)
        out["stops"] = stops
        out["illegal"]["may"] = illegal(_office(conn))
        out["night"] = front_queries.draft(conn)
        out["college_night"] = college_draft(conn, 2027, None)
        out["drafted_status"] = {r.status for r in conn.execute(select(player.c.status).join(
            nfl_pick, nfl_pick.c.player_id == player.c.id))}
        out["news"] = [r.headline for r in conn.execute(select(news.c.headline).where(
            news.c.kind == "draft"))]
        advance(conn, "next_season", sim=FakeSim())
        out["illegal"]["july"] = illegal(_office(conn))
        out["after"] = front_queries.draft(conn)
        out["college_after"] = college_draft(conn, 2027, None)
        out["rookies"] = {int(r.id): r for r in conn.execute(select(player).where(
            player.c.years_pro == 0))}
        out["picks"] = [dict(r._mapping) for r in conn.execute(select(draft_pick).where(
            draft_pick.c.year == 2027))]
        out["moves"] = Counter(conn.execute(select(nfl_transaction.c.kind)).scalars())
        out["former"] = front_queries.former_players(conn)
        out["books"] = front_queries.club_books(conn, "kansas-city-chiefs")
        out["agents"] = front_queries.free_agents(conn)
        out["trades"] = front_queries.transactions(conn, group="trades")
        out["contract"] = front_queries.player_contract(
            conn, out["books"]["players"][0]["player"]["id"])
        out["office"] = _office(conn)
    engine.dispose()
    yield out


def test_every_club_stays_legal_through_the_year(year: dict[str, Any]) -> None:
    assert year["illegal"] == {"cutdown": [], "january": [], "may": [], "july": []}


def test_the_offseason_stops_where_there_is_news(year: dict[str, Any]) -> None:
    assert "2027-03-11" in year["stops"] and "2027-05-01" in year["stops"]


def test_one_draft_in_both_leagues(year: dict[str, Any]) -> None:
    night = {p["player"]["id"]: (p["overall"], p["team"]["key"], p["college"]["key"])
             for r in year["night"]["rounds"] for p in r["picks"]}
    assert len(night) == 257
    for page in ("college_night", "college_after"):
        shown = {p["player"]["id"]: (p["overall"], p["nfl_team"]["key"], p["team"]["key"])
                 for r in year[page]["rounds"] for p in r["picks"]}
        assert shown == night
    assert {p["player_id"] for p in year["picks"]} == set(night)
    # College players until the new season starts, pros on those rosters from then.
    assert "active" in year["drafted_status"] or "drafted" in year["drafted_status"]
    rookies = year["rookies"]
    assert set(night) <= set(rookies)
    assert all(rookies[i].college_key == college and rookies[i].birth_date
               for i, (_, _, college) in night.items())
    clubs = year["office"].teams.by_id
    kept = [i for i, (_, club, _) in night.items() if rookies[i].team_id is not None
            and clubs[rookies[i].team_id].key == club]
    assert len(kept) >= 245  # a few are cut or traded before July 1


def test_rookies_come_in_on_the_nfls_scale(year: dict[str, Any]) -> None:
    rookies = year["rookies"]
    first = [rookies[p["player"]["id"]].overall for p in year["night"]["rounds"][0]["picks"]]
    last = [rookies[p["player"]["id"]].overall for p in year["night"]["rounds"][6]["picks"]]
    assert 62 <= sum(first) / len(first) <= 82
    assert sum(first) / len(first) > sum(last) / len(last)
    office = year["office"]
    top = office.pros[year["night"]["rounds"][0]["picks"][0]["player"]["id"]]
    assert top.contract is not None and top.contract.pick == 1 and top.contract.years == 4
    assert len(rookies) > 400  # undrafted free agents too


def test_the_year_had_every_kind_of_move(year: dict[str, Any]) -> None:
    moves = year["moves"]
    for kind in ("signed", "resigned", "released", "waived", "traded", "retired", "drafted",
                 "undrafted", "practice"):
        assert moves[kind] > 0, kind
    assert moves["drafted"] == 257


def test_ratings_hold_their_level(year: dict[str, Any]) -> None:
    from cfbcoach.nfl.careers import levels

    office = year["office"]
    now = levels(office)
    # Not fullbacks: nobody starts one, and how many clubs carry one moves the average.
    started = {k: v for k, v in year["levels"].items() if office.defs.starters[k]}
    assert len(started) >= 15
    assert all(abs(now[k] - v) < 2.5 for k, v in started.items())


def test_the_pages_answer(year: dict[str, Any]) -> None:
    books = year["books"]
    assert books["season"] == 2027 and books["cap"]["cap"] > 301_200_000
    assert books["cap"]["room"] == books["cap"]["limit"] - books["cap"]["used"]
    assert books["roster"]["active"] <= 90 and len(books["ahead"]) == 3
    assert year["contract"]["contract"]["hit"] == books["players"][0]["contract"]["hit"]
    assert year["agents"]["players"] and year["agents"]["players"][0]["asks"] > 0
    assert all(m["trade"]["sent"] and m["trade"]["received"] for m in year["trades"]["moves"])
    mine = [p for p in year["former"]["players"] if p["yours"]]
    assert mine and all(p["school"]["key"] == USER for p in mine)
    assert any("drafted" in h for h in year["news"])


# --- Saves from before the front offices ----------------------------------------------------------


def _strip(conn: Connection) -> None:
    """The world as version 12 had it: no contracts, no front office."""
    for name in ("nfl_contract", "nfl_dead_money", "nfl_cap", "nfl_pick", "nfl_transaction",
                 "nfl_slot"):
        conn.execute(text(f"DELETE FROM {name}"))
    conn.execute(text("DELETE FROM game_meta WHERE key = 'nfl-front'"))


@pytest.mark.parametrize("until", [date(2026, 8, 1), date(2026, 10, 20), date(2027, 2, 1)])
def test_a_v12_save_gains_the_front_offices(generated_world: Path, tmp_path: Path,
                                            until: date) -> None:
    engine = _start(generated_world, tmp_path / "saves")
    path = Path(str(engine.url.database))
    with engine.connect() as conn:
        if until > date(2026, 7, 1):
            advance(conn, "date", until=min(until, date(2026, 12, 1)), sim=FakeSim())
        if until > date(2027, 1, 1):
            advance(conn, "season_end", sim=FakeSim())
        conn.commit()
    with engine.begin() as conn:
        for name in ("nfl_contract", "nfl_dead_money", "nfl_cap", "nfl_pick", "nfl_transaction",
                     "nfl_slot", "nfl_season_stat"):
            conn.execute(text(f"DROP TABLE {name}"))
        conn.execute(text("DELETE FROM game_meta WHERE key = 'nfl-front'"))
    write_meta(engine, {"schema_version": 12})
    engine.dispose()
    engine = open_database(path)
    assert migrate(engine) == 12
    check_schema(engine)
    with engine.connect() as conn:
        ensure(conn, read_career(conn))
        conn.commit()
        assert illegal(_office(conn)) == []
        advance(conn, "next_season", sim=FakeSim())
        assert read_career(conn).season == 2027
        assert illegal(_office(conn)) == []
        assert front_queries.draft(conn, 2027)["held"]
    engine.dispose()


def test_minimum_deals_are_for_those_nobody_wants(office: FrontOffice) -> None:
    office.offseason = True
    office.ask_level = 1.0
    p = max((office.pros[i] for i in office.pros if office.pros[i].team is not None),
            key=lambda q: q.overall)
    team = p.team
    assert team is not None
    office.apply(Release(team, p.id))
    refused = office.propose(Sign(team, p.id))
    assert not refused.ok and "wants about" in str(refused.reason)
    assert deals.minimum_salary(p.years_pro, office.year) < office.ask(p)
