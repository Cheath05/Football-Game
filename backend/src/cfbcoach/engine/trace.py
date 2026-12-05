"""What a watched snap leaves behind for the choreographer (``engine/choreo``): the elevens, the
calls and the resolved ``Result`` or ``Kick``, by reference. A game records one only when
``Game.tracing`` is on, and recording draws nothing: a traced game is the same game."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cfbcoach.engine.config import Formation, Play
    from cfbcoach.engine.coordinator import DefCall
    from cfbcoach.engine.lineup import Man, Roster
    from cfbcoach.engine.penalties import Foul
    from cfbcoach.engine.resolve_special import Kick
    from cfbcoach.engine.state import Result, Snap


class Trace:
    """One snap: ``kind`` is "down" (a scrimmage down or a 2-point play, with ``res``),
    "presnap" (a foul before the snap: no play), or a kick: "kickoff", "onside", "punt", "fg",
    "xp" (with ``kick``). ``side`` is the offense (the kicking team on kicks) and ``yardline`` the
    line of scrimmage (a kickoff's spot) from its own goal."""

    __slots__ = ("call", "def_men", "foul", "formation", "kick", "kind", "off_men", "play",
                 "press", "res", "rosters", "side", "yardline")

    def __init__(self, kind: str, side: int, yardline: int, rosters: "tuple[Roster, Roster]",
                 s: "Snap | None" = None, res: "Result | None" = None,
                 kick: "Kick | None" = None, foul: "Foul | None" = None) -> None:
        self.kind = kind
        self.side = side
        self.yardline = yardline
        self.rosters = rosters  # (home, away)
        self.off_men: list[Man] = list(s.off_men) if s is not None else []
        self.def_men: list[Man] = list(s.def_men) if s is not None else []
        self.play: Play | None = s.play if s is not None else None
        self.formation: Formation | None = s.formation if s is not None else None
        self.call: DefCall | None = s.call if s is not None else None
        self.press = s.press if s is not None else False
        self.res = res
        self.kick = kick
        self.foul = foul  # a foul that stood (a pre-snap one, or an accepted live one)
