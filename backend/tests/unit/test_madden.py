"""The Madden NFL 27 fetcher and importer (importers/madden_fetch.py, importers/madden.py), on a
fake site and small made-up pages in EA's shape: never EA's data (the repo is public)."""

import json
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from cfbcoach.domain.attributes import ATTRIBUTES
from cfbcoach.importers.ea_cfb import EaDataError
from cfbcoach.importers.ea_fetch import FetchError
from cfbcoach.importers.madden import load_madden, parse_birth_date, parse_player
from cfbcoach.importers.madden_fetch import fetch, page_url, team_ids

ITERATION = "madden-ratings-week-14"
GROUPS = [{"id": "3", "label": "AFC East", "teams": [{"id": 3, "label": "Bills"},
                                                     {"id": 12, "label": "Dolphins"}]},
          {"id": "4", "label": "AFC West", "teams": [{"id": 9, "label": "Chiefs"}]}]


def madden_item(ea_id: int, *, team: tuple[int, str] | None = (9, "Chiefs"),
                position: str = "QB", overall: int = 80, age: int = 27, years_pro: int = 5,
                college: str | None = "Texas Tech", birthdate: str | None = "1995-09-17 00:00:00",
                ) -> dict[str, Any]:
    """One player as Madden's ratings pages give him (the fields the importer reads, and a few it
    ignores)."""
    stats: dict[str, Any] = {a.ea: {"value": 60, "diff": 0} for a in ATTRIBUTES}
    stats["overall"] = {"value": overall, "diff": 0}
    return {
        "id": ea_id, "firstName": "Test", "lastName": f"Pro{ea_id}", "height": 74,
        "weight": 220, "overallRating": overall, "jerseyNum": ea_id % 100, "age": age,
        "yearsPro": years_pro, "college": college, "birthdate": birthdate,
        "position": {"id": position, "label": position}, "stats": stats,
        "archetype": {"id": "QB_Field", "label": "Field General"},
        "team": None if team is None else {"id": team[0], "label": team[1]},
        "avatarUrl": "https://example.invalid/a.png",
    }


def _page(items: list[dict[str, Any]], total: int, iteration: str = ITERATION) -> str:
    props = {"props": {"pageProps": {
        "ratingDetails": {"items": items, "totalItems": total},
        "ratingsFilters": {"teamGroups": GROUPS},
    }}}
    for item in items:
        item.setdefault("iteration", {"id": iteration})
    return ('<html><script id="__NEXT_DATA__" type="application/json">'
            f"{json.dumps(props)}</script></html>")


class FakeMadden:
    """Madden's ratings pages: 3 teams of ``per_team`` players and ``free_agents`` on no team."""

    def __init__(self, per_team: int = 3, free_agents: int = 0) -> None:
        self.players: list[dict[str, Any]] = []
        n = 1
        for group in GROUPS:
            for t in group["teams"]:
                for _ in range(per_team):
                    self.players.append(madden_item(n, team=(t["id"], t["label"])))
                    n += 1
        for _ in range(free_agents):
            self.players.append(madden_item(n, team=None, age=31, years_pro=9))
            n += 1
        self.requests: list[str] = []

    def get(self, url: str) -> str:
        self.requests.append(url)
        query = parse_qs(urlparse(url).query)
        page = int(query["page"][0])
        chosen = self.players
        if "team" in query:
            chosen = [p for p in chosen if p["team"] and p["team"]["id"] == int(query["team"][0])]
        items = chosen[(page - 1) * 100: page * 100]
        return _page([dict(i) for i in items], len(chosen), query["iteration"][0])


def _quiet(_message: str) -> None:
    pass


def test_urls_and_team_ids() -> None:
    assert page_url(ITERATION, 2, team=9).endswith(
        "/madden-nfl/ratings?iteration=madden-ratings-week-14&team=9&page=2")
    assert team_ids({"teamGroups": GROUPS}) == [3, 9, 12]
    assert team_ids(None) == []


