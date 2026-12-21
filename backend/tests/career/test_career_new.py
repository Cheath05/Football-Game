"""Starting a career: the meta, the stored schedule, playbooks, preseason polls and news; coach
mode's openings; and the mistakes that are refused."""

from collections import Counter
from pathlib import Path

import pytest
from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Engine, func, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import OPENING_POOL, OPENINGS, game_key, openings, start_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import game, news, poll, team, team_scheme
from cfbcoach.season.schedule import season_schedule


def test_a_new_career_starts_in_the_preseason(career: Engine) -> None:
    with career.connect() as conn:
        meta = read_career(conn)
    assert (meta.mode, meta.team, meta.school, meta.abbr, meta.coach) == (
        "classic", USER, "Ohio State", "OSU", "Test Coach")
    assert (meta.season, meta.game_date, meta.phase, meta.week) == (2026, "2026-07-01",
                                                                     "preseason", 0)
    assert meta.record == "0-0 (0-0)" and meta.seed == SEED
    assert meta.settings.cfp_format == "auto"


def test_the_schedule_is_stored(career: Engine) -> None:
    with career.connect() as conn:
        rows = conn.execute(select(game)).all()
        keys = {r.id: r.key for r in conn.execute(select(team.c.id, team.c.key))}
    assert len(rows) == 1532
    assert {r.status for r in rows} == {"scheduled"} and {r.kind for r in rows} == {"regular"}
    expected = season_schedule(SEED, 2026, load_world(), load_season_config())
    stored = {(r.key, r.week, r.date, keys[r.home_id], keys[r.away_id], bool(r.neutral),
               bool(r.conference_game), r.name) for r in rows}
    assert stored == {(game_key(2026, g.week, g.home, g.away, g.neutral), g.week,
                       g.date.isoformat(), g.home, g.away, g.neutral, g.conference_game, g.name)
                      for g in expected}
    mine = [r for r in rows if USER in (keys[r.home_id], keys[r.away_id])]
    assert len(mine) == 12
    army_navy = next(r for r in rows if r.name == "Army-Navy Game")
    assert (army_navy.week, army_navy.date) == (15, "2026-12-12")
    assert army_navy.neutral and army_navy.site
    assert army_navy.key in ("2026-W15-armyvsnavy", "2026-W15-navyvsarmy")  # "vs": neutral


def test_every_team_gets_playbooks_and_the_preseason_polls(career: Engine) -> None:
    with career.connect() as conn:
        schemes = conn.execute(select(func.count()).select_from(team_scheme)).scalar()
        teams = conn.execute(select(func.count()).select_from(team)
                             .where(team.c.league == "ncaa")).scalar()  # not the NFL's
        rows = conn.execute(select(poll)).all()
        stories = conn.execute(select(news.c.kind, news.c.headline)).all()
    assert schemes == teams == 266
    by_poll = Counter((r.poll, r.week) for r in rows if r.rank is not None)
    assert by_poll == {("ap", 0): 25, ("coaches", 0): 25}
    config = load_season_config().rankings
    for key in ("ap", "coaches"):
        points = sum(r.points for r in rows if r.poll == key)
        assert points == config.polls[key].voters * 325  # 25 + 24 + ... + 1 on every ballot
    assert [s.kind for s in stories] == ["career", "coach"]  # the hire, then the AD's goals
    assert "Test Coach takes over at Ohio State" in stories[0].headline
    assert stories[1].headline == "The athletic director's goals for 2026"


def test_openings_are_low_prestige_and_stable(generated_world: Path, tmp_path: Path) -> None:
    engine = open_copy(generated_world, tmp_path / "saves")
    with engine.connect() as conn:
        offered = openings(conn)
        again = openings(conn)
        teams = load_teams_info(conn, 2026)
    assert [t.key for t in offered] == [t.key for t in again]
    assert len(offered) == OPENINGS
    pool = sorted((t for t in teams.by_key.values() if t.level == "FBS"),
                  key=lambda t: (t.prestige, t.key))[:OPENING_POOL]
    assert {t.key for t in offered} <= {t.key for t in pool}
    with engine.connect() as conn:
        meta = start_career(conn, mode="coach", team=offered[0].key, coach="  Jo   Doe ",
                            seed=3, sim=FakeSim())
        conn.commit()
    assert meta.mode == "coach" and meta.team == offered[0].key and meta.coach == "Jo Doe"
    engine.dispose()


@pytest.mark.parametrize(("mode", "team_key", "coach", "message"), [
    ("classic", "montana", "Pat", "isn't an FBS team"),
    ("classic", "nowhere", "Pat", "isn't an FBS team"),
    ("coach", USER, "Pat", "isn't one of the openings"),
    ("classic", USER, "   ", "needs a name"),
])
def test_mistakes_are_refused(generated_world: Path, tmp_path: Path, mode: str, team_key: str,
                              coach: str, message: str) -> None:
    engine = open_copy(generated_world, tmp_path / "saves")
    with engine.connect() as conn, pytest.raises(CareerError, match=message):
        start_career(conn, mode=mode, team=team_key, coach=coach,  # type: ignore[arg-type]
                     seed=1, sim=FakeSim())
    engine.dispose()
