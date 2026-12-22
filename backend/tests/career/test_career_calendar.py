"""Simming to a date (the calendar, and Continue's "Sim to" days) and the calendar's season: the
same career as pressing Continue, the morning of a day without a game of the user's, the game-day
stop on his, through the season's end to National Signing Day, Continue's stops (fired), the
checks, GET /api/calendar, and the career start's progress. On the fake simulator."""

from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select, text, update

from cfbcoach.api.app import create_app
from cfbcoach.api.career import StartProgressOut, career_starting
from cfbcoach.api.session import CareerSession
from cfbcoach.career.calendar_view import calendar
from cfbcoach.career.loop import advance, career_calendar
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import START_STAGES, openings, start_career
from cfbcoach.career.postseason import read_state
from cfbcoach.persistence.schema import finance, game, team


def _new(world: Path, folder: Path, seed: int = SEED) -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=seed, sim=FakeSim())
        conn.commit()
    return engine


def _dump(engine: Engine) -> dict[str, list[tuple[object, ...]]]:
    """Every table's rows, in order."""
    with engine.connect() as conn:
        names = [r[0] for r in conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"))]
        return {name: [tuple(r) for r in conn.execute(text(f'SELECT * FROM "{name}" ORDER BY 1'))]
                for name in names}


def _user_dates(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        uid = conn.execute(select(team.c.id).where(team.c.key == USER)).scalar_one()
        return [str(d) for d in conn.execute(select(game.c.date).where(
            (game.c.home_id == uid) | (game.c.away_id == uid)).order_by(game.c.date)).scalars()]


def test_sim_to_a_date_is_the_same_career_as_continue(generated_world: Path,
                                                      tmp_path: Path) -> None:
    """Continue pressed until it stops on the user's third game day, and a sim to that day:
    every table the same, then the same again after two more Continues each."""
    pressed = _new(generated_world, tmp_path / "continue")
    jumped = _new(generated_world, tmp_path / "date")
    target = date.fromisoformat(_user_dates(pressed)[2])
    with pressed.connect() as conn:
        for _ in range(12):
            advance(conn, "week", sim=FakeSim())
            if read_career(conn).game_date == target.isoformat() \
                    and read_state(conn, 2026).extra.get("game_day"):
                break
        else:
            raise AssertionError("Continue never stopped on the third game day")
    with jumped.connect() as conn:
        step = advance(conn, "date", sim=FakeSim(), until=target)
        assert step.date == target.isoformat() and len(step.weeks_played) >= 3
        assert read_state(conn, 2026).extra.get("game_day") == target.isoformat()
    assert _dump(pressed) == _dump(jumped)
    for engine in (pressed, jumped):
        with engine.connect() as conn:
            advance(conn, "week", sim=FakeSim())
            advance(conn, "week", sim=FakeSim())
    assert _dump(pressed) == _dump(jumped)
    pressed.dispose()
    jumped.dispose()


def test_the_morning_of_a_day_without_his_game(career: Engine) -> None:
    """A Sunday mid-season: everything before it played, nothing of it, the date moved; no game
    day waiting."""
    with career.connect() as conn:
        cal = career_calendar(read_career(conn))
        sunday = cal.week(5).saturday + timedelta(days=1)
        step = advance(conn, "date", sim=FakeSim(), until=sunday)
        meta = read_career(conn)
        assert step.date == meta.game_date == sunday.isoformat()
        assert not read_state(conn, 2026).extra.get("game_day")
        rows = conn.execute(select(game.c.date, game.c.status).where(game.c.season == 2026)).all()
        assert {r.status for r in rows if r.date < sunday.isoformat()} == {"final"}
        assert {r.status for r in rows if r.date >= sunday.isoformat()} == {"scheduled"}
        # Today itself can't be the target.
        with pytest.raises(CareerError, match="after today"):
            advance(conn, "date", sim=FakeSim(), until=sunday)


def test_a_preseason_day_only_moves_the_date(career: Engine) -> None:
    with career.connect() as conn:
        camp = career_calendar(read_career(conn)).camp_opens
        step = advance(conn, "date", sim=FakeSim(), until=camp)
        meta = read_career(conn)
        assert step.weeks_played == () and meta.phase == "preseason"
        assert meta.game_date == camp.isoformat()
        assert conn.execute(select(game.c.id).where(game.c.status == "final")).first() is None


def test_through_the_season_to_signing_day(generated_world: Path, tmp_path: Path) -> None:
    """A sim to National Signing Day plays the whole season (its end too) and stops that morning;
    a later day is refused; Next season then rolls over as usual."""
    engine = _new(generated_world, tmp_path / "signing")
    with engine.connect() as conn:
        cal = career_calendar(read_career(conn))
        with pytest.raises(CareerError, match="Super Bowl LXI"):  # the NFL plays on until it
            advance(conn, "date", sim=FakeSim(), until=date(2027, 2, 15))
        step = advance(conn, "date", sim=FakeSim(), until=cal.signing_day)
        meta = read_career(conn)
        assert meta.phase == "offseason" and meta.game_date == cal.signing_day.isoformat()
        assert step.date == meta.game_date and read_state(conn, 2026).done
        assert conn.execute(select(game.c.id).where(game.c.status == "scheduled")).first() is None
        assert read_state(conn, 2026).extra.get("rounds")  # the portal's rounds ran
        advance(conn, "next_season", sim=FakeSim())
        assert read_career(conn).season == 2027
    engine.dispose()


def test_continues_stops_stop_it(generated_world: Path, tmp_path: Path) -> None:
    """A coach the AD expected fifteen wins from is fired after the regular season: the sim to
    signing day stops there, as Continue does."""
    engine = open_copy(generated_world, tmp_path / "fired")
    with engine.connect() as conn:
        job = openings(conn)[0].key
        start_career(conn, mode="coach", team=job, coach="Hot Seat", seed=SEED, sim=FakeSim())
        tid = conn.execute(select(team.c.id).where(team.c.key == job)).scalar_one()
        conn.execute(update(finance).where(finance.c.season == 2026, finance.c.team_id == tid)
                     .values(expected_wins=15))
        conn.commit()
        cal = career_calendar(read_career(conn))
        step = advance(conn, "date", sim=FakeSim(), until=cal.signing_day)
        meta = read_career(conn)
        assert any("fires" in h for h in step.headlines)
        assert meta.phase != "offseason" and meta.game_date < cal.signing_day.isoformat()
    engine.dispose()


def test_the_calendar(career: Engine) -> None:
    """The user's games, the key dates in order and the targets ahead."""
    with career.connect() as conn:
        out = calendar(conn)
        cal = career_calendar(read_career(conn))
        assert out["start"] == "2026-07-01" and out["end"] == "2027-07-01"
        assert out["last_stop"] == "2027-02-14"  # the Super Bowl, after National Signing Day
        assert len(out["games"]) >= 12 and all(
            USER in (g["home"]["key"], g["away"]["key"]) for g in out["games"])
        keys = [d["key"] for d in out["dates"]]
        for wanted in ("early-signing", "portal", "selection", "bowls", "cfp-final-1",
                       "signing-day", "draft", "rollover"):
            assert wanted in keys
        starts = [d["start"] for d in out["dates"]]
        assert starts == sorted(starts)
        assert next(d for d in out["dates"] if d["key"] == "draft")["start"] == "2027-04-24"
        targets = [t["key"] for t in out["targets"]]
        assert targets == ["next-game", "early-signing", "selection", "portal", "signing-day",
                           "super-bowl"]
        advance(conn, "date", sim=FakeSim(), until=cal.selection_day + timedelta(days=1))
        after = calendar(conn)
        assert [t["key"] for t in after["targets"]][-3:] == ["portal", "signing-day",
                                                               "super-bowl"]
        assert "selection" not in [t["key"] for t in after["targets"]]


def test_next_event_stops_at_the_key_dates(career: Engine) -> None:
    """Next event stops on each game day and on the key dates between them: after selection
    day, the awards' days and the portal's opening have happened, on the morning of the early
    signing period and National Signing Day."""
    from cfbcoach.history.awards import given

    with career.connect() as conn:
        cal = career_calendar(read_career(conn))
        advance(conn, "date", sim=FakeSim(), until=cal.last_week.saturday)
        stops: list[str] = []
        seen: dict[str, tuple[bool, bool, bool]] = {}
        for _ in range(150):
            advance(conn, "next_event", sim=FakeSim())
            meta = read_career(conn)
            stops.append(meta.game_date)
            if meta.game_date >= cal.signing_day.isoformat():
                break  # nothing left before the next season
            seen[meta.game_date] = (read_state(conn, meta.season).cfp is not None,
                                    given(conn, meta.season, heisman=False),
                                    given(conn, meta.season, heisman=True))
        for day in (cal.early_signing.start, cal.selection_day, cal.awards_show, cal.heisman,
                    cal.portal.start, cal.signing_day):
            assert day.isoformat() in stops, day
        assert stops == sorted(stops)
        # Selection day and the awards: stopped once they have happened; the mornings: before.
        assert seen[cal.selection_day.isoformat()][0]
        assert seen[cal.awards_show.isoformat()][1:] == (True, False)
        assert seen[cal.heisman.isoformat()][1:] == (True, True)
        assert not seen[cal.early_signing.start.isoformat()][1]


class _Watching(FakeSim):
    """Notes what the start page's progress route says while the playbooks are chosen."""

    def __init__(self) -> None:
        super().__init__()
        self.session: CareerSession | None = None
        self.seen: list[object] = []

    def default_playbooks(self, conn: Connection, keys: Iterable[str], *,
                          season: int) -> dict[str, tuple[str, str]]:
        assert self.session is not None
        self.seen.append(career_starting(self.session))
        return super().default_playbooks(conn, keys, season=season)


def test_the_routes(generated_world: Path, tmp_path: Path) -> None:
    """The career start's progress (its stages in order, null when none is starting), the
    calendar, and a date advance through the API (its mistakes a 422)."""
    sim = _Watching()
    session = CareerSession(tmp_path / "saves", generated_world, sim=sim)
    sim.session = session
    stages: list[int] = []
    started = session._started
    session._started = lambda stage: (stages.append(stage), started(stage))[1]  # type: ignore[method-assign]
    with TestClient(create_app(session=session, frontend=None)) as api:
        assert api.get("/api/career/starting").json() is None
        response = api.post("/api/career/new", json={"slot": 1, "mode": "classic", "team": USER,
                                                     "coach": "Pat Smith"})
        assert response.status_code == 200, response.text
        assert stages == sorted(stages) and stages[-1] == len(START_STAGES) - 1
        assert set(stages) >= {1, 2, 3, 4, 5, 6}
        during = sim.seen[0]
        assert isinstance(during, StartProgressOut) and during.done == 2
        assert during.stage == START_STAGES[2] and during.total == len(START_STAGES)
        assert api.get("/api/career/starting").json() is None and session.starting is None

        out = api.get("/api/calendar").json()
        assert out["today"] == "2026-07-01" and out["targets"][0]["key"] == "next-game"
        first = out["targets"][0]["date"]
        assert api.post("/api/career/advance", json={"to": "date"}).status_code == 422
        late = api.post("/api/career/advance", json={"to": "date", "date": "2027-04-24"})
        assert late.status_code == 422 and "Super Bowl" in late.json()["detail"]
        step = api.post("/api/career/advance", json={"to": "date", "date": first}).json()
        assert step["date"] == first and step["game_day"] is not None
        after = api.get("/api/calendar").json()
        assert after["today"] == first and after["game_day"] == step["game_day"]["game_id"]
    session.close_all()
