"""The choreographer (docs/LIVE.md, "Choreography"): a watched snap's picture, drawn from what the
engine resolved (``Game.trace``) with its own stream, ``derive_random(seed, "game", key, "choreo",
snap_no)``. It never changes the result: the engine decides and the picture follows.

``choreograph(game, play, snap_no, ball_x)`` returns the snap's ``Anim`` (a dict: hz, ids, roles,
pre, frames, events), or None when the snap left nothing to draw.
"""

from typing import Any

from cfbcoach.core.rng import derive_random
from cfbcoach.engine.choreo.config import load_choreo
from cfbcoach.engine.choreo.kicks import draw_kick
from cfbcoach.engine.choreo.plays import draw_down
from cfbcoach.engine.choreo.scene import HASHES, MID, Scene
from cfbcoach.engine.report import Play
from cfbcoach.engine.trace import Trace

__all__ = ["choreograph", "next_ball_x"]


def choreograph(trace: Trace | None, play: Play, *, seed: int, key: str, snap_no: int,
                ball_x: float | None = None) -> dict[str, Any] | None:
    """The picture of the snap ``trace`` recorded (``play`` is its log entry). ``ball_x`` is
    where the ball was spotted across the field (between the hashes), else the middle."""
    if trace is None:
        return None
    cfg = load_choreo()
    rnd = derive_random(seed, "game", key, "choreo", snap_no).random
    if trace.kind in ("kickoff", "onside", "xp"):
        bx = MID
    else:
        bx = MID if ball_x is None else min(HASHES[1], max(HASHES[0], ball_x))
    sc = Scene(cfg, rnd, float(trace.yardline), bx)
    sc.tags = list(play.tags)
    if trace.kind in ("down", "presnap"):
        return draw_down(sc, trace)
    return draw_kick(sc, trace)


def next_ball_x(anim: dict[str, Any] | None) -> float | None:
    """Where the next snap is spotted across the field after ``anim`` (the same offense): where
    the ball ended, brought in to the nearer hash."""
    if not anim or not anim["frames"]:
        return None
    x = float(anim["frames"][-1][1])
    return min(HASHES[1], max(HASHES[0], x))
