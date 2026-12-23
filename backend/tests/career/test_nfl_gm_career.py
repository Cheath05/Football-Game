"""The general manager in a real NFL career (docs/NFL.md, N4a and N4b together): the career's own
loop stops for his decisions, his assistant does the least when he ignores them, and a change of
jobs in the middle of the NFL's spring gives the club he leaves back to the AI."""

from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import SEED, FakeSim, open_copy
from gm_player import GmPlayer, cap_by_hand, play_on
from sqlalchemy import Connection, Engine, select, text

from cfbcoach.career import coach as coaching
from cfbcoach.career.depth import read_depth
from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.new import openings, start_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import gm_actions, gm_draft, gm_views, job, user_stops
from cfbcoach.nfl.gm import AREA_WORDS, load_office, read_gm
from cfbcoach.nfl.health import illegal
from cfbcoach.nfl.tables import nfl_pick
from cfbcoach.nfl.user import user_club

BROWNS, CHIEFS = "cleveland-browns", "kansas-city-chiefs"
KINDS = {"cutdown", "waivers", "resign", "wave", "draft"}


def _start(world: Path, folder: Path, league: Any = "nfl", mode: Any = "classic") -> Engine:
    engine = open_copy(world, folder)
    with engine.connect() as conn:
        team = BROWNS if league == "nfl" else openings(conn)[0].key
        start_career(conn, mode=mode, team=team, coach="Coach", seed=SEED, sim=FakeSim(),
                     league=league)
        conn.commit()
    return engine


def _mine(conn: Connection) -> int:
    club = user_club(conn, read_career(conn))
    assert club is not None
    return club


def _legal(conn: Connection, club: int) -> list[str]:
    office = load_office(conn, read_career(conn))
    bad = illegal(office)
    if office.used(club) != cap_by_hand(office, club):
        bad.append("the cap is wrong")
    return bad


@pytest.mark.parametrize("act", [True, False])
def test_a_year_in_the_career_s_own_loop(generated_world: Path, tmp_path: Path, act: bool) -> None:
    engine = _start(generated_world, tmp_path)
    with engine.connect() as conn:
        club = _mine(conn)
        gm = GmPlayer(club, seed=3)
        bad: list[str] = []

        def after(conn: Connection) -> None:
            meta = read_career(conn)
            if meta.phase in ("regular", "postseason"):
                bad.extend(f"{meta.game_date}: {p}" for p in _legal(conn, club))
                chart = {i for ids in read_depth(conn, club).values() for i in ids}
                if gone := chart - set(clubs.active_roster(conn, club)):
                    bad.append(f"{meta.game_date}: {gone} left on the depth chart")

        play_on(conn, gm, FakeSim(), act=act, after=after)
        assert bad == [] and gm.problems == []
        assert {k.split("-")[0] for k in gm.looped} >= KINDS
        assert max(Counter(gm.looped).values()) == 1
        assert "undrafted-2027" in {s.key for s in gm.stops}  # (waiting as the draft ends)
        advance(conn, "next_season", sim=FakeSim())
        assert read_career(conn).season == 2027 and _mine(conn) == club
        assert _legal(conn, club) == []
        forced = [line for line in read_gm(conn, read_career(conn)).log if line.forced]
        assert act or {"squads", "draft"} <= {line.area for line in forced}
    engine.dispose()


def test_the_stops_change_nothing_by_themselves(generated_world: Path, tmp_path: Path) -> None:
    """A Continue at a time or simmed from stop to stop, all of them ignored: the same league."""
    dumps = []
    for steps in ("week", "season_end", "next_season"):
        engine = _start(generated_world, tmp_path / steps)
        with engine.connect() as conn:
            for _ in range(150):
                if read_career(conn).season == 2027:
                    break
                there = read_career(conn).phase == "offseason" and steps == "season_end"
                advance(conn, "next_season" if there else steps, sim=FakeSim())
                if steps == "week" and read_career(conn).game_date > "2027-04-30":
                    advance(conn, "next_season", sim=FakeSim())
            assert read_career(conn).season == 2027
            dumps.append(_dump(conn))
        engine.dispose()
    assert [n for n in dumps[0] if dumps[0][n] != dumps[1][n]] == []
    assert [n for n in dumps[0] if dumps[0][n] != dumps[2][n]] == []


