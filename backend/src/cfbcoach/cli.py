# Adapted from footsim backend/src/footsim/cli.py @124b08b
"""Command-line tools: `uv run cfbcoach --help`."""

import argparse

from cfbcoach import __version__
from cfbcoach.api.session import default_base_world
from cfbcoach.core.build_info import build_info
from cfbcoach.core.paths import DEFAULT_SAVES, config_dir, data_dir, saves_dir


def _info(_args: argparse.Namespace) -> int:
    build = build_info()
    saves, world = saves_dir(), default_base_world()
    own = saves.resolve() == DEFAULT_SAVES.resolve()
    print(f"CFB Coach {build['version']} (commit {build['commit']}, package {__version__})")
    print(f"config  {config_dir()}")
    print(f"data    {data_dir()}")
    print(f"saves   {saves}{'  (the default: your own careers)' if own else ''}")
    print(f"world   {world}  ({'built' if world.exists() else 'not built yet'})")
    return 0


def _fetch_ratings(args: argparse.Namespace) -> int:
    from cfbcoach.importers.ea_fetch import fetch  # build-time only: not on the phone

    summary = fetch(iteration=args.iteration, delay=args.delay)
    print(f"saved {summary.players} players ({summary.pages} pages, {summary.downloaded} "
          f"downloaded now) in {summary.folder}")
    return 0


def _fit_overall(args: argparse.Namespace) -> int:
    # build-time only (numpy fits on EA's data): not on the phone
    from cfbcoach.importers.ea_cfb import load_ea
    from cfbcoach.ratings.fit import (
        fit_overall,
        fit_profiles,
        load_fit_settings,
        summary_lines,
        write_fit,
    )
    from cfbcoach.ratings.overall import OverallModel

    data = load_ea(args.iteration)
    settings = load_fit_settings()
    print(f"fitting our overall to EA's: {len(data.players)} players ({data.iteration})")
    fit = fit_overall(data.players, settings, data.iteration)
    profiles = fit_profiles(OverallModel(fit.definition), data.players, data.iteration)
    model_path, profiles_path = write_fit(fit, profiles, settings)
    print("\n".join(summary_lines(fit)))
    print(f"wrote {model_path} and {profiles_path}")
    return 0 if summary_lines(fit)[-1].startswith("PASS") else 1


def _build_world(args: argparse.Namespace) -> int:
    # build-time only (EA's data, numpy): not on the phone
    from cfbcoach.defs.loader import DefinitionError
    from cfbcoach.importers.ea_cfb import EaDataError
    from cfbcoach.world.build import BuildError, build_world

    try:
        result = build_world(iteration=args.iteration, generated=args.generated,
                             seed=args.seed, force=args.force)
    except (BuildError, DefinitionError, EaDataError) as exc:
        print(f"error: {exc}")
        return 1
    print("\n".join(result.lines))
    return 0 if result.passed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cfbcoach")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="the build, where config, data and saves are, and "
                                       "whether the base world is built")
    info.set_defaults(func=_info)

    fetch = sub.add_parser("fetch-ratings", help="download EA SPORTS College Football 27's "
                                                 "player ratings into data/raw (kept local)")
    fetch.add_argument("--iteration", default="1-base",
                       help="EA's roster: 1-base (launch, the default) or cfb-ratings-week-N")
    fetch.add_argument("--delay", type=float, default=1.0,
                       help="seconds between requests (default 1)")
    fetch.set_defaults(func=_fetch_ratings)

    fit = sub.add_parser("fit-overall", help="fit our overall formula to EA's overalls "
                                             "(writes data/config/ratings/overall.yaml and "
                                             "profiles.yaml)")
    fit.add_argument("--iteration", default="1-base", help="the EA roster to fit to")
    fit.set_defaults(func=_fit_overall)

    build = sub.add_parser("build-world", help="build the base world every career starts "
                                               "from (data/worlds/base-2026.sqlite)")
    build.add_argument("--iteration", default="1-base", help="the EA roster to build from")
    build.add_argument("--generated", action="store_true",
                       help="make every player up (no EA data needed)")
    build.add_argument("--force", action="store_true", help="replace an existing world")
    build.add_argument("--seed", type=int, default=2026,
                       help="the seed for everything generated (default 2026)")
    build.set_defaults(func=_build_world)

    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
