"""Reads EA SPORTS Madden NFL 27's ratings, as ``cfbcoach fetch-ratings --game madden`` saved
them (``data/raw/ea_madden27/<iteration>/``: ``team-NN.json`` and ``page-NNN.json``), into
checked player records.

Checked loudly, like the college importer (importers/ea_cfb.py): every position is one the game
maps (``domain/positions.FROM_EA``, the same table as college), every one of the 53 ratings is a
whole number 0-99, sizes, ages and years pro are in range, names aren't blank, and an id never
appears twice with different details within one iteration. A player with no team is a free
agent (the launch file has about 1,100).

Birth dates come in two shapes ("1996-11-19 00:00:00" and "4/29/00"); one that can't be read is
worked out from the age EA gives (as of the season's start).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from cfbcoach.domain.attributes import ATTRIBUTE_KEYS, ATTRIBUTES
from cfbcoach.domain.positions import FROM_EA
from cfbcoach.importers.ea_cfb import EaDataError, _int_in, _read_json, _require, _text
from cfbcoach.importers.madden_fetch import LATEST, raw_dir


@dataclass(frozen=True)
class MaddenPlayer:
    ea_id: int
    first_name: str
    last_name: str
    ea_team_id: int | None  # None: a free agent
    ea_team: str | None  # EA's label for his team ("NY Jets")
    ea_position: str  # EA's own (LT, LEDG, MIKE...)
    position: str  # ours (domain/positions.py)
    height_in: int
    weight_lb: int
    birth_date: date | None
    age: int
    years_pro: int
    college: str | None  # as EA names it ("Ohio State")
    jersey: int | None
    ea_overall: int
    archetype: str | None
    ratings: tuple[int, ...]  # the 53 attributes, in ATTRIBUTE_KEYS order

    @property
    def key(self) -> str:
        """The player's content key for random streams (namespaced: never an ``ea-`` key)."""
        return f"madden-{self.ea_id}"

    def attrs(self) -> dict[str, int]:
        return dict(zip(ATTRIBUTE_KEYS, self.ratings, strict=True))


@dataclass(frozen=True)
class MaddenImport:
    iteration: str
    folder: Path
    players: tuple[MaddenPlayer, ...]  # by EA id
    reported: int  # how many players EA said there are
    repeats: int  # identical records served twice and dropped
    teams: dict[int, str]  # EA team id -> EA's label
    divisions: dict[int, str]  # EA team id -> its division group's id ("3")
    division_labels: dict[str, str]  # group id -> label ("AFC East")

    @property
    def free_agents(self) -> tuple[MaddenPlayer, ...]:
        return tuple(p for p in self.players if p.ea_team_id is None)


def parse_birth_date(text: object) -> date | None:
    """"1996-11-19 00:00:00", "1996-11-19" or "4/29/00" (a two-digit year above 30 is the
    1900s); None for anything else."""
    if not isinstance(text, str) or not text.strip():
        return None
    raw = text.strip().split(" ")[0]
    try:
        if "-" in raw:
            y, m, d = (int(v) for v in raw.split("-"))
        else:
            m, d, y = (int(v) for v in raw.split("/"))
            if y < 100:
                y += 1900 if y > 30 else 2000
        return date(y, m, d)
    except ValueError:
        return None


def parse_player(item: Mapping[str, Any]) -> MaddenPlayer:
    """One player from a saved page's ``items``. Raises EaDataError naming the player and the
    field."""
    ea_id = item.get("id")
    if not isinstance(ea_id, int) or isinstance(ea_id, bool):
        raise EaDataError(f"a player without a numeric id: {str(item)[:120]}")
    where = f"Madden player {ea_id}"
    first, last = _text(item.get("firstName")), _text(item.get("lastName"))
    if first is None or last is None:
        raise EaDataError(f"{where}: a blank name ({item.get('firstName')!r} "
                          f"{item.get('lastName')!r})")
    team = item.get("team")
    if team is not None and not isinstance(team, dict):
        raise EaDataError(f"{where}: team is {team!r}")
    position = _require(item, "position", dict, where)
    ea_position = _require(position, "id", str, where)
    if ea_position not in FROM_EA:
        raise EaDataError(f"{where}: unknown position {ea_position!r}")
    stats = _require(item, "stats", dict, where)
    ratings = []
    for attribute in ATTRIBUTES:
        entry = stats.get(attribute.ea)
        if not isinstance(entry, dict) or "value" not in entry:
            raise EaDataError(f"{where}: no {attribute.ea} rating")
        ratings.append(_int_in(entry["value"], 0, 99, attribute.ea, where))
    jersey = item.get("jerseyNum")
    archetype = item.get("archetype")
    return MaddenPlayer(
        ea_id=ea_id, first_name=first, last_name=last,
        ea_team_id=None if team is None else _require(team, "id", int, where),
        ea_team=None if team is None else (_text(team.get("label")) or str(team.get("id"))),
        ea_position=ea_position, position=FROM_EA[ea_position],
        height_in=_int_in(item.get("height"), 60, 90, "height", where),
        weight_lb=_int_in(item.get("weight"), 120, 450, "weight", where),
        birth_date=parse_birth_date(item.get("birthdate")),
        age=_int_in(item.get("age"), 18, 50, "age", where),
        years_pro=_int_in(item.get("yearsPro"), 0, 30, "years pro", where),
        college=_text(item.get("college")),
        jersey=None if jersey is None else _int_in(jersey, 0, 99, "jersey", where),
        ea_overall=_int_in(item.get("overallRating"), 0, 99, "overall", where),
        archetype=_text(archetype.get("label") if isinstance(archetype, dict) else archetype),
        ratings=tuple(ratings),
    )


