"""Scheme fit (docs/SEASON.md, "M6: scheme fit"): how well a player suits his team's offense or
defense, 0-100, from what the playbook leans on (football/playbook_fit.yaml's measures read for
him alone, against the league's mean and spread; management.yaml's ``scheme_fit``).

Works from a position and ratings alone, so recruits (M7) are scored the same way as players.
A kicker, or a playbook that doesn't lean on his position, gives null.
"""

from collections.abc import Mapping
from typing import Any

from cfbcoach.defs.management import load_management
from cfbcoach.domain.positions import BY_KEY

# Which of playbook_fit.yaml's measures read each position (engine/load.py's roster_measures).
MEASURES: Mapping[str, tuple[str, ...]] = {
    "QB": ("qb_speed", "qb_arm"), "RB": ("rb",), "FB": ("fb",), "WR": ("wr",), "TE": ("te",),
    "OT": ("ol",), "OG": ("ol",), "C": ("ol",), "DT": ("dt",), "EDGE": ("edge",), "LB": ("lb",),
    "CB": ("db",), "S": ("db",),
}


def side_of(position: str) -> str:
    """"offense", "defense" or "special"."""
    return BY_KEY[position].unit if position in BY_KEY else "special"


def _value(measure: str, overall: int, ratings: Mapping[str, int]) -> float:
    if measure == "qb_speed":
        return float(ratings.get("speed", overall))
    if measure == "qb_arm":
        return (ratings.get("throw_accuracy_mid", overall)
                + ratings.get("throw_accuracy_deep", overall)) / 2
    if measure == "ol":
        return float(ratings.get("run_block", overall))
    return float(overall)


def scheme_fit(position: str, overall: int, ratings: Mapping[str, int], book: str) -> int | None:
    """``position``'s fit in playbook ``book`` (an offense for an offensive player, a defense
    for a defensive one), or None when the book doesn't lean on his position."""
    from cfbcoach.engine.load import load_playbook_fit

    fit = load_playbook_fit()
    scale = load_management().scheme_fit
    table = fit.offense if side_of(position) == "offense" else fit.defense
    weights = {str(m): w for m, w in table.get(book, {}).items()
               if m in MEASURES.get(position, ())}
    total = sum(weights.values())
    if total <= 0:
        return None
    league = {str(k): (v.mean, v.sd) for k, v in fit.measures.items()}
    z = sum(w * (_value(m, overall, ratings) - league[m][0]) / league[m][1]
            for m, w in weights.items()) / total
    return max(0, min(100, round(scale.center + scale.per_sd * z)))


def player_fit(position: str, overall: int, ratings: Mapping[str, int],
               schemes: tuple[str, str] | None) -> dict[str, Any] | None:
    """docs/SEASON.md's SchemeFit for a player on a team running ``schemes`` (offense,
    defense): {"playbook", "fit", "best", "best_fit"}; None for specialists or no schemes."""
    side = side_of(position)
    if schemes is None or side not in ("offense", "defense") or position not in MEASURES:
        return None
    from cfbcoach.engine.load import load_playbook_fit

    fit = load_playbook_fit()
    book = schemes[0] if side == "offense" else schemes[1]
    table = fit.offense if side == "offense" else fit.defense
    scored = {b: scheme_fit(position, overall, ratings, b) for b in sorted(table)}
    known = {b: v for b, v in scored.items() if v is not None}
    best = max(sorted(known), key=lambda b: known[b]) if known else None
    return {"playbook": book, "fit": scored.get(book) if book in scored
            else scheme_fit(position, overall, ratings, book),
            "best": best, "best_fit": known.get(best) if best else None}
