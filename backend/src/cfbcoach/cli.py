# Adapted from footsim backend/src/footsim/cli.py @124b08b
"""Command-line tools: `uv run cfbcoach --help`."""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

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
    if args.game == "madden":
        from cfbcoach.importers import madden_fetch  # build-time only: not on the phone

        got = madden_fetch.fetch(iteration=args.iteration or madden_fetch.LATEST,
                                 delay=args.delay)
        print(f"saved {got.unique} players ({got.teams} teams, {got.rostered} on rosters, "
              f"{got.paged} read page by page; {got.downloaded} requests) in {got.folder}")
        return 0
    from cfbcoach.importers.ea_fetch import fetch  # build-time only: not on the phone

    summary = fetch(iteration=args.iteration or "1-base", delay=args.delay)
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
    from cfbcoach.ratings.overall import OverallModel, Rated

    league = args.league
    players: Sequence[Rated]
    if league == "nfl":
        from cfbcoach.importers.madden import load_madden
        from cfbcoach.importers.madden_fetch import LATEST

        madden = load_madden(args.iteration or LATEST)
        players, iteration = madden.players, madden.iteration
    else:
        data = load_ea(args.iteration or "1-base")
        players, iteration = data.players, data.iteration
    settings = load_fit_settings(league=league)
    print(f"fitting our {league.upper()} overall to EA's: {len(players)} players ({iteration})")
    fit = fit_overall(players, settings, iteration)
    profiles = fit_profiles(OverallModel(fit.definition), players, iteration)
    model_path, profiles_path = write_fit(fit, profiles, settings, league=league)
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
                             seed=args.seed, force=args.force, nfl=not args.no_nfl,
                             nfl_iteration=args.nfl_iteration)
    except (BuildError, DefinitionError, EaDataError) as exc:
        print(f"error: {exc}")
        return 1
    print("\n".join(result.lines))
    return 0 if result.passed else 1


def _world(args: argparse.Namespace) -> Path | None:
    """The world a command plays in: --world, else the base world. None (with a message) when
    it isn't there."""
    path = Path(args.world) if args.world else default_base_world()
    if not path.exists():
        print(f"error: no world at {path}: run cfbcoach build-world (or pass --world)")
        return None
    return path


def _play_game(args: argparse.Namespace) -> int:
    import json

    from cfbcoach.api.session import open_read_only
    from cfbcoach.engine import play_exhibition
    from cfbcoach.engine.report import boxscore_lines

    path = _world(args)
    if path is None:
        return 1
    engine = open_read_only(path)
    try:
        with engine.connect() as conn:
            report = play_exhibition(conn, args.home, args.away, seed=args.seed,
                                     neutral=args.neutral)
    except ValueError as exc:
        print(f"error: {exc}")
        return 1
    finally:
        engine.dispose()
    print(json.dumps(report.to_json(), indent=1) if args.json
          else "\n".join(boxscore_lines(report)))
    return 0


# What --find looks for: a play's kind and tags.
FINDS: dict[str, Callable[[Any], bool]] = {
    "run": lambda p: p.kind == "run" and "penalty" not in p.tags,
    "pass": lambda p: p.kind == "pass" and "turnover" not in p.tags and "incomplete" not in p.text,
    "incomplete": lambda p: p.kind == "pass" and "incomplete" in p.text,
    "sack": lambda p: p.kind == "sack",
    "scramble": lambda p: p.kind == "scramble",
    "interception": lambda p: p.kind == "pass" and "intercepted" in p.text,
    "punt-return": lambda p: p.kind == "punt" and "returned by" in p.text,
    "punt": lambda p: p.kind == "punt",
    "kickoff": lambda p: p.kind == "kickoff" and "returned by" in p.text,
    "fg": lambda p: p.kind == "fg",
    "td": lambda p: "td" in p.tags and p.kind in ("run", "pass") and p.yards >= 30,
    "penalty": lambda p: p.kind == "penalty",
    "two-point": lambda p: p.kind == "two_point",
}


