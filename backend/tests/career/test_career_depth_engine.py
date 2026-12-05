"""Stored depth charts on the real engine (M6): the engine plays a team from its stored chart, a
chart equal to its own ordering changes nothing, and with no chart stored nothing changes."""

from pathlib import Path

from conftest import SEED, USER, FakeSim, open_copy

from cfbcoach.career.new import start_career
from cfbcoach.career.sim import EngineSim
from cfbcoach.engine.config import load_football
from cfbcoach.engine.game import composite_spec
from cfbcoach.engine.inputs import TeamInput
from cfbcoach.engine.lineup import Roster

OTHER = "michigan"


def test_the_engine_plays_the_stored_chart(generated_world: Path, tmp_path: Path) -> None:
    engine = open_copy(generated_world, tmp_path / "saves")
    sim = EngineSim()
    spec = composite_spec(load_football())
    with engine.connect() as conn:
        start_career(conn, mode="classic", team=USER, coach="Coach", seed=SEED, sim=FakeSim())
        auto = {k: sim.auto_depth(conn, k, season=2026) for k in (USER, OTHER)}
        plain = sim.load_teams(conn, [USER, OTHER], season=2026, unavailable=frozenset(),
                               playbooks={})
        same = sim.load_teams(conn, [USER, OTHER], season=2026, unavailable=frozenset(),
                              playbooks={}, depth=auto)
        swapped_qbs = {**auto[USER], "QB": [auto[USER]["QB"][1], auto[USER]["QB"][0]],
                       "KR": [auto[USER]["CB"][0]]}
        swapped = sim.load_teams(conn, [USER], season=2026, unavailable=frozenset(),
                                 playbooks={}, depth={USER: swapped_qbs})[USER]

    def game(teams: object) -> tuple[int, int, int]:
        t = dict(teams)  # type: ignore[call-overload]
        played = sim.play(t[USER], t[OTHER], key="depth-test", seed=SEED, season=2026,
                          neutral=False, keep_report=False)
        return played.home, played.away, int(played.team_stats[0]["plays"])  # type: ignore[index]

    assert game(plain) == game(same)
    roster = Roster(swapped, 0, spec)  # type: ignore[arg-type]
    assert [m.id for m in roster.charts["QB"][:2]] == swapped_qbs["QB"]
    assert roster.kr.id == auto[USER]["CB"][0]
    base = Roster(plain[USER], 0, spec)  # type: ignore[arg-type]
    assert {p: [m.id for m in line] for p, line in base.charts.items()} == {
        p: ids for p, ids in auto[USER].items() if p not in ("KR", "PR")}
    assert isinstance(swapped, TeamInput) and dict(swapped.depth)["QB"] == tuple(
        swapped_qbs["QB"])
    engine.dispose()
