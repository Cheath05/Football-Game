"""The weekly loop: the preseason step, advancing a week, to the user's game and to the end of
the regular season; what each week stores; injuries counting down; and determinism, on the fake
simulator and once on the real engine."""

from pathlib import Path

from conftest import SEED, USER, FakeSim, open_copy
from sqlalchemy import Engine, func, select

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.new import start_career
from cfbcoach.persistence.schema import (
    game,
    game_report,
    news,
    player,
    player_game_stat,
    player_state,
    poll,
    team,
    team_game_stat,
)


def _results(engine: Engine) -> list[tuple[str, int | None, int | None, str]]:
    with engine.connect() as conn:
        return [(r.key, r.home_score, r.away_score, r.status) for r in conn.execute(
            select(game.c.key, game.c.home_score, game.c.away_score, game.c.status)
            .order_by(game.c.key))]


def _polls(engine: Engine) -> list[tuple[str, int, int | None, int, int | None]]:
    with engine.connect() as conn:
        return [(r.poll, int(r.week), r.rank, int(r.team_id), r.points) for r in conn.execute(
            select(poll.c.poll, poll.c.week, poll.c.rank, poll.c.team_id, poll.c.points)
            .order_by(poll.c.poll, poll.c.week, poll.c.team_id))]


def test_the_first_step_moves_to_game_week(career: Engine) -> None:
    sim = FakeSim()
    with career.connect() as conn:
        step = advance(conn, "week", sim=sim)
        meta = read_career(conn)
    assert (step.phase, step.week, step.date, step.weeks_played) == ("regular", 0, "2026-08-24",
                                                                     ())
    assert step.headlines == ("The 2026 season kicks off",)
    assert (meta.phase, meta.week, meta.game_date) == ("regular", 0, "2026-08-24")
    assert sim.played == []  # nothing played yet


def test_a_week_plays_and_stores_everything(career: Engine) -> None:
    sim = FakeSim()
    saved: list[int] = []
    with career.connect() as conn:
        advance(conn, "week", sim=sim)
        step = advance(conn, "week", sim=sim, on_week=saved.append)
        meta = read_career(conn)
        week0 = conn.execute(select(game).where(game.c.week == 0)).all()
        stats = conn.execute(select(func.count()).select_from(team_game_stat)).scalar()
        lines: list[int] = list(conn.execute(select(player_game_stat.c.player_id)).scalars())
        polls = conn.execute(select(poll.c.poll, poll.c.week).distinct()).all()
    assert step.weeks_played == (0,) and saved == [0]
    assert all(r.status == "final" and r.home_score != r.away_score for r in week0)
    assert all(r.periods for r in week0)
    engine_games = len([k for k in sim.played if k.startswith("2026-W00")])
    assert stats == 2 * engine_games  # a box score per side; none from the score model
    assert lines and min(lines) > 0  # generated FCS players aren't kept
    assert {("ap", 1), ("coaches", 1)} <= set(polls)
    assert meta.week == 1 and meta.game_date == "2026-08-29"


def test_to_the_users_game(career: Engine) -> None:
    sim = FakeSim()
    with career.connect() as conn:
        step = advance(conn, "user_game", sim=sim)
        user_id = conn.execute(select(team.c.id).where(team.c.key == USER)).scalar()
        mine = conn.execute(select(game).where(game.c.id.in_(step.user_game_ids))).all()
        later = conn.execute(select(func.count()).select_from(game).where(
            game.c.week > step.weeks_played[-1], game.c.status == "final")).scalar()
        reports: list[int] = list(conn.execute(select(game_report.c.game_id)).scalars())
        stories: list[str] = list(conn.execute(select(news.c.kind)).scalars())
    assert len(mine) == 1 and user_id in (mine[0].home_id, mine[0].away_id)
    assert mine[0].status == "final" and mine[0].week == step.weeks_played[-1]
    assert later == 0  # it stopped after the user's week
    assert reports == [mine[0].id]  # the user's games keep their report
    assert "result" in stories
    assert any("beats" in h or "falls to" in h for h in step.headlines)