def _render_play(args: argparse.Namespace) -> int:
    from cfbcoach.api.session import open_read_only
    from cfbcoach.core.paths import data_dir
    from cfbcoach.engine import Game, exhibition_setup
    from cfbcoach.engine.choreo import choreograph, next_ball_x
    from cfbcoach.engine.choreo.render import page

    path = _world(args)
    if path is None:
        return 1
    engine = open_read_only(path)
    try:
        with engine.connect() as conn:
            setup = exhibition_setup(conn, args.home, args.away, seed=args.seed,
                                     neutral=args.neutral)
    except ValueError as exc:
        print(f"error: {exc}")
        return 1
    finally:
        engine.dispose()
    game = Game(setup)
    game.tracing = True
    wanted = FINDS.get(args.find) if args.find else None
    if args.find and wanted is None:
        print(f"error: --find is one of {', '.join(FINDS)}")
        return 1
    ball_x = None
    while not game.done:
        side = game.state.offense
        play = game.snap()
        anim = choreograph(game.trace, play, seed=setup.seed, key=setup.key,
                           snap_no=game.snaps, ball_x=ball_x)
        if game.snaps >= args.snap and anim is not None and (wanted is None or wanted(play)):
            out = data_dir() / "reports" / "plays"
            out.mkdir(parents=True, exist_ok=True)
            name = f"{setup.key.replace('@', '-at-')}-seed{setup.seed}-snap{game.snaps}.html"
            title = f"{setup.away.abbr} at {setup.home.abbr}, seed {setup.seed}, snap {game.snaps}"
            (out / name).write_text(page(anim, play.to_json(), title), encoding="utf-8")
            print(f"snap {game.snaps}: {play.text}\nwrote {out / name}")
            return 0
        ball_x = next_ball_x(anim) if game.state.offense == side and play.kind in (
            "run", "pass", "sack", "scramble", "penalty") else None
    print(f"the game ended before snap {args.snap}" + (f" with no {args.find}" if args.find
                                                       else ""))
    return 1


def _bench(args: argparse.Namespace) -> int:
    from cfbcoach.calibration.batch import bench

    path = _world(args)
    if path is None:
        return 1
    result = bench(path, args.games, args.seed)
    print(f"{result.games} games, {result.snaps} snaps in {result.seconds:.2f} s: "
          f"{result.ms_per_game:.2f} ms a game, {result.us_per_snap:.1f} µs a snap")
    return 0


def _calibrate(args: argparse.Namespace) -> int:
    from cfbcoach.calibration.batch import load_targets, run_batch
    from cfbcoach.calibration.report import lines, playbook_lines, rows, write, write_playbooks

    path = _world(args)
    if path is None:
        return 1
    league = args.league
    targets = load_targets(league)
    fcs = targets.fcs_games if args.fcs is None else args.fcs

    def progress(done: int, total: int) -> None:
        if done % 100 == 0 or done == total:
            print(f"  {done}/{total} games", flush=True)

    if args.by_playbook:
        # every playbook in turn, so each gets the same sample; the league bands need the AI's
        batch = run_batch(path, args.games, args.seed, 0, progress=progress, rotate=True,
                          league=league)
        print("\n".join(playbook_lines(batch)))
        print(f"wrote {write_playbooks(batch)}")
        return 0
    batch = run_batch(path, args.games, args.seed, fcs, progress=progress, league=league)
    print("\n".join(lines(batch, targets)))
    print("\n".join(["", *playbook_lines(batch)]))
    print(f"wrote {write(batch, targets)} and {write_playbooks(batch)}")
    bands, _ = rows(batch, targets)
    out = [r.label for r in bands if not r.ok]
    if out:
        print(f"out of band: {', '.join(out)}")
    return 1 if args.strict and out else 0


