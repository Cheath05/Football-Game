"""Exhibition games: any two teams in the world, FBS or FCS, played on the spot, and the playbooks
a side can be given for one.

Presentation layer only. The engine (``cfbcoach.engine``) plays the game; this module checks the
request, picks a seed when none is given, and returns the engine's report exactly as it makes it
(docs/ENGINE.md, "GameReport JSON"). The game is played in the loaded career's world, else in the
base world, read only, as the world's pages browse it (api/world.py).

The engine is imported when a game is played or the playbooks are asked for, not when the API
starts, through the two seams below (``_play_exhibition`` and ``_catalog``); the tests put fakes in
their place.
"""

import importlib
import secrets
from types import ModuleType
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from cfbcoach.api.routes import Session

router = APIRouter(prefix="/api")

# The largest seed a request may give: the page reads the report's seed back as a JavaScript
# number, which is exact up to 2**53 - 1, so "Replay this game" always sends the same one.
MAX_SEED = 2**53 - 1
# With no seed given, one is picked from the OS's randomness: that's the player's input to the
# game, like a seed typed in, not simulation logic. The game itself draws only from its seed.
RANDOM_SEEDS = 2**31

# The playbooks a request can set, and which kind of playbook each one is.
PLAYBOOK_SLOTS = {"home_offense": "offense", "home_defense": "defense",
                  "away_offense": "offense", "away_defense": "defense"}

Catalog = dict[str, list[dict[str, Any]]]


class ExhibitionIn(BaseModel):
    """POST /api/exhibition. Teams by key; a playbook left out is the team's own."""

    model_config = ConfigDict(extra="forbid")  # a misspelt playbook slot is an error, not ignored

    home: str = Field(min_length=1)
    away: str = Field(min_length=1)
    neutral: bool = False
    seed: int | None = Field(default=None, ge=0, le=MAX_SEED)
    home_offense: str | None = Field(default=None, min_length=1)
    home_defense: str | None = Field(default=None, min_length=1)
    away_offense: str | None = Field(default=None, min_length=1)
    away_defense: str | None = Field(default=None, min_length=1)


# --- The engine's seams ---------------------------------------------------------------------


def _engine() -> ModuleType:
    """The engine (docs/ENGINE.md, "Public API"), imported by name the first time it's needed, so
    the API, and the phone, start without loading it."""
    return importlib.import_module("cfbcoach.engine")


def _play_exhibition(conn: Connection, home: str, away: str, *, seed: int, neutral: bool,
                     playbooks: dict[str, str]) -> dict[str, Any]:
    """The engine's exhibition game between two teams in ``conn``'s world, as its report's JSON.
    ``ValueError`` for an unknown team or a team playing itself."""
    report = _engine().play_exhibition(conn, home, away, seed=seed, neutral=neutral,
                                       playbooks=playbooks)
    json: dict[str, Any] = report.to_json()
    return json


def _catalog() -> Catalog:
    """The engine's playbooks: ``{"offense": [{"key", "name", "summary"}], "defense": [...]}``."""
    catalog: Catalog = _engine().playbook_catalog()
    return catalog


# --- Endpoints ------------------------------------------------------------------------------


@router.get("/playbooks")
def playbooks() -> Catalog:
    """Every offensive and defensive playbook a team can be given for a game."""
    return _catalog()


@router.post("/exhibition")
def exhibition(body: ExhibitionIn, session: Session) -> dict[str, Any]:
    """Play one game between two teams and return its report. The same seed, teams and
    playbooks always give the same game; with no seed, one is picked, and the report says
    which."""
    chosen = {slot: key for slot in PLAYBOOK_SLOTS if (key := getattr(body, slot)) is not None}
    _check_playbooks(chosen)
    seed = body.seed if body.seed is not None else secrets.randbelow(RANDOM_SEEDS)
    with session.read_world() as conn:  # NoWorld is a 409, as on the world's pages
        try:
            return _play_exhibition(conn, body.home, body.away, seed=seed, neutral=body.neutral,
                                    playbooks=chosen)
        except ValueError as exc:  # an unknown team, or a team playing itself
            raise HTTPException(400, str(exc)) from exc


def _check_playbooks(chosen: dict[str, str]) -> None:
    """Every playbook given is one of the engine's, of the right kind (an offense for an
    offense): a 400 that names it otherwise."""
    if not chosen:
        return
    catalog = _catalog()
    for slot, key in chosen.items():
        kind = PLAYBOOK_SLOTS[slot]
        if key not in {str(p.get("key")) for p in catalog.get(kind, [])}:
            raise HTTPException(400, f"{slot}: no {kind} playbook {key!r}")
