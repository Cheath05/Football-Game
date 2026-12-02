"""Positions: the game's sixteen, and how EA's map onto them.

EA splits sides (left and right tackle, left and right edge) and linebacker spots (Sam, Mike,
Will). The game keeps EA's original in ``player.ea_position``, but rates and depth-charts by these
positions: a depth chart puts any OT at left or right tackle, any LB at Sam, Mike or Will.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    key: str
    label: str
    unit: str  # offense, defense or special


POSITIONS: tuple[Position, ...] = (
    Position("QB", "Quarterback", "offense"),
    Position("RB", "Running back", "offense"),
    Position("FB", "Fullback", "offense"),
    Position("WR", "Wide receiver", "offense"),
    Position("TE", "Tight end", "offense"),
    Position("OT", "Offensive tackle", "offense"),
    Position("OG", "Offensive guard", "offense"),
    Position("C", "Center", "offense"),
    Position("EDGE", "Edge rusher", "defense"),
    Position("DT", "Defensive tackle", "defense"),
    Position("LB", "Linebacker", "defense"),
    Position("CB", "Cornerback", "defense"),
    Position("S", "Safety", "defense"),
    Position("K", "Kicker", "special"),
    Position("P", "Punter", "special"),
    Position("LS", "Long snapper", "special"),
)
POSITION_KEYS: tuple[str, ...] = tuple(p.key for p in POSITIONS)
BY_KEY: dict[str, Position] = {p.key: p for p in POSITIONS}

# EA position id -> ours. Both spellings EA has used are listed (its filters say LE/RE and
# LOLB/MLB/ROLB; some rosters say LEDG/REDG and SAM/MIKE/WILL).
FROM_EA: dict[str, str] = {
    "QB": "QB", "HB": "RB", "RB": "RB", "FB": "FB", "WR": "WR", "TE": "TE",
    "LT": "OT", "RT": "OT", "LG": "OG", "RG": "OG", "C": "C",
    "LE": "EDGE", "RE": "EDGE", "LEDG": "EDGE", "REDG": "EDGE", "EDGE": "EDGE",
    "DT": "DT",
    "LOLB": "LB", "MLB": "LB", "ROLB": "LB", "SAM": "LB", "MIKE": "LB", "WILL": "LB",
    "CB": "CB", "FS": "S", "SS": "S", "K": "K", "P": "P", "LS": "LS",
}

assert set(FROM_EA.values()) <= set(POSITION_KEYS)
