"""A game's setup as JSON, kept with a watched career game's report so it can be watched again
exactly (the teams as they were that day: players, ratings, playbooks, plans, depth charts)."""

from typing import Any

from cfbcoach.engine.inputs import GamePlan, GameSetup, PlayerInput, TeamInput


def _team(t: TeamInput) -> dict[str, Any]:
    return {"key": t.key, "school": t.school, "nickname": t.nickname, "abbr": t.abbr,
            "color_primary": t.color_primary, "color_secondary": t.color_secondary,
            "level": t.level, "offense": t.offense, "defense": t.defense,
            "plan": t.plan.to_json(), "oc": t.oc, "dc": t.dc, "st": t.st, "rating": t.rating,
            "depth": [[pos, list(ids)] for pos, ids in t.depth],
            "returners": list(t.returners),
            "players": [[p.id, p.name, p.pos, p.jersey, p.overall, list(p.ratings)]
                        for p in t.players]}


def _team_in(d: dict[str, Any]) -> TeamInput:
    return TeamInput(
        key=d["key"], school=d["school"], nickname=d["nickname"], abbr=d["abbr"],
        color_primary=d["color_primary"], color_secondary=d["color_secondary"],
        level=d["level"], offense=d["offense"], defense=d["defense"],
        plan=GamePlan(**d["plan"]), oc=d["oc"], dc=d["dc"], st=d["st"], rating=d["rating"],
        depth=tuple((pos, tuple(ids)) for pos, ids in d["depth"]),
        returners=(d["returners"][0], d["returners"][1]),
        players=tuple(PlayerInput(id=p[0], name=p[1], pos=p[2], jersey=p[3], overall=p[4],
                                  ratings=tuple(p[5])) for p in d["players"]))


def setup_json(s: GameSetup) -> dict[str, Any]:
    return {"home": _team(s.home), "away": _team(s.away), "key": s.key, "seed": s.seed,
            "neutral": s.neutral, "season": s.season,
            # The league's rules and whether it is a playoff game (no tie): an NFL game replays
            # under the NFL's rules (older setups have neither: from the teams' levels).
            "league": s.league, "playoff": s.playoff}


def setup_from_json(d: dict[str, Any]) -> GameSetup:
    return GameSetup(_team_in(d["home"]), _team_in(d["away"]), d["key"], int(d["seed"]),
                     neutral=bool(d["neutral"]), season=int(d["season"]),
                     league=d.get("league"), playoff=bool(d.get("playoff", False)))
