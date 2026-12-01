#!/usr/bin/env bash
# Reuse footsim's already-built Python packages (wheelhouse and the BeeWare support package),
# so no Rust toolchain is needed here. Reads from footsim, writes only into this ios/ folder.
# The two requirements files must pin the same versions.
#
#   copy_prebuilt.sh <footsim-repo-dir>
#
# Re-runnable (rsync).
set -euo pipefail

IOS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ $# -ne 1 ]]; then
    echo "usage: $(basename "$0") <footsim-repo-dir>" >&2
    exit 2
fi
FOOTSIM="$(cd "$1" && pwd)"
THEIRS="$FOOTSIM/ios"

for needed in "$THEIRS/requirements-phone.txt" "$THEIRS/wheelhouse" "$THEIRS/support/Python.xcframework"; do
    if [[ ! -e "$needed" ]]; then
        echo "footsim has no $needed: run its ios/scripts/build_wheels.sh first, or use ios/scripts/build_wheels.sh here" >&2
        exit 1
    fi
done

pins() { grep -vE '^[[:space:]]*(#|$)' "$1"; }
if ! diff <(pins "$THEIRS/requirements-phone.txt") <(pins "$IOS_DIR/requirements-phone.txt") >/dev/null; then
    echo "The pins in $IOS_DIR/requirements-phone.txt differ from footsim's, so its wheelhouse can't be reused:" >&2
    diff <(pins "$THEIRS/requirements-phone.txt") <(pins "$IOS_DIR/requirements-phone.txt") >&2 || true
    echo "Use ios/scripts/build_wheels.sh to build a wheelhouse for these pins." >&2
    exit 1
fi

mkdir -p "$IOS_DIR/wheelhouse" "$IOS_DIR/support"
rsync -a "$THEIRS/wheelhouse/" "$IOS_DIR/wheelhouse/"
rsync -a "$THEIRS/support/" "$IOS_DIR/support/"
echo "Copied footsim's wheelhouse ($(ls "$IOS_DIR/wheelhouse" | wc -l | tr -d ' ') files) and support package into $IOS_DIR"