def _dump(conn: Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Every table, but for what the loop keeps about its own stops."""
    names = conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table' "
                              "AND name NOT LIKE 'sqlite_%'")).scalars().all()
    rows = {n: conn.execute(text(f'SELECT * FROM "{n}" ORDER BY 1, 2')).all() for n in names}
    return {n: [tuple(r) for r in rs if r[0] != job.KEY] for n, rs in rows.items()}


def test_who_leaves_comes_off_the_depth_chart_at_once(generated_world: Path, tmp_path: Path
                                                      ) -> None:
    engine = _start(generated_world, tmp_path)
    with engine.connect() as conn:
        qb = read_depth(conn, _mine(conn))["QB"][0]
        gm_actions.move(conn, qb, "release")
        assert qb not in read_depth(conn, _mine(conn))["QB"]
    engine.dispose()


# --- Changing jobs --------------------------------------------------------------------------------


def _hired(conn: Connection, team: str, name: str, league: Any) -> CareerMeta:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    state = coaching.ensure_coach(conn, meta, teams)
    state.offers = [coaching.Offer(team=team, school=name, league=league, prestige=60,
                                   salary=500_000_000, years=4, expires="2027-06-30")]
    coaching.write_coach(conn, state)
    moved = coaching.accept(conn, meta, teams, team, NewsDesk(conn, meta.season), FakeSim())
    conn.commit()
    return moved


def _draft_done(conn: Connection) -> None:
    picks = conn.execute(select(nfl_pick).where(
        nfl_pick.c.year == 2027, nfl_pick.c.overall.is_not(None))).all()
    assert picks and all(p.player_id is not None for p in picks)
    assert len({p.player_id for p in picks}) == len(picks)


@pytest.mark.parametrize("when", ["tag", "wave", "draft", "undrafted"])
def test_the_club_he_leaves_is_the_ai_s_again(generated_world: Path, tmp_path: Path, when: str
                                              ) -> None:
    """He takes another job with bids in, or on the clock: nothing of his stays behind."""
    engine = _start(generated_world, tmp_path)
    with engine.connect() as conn:
        old, gm = _mine(conn), GmPlayer(_mine(conn), seed=5)
        gm_actions.switch(conn, "squads", True)
        for _ in range(80):
            advance(conn, "week", sim=FakeSim())
            now = read_career(conn)
            waiting = [s for s in user_stops.pending(conn, now, _day(now))
                       if s.key.startswith(when)]
            if waiting:
                break
        if when == "draft":  # one pick of his own, and the round goes on without him
            gm_draft.go_on(conn, "mine")
            board = gm_draft.draft_room(conn)["board"]
            gm_draft.pick(conn, board[0]["player"]["id"])
        else:
            gm.act(conn, waiting[0])
        conn.commit()
        college = when in ("wave", "draft")
        moved = _hired(conn, "ohio-state", "Ohio State", "ncaa") if college \
            else _hired(conn, CHIEFS, "Kansas City Chiefs", "nfl")
        state = read_gm(conn, moved)
        assert state.runs("squads")  # his switches moved with him
        assert not (state.bids or state.undrafted or state.offers or state.log)
        assert (user_club(conn, moved) is None) == college
        assert read_depth(conn, old) == {}
        if not college:  # his new club's decisions, though he was asked the same at the old one
            assert _mine(conn) != old and job.read_season(conn, 2026).seen == []
            for _ in range(2):
                advance(conn, "week", sim=FakeSim())
            seen = {k.split("-")[0] for k in job.read_season(conn, 2026).seen}
            assert ("wave" if when == "tag" else "undrafted") in seen
        advance(conn, "next_season", sim=FakeSim())
        _draft_done(conn)
        assert _legal(conn, old) == []
        advance(conn, "regular_season_end", sim=FakeSim())
        while read_career(conn).phase == "preseason":  # his own club's stops on the way
            advance(conn, "regular_season_end", sim=FakeSim())
        assert _legal(conn, old) == []
    engine.dispose()


def _day(meta: CareerMeta) -> date:
    return date.fromisoformat(meta.game_date)


@pytest.mark.parametrize("late", [False, True])
def test_a_college_coach_hired_in_the_nfl_s_spring(generated_world: Path, tmp_path: Path,
                                                   late: bool) -> None:
    """From the day he signs the club is his: right after the Super Bowl the whole spring stops for
    him, after the draft what is left of it."""
    engine = _start(generated_world, tmp_path, league="ncaa", mode="coach")
    with engine.connect() as conn:
        for _ in range(20):  # (an offer from a college stops him on the way)
            if read_career(conn).phase == "offseason":
                break
            advance(conn, "season_end", sim=FakeSim())
        for _ in range(12 if late else 0):
            if read_career(conn).game_date > "2027-04-20":
                break
            advance(conn, "week", sim=FakeSim())
        moved = _hired(conn, BROWNS, "Cleveland Browns", "nfl")
        assert (moved.game_date > "2027-04-20") == late
        first = read_gm(conn, moved)  # his first club: the assistant runs it until he takes it over
        assert all(first.runs(a) for a in AREA_WORDS)
        for area in AREA_WORDS:
            gm_actions.switch(conn, area, False)
        gm = GmPlayer(_mine(conn), seed=7)
        assert gm_views.front_office(conn)["team"]["key"] == BROWNS
        play_on(conn, gm, FakeSim(), act=True)
        assert gm.problems == []
        kinds = {k.split("-")[0] for k in gm.looped + [s.key for s in gm.stops]}
        assert kinds >= ({"undrafted"} if late else {"resign", "wave", "draft", "undrafted"})
        advance(conn, "next_season", sim=FakeSim())
        _draft_done(conn)
        assert read_career(conn).season == 2027 and _legal(conn, _mine(conn)) == []
    engine.dispose()