def test_to_the_end_of_the_regular_season(career: Engine) -> None:
    sim = FakeSim()
    with career.connect() as conn:
        step = advance(conn, "regular_season_end", sim=sim)
        meta = read_career(conn)
        left = conn.execute(select(game.c.kind, game.c.name).where(
            game.c.status != "final", game.c.kind == "regular")).all()
        committee: list[int] = sorted(set(conn.execute(
            select(poll.c.week).where(poll.c.poll == "cfp")).scalars()))
        ap: list[int] = sorted(set(conn.execute(
            select(poll.c.week).where(poll.c.poll == "ap")).scalars()))
        reports = conn.execute(select(func.count()).select_from(game_report)).scalar()
        titles = conn.execute(select(func.count()).select_from(game)
                              .where(game.c.kind == "title")).scalar()
        fcs = conn.execute(select(func.count()).select_from(game)
                           .where(game.c.kind == "fcs_playoff")).scalar()
        after = advance(conn, "week", sim=sim)
        played_titles: list[str] = list(conn.execute(
            select(game.c.status).where(game.c.kind == "title")).scalars())
    assert step.weeks_played == tuple(range(14))
    assert (meta.phase, meta.week, meta.game_date) == ("postseason", 14, "2026-11-28")
    assert len(step.user_game_ids) == 12 and reports == 12
    wins, losses = (int(x) for x in meta.record.split(" ")[0].split("-"))
    assert wins + losses == 12
    assert [(k, n) for k, n in left] == [("regular", "Army-Navy Game")]  # its own day
    assert ap == list(range(15))  # preseason, then after every week
    assert committee == [10, 11, 12, 13, 14]  # from the first ranking (after week 9)
    assert titles == 0 and fcs and fcs > 8  # the FCS playoff began the same Saturday
    assert after.weeks_played == (14,)  # championship week: the title games
    assert len(played_titles) == 10 and set(played_titles) == {"final"}


def test_injuries_count_down(generated_world: Path, tmp_path: Path) -> None:
    engine = open_copy(generated_world, tmp_path / "saves")
    with engine.connect() as conn:
        user_id = conn.execute(select(team.c.id).where(team.c.key == USER)).scalar()
        hurt = conn.execute(select(player.c.id).where(player.c.team_id == user_id)
                            .order_by(player.c.id).limit(1)).scalar()
        assert hurt is not None
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        conn.commit()
        sim = FakeSim(injuries={USER: (hurt, 2)})  # hurt in his team's next game, out 2 weeks
        advance(conn, "week", sim=sim)
        hurt_week = advance(conn, "user_game", sim=sim).weeks_played[-1]

        def clock() -> tuple[str | None, int] | None:
            row = conn.execute(select(player_state.c.injury, player_state.c.injury_weeks)
                               .where(player_state.c.player_id == hurt)).first()
            return None if row is None else (row.injury, row.injury_weeks)

        def week() -> None:
            """Sim the user's game on its own, then Continue: the rest of its day and on to the
            next game day."""
            advance(conn, "user_game", sim=sim)
            advance(conn, "week", sim=sim)

        advance(conn, "week", sim=sim)  # the rest of the day: the week's injury clocks drop
        assert clock() == ("ankle sprain", 2)
        headlines: list[str] = list(conn.execute(select(news.c.headline)).scalars())
        assert any("out 2 weeks" in h for h in headlines)
        week()
        assert hurt in sim.unavailable[-1] and clock() == ("ankle sprain", 1)
        week()
        assert hurt in sim.unavailable[-1] and clock() == (None, 0)  # healed
        week()
        assert hurt not in sim.unavailable[-1]
        assert read_career(conn).week == hurt_week + 4
    engine.dispose()


def test_the_same_seed_gives_the_same_season(generated_world: Path, tmp_path: Path) -> None:
    """Advanced week by week or all at once, the same seed plays the same season, postseason
    included."""
    engines = []
    for name, to in (("weekly", "week"), ("at-once", "season_end")):
        engine = open_copy(generated_world, tmp_path / name)
        with engine.connect() as conn:
            start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED,
                         sim=FakeSim())
            conn.commit()
            for _ in range(60):
                advance(conn, to, sim=FakeSim())  # type: ignore[arg-type]
                if read_career(conn).phase == "offseason":
                    break
        engines.append(engine)
    assert _results(engines[0]) == _results(engines[1])
    assert _polls(engines[0]) == _polls(engines[1])
    other = open_copy(generated_world, tmp_path / "other")
    with other.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED + 1,
                     sim=FakeSim())
        conn.commit()
        advance(conn, "regular_season_end", sim=FakeSim())
    assert _results(other) != _results(engines[0])
    for engine in (*engines, other):
        engine.dispose()


