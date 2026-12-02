"""Reads EA SPORTS College Football 27's ratings, as ``cfbcoach fetch-ratings`` saved them
(``data/raw/ea_cfb27/<iteration>/page-NNN.json``), into checked player records.

Everything is checked loudly, as EA's site can change without notice:
- every position is one the game maps (``domain/positions.FROM_EA``); unknown ones are listed;
- every one of the 53 ratings is there, a whole number from 0 to 99;
- heights, weights, jerseys and overalls are in range, and names aren't blank;
- class years and redshirt statuses are ones this importer knows (``SCHOOL_YEARS``,
  ``REDSHIRT_STATUSES``);
- an id never appears twice with different contents. EA's pages are sorted by overall with ties
  in no fixed order, so a player on a page boundary can be served twice (and another missed):
  identical repeats are dropped and counted.

Home states come as full names ("Florida", "D.C.", "Non-US"): they become two-letter codes, and
anything that isn't one of the 50 states or DC becomes None (counted, by name, in the import).
"""

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cfbcoach.domain.attributes import ATTRIBUTE_KEYS, ATTRIBUTES, EA_NOT_ATTRIBUTES
from cfbcoach.domain.positions import FROM_EA
from cfbcoach.importers.ea_fetch import LAUNCH, raw_dir
from cfbcoach.world.eligibility import Eligibility, eligibility

# EA's class -> the years in the program it means for a player who never redshirted.
SCHOOL_YEARS: dict[str, int] = {"Freshman": 1, "Sophomore": 2, "Junior": 3, "Senior": 4}

# EA's redshirt status -> whether the player had a redshirt year before this season (one more
# year in the program than his class says). Under 5-in-5 nobody redshirts from 2026, so a status
# only matters for the years it adds.
REDSHIRT_STATUSES: dict[str, bool] = {
    "Previous": True,  # redshirted in an earlier season
    "Eligible": False,  # never redshirted (and could have, under the old rules)
    "InEligible": False,  # never redshirted, and the old rules no longer let him: the same here
    "Current": False,  # (not in the launch data) redshirting now: under 5-in-5 this season counts
}

_STATES: dict[str, str] = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA",
    "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH",
    "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN",
    "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
    "District of Columbia": "DC", "Washington DC": "DC",
}
STATE_CODES: frozenset[str] = frozenset(_STATES.values())  # the 50 states and DC


def _fold(name: str) -> str:
    return " ".join(name.replace(".", "").replace(",", " ").split()).casefold()


_BY_FOLDED: dict[str, str] = {_fold(name): code for name, code in _STATES.items()} | {
    code.casefold(): code for code in STATE_CODES}


def state_code(name: str | None) -> str | None:
    """A state's two-letter code from its name ("Florida", "D.C.", "fl"); None for anything
    else ("Non-US", blank, a territory)."""
    if name is None:
        return None
    return _BY_FOLDED.get(_fold(name))


class EaDataError(Exception):
    """EA's saved ratings are missing, incomplete or not in the shape this importer reads."""


@dataclass(frozen=True)
class EaPlayer:
    ea_id: int
    first_name: str
    last_name: str
    ea_team_id: int
    ea_team: str  # EA's label for his team ("Miami (Ohio)")
    ea_position: str  # EA's own (LT, LOLB, ...)
    position: str  # ours (domain/positions.py)
    height_in: int
    weight_lb: int
    home_town: str | None
    home_state: str | None  # two letters, or None outside the 50 states and DC
    school_year: str  # Freshman, Sophomore, Junior or Senior
    redshirt_status: str  # Eligible, Previous, ...
    jersey: int | None
    ea_overall: int
    ratings: tuple[int, ...]  # the 53 attributes, in ATTRIBUTE_KEYS order

    @property
    def key(self) -> str:
        """The player's content key for random streams."""
        return f"ea-{self.ea_id}"

    @property
    def redshirted(self) -> bool:
        return REDSHIRT_STATUSES[self.redshirt_status]

    @property
    def years_in_program(self) -> int:
        return SCHOOL_YEARS[self.school_year] + int(self.redshirted)

    def eligibility(self, season: int) -> Eligibility:
        return eligibility(season, self.years_in_program, self.redshirted)

    def attrs(self) -> dict[str, int]:
        return dict(zip(ATTRIBUTE_KEYS, self.ratings, strict=True))


