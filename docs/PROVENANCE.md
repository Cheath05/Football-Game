# Provenance

CFB Coach is modelled on the user's soccer sim, footsim (`github.com/Cheath05/Soccer-Game`). Code taken
from it is **copied and adapted, never imported**: the two repos stay independent. Each adapted file
says so in its first line (`Adapted from footsim <path> @<commit>`), and this table lists them.

footsim commit: `124b08b` (branch `phase-1-match-believability`).

## Backend (M0)

| footsim | CFB Coach (`backend/`) | Notes |
|---|---|---|
| backend/.python-version | .python-version | |
| backend/pyproject.toml | pyproject.toml | same runtime pins as footsim's phone build |
| backend/src/footsim/core/paths.py | src/cfbcoach/core/paths.py | `CFBCOACH_*` variables |
| backend/src/footsim/core/rng.py | src/cfbcoach/core/rng.py | only `derive_seed`; streams are `random.Random`, draws only through `random()` |
| backend/src/footsim/core/build_info.py | src/cfbcoach/core/build_info.py | |
| backend/src/footsim/defs/common.py | src/cfbcoach/defs/common.py | |
| backend/src/footsim/defs/loader.py | src/cfbcoach/defs/loader.py | much smaller |
| backend/src/footsim/persistence/schema.py | src/cfbcoach/persistence/schema.py | `game_meta` only so far |
| backend/src/footsim/persistence/database.py | src/cfbcoach/persistence/database.py | |
| backend/src/footsim/persistence/migrations.py | src/cfbcoach/persistence/migrations.py | the framework, no steps yet |
| backend/src/footsim/persistence/saves.py | src/cfbcoach/persistence/saves.py | |
| backend/src/footsim/api/session.py | src/cfbcoach/api/session.py | one career, no accounts |
| backend/src/footsim/api/routes.py | src/cfbcoach/api/routes.py | |
| backend/src/footsim/api/app.py | src/cfbcoach/api/app.py | |
| backend/src/footsim/phone/__init__.py | src/cfbcoach/phone/__init__.py | |
| backend/src/footsim/phone/main.py | src/cfbcoach/phone/main.py | `cfbcoach_key`, works without a world |
| backend/src/footsim/cli.py | src/cfbcoach/cli.py | |
| backend/tests/unit/test_saves.py | tests/unit/test_saves.py | |
| backend/tests/unit/test_build_info.py | tests/unit/test_build_info.py | |
| backend/tests/integration/test_phone.py, backend/tests/unit/test_smoke.py | tests/api/test_api.py | |

## iOS (M0)

| footsim | CFB Coach (`ios/`) | Notes |
|---|---|---|
| ios/Footsim/AppDelegate.swift | CFBCoach/AppDelegate.swift | |
| ios/Footsim/GameServer.swift | CFBCoach/GameServer.swift | ports 47681–47730, `CFBCOACH_*` |
| ios/Footsim/GameViewController.swift | CFBCoach/GameViewController.swift | |
| ios/Footsim/PythonHost.h, PythonHost.m | CFBCoach/PythonHost.h, PythonHost.m | runs `cfbcoach.phone.main` |
| ios/Footsim/Footsim-Bridging-Header.h | CFBCoach/CFBCoach-Bridging-Header.h | |
| ios/Footsim/Info.plist | CFBCoach/Info.plist | display name "CFB Coach" |
| ios/project.yml | project.yml | team id moved to `Config/Local.xcconfig` (git-ignored) |
| ios/requirements-phone.txt | requirements-phone.txt | pins identical, so footsim's wheelhouse can be reused |
| ios/README.md | README.md | |
| ios/scripts/_common.sh, build_wheels.sh, install_site_packages.sh | scripts/ (same names) | |
| ios/scripts/install_into_bundle.sh | scripts/install_into_bundle.sh | |
| ios/scripts/assemble_bundle.sh | scripts/assemble_bundle.sh | works without a world or a version tag |

New in CFB Coach: `scripts/copy_prebuilt.sh` (copies footsim's built wheelhouse and support package after
checking the pins match) and `Config/Local.xcconfig.example`.

## Frontend (M0)

| footsim | CFB Coach (`frontend/`) | Notes |
|---|---|---|
| frontend/vite.config.ts | vite.config.ts | proxy to :8400 *without* footsim's `/api` rewrite; dev and preview on :5400 |
| frontend/postcss.config.cjs | postcss.config.cjs | |
| frontend/index.html | index.html | |
| frontend/src/vite-env.d.ts | src/vite-env.d.ts | |
| frontend/src/main.tsx, App.tsx, router.tsx | src/main.tsx, App.tsx, router.tsx | |
| frontend/src/theme.ts, app.css | src/theme.ts, app.css | amber accent, `--cc-*` variables |
| frontend/src/lib/device.ts | src/lib/device.ts | verbatim |
| frontend/src/components/VersionTag.tsx | src/lib/format.ts, src/components/VersionTag.tsx | |
| frontend/src/api/client.ts, hooks.ts | src/api/client.ts, hooks.ts | no accounts |
| frontend/src/components/Layout.tsx, PhoneNav.tsx | src/components/Layout.tsx, PhoneNav.tsx | football icons |
| frontend/src/pages/StartPage.tsx | src/pages/StartPage.tsx | |
| frontend/e2e/target.mjs, smoke.mjs, phone.mjs | e2e/ (same names) | refuse :8400 |

Also taken from footsim, as JSON with no header: `package.json` (adapted), `package-lock.json` (footsim's lock,
then zustand and react-table dropped), `.oxlintrc.json`, `tsconfig*.json`, `public/manifest.webmanifest`.
New: `src/nav.ts`, `src/api/types.ts`, `src/lib/career.ts`, `src/pages/ComingSoonPage.tsx`, `public/favicon.svg`.

