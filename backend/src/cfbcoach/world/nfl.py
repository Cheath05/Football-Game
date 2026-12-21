"""The NFL's part of the base world (docs/NFL.md, N1): its 2 conferences, 32 teams in 8 divisions,
their rosters and a free-agent pool, written after college football's rows so every college id
stays as it was (``world/build.py`` calls ``build_nfl``).

- **From Madden** (``importers/madden.py``): the latest iteration's rosters (week 14), each player
  rated by the NFL's overall formula (``leagues/nfl/overall.yaml``, Madden's own kept beside it),
  with his birth date, years pro and college (linked to a world team when the name is one). The
  launch file's free agents, those on no week-14 roster, become the free-agent pool (no team,
  status ``free_agent``).
- **Generated** (``--generated``, and the fallback when no Madden data is cached): every club's
  roster made up from ``leagues/nfl/profiles.yaml`` at a level drawn for the club, ages 21-36,
  years pro to match, names from world/names.yaml; and a generated free-agent pool.
- Either way, generated depth players (young, the practice squad's kind) fill each roster to the
  floors and the minimum of ``leagues/nfl/roster.yaml``, and every pro gets a hidden potential
  and a development trait from his age (the young can still grow) and how good he is.

A pro's college eligibility is used up: his enrolled and last seasons are worked out back from his
years pro, so nothing college ever counts him (and ``years_pro`` marks him a pro,
world/leagues.py). Every draw comes from a ``core.rng`` stream keyed by the player's content key.
"""

import math
import random
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Any

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, normal, pick_weighted, randint
from cfbcoach.defs.loader import NFL_FOLDER, load_nfl_colleges, load_nfl_generation, load_world
from cfbcoach.defs.nfl import NflGenerationDef, NflTeamDef, NflWorldDefs
from cfbcoach.defs.world import FbsTeamDef
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import EaDataError
from cfbcoach.importers.madden import MaddenImport, MaddenPlayer, load_madden
from cfbcoach.importers.madden_fetch import LATEST
from cfbcoach.importers.madden_fetch import LAUNCH as MADDEN_LAUNCH
from cfbcoach.ratings.overall import OverallModel, load_overall
from cfbcoach.ratings.profiles import load_profiles
from cfbcoach.world.generate import (
    DEV_TRAITS,
    PlayerMaker,
    Profiles,
    RatingSource,
    Shape,
    Templates,
    _trait_bases,
    load_generation,
    load_names,
    load_places,
)
from cfbcoach.world.leagues import NFL, NFL_LEVEL
from cfbcoach.world.team_ratings import TeamRatings, rate_lineup

_ORDER = {key: i for i, key in enumerate(POSITION_KEYS)}
FREE_AGENT = "free_agent"
NFL_TEAMS = 32
DIVISIONS = 8


def age_on(birth: date, on: date) -> int:
    """Age in whole years on ``on``."""
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def season_day(season: int) -> date:
    """The day ages are counted on in a season: July 1, as its career starts."""
    return date(season, 7, 1)


def birth_for_age(age: int, season: int, offset: int) -> date:
    """A birth date that makes him ``age`` on the season's day: ``offset`` (0-364) days after the
    earliest such date."""
    earliest = season_day(season - age - 1) + timedelta(days=1)
    return earliest + timedelta(days=offset % 365)


@dataclass
class Pro:
    """A pro before he gets a row id."""

    key: str
    team: str | None  # the club's key; None: a free agent
    first_name: str
    last_name: str
    position: str
    ratings: tuple[int, ...]
    overall: int
    height_in: int
    weight_lb: int
    jersey: int | None
    birth_date: date
    years_pro: int
    college: str | None
    college_key: str | None
    source: str  # madden or generated
    kind: str  # madden, free agent, generated or depth
    ea_position: str | None = None
    ea_overall: int | None = None
    ea_id: int | None = None
    potential: int = 0
    dev_trait: str = "normal"

    def age(self, season: int) -> int:
        return age_on(self.birth_date, season_day(season))


@dataclass
class Club:
    team: NflTeamDef
    players: list[Pro] = field(default_factory=list)
    names: set[tuple[str, str]] = field(default_factory=set)
    jerseys: set[int] = field(default_factory=set)
    serial: Counter[str] = field(default_factory=Counter)

    def add(self, p: Pro) -> None:
        self.players.append(p)
        self.names.add((p.first_name, p.last_name))
        if p.jersey is not None:
            self.jerseys.add(p.jersey)

    def next_key(self, position: str) -> str:
        self.serial[position] += 1
        return f"gen-nfl-{self.team.key}-{position.lower()}-{self.serial[position]}"


