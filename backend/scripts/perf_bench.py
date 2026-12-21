"""Times a career the way the app plays it (docs/PERFORMANCE.md): a new career, weekly Continues,
the Home page's and other pages' reads, then from the start again a regular season in one go,
the postseason and Next season. Works in a folder of its own (never the user's saves): it copies
the base world there read only.

    cd backend && PYTHONPATH=src .venv/bin/python scripts/perf_bench.py /tmp/cfb-bench

Prints JSON: seconds per stage, milliseconds per endpoint (median of 5), and a hash of every
table's rows after each stage (the same code and seed must give the same hashes).
"""

import hashlib
import json
import os
import shutil
import sqlite3
import statistics
import sys
import time
from pathlib import Path
from typing import Any

TEAM = "ohio-state"
SEED = 4242
ENDPOINTS = ["/api/dashboard", "/api/todo", "/api/scouting", "/api/coach", "/api/awards/watch",
             "/api/leaders", "/api/standings", "/api/rankings", f"/api/teams/{TEAM}",
             "/api/depth-chart", "/api/recruiting", "/api/recruiting/board", "/api/calendar",
             "/api/schedule", "/api/scoreboard", "/api/roster/thin", "/api/portal/at-risk"]


def table_hash(path: Path) -> str:
    """Every table's rows, sorted: equal hashes mean equal saves."""
    conn = sqlite3.connect(path)
    digest = hashlib.sha256()
    names = [n for (n,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    for name in names:
        rows = sorted(conn.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr)
        digest.update(name.encode())
        digest.update(repr(rows).encode())
    conn.close()
    return digest.hexdigest()[:16]


def main(folder: Path) -> dict[str, Any]:
    os.environ.setdefault("CFBCOACH_SAVES_DIR", str(folder / "unused-saves"))
    from fastapi.testclient import TestClient

    from cfbcoach.api.app import create_app
    from cfbcoach.api.session import CareerSession, default_base_world

    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    base = folder / "base-2026.sqlite"
    source = sqlite3.connect(f"file:{default_base_world()}?mode=ro", uri=True)
    target = sqlite3.connect(base)
    source.backup(target)
    target.close()
    source.close()

    out: dict[str, Any] = {}
    session = CareerSession(folder / "saves", base)
    slot = folder / "saves" / "slot_1"
    t = time.perf_counter()
    session.new_career(1, mode="classic", team=TEAM, coach="Bench Coach", seed=SEED)
    out["new_career_s"] = round(time.perf_counter() - t, 2)
    out["hash_start"] = table_hash(slot / "working.sqlite")
    session.close_all()
    shutil.copytree(slot, folder / "start")
    session.load(1)
    api = TestClient(create_app(session=session, frontend=None))

    def advance(to: str) -> float:
        t = time.perf_counter()
        response = api.post("/api/career/advance", json={"to": to})
        assert response.status_code == 200, response.text
        return round(time.perf_counter() - t, 3)

    out["continue_s"] = [advance("week") for _ in range(8)]
    endpoints = {}
    for url in ENDPOINTS:
        times = []
        for _ in range(5):
            t = time.perf_counter()
            assert api.get(url).status_code == 200, url
            times.append(time.perf_counter() - t)
        endpoints[url] = round(statistics.median(times) * 1000, 1)
    out["endpoints_ms"] = endpoints
    session.close_all()  # the season from the start, in one go
    shutil.rmtree(slot)
    shutil.copytree(folder / "start", slot)
    session.load(1)
    out["regular_season_s"] = round(advance("regular_season_end"), 2)
    out["hash_regular"] = table_hash(slot / "working.sqlite")
    out["postseason_s"] = round(advance("season_end"), 2)
    out["hash_season_end"] = table_hash(slot / "working.sqlite")
    out["next_season_s"] = round(advance("next_season"), 2)
    out["hash_next_season"] = table_hash(slot / "working.sqlite")
    session.close_all()
    return out


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), indent=1))
