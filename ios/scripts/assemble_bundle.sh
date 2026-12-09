#!/bin/bash
# Adapted from footsim ios/scripts/assemble_bundle.sh @124b08b
# Assemble the game as the app carries it, in ios/build/app, laid out as in the repository so
# the game's own paths hold (the `app` folder is the repo root):
#   backend/src/cfbcoach  the game (without the calibration tools, the CLI and the importers
#                         that only build worlds), with bytecode
#   data/config, data/changelog.yaml (the update log under the version tag)
#   data/worlds/base-2026.sqlite  one file, checkpointed, no WAL (only if the world is built)
#   frontend/dist         the pages, built now
#   build.json            the version and commit (there's no git on a phone)
# Usage: ios/scripts/assemble_bundle.sh [personal]
set -euo pipefail

PROFILE="${1:-personal}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/ios/build/app"
WORLD="base-2026.sqlite"
if [ "$PROFILE" != "personal" ]; then
    echo "only the personal profile exists so far" >&2
    exit 1
fi

rm -rf "$OUT"
mkdir -p "$OUT/backend/src" "$OUT/data/worlds" "$OUT/frontend"

# importers/ stays in: the game uses its EA player type and state codes (only the CLI fetches).
rsync -a --exclude '__pycache__' --exclude 'calibration/' --exclude 'cli.py' \
    "$ROOT/backend/src/cfbcoach" "$OUT/backend/src/"

rsync -a "$ROOT/data/config" "$OUT/data/"
cp "$ROOT/data/changelog.yaml" "$OUT/data/"

if [ -f "$ROOT/data/worlds/$WORLD" ]; then
    # One self-contained file: VACUUM INTO checkpoints and leaves no -wal or -shm behind.
    /usr/bin/python3 - "$ROOT/data/worlds/$WORLD" "$OUT/data/worlds/$WORLD" <<'PY'
import sqlite3, sys
source = sqlite3.connect(sys.argv[1])
source.execute("VACUUM INTO ?", (sys.argv[2],))
source.close()
copy = sqlite3.connect(sys.argv[2])
copy.execute("PRAGMA journal_mode=DELETE")
copy.close()
PY
else
    echo "no world built yet: the app will say so"
fi

(cd "$ROOT/frontend" && npm run build >/dev/null)
rsync -a "$ROOT/frontend/dist" "$OUT/frontend/"

cd "$ROOT"
# Version as core/build_info.py has it: major.minor from the latest v* tag, else 0.<commit count>.
if DESCRIBED="$(git describe --tags --match 'v[0-9]*' --long 2>/dev/null)"; then
    MAJOR="$(echo "$DESCRIBED" | sed -E 's/^v([0-9]+).*/\1/')"
    MINOR="$(echo "$DESCRIBED" | sed -E 's/^v[0-9.]+-([0-9]+)-g.*/\1/')"
    VERSION="$MAJOR.$MINOR"
else
    VERSION="0.$(git rev-list --count HEAD)"
fi
cat > "$OUT/build.json" <<JSON
{"CFBCOACH_VERSION": "$VERSION", "CFBCOACH_COMMIT": "$(git rev-parse --short HEAD)",
 "CFBCOACH_COMMIT_DATE": "$(git log -1 --format=%cI)", "CFBCOACH_BRANCH": "$(git rev-parse --abbrev-ref HEAD)",
 "CFBCOACH_BUILD_PROFILE": "$PROFILE"}
JSON

# Bytecode beside the sources: the bundle is read-only, and importing is twice as fast with it.
# The venv's own python, not `uv run`: uv run from another checkout re-points the editable install.
PY="$ROOT/backend/.venv/bin/python"
"$PY" -m compileall -q --invalidation-mode unchecked-hash "$OUT/backend/src/cfbcoach" >/dev/null

# The phone imports the game at start: fail here, not there, if the bundle left a module out.
"$PY" - "$OUT/backend/src" <<'CHECK'
import importlib, pkgutil, sys
sys.path.insert(0, sys.argv[1])
import cfbcoach
assert cfbcoach.__file__.startswith(sys.argv[1]), f"imported {cfbcoach.__file__}, not the bundle"
for info in pkgutil.walk_packages(cfbcoach.__path__, "cfbcoach."):
    importlib.import_module(info.name)
print("bundle imports: ok")
CHECK

du -sh "$OUT" | sed 's/^/assembled: /'
