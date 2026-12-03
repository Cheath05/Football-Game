"""How much one rating beats another, in the engine's units (tens of rating points), with a soft
cap: ``cap x tanh(difference / cap)``. Up to about half the cap a point is worth a point; beyond
that each extra point is worth less, so a mismatch saturates the way it does on a real field
(a five-star corner covers a walk-on receiver no better than he covers a decent one), and a
48-point FCS lineup isn't beaten by a hundred.

Every rating comparison in a snap goes through ``edge``. The cap is tuning.yaml's
``matchup_cap``, a constant of the definitions, which each game sets as it starts (``set_cap``)."""

from math import tanh

_cap = 15.0


def set_cap(cap: float) -> None:
    global _cap
    _cap = cap


def edge(a: float, b: float) -> float:
    """``a`` over ``b`` in tens of rating points, softly capped."""
    return _cap * tanh((a - b) / _cap) / 10.0


def cap() -> float:
    """The cap, for the hottest loops that work ``edge`` out inline (the same expression)."""
    return _cap
