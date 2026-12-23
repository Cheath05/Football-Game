"""The user as an NFL general manager (docs/NFL.md, N4b) on a generated world and the fake
simulator: his club left to him, every move through the office's rules, nothing to farm, the cap
right to the dollar whatever he does, his assistant (all switches on is the AI's league; ignored,
the club stays legal), the stops, the one draft, and the API."""

import random
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from gm_player import GmPlayer, as_user, cap_by_hand, watching
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import start_career
from cfbcoach.nfl import gm_actions, gm_views, user_stops
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.gm import GmState, load_office, open_office, read_gm, write_gm
from cfbcoach.nfl.gm_trades import finds, look_for_offers, tradeable
from cfbcoach.nfl.health import illegal
from cfbcoach.nfl.office import (
    FranchiseTag,
    FrontOffice,
    Refused,
    Release,
    Restructure,
    Sign,
    Trade,
)
from cfbcoach.nfl.squads import short_at
from cfbcoach.nfl.tables import nfl_pick
from cfbcoach.nfl.trades import evaluate_trade, pick_points, player_points

CLUB_KEY = "cleveland-browns"


def _start(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


def _club(conn: Connection) -> int:
    return load_office(conn, read_career(conn)).teams.by_key[CLUB_KEY].id


@pytest.fixture(scope="module")
def july(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    engine = _start(generated_world, tmp_path_factory.mktemp("gm-july"))
    yield engine
    engine.dispose()


@pytest.fixture
def desk(july: Engine) -> Iterator[Connection]:
    """The user's club on July 1; what a test changes is rolled back."""
    with july.connect() as conn, as_user(_club(conn)):
        yield conn
        conn.rollback()


@pytest.fixture
def office(desk: Connection) -> FrontOffice:
    """The league with the user acting in it, never saved."""
    return open_office(desk, read_career(desk), _club(desk))


def _me(office: FrontOffice) -> int:
    assert office.acting is not None
    return office.acting


def _free_agent(office: FrontOffice, skip: int = 0) -> int:
    ranked = sorted(office.free, key=lambda i: (-office.share(office.pros[i]), i))
    return ranked[skip]


# --- Contracts -----------------------------------------------------------------------------------


def test_nobody_signs_under_his_market(office: FrontOffice) -> None:
    me = _me(office)
    office.ask_level = 0.4  # deep in the summer: the AI's asking prices have fallen
    p = office.pros[_free_agent(office)]
    market = office.market(p)
    cheap = office.propose(Sign(me, p.id, Terms(1, round(0.5 * market), 0.5, 1.0)))
    assert not cheap.ok and "wants about" in str(cheap.reason)
    # Several years of it are at the full market, and nothing guaranteed costs more.
    long = office.propose(Sign(me, p.id, Terms(4, round(0.8 * market), 0.2, 0.5)))
    assert not long.ok
    assert office.wants(p, Terms(3, market, 0.0, 0.0)) > office.wants(p, Terms(3, market, 0.2, 0.6))


def test_a_player_he_let_go_wont_come_back(office: FrontOffice) -> None:
    me = _me(office)
    p = max((office.pros[i] for i in office.rosters[me]
             if (c := office.pros[i].contract) is not None and c.average > 3_000_000),
            key=lambda p: -p.overall)
    office.apply(Release(me, p.id))
    again = office.propose(Sign(me, p.id, Terms(1, 3 * office.market(p), 0.5, 1.0)))
    assert not again.ok and "let" in str(again.reason)


def test_what_he_just_signed_has_no_trade_value(office: FrontOffice) -> None:
    me = _me(office)
    room = max(office.room(me), 0)
    who = next(p for i in sorted(office.free, key=lambda i: -office.pros[i].overall)
               if office.wants(p := office.pros[i], Terms(1, office.market(p), 0.3, 0.8)) < room)
    office.apply(Sign(me, who.id, Terms(1, round(1.1 * office.wants(
        who, Terms(1, office.market(who), 0.3, 0.8))), 0.3, 0.8)))
    assert who.id in office.fresh
    for other in sorted(office.rosters):
        if other == me:
            continue
        late = max((k for k in office.picks.values() if k.team == other and k.year == 2028),
                   key=lambda k: k.round)
        answer = evaluate_trade(office, Trade(me, other, (who.id,), (), (), (late.id,)))
        assert not answer.ok


def test_next_years_cap_cant_be_mortgaged(office: FrontOffice) -> None:
    """Restructure everybody, sign with everything in bonuses: a rule stops it in time."""
    me, year = _me(office), office.year
    said = set()
    for i in sorted(office.rosters[me]):
        v = office.propose(Restructure(me, i))
        if v.ok:
            office.apply(Restructure(me, i))
        else:
            said.add(str(v.reason))
    for n in range(40):
        p = office.pros[_free_agent(office, n)]
        deal = Sign(me, p.id, Terms(5, 3 * office.market(p), 1.0, 1.0))
        if office.propose(deal).ok:
            office.apply(deal)
    assert office.sunk(me, year + 1) <= round(office.gm.sunk_most * office.defs.cap.cap(year + 1))
    assert office.room(me) >= 0 and office.used(me) == cap_by_hand(office, me)


def test_the_tag_has_its_window_and_a_tagged_player_isnt_traded(office: FrontOffice) -> None:
    me = _me(office)
    p = max((office.pros[i] for i in office.rosters[me]
             if (c := office.pros[i].contract) is not None and c.years_left(office.year) == 1),
            key=lambda p: p.overall)
    early = office.propose(FranchiseTag(me, p.id))
    assert not early.ok and "two weeks after the Super Bowl" in str(early.reason)
    office.meta["steps"] = ["retirements"]
    office.offseason = False
    office.gm = office.gm.model_copy(update={"sunk_most": 9.0})
    office.caps[(office.year + 1, me)] = (900_000_000, 0)
    first = office.tag_for(p)
    done = office.propose(FranchiseTag(me, p.id))
    if done.ok:
        office.apply(FranchiseTag(me, p.id))
        assert office.tag_for(p) > first  # a second one in a row costs more
        other = next(t for t in sorted(office.rosters) if t != me)
        k = next(k for k in office.picks.values() if k.team == other)
        no = office.propose(Trade(me, other, (p.id,), (), (), (k.id,)))
        assert not no.ok and "tag" in str(no.reason)
    else:
        assert "cap" in str(done.reason)


def test_a_quote_says_what_signing_does(desk: Connection) -> None:
    """The bid sheet's numbers are what happens: the answer, the cap now and next year."""
    me = _club(desk)
    for a in gm_views.free_agency(desk)["players"][:12]:
        pid = a["player"]["id"]
        deal = gm_views.player_sheet(desk, pid)["deal"]
        t = deal["terms"]
        terms = Terms(t["years"], t["average"], t["bonus"], t["guaranteed"])
        said = gm_views.quote(desk, pid, terms)
        before = load_office(desk, read_career(desk))
        try:
            gm_actions.offer(desk, pid, terms)
        except CareerError as no:
            assert not said["ok"] and str(no) == said["reason"]
            continue
        assert said["ok"]
        after = load_office(desk, read_career(desk))
        assert after.used(me) - before.used(me) == said["cap_now"]
        assert after.committed(me, after.year + 1) - before.committed(me, after.year + 1) \
            == said["cap_next"]
        assert after.room(me) == said["room_after"]


# --- Trades --------------------------------------------------------------------------------------


def _wealth(office: FrontOffice, club: int) -> float:
    """What the club has by the trade values anyone would use: players and picks."""
    return sum(max(0.0, player_points(office, office.pros[i])) for i in office.rosters[club]) \
        + sum(pick_points(office, k) for k in office.picks.values() if k.team == club)


def test_no_chain_of_trades_makes_something_from_nothing(office: FrontOffice) -> None:
    """Hundreds of trades, each asked for and accepted: he never has more than he started with."""
    me, rng = _me(office), random.Random(7)
    start = _wealth(office, me)
    made, last = 0, start
    for _ in range(140):
        other = rng.choice([t for t in sorted(office.rosters) if t != me])
        if rng.random() < 0.6:
            p = rng.choice(tradeable(office, other)[:25])
            want = Trade(me, other, other_players=(p.id,))
        else:
            k = rng.choice(sorted((k for k in office.picks.values() if k.team == other),
                                  key=lambda k: k.id))
            want = Trade(me, other, other_picks=(k.id,))
        found = finds(office, want)
        if not found:
            continue
        office.apply(rng.choice(found))
        made += 1
        now = _wealth(office, me)
        assert now <= last + 1.0
        last = now
        assert office.used(me) == cap_by_hand(office, me) and office.room(me) >= 0
    assert made > 40 and last < start


def test_small_pieces_dont_add_up_to_a_big_one(office: FrontOffice) -> None:
    me = _me(office)
    late = [k for k in office.picks.values() if k.team == me and k.round >= 4]
    for other in sorted(office.rosters):
        if other == me:
            continue
        first = next((k for k in office.picks.values()
                      if k.team == other and k.round == 1 and k.year == office.year + 1), None)
        if first is not None:
            assert not evaluate_trade(office, Trade(me, other, picks=tuple(k.id for k in late),
                                                    other_picks=(first.id,))).ok


def test_what_a_club_asks_for_it_accepts(office: FrontOffice) -> None:
    me = _me(office)
    asked = 0
    for other in [t for t in sorted(office.rosters) if t != me][:8]:
        p = tradeable(office, other)[4]
        for deal in finds(office, Trade(me, other, other_players=(p.id,))):
            asked += 1
            assert evaluate_trade(office, deal).ok
            # One piece less isn't enough.
            for k in deal.picks:
                less = Trade(me, other, deal.players, tuple(x for x in deal.picks if x != k),
                             deal.other_players)
                assert not (less.players or less.picks) or not evaluate_trade(office, less).ok
    assert asked > 4


def test_offers_come_with_a_deal_the_club_means(office: FrontOffice) -> None:
    me, state = _me(office), GmState(club=CLUB_KEY)
    offers = [o for n in range(12) for o in look_for_offers(office, me, state, f"t{n}", 1)]
    assert offers and len(state.open_offers(office.day)) <= office.gm.offers.max_open
    for o in offers:
        deal = Trade(me, o.club, tuple(o.mine), tuple(o.my_picks), tuple(o.theirs),
                     tuple(o.their_picks))
        assert evaluate_trade(office, deal).ok
        assert date.fromisoformat(o.expires) > office.day and o.text


# --- His assistant, and the pages in July ---------------------------------------------------------


def test_the_office_page(desk: Connection) -> None:
    page = gm_views.front_office(desk)
    assert [y["season"] for y in page["years"]] == [2026, 2027, 2028, 2029]
    me = _club(desk)
    office = load_office(desk, read_career(desk))
    assert page["years"][0]["room"] == office.room(me)
    assert len(page["players"]) == len(office.rosters[me])
    assert {a["key"] for a in page["assistant"]["areas"]} == {
        "contracts", "free_agency", "trades", "squads", "draft"}
    assert not any(a["on"] for a in page["assistant"]["areas"])
    # Every move of every player says yes or why not.
    for r in page["players"][:20]:
        for a in gm_views.player_sheet(desk, r["player"]["id"])["actions"]:
            assert a["ok"] or a["reason"]


def test_a_switch_and_its_log(desk: Connection) -> None:
    meta = read_career(desk)
    gm_actions.switch(desk, "trades", True)
    state = read_gm(desk, meta)
    assert state.runs("trades") and not state.runs("draft") and state.log[-1].area == "trades"
    gm_actions.switch(desk, "trades", False)
    assert not read_gm(desk, meta).runs("trades")


def test_a_new_club_starts_afresh_but_for_the_switches(desk: Connection) -> None:
    meta = read_career(desk)
    write_gm(desk, GmState(club="chicago-bears", auto={"draft": True}, undrafted=[1]))
    state = read_gm(desk, meta)
    assert state.runs("draft") and state.undrafted == [] and state.club == meta.team


def test_nothing_waits_in_college(july: Engine) -> None:
    with july.connect() as conn:
        assert user_stops.pending(conn, read_career(conn), date(2027, 7, 1)) == []


# --- Years ---------------------------------------------------------------------------------------


def _dump(conn: Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Every table of the save but the settings rows that are the user's own."""
    names = [r[0] for r in conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"))]
    return {n: sorted((tuple(r) for r in conn.execute(text(f'SELECT * FROM "{n}"'))
                       if not (n == "game_meta" and r[0] == "nfl-gm")), key=repr)
            for n in names}


def _year(world: Path, folder: Path, who: str) -> dict[str, Any]:
    """A year of a career whose user runs the Browns too: ``who`` acts, ignores it, leaves it all
    to his assistant, or (``nobody``) coaches in college only."""
    engine = _start(world, folder)
    out: dict[str, Any] = {"illegal": [], "cap": [], "short": []}
    with engine.connect() as conn:
        club = _club(conn)
        player = GmPlayer(club, seed=3, pokes=3 if who == "acts" else 0)

        def after(conn: Connection, day: date, kind: str) -> None:
            office = load_office(conn, read_career(conn))
            out["illegal"] += [f"{day} {kind}: {x}" for x in illegal(office)]
            if office.used(club) != cap_by_hand(office, club):
                out["cap"].append(f"{day} {kind}")
            if who != "acts" and not office.offseason and short_at(office, club):
                out["short"].append(f"{day} {kind}: {short_at(office, club)}")
            if kind == "nfl_draft_end":
                out["rookies"] = gm_views.front_office(conn)["rookies"]

        if who == "nobody":
            advance(conn, "next_season", sim=FakeSim())
        else:
            with watching(player, act=who == "acts", after=after):
                if who == "assistant":
                    write_gm(conn, GmState(club=USER, auto=dict.fromkeys(
                        ("contracts", "free_agency", "trades", "squads", "draft"), True)))
                    conn.commit()
                advance(conn, "next_season", sim=FakeSim())
                out["state"] = read_gm(conn, read_career(conn))
        out["dump"] = _dump(conn)
        out["drafted"] = {int(i) for i in conn.execute(select(nfl_pick.c.player_id).where(
            nfl_pick.c.year == 2027)).scalars() if i is not None}
    engine.dispose()
    return out | {"player": player}


@pytest.fixture(scope="module")
def years(generated_world: Path, tmp_path_factory: pytest.TempPathFactory
          ) -> dict[str, dict[str, Any]]:
    return {who: _year(generated_world, tmp_path_factory.mktemp(f"gm-{who}"), who)
            for who in ("nobody", "assistant", "ignores", "acts")}


def test_with_every_switch_on_it_is_the_ais_league(years: dict[str, dict[str, Any]]) -> None:
    mine, theirs = years["assistant"]["dump"], years["nobody"]["dump"]
    assert [t for t in theirs if mine[t] != theirs[t]] == []
    state = years["assistant"]["state"]
    assert {x.area for x in state.log} >= {"contracts", "free_agency", "squads", "draft"}
    assert years["assistant"]["player"].stops == []


@pytest.mark.parametrize("who", ["ignores", "acts"])
def test_every_club_stays_legal_and_the_cap_right(years: dict[str, dict[str, Any]],
                                                  who: str) -> None:
    year = years[who]
    assert year["illegal"] == [] and year["cap"] == [] and year["short"] == []
    assert year["player"].problems == []


def test_a_user_who_ignores_it_is_told_what_was_done(years: dict[str, dict[str, Any]]) -> None:
    state, stops = years["ignores"]["state"], years["ignores"]["player"].stops
    forced = [x for x in state.log if x.forced]
    assert {x.area for x in forced} >= {"squads", "draft"}
    kinds = Counter(s.key.split("-")[0] for s in stops)
    assert kinds["cutdown"] == kinds["waivers"] == kinds["resign"] == 1
    assert kinds["wave"] >= 3 and kinds["draft"] >= 1
    assert len({s.key for s in stops}) == len(stops)


def test_the_spring_says_what_the_rookies_will_cost(years: dict[str, dict[str, Any]]) -> None:
    bill = years["ignores"]["rookies"]
    assert bill["picks"] >= 5 and bill["cost"] > 1_000_000


def test_a_user_who_acts_gets_things_done(years: dict[str, dict[str, Any]]) -> None:
    done, refused = years["acts"]["player"].done, years["acts"]["player"].refused
    assert done["bid"] and done["pick"] and done["trade"] and done["resign"] + done["tag"]
    assert sum(refused.values()) > 5
    assert years["acts"]["state"].results


def test_the_same_players_leave_college_whoever_picks(years: dict[str, dict[str, Any]]) -> None:
    assert len(years["nobody"]["drafted"]) > 200
    assert years["acts"]["drafted"] == years["nobody"]["drafted"] == years["ignores"]["drafted"]


# --- The API -------------------------------------------------------------------------------------


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        assert client.get("/api/nfl/gm/office").status_code == 409
        started = client.post("/api/career/new", json={
            "slot": 1, "mode": "classic", "team": USER, "coach": "Pat Smith"})
        assert started.status_code == 200, started.text
        yield client
    session.close_all()


def test_the_api_is_for_nfl_users(api: TestClient) -> None:
    assert api.get("/api/nfl/gm/office").status_code == 404
    assert api.post("/api/nfl/gm/test", json={"team": CLUB_KEY}).status_code == 404


def test_the_gm_api(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CFBCOACH_TEST_HOOKS", "1")
    assert api.post("/api/nfl/gm/test", json={"team": "nobody"}).status_code == 404
    assert api.post("/api/nfl/gm/test", json={"team": CLUB_KEY}).status_code == 200
    page = api.get("/api/nfl/gm/office").json()
    assert page["team"]["key"] == CLUB_KEY
    man = page["players"][-1]["player"]["id"]
    sheet = api.get(f"/api/nfl/gm/players/{man}").json()
    assert {a["kind"] for a in sheet["actions"]} >= {"release", "restructure"}
    gone = api.post(f"/api/nfl/gm/players/{man}/move", json={"kind": "release"})
    assert gone.status_code == 200 and gone.json()["text"]
    again = api.post(f"/api/nfl/gm/players/{man}/move", json={"kind": "release"})
    assert again.status_code in (404, 422) and again.json()["detail"]
    agent = api.get("/api/nfl/gm/market").json()["players"][0]["player"]["id"]
    low = {"years": 1, "average": 900_000, "bonus": 0, "guaranteed": 0}
    quote = api.post(f"/api/nfl/gm/players/{agent}/quote", json=low).json()
    assert not quote["ok"] and quote["reason"]
    assert api.post(f"/api/nfl/gm/players/{agent}/offer", json=low).status_code == 422
    assert api.post(f"/api/nfl/gm/players/{agent}/offer",
                    json=low | {"bonus": 1.4}).status_code == 422
    room = api.get("/api/nfl/gm/trades?team=chicago-bears").json()
    his = room["theirs"]["players"][5]["player"]["id"]
    ask = {"other": "chicago-bears", "players": [], "picks": [], "other_players": [his],
           "other_picks": []}
    wants = api.post("/api/nfl/gm/trades/ask", json=ask).json()
    assert wants["text"]
    offer = ask | {"picks": [room["mine"]["picks"][-1]["id"]]}
    check = api.post("/api/nfl/gm/trades/check", json=offer).json()
    assert check["accepts"] in (True, False) and check["said"]
    if wants["packages"]:
        deal = ask | {k: wants["packages"][0][k] for k in ("players", "picks")}
        assert api.post("/api/nfl/gm/trades", json=deal).status_code == 200
        mine = api.get("/api/nfl/gm/office").json()["players"]
        assert his in {p["player"]["id"] for p in mine}
    assert api.put("/api/nfl/gm/assistant", json={"area": "draft", "on": True}).status_code == 200
    assert api.post("/api/nfl/gm/assistant/run", json={"area": "squads"}).status_code == 200
    assert api.get("/api/nfl/gm/draft").json()["status"] == "early"
    assert api.post("/api/nfl/gm/draft/go", json={"to": "next"}).status_code == 422
    assert api.get("/api/nfl/gm/trades?team=nobody").status_code == 404


def test_actions_need_an_nfl_club(july: Engine) -> None:
    with july.connect() as conn, pytest.raises((CareerError, LookupError, Refused)):
        gm_actions.assist(conn, "squads")


