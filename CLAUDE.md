# CFB Coach

A local, single-player NCAA Division I football manager sim. Python simulation (FastAPI API,
SQLite saves) with a React/Mantine frontend, plus an iOS app that embeds Python and shows the
pages in a web view. Modelled on the user's soccer sim, footsim.

## Where things are

- **This repo:** `/Users/alexbenton/Developer/Football-Game` (public: `github.com/Cheath05/Football-Game`), branch `main`.
- **The plan:** `docs/PLAN.md`: decisions, the milestones M0–M9 and the **Progress** log. Start from the
  Progress log's last entry.
- **footsim** (`/Users/alexbenton/Developer/Soccer-Game`) is the reference design. It is **read only**:
  never edit, build, test or run anything there, and never touch its saves. Code copied from it is
  adapted, never imported; the file says so in its first line and `docs/PROVENANCE.md` lists it.
- **Backend** (`backend/src/cfbcoach/`): `core/` (paths, deterministic RNG, build info), `defs/`
  (Pydantic models for `data/config/*.yaml`), `persistence/` (schema, saves, migrations), `api/`
  (FastAPI app, routes, career session), `phone/` (the iOS entry point), `cli.py`.
- **Frontend** (`frontend/src/`): `pages/`, `components/` (Layout, PhoneNav), `api/` (client, hooks),
  `lib/device.ts` (phone vs computer). Browser checks in `frontend/e2e/`.
- **iOS** (`ios/`): the Swift host app, XcodeGen `project.yml`, and the scripts that bundle the game
  and its Python packages (`ios/README.md`).
- **Never committed** (this repo is public): `data/raw` (EA's ratings), `data/worlds`, `saves/`,
  `reports/`, `.env`, `ios/Config/Local.xcconfig` (the Apple team id).

## Commands

- `just check` runs ruff, strict mypy, pytest, oxlint and the frontend build. Run it before every commit.
- `just play` serves the game on **:8400** (the user's game). `just test-server` starts a throwaway
  server on **:8465** with a temporary saves folder; `just e2e` drives it and refuses :8400.
- iOS: `just ios-prebuilt` (once), `just ios-sim`, `just ios-phone`.
- Ports used by other projects: footsim 5173/8000/8765, Pixel Legions 5190/8090, 100 Floors 5200/8100.
  This game: 8400 (game), 5400 (Vite), 8465 (e2e), 47681–47730 (the phone's loopback).
- This Mac is an M3 Air with 8 GB RAM and 4 performance cores: run one heavy job (calibration
  batch, xcodebuild, e2e) at a time.

## Rules

- **Milestones:** each one ends with `just check` passing, a commit and push to `main`, a Progress
  entry in `docs/PLAN.md`, an install on the phone, and then a **stop for the user's play-test and
  go-ahead** before the next milestone. Deliberately unfinished work goes in a labelled WIP commit.
- **Determinism:** randomness only through `cfbcoach.core.rng` (streams keyed by content, draws only
  through `random()`); nothing reads the wall clock. Watching a game, an instant result and a replay
  give the same result.
- **Tactics change choices, never ability.** Playbooks and game plans change what is called and the
  risks taken; ratings decide how it goes.
- **Tunable numbers live in YAML** under `data/config/`, not in code.
- **Calibration:** a tuning decision needs at least 200 seeded games; accepting a milestone, 1,000.
  Targets are real FBS per-team-game rates (`docs/PLAN.md`).
- **Never touch the user's saves** (`saves/`). Tests and browser checks use temporary folders.
- **EA data never enters git.** The importer code is committed; what it fetches is not.
- **The update log and the guide:** every user-visible commit adds an entry to `data/changelog.yaml` in the same
  commit, with the version it ships in (its header says how to work that out), and a change that adds or alters
  something a player can do updates the How to play guide (`frontend/src/lib/help.ts`).