def _sim_season(args: argparse.Namespace) -> int:
    from pathlib import Path

    from cfbcoach.career.simseason import BUDGET_SECONDS, sim_season

    world = Path(args.world) if args.world else default_base_world()
    if not world.exists():
        print(f"error: no world at {world}: run cfbcoach build-world")
        return 1
    runs = sim_season(world=world, seed=args.seed, team=args.team, seasons=args.seasons,
                      keep=Path(args.keep) if args.keep else None)
    for run in runs:
        verdict = "PASS" if run.passed else "FAIL"
        print(f"{run.season}: regular season {run.season_seconds:.1f}s (budget "
              f"{BUDGET_SECONDS:.0f}s), postseason {run.postseason_seconds:.1f}s, start or "
              f"rollover {run.start_seconds:.1f}s: {verdict}; report {run.report}")
        for name, ok, detail in run.checks:
            print(f"  {'ok  ' if ok else 'FAIL'} {name}: {detail}")
    return 0 if all(run.passed for run in runs) else 1


def _nfl_health(args: argparse.Namespace) -> int:
    from pathlib import Path

    from cfbcoach.nfl.health import health, report, write_report

    world = Path(args.world) if args.world else default_base_world()
    if not world.exists():
        print(f"error: no world at {world}: run cfbcoach build-world")
        return 1
    years = health(world=world, seed=args.seed, seasons=args.seasons, quick=args.quick,
                   keep=Path(args.keep) if args.keep else None)
    print(report(years))
    print(write_report(years))
    return 1 if any(y.problems for y in years) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cfbcoach")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="the build, where config, data and saves are, and "
                                       "whether the base world is built")
    info.set_defaults(func=_info)

    fetch = sub.add_parser("fetch-ratings", help="download EA SPORTS College Football 27's "
                                                 "or Madden NFL 27's player ratings into "
                                                 "data/raw (kept local)")
    fetch.add_argument("--game", choices=("cfb", "madden"), default="cfb",
                       help="cfb (College Football 27, the default) or madden (Madden NFL 27)")
    fetch.add_argument("--iteration", default=None,
                       help="EA's roster: for cfb 1-base (launch, the default) or "
                            "cfb-ratings-week-N; for madden madden-ratings-week-14 (the "
                            "default) or 1-base (launch, with the free agents)")
    fetch.add_argument("--delay", type=float, default=1.0,
                       help="seconds between requests (default 1)")
    fetch.set_defaults(func=_fetch_ratings)

    fit = sub.add_parser("fit-overall", help="fit our overall formula to EA's overalls "
                                             "(writes data/config/ratings/overall.yaml and "
                                             "profiles.yaml)")
    fit.add_argument("--league", choices=("ncaa", "nfl"), default="ncaa",
                     help="ncaa (College Football 27, the default) or nfl (Madden NFL 27: writes "
                          "data/config/leagues/nfl/overall.yaml and profiles.yaml)")
    fit.add_argument("--iteration", default=None,
                     help="the EA roster to fit to (default: 1-base for ncaa, "
                          "madden-ratings-week-14 for nfl)")
    fit.set_defaults(func=_fit_overall)

    build = sub.add_parser("build-world", help="build the base world every career starts "
                                               "from (data/worlds/base-2026.sqlite)")
    build.add_argument("--iteration", default="1-base", help="the EA roster to build from")
    build.add_argument("--generated", action="store_true",
                       help="make every player up (no EA data needed)")
    build.add_argument("--force", action="store_true", help="replace an existing world")
    build.add_argument("--no-nfl", action="store_true",
                       help="leave the NFL out (college football only)")
    build.add_argument("--nfl-iteration", default="madden-ratings-week-14",
                       help="the Madden roster the NFL is built from (when it is cached and the "
                            "world isn't --generated; else the NFL is generated)")
    build.add_argument("--seed", type=int, default=2026,
                       help="the seed for everything generated (default 2026)")
    build.set_defaults(func=_build_world)

    game = sub.add_parser("play-game", help="play one game between two teams (FBS or FCS) "
                                            "and print its box score")
    game.add_argument("home", help="the home team's key (ohio-state)")
    game.add_argument("away", help="the away team's key")
    game.add_argument("--seed", type=int, default=1, help="the game's seed (default 1)")
    game.add_argument("--neutral", action="store_true", help="a neutral site")
    game.add_argument("--json", action="store_true", help="print the GameReport JSON")
    game.add_argument("--world", help="the world or save to play in (default: the base world)")
    game.set_defaults(func=_play_game)

    render = sub.add_parser("render-play", help="draw one snap of a game as the live viewer "
                                                "would (data/reports/plays/<game>-snapN.html)")
    render.add_argument("--seed", type=int, required=True, help="the game's seed")
    render.add_argument("--snap", type=int, default=1, help="the snap (1 = the opening kickoff)")
    render.add_argument("--home", default="ohio-state", help="the home team (default ohio-state)")
    render.add_argument("--away", default="michigan", help="the away team (default michigan)")
    render.add_argument("--neutral", action="store_true", help="a neutral site")
    render.add_argument("--find", help="the first snap from --snap on that is one of: "
                                       + ", ".join(FINDS))
    render.add_argument("--world", help="the world to play in (default: the base world)")
    render.set_defaults(func=_render_play)

    bench_cmd = sub.add_parser("bench", help="time the engine: ms per game, µs per snap")
    bench_cmd.add_argument("--games", type=int, default=200, help="games to play (default 200)")
    bench_cmd.add_argument("--seed", type=int, default=1, help="the matchups' seed (default 1)")
    bench_cmd.add_argument("--world", help="the world to play in (default: the base world)")
    bench_cmd.set_defaults(func=_bench)

    cal = sub.add_parser("calibrate", help="play a batch of games and compare its stats with "
                                           "the calibration targets")
    cal.add_argument("--games", type=int, default=200, help="FBS games (default 200)")
    cal.add_argument("--league", choices=("ncaa", "nfl"), default="ncaa",
                     help="nfl: NFL games under the NFL's rules, against "
                          "data/config/leagues/nfl/game_targets.yaml (default ncaa)")
    cal.add_argument("--seed", type=int, default=1, help="the batch's seed (default 1)")
    cal.add_argument("--fcs", type=int, default=None,
                     help="FBS-against-FCS games (default: the targets file's)")
    cal.add_argument("--world", help="the world to play in (default: the base world)")
    cal.add_argument("--strict", action="store_true",
                     help="exit 1 when a stat is out of its band")
    cal.add_argument("--by-playbook", action="store_true",
                     help="rotate every playbook through the games and report each one's play "
                          "mix and efficiency (data/reports/playbooks-<games>.md)")
    cal.set_defaults(func=_calibrate)

    season = sub.add_parser("sim-season", help="play a career's seasons in a temporary save, "
                                               "timed and checked, with a report a season "
                                               "(data/reports/season-<year>.md)")
    season.add_argument("--seasons", type=int, default=1,
                        help="whole seasons to play, with the rollover between them")
    season.add_argument("--seed", type=int, default=1, help="the career's seed (default 1)")
    season.add_argument("--world", help="the base world to start from (default: the built one)")
    season.add_argument("--team", help="the user's team key (default: the top program)")
    season.add_argument("--keep", help="leave the finished save (vacuumed) at this path")
    season.set_defaults(func=_sim_season)

    front = sub.add_parser("nfl-health", help="play a career's seasons in a temporary save and "
                                              "report on the NFL's front offices: the cap, "
                                              "rosters, ages, moves and parity "
                                              "(data/reports/nfl-health-<n>.md)")
    front.add_argument("--seasons", type=int, default=10, help="seasons to play (default 10)")
    front.add_argument("--seed", type=int, default=1, help="the career's seed (default 1)")
    front.add_argument("--quick", action="store_true",
                       help="games on the score model: faster, for the front offices alone")
    front.add_argument("--world", help="the base world to start from (default: the built one)")
    front.add_argument("--keep", help="leave the finished save (vacuumed) at this path")
    front.set_defaults(func=_nfl_health)

    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
