"""The transfer portal and money in a career (M8): entry rates, AI bidding, retention and the
user's offers, signing at the rollover, the revenue-share cap, the ledger, facilities, and
determinism. On the fake simulator."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from statistics import mean

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, func, select, update

from cfbcoach.api.app import create_app
from cfbcoach.api.session import CareerSession
from cfbcoach.career import portal
from cfbcoach.career.loop import advance, career_calendar
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import start_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.money import load_money
from cfbcoach.money import facility_level, finance, nil_available, pay
from cfbcoach.persistence.schema import (
    facility,
    ledger,
    player,
    player_pay,
    portal_entry,
    portal_offer,
    team,
    team_season,
)
from cfbcoach.persistence.schema import finance as finance_table


def _career(world: Path, folder: Path) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
    return engine


def _to_window(conn: Connection) -> None:
    """Advance to the day the portal opens."""
    meta = read_career(conn)
    opens = career_calendar(meta).portal.start
    while date.fromisoformat(read_career(conn).game_date) < opens:
        advance(conn, "next_event", sim=FakeSim())


@pytest.fixture(scope="module")
def season(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """A career through its first season's end (the carousel, the portal's opening, most of its
    rounds)."""
    engine = _career(generated_world, tmp_path_factory.mktemp("money-season"))
    with engine.connect() as conn:
        advance(conn, "season_end", sim=FakeSim())
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def rolled(generated_world: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    engine = _career(generated_world, tmp_path_factory.mktemp("money-rolled"))
    with engine.connect() as conn:
        advance(conn, "next_season", sim=FakeSim())
    yield engine
    engine.dispose()


def _user_id(conn: Connection) -> int:
    return int(conn.execute(select(team.c.id).where(team.c.key == USER)).scalar_one())


# --- The portal ---------------------------------------------------------------------------------


def test_about_one_in_eight_fbs_players_enter(season: Engine) -> None:
    with season.connect() as conn:
        entered = conn.execute(select(func.count()).select_from(portal_entry)
                               .where(portal_entry.c.season == 2026)).scalar_one()
        eligible = conn.execute(select(func.count()).select_from(player)
                                .join(team, team.c.id == player.c.team_id)
                                .where(team.c.level == "FBS", player.c.status == "active",
                                       player.c.last_season > 2026)).scalar_one()
        reasons: set[str] = set(conn.execute(select(portal_entry.c.reason)).scalars())
    assert 0.08 <= entered / eligible <= 0.18
    assert {"playing time", "graduate"} <= reasons


def test_richer_and_bigger_programs_win_more_transfers(season: Engine) -> None:
    with season.connect() as conn:
        teams = {int(r.id): int(r.prestige) for r in conn.execute(
            select(team.c.id, team.c.prestige).where(team.c.level == "FBS"))}
        won: dict[int, int] = dict(conn.execute(select(portal_entry.c.to_team_id, func.count())
                                .where(portal_entry.c.to_team_id.is_not(None))
                                .group_by(portal_entry.c.to_team_id)).all())
        quality: dict[int, float] = dict(conn.execute(
            select(portal_entry.c.to_team_id, func.avg(player.c.overall))
            .join(player, player.c.id == portal_entry.c.player_id)
            .where(portal_entry.c.to_team_id.is_not(None))
            .group_by(portal_entry.c.to_team_id)).all())
    ranked = sorted(teams, key=lambda t: -teams[t])
    top, bottom = ranked[:40], ranked[-40:]
    assert sum(won.values()) > 100
    assert mean(won.get(t, 0) for t in top) > mean(won.get(t, 0) for t in bottom)
    assert mean(quality[t] for t in top if t in quality) > \
        mean(quality[t] for t in bottom if t in quality)


def test_nobody_commits_to_his_own_team_and_ai_offers_fit_the_cap(season: Engine) -> None:
    with season.connect() as conn:
        own = conn.execute(select(func.count()).select_from(portal_entry).where(
            portal_entry.c.to_team_id == portal_entry.c.from_team_id)).scalar_one()
        promised = conn.execute(select(portal_offer.c.team_id,
                                       func.sum(portal_offer.c.revenue_share))
                                .where(portal_offer.c.status == "accepted")
                                .group_by(portal_offer.c.team_id)).all()
        spent = conn.execute(select(func.count()).select_from(
            finance_table).where(finance_table.c.nil_spent >
                                   finance_table.c.nil_collective)).scalar_one()
    assert own == 0 and spent == 0
    assert all(total <= pay.cap(2027) for _, total in promised)


def test_retention_and_offers(generated_world: Path, tmp_path: Path) -> None:
    engine = _career(generated_world, tmp_path / "offers")
    with engine.connect() as conn:
        advance(conn, "regular_season_end", sim=FakeSim())
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        today = date.fromisoformat(meta.game_date)
        assert portal.window_state(conn, meta, today)["state"] == "before"
        risky = portal.at_risk(conn, meta, teams)
        assert risky and all(r["chance"] >= load_money().portal.at_risk for r in risky)
        target = risky[0]
        before = portal.entry_chances(conn, meta, teams, [_user_id(conn)])[target["id"]][0]
        portal.retain(conn, meta, teams, target["id"], revenue_share=target["worth"],
                      nil=0, role="starter", today=today)
        after = portal.entry_chances(conn, meta, teams, [_user_id(conn)])[target["id"]][0]
        assert after < before
        with pytest.raises(CareerError, match="over the cap"):
            portal.retain(conn, meta, teams, risky[-1]["id"], revenue_share=pay.cap(2027) + 1,
                          nil=0, role=None, today=today)
        with pytest.raises(CareerError, match="isn't open"):
            portal.offer(conn, meta, teams, target["id"], revenue_share=1, nil=0, role=None,
                         today=today)
        conn.commit()

        _to_window(conn)
        meta = read_career(conn)
        today = date.fromisoformat(meta.game_date)
        with pytest.raises(CareerError, match="before the portal opens"):
            portal.retain(conn, meta, teams, target["id"], revenue_share=0, nil=0, role=None,
                          today=today)
        view = portal.portal_view(conn, meta, teams, today, status="open")
        assert view["window"]["state"] == "open" and view["entrants"]
        other = next(e for e in view["entrants"] if e["from"] != USER)
        with pytest.raises(CareerError, match="collective"):
            portal.offer(conn, meta, teams, other["id"], revenue_share=0,
                         nil=nil_available(conn, USER, meta.season) + 1, role=None, today=today)
        portal.offer(conn, meta, teams, other["id"], revenue_share=10 * other["worth"],
                     nil=0, role="starter", today=today)
        mine = portal.portal_view(conn, meta, teams, today, status="open")["entrants"]
        assert next(e for e in mine if e["id"] == other["id"])["my_offer"]["role"] == "starter"
        conn.commit()
        advance(conn, "next_season", sim=FakeSim())
        entry = conn.execute(select(portal_entry).where(
            portal_entry.c.player_id == other["id"])).one()
        moved = conn.execute(select(player.c.team_id).where(
            player.c.id == other["id"])).scalar()
        promised = conn.execute(select(player_pay).where(
            player_pay.c.season == 2027, player_pay.c.player_id == other["id"])).first()
    # Ten times his worth and a starting job: he comes.
    assert entry.status == "signed" and moved == entry.to_team_id == _user_id_of(engine)
    assert promised is not None and promised.role == "starter" and promised.source == "portal"
    engine.dispose()


def _user_id_of(engine: Engine) -> int:
    with engine.connect() as conn:
        return _user_id(conn)


def test_the_rollover_signs_transfers_and_lets_the_unsigned_go(rolled: Engine) -> None:
    with rolled.connect() as conn:
        rows = conn.execute(select(portal_entry.c.status, portal_entry.c.to_team_id,
                                   player.c.team_id, player.c.status.label("p"))
                            .join(player, player.c.id == portal_entry.c.player_id)
                            .where(portal_entry.c.season == 2026)).all()
        sizes = conn.execute(select(func.count()).select_from(player).where(
            player.c.team_id == _user_id(conn), player.c.status == "active")).scalar_one()
    assert {r.status for r in rows} == {"signed", "unsigned"}
    assert all(r.team_id == r.to_team_id and r.p == "active" for r in rows
               if r.status == "signed")
    assert all(r.team_id is None and r.p == "departed" for r in rows if r.status == "unsigned")
    assert sizes <= load_money().portal.roster_max


def test_the_portal_is_deterministic(generated_world: Path, tmp_path: Path,
                                     season: Engine) -> None:
    def snapshot(engine: Engine) -> tuple[list[tuple[int, str, int | None]], int]:
        with engine.connect() as conn:
            entries = [(int(r.player_id), r.status, r.to_team_id) for r in conn.execute(
                select(portal_entry).order_by(portal_entry.c.player_id))]
            total = int(conn.execute(select(func.sum(ledger.c.amount))).scalar_one())
        return entries, total

    other = _career(generated_world, tmp_path / "again")
    with other.connect() as conn:
        advance(conn, "season_end", sim=FakeSim())
    assert snapshot(other) == snapshot(season)
    other.dispose()


# --- Money --------------------------------------------------------------------------------------


def test_every_program_stays_within_the_cap(rolled: Engine) -> None:
    caps = load_money().revenue_share.caps
    assert (pay.cap(2026), pay.cap(2027), pay.cap(2028), pay.cap(2031)) == (
        caps[2026], caps[2027], caps[2028], caps[2028])
    assert pay.cap(2027) == round(pay.cap(2026) * 1.04, -2)
    with rolled.connect() as conn:
        for year in (2026, 2027):
            totals = conn.execute(select(player_pay.c.team_id,
                                         func.sum(player_pay.c.revenue_share))
                                  .where(player_pay.c.season == year)
                                  .group_by(player_pay.c.team_id)).all()
            assert len(totals) > 130
            assert all(total <= pay.cap(year) for _, total in totals)
        prestige: dict[int, int] = dict(conn.execute(select(team.c.id, team.c.prestige)).all())
        totals27: dict[int, int] = dict(conn.execute(select(player_pay.c.team_id,
                                            func.sum(player_pay.c.revenue_share))
                                     .where(player_pay.c.season == 2027)
                                     .group_by(player_pay.c.team_id)).all())
    rich = [v for t, v in totals27.items() if prestige[t] >= 80]
    poor = [v for t, v in totals27.items() if prestige[t] <= 25]
    assert mean(rich) > mean(poor) * 1.5


def test_the_users_split_is_checked_against_the_cap(career: Engine) -> None:
    with career.connect() as conn:
        tid = _user_id(conn)
        view = pay.allocation_view(conn, 2026, tid, editable=True)
        assert view["total"] <= view["cap"] and view["players"]
        star = view["players"][0]
        with pytest.raises(CareerError, match="over the cap"):
            pay.set_allocation(conn, 2026, tid, {star["id"]: view["room"] +
                                                 star["revenue_share"] + 100})
        with pytest.raises(CareerError, match="isn't on your team"):
            pay.set_allocation(conn, 2026, tid, {999999: 1})
        pay.set_allocation(conn, 2026, tid, {star["id"]: star["revenue_share"] + view["room"]})
        after = pay.allocation_view(conn, 2026, tid, editable=True)
    assert after["total"] == after["cap"] and after["room"] == 0


def test_the_ledger_balances(rolled: Engine) -> None:
    with rolled.connect() as conn:
        tid = _user_id(conn)
        view = finance.finances_view(conn, 2026, tid)
        entries = finance.ledger_view(conn, 2026, tid)
        months = conn.execute(select(ledger.c.date, func.count()).where(
            ledger.c.team_id == tid, ledger.c.kind == "tv").group_by(ledger.c.date)).all()
        everything: int = conn.execute(select(func.sum(ledger.c.amount))
                                  .where(ledger.c.team_id == tid)).scalar_one()
        posted = finance.post_months(conn, 2026, date(2027, 6, 30))  # nothing twice
    assert view["net"] == view["revenue"] - view["costs"]
    opening = sum(e["amount"] for e in entries if e["kind"] == "opening")
    assert sum(e["amount"] for e in entries) == view["net"] + opening
    assert sum(k["amount"] for k in view["by_kind"]) == sum(e["amount"] for e in entries)
    assert view["reserves"] == everything
    assert {k["kind"] for k in view["by_kind"]} >= {"tickets", "tv", "donors", "staff",
                                                    "revenue_share", "operations"}
    assert len([d for d, _ in months if d < "2027-07-01"]) == 12 and all(n == 1 for _, n in months)
    assert posted == []
    assert 5e8 < view["revenue"] < 5e10  # $5M to $500M a season


def test_facility_upgrades(career: Engine) -> None:
    f = load_money().facilities
    with career.connect() as conn:
        tid = _user_id(conn)
        level = facility_level(conn, USER, "weight_room")
        assert facility_level(conn, tid, "weight_room") == level
        assert facility_level(conn, "montana", "stadium") == 5  # FCS: none recorded
        held = finance.reserves(conn, tid)
        today = date(2026, 7, 1)
        conn.execute(update(facility).where(facility.c.team_id == tid,
                                            facility.c.kind == "weight_room").values(level=4))
        finance.upgrade(conn, tid, "weight_room", season=2026, today=today)
        cost = f.cost("weight_room", 5)
        assert finance.reserves(conn, tid) == held - cost
        with pytest.raises(CareerError, match="already"):
            finance.upgrade(conn, tid, "weight_room", season=2026, today=today)
        finance.finish_upgrades(conn, date(2026, 10, 31))
        assert facility_level(conn, tid, "weight_room") == 4  # four months: not yet
        finance.finish_upgrades(conn, date(2026, 11, 1))
        assert facility_level(conn, tid, "weight_room") == 5
        finance.post(conn, 2026, tid, today, "upgrade", -finance.reserves(conn, tid))
        with pytest.raises(CareerError, match="more than the reserves"):
            finance.upgrade(conn, tid, "stadium", season=2026, today=today)
        with pytest.raises(CareerError, match="no facility"):
            finance.upgrade(conn, tid, "spa", season=2026, today=today)


def test_the_nil_collective_grows_with_winning(rolled: Engine) -> None:
    with rolled.connect() as conn:
        rows = conn.execute(select(finance_table.c.team_id, finance_table.c.season,
                                   finance_table.c.nil_collective)).all()
        records = {int(r.team_id): r.wins / max(1, r.wins + r.losses) for r in conn.execute(
            select(team_season).where(team_season.c.season == 2026))}
    by = {(int(t), int(s)): int(v) for t, s, v in rows}
    growth = {t: by[(t, 2027)] / by[(t, 2026)] for t in records if (t, 2027) in by}
    winners = [g for t, g in growth.items() if records[t] >= 0.75]
    losers = [g for t, g in growth.items() if records[t] <= 0.25]
    assert mean(winners) > mean(losers)


# --- The API ------------------------------------------------------------------------------------


@pytest.fixture
def api(generated_world: Path, tmp_path: Path) -> Iterator[TestClient]:
    session = CareerSession(tmp_path / "saves", generated_world, sim=FakeSim())
    with TestClient(create_app(session=session, frontend=None)) as client:
        response = client.post("/api/career/new", json={"slot": 1, "mode": "classic",
                                                        "team": USER, "coach": "Pat Smith"})
        assert response.status_code == 200, response.text
        yield client
    session.close_all()


def test_the_money_routes(api: TestClient) -> None:
    split = api.get("/api/revenue-share").json()
    assert split["editable"] and split["total"] <= split["cap"]
    star = split["players"][0]
    put = api.put("/api/revenue-share", json={"amounts": {str(star["id"]): 0}})
    assert put.status_code == 200 and put.json()["total"] == split["total"] - \
        star["revenue_share"]
    assert api.put("/api/revenue-share",
                   json={"amounts": {str(star["id"]): split["cap"] * 2}}).status_code == 422
    assert api.post("/api/revenue-share/auto").json()["total"] == split["total"]
    money = api.get("/api/finances").json()
    assert money["goal"] and len(money["facilities"]) == 5 and money["reserves"] > 0
    # What each facility does, in the game's numbers: all five feed the recruits' facilities
    # score; the stadium fills seats; training and the weight room speed development.
    helps = {f["kind"]: " ".join(f["helps"]) for f in money["facilities"]}
    assert all("facilities score" in h for h in helps.values())
    assert "seats filled" in helps["stadium"] and "development" in helps["weight_room"]
    assert all(f["upkeep"] == f["level"] * money["rules"]["upkeep_per_level"]
               for f in money["facilities"])
    assert money["rules"]["cap"] == split["cap"] and 0 < money["rules"]["deficit_cover"] <= 1
    cheapest = min(money["facilities"], key=lambda f: f["upgrade_cost"] or 10**15)
    up = api.post(f"/api/finances/facilities/{cheapest['kind']}/upgrade")
    assert up.status_code == 200, up.text
    assert any(f["upgrading_to"] for f in up.json()["facilities"])
    assert api.get("/api/finances/ledger").json()["entries"][0]["kind"] == "opening"
    window = api.get("/api/portal").json()["window"]
    assert window["state"] == "before" and window["opens"] == "2027-01-04"
    assert api.get("/api/portal/at-risk").status_code == 200
    assert api.post("/api/portal/offers", json={"player_id": 1}).status_code == 422
    api.post("/api/career/advance", json={"to": "week"})
    api.post("/api/career/advance", json={"to": "week"})
    assert api.put("/api/revenue-share", json={"amounts": {}}).status_code == 422  # in season


def test_old_ledgers_are_compacted_and_deficits_covered(rolled: Engine) -> None:
    """M9: a finished season's ledger becomes one line a team a kind (the reserves stay), and
    the university covers most of a negative reserve at the rollover."""
    from cfbcoach.career.rollover import compact_ledger

    with rolled.connect() as conn:
        before = finance.reserves_all(conn)
        lines = conn.execute(select(func.count()).select_from(ledger)
                             .where(ledger.c.season == 2026)).scalar_one()
        compact_ledger(conn, 2026)
        rows = conn.execute(select(ledger.c.team_id, ledger.c.kind, func.count())
                            .where(ledger.c.season == 2026)
                            .group_by(ledger.c.team_id, ledger.c.kind)).all()
        after = finance.reserves_all(conn)
        tid = _user_id(conn)
        day = date(2027, 6, 30)
        finance.post(conn, 2027, tid, day, "staff", -(after[tid] + 1_000_000_000), "test")
        finance.cover_deficits(conn, 2027, day)
        covered = finance.reserves(conn, tid)
        conn.rollback()
    assert after == before
    assert len(rows) < lines and all(n == 1 for _, _, n in rows)
    share = load_money().revenue.deficit_cover
    assert covered == -1_000_000_000 + round(1_000_000_000 * share)
