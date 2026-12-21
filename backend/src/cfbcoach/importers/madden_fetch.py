"""Download EA SPORTS Madden NFL 27's player ratings into ``data/raw/ea_madden27/<iteration>/``.

EA's Madden ratings site (https://www.ea.com/games/madden-nfl/ratings) is built like the college
one (importers/ea_fetch.py): 100 players a page in the page's ``__NEXT_DATA__`` JSON, with the
same 53 rating fields, plus age, birth date, years pro and college. Iterations: ``1-base`` (the
launch rosters, with about 1,100 free agents) and ``madden-ratings-week-N`` (in-season updates,
rostered players only).

EA's pages are sorted by overall with ties in no fixed order, so paging through everything can
serve a player twice and miss another. So each team is fetched on its own (``&team=<EA id>``: a
team's whole roster, under 100 players, in one page), and the full list is paged through only
when it holds players no team has (the launch file's free agents). Saved as ``team-<id>.json``,
``page-NNN.json``, ``filters.json`` and, once complete, ``manifest.json``.

Polite: one request at a time with ``delay`` seconds between them, and a plain browser identity
(nothing about this machine or its user). A file already saved is skipped, so an interrupted
fetch picks up where it stopped. The ratings are EA's: ``data/raw`` is git-ignored and never
committed.
"""

import json
import math
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cfbcoach.core.paths import data_dir
from cfbcoach.importers.ea_fetch import (
    PER_PAGE,
    FetchError,
    Getter,
    _get_with_retries,
    _save_json,
    _saved,
    http_get,
    parse_page,
)

BASE_URL = "https://www.ea.com/games/madden-nfl/ratings"
LAUNCH = "1-base"  # the launch rosters (free agents included)
LATEST = "madden-ratings-week-14"  # the latest in-season update: the game's rosters
GAME_FOLDER = "ea_madden27"


@dataclass(frozen=True)
class MaddenFetchSummary:
    iteration: str
    folder: Path
    total: int  # players EA reports for the iteration
    teams: int  # teams fetched one by one
    rostered: int  # players on those teams
    paged: int  # players read by paging through everything (0: not needed)
    unique: int  # different players saved
    downloaded: int  # requests made this run (files already saved were skipped)


def raw_dir(iteration: str = LATEST) -> Path:
    return data_dir() / "raw" / GAME_FOLDER / iteration


def page_url(iteration: str, page: int, team: int | None = None) -> str:
    query: dict[str, str | int] = {"iteration": iteration}
    if team is not None:
        query["team"] = team
    query["page"] = page
    return f"{BASE_URL}?{urllib.parse.urlencode(query)}"


def team_ids(filters: object) -> list[int]:
    """EA's team ids from a page's ``ratingsFilters.teamGroups`` (the 8 divisions)."""
    ids: list[int] = []
    if not isinstance(filters, dict):
        return ids
    for group in filters.get("teamGroups") or []:
        for t in (group.get("teams") or []) if isinstance(group, dict) else []:
            if isinstance(t, dict) and isinstance(t.get("id"), int) \
                    and not isinstance(t.get("id"), bool):
                ids.append(t["id"])
    return sorted(set(ids))


def _team_file(folder: Path, team: int) -> Path:
    return folder / f"team-{team:02d}.json"


def _page_file(folder: Path, page: int) -> Path:
    return folder / f"page-{page:03d}.json"


def fetch(iteration: str = LATEST, delay: float = 1.0, folder: Path | None = None,
          get: Getter = http_get, sleep: Callable[[float], None] = time.sleep,
          log: Callable[[str], None] = print) -> MaddenFetchSummary:
    """Save ``iteration``'s players: every team's roster, then (only when EA reports more players
    than the teams hold) every page of the full list. ``delay``: seconds between requests."""
    folder = folder or raw_dir(iteration)
    folder.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    def request(url: str) -> Any:
        nonlocal downloaded
        if downloaded:
            sleep(delay)
        downloaded += 1
        return parse_page(_get_with_retries(get, url, sleep, log))

    first = request(page_url(iteration, 1))
    if first.iteration and first.iteration != iteration:
        raise FetchError(f"asked for iteration {iteration!r}, EA served {first.iteration!r}")
    teams = team_ids(first.filters)
    if not teams:
        raise FetchError("no teams in the page's filters: EA's ratings site has changed")
    _save_json(folder / "filters.json", first.filters)
    log(f"{iteration}: {first.total} players; {len(teams)} teams")

    rostered = 0
    for n, team in enumerate(teams, start=1):
        path = _team_file(folder, team)
        if not _saved(path):
            items: list[dict[str, Any]] = []
            page = request(page_url(iteration, 1, team))
            items.extend(page.items)
            for number in range(2, max(1, math.ceil(page.total / PER_PAGE)) + 1):
                items.extend(request(page_url(iteration, number, team)).items)
            _save_json(path, {"iteration": iteration, "team": team, "total": page.total,
                              "items": items})
        rostered += len(json.loads(path.read_text())["items"])
        if n % 8 == 0 or n == len(teams):
            log(f"  teams {n}/{len(teams)}")

    paged = 0
    pages = max(1, math.ceil(first.total / PER_PAGE))
    if first.total > rostered:  # players on no team (free agents): page through everything
        log(f"  {first.total - rostered} players aren't on a team: reading all {pages} pages")
        _save_json(_page_file(folder, 1), {"iteration": iteration, "page": 1,
                                           "total": first.total, "items": first.items})
        for number in range(2, pages + 1):
            path = _page_file(folder, number)
            if _saved(path):
                continue
            page = request(page_url(iteration, number))
            _save_json(path, {"iteration": iteration, "page": number, "total": page.total,
                              "items": page.items})
            if number % 10 == 0 or number == pages:
                log(f"  page {number}/{pages}")
        paged = sum(len(json.loads(_page_file(folder, n).read_text())["items"])
                    for n in range(1, pages + 1))
    else:
        pages = 0

    ids: set[object] = set()
    for path in sorted(folder.glob("team-*.json")) + sorted(folder.glob("page-*.json")):
        ids.update(item.get("id") for item in json.loads(path.read_text())["items"]
                   if isinstance(item, dict))
    _save_json(folder / "manifest.json", {
        "source": BASE_URL, "iteration": iteration, "total": first.total, "teams": teams,
        "pages": pages, "rostered": rostered, "paged": paged, "unique_players": len(ids),
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds")})
    if len(ids) < first.total:
        log(f"warning: {len(ids)} different players saved but EA reports {first.total} (EA's "
            "order among equal overalls isn't fixed, so paging can miss a free agent)")
    return MaddenFetchSummary(iteration=iteration, folder=folder, total=first.total,
                              teams=len(teams), rostered=rostered, paged=paged, unique=len(ids),
                              downloaded=downloaded)