@dataclass
class NflBuild:
    world: NflWorldDefs
    clubs: list[Club]
    free_agents: list[Pro]
    rows: dict[str, list[dict[str, Any]]]
    team_ids: dict[str, int]
    source: str  # madden or generated
    iteration: str | None
    launch: str | None  # where the free agents came from
    model: OverallModel
    ratings: dict[str, TeamRatings]
    unmapped: dict[int, str]  # EA teams with players that no teams.yaml team claims
    missing: list[str]  # teams.yaml teams with no Madden players
    colleges_linked: int = 0  # pros whose college is a world team
    colleges_named: int = 0  # pros with a college


# --- Colleges ---------------------------------------------------------------------------------


def college_fold(name: str) -> str:
    """A college's name for matching: lower case, no accents, punctuation or "&", "St." read as
    "State", and "University" left out ("Texas A&M" and "Texas AM" are the same)."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9 ]+", " ", plain.lower().replace("&", "")).split()
    return " ".join({"st": "state"}.get(w, w) for w in words if w != "university")


class Colleges:
    """College names as EA writes them ("Miami (FL)", "Ohio State") to world team keys. ``tiers``:
    names by team key, strongest claim first (a team's own names, then Madden's spellings, then
    what fans call it), so "USC" is Southern California's own name before it is anyone's alias."""

    def __init__(self, tiers: Sequence[Mapping[str, Sequence[str]]]) -> None:
        self._by: dict[str, str] = {}
        for names in tiers:
            for key in sorted(names):
                for name in names[key]:
                    self._by.setdefault(college_fold(name), key)

    def key(self, college: str | None) -> str | None:
        return None if college is None else self._by.get(college_fold(college))


def college_names() -> list[dict[str, list[str]]]:
    """Every world college team's names by key, in Colleges' tiers: its school, short name and
    EA's label (world/*.yaml); leagues/nfl/colleges.yaml's spellings; world/aliases.yaml's."""
    from cfbcoach.defs.aliases import load_aliases

    world = load_world()
    aliases = load_aliases()
    teams = [*world.fbs, *world.fcs]
    own = {t.key: [t.school, t.short_name, *([t.ea_label] if isinstance(t, FbsTeamDef) else [])]
           for t in teams}
    spellings = {k: list(v) for k, v in load_nfl_colleges().items()}
    return [own, spellings, {t.key: aliases.team(t.key) for t in teams}]


# --- Potential and traits ----------------------------------------------------------------------


def pro_potential_and_trait(seed: int, key: str, overall: int, age: int, settings: NflGenerationDef,
                            league_mean: float, league_sd: float) -> tuple[int, str]:
    """A pro's hidden potential (his overall plus room to grow: some at 21, none past the ages
    generation.yaml lists) and development trait (tilted towards the rarer ones by his room and,
    ``overall_weight`` of it, how good he already is). From his own stream."""
    rng = derive_random(seed, "pro-potential", key)
    p, traits = settings.potential, settings.dev_traits
    z = normal(rng)
    ages = sorted(p.room_by_age)
    mean_room = p.room_by_age[max(ages[0], age)] if age <= ages[-1] else 0.0
    room = max(0.0, mean_room + p.room_sd * z) if mean_room > 0 else 0.0
    potential = max(overall, min(99, overall + math.floor(room + 0.5)))
    w = traits.overall_weight
    standing_overall = (overall - league_mean) / league_sd if league_sd > 0 else 0.0
    standing = ((1 - w) * z + w * standing_overall) / math.hypot(1 - w, w)
    tilts = tuple(traits.tilt[t] for t in DEV_TRAITS)
    bases = _trait_bases(tuple(traits.shares[t] for t in DEV_TRAITS), tilts)
    weights = [b * math.exp(t * standing) for b, t in zip(bases, tilts, strict=True)]
    return potential, pick_weighted(rng, DEV_TRAITS, weights)


def _years_pro(rng: Any, age: int, gen: NflGenerationDef) -> int:
    years = round(age - gen.rookie_age + normal(rng, 0.0, gen.years_pro_sd))
    return max(0, min(age - 20, years))


# --- Players -----------------------------------------------------------------------------------


def _madden_pro(p: MaddenPlayer, team: str | None, season: int, model: OverallModel,
                colleges: Colleges, kind: str) -> Pro:
    birth = p.birth_date or birth_for_age(p.age, season, 182)
    return Pro(key=p.key, team=team, first_name=p.first_name, last_name=p.last_name,
               position=p.position, ratings=p.ratings,
               overall=model.overall(p.position, p.ratings), height_in=p.height_in,
               weight_lb=p.weight_lb, jersey=p.jersey, birth_date=birth, years_pro=p.years_pro,
               college=p.college, college_key=colleges.key(p.college), source="madden",
               kind=kind, ea_position=p.ea_position, ea_overall=p.ea_overall, ea_id=p.ea_id)


