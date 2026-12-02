"""Download EA SPORTS College Football 27's player ratings into ``data/raw/ea_cfb27/``.

EA's ratings site (https://www.ea.com/games/ea-sports-college-football/ratings) renders 100
players a page into the page's ``__NEXT_DATA__`` JSON. EA's JSON ratings API returns nothing
for this game, so the pages themselves are read. Each player comes with team, conference,
position, size, hometown, class, redshirt status, jersey, overall and 55 rating fields.

Polite: one request at a time with a pause between them. A page already saved is skipped, so an
interrupted fetch picks up where it stopped.

The ratings are EA's. ``data/raw`` is git-ignored and never committed (this repo is public), and
the personal build that carries them only goes on the user's own devices.
"""

import json
import math
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cfbcoach.core.paths import data_dir

BASE_URL = "https://www.ea.com/games/ea-sports-college-football/ratings"
PER_PAGE = 100
LAUNCH = "1-base"  # EA's iteration id for the launch ratings; in-season updates: cfb-ratings-week-N
# The site serves browsers; a plain, generic browser identity (nothing about this machine or user).
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/17.0 Safari/605.1.15")
_NEXT_DATA = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)

Getter = Callable[[str], str]
"""Fetches a URL's text. Tests pass a fake; the real one is ``http_get``."""


class FetchError(Exception):
    pass


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    total: int
    filters: dict[str, Any]
    iteration: str


@dataclass(frozen=True)
class FetchSummary:
    iteration: str
    folder: Path
    total: int
    pages: int
    players: int
    downloaded: int  # pages fetched this run (the rest were already saved)
    unique: int = 0  # different players: EA can serve one twice, on both sides of a page break


def raw_dir(iteration: str = LAUNCH) -> Path:
    return data_dir() / "raw" / "ea_cfb27" / iteration


def page_url(iteration: str, page: int) -> str:
    return f"{BASE_URL}?{urllib.parse.urlencode({'iteration': iteration, 'page': page})}"


def http_get(url: str, timeout: float = 30.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https URL)
        body: bytes = response.read()
    return body.decode("utf-8")


def parse_page(html: str) -> Page:
    """The players, the total and the site's filter lists (conferences and their teams,
    positions, iterations) from one ratings page."""
    match = _NEXT_DATA.search(html)
    if match is None:
        raise FetchError("no __NEXT_DATA__ in the page: EA's ratings site has changed")
    try:
        props = json.loads(match.group(1))["props"]["pageProps"]
        details = props["ratingDetails"]
        items: list[dict[str, Any]] = details["items"]
        total = int(details["totalItems"])
    except (KeyError, TypeError, ValueError) as exc:
        raise FetchError(
            f"unexpected page layout ({exc!r}): EA's ratings site has changed") from exc
    iteration = str(items[0]["iteration"]["id"]) if items else ""
    return Page(items=items, total=total, filters=props.get("ratingsFilters") or {},
                iteration=iteration)


def _save_json(path: Path, value: object) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False))
    tmp.replace(path)


def _page_file(folder: Path, page: int) -> Path:
    return folder / f"page-{page:03d}.json"


def _saved(path: Path) -> bool:
    try:
        return isinstance(json.loads(path.read_text()).get("items"), list)
    except (OSError, ValueError, AttributeError):
        return False


def _get_with_retries(get: Getter, url: str, sleep: Callable[[float], None],
                      log: Callable[[str], None], attempts: int = 4) -> str:
    wait = 5.0
    for attempt in range(1, attempts + 1):
        try:
            return get(url)
        except Exception as exc:  # network errors of every kind: retry, then give up loudly
            if attempt == attempts:
                raise FetchError(f"{url}: {exc}") from exc
            log(f"  {exc}; trying again in {wait:.0f} s")
            sleep(wait)
            wait *= 3
    raise AssertionError("unreachable")


def fetch(iteration: str = LAUNCH, delay: float = 1.0, folder: Path | None = None,
          get: Getter = http_get, sleep: Callable[[float], None] = time.sleep,
          log: Callable[[str], None] = print) -> FetchSummary:
    """Save every page of ``iteration`` as ``page-NNN.json`` plus ``filters.json`` and
    ``manifest.json``. ``delay``: seconds between requests."""
    folder = folder or raw_dir(iteration)
    folder.mkdir(parents=True, exist_ok=True)
    first = parse_page(_get_with_retries(get, page_url(iteration, 1), sleep, log))
    if first.iteration and first.iteration != iteration:
        raise FetchError(f"asked for iteration {iteration!r}, EA served {first.iteration!r}")
    pages = max(1, math.ceil(first.total / PER_PAGE))
    _save_json(folder / "filters.json", first.filters)
    _save_json(_page_file(folder, 1), {"iteration": iteration, "page": 1, "total": first.total,
                                       "items": first.items})
    downloaded = 1
    log(f"{iteration}: {first.total} players on {pages} pages")
    for number in range(2, pages + 1):
        path = _page_file(folder, number)
        if _saved(path):
            continue
        sleep(delay)
        page = parse_page(_get_with_retries(get, page_url(iteration, number), sleep, log))
        _save_json(path, {"iteration": iteration, "page": number, "total": page.total,
                          "items": page.items})
        downloaded += 1
        if number % 10 == 0 or number == pages:
            log(f"  page {number}/{pages}")
    items = [item for n in range(1, pages + 1)
             for item in json.loads(_page_file(folder, n).read_text())["items"]]
    players = len(items)
    unique = len({item.get("id") for item in items if isinstance(item, dict)})
    _save_json(folder / "manifest.json", {
        "source": BASE_URL, "iteration": iteration, "total": first.total, "pages": pages,
        "players": players, "unique_players": unique,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds")})
    if players != first.total:
        log(f"warning: {players} players saved but EA reports {first.total} "
            "(the list may have changed during the fetch; run it again to refresh)")
    if unique < players:
        # EA sorts by overall with ties in no fixed order, so a player can land on both sides
        # of a page break, and another on neither. The importer drops the repeats.
        log(f"warning: {players - unique} players appear on two pages, so about as many were "
            "likely missed (EA's order among equal overalls isn't fixed)")
    return FetchSummary(iteration=iteration, folder=folder, total=first.total, pages=pages,
                        players=players, downloaded=downloaded, unique=unique)
