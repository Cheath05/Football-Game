# Performance

Where a career's time goes, and what was done about it. The budgets are in `docs/PLAN.md`: a game
in 5 ms or less, a Saturday in 0.4 s or less on the Mac, a season in 15 s or less.

## How to measure

```sh
cd backend
PYTHONPATH=src .venv/bin/python scripts/perf_bench.py /tmp/cfb-bench
```

`scripts/perf_bench.py` copies the base world (read only) into the folder given and starts a
classic career at Ohio State (seed 4242). It then times:

- 8 Continues through the API, each with its undo backup and autosave;
- the Home page's and other pages' reads, as the median of 5;
- from the start again: the regular season in one go, the postseason, and Next season.

After each stage it prints a hash of every table's rows. The same code and seed must give the same
hashes, so a speed-up that changes a result shows up there.

The numbers below come from this Mac (M3 Air, 8 GB) with nothing else heavy running. The before
and after runs were back to back on the same snapshot of the engine and config (the commit
before this work, with and without the changes). Timings vary by about 5% from run to run. The
phone is slower: it runs SQLAlchemy and PyYAML without their C extensions.

## Results (21 Dec 2026)

| Stage | Before | After | Hashes |
|---|---:|---:|---|
| New career | 2.58 s | 2.26 s | same |
| A Continue with a game week (mean of 6) | 1.19 s | 1.11 s | same |
| Regular season in one go | 13.9 s | 13.1 s | same |
| Postseason (Sim to the season's end) | 7.9 s | 6.2 s | same |
| Next season (offseason and rollover) | 5.6 s | 5.3 s | same |
| `/api/awards/watch` (a Home card) | 320 ms | 190 ms | – |
| `/api/leaders` | 102 ms | 94 ms | – |

The working career, the autosave and the start of the next season all hashed the same before and
after.

Other pages' reads after 6 weeks were unchanged:

| Read | Time |
|---|---:|
| dashboard | 32 ms |
| todo | 65 ms |
| coach, with the hot seat and the AD's goals | 24 ms |
| recruiting and its board | 58 ms each |
| team page | 57 ms |
| roster/thin | 64 ms |
| standings | 19 ms |
| calendar | 19 ms |
| everything else | 1–15 ms |

The AD's goals cost about 10 ms of the coach read and the dashboard (two `power_ratings` calls),
so they aren't slow.

## Where a Continue's time goes

This is wall-clock time for 8 Continues from a new career (8.1 s in all), with no profiler
running:

| Part | Time | Notes |
|---|---:|---|
| The engine's games | 2.8 s | 451 games, about 6 ms each |
| Recruiting's weekly step | 1.4 s | the boards, AI programs' targets, offers and visits; spread thin, no single hot spot |
| Loading the teams for the engine | 1.1 s | mostly the first time each FCS lineup is generated in a process (each is cached after that) and the configs' first load |
| Storing results | 0.85 s | of which single-game records take 0.58 s (0.94 s before) |
| Autosaves (9) | 0.57 s | copy, integrity check, checksum: about 60 ms each for a 14 MB career, 23 MB by the season's end |
| Morale | 0.43 s | |
| Polls | 0.18 s | |
| Undo backups (8) | 0.12 s | |

SQL itself is cheap: every statement in 3 Continues took 0.28 s together. The indexes cover the
hot queries, and no index or schema change was needed. The cost is Python work around the rows.

## What changed

Each change gives the same results by construction, and the hashes above and the determinism
and golden tests confirm it.

- **Single-game records** (`history/records.py`): each game's changed record lists are written with
  one delete and one insert, not a delete and an insert per list. A game looks up only its own
  teams, not every FBS team. The user's team is read only when a record falls.
- **`shift_to`** (`world/generate.py`): the inner loop is inlined, with the same arithmetic in the
  same order. It runs for every generated player (new careers, FCS lineups, the rollover's
  progression and balance, practice).
- **`pick_weighted`** (`core/rng.py`): the weights are checked in one pass in the usual case. A
  finite total means no weight is infinite or NaN, so only negatives are left to look for. The
  slow check, with the same error, runs only otherwise.
- **The Heisman watch** (`history/awards.py`): the watch works out only the Heisman scores of
  players who have played. It used to make every player's position score and story too, about
  24,000 random streams per read. A test checks that it equals the full scoring's top ten.
- **Season lines** (`history/stats.py`): `isinstance` gets a tuple made once. `int | float`
  builds a new union on every call.
- **Autosaves in a long sim** (`api/career.py`): an advance autosaves after the first game day of
  each calendar week. If a later game day in that week was played, it autosaves once more at the
  end. The postseason has a game day on most days of some weeks, so "Sim to the season's end"
  went from 23 autosaves to a handful. A one-week Continue still autosaves once. The undo backup
  before every advance is unchanged. The final autosave is the same as before in every stage
  measured, and the working career is never affected.

## Checked and left alone

- **SQLite settings:**
  - WAL with `synchronous = NORMAL` is right for the working copy.
  - Saves use the online backup API in one step, into a rollback-journal file with no free pages
    to copy.
  - A bigger page cache and memory-mapped I/O made no measurable difference.
- **Garbage collection:** about 4% of a Continue. Not worth tuning.
- **Integrity checks:** the full `integrity_check` on every autosave is about two thirds of an
  autosave's cost. `quick_check` would be faster but checks less, so that trade is the owner's
  call.
- **Possible next steps:**
  - Caching the season's summed stat lines. The leaders page and the watch each re-sum every game
    line, about 60 ms. The cache would need a safe way to notice changes; an undo makes row
    counts unreliable.
  - Batching single-game records per day instead of per game.
  - Shipping libyaml and SQLAlchemy's C extensions in the phone build.
