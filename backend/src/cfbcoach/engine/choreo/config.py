"""The choreographer's numbers (``data/config/football/choreo.yaml``), validated once and read as
plain namespaces."""

from functools import cache
from types import SimpleNamespace

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml
from cfbcoach.engine.config import FOOTBALL, plain

Pair = tuple[float, float]


class SpeedDef(DefModel):
    slow: float = Field(gt=0)
    fast: float = Field(gt=0)
    low: float
    high: float
    jog: float = Field(gt=0, le=1)
    run: float = Field(gt=0, le=1)
    burst: float = Field(gt=0, le=1)
    push: float = Field(gt=0, le=1)


class SteerDef(DefModel):
    accel: float = Field(gt=0)
    walk: float = Field(gt=0)
    ease: float = Field(gt=0)
    beat: float = Field(gt=0)
    shuffle: float = Field(ge=0)
    bounce: float = Field(ge=0)
    lively: float = Field(gt=0)
    room: float = Field(gt=0)
    shove: float = Field(ge=0)
    arm: float = Field(gt=0)
    shed: Pair
    wrestle: float = Field(ge=0)
    weave: float = Field(ge=0)
    grind: float = Field(gt=0)
    flow_step: float = Field(gt=0)
    flow_close: float = Field(gt=0, le=1)
    flow_slide: float = Field(ge=0, le=1)


class BallDef(DefModel):
    gravity: float = Field(gt=0)
    pass_speed: float = Field(gt=0)
    pass_release: float = Field(ge=0)
    snap_gun: float = Field(gt=0)
    hand_height: float = Field(gt=0)


class SepYardsDef(DefModel):
    base: float = Field(ge=0)
    per: float = Field(gt=0)
    max: float = Field(gt=0)


class WorkDef(DefModel):
    settle: float = Field(ge=0)
    shuffle: float = Field(ge=0)
    beat: float = Field(gt=0)
    run: float = Field(gt=0)
    back: float = Field(ge=0)


class PassDef(DefModel):
    drops: dict[str, Pair]
    under_center: float = Field(ge=0)
    boot_width: float
    sit: float = Field(ge=0)
    sep_yards: SepYardsDef
    work: WorkDef


class RunDef(DefModel):
    mesh: Pair
    inside: Pair
    outside: Pair
    cut: Pair


class KickDef(DefModel):
    kickoff_hang: Pair
    punt_hang: Pair
    fg_hang: Pair
    punt_depth: float
    hold_depth: float
    punt_at: float
    kick_at: float
    plant: float = Field(gt=0)
    set: float = Field(ge=0)
    drop: float = Field(gt=0)
    kicker_safety: Pair
    punter_safety: Pair
    cushion: float = Field(gt=0)
    shadow: float = Field(gt=0)
    cut: Pair


class DownDef(DefModel):
    missed: float = Field(gt=0)
    tackler: float = Field(gt=0)
    sacker: float = Field(gt=0)


class ChoreoDef(DefModel):
    speed: SpeedDef
    steer: SteerDef
    ball: BallDef
    pass_: PassDef = Field(alias="pass")
    run: RunDef
    kick: KickDef
    down: DownDef
    after: float = Field(ge=0)


@cache
def load_choreo() -> SimpleNamespace:
    d = load_yaml(config_dir() / FOOTBALL / "choreo.yaml", ChoreoDef)
    out: SimpleNamespace = plain(d.model_dump(by_alias=False))
    out.pass_.drops = {k: tuple(v) for k, v in d.pass_.drops.items()}
    return out
