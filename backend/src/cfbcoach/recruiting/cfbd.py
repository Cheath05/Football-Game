"""The real high-school class from CollegeFootballData.com (optional; PLAN.md "Data").

With ``CFBD_API_KEY`` in the environment or the repo's untracked ``.env``, ``fetch_class`` reads
``GET /recruiting/players?year=<class>&classification=HighSchool`` and caches the JSON in
``data/raw/cfbd/recruits-<class>.json`` (git-ignored: never committed). A class made later uses the
cache when it is there (``cached_class``): the real prospects' names, positions, hometowns, stars
and ratings, best first. Without a key or a cache the class is generated.

Run it with ``python -m cfbcoach.recruiting.cfbd --year 2027``.
"""

import argparse
import json
import os
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cfbcoach.core.paths import REPO_ROOT, data_dir
from cfbcoach.recruiting.prospects import RealProspect

API = "https://api.collegefootballdata.com/recruiting/players"
USER_AGENT = "cfbcoach (a local single-player game)"

# 247Sports' position labels -> ours (ATH and the rest of the unknowns by build: see _position).
POSITIONS = {
    "QB": "QB", "PRO": "QB", "DUAL": "QB", "RB": "RB", "APB": "RB", "FB": "FB", "WR": "WR",
    "TE": "TE", "OT": "OT", "IOL": "OG", "OG": "OG", "OC": "C", "C": "C", "EDGE": "EDGE",
    "SDE": "EDGE", "WDE": "EDGE", "DL": "DT", "DT": "DT", "LB": "LB", "ILB": "LB", "OLB": "LB",
    "CB": "CB", "S": "S", "SAF": "S", "K": "K", "P": "P", "LS": "LS",
}


def cache_path(class_year: int) -> Path:
    return data_dir() / "raw" / "cfbd" / f"recruits-{class_year}.json"


def api_key() -> str | None:
    """CFBD_API_KEY from the environment, else from the repo's .env."""
    key = os.environ.get("CFBD_API_KEY")
    if key:
        return key.strip()
    env = REPO_ROOT / ".env"
    if env.is_file():
        for line in env.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "CFBD_API_KEY" and value.strip():
                return value.strip().strip("'\"")
    return None


def fetch_class(class_year: int, key: str | None = None, timeout: float = 30.0) -> Path:
    """Download the class into its cache file. ``ValueError`` without a key."""
    key = key or api_key()
    if not key:
        raise ValueError("no CFBD_API_KEY: put it in the environment or .env")
    url = f"{API}?year={class_year}&classification=HighSchool"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                                   "Accept": "application/json",
                                                   "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https URL)
        data = json.loads(response.read())
    path = cache_path(class_year)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def _position(raw: str | None, height: int | None, weight: int | None) -> str:
    found = POSITIONS.get((raw or "").upper())
    if found:
        return found
    if weight and weight >= 260:  # an ATH (or unknown) by his build
        return "DT"
    if weight and weight >= 225:
        return "LB"
    if height and height >= 74:
        return "WR"
    return "CB" if (weight or 0) < 190 else "S"


def parse(data: Sequence[Any]) -> list[RealProspect]:
    """CFBD's recruits (high school only), best first, as the class's real prospects."""
    rows = [d for d in data if isinstance(d, dict)
            and (d.get("recruitType") in (None, "HighSchool"))]
    rows.sort(key=lambda d: (d.get("ranking") or 10**6, -(d.get("rating") or 0.0),
                             str(d.get("name"))))
    out = []
    for d in rows:
        name = str(d.get("name") or "").split()
        if not name:
            continue
        height = round(float(d["height"])) if d.get("height") else None
        weight = round(float(d["weight"])) if d.get("weight") else None
        state = d.get("stateProvince")
        out.append(RealProspect(
            first_name=name[0], last_name=" ".join(name[1:]) or name[0],
            position=_position(d.get("position"), height, weight),
            stars=int(d.get("stars") or 0), rating=float(d["rating"]) if d.get("rating") else None,
            home_town=d.get("city") or None,
            home_state=state if isinstance(state, str) and len(state) == 2 else None,
            height_in=height, weight_lb=weight))
    return out


def cached_class(class_year: int) -> list[RealProspect]:
    """The cached real class, or none."""
    path = cache_path(class_year)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return parse(data) if isinstance(data, list) else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch a real recruiting class from CFBD")
    parser.add_argument("--year", type=int, default=2027, help="the class (enrollment year)")
    args = parser.parse_args(argv)
    try:
        path = fetch_class(args.year)
    except ValueError as exc:
        print(exc)
        return 1
    print(f"{len(cached_class(args.year))} prospects cached in {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
