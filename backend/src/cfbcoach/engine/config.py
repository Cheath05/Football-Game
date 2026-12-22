"""The football definition files (``data/config/football/``) and the plain data the engine runs on.

``load_football()`` reads and validates every file (frozen Pydantic models, cross-checked: a
playbook's plays and formations exist, every play can be run from one of its formations, every
role and composite is known), then compiles them into ``Football``: small classes with
``__slots__``, tuples, and dicts keyed by small ints, so no Pydantic runs while a game is played.
The tuning file and the other tables of numbers become plain namespaces.

Indices used everywhere in the engine:
- offensive spots (``OFF_SPOTS``): QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB (0-10);
- defensive roles (``ROLES``): E1 E2 T1 T2 T3 M W S NB DB C1 C2 FS SS (0-13);
- zones (``ZONES``): short_out, short_in, mid_out, mid_in, deep_out, deep_mid; a zone's depth
  class is ``zone // 2`` (0 short, 1 mid, 2 deep);
- tags (``TAGS``): RUN, RPO, PASS, PA, SCREEN, SHOT;
- families (``FAMILIES``): shotgun, pistol, under_center.
"""

import bisect
import itertools
import keyword
import math
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS

FOOTBALL = Path("football")

Spot = Literal["QB", "LT", "LG", "C", "RG", "RT", "X", "Z", "SLOT", "Y", "RB"]
Skill = Literal["X", "Z", "SLOT", "Y", "RB"]
Role = Literal["E1", "E2", "T1", "T2", "T3", "M", "W", "S", "NB", "DB", "C1", "C2", "FS", "SS"]
Zone = Literal["short_out", "short_in", "mid_out", "mid_in", "deep_out", "deep_mid"]
Tag = Literal["RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT"]
Family = Literal["shotgun", "pistol", "under_center"]
Lane = Literal["edge", "int", "cover"]
Package = Literal["base", "nickel", "dime", "goal_line"]
Personnel = Literal["10", "11", "12", "13", "21", "22"]
Drop = Literal["quick", "dropback", "pa", "boot", "shot", "screen", "rpo", "hail"]
PositionKey = Literal["QB", "RB", "FB", "WR", "TE", "OT", "OG", "C", "EDGE", "DT", "LB", "CB",
                      "S", "K", "P", "LS"]
OFF_SPOTS: tuple[str, ...] = ("QB", "LT", "LG", "C", "RG", "RT", "X", "Z", "SLOT", "Y", "RB")
SKILL_SPOTS: tuple[Skill, ...] = ("X", "Z", "SLOT", "Y", "RB")
ROLES: tuple[str, ...] = ("E1", "E2", "T1", "T2", "T3", "M", "W", "S", "NB", "DB", "C1", "C2",
                          "FS", "SS")
ZONES: tuple[Zone, ...] = ("short_out", "short_in", "mid_out", "mid_in", "deep_out", "deep_mid")
TAGS: tuple[Tag, ...] = ("RUN", "RPO", "PASS", "PA", "SCREEN", "SHOT")
FAMILIES: tuple[Family, ...] = ("shotgun", "pistol", "under_center")
LANES: tuple[str, ...] = ("edge", "int", "cover")
PACKAGES: tuple[str, ...] = ("base", "nickel", "dime", "goal_line")
PERSONNEL: tuple[str, ...] = ("10", "11", "12", "13", "21", "22")
DROPS: tuple[str, ...] = ("quick", "dropback", "pa", "boot", "shot", "screen", "rpo", "hail")
SHELLS: tuple[str, ...] = ("zero", "single", "two")
TENDENCIES_OFFENSE: tuple[str, ...] = ("run_early", "run_short", "run_long", "deep", "quick")
TENDENCIES_DEFENSE: tuple[str, ...] = ("blitz", "man", "two_high", "single_high", "box")
# Receivers' sides for zone coverage: X, Y and the back on the left, Z and the slot on the right.
SPOT_SIDE: dict[str, int] = {"X": 0, "Y": 0, "RB": 0, "Z": 1, "SLOT": 1}
SPECIAL_PLAYS = ("hail-mary", "kneel", "spike")  # called by the clock, never from weights

SPOT: dict[str, int] = {s: i for i, s in enumerate(OFF_SPOTS)}
ROLE: dict[str, int] = {r: i for i, r in enumerate(ROLES)}
ZONE: dict[str, int] = {z: i for i, z in enumerate(ZONES)}
TAG: dict[str, int] = {t: i for i, t in enumerate(TAGS)}
FAMILY: dict[str, int] = {f: i for i, f in enumerate(FAMILIES)}
LANE: dict[str, int] = {lane: i for i, lane in enumerate(LANES)}
QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB = range(11)
RUN, RPO, PASS, PA, SCREEN, SHOT = range(6)

Weight = Annotated[float, Field(ge=0.0)]
Share = Annotated[float, Field(ge=0.0, le=1.0)]
Slider = Annotated[int, Field(ge=0, le=100)]
DepthSpot = Annotated[int, Field(ge=0, le=6)]
Nine = Annotated[tuple[float, ...], Field(min_length=9, max_length=9)]
Four = Annotated[tuple[float, ...], Field(min_length=4, max_length=4)]
Three = Annotated[tuple[float, ...], Field(min_length=3, max_length=3)]


# --- Rules -----------------------------------------------------------------------------------


class OvertimeDef(DefModel):
    """College overtime (``style: ncaa``: possessions from the 25, untimed, no ties) or the NFL's
    (``style: nfl``: a timed period started by a kickoff; both teams possess unless the first
    possession ends in a safety; then the next score wins; ``ties`` when its clock runs out in
    a game that allows them; playoff games play ``playoff_seconds`` periods until a winner)."""

    style: Literal["ncaa", "nfl"] = "ncaa"
    start: int = Field(ge=50, le=99)
    two_point_required_from: int = Field(ge=1)
    alternating_from: int = Field(ge=2)
    timeouts: int = Field(ge=0)
    period_seconds: int = Field(default=600, ge=60)  # nfl: a regular-season overtime period
    playoff_seconds: int = Field(default=900, ge=60)  # nfl: each playoff overtime period
    playoff_timeouts: int = Field(default=3, ge=0)  # nfl: per two playoff periods (as a half)
    ties: bool = False  # nfl: a regular-season game can end tied


class PointsDef(DefModel):
    td: int
    fg: int
    safety: int
    xp: int
    two: int
    defensive_two: int


