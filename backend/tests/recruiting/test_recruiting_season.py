"""A whole season and the rollover on the fake simulator: recruiting runs inside the career loop
(steps as the season is played, the early period and signing day), the freshman classes at the
rollover are the signees (walk-ons only fill what's short), rosters stay within the limits, and
the next class is there to recruit."""

from collections import Counter

from sqlalchemy import Engine, func, select

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import read_career
from cfbcoach.career.sim import Simulator
from cfbcoach.defs.loader import load_world
from cfbcoach.persistence.schema import news, player, team
from cfbcoach.recruiting.actions import set_auto
from cfbcoach.recruiting.hooks import read_state
from cfbcoach.recruiting.queries import rankings, team_class
from cfbcoach.recruiting.tables import recruit


def test_a_season_of_recruiting_fills_the_next_rosters(career: Engine,
                                                       fake_sim: Simulator) -> None:
    rules = load_world().roster
    with career.connect() as conn:
        set_auto(conn, True)
        conn.commit()
        regular = advance(conn, "regular_season_end", sim=fake_sim)
        mid: Counter[str] = Counter(conn.execute(select(recruit.c.status)
                                   .where(recruit.c.class_year == 2027)).scalars())
        state = read_state(conn)
        advance(conn, "season_end", sim=fake_sim)
        early = read_state(conn)
        rolled = advance(conn, "next_season", sim=fake_sim)
        meta = read_career(conn)
        status: Counter[str] = Counter(conn.execute(select(recruit.c.status)
                                      .where(recruit.c.class_year == 2027)).scalars())
        freshmen: Counter[str] = Counter(conn.execute(select(player.c.source).where(
            player.c.enrolled_season == 2027, player.c.status == "active")).scalars())
        sizes: dict[int, int] = dict(conn.execute(select(player.c.team_id, func.count()).where(
            player.c.status == "active", player.c.team_id.is_not(None))
            .group_by(player.c.team_id)).all())
        fbs: set[int] = set(conn.execute(select(team.c.id).where(team.c.level == "FBS")).scalars())
        user = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar()
        mine = conn.execute(select(func.count()).select_from(player).where(
            player.c.team_id == user, player.c.source == "recruit")).scalar()
        next_class = conn.execute(select(func.count()).select_from(recruit)
                                  .where(recruit.c.class_year == 2028)).scalar()
        stories = conn.execute(select(func.count()).select_from(news)
                               .where(news.c.kind == "recruiting")).scalar()
        # The enrolled class is slimmed: its signees keep what history reads, the rest go.
        slimmed: set[str] = set(conn.execute(select(recruit.c.ratings).where(
            recruit.c.class_year == 2027)).scalars())
        fresh = conn.execute(select(func.count()).select_from(recruit).where(
            recruit.c.class_year == 2028, recruit.c.ratings != "")).scalar()
        old_class = team_class(conn, None, 2027)
        old_ranks = rankings(conn, 2027)["rows"]
    assert mid["committed"] + mid["signed"] > 1000  # most commit during the season
    assert state is not None and state.last_step is not None and not state.signing_done
    assert early is not None and early.early_done
    assert any("signees after National Signing Day" in h for h in rolled.headlines)
    assert meta.season == 2027 and meta.phase == "preseason"
    assert set(status) == {"enrolled"} and status["enrolled"] > 2400
    assert slimmed == {""} and fresh == 3000
    assert old_class["recruits"] and all(r["status"] == "enrolled" for r in old_class["recruits"])
    assert old_ranks and old_ranks[0]["points"] > 0
    assert freshmen["recruit"] == status["enrolled"]
    assert freshmen["generated"] < freshmen["recruit"] / 4  # walk-ons only fill the gaps
    assert all(rules.min_players <= sizes[t] <= rules.max_players for t in fbs)
    assert mine and mine >= 15
    assert next_class == 3000 and stories
    assert regular.phase == "postseason"
