"""The engine's rules by league (docs/NFL.md): college football's or the NFL's ``Football``.

A stand-in for the season work (N2b): every league plays college football's rules until the
engine's league rules arrive (N2a replaces this module with the real one, keeping
``football_for``).
"""

from cfbcoach.engine.config import Football, load_football


def football_for(league: str) -> Football:
    """The compiled rules ``league`` ("ncaa" or "nfl") plays by (``load_football`` keeps them
    read once per config folder)."""
    return load_football()