class ProMaker:
    """Generated pros: ratings and names by world/generate.py's PlayerMaker, ages, years pro and
    colleges by leagues/nfl/generation.yaml."""

    def __init__(self, maker: PlayerMaker, gen: NflGenerationDef, season: int, seed: int,
                 colleges: Sequence[tuple[str, str]]) -> None:
        self.maker, self.gen, self.season, self.seed = maker, gen, season, seed
        self.colleges = list(colleges)  # (school, key), strongest first

    def make(self, key: str, team: Club | None, position: str, overall: int, age: int,
             kind: str, taken_names: set[tuple[str, str]], taken_jerseys: set[int]) -> Pro:
        rng = derive_random(self.seed, "generated-pro", key)
        state = team.team.state if team is not None else "TX"
        made = self.maker.make(key, position, overall, state, 0.0, taken_names, taken_jerseys)
        years = _years_pro(rng, age, self.gen)
        school, college_key = self.colleges[randint(rng, 0, len(self.colleges) - 1)]
        birth = birth_for_age(age, self.season, randint(rng, 0, 364))
        return Pro(key=key, team=None if team is None else team.team.key,
                   first_name=made.first_name, last_name=made.last_name, position=position,
                   ratings=made.ratings, overall=made.overall, height_in=made.height_in,
                   weight_lb=made.weight_lb, jersey=None if team is None else made.jersey,
                   birth_date=birth, years_pro=years, college=school, college_key=college_key,
                   source="generated", kind=kind)


class Copied:
    """Generated pros' ratings copied from Madden's players at the position, or, at a position
    Madden has nobody at, made from the NFL's profiles."""

    def __init__(self, templates: Templates, profiles: Profiles) -> None:
        self.templates, self.profiles = templates, profiles
        self._have = templates.positions()

    def _source(self, position: str) -> RatingSource:
        return self.templates if position in self._have else self.profiles

    def shape(self, position: str, overall: int, rng: random.Random) -> Shape:
        return self._source(position).shape(position, overall, rng)

    def overall_point(self, position: str, point: str) -> float:
        return self._source(position).overall_point(position, point)


def _age(rng: Any, weights: Mapping[int, float]) -> int:
    ages = sorted(weights)
    return pick_weighted(rng, ages, [weights[a] for a in ages])


def _generated_club(club: Club, pros: ProMaker, source: RatingSource) -> None:
    g = pros.gen.generated
    shift = normal(derive_random(pros.seed, "generated-club", club.team.key), 0.0, g.team_sd)
    for position in sorted(g.roster_shape, key=_ORDER.__getitem__):
        for _ in range(g.roster_shape[position]):
            key = club.next_key(position)
            rng = derive_random(pros.seed, "generated-club-player", key)
            age = _age(rng, pros.gen.ages)
            wanted = (source.overall_point(position, "mean") + shift
                      + g.age_offset.get(age, 0.0) + normal(rng, 0.0, g.player_sd))
            overall = max(g.min_overall, min(99, round(wanted)))
            club.add(pros.make(key, club, position, overall, age, "generated", club.names,
                               club.jerseys))


def _depth(club: Club, pros: ProMaker, source: RatingSource, shape: Mapping[str, int],
           floor: Mapping[str, int], minimum: int, lift: float) -> None:
    """Depth players up to each position's floor, then the roster's minimum."""
    d = pros.gen.depth
    counts = Counter(p.position for p in club.players)

    def add(position: str) -> None:
        key = club.next_key(position)
        rng = derive_random(pros.seed, "depth-pro", key)
        age = _age(rng, d.ages)
        wanted = source.overall_point(position, d.base) - d.drop + lift + normal(rng, 0.0, d.sd)
        overall = max(d.min_overall, min(99, round(wanted)))
        club.add(pros.make(key, club, position, overall, age, "depth", club.names, club.jerseys))
        counts[position] += 1

    for position in POSITION_KEYS:
        while counts[position] < floor[position]:
            add(position)
    size = sum(shape.values())
    while len(club.players) < minimum and size > 0:
        position = max(shape, key=lambda p: (shape[p] * minimum / size - counts[p], -_ORDER[p]))
        add(position)


