# CFB Coach

A single-player NCAA Division I football manager sim: run a college program, recruit, set your
playbooks, call plays when you want to, and chase the College Football Playoff. It runs on your
Mac in a browser and on your iPhone as an app, like the user's soccer sim (footsim), which it is
modelled on.

The plan, milestone by milestone, is in [docs/PLAN.md](docs/PLAN.md).

## What's in it so far

**M0, the shell:** the game's server and pages, three save slots, the start page with the
roadmap, and the iPhone app (a Swift app that runs the game's Python inside it).

Coming next: the world with every FBS team and real ratings (M1), the play-by-play engine (M2),
seasons and careers (M3), watching games (M4), the playoff (M5), and then strategy, recruiting, the
portal and money, and the coaching career.

## Requirements

- macOS with [uv](https://docs.astral.sh/uv/), Node.js and [just](https://github.com/casey/just)
  (`brew install uv node just`). Python 3.13 (uv installs it).
- For the iPhone app: Xcode with the iOS SDK and [XcodeGen](https://github.com/yonaskolb/XcodeGen)
  (`brew install xcodegen`).

## Play

```sh
just setup     # once: backend and frontend dependencies
just play      # builds the pages and serves the game at http://127.0.0.1:8400
```

## Development

```sh
just check         # lint, type-check, tests and a frontend build: run before every commit
just api           # backend only, with auto-reload, on :8400
just web           # frontend dev server on :5400 (proxies /api to :8400)
just test-server   # a throwaway server on :8465 with saves in a temporary folder
just e2e           # browser checks against the throwaway server (they refuse :8400)
```

Game rules and content live in YAML under `data/config/`, validated when they load.

Saves are SQLite files in `saves/slot_N/` (one database per career, with an autosave and backups).

## On the iPhone

See [ios/README.md](ios/README.md). In short:

```sh
just ios-prebuilt   # once: the Python packages for iOS (copied from footsim's build)
just ios-sim        # build and run in the simulator
just ios-phone      # build, sign and install on the connected iPhone
```

The app runs the game's server on the phone itself; nothing is sent anywhere. Your careers
live in the app's own storage and survive app updates.

## Data

The player ratings come from EA SPORTS College Football 27: all 138 FBS rosters, about 11,700
players with 53 ratings each, read from EA's public ratings site. They are EA's, so they stay on
your own machine: `data/raw/` and the built worlds are git-ignored and never committed, and this
personal build is only for your own devices.

```sh
just fetch-ratings   # once: download the launch ratings into data/raw (about 2 minutes)
just fit-overall     # fit the game's overall formula to EA's (writes data/config/ratings/)
just build-world     # build data/worlds/base-2026.sqlite, the world every career starts from
```

`just build-world --generated` builds a complete world with made-up players instead, without
any EA data. The tests use it.

Teams, conferences (the 2026 alignment) and the FCS schools are in `data/config/world/`.