def test_parse_player() -> None:
    p = parse_player(madden_item(42, position="HB", college="Ohio State", years_pro=0, age=22))
    assert (p.key, p.position, p.ea_position, p.college, p.years_pro, p.age) == \
        ("madden-42", "RB", "HB", "Ohio State", 0, 22)
    assert (p.ea_team_id, p.ea_team, p.ea_overall) == (9, "Chiefs", 80)
    assert p.birth_date == date(1995, 9, 17)
    assert len(p.ratings) == len(ATTRIBUTES)
    assert parse_player(madden_item(43, team=None)).ea_team_id is None


@pytest.mark.parametrize(("text", "expected"), [
    ("1996-11-19 00:00:00", date(1996, 11, 19)), ("1996-11-19", date(1996, 11, 19)),
    ("4/29/00", date(2000, 4, 29)), ("12/1/95", date(1995, 12, 1)), ("", None), (None, None),
    ("not a date", None), ("2/30/99", None)])
def test_birth_dates(text: object, expected: date | None) -> None:
    assert parse_birth_date(text) == expected


@pytest.mark.parametrize(("change", "message"), [
    ({"position": {"id": "ROVER"}}, "unknown position"),
    ({"age": 70}, "age"),
    ({"firstName": " "}, "blank name"),
    ({"stats": {}}, "rating"),
])
def test_a_bad_player_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(EaDataError, match=message):
        parse_player({**madden_item(7), **change})


def test_fetch_reads_every_team_and_no_pages_when_all_are_rostered(tmp_path: Path) -> None:
    site = FakeMadden(per_team=3)
    waits: list[float] = []
    summary = fetch(ITERATION, delay=1.0, folder=tmp_path, get=site.get, sleep=waits.append,
                    log=_quiet)
    assert (summary.teams, summary.rostered, summary.paged, summary.unique) == (3, 9, 0, 9)
    assert summary.downloaded == 4  # the first page, then a page per team
    assert waits == [1.0] * 3  # a second between requests (none before the first)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "filters.json", "manifest.json", "team-03.json", "team-09.json", "team-12.json"]
    data = load_madden(ITERATION, folder=tmp_path)
    assert len(data.players) == 9 and not data.free_agents
    assert data.divisions[12] == "3" and data.division_labels["4"] == "AFC West"
    assert data.teams[9] == "Chiefs"


def test_fetch_pages_through_everything_for_free_agents(tmp_path: Path) -> None:
    site = FakeMadden(per_team=2, free_agents=150)
    summary = fetch("1-base", delay=0, folder=tmp_path, get=site.get, sleep=_quiet_sleep,
                    log=_quiet)
    assert (summary.total, summary.rostered, summary.paged, summary.unique) == (156, 6, 156, 156)
    assert (tmp_path / "page-002.json").exists()
    again = fetch("1-base", delay=0, folder=tmp_path, get=site.get, sleep=_quiet_sleep,
                  log=_quiet)
    assert again.downloaded == 1  # everything was saved: only the first page is read again
    data = load_madden("1-base", folder=tmp_path)
    assert len(data.players) == 156  # the rostered players served twice count once
    assert data.repeats == 6
    assert len(data.free_agents) == 150


def _quiet_sleep(_seconds: float) -> None:
    pass


def test_another_iteration_is_refused(tmp_path: Path) -> None:
    def wrong(_url: str) -> str:
        return _page([madden_item(1)], 1, iteration="1-base")

    with pytest.raises(FetchError, match="EA served"):
        fetch(ITERATION, delay=0, folder=tmp_path, get=wrong, sleep=_quiet_sleep, log=_quiet)


def test_an_unfinished_download_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EaDataError, match="fetch-ratings"):
        load_madden(ITERATION, folder=tmp_path)
    (tmp_path / "team-09.json").write_text(json.dumps({"items": [madden_item(1)]}))
    with pytest.raises(EaDataError, match="manifest"):
        load_madden(ITERATION, folder=tmp_path)