@dataclass(frozen=True)
class EaImport:
    iteration: str
    folder: Path
    players: tuple[EaPlayer, ...]  # by EA id
    reported: int  # how many players EA's pages said there are
    repeats: int  # identical records served twice (on two pages) and dropped
    teams: dict[int, str]  # EA team id -> EA's label, from its filters and the players
    groups: dict[int, str]  # EA team id -> EA's conference group id ("Big 10"), from its filters
    other_states: Counter[str] = field(default_factory=Counter)  # home states not a US state
    extra_fields: tuple[str, ...] = ()  # rating fields EA sends that the game doesn't know


def _require(mapping: Mapping[str, Any], name: str, kind: type, where: str) -> Any:
    value = mapping.get(name)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise EaDataError(f"{where}: {name!r} is {value!r}, expected {kind.__name__}")
    return value


def _int_in(value: object, low: int, high: int, what: str, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise EaDataError(f"{where}: {what} is {value!r}, expected a whole number {low}-{high}")
    return value


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def parse_player(item: Mapping[str, Any]) -> EaPlayer:
    """One player from a page's ``items``. Raises EaDataError naming the player and the field."""
    ea_id = item.get("id")
    if not isinstance(ea_id, int) or isinstance(ea_id, bool):
        raise EaDataError(f"a player without a numeric id: {str(item)[:120]}")
    where = f"EA player {ea_id}"
    first, last = _text(item.get("firstName")), _text(item.get("lastName"))
    if first is None or last is None:
        raise EaDataError(f"{where}: a blank name ({item.get('firstName')!r} "
                          f"{item.get('lastName')!r})")
    team = _require(item, "team", dict, where)
    position = _require(item, "position", dict, where)
    ea_position = _require(position, "id", str, where)
    if ea_position not in FROM_EA:
        raise EaDataError(f"{where}: unknown position {ea_position!r}")
    school_year = _require(item, "schoolYear", str, where)
    if school_year not in SCHOOL_YEARS:
        raise EaDataError(f"{where}: unknown class {school_year!r}")
    redshirt = _require(item, "redShirtStatus", str, where)
    if redshirt not in REDSHIRT_STATUSES:
        raise EaDataError(f"{where}: unknown redshirt status {redshirt!r}")
    stats = _require(item, "stats", dict, where)
    ratings = []
    for attribute in ATTRIBUTES:
        entry = stats.get(attribute.ea)
        if not isinstance(entry, dict) or "value" not in entry:
            raise EaDataError(f"{where}: no {attribute.ea} rating")
        ratings.append(_int_in(entry["value"], 0, 99, attribute.ea, where))
    jersey = item.get("jerseyNum")
    return EaPlayer(
        ea_id=ea_id, first_name=first, last_name=last,
        ea_team_id=_require(team, "id", int, where),
        ea_team=_text(team.get("label")) or str(team.get("id")),
        ea_position=ea_position, position=FROM_EA[ea_position],
        height_in=_int_in(item.get("height"), 60, 90, "height", where),
        weight_lb=_int_in(item.get("weight"), 120, 450, "weight", where),
        home_town=_text(item.get("homeTown")), home_state=state_code(_text(item.get("homeState"))),
        school_year=school_year, redshirt_status=redshirt,
        jersey=None if jersey is None else _int_in(jersey, 0, 99, "jersey", where),
        ea_overall=_int_in(item.get("overallRating"), 0, 99, "overall", where),
        ratings=tuple(ratings),
    )


def _pages(folder: Path) -> list[Path]:
    return sorted(folder.glob("page-*.json"))


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EaDataError(f"{path}: {exc}") from exc


def _filter_teams(filters: object) -> tuple[dict[int, str], dict[int, str]]:
    """EA team id -> label and -> conference group, from filters.json's ``teamGroups``."""
    labels: dict[int, str] = {}
    groups: dict[int, str] = {}
    if not isinstance(filters, dict):
        return labels, groups
    for group in filters.get("teamGroups") or []:
        if not isinstance(group, dict):
            continue
        for t in group.get("teams") or []:
            if isinstance(t, dict) and isinstance(t.get("id"), int):
                labels[t["id"]] = _text(t.get("label")) or str(t["id"])
                groups[t["id"]] = str(group.get("id"))
    return labels, groups


def _first_problems(problems: Iterable[str], limit: int = 12) -> str:
    listed = list(problems)
    more = f" (and {len(listed) - limit} more)" if len(listed) > limit else ""
    return "; ".join(listed[:limit]) + more


def load_ea(iteration: str = LAUNCH, folder: Path | None = None) -> EaImport:
    """Every player of ``iteration`` as fetch-ratings saved it, checked. Needs the fetch to have
    finished (its ``manifest.json``)."""
    folder = folder or raw_dir(iteration)
    pages = _pages(folder)
    if not pages:
        raise EaDataError(f"no EA ratings in {folder}: run `cfbcoach fetch-ratings "
                          f"--iteration {iteration}` first")
    manifest = folder / "manifest.json"
    if not manifest.exists():
        raise EaDataError(f"{folder} has no manifest.json: the download hasn't finished "
                          "(run fetch-ratings again to complete it)")
    expected = _read_json(manifest)
    items: list[dict[str, Any]] = []
    reported = 0
    for path in pages:
        page = _read_json(path)
        if not isinstance(page, dict) or not isinstance(page.get("items"), list):
            raise EaDataError(f"{path}: not a saved ratings page")
        if page.get("iteration") not in (None, iteration):
            raise EaDataError(f"{path}: iteration {page.get('iteration')!r}, not {iteration!r}")
        reported = max(reported, int(page.get("total") or 0))
        items.extend(i for i in page["items"] if isinstance(i, dict))
    if isinstance(expected, dict) and isinstance(expected.get("pages"), int) \
            and expected["pages"] != len(pages):
        raise EaDataError(f"{folder}: {len(pages)} pages saved, the manifest lists "
                          f"{expected['pages']}")

    unknown = sorted({str((i.get("position") or {}).get("id")) for i in items} - set(FROM_EA))
    if unknown:
        raise EaDataError(f"EA positions the game doesn't map (domain/positions.FROM_EA): "
                          f"{unknown}")
    problems: list[str] = []
    by_id: dict[int, EaPlayer] = {}
    repeats = 0
    for item in items:
        try:
            parsed = parse_player(item)
        except EaDataError as exc:
            problems.append(str(exc))
            continue
        seen = by_id.get(parsed.ea_id)
        if seen is None:
            by_id[parsed.ea_id] = parsed
        elif seen == parsed:
            repeats += 1
        else:
            problems.append(f"EA player {parsed.ea_id} appears twice with different details "
                            f"({seen.first_name} {seen.last_name}, {seen.ea_team}; "
                            f"{parsed.first_name} {parsed.last_name}, {parsed.ea_team})")
    if problems:
        raise EaDataError(f"{len(problems)} problems in {folder}: {_first_problems(problems)}")

    labels, groups = _filter_teams(_read_json(folder / "filters.json")
                                   if (folder / "filters.json").exists() else None)
    for p in by_id.values():
        labels.setdefault(p.ea_team_id, p.ea_team)
    unique = {item["id"]: item for item in items}  # repeats are identical: any copy will do
    other_states: Counter[str] = Counter(
        _text(item.get("homeState")) or "(blank)" for item in unique.values()
        if state_code(_text(item.get("homeState"))) is None)
    known_fields = {a.ea for a in ATTRIBUTES} | EA_NOT_ATTRIBUTES
    extra = {name for item in unique.values() for name in (item.get("stats") or {})
             if name not in known_fields}
    return EaImport(
        iteration=iteration, folder=folder,
        players=tuple(by_id[k] for k in sorted(by_id)), reported=reported, repeats=repeats,
        teams=dict(sorted(labels.items())), groups=groups, other_states=other_states,
        extra_fields=tuple(sorted(extra)),
    )


@dataclass(frozen=True)
class TeamMatch:
    """How EA's teams line up with teams_fbs.yaml's ``ea_id``s."""

    unmapped: dict[int, str]  # EA teams with players that no FBS team claims: id -> label
    missing: dict[int, str]  # FBS teams whose EA id has no players: id -> our team key
    renamed: dict[int, tuple[str, str]]  # id -> (teams_fbs.yaml's ea_label, EA's label)
    players: Counter[int]  # EA players per EA team id


def match_teams(data: EaImport, ea_ids: Mapping[int, tuple[str, str]]) -> TeamMatch:
    """``ea_ids``: each FBS team's EA id -> (our key, the ea_label teams_fbs.yaml gives)."""
    players: Counter[int] = Counter(p.ea_team_id for p in data.players)
    unmapped = {tid: data.teams.get(tid, str(tid)) for tid in sorted(players)
                if tid not in ea_ids}
    missing = {tid: key for tid, (key, _label) in sorted(ea_ids.items()) if not players[tid]}
    renamed = {tid: (label, data.teams[tid]) for tid, (_key, label) in sorted(ea_ids.items())
               if tid in data.teams and _fold(data.teams[tid]) != _fold(label)}
    return TeamMatch(unmapped=unmapped, missing=missing, renamed=renamed, players=players)
