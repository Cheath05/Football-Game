"""An NFL game in the live viewer (docs/LIVE.md, "NFL games"): the dynamic kickoff's picture, the
overtime the scorebug shows, and a game ending level."""

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Engine
from test_engine_nfl import NFL, _tied_at_the_end

from cfbcoach.engine import load_teams
from cfbcoach.engine.inputs import GameSetup, TeamInput
from cfbcoach.engine.load import season_of
from cfbcoach.live.session import LiveGame


@pytest.fixture(scope="module")
def pair(gen_engine: Engine) -> Iterator[dict[str, TeamInput]]:
    with gen_engine.connect() as c:
        yield load_teams(c, NFL, season=season_of(c))


def _setup(pair: dict[str, TeamInput], seed: int) -> GameSetup:
    return GameSetup(pair[NFL[0]], pair[NFL[1]], f"live-nfl-{seed}", seed, season=2026)


def _plays(live: LiveGame) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while not live.ended:
        out += [m for m in live.handle({"type": "next"}) if m["type"] == "play"]
    return out


def test_the_dynamic_kickoffs_picture(pair: dict[str, TeamInput]) -> None:
    """Ten men on the receiving 40, the front on their 35, nobody but the kicker and the
    returners moving before the ball comes down; and a return ends where the play did."""
    seen = returned = 0
    for seed in range(1, 4):
        for m in _plays(LiveGame("k", _setup(pair, seed))):
            p, a = m["play"], m["anim"]
            if p["kind"] != "kickoff" or p["yardline"] != 35:
                continue
            seen += 1
            pre = a["pre"]
            cover, front = range(1, 11), range(13, 22)
            assert pre[1] < 35  # the kicker, behind the ball
            assert all(59 <= pre[2 * i + 1] <= 60 for i in cover)
            assert all(65 <= pre[2 * i + 1] <= 70 for i in front)
            assert all(80 <= pre[2 * i + 1] <= 100 for i in (11, 12))
            for f in a["frames"]:
                if f[0] >= a["kick"]["land"]:
                    break
                for i in (*cover, *front):
                    assert abs(f[5 + 2 * i] - pre[2 * i]) < 0.3
                    assert abs(f[6 + 2 * i] - pre[2 * i + 1]) < 0.3
            kinds = [e["kind"] for e in a["events"]]
            if "tackle" in kinds and "fumble" not in kinds:
                returned += 1
                assert m["state"]["down"] == 1
                assert abs(a["frames"][-1][2] - (100 - m["state"]["yardline"])) < 1.5 \
                    or "penalty" in p["tags"]
    assert seen > 10 and returned > 5


def test_overtime_in_the_scorebug(pair: dict[str, TeamInput]) -> None:
    live = LiveGame("o", _setup(pair, 3))
    assert live.state()["overtime"] is None and live.state()["phase"] == "kickoff"
    _tied_at_the_end(live.game)
    notes = []
    ended: dict[str, Any] = {}
    while not live.ended:
        for m in live.handle({"type": "next"}):
            if m["type"] == "play" and m["state"]["overtime"]:
                s = m["state"]
                notes.append(s["overtime"]["note"])
                assert s["period"] == 5 and s["overtime"]["timeouts"] == 2
                assert s["clock"] is not None
            if m["type"] == "end":
                ended = m["report"]
    assert notes and notes[0] == "Both teams get the ball"
    assert set(notes) <= {"Both teams get the ball", "Next score wins",
                          *(f"{live.game.abbr[i]} must score" for i in (0, 1))}
    assert ended["overtimes"] == 1
    if ended["home"]["score"] == ended["away"]["score"]:
        assert ended["winner"] is None


def test_what_comes_before_a_snap_doesnt_give_it_away(pair: dict[str, TeamInput]) -> None:
    """The two-minute warning and the end of a quarter come with the score and the ball as they
    were, not as the snap after them left them."""
    warnings = between = 0
    for seed in range(1, 4):
        live = LiveGame("w", _setup(pair, seed))
        shown = live.state()
        while not live.ended:
            batch = [m for m in live.handle({"type": "next"}) if m["type"] == "play"]
            for m, after in zip(batch, batch[1:], strict=False):
                if m["anim"] is None and after["anim"] is not None:
                    s, p = m["state"], after["play"]
                    assert (s["home"], s["away"]) == (shown["home"], shown["away"])
                    assert (s["period"], s["clock"], s["ball_on"]) == (
                        p["period"], p["clock"], p["ball_on"])
                    if m["play"]["text"] == "Two-minute warning":
                        warnings += 1
                        # a clock that ran into it was to stop there; a play that ran past it
                        # had already stopped the clock
                        if p["clock"] == "2:00":
                            between += 1
                            assert shown["stop_at"] == 120
            if batch:
                shown = batch[-1]["state"]
                if shown["stop_at"] is not None:
                    assert shown["period"] in (2, 4, 5) and shown["seconds"] > 120
    assert warnings > 0 and between > 0