## M1

No new code was copied from footsim. The walk-on generator copies a real player's ratings at the same
position near the wanted overall and then shifts them. That idea is footsim's (`world/college/roster.py`,
`Templates`); the code is new, and the docstring says where the idea came from.

## The update log and the How to play guide (v1.0)

| footsim | CFB Coach | Notes |
|---|---|---|
| backend/src/footsim/api/changelog.py | backend/src/cfbcoach/api/changelog.py | also sends the commit, its date, the branch and `dirty`, for the build details |
| backend/tests/unit/test_changelog.py | backend/tests/unit/test_changelog.py | no accounts; the history starts at 0.2 |
| data/changelog.yaml | data/changelog.yaml | the header only; the entries are CFB Coach's own |
| frontend/src/components/WhatsNew.tsx | frontend/src/components/WhatsNew.tsx | tabs What's new and How to play; the build details and "Copy for a bug report" moved in from the version tag |
| frontend/src/components/VersionTag.tsx | frontend/src/components/VersionTag.tsx | (already adapted in M0) now opens the window, loaded on first click |
| frontend/src/lib/help.ts | frontend/src/lib/help.ts | the shape and the search; the guide is CFB Coach's own |

New: `frontend/e2e/whatsnew.mjs`.

## Finding things: team search, ranks before names, conference pickers

| footsim | CFB Coach | Notes |
|---|---|---|
| frontend/src/components/ClubSearch.tsx | frontend/src/components/TeamSearch.tsx | a button that opens a search (a sheet on the phone) instead of an inline Select; matching on the device with aliases |
| frontend/src/components/RankTag.tsx | frontend/src/components/RankTag.tsx | the AP top 25 from `GET /api/ranks` (footsim: the RPI top 25 of each division) |
| frontend/src/components/NationPicker.tsx | frontend/src/components/ConferencePicker.tsx | All, the user's conference and the Power Four as buttons; "All conferences" searches by name or abbreviation; no continents |

The rank lookup (`GET /api/ranks`, last season's final poll before this season's first) follows
footsim's `GET /api/college/top25`; the code is new.

## Player information: seasons, rating change, Previous and Next, the draft watch

| footsim | CFB Coach | Notes |
|---|---|---|
| backend/src/footsim/world/overall_history.py | backend/src/cfbcoach/career/season_start.py | overalls are a stored column here; taken at the rollover before the offseason's growth (footsim: after its intake) |
| backend/src/footsim/world/college/stay.py | backend/src/cfbcoach/career/stay.py | the draft's own declaration rule (history/draft.py) instead of MLS's SuperDraft; playing time from the depth chart and stat lines; asking only before the class is set; a table (`stay_pitch`) instead of the career meta |
| frontend/src/lib/playerList.ts | frontend/src/lib/playerList.ts | the list keeps names and where it came from, for the arrows' labels |

The player page's Seasons table (footsim 1.2) and Previous and Next (footsim 1.22) follow footsim's
pages; the code is new. New: `frontend/e2e/player.mjs`.

## The calendar and the start page

| footsim | CFB Coach | Notes |
|---|---|---|
| frontend/src/pages/CalendarPage.tsx | frontend/src/pages/CalendarPage.tsx | Sunday-first weeks, key-date stripes for the football season, a day sheet (Sim to / Start next season), a compact phone month |
| frontend/src/pages/StartPage.tsx (`StartingCareer`) | frontend/src/components/StartProgress.tsx | the stages come from `GET /api/career/starting` (footsim's `/saves/starting`) |

The idea, not the code:
- The start page's school dropdown (`TeamPicker`'s `select` variant) follows footsim's `PickSelect`.
- The session's start stage (`CareerSession.starting`) follows footsim's `StartProgress`.

New: `frontend/e2e/calendar.mjs`.

## Management extras: saved game plans, recruiting chances, alumni, recent moves

| footsim | CFB Coach | Notes |
|---|---|---|
| backend/src/footsim/world/tactic_presets.py | backend/src/cfbcoach/career/plans.py | playbooks and sliders instead of a formation and roles; the depth chart (optional) instead of the lineup; a table (`saved_plan`) instead of the career meta |
| backend/src/footsim/world/college/coach.py (the recruit fit) | backend/src/cfbcoach/recruiting/chances.py | the game's own interest model (prestige against the recruit's expectation, distance, the standing in his race); thresholds in `recruiting.yaml` |
| backend/src/footsim/api/hall_of_fame.py | backend/src/cfbcoach/history/alumni.py | stat lines, awards, All-America and the NFL Draft; favourites in a table (`alumni_favourite`) |
| backend/src/footsim/api/routes.py (a club's transfers) | backend/src/cfbcoach/career/moves.py | the portal, signed classes, draft declarations and coaching changes |
| frontend/src/components/SavedTactics.tsx | frontend/src/components/SavedPlans.tsx | two-step delete, "Save the depth chart too" |
| frontend/src/pages/RecruitingPage.tsx (its fit labels) | frontend/src/components/ChanceBadge.tsx, frontend/src/lib/chances.ts | four labels instead of three |
| frontend/src/pages/ClubPage.tsx (its transfers list) | frontend/src/components/RecentMoves.tsx | |
| frontend/src/pages/HallOfFamePage.tsx | frontend/src/pages/AlumniPage.tsx | favourites and greats as cards, sorting |

The idea, not the code: the Home page's news in sections (footsim 1.133) follows footsim's dashboard.
New: `frontend/e2e/manage.mjs`.