def test_the_real_engine_is_deterministic(generated_world: Path, tmp_path: Path) -> None:
    """Two careers on the snap engine, same seed: the same two weeks, box scores included."""
    seen = []
    for name in ("one", "two"):
        engine = open_copy(generated_world, tmp_path / name)
        with engine.connect() as conn:
            start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED)
            conn.commit()
            for _ in range(4):  # to week 0, its games, to week 1's game day, then that day on
                advance(conn, "week")
            stats = conn.execute(select(team_game_stat.c.game_id, team_game_stat.c.team_id,
                                        team_game_stat.c.stats)
                                 .order_by(team_game_stat.c.game_id,
                                           team_game_stat.c.team_id)).all()
        seen.append((_results(engine), [tuple(r) for r in stats], _polls(engine)))
        engine.dispose()
    assert seen[0] == seen[1]
    played = [r for r in seen[0][0] if r[3] == "final"]
    assert len(played) > 150 and seen[0][1]


def test_continue_stops_on_the_users_game_day(career: Engine) -> None:
    """Continue stops on the user's game day before any of its games; Sim plays his game alone;
    the next Continue plays the rest of that day and moves on to his next game day."""
    from cfbcoach.career.postseason import read_state

    sim = FakeSim()
    with career.connect() as conn:
        user_id = conn.execute(select(team.c.id).where(team.c.key == USER)).scalar()
        mine = (game.c.home_id == user_id) | (game.c.away_id == user_id)

        def stopped() -> tuple[str, int] | None:
            day = read_state(conn, 2026).extra.get("game_day")
            if not day:
                return None
            row = conn.execute(select(game.c.id, game.c.date).where(
                mine, game.c.status == "scheduled").order_by(game.c.date)).first()
            assert row is not None and row.date == day
            return day, int(row.id)

        def to_game_day() -> tuple[str, int]:
            for _ in range(6):
                advance(conn, "week", sim=sim)
                if (found := stopped()) is not None:
                    return found
            raise AssertionError("never stopped on a game day")

        day, first = to_game_day()
        that_day = select(game.c.id, game.c.status).where(game.c.date == day)
        assert {r.status for r in conn.execute(that_day)} == {"scheduled"}  # nothing played
        meta = read_career(conn)
        assert meta.game_date == day
        step = advance(conn, "user_game", sim=sim)  # Sim: his game alone
        statuses = {r.id: r.status for r in conn.execute(that_day)}
        assert step.user_game_ids == (first,) and statuses.pop(first) == "final"
        assert statuses and set(statuses.values()) == {"scheduled"}  # the rest wait
        step = advance(conn, "week", sim=sim)  # Continue: the rest, then to the next game day
        assert {r.status for r in conn.execute(that_day)} == {"final"}
        assert step.user_game_ids == ()
        found = stopped()  # the rest of the day, then on to his next game day: stopped there
        assert found is not None
        later, second = found
        assert later > day and second != first
        step = advance(conn, "week", sim=sim)  # Continue at the stop: the whole day, his game too
        assert second in step.user_game_ids
        assert {r.status for r in conn.execute(select(game.c.status).where(
            game.c.date == later))} == {"final"}


def test_a_bye_week_runs_to_its_end(generated_world: Path, tmp_path: Path) -> None:
    """Seed 26 gives Ohio State a bye right after its first game (weeks 1, 3, 4...): after Sim,
    Continue plays the rest of his day and the bye week through to its end, no game day; the next
    Continue stops on week 3's game day with nothing played."""
    from cfbcoach.career.postseason import read_state

    engine = open_copy(generated_world, tmp_path / "saves")
    sim = FakeSim()
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=26, sim=sim)
        conn.commit()
        advance(conn, "week", sim=sim)
        assert advance(conn, "user_game", sim=sim).weeks_played[-1] == 1
        step = advance(conn, "week", sim=sim)
        assert step.weeks_played == (1, 2) and step.user_game_ids == ()
        assert not read_state(conn, 2026).extra.get("game_day")
        step = advance(conn, "week", sim=sim)
        assert step.weeks_played == () and read_career(conn).week == 3
        assert read_state(conn, 2026).extra.get("game_day")
    engine.dispose()