class RulesDef(DefModel):
    quarters: int = Field(ge=1)
    quarter_seconds: int = Field(ge=60)
    play_clock: int = Field(ge=10)
    play_clock_admin: int = Field(ge=10)
    timeouts_per_half: int = Field(ge=0)
    two_minute: int = Field(ge=0)
    ready_delay: int = Field(ge=0)
    kickoff_spot: int = Field(ge=1, le=99)
    kickoff_touchback: int = Field(ge=1, le=99)
    kickoff_out_of_bounds: int = Field(ge=1, le=99)
    punt_touchback: int = Field(ge=1, le=99)
    safety_free_kick: int = Field(ge=1, le=99)
    try_spot: int = Field(ge=50, le=99)
    overtime: OvertimeDef
    points: PointsDef
    # --- Switches between the leagues (the defaults are college football's) -------------------
    # A kicked try is snapped from here (None: ``try_spot``, as a 2-point try).
    kick_try_spot: int | None = Field(default=None, ge=50, le=99)
    # In the last ``two_minute`` of a half a first down stops the clock until the ready-for-play.
    first_down_stops_late: bool = True
    # Out of bounds stops the clock until the snap inside this many seconds of the end of the 1st
    # half and of the 2nd (and of a timed overtime period); otherwise until the ready-for-play.
    oob_until_snap: tuple[int, int] = (120, 120)
    two_minute_name: str = "Two-minute timeout"
    # The runoff: an offensive foul before the snap, with the clock running inside the last
    # ``runoff_inside`` seconds of a half, runs this many seconds off (0: none).
    runoff: int = Field(default=0, ge=0)
    runoff_inside: int = Field(default=60, ge=0)
    feet_in_bounds: int = Field(default=1, ge=1, le=2)  # for a catch on the sideline
    down_untouched: bool = True  # a runner who goes down untouched is down


# --- Composites ------------------------------------------------------------------------------