def _divisions(filters: object) -> tuple[dict[int, str], dict[int, str], dict[str, str]]:
    """EA team id -> label and -> division group id, and group id -> label, from
    filters.json's ``teamGroups``."""
    labels: dict[int, str] = {}
    groups: dict[int, str] = {}
    names: dict[str, str] = {}
    if not isinstance(filters, dict):
        return labels, groups, names
    for group in filters.get("teamGroups") or []:
        if not isinstance(group, dict):
            continue
        names[str(group.get("id"))] = _text(group.get("label")) or str(group.get("id"))
        for t in group.get("teams") or []:
            if isinstance(t, dict) and isinstance(t.get("id"), int):
                labels[t["id"]] = _text(t.get("label")) or str(t["id"])
                groups[t["id"]] = str(group.get("id"))
    return labels, groups, names


def load_madden(iteration: str = LATEST, folder: Path | None = None) -> MaddenImport:
    """Every player of ``iteration`` as fetch-ratings saved it, checked. Needs the fetch to have
    finished (its ``manifest.json``)."""
    folder = folder or raw_dir(iteration)
    files = sorted(folder.glob("team-*.json")) + sorted(folder.glob("page-*.json"))
    if not files:
        raise EaDataError(f"no Madden ratings in {folder}: run `cfbcoach fetch-ratings --game "
                          f"madden --iteration {iteration}` first")
    if not (folder / "manifest.json").exists():
        raise EaDataError(f"{folder} has no manifest.json: the download hasn't finished "
                          "(run fetch-ratings again to complete it)")
    manifest = _read_json(folder / "manifest.json")
    reported = int(manifest.get("total") or 0) if isinstance(manifest, dict) else 0
    items: list[dict[str, Any]] = []
    for path in files:
        saved = _read_json(path)
        if not isinstance(saved, dict) or not isinstance(saved.get("items"), list):
            raise EaDataError(f"{path}: not a saved ratings page")
        if saved.get("iteration") not in (None, iteration):
            raise EaDataError(f"{path}: iteration {saved.get('iteration')!r}, not {iteration!r}")
        items.extend(i for i in saved["items"] if isinstance(i, dict))
    unknown = sorted({str((i.get("position") or {}).get("id")) for i in items} - set(FROM_EA))
    if unknown:
        raise EaDataError(f"Madden positions the game doesn't map (domain/positions.FROM_EA): "
                          f"{unknown}")
    problems: list[str] = []
    by_id: dict[int, MaddenPlayer] = {}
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
            problems.append(f"Madden player {parsed.ea_id} appears twice with different details "
                            f"({seen.first_name} {seen.last_name}, {seen.ea_team}; "
                            f"{parsed.first_name} {parsed.last_name}, {parsed.ea_team})")
    if problems:
        shown = "; ".join(problems[:12]) + (f" (and {len(problems) - 12} more)"
                                            if len(problems) > 12 else "")
        raise EaDataError(f"{len(problems)} problems in {folder}: {shown}")
    filters = _read_json(folder / "filters.json") if (folder / "filters.json").exists() else None
    labels, groups, names = _divisions(filters)
    for p in by_id.values():
        if p.ea_team_id is not None:
            labels.setdefault(p.ea_team_id, p.ea_team or str(p.ea_team_id))
    return MaddenImport(iteration=iteration, folder=folder,
                        players=tuple(by_id[k] for k in sorted(by_id)), reported=reported,
                        repeats=repeats, teams=dict(sorted(labels.items())), divisions=groups,
                        division_labels=names)

