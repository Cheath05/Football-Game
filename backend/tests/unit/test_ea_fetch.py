"""The EA ratings fetcher (importers/ea_fetch.py), against a fake site: no network, no EA data."""

import json
from pathlib import Path
from typing import Any

import pytest

from cfbcoach.importers.ea_fetch import (
    FetchError,
    fetch,
    page_url,
    parse_page,
    raw_dir,
)


def _page(items: list[dict[str, Any]], total: int, iteration: str = "1-base") -> str:
    props = {"props": {"pageProps": {
        "ratingDetails": {"items": items, "totalItems": total},
        "ratingsFilters": {"teamGroups": [{"id": "MAC", "teams": [{"id": 10, "label": "Ball"}]}]},
    }}}
    for item in items:
        item.setdefault("iteration", {"id": iteration})
    return ('<html><script id="__NEXT_DATA__" type="application/json">'
            f"{json.dumps(props)}</script></html>")


class FakeSite:
    """EA's ratings pages: ``total`` players, 100 a page; ``fail`` requests fail first."""

    def __init__(self, total: int, fail: int = 0, iteration: str = "1-base",
                 repeat: bool = False) -> None:
        self.total, self.fail, self.iteration, self.repeat = total, fail, iteration, repeat
        self.requests: list[str] = []

    def get(self, url: str) -> str:
        self.requests.append(url)
        if self.fail > 0:
            self.fail -= 1
            raise OSError("connection reset")
        page = int(url.rsplit("page=", 1)[1])
        first = (page - 1) * 100
        ids = list(range(first, min(first + 100, self.total)))
        if self.repeat and page == 2:
            ids[0] = 99  # the last player of page 1 again (and player 100 missed)
        return _page([{"id": i} for i in ids], self.total, self.iteration)


def test_page_url() -> None:
    assert page_url("1-base", 3).endswith("/ratings?iteration=1-base&page=3")


def test_parse_page() -> None:
    page = parse_page(_page([{"id": 1}, {"id": 2}], 250))
    assert [i["id"] for i in page.items] == [1, 2]
    assert page.total == 250 and page.iteration == "1-base"
    assert page.filters["teamGroups"][0]["id"] == "MAC"


@pytest.mark.parametrize("html", [
    "<html>no data</html>",
    '<script id="__NEXT_DATA__" type="application/json">{"props": {}}</script>',
    '<script id="__NEXT_DATA__" type="application/json">not json</script>',
])
def test_a_changed_page_is_refused(html: str) -> None:
    with pytest.raises(FetchError, match="changed"):
        parse_page(html)


def test_fetch_saves_every_page(tmp_path: Path) -> None:
    site = FakeSite(total=250)
    waits: list[float] = []
    summary = fetch(folder=tmp_path, get=site.get, sleep=waits.append, log=lambda _m: None,
                    delay=0.5)
    assert (summary.pages, summary.players, summary.unique, summary.downloaded) == \
        (3, 250, 250, 3)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "filters.json", "manifest.json", "page-001.json", "page-002.json", "page-003.json"]
    saved = json.loads((tmp_path / "page-003.json").read_text())
    assert (saved["page"], saved["total"], len(saved["items"])) == (3, 250, 50)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert (manifest["pages"], manifest["players"], manifest["unique_players"]) == (3, 250, 250)
    assert waits == [0.5, 0.5]  # a pause before each page after the first

    again = FakeSite(total=250)
    summary = fetch(folder=tmp_path, get=again.get, sleep=lambda _s: None, log=lambda _m: None)
    assert summary.downloaded == 1 and len(again.requests) == 1  # only page 1 (for the total)


def test_fetch_retries_then_gives_up(tmp_path: Path) -> None:
    site = FakeSite(total=50, fail=2)
    waits: list[float] = []
    fetch(folder=tmp_path / "a", get=site.get, sleep=waits.append, log=lambda _m: None)
    assert waits == [5.0, 15.0]  # backing off
    with pytest.raises(FetchError, match="connection reset"):
        fetch(folder=tmp_path / "b", get=FakeSite(total=50, fail=9).get,
              sleep=lambda _s: None, log=lambda _m: None)


def test_fetch_refuses_another_iteration(tmp_path: Path) -> None:
    with pytest.raises(FetchError, match="cfb-ratings-week-2"):
        fetch(iteration="1-base", folder=tmp_path,
              get=FakeSite(total=10, iteration="cfb-ratings-week-2").get,
              sleep=lambda _s: None, log=lambda _m: None)


def test_fetch_warns_about_players_served_twice(tmp_path: Path) -> None:
    messages: list[str] = []
    summary = fetch(folder=tmp_path, get=FakeSite(total=150, repeat=True).get,
                    sleep=lambda _s: None, log=messages.append)
    assert (summary.players, summary.unique) == (150, 149)
    assert any("appear on two pages" in m for m in messages)


def test_raw_dir_is_in_the_data_folder() -> None:
    from cfbcoach.core.paths import data_dir

    assert raw_dir("1-base") == data_dir() / "raw" / "ea_cfb27" / "1-base"