def _generated_free_agents(pros: ProMaker, source: RatingSource) -> list[Pro]:
    g = pros.gen.generated
    shape = g.roster_shape
    size = sum(shape.values())
    counts: Counter[str] = Counter()
    out: list[Pro] = []
    names: set[tuple[str, str]] = set()
    for n in range(g.free_agents):
        position = max(shape, key=lambda p: (shape[p] * (n + 1) / size - counts[p], -_ORDER[p]))
        counts[position] += 1
        key = f"gen-nfl-fa-{position.lower()}-{counts[position]}"
        rng = derive_random(pros.seed, "generated-free-agent", key)
        age = _age(rng, pros.gen.ages)
        wanted = (source.overall_point(position, "mean") - g.free_agent_drop
                  + g.age_offset.get(age, 0.0) + normal(rng, 0.0, g.player_sd))
        overall = max(g.min_overall, min(99, round(wanted)))
        out.append(pros.make(key, None, position, overall, age, "free agent", names, set()))
    return out


# --- The build ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class StartIds:
    """The first ids the NFL's rows take (after college football's)."""

    conference: int
    team: int
    player: int


def _madden(iteration: str, launch: str | None) -> tuple[MaddenImport, MaddenImport | None]:
    rosters = load_madden(iteration)
    pool = None
    if launch is not None and launch != iteration:
        try:
            pool = load_madden(launch)
        except EaDataError:
            pool = None  # no launch file cached: the free-agent pool stays empty
    return rosters, pool


def nfl_configured() -> bool:
    """Whether the config has an NFL (a mod's, or a test's, may be college football only)."""
    return (config_dir() / NFL_FOLDER / "teams.yaml").exists()


def madden_cached(iteration: str = LATEST) -> bool:
    """Whether the Madden rosters are there to build from."""
    try:
        load_madden(iteration)
    except EaDataError:
        return False
    return True


def build_nfl(season: int, start: StartIds, *, seed: int, generated: bool,
              iteration: str = LATEST, launch: str | None = MADDEN_LAUNCH,
              colleges: Sequence[Mapping[str, Sequence[str]]] | None = None,
              strongest: Sequence[tuple[str, str]] = (),
              log: Callable[[str], None] = print) -> NflBuild:
    """The NFL's rows (see the module's docstring), ids from ``start``. ``colleges``: every world
    college team's names by key (for linking a pro's college); ``strongest``: (school, key) of
    the strongest FBS programs, where generated pros went to college."""
    world = load_world(NFL)
    if world.season != season:
        raise ValueError(f"leagues/nfl/teams.yaml is for {world.season}, the world for {season}")
    gen = load_nfl_generation()
    if set(gen.dev_traits.shares) != set(DEV_TRAITS):
        raise ValueError(f"leagues/nfl/generation.yaml: dev_traits must list {DEV_TRAITS}")
    model = load_overall(NFL)
    rules = world.roster
    index = Colleges(colleges or college_names())
    clubs = {t.key: Club(t) for t in world.teams}
    unmapped: dict[int, str] = {}
    missing: list[str] = []
    data: MaddenImport | None = None
    pool: MaddenImport | None = None
    source: RatingSource
    if generated:
        source = Profiles(load_profiles(NFL), model)
    else:
        data, pool = _madden(iteration, launch)
        source = Copied(Templates(data.players, model, load_generation()),
                        Profiles(load_profiles(NFL), model))
    maker = PlayerMaker(model, source, load_generation(), load_names(), load_places(), seed)
    schools = list(strongest[: gen.colleges]) or [("Ohio State", "ohio-state")]
    pros = ProMaker(maker, gen, season, seed, schools)

    free_agents: list[Pro] = []
    if data is not None:
        by_ea = {t.ea_id: t.key for t in world.teams}
        for p in data.players:
            key = by_ea.get(p.ea_team_id) if p.ea_team_id is not None else None
            if key is None:
                if p.ea_team_id is not None:
                    unmapped[p.ea_team_id] = data.teams.get(p.ea_team_id, str(p.ea_team_id))
                continue
            clubs[key].add(_madden_pro(p, key, season, model, index, "madden"))
        missing = sorted(k for k, c in clubs.items() if not c.players)
        if pool is not None:
            rostered = {p.ea_id for p in data.players}
            free_agents = [_madden_pro(p, None, season, model, index, "free agent")
                           for p in pool.free_agents if p.ea_id not in rostered]
    else:
        for club in clubs.values():
            _generated_club(club, pros, source)
        free_agents = _generated_free_agents(pros, source)
    means = {k: mean(p.overall for p in c.players) for k, c in clubs.items() if c.players}
    league_mean = mean(means.values()) if means else 0.0
    for key, club in clubs.items():
        lift = gen.depth.team_factor * (means.get(key, league_mean) - league_mean)
        _depth(club, pros, source, gen.generated.roster_shape, rules.floor, rules.min_players,
               lift)

    everyone = [p for c in clubs.values() for p in c.players] + free_agents
    overalls = [p.overall for p in everyone]
    o_mean, o_sd = (mean(overalls), pstdev(overalls)) if overalls else (0.0, 0.0)
    for pro in everyone:
        pro.potential, pro.dev_trait = pro_potential_and_trait(
            seed, pro.key, pro.overall, pro.age(season), gen, o_mean, o_sd)
    ratings = {k: rate_lineup(_by_position(c.players), rules) for k, c in clubs.items()}
    rows, team_ids = _rows(world, [clubs[t.key] for t in world.teams], free_agents, start,
                           season, ratings)
    linked = sum(pro.college_key is not None for pro in everyone if pro.source == "madden")
    named = sum(pro.college is not None for pro in everyone if pro.source == "madden")
    log(f"the NFL from {'generated players' if generated else f'Madden ({iteration})'}: "
        f"{len(rows['player'])} players, {len(free_agents)} free agents")
    return NflBuild(world=world, clubs=[clubs[t.key] for t in world.teams],
                    free_agents=free_agents, rows=rows, team_ids=team_ids,
                    source="generated" if generated else "madden",
                    iteration=None if generated else iteration,
                    launch=None if generated or pool is None else pool.iteration, model=model,
                    ratings=ratings, unmapped=unmapped, missing=missing, colleges_linked=linked,
                    colleges_named=named)


