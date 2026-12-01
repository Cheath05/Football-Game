# Adapted from footsim backend/src/footsim/cli.py @124b08b
"""Command-line tools: `uv run cfbcoach --help`. M1 adds fetch-ratings and build-world."""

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cfbcoach")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="the build, where config, data and saves are, and "
                                       "whether the base world is built")
    info.set_defaults(func=_info)

    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
