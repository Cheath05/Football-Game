"""The NFL build's self-checks (N1's acceptance, docs/NFL.md), its summary lines and its section
of the world report."""

from collections import Counter
from statistics import mean

from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.ratings.fit import ACCEPT_SHARE, ACCEPT_WITHIN, Agreement, agreement
from cfbcoach.world.checks import Check
from cfbcoach.world.generate import DEV_TRAITS
from cfbcoach.world.nfl import DIVISIONS, NFL_TEAMS, NflBuild, Pro


def _madden(build: NflBuild) -> list[Pro]:
    return [p for c in build.clubs for p in c.players if p.ea_overall is not None] + \
        [p for p in build.free_agents if p.ea_overall is not None]


def fit_agreement(build: NflBuild) -> Agreement | None:
    rated = _madden(build)
    if not rated:
        return None
    return agreement([p.overall for p in rated], [p.ea_overall or 0 for p in rated])


def _pct(share: float) -> str:
    return f"{100 * share:.1f}%"


def nfl_checks(build: NflBuild, college_keys: set[str]) -> list[Check]:
    world, rules = build.world, build.world.roster
    checks: list[Check] = []
    sizes = Counter(t.division for t in world.teams)
    wrong = sorted(f"{d} {n}" for d, n in sizes.items() if n != 4)
    clash = sorted({t.key for t in world.teams} & college_keys)
    checks.append(Check(f"{NFL_TEAMS} NFL teams in {DIVISIONS} divisions of 4",
                        len(world.teams) == NFL_TEAMS and len(world.divisions) == DIVISIONS
                        and len(sizes) == DIVISIONS and not wrong and not clash,
                        f"{len(world.teams)} teams, {len(sizes)} divisions"
                        + (f"; wrong sizes: {', '.join(wrong)}" if wrong else "")
                        + (f"; keys also college teams': {', '.join(clash)}" if clash else "")))
    problems = []
    for c in build.clubs:
        counts = Counter(p.position for p in c.players)
        thin = [f"{pos} {counts[pos]}/{n}" for pos, n in rules.floor.items() if counts[pos] < n]
        if thin or len(c.players) < max(rules.active, rules.min_players) \
                or len(c.players) > rules.max_players:
            problems.append(f"{c.team.key} ({len(c.players)}; {', '.join(thin)})")
    roster_sizes = [len(c.players) for c in build.clubs]
    checks.append(Check(f"every NFL roster has {rules.min_players}+ players (53 active and a "
                        f"practice squad), the floors, at most {rules.max_players}",
                        not problems,
                        f"{len(problems)} problems: {'; '.join(problems[:5])}" if problems else
                        f"sizes {min(roster_sizes, default=0)}-{max(roster_sizes, default=0)}"))
    if build.source == "generated":
        checks.append(Check("0 unmapped Madden team labels", None, "a generated NFL"))
        checks.append(Check(f"the NFL overall within {ACCEPT_WITHIN} of Madden's for "
                            f"{ACCEPT_SHARE:.0%}+", None, "a generated NFL"))
    else:
        detail = f"{len(build.unmapped)} unmapped" + (
            ": " + ", ".join(f"{label} ({tid})" for tid, label in build.unmapped.items())
            if build.unmapped else "")
        if build.missing:
            detail += f"; teams with no Madden players: {', '.join(build.missing)}"
        checks.append(Check("0 unmapped Madden team labels",
                            not build.unmapped and not build.missing, detail))
        fit = fit_agreement(build)
        share = fit.within2 if fit is not None else 0.0
        checks.append(Check(f"the NFL overall within {ACCEPT_WITHIN} of Madden's for "
                            f"{ACCEPT_SHARE:.0%}+", share >= ACCEPT_SHARE,
                            f"{_pct(share)} of {fit.players if fit else 0} Madden players "
                            f"(within 1: {_pct(fit.within1 if fit else 0.0)}, MAE "
                            f"{fit.mae if fit else 0.0:.2f})"))
    unknown = sorted({p.position for c in build.clubs for p in c.players} - set(POSITION_KEYS))
    checks.append(Check("0 unmapped NFL positions", not unknown,
                        f"{len(unknown)} unmapped" + (f": {unknown}" if unknown else "")))
    return checks


def nfl_summary(build: NflBuild) -> list[str]:
    everyone = [p for c in build.clubs for p in c.players] + build.free_agents
    kinds = Counter(p.kind for p in everyone)
    traits = Counter(p.dev_trait for p in everyone)
    ordered = sorted(build.ratings.items(), key=lambda kv: (-kv[1].overall, kv[0]))
    names = {c.team.key: f"{c.team.school} {c.team.nickname}" for c in build.clubs}
    lines = [f"NFL: {build.source} ({build.iteration or 'no Madden data'}"
             + (f"; free agents from {build.launch}" if build.launch else "")
             + f"): {len(everyone) - len(build.free_agents)} players on {len(build.clubs)} "
             f"rosters, {len(build.free_agents)} free agents",
             "NFL players: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())),
             "NFL development traits: " + ", ".join(
                 f"{t} {_pct(traits[t] / len(everyone) if everyone else 0.0)}"
                 for t in DEV_TRAITS)]
    if build.colleges_named:
        lines.append(f"NFL colleges linked to a world team: {build.colleges_linked} of "
                     f"{build.colleges_named}")
    lines.append("NFL team ratings, top 5: " + ", ".join(
        f"{names[k]} {r.overall}" for k, r in ordered[:5]))
    return lines


def nfl_report(build: NflBuild) -> str:
    out = ["", "## The NFL", ""]
    fit = fit_agreement(build)
    if fit is not None:
        by_position = {}
        rated = _madden(build)
        for pos in POSITION_KEYS:
            group = [p for p in rated if p.position == pos]
            if group:
                by_position[pos] = agreement([p.overall for p in group],
                                             [p.ea_overall or 0 for p in group])
        out += ["### The NFL overall against Madden's", "",
                "| pos | players | MAE | exact | within 1 | within 2 |",
                "|---|---|---|---|---|---|"]
        out += [f"| {pos} | {a.players} | {a.mae:.2f} | {_pct(a.exact)} | {_pct(a.within1)} | "
                f"{_pct(a.within2)} |" for pos, a in by_position.items()]
        out += [f"| all | {fit.players} | {fit.mae:.2f} | {_pct(fit.exact)} | "
                f"{_pct(fit.within1)} | {_pct(fit.within2)} |", ""]
    out += ["### Teams", "",
            "| team | division | players | Madden | generated | rating | off | def | mean age |",
            "|---|---|---|---|---|---|---|---|---|"]
    season = build.world.season
    for c in sorted(build.clubs, key=lambda c: (-build.ratings[c.team.key].overall, c.team.key)):
        r = build.ratings[c.team.key]
        madden = sum(p.source == "madden" for p in c.players)
        division = build.world.division(c.team.division).name
        out.append(f"| {c.team.school} {c.team.nickname} | {division} "
                   f"| {len(c.players)} | {madden} | {len(c.players) - madden} | {r.overall} | "
                   f"{r.offense} | {r.defense} | "
                   f"{mean(p.age(season) for p in c.players):.1f} |")
    return "\n".join(out) + "\n"
