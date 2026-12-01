<!-- Adapted from footsim ios/README.md @124b08b -->
# iOS app

CFB Coach on the iPhone and iPad: a small Swift host app embeds CPython (BeeWare's
Python-Apple-support), runs the game's FastAPI server on `127.0.0.1`, and shows the pages
in a `WKWebView`. Nothing leaves the device.

## What's here

| Path | Committed | What it is |
|---|---|---|
| `project.yml` | yes | XcodeGen spec for the app (`CFBCoach`, bundle id `com.alexbenton.cfbcoach.personal`) |
| `CFBCoach/` | yes | The host app: Swift UI shell, the Objective-C Python host, Info.plist, assets |
| `Config/Local.xcconfig.example` | yes | Template for your signing settings |
| `Config/Local.xcconfig` | no | Your Apple team id (`DEVELOPMENT_TEAM`); copy the example and fill it in |
| `requirements-phone.txt` | yes | The phone's runtime dependencies, every one pinned |
| `scripts/copy_prebuilt.sh` | yes | Copies footsim's built wheelhouse and support package (same pins, no Rust needed) |
| `scripts/build_wheels.sh` | yes | Alternative: builds the wheelhouse from source (needs rustup, about 5 minutes) |
| `scripts/install_site_packages.sh` | yes | Installs the wheelhouse into a flat site-packages folder for one platform |
| `scripts/assemble_bundle.sh` | yes | Assembles the game (code, config, world, built pages) into `build/app` |
| `scripts/install_into_bundle.sh` | yes | Xcode build phase: copies `build/app` and the packages into the app |
| `scripts/_common.sh` | yes | Settings the scripts share (Python version, iOS minimum, platform tags) |
| `wheelhouse/`, `support/` | no | The wheels, and BeeWare's `Python.xcframework` |
| `build/`, `CFBCoach.xcodeproj/` | no | Assembled game, installed packages, derived data, generated project |

## Building

From the repository root, with Xcode, `uv`, `xcodegen` and Node installed:

```sh
just ios-prebuilt      # copy footsim's wheelhouse (../Soccer-Game) and install it per platform
just ios-bundle        # assemble the game + build the pages + generate the Xcode project
just ios-sim           # build and run in the simulator
just ios-phone         # build, sign and install on the connected iPhone
```

`just ios-wheels` builds the Python packages from source instead of copying footsim's
(needs `brew install rustup`). `requirements-phone.txt` has the same pins as footsim's, which
is what lets the wheelhouse be shared; `copy_prebuilt.sh` refuses to copy if they differ.

`install_site_packages.sh` deletes its destination and installs from the wheelhouse only
(`--no-index`), then checks every compiled module is built for the platform asked for.

If no world has been built (`data/worlds/base-2026.sqlite`), `assemble_bundle.sh` says so and
carries on; the app then tells you the world is missing.

## Signing

The Apple team id is not in git. Copy `Config/Local.xcconfig.example` to
`Config/Local.xcconfig` and set `DEVELOPMENT_TEAM`; `project.yml` points both configurations
at it. Signing is automatic; the phone must be unlocked with Developer Mode on.

## Where things live

- Saves: the app's `Application Support/saves` folder (set through `CFBCOACH_SAVES_DIR`).
  Deleting the app deletes them.
- The server: `127.0.0.1`, first free port from 47681 (up to 47730). A fixed port keeps the
  pages' localStorage between launches. Each launch has a secret, handed to the web view as the
  `cfbcoach_key` cookie.
- The bundle mirrors the repo layout: `app/backend/src/cfbcoach`, `app/data`,
  `app/frontend/dist`, `app/build.json`.

## Personal build only

The world holds EA's ratings, so this build is for your own devices. It is never uploaded
or shared (no TestFlight, no App Store, nothing outside your own phone and iPad).

## Notes

- The compiled modules are plain `.so` files in the wheelhouse; `install_python` in the
  support package turns them into signed frameworks in the build phase.
- Left out on purpose: scipy (no iOS wheel), alembic, uvicorn's `standard` extras.
- The x86_64 simulator isn't built (Apple silicon only).
