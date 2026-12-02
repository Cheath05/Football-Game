"""The world's definition files (data/config/world/): conferences, FBS and FCS teams, and the
roster rules. Loaded and cross-checked by ``defs.loader.load_world``."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.domain.positions import POSITION_KEYS

Level = Literal["FBS", "FCS"]
Tier = Literal["P4", "G6", "IND", "FCS"]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")]
StateCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Abbr = Annotated[str, StringConstraints(pattern=r"^[A-Z&]{2,6}$")]
Unit = Literal["offense", "defense", "special"]


class ConferenceDef(DefModel):
    key: Slug
    name: Label  # "Big Ten Conference"
    short_name: Label  # "Big Ten"
    level: Level
    tier: Tier
    ea_group: str | None = None  # EA's id for it in the ratings site's filters ("Big 10")
    teams: int = Field(ge=1)  # how many members it has this season: checked against the teams


class TeamDef(DefModel):
    key: Slug  # "ohio-state"
    school: Label  # "Ohio State"
    short_name: Label  # "Ohio St." (narrow tables)
    nickname: Label  # "Buckeyes"
    abbr: Abbr  # "OSU"
    conference: Slug
    state: StateCode
    city: Label
    latitude: float = Field(ge=17.0, le=72.0)
    longitude: float = Field(ge=-170.0, le=-60.0)
    colors: tuple[HexColor, HexColor]  # primary, secondary (lower-case hex)
    stadium: Label | None = None
    capacity: int | None = Field(default=None, ge=1000, le=120000)


class FbsTeamDef(TeamDef):
    prestige: int = Field(ge=1, le=100)  # long-run standing: titles, tradition, recent success
    ea_id: int  # EA's team id (ratings site filters)
    ea_label: Label  # EA's name for the team ("Miami (Ohio)")


class FcsTeamDef(TeamDef):
    # No stored roster: lineups are generated when the team plays an FBS team. The rating is
    # on the same scale as an FBS team's (the average of its starters' overalls).
    rating: int = Field(ge=30, le=80)


class RosterRules(DefModel):
    max_players: int = Field(ge=1)  # the NCAA's limit (105 from 2025)
    min_players: int = Field(ge=1)  # rosters are filled with generated walk-ons up to this
    floor: dict[str, int]  # the fewest a roster keeps at each position
    # The starters a team rating averages: unit -> position -> how many.
    lineup: dict[Unit, dict[str, int]]
    weights: dict[Unit, float]  # team overall's mix

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.floor) != set(POSITION_KEYS):
            raise ValueError(f"floor must list every position: {sorted(POSITION_KEYS)}")
        unknown = {p for unit in self.lineup.values() for p in unit} - set(POSITION_KEYS)
        if unknown:
            raise ValueError(f"unknown lineup positions: {sorted(unknown)}")
        if sum(self.floor.values()) > self.min_players or self.min_players > self.max_players:
            raise ValueError("floors must fit in min_players, and min_players in max_players")
        if abs(sum(self.weights.values()) - 1.0) > 1e-9:
            raise ValueError("weights must sum to 1")
        return self


class WorldDefs(DefModel):
    season: int
    conferences: tuple[ConferenceDef, ...]
    fbs: tuple[FbsTeamDef, ...]
    fcs: tuple[FcsTeamDef, ...]
    roster: RosterRules

    @model_validator(mode="after")
    def _cross_check(self) -> Self:
        problems: list[str] = []
        confs = {c.key: c for c in self.conferences}
        if len(confs) != len(self.conferences):
            problems.append("conference keys repeat")
        teams: list[TeamDef] = [*self.fbs, *self.fcs]
        keys = [t.key for t in teams]
        repeated = sorted({k for k in keys if keys.count(k) > 1})
        if repeated:
            problems.append(f"team keys repeat: {repeated}")
        for level, group in (("FBS", self.fbs), ("FCS", self.fcs)):
            abbrs = [t.abbr for t in group]
            twice = sorted({a for a in abbrs if abbrs.count(a) > 1})
            if twice:
                problems.append(f"{level} abbreviations repeat: {twice}")
        for t in teams:
            conf = confs.get(t.conference)
            if conf is None:
                problems.append(f"{t.key}: unknown conference {t.conference!r}")
            elif conf.level != ("FBS" if isinstance(t, FbsTeamDef) else "FCS"):
                problems.append(f"{t.key}: in {conf.key}, a {conf.level} conference")
        for conf in self.conferences:
            members = sum(1 for t in teams if t.conference == conf.key)
            if members != conf.teams:
                problems.append(f"{conf.key}: {members} teams, expected {conf.teams}")
        for field in ("ea_id", "ea_label"):
            values = [getattr(t, field) for t in self.fbs]
            twice = sorted({str(v) for v in values if values.count(v) > 1})
            if twice:
                problems.append(f"FBS {field} repeats: {twice}")
        if problems:
            raise ValueError("; ".join(problems))
        return self