def _by_position(players: Sequence[Pro]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for p in players:
        out.setdefault(p.position, []).append(p.overall)
    return out


def _rows(world: NflWorldDefs, clubs: Sequence[Club], free_agents: Sequence[Pro],
          start: StartIds, season: int, ratings: Mapping[str, TeamRatings]
          ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    conference_ids = {c.key: start.conference + i for i, c in enumerate(world.conferences)}
    team_ids = {c.team.key: start.team + i for i, c in enumerate(clubs)}
    teams, members = [], []
    for club in clubs:
        t = club.team
        division = world.division(t.division)
        teams.append({
            "id": team_ids[t.key], "key": t.key, "school": t.school, "short_name": t.short_name,
            "nickname": t.nickname, "abbr": t.abbr, "level": NFL_LEVEL, "state": t.state,
            "city": t.city, "latitude": t.latitude, "longitude": t.longitude,
            "color_primary": t.colors[0], "color_secondary": t.colors[1], "stadium": t.stadium,
            "capacity": t.capacity, "prestige": max(1, min(100, ratings[t.key].overall)),
            "fcs_rating": None, "ea_team_id": t.ea_id, "ea_label": t.ea_label, "league": NFL})
        members.append({"season": season, "team_id": team_ids[t.key],
                        "conference_id": conference_ids[division.conference],
                        "division": division.name})
    rostered = sorted((p for c in clubs for p in c.players),
                      key=lambda p: (team_ids[p.team or ""], _ORDER[p.position], -p.overall,
                                     p.key))
    pool = sorted(free_agents, key=lambda p: (_ORDER[p.position], -p.overall, p.key))
    players, attrs = [], []
    for pid, p in enumerate([*rostered, *pool], start=start.player):
        players.append({
            "id": pid, "key": p.key, "team_id": None if p.team is None else team_ids[p.team],
            "first_name": p.first_name, "last_name": p.last_name, "position": p.position,
            "ea_position": p.ea_position, "jersey": p.jersey, "height_in": p.height_in,
            "weight_lb": p.weight_lb, "home_town": None, "home_state": None,
            # College eligibility used up: his college years end the season before his first
            "enrolled_season": season - p.years_pro - 4, "last_season": season - p.years_pro - 1,
            "redshirted": False, "overall": p.overall, "ea_overall": p.ea_overall,
            "potential": p.potential, "dev_trait": p.dev_trait, "source": p.source,
            "ea_id": p.ea_id, "status": "active" if p.team is not None else FREE_AGENT,
            "birth_date": p.birth_date.isoformat(), "years_pro": p.years_pro,
            "college": p.college, "college_key": p.college_key})
        attrs.append({"player_id": pid, **dict(zip(ATTRIBUTE_KEYS, p.ratings, strict=True))})
    return {
        "conference": [{"id": conference_ids[c.key], "key": c.key, "name": c.name,
                        "short_name": c.short_name, "level": NFL_LEVEL, "tier": NFL_LEVEL,
                        "league": NFL} for c in world.conferences],
        "team": teams, "membership": members, "player": players, "player_attr": attrs,
    }, team_ids
