# Task runner: `just --list`
# bash with pipefail, so a failing step in a pipe (xcodebuild | grep) stops the recipe.
set shell := ["bash", "-euo", "pipefail", "-c"]

backend := "backend"
frontend := "frontend"

# Install backend and frontend dependencies
setup:
    cd {{backend}} && uv sync --group dev
    cd {{frontend}} && npm install

# Run the backend test suite
test:
    cd {{backend}} && uv run pytest

# Lint and type-check the backend
lint:
    cd {{backend}} && uv run ruff check src tests
    cd {{backend}} && uv run mypy

# Everything that must pass before a commit
check: lint test
    cd {{frontend}} && npm run lint && npm run build

# Download EA SPORTS College Football 27's ratings into data/raw (local only, never committed)
fetch-ratings iteration="1-base":
    cd {{backend}} && uv run cfbcoach fetch-ratings --iteration {{iteration}}

# Fit our overall formula to EA's overalls (writes data/config/ratings/)
fit-overall:
    cd {{backend}} && uv run cfbcoach fit-overall

# Build the base world every career starts from: data/worlds/base-2026.sqlite (pass --force to rebuild)
build-world *args:
    cd {{backend}} && uv run cfbcoach build-world {{args}}

# Build the interface and play: http://127.0.0.1:8400
play:
    cd {{frontend}} && npm run build
    @echo "CFB Coach is running at http://127.0.0.1:8400  (Ctrl+C to stop)"
    cd {{backend}} && uv run uvicorn cfbcoach.api.app:app --host 127.0.0.1 --port 8400

# API server with auto-reload on http://127.0.0.1:8400
api:
    cd {{backend}} && uv run uvicorn cfbcoach.api.app:app --host 127.0.0.1 --port 8400 --reload

# Frontend dev server on http://127.0.0.1:5400 (proxies /api to :8400)
web:
    cd {{frontend}} && npm run dev

# A throwaway server for browser checks: port 8465, saves in a temporary folder
test-server:
    cd {{backend}} && CFBCOACH_TEST_HOOKS=1 CFBCOACH_SAVES_DIR="$(mktemp -d /private/tmp/cfbcoach-saves.XXXX)" uv run uvicorn cfbcoach.api.app:app --host 127.0.0.1 --port 8465

# Browser checks against a throwaway server (start one with `just test-server`); they refuse :8400.
# The exhibition and career checks answer the game's API from e2e/fixtures; give them --real
# (`node e2e/career.mjs URL --real`) to have the server play. postseason.mjs always plays a real season
# (it needs an empty server, so it runs after the stand-in checks); management.mjs then changes that
# career's playbook, depth chart, practice and staff; recruiting.mjs and money.mjs work its recruiting
# board, finances and transfer portal; coach.mjs gets a coach career fired and hired (the test
# server runs with CFBCOACH_TEST_HOOKS=1 for its POST /api/coach/test); awards.mjs sims a season and
# the rollover and checks the awards, the NFL Draft, records and the Hall of Fame; player.mjs starts a
# career in slot 3 at the strongest program and checks seasons, rating changes, Previous/Next and the
# draft watch; whatsnew.mjs opens the version tag's window (what's new and how to play) on a computer
# and a phone; findthings.mjs starts a career in a free slot (else slot 3) and checks the team search,
# ranks before names and Back returning to a filtered view; sweep.mjs visits every page of a career
# at each point of a season (and a coach career's) on a phone, with a computer spot-check.
# nflcareer.mjs coaches an NFL club: a watched game, fired, and hired by a college (it needs the hooks).
# nflgm.mjs runs an NFL club's front office for a year: contracts, trades, free agency and the draft room.
e2e url="http://127.0.0.1:8465":
    cd {{frontend}} && node e2e/smoke.mjs {{url}} && node e2e/phone.mjs {{url}} && node e2e/exhibition.mjs {{url}} && node e2e/career.mjs {{url}} && node e2e/live.mjs {{url}} && node e2e/postseason.mjs {{url}} --real && node e2e/management.mjs {{url}} --real && node e2e/recruiting.mjs {{url}} --real && node e2e/money.mjs {{url}} --real && node e2e/coach.mjs {{url}} --real && node e2e/awards.mjs {{url}} --real && node e2e/player.mjs {{url}} --real && node e2e/whatsnew.mjs {{url}} && node e2e/findthings.mjs {{url}} --real && node e2e/weekly.mjs {{url}} --real && node e2e/rostertools.mjs {{url}} --real && node e2e/sweep.mjs {{url}} --real && node e2e/nflworld.mjs {{url}} && node e2e/nflseason.mjs {{url}} && node e2e/nflwatch.mjs {{url}} --bowl && node e2e/nflfront.mjs {{url}} && node e2e/nflcareer.mjs {{url}} && node e2e/nflgm.mjs {{url}}

# iOS app (see ios/README.md).
# Python packages for the phone, copied from footsim's build (same pins, no Rust needed)
ios-prebuilt footsim="../Soccer-Game":
    ios/scripts/copy_prebuilt.sh {{footsim}}
    ios/scripts/install_site_packages.sh device ios/build/site-packages-device
    ios/scripts/install_site_packages.sh simulator ios/build/site-packages-simulator

# ...or build them from source (needs rustup; about 5 minutes)
ios-wheels:
    ios/scripts/build_wheels.sh
    ios/scripts/install_site_packages.sh device ios/build/site-packages-device
    ios/scripts/install_site_packages.sh simulator ios/build/site-packages-simulator

# Assemble the game for the app (ios/build/app) and generate the Xcode project
ios-bundle profile="personal":
    ios/scripts/assemble_bundle.sh {{profile}}
    cd ios && xcodegen generate

# Build and run in the simulator
ios-sim device="iPhone 17 Pro Max": ios-bundle
    cd ios && xcodebuild -project CFBCoach.xcodeproj -scheme CFBCoach -destination 'platform=iOS Simulator,name={{device}}' -derivedDataPath build/dd build | grep -E "error:|\*\* BUILD"
    xcrun simctl boot "{{device}}" || true
    xcrun simctl install "{{device}}" ios/build/dd/Build/Products/Debug-iphonesimulator/CFBCoach.app
    xcrun simctl launch --terminate-running-process "{{device}}" com.alexbenton.cfbcoach.personal

# Build, sign and install on the connected iPhone (unlocked, Developer Mode on)
ios-phone: ios-bundle
    cd ios && xcodebuild -project CFBCoach.xcodeproj -scheme CFBCoach -destination 'generic/platform=iOS' -derivedDataPath build/dd -allowProvisioningUpdates build | grep -E "error:|\*\* BUILD"
    xcrun devicectl device install app --device "$(xcrun devicectl list devices | awk '/iPhone/ && /physical/ {for (i=1;i<=NF;i++) if ($i ~ /^[0-9A-F]{8}-[0-9A-F]{16}$/) print $i}' | head -1)" ios/build/dd/Build/Products/Debug-iphoneos/CFBCoach.app