class CompositesDef(DefModel):
    composites: dict[str, dict[str, Weight]]
    depth: dict[str, dict[str, Weight]]
    chart: dict[str, Annotated[int, Field(ge=1, le=12)]]
    fallback: dict[str, tuple[PositionKey, ...]]
    rotation: tuple[tuple[PositionKey, DepthSpot, DepthSpot, Share], ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems: list[str] = []
        for name, weights in self.composites.items():
            unknown = sorted(set(weights) - set(ATTRIBUTE_KEYS))
            if unknown:
                problems.append(f"{name}: unknown ratings {unknown}")
            if not any(w > 0 for w in weights.values()):
                problems.append(f"{name}: needs a weight above 0")
            if not name.isidentifier() or keyword.iskeyword(name):
                problems.append(f"{name}: composites are named like identifiers")
        named = set().union(*(set(w) for w in self.depth.values()))
        missing = sorted(named - set(self.composites))
        if missing:
            problems.append(f"unknown composites {missing}")
        for table in ("depth", "chart", "fallback"):
            if set(getattr(self, table)) != set(POSITION_KEYS):
                problems.append(f"{table} must list every position")
        if problems:
            raise ValueError("; ".join(problems))
        return self


# --- Formations and plays --------------------------------------------------------------------


class FormationDef(DefModel):
    key: Slug
    name: Label
    personnel: Personnel
    family: Family
    backs: int = Field(ge=0, le=2)
    roles: dict[Skill, tuple[PositionKey, DepthSpot]]

    @model_validator(mode="after")
    def _every_spot(self) -> Self:
        if set(self.roles) != set(SKILL_SPOTS):
            raise ValueError(f"{self.key}: roles must fill {SKILL_SPOTS}")
        return self


class FormationsFile(DefModel):
    formations: tuple[FormationDef, ...]


class PlayDef(DefModel):
    key: Slug
    name: Label
    tag: Tag
    kind: Literal["run", "pass", "rpo", "kneel", "spike"]
    families: tuple[Family, ...] = ("shotgun", "pistol", "under_center")
    backs: int = Field(default=0, ge=0, le=2)
    lead: Skill | None = None
    # runs (and the run half of a run-pass option)
    scheme: str | None = None
    carrier: Literal["RB", "QB"] = "RB"
    blockers: tuple[Spot, ...] = ()
    defenders: tuple[tuple[Role, ...], ...] = ()
    cutback: Share = 0.0
    read: tuple[Role, ...] = ()
    # the triple option's third phase: after a keep, the quarterback reads `pitch_read` and
    # pitches to the `pitch` spot when that defender takes him
    pitch: Skill | None = None
    pitch_read: tuple[Role, ...] = ()
    # passes
    concept: str | None = None
    drop: Drop | None = None
    protect: int = Field(default=5, ge=5, le=7)
    reads: tuple[tuple[Skill, str, Zone, float], ...] = ()
    beats: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        runs = self.kind in ("run", "rpo")
        passes = self.kind in ("pass", "rpo")
        if runs and (not self.scheme or not self.blockers or not self.defenders):
            raise ValueError(f"{self.key}: a run needs scheme, blockers and defenders")
        if passes and (not self.concept or self.drop is None or not self.reads):
            raise ValueError(f"{self.key}: a pass needs concept, drop and reads")
        if self.pitch is not None and (self.kind != "run" or self.carrier != "RB"
                                       or not self.read or not self.pitch_read):
            raise ValueError(f"{self.key}: a pitch is the third phase of an option off a dive")
        if self.kind == "rpo" and (len(self.reads) != 1 or not self.read):
            raise ValueError(f"{self.key}: a run-pass option reads a defender and has one route")
        if len(self.reads) > 3:
            raise ValueError(f"{self.key}: at most three reads")
        unknown = sorted(set(self.beats) - set(TENDENCIES_DEFENSE))
        if unknown:
            raise ValueError(f"{self.key}: unknown tendencies {unknown}")
        return self


class PlaysFile(DefModel):
    plays: tuple[PlayDef, ...]


# --- Defense ---------------------------------------------------------------------------------


class Fit(DefModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    run: float
    pass_: float = Field(alias="pass")
    deep: float = 0.0


class FrontDef(DefModel):
    key: Slug
    name: Label
    package: Package
    box: int = Field(ge=3, le=9)
    fit: Fit
    slots: tuple[tuple[Role, PositionKey, DepthSpot, Lane], ...]

    @model_validator(mode="after")
    def _eleven(self) -> Self:
        roles = [s[0] for s in self.slots]
        if len(self.slots) != 11 or len(set(roles)) != 11:
            raise ValueError(f"{self.key}: eleven slots with different roles")
        if not any(s[3] != "cover" for s in self.slots):
            raise ValueError(f"{self.key}: nobody rushes")
        return self


class CoverageDef(DefModel):
    key: Slug
    name: Label
    kind: Literal["man", "zone"]
    shell: Literal["zero", "single", "two"]
    rotate: int = Field(ge=0, le=3)
    deep_help: float = 0.0
    fit: Fit
    man: dict[Skill, tuple[Role, ...]] = Field(default_factory=dict)
    zones: dict[Zone, tuple[tuple[Role, ...], tuple[Role, ...]]] = Field(default_factory=dict)
    soft: dict[Zone, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _kind(self) -> Self:
        if self.kind == "man" and set(self.man) != set(SKILL_SPOTS):
            raise ValueError(f"{self.key}: man coverage assigns every skill spot")
        if self.kind == "zone" and set(self.zones) != set(ZONES):
            raise ValueError(f"{self.key}: zone coverage covers every zone")
        return self


class BlitzDef(DefModel):
    key: Slug
    name: Label
    rush: tuple[tuple[Role, ...], ...] = ()
    drop: tuple[tuple[Role, ...], ...] = ()
    fit: Fit
    coverages: tuple[Slug, ...] | None = None


class DefenseFile(DefModel):
    fronts: tuple[FrontDef, ...]
    coverages: tuple[CoverageDef, ...]
    blitzes: tuple[BlitzDef, ...]


class ModifiersFile(DefModel):
    concept_vs_coverage: dict[str, dict[Slug, float]]
    scheme_vs_front: dict[str, dict[Slug, float]]
    vs_blitz: dict[Tag, Three]
    family: dict[Family, dict[Literal["pa", "read", "run"], float]]


# --- Special teams, penalties, injuries ------------------------------------------------------


class Dist(DefModel):
    mean: float
    sd: Weight
    per_10_leg: float = 0.0
    per_10_aim: float = 0.0


class Ret(DefModel):
    mean: float
    per_10: float
    sd: Weight


class Breakaway(DefModel):
    chance: Share
    per_10: float
    extra: float
    sd: Weight
    td: Share  # a breakaway goes all the way this often


class Safety(DefModel):
    past: int = Field(ge=0)  # a return of this many yards or more got past the coverage...
    share: Share  # ...and the kicker (or punter), the last man back, makes the tackle this often


class Landing(DefModel):
    """Where an aimed dynamic kickoff comes down: yards from the receiving goal line (below 0 in
    the end zone), ``mean`` less ``per_10_leg`` per 10 points of leg over 75, give or take
    ``sd``."""

    mean: float
    per_10_leg: float
    sd: Weight


class DynamicKickoffDef(DefModel):
    """The NFL's dynamic kickoff (the 2025 rule): the landing zone runs from the receiving goal
    line to its ``zone``; short of it, or out of bounds, the ball goes to the receiving
    ``short_spot``; landing in the zone and rolling into the end zone is a touchback at
    ``zone_touchback``; landing in the end zone in the air, at ``end_zone_touchback``. No fair
    catch. The kicker aims ``deep`` (into the end zone) or ``zone`` (for a return:
    coordinators.yaml ``kickoff``)."""

    zone: int = Field(ge=1, le=50)
    short_spot: int = Field(ge=1, le=99)
    zone_touchback: int = Field(ge=1, le=99)
    end_zone_touchback: int = Field(ge=1, le=99)
    deep: Landing
    aim_zone: Landing
    end_zone_return: Share  # a kick landing in the end zone is returned this often (else downed)
    roll_in: Share  # a kick landing inside ``roll_inside`` is let roll into the end zone this often
    roll_inside: float = Field(ge=0)


class KickoffDef(DefModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    style: Literal["ncaa", "dynamic"] = "ncaa"
    dynamic: DynamicKickoffDef | None = None
    distance: Dist
    touchback: Share
    fair_catch: Share
    out_of_bounds: Share
    return_: Ret = Field(alias="return")
    breakaway: Breakaway
    safety: Safety
    duration: float

    @model_validator(mode="after")
    def _dynamic(self) -> Self:
        if self.style == "dynamic" and self.dynamic is None:
            raise ValueError("a dynamic kickoff needs its `dynamic` section")
        return self


class OnsideDef(DefModel):
    expected: Share
    surprise: Share
    distance: int


class PuntDef(DefModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    distance: Dist
    fair_catch: Share
    downed: Share
    return_: Ret = Field(alias="return")
    breakaway: Breakaway
    safety: Safety
    block: Share
    muff: Share
    pooch_from: int
    pooch_to: int
    pooch_sd: Weight
    duration: float


class FieldGoalDef(DefModel):
    snap: int
    logit_at_20: float
    per_yard: float
    per_10_aim: float
    per_10_leg: float
    leg_from: int
    block: Share
    duration: float


class ExtraPointDef(DefModel):
    logit: float
    per_10_aim: float
    block: Share


class SpecialDef(DefModel):
    kickoff: KickoffDef
    onside: OnsideDef
    punt: PuntDef
    field_goal: FieldGoalDef
    extra_point: ExtraPointDef


class PenaltyDef(DefModel):
    key: Slug
    name: Label
    side: Literal["offense", "defense", "return"]
    when: Literal["pre", "live", "after", "kick"]
    plays: Literal["any", "run", "pass"] = "any"
    rate: Share
    yards: int = Field(ge=1, le=25)
    spot: bool = False
    first_down: bool = False
    loss_of_down: bool = False
    who: tuple[PositionKey, ...]
    crowd: bool = False


class PenaltiesFile(DefModel):
    penalties: tuple[PenaltyDef, ...]


class InjuryKind(DefModel):
    name: Label
    share: Weight
    weeks: tuple[tuple[Annotated[int, Field(ge=0)], Weight], ...]


class InjuriesDef(DefModel):
    rate: Share
    exposure: dict[Literal["carrier", "tackler", "target", "rusher", "blocker", "other"], Weight]
    per_10: float
    kinds: tuple[InjuryKind, ...]


# --- Coordinators ----------------------------------------------------------------------------


class TagSituations(DefModel):
    dd: Nine
    field: Four
    clock: Three


class DefSituation(DefModel):
    dd: Nine
    clock: Three


class DefenseSituations(DefModel):
    coverage: dict[Slug, DefSituation]
    blitz: dict[Literal["none", "blitz"], DefSituation]


class Tilt(DefModel):
    run_pass: float
    deep_shots: float
    blitz: float
    shell: float
    man_zone: float


class Learn(DefModel):
    base: float
    per_100: float


class CoordinatorQuality(DefModel):
    candidates: tuple[tuple[int, Annotated[int, Field(ge=1, le=3)]], ...]
    learn: Learn
    counter: float
    noise: Weight


class Priors(DefModel):
    offense: dict[str, Share]
    defense: dict[str, Share]

    @model_validator(mode="after")
    def _every(self) -> Self:
        if set(self.offense) != set(TENDENCIES_OFFENSE) or \
                set(self.defense) != set(TENDENCIES_DEFENSE):
            raise ValueError(f"priors: offense {TENDENCIES_OFFENSE}, defense {TENDENCIES_DEFENSE}")
        return self


class FourthDownDef(DefModel):
    go: tuple[tuple[float, float], ...]
    per_aggression: float
    softness: float = Field(gt=0)
    fg_min: Share
    fg_prefer: Share
    late: int
    late_go: float
    desperate: int
    kick_first: int
    protect: float


class TwoPointDef(DefModel):
    chart: tuple[int, ...]
    from_quarter: int
    early_at: int
    anyway: Share
    untimed: bool = False  # called as an ordinary down, whatever the game clock (the NFL's)


class TempoDef(DefModel):
    used: Three
    hurry: float
    milk: float
    spike: float
    jitter: Weight


class ClockDef(DefModel):
    hurry_half: int
    hurry_game: int
    protect: int
    spike: int
    kick_fg: int
    hail_mary: int
    hail_from: int
    timeout_offense: int
    timeout_defense: int
    timeout_margin: int
    tied_kneel: int = 0
    tied_inside: int = 0
    per_score: int
    hurry_per_score: int
    hurry_scores: int
    spike_keep: int
    spike_min: float
    hail_to: int
    fg_last: Share
    kick_p: Share
    kick_window: int
    kick_window_half: int
    # In the 4th quarter, playing for a kick that only ties starts inside this (None: kick_window)
    kick_tie: int | None = None
    kick_leave: float
    kick_now: int
    reach_to: int
    reach_per_yard: float
    reach_timeout: float
    half_kneel: int
    half_kneel_inside: int
    half_defense: int
    half_defense_min: int
    half_defense_own: int
    ice: int
    ice_reach: int


class OnsideCallDef(DefModel):
    late: int
    margin: int
    one_score: int
    one_score_late: int
    deep_timeouts: int
    surprise: Share


class KickoffCallDef(DefModel):
    """The dynamic kickoff's choice (special_teams.yaml ``kickoff.dynamic``): aim for the landing
    zone (a return) or kick deep into the end zone (a touchback at the 35)."""

    zone: Share  # aims for the zone this often...
    per_10: float  # ...more (as a share) per 10 points the coverage unit beats the returner
    late: int  # leading in the 4th quarter inside this many seconds of the end...
    late_zone: Share  # ...it aims for the zone this often (deep denies a return)


class ExpectedPointsDef(DefModel):
    first_down: tuple[tuple[float, float], ...]
    down: Four
    per_yard: Four
    touchdown: float


class CoordinatorsDef(DefModel):
    situations: dict[Tag, TagSituations]
    defense_situations: DefenseSituations
    tilt: Tilt
    coordinator: CoordinatorQuality
    priors: Priors
    beats: dict[Tag, dict[str, float]]
    fourth_down: FourthDownDef
    two_point: TwoPointDef
    tempo: TempoDef
    clock: ClockDef
    onside: OnsideCallDef
    expected_points: ExpectedPointsDef
    kickoff: KickoffCallDef | None = None  # for a dynamic kickoff (the NFL's)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.situations) != set(TAGS) or set(self.beats) != set(TAGS):
            raise ValueError(f"situations and beats must list every tag: {TAGS}")
        unknown = {k for b in self.beats.values() for k in b} - set(TENDENCIES_DEFENSE)
        if unknown:
            raise ValueError(f"beats: unknown tendencies {sorted(unknown)}")
        return self


# --- Playbooks --------------------------------------------------------------------------------


class OffensePlan(DefModel):
    run_pass: Slider
    tempo: Slider
    deep_shots: Slider
    fourth_down: Slider
    two_point: Slider


class DefensePlan(DefModel):
    blitz_rate: Slider
    shell: Slider
    man_zone: Slider
    press: Slider


class OffenseBookDef(DefModel):
    key: Slug
    name: Label
    summary: Label
    formations: dict[Slug, Weight]
    plays: dict[Slug, Weight]
    plan: OffensePlan


class DefenseBookDef(DefModel):
    key: Slug
    name: Label
    summary: Label
    packages: dict[Literal["10", "11", "12", "13", "21", "22", "short"], dict[Package, Weight]]
    fronts: dict[Slug, Weight]
    coverages: dict[Slug, Weight]
    blitzes: dict[Slug, Weight]
    plan: DefensePlan

    @model_validator(mode="after")
    def _packages(self) -> Self:
        if set(self.packages) != {*PERSONNEL, "short"}:
            raise ValueError(f"{self.key}: packages for every personnel group and `short`")
        return self


# --- Tuning: sections of numbers ---------------------------------------------------------------


class TuningDef(BaseModel):
    """tuning.yaml: nested sections whose every leaf is a finite number (or a list of them). The
    engine reads it as namespaces; a knob the engine needs that's missing fails when the football
    definitions load (``REQUIRED_TUNING``), not in the middle of a game."""

    model_config = ConfigDict(extra="allow", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def _numbers(cls, data: Any) -> Any:
        def walk(node: Any, path: str) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
            elif isinstance(node, bool) or not isinstance(node, int | float) \
                    or not math.isfinite(node):
                raise ValueError(f"{path}: not a finite number")

        if not isinstance(data, dict):
            raise ValueError("tuning.yaml must be a mapping")
        walk(data, "tuning")
        return data


# The knobs the engine reads (section paths): checked at load so a typo can't fail mid-game.
REQUIRED_TUNING: tuple[str, ...] = (
    "pass.drops", "pass.separation.base", "pass.separation.per_10", "pass.separation.sd",
    "pass.separation.press_per_10", "pass.separation.press_win", "pass.separation.press_loss",
    "pass.separation.open", "pass.separation.end_zone", "pass.separation.pa_max",
    "pass.separation.pa_per_10",
    "pass.separation.pa_run_game", "pass.read.perceive", "pass.read.perceive_per_10",
    "pass.read.threshold", "pass.read.aggression", "pass.read.sticks", "pass.read.sticks_deep",
    "pass.read.sticks_deep_to",
    "pass.read.checkdown", "pass.read.value.scan", "pass.read.value.scan_per_10",
    "pass.read.value.outlet",
    "pass.read.value.glance", "pass.read.value.sticks", "pass.read.value.late",
    "pass.read.value.pick", "pass.read.value.shot", "pass.read.value.margin",
    "pass.read.hold", "pass.read.crowd", "pass.rush.rate", "pass.rush.per_10", "pass.rush.double",
    "pass.rush.free", "pass.rush.min_time", "pass.rush.pickup", "pass.rush.crowd",
    "pass.pressure.sack",
    "pass.pressure.sack_per_10", "pass.pressure.scramble", "pass.pressure.scramble_per_10",
    "pass.pressure.throwaway", "pass.pressure.throwaway_per_10", "pass.pressure.throw",
    "pass.pressure.grounding", "pass.pressure.accuracy", "pass.pressure.poise_per_10",
    "pass.accuracy.per_10", "pass.accuracy.spread", "pass.accuracy.on_run", "pass.catch.base",
    "pass.catch.sep", "pass.catch.quality", "pass.catch.hands_per_10", "pass.catch.traffic_per_10",
    "pass.catch.screen", "pass.interception.base", "pass.interception.sep",
    "pass.interception.quality", "pass.interception.ball_per_10",
    "pass.interception.decide_per_10", "pass.interception.deep", "pass.interception.forced",
    "pass.interception.return", "pass.interception.pick_six", "pass.breakup", "pass.air_spread",
    "pass.yac.base", "pass.yac.sep", "pass.yac.spread", "pass.yac.screen", "pass.yac.screen_stuff",
    "pass.yac.chain.reach", "pass.yac.chain.break", "pass.yac.chain.gap", "pass.yac.chain.fall",
    "pass.yac.breakaway", "pass.yac.chain.open_field",
    "pass.sack_yards", "pass.scramble", "pass.spike_seconds", "pass.kneel_seconds",
    "run.line_per_10", "run.numbers", "run.stuff", "run.stuff_loss", "run.vision_per_10",
    "run.gain", "run.cutback", "run.option", "run.rpo", "run.qb_numbers", "run.out_of_bounds",
    "tackle.reach", "tackle.break", "tackle.gap", "tackle.fall", "tackle.open_field",
    "tackle.assist",
    "tackle.fumble", "tackle.recover", "tackle.scoop", "clock.duration", "clock.out_of_bounds",
    "clock.hurry_oob",
    "clock.protect_oob", "home.false_start", "home.travel", "home.third_down",
    "penalties.scale", "matchup_cap",
    "garbage.third", "garbage.fourth",
)


def _league_tuning(rules: RulesDef) -> tuple[str, ...]:
    """The knobs a league's rule switches read, beyond ``REQUIRED_TUNING``."""
    extra: list[str] = []
    if rules.feet_in_bounds == 2:
        extra.append("pass.catch.two_feet")
    if not rules.down_untouched:
        extra += ["run.get_up.rate", "run.get_up.yards"]
    return tuple(extra)


def _check_tuning(raw: dict[str, Any], extra: tuple[str, ...] = ()) -> None:
    missing = []
    for path in REQUIRED_TUNING + extra:
        node: Any = raw
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                missing.append(path)
                break
            node = node[part]
    if missing:
        raise ValueError(f"tuning.yaml is missing {missing}")


def plain(node: Any) -> Any:
    """Validated definitions as plain data: models and dicts with identifier keys become
    namespaces (a Python keyword gets a trailing underscore: ``pass`` is ``pass_``), lists
    become tuples."""
    if isinstance(node, BaseModel):
        node = node.model_dump()
    if isinstance(node, dict):
        if all(isinstance(k, str) and k.isidentifier() for k in node):
            return SimpleNamespace(**{(f"{k}_" if keyword.iskeyword(k) else k): plain(v)
                                      for k, v in node.items()})
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, list | tuple):
        return tuple(plain(v) for v in node)
    return node


def depth_tables(node: Any) -> Any:
    """Tuning tables given by depth (``{short, mid, deep}``) as tuples indexed by the depth
    class (0 short, 1 mid, 2 deep), the way the resolvers read them."""
    if isinstance(node, SimpleNamespace):
        fields = vars(node)
        if set(fields) == {"short", "mid", "deep"}:
            return (fields["short"], fields["mid"], fields["deep"])
        return SimpleNamespace(**{k: depth_tables(v) for k, v in fields.items()})
    return node


# --- Compiled forms ----------------------------------------------------------------------------


class Formation:
    __slots__ = ("backs", "family", "index", "inline", "key", "name", "personnel", "roles")

    def __init__(self, d: FormationDef, index: int) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.personnel = d.personnel
        self.family = FAMILY[d.family]
        self.backs = d.backs
        # (position, depth spot) for X, Z, SLOT, Y, RB in that order
        self.roles: tuple[tuple[str, int], ...] = tuple(
            (d.roles[s][0], d.roles[s][1]) for s in SKILL_SPOTS)
        # tight ends and fullbacks block inline on runs: extra hats for the run game
        self.inline = sum(1 for pos, _ in self.roles if pos in ("TE", "FB"))


class Read:
    __slots__ = ("air", "depth", "route", "side", "spot", "zone")

    def __init__(self, spot: str, route: str, zone: str, air: float) -> None:
        self.spot = SPOT[spot]
        self.side = SPOT_SIDE[spot]
        self.route = route
        self.zone = ZONE[zone]
        self.depth = self.zone // 2
        self.air = air


class Play:
    __slots__ = ("backs", "beats", "blockers", "carrier", "concept", "cutback", "deep", "defenders",
                 "drop", "families", "index", "key", "kind", "lead", "name", "pitch",
                 "pitch_read", "protect", "quick", "read", "reads", "scheme", "tag")

    def __init__(self, d: PlayDef, index: int, tag_beats: dict[str, float]) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.tag = TAG[d.tag]
        self.kind = d.kind
        self.families = frozenset(FAMILY[f] for f in d.families)
        self.backs = d.backs
        self.lead = SPOT[d.lead] if d.lead else -1
        self.scheme = d.scheme or ""
        self.carrier = SPOT[d.carrier]
        self.blockers = tuple(SPOT[s] for s in d.blockers)
        self.defenders = tuple(tuple(ROLE[r] for r in group) for group in d.defenders)
        self.cutback = d.cutback
        self.read = tuple(ROLE[r] for r in d.read)
        self.pitch = SPOT[d.pitch] if d.pitch else -1
        self.pitch_read = tuple(ROLE[r] for r in d.pitch_read)
        self.concept = d.concept or ""
        self.drop = DROPS.index(d.drop) if d.drop else -1
        self.protect = d.protect
        self.reads = tuple(Read(*r) for r in d.reads)
        self.deep = self.tag == SHOT or any(r.depth == 2 for r in self.reads)
        self.quick = self.drop in (DROPS.index("quick"), DROPS.index("screen"),
                                   DROPS.index("rpo"))
        # what the play punishes: its tag's counters plus its own, by TENDENCIES_DEFENSE
        merged = dict(tag_beats)
        for k, v in d.beats.items():
            merged[k] = merged.get(k, 0.0) + v
        self.beats: tuple[float, ...] = tuple(merged.get(t, 0.0) for t in TENDENCIES_DEFENSE)

    def fits(self, f: Formation) -> bool:
        """Whether the play can be run from ``f``."""
        if f.family not in self.families or f.backs < self.backs:
            return False
        return self.lead < 0 or f.roles[self.lead - X][0] in ("TE", "FB")


class Front:
    __slots__ = ("box", "fit_pass", "fit_run", "index", "key", "lanes", "name", "package",
                 "role_slot", "slots")

    def __init__(self, d: FrontDef, index: int) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.package = d.package
        self.box = d.box
        self.fit_run, self.fit_pass = d.fit.run, d.fit.pass_
        # (role, position, depth spot) for the eleven, and each one's rush lane
        self.slots: tuple[tuple[int, str, int], ...] = tuple(
            (ROLE[r], pos, spot) for r, pos, spot, _ in d.slots)
        self.lanes: tuple[int, ...] = tuple(LANE[s[3]] for s in d.slots)
        self.role_slot: dict[int, int] = {ROLE[s[0]]: i for i, s in enumerate(d.slots)}


class Coverage:
    __slots__ = ("deep_help", "fit_deep", "fit_pass", "fit_run", "index", "is_man", "key", "man",
                 "name", "rotate", "shell", "soft", "zones")

    def __init__(self, d: CoverageDef, index: int) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.is_man = d.kind == "man"
        self.shell = SHELLS.index(d.shell)
        self.rotate = d.rotate
        self.deep_help = d.deep_help
        self.fit_run, self.fit_pass, self.fit_deep = d.fit.run, d.fit.pass_, d.fit.deep
        # man: offensive spot -> roles in order; zone: zone -> (left roles, right roles)
        self.man: dict[int, tuple[int, ...]] = {
            SPOT[spot]: tuple(ROLE[r] for r in roles) for spot, roles in d.man.items()}
        self.zones: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...] = tuple(
            (tuple(ROLE[r] for r in d.zones[z][0]), tuple(ROLE[r] for r in d.zones[z][1]))
            for z in ZONES) if not self.is_man else ()
        self.soft: tuple[float, ...] = tuple(d.soft.get(z, 0.0) for z in ZONES)


class Blitz:
    __slots__ = ("coverages", "drop", "fit_pass", "fit_run", "index", "key", "name", "rush")

    def __init__(self, d: BlitzDef, index: int, coverage_index: dict[str, int]) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.rush = tuple(tuple(ROLE[r] for r in group) for group in d.rush)
        self.drop = tuple(tuple(ROLE[r] for r in group) for group in d.drop)
        self.fit_run, self.fit_pass = d.fit.run, d.fit.pass_
        self.coverages = frozenset(coverage_index[c] for c in d.coverages) \
            if d.coverages is not None else frozenset(coverage_index.values())


class Penalty:
    __slots__ = ("crowd", "first_down", "index", "key", "loss_of_down", "name", "plays", "side",
                 "rate", "spot", "when", "who", "yards")

    def __init__(self, d: PenaltyDef, index: int, scale: float) -> None:
        self.key, self.name, self.index = d.key, d.name, index
        self.side, self.when, self.plays = d.side, d.when, d.plays
        self.rate = d.rate * scale
        self.yards, self.spot = d.yards, d.spot
        self.first_down, self.loss_of_down = d.first_down, d.loss_of_down
        self.who = d.who
        self.crowd = d.crowd


class OffenseBook:
    """An offensive playbook, compiled: its plays and formations, which formations each play can
    be run from (with their weights), and the plan's defaults."""

    __slots__ = ("formations", "key", "name", "plan", "play_formations", "plays", "summary")

    def __init__(self, d: OffenseBookDef, plays: dict[str, Play],
                 formations: dict[str, Formation]) -> None:
        self.key, self.name, self.summary = d.key, d.name, d.summary
        self.formations = tuple((formations[k], w) for k, w in d.formations.items() if w > 0)
        self.plays = tuple((plays[k], w) for k, w in d.plays.items() if w > 0)
        self.plan = d.plan
        self.play_formations: dict[int, tuple[tuple[Formation, ...], tuple[float, ...]]] = {}
        for play in [p for p, _ in self.plays] + [plays[k] for k in SPECIAL_PLAYS]:
            fits = [(f, w) for f, w in self.formations if play.fits(f)]
            if not fits and play.key == "kneel":
                fits = [(formations["victory"], 1.0)]
            if not fits and play.key in SPECIAL_PLAYS:
                fits = [self.formations[0]]
            self.play_formations[play.index] = (
                tuple(f for f, _ in fits), tuple(itertools.accumulate(w for _, w in fits)))


class DefenseBook:
    __slots__ = ("blitzes", "coverages", "fronts", "key", "name", "packages", "plan", "summary")

    def __init__(self, d: DefenseBookDef, fronts: dict[str, Front],
                 coverages: dict[str, Coverage], blitzes: dict[str, Blitz]) -> None:
        self.key, self.name, self.summary = d.key, d.name, d.summary
        self.packages: dict[str, tuple[tuple[str, ...], tuple[float, ...]]] = {
            group: (tuple(p for p, w in weights.items() if w > 0),
                    tuple(itertools.accumulate(w for w in weights.values() if w > 0)))
            for group, weights in d.packages.items()}
        by_package: dict[str, list[tuple[Front, float]]] = {}
        for key, w in d.fronts.items():
            if w > 0:
                by_package.setdefault(fronts[key].package, []).append((fronts[key], w))
        self.fronts: dict[str, tuple[tuple[Front, ...], tuple[float, ...]]] = {
            p: (tuple(f for f, _ in items), tuple(itertools.accumulate(w for _, w in items)))
            for p, items in by_package.items()}
        self.coverages = tuple((coverages[k], w) for k, w in d.coverages.items() if w > 0)
        self.blitzes = tuple((blitzes[k], w) for k, w in d.blitzes.items() if w > 0)
        self.plan = d.plan


class Football:
    """Everything the engine reads, compiled (see the module's docstring)."""

    def __init__(self, rules: RulesDef, composites: CompositesDef, formations: FormationsFile,
                 plays: PlaysFile, defense: DefenseFile, modifiers: ModifiersFile,
                 special: SpecialDef, penalties: PenaltiesFile, injuries: InjuriesDef,
                 coordinators: CoordinatorsDef, tuning: dict[str, Any],
                 offense_books: list[OffenseBookDef], defense_books: list[DefenseBookDef]) -> None:
        self.rules = plain(rules)
        self.points = plain(rules.points)
        self.composites = composites
        self.formations = tuple(Formation(f, i) for i, f in enumerate(formations.formations))
        self.formation = {f.key: f for f in self.formations}
        tag_beats = coordinators.beats
        self.plays = tuple(Play(p, i, tag_beats[p.tag]) for i, p in enumerate(plays.plays))
        self.play = {p.key: p for p in self.plays}
        self.fronts = tuple(Front(f, i) for i, f in enumerate(defense.fronts))
        self.front = {f.key: f for f in self.fronts}
        self.coverages = tuple(Coverage(c, i) for i, c in enumerate(defense.coverages))
        self.coverage = {c.key: c for c in self.coverages}
        coverage_index = {c.key: c.index for c in self.coverages}
        self.blitzes = tuple(Blitz(b, i, coverage_index) for i, b in enumerate(defense.blitzes))
        self.blitz = {b.key: b for b in self.blitzes}
        # modifiers by index: concept -> per coverage; scheme -> per front
        self.concept_mod: dict[str, tuple[float, ...]] = {
            concept: tuple(row.get(c.key, 0.0) for c in self.coverages)
            for concept, row in modifiers.concept_vs_coverage.items()}
        self.scheme_mod: dict[str, tuple[float, ...]] = {
            scheme: tuple(row.get(f.key, 0.0) for f in self.fronts)
            for scheme, row in modifiers.scheme_vs_front.items()}
        self.vs_blitz: tuple[tuple[float, ...], ...] = tuple(
            tuple(modifiers.vs_blitz[t]) for t in TAGS)
        self.family_mod: tuple[tuple[float, float, float], ...] = tuple(
            (modifiers.family[f]["pa"], modifiers.family[f]["read"], modifiers.family[f]["run"])
            for f in FAMILIES)
        self.special = plain(special)
        scale = float(tuning["penalties"]["scale"])
        self.penalties = tuple(Penalty(p, i, scale) for i, p in enumerate(penalties.penalties))
        self.injuries = injuries
        self.coord = plain(coordinators)
        self.coord_def = coordinators
        self.tuning = depth_tables(plain(tuning))
        self.offense_books = {b.key: OffenseBook(b, self.play, self.formation)
                              for b in offense_books}
        self.defense_books = {b.key: DefenseBook(b, self.front, self.coverage, self.blitz)
                              for b in defense_books}
        # 4th-down go distances and 1st-and-10 expected points by yard line (0-100)
        fd = coordinators.fourth_down
        self.go_distance = tuple(_interpolate(fd.go, y) for y in range(101))
        ep = coordinators.expected_points
        self.ep_first = tuple(_interpolate(ep.first_down, y) for y in range(101))


def _interpolate(points: tuple[tuple[float, float], ...], x: float) -> float:
    xs = [p[0] for p in points]
    if x <= xs[0]:
        return points[0][1]
    if x >= xs[-1]:
        return points[-1][1]
    i = bisect.bisect_right(xs, x)
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


# --- Loading -------------------------------------------------------------------------------------


LEAGUES: tuple[str, ...] = ("ncaa", "nfl")
# A league's own football files (docs/ENGINE.md, "League rules"): each is merged over college
# football's file of the same name in football/ (mappings key by key, anything else replaced),
# so a league file says only what differs. College football has none: its rules are football/.
LEAGUE_FOOTBALL: dict[str, Path] = {"nfl": Path("leagues") / "nfl" / "football"}
OVERRIDABLE = ("rules", "special_teams", "coordinators", "tuning", "penalties", "injuries")


def load_football(league: str = "ncaa") -> Football:
    """data/config/football/ (with ``league``'s override files merged over it), validated and
    compiled; read once per config folder and league."""
    if league not in LEAGUES:
        raise ValueError(f"unknown league {league!r}: one of {LEAGUES}")
    return _football(config_dir(), league)


def _read_raw(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except (OSError, yaml.YAMLError) as exc:
        raise DefinitionError(f"{path}: {exc}") from exc


def merge(base: Any, over: Any) -> Any:
    """``over`` merged into ``base``: mappings key by key (recursively), anything else replaced."""
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = merge(base[k], v) if k in base else v
        return out
    return over


def _league_raw(root: Path, league: str, name: str) -> tuple[Any, Path]:
    """football/<name>.yaml as raw data, with the league's override merged over it."""
    path = root / FOOTBALL / f"{name}.yaml"
    raw = _read_raw(path)
    over_folder = LEAGUE_FOOTBALL.get(league)
    if over_folder is not None:
        over_path = root / over_folder / f"{name}.yaml"
        if over_path.exists():
            over = _read_raw(over_path)
            if not isinstance(over, dict):
                raise DefinitionError(f"{over_path}: an override must be a mapping")
            raw = merge(raw, over)
            path = over_path
    return raw, path


def _league_yaml[M: BaseModel](root: Path, league: str, name: str, model: type[M]) -> M:
    if league not in LEAGUE_FOOTBALL:
        return load_yaml(root / FOOTBALL / f"{name}.yaml", model)
    raw, path = _league_raw(root, league, name)
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise DefinitionError(f"{path}: {exc}") from exc


@cache
def _football(root: Path, league: str = "ncaa") -> Football:
    folder = root / FOOTBALL
    over_folder = LEAGUE_FOOTBALL.get(league)
    if over_folder is not None and (root / over_folder).is_dir():
        stray = sorted(p.stem for p in (root / over_folder).glob("*.yaml")
                       if p.stem not in OVERRIDABLE)
        if stray:
            raise DefinitionError(f"{root / over_folder}: no football file to override for "
                                  f"{stray} (one of {OVERRIDABLE})")
    rules = _league_yaml(root, league, "rules", RulesDef)
    composites = load_yaml(folder / "composites.yaml", CompositesDef)
    formations = load_yaml(folder / "formations.yaml", FormationsFile)
    plays = load_yaml(folder / "plays.yaml", PlaysFile)
    defense = load_yaml(folder / "defense.yaml", DefenseFile)
    modifiers = load_yaml(folder / "modifiers.yaml", ModifiersFile)
    special = _league_yaml(root, league, "special_teams", SpecialDef)
    penalties = _league_yaml(root, league, "penalties", PenaltiesFile)
    injuries = _league_yaml(root, league, "injuries", InjuriesDef)
    coordinators = _league_yaml(root, league, "coordinators", CoordinatorsDef)
    raw_tuning, tuning_path = _league_raw(root, league, "tuning")
    try:
        TuningDef.model_validate(raw_tuning)
        _check_tuning(raw_tuning, _league_tuning(rules))
        ratings = raw_tuning.get("ratings", {})
        for name in ("offset", "centre"):
            unknown = sorted(set(ratings.get(name, {})) - set(composites.composites))
            if unknown:
                raise ValueError(f"ratings.{name}: unknown composites {unknown}")
        if ratings and "offset" not in ratings:
            raise ValueError("ratings needs an offset")
        if ratings.get("stretch", 1.0) != 1.0 \
                and set(ratings.get("centre", {})) != set(composites.composites):
            raise ValueError("ratings.stretch needs a centre for every composite")
    except (ValidationError, ValueError) as exc:
        raise DefinitionError(f"{tuning_path}: {exc}") from exc
    if special.kickoff.style == "dynamic" and coordinators.kickoff is None:
        raise DefinitionError(f"{folder}: a dynamic kickoff needs coordinators.yaml `kickoff`")
    offense_books = [load_yaml(p, OffenseBookDef)
                     for p in sorted((folder / "playbooks" / "offense").glob("*.yaml"))]
    defense_books = [load_yaml(p, DefenseBookDef)
                     for p in sorted((folder / "playbooks" / "defense").glob("*.yaml"))]
    problems = _cross_check(formations, plays, defense, modifiers, coordinators, offense_books,
                            defense_books)
    if problems:
        raise DefinitionError(f"{folder}: " + "; ".join(problems))
    return Football(rules, composites, formations, plays, defense, modifiers, special, penalties,
                    injuries, coordinators, raw_tuning, offense_books, defense_books)


def _cross_check(formations: FormationsFile, plays: PlaysFile, defense: DefenseFile,
                 modifiers: ModifiersFile, coordinators: CoordinatorsDef,
                 offense_books: list[OffenseBookDef],
                 defense_books: list[DefenseBookDef]) -> list[str]:
    """Everything that refers to something else, checked: a broken reference names itself."""
    problems: list[str] = []

    def unique(kind: str, keys: list[str]) -> None:
        twice = sorted({k for k in keys if keys.count(k) > 1})
        if twice:
            problems.append(f"{kind} keys repeat: {twice}")

    formation_keys = {f.key for f in formations.formations}
    play_keys = {p.key for p in plays.plays}
    front_keys = {f.key for f in defense.fronts}
    coverage_keys = {c.key for c in defense.coverages}
    blitz_keys = {b.key for b in defense.blitzes}
    unique("formation", [f.key for f in formations.formations])
    unique("play", [p.key for p in plays.plays])
    unique("front", [f.key for f in defense.fronts])
    unique("coverage", [c.key for c in defense.coverages])
    unique("blitz", [b.key for b in defense.blitzes])
    unique("offense playbook", [b.key for b in offense_books])
    unique("defense playbook", [b.key for b in defense_books])
    if "victory" not in formation_keys:
        problems.append("formations: a `victory` formation is needed for kneels")
    missing_special = sorted(set(SPECIAL_PLAYS) - play_keys)
    if missing_special:
        problems.append(f"plays: missing {missing_special}")
    if "none" not in blitz_keys:
        problems.append("blitzes: a `none` blitz (no extra rushers) is needed")
    for b in defense.blitzes:
        for c in b.coverages or ():
            if c not in coverage_keys:
                problems.append(f"blitz {b.key}: unknown coverage {c}")
    for p in plays.plays:
        if p.concept and p.concept not in modifiers.concept_vs_coverage:
            problems.append(f"play {p.key}: concept {p.concept} has no modifiers")
        if p.scheme and p.scheme not in modifiers.scheme_vs_front:
            problems.append(f"play {p.key}: scheme {p.scheme} has no modifiers")
    for row in modifiers.concept_vs_coverage.values():
        problems += [f"modifiers: unknown coverage {k}" for k in row if k not in coverage_keys]
    for row in modifiers.scheme_vs_front.values():
        problems += [f"modifiers: unknown front {k}" for k in row if k not in front_keys]
    for key in coordinators.defense_situations.coverage:
        if key not in coverage_keys:
            problems.append(f"defense_situations: unknown coverage {key}")
    missing_cov = sorted(coverage_keys - set(coordinators.defense_situations.coverage))
    if missing_cov:
        problems.append(f"defense_situations: no situations for {missing_cov}")
    compiled_formations = {f.key: Formation(f, i) for i, f in enumerate(formations.formations)}
    compiled_plays = {p.key: Play(p, i, {}) for i, p in enumerate(plays.plays)}
    for book in offense_books:
        for key in book.formations:
            if key not in formation_keys:
                problems.append(f"offense {book.key}: unknown formation {key}")
        for key in book.plays:
            if key not in play_keys:
                problems.append(f"offense {book.key}: unknown play {key}")
            elif key in SPECIAL_PLAYS:
                problems.append(f"offense {book.key}: {key} is called by the clock, not weights")
            elif not any(compiled_plays[key].fits(compiled_formations[f])
                         for f, w in book.formations.items()
                         if w > 0 and f in compiled_formations):
                problems.append(f"offense {book.key}: no formation can run {key}")
        if not any(w > 0 for w in book.plays.values()):
            problems.append(f"offense {book.key}: no plays")
    fronts_by_key = {f.key: f for f in defense.fronts}
    for dbook in defense_books:
        for key in dbook.fronts:
            if key not in front_keys:
                problems.append(f"defense {dbook.key}: unknown front {key}")
        for key in dbook.coverages:
            if key not in coverage_keys:
                problems.append(f"defense {dbook.key}: unknown coverage {key}")
        for key in dbook.blitzes:
            if key not in blitz_keys:
                problems.append(f"defense {dbook.key}: unknown blitz {key}")
        packages = {fronts_by_key[k].package for k, w in dbook.fronts.items()
                    if w > 0 and k in fronts_by_key}
        used = {p for weights in dbook.packages.values() for p, w in weights.items() if w > 0}
        for package in sorted(used - packages):
            problems.append(f"defense {dbook.key}: no front for its {package} package")
        if dbook.blitzes.get("none", 0) <= 0:
            problems.append(f"defense {dbook.key}: needs the `none` blitz")
        cov = [c for c, w in dbook.coverages.items() if w > 0 and c in coverage_keys]
        blitz_defs = {b.key: b for b in defense.blitzes}
        for c in cov:
            if not any((blitz_defs[b].coverages is None or c in (blitz_defs[b].coverages or ()))
                       for b, w in dbook.blitzes.items() if w > 0 and b in blitz_defs):
                problems.append(f"defense {dbook.key}: no blitz goes with {c}")
    return problems
