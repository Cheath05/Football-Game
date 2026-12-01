# Adapted from footsim backend/src/footsim/api/routes.py @124b08b
"""REST endpoints. Thin: validation and orchestration only. The frontend codes against exactly
these shapes; every error is JSON ``{"detail": "..."}`` (api/app.py)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from cfbcoach.api.session import CareerSession, NoCareer
from cfbcoach.core.build_info import build_info
from cfbcoach.core.paths import DEFAULT_SAVES
from cfbcoach.defs.game import GameDef
from cfbcoach.defs.loader import load_game
from cfbcoach.persistence.database import read_meta

router = APIRouter(prefix="/api")


def get_session(request: Request) -> CareerSession:
    """The one career session this server has (no accounts)."""
    session: CareerSession = request.app.state.session
    return session


Session = Annotated[CareerSession, Depends(get_session)]


class HealthOut(BaseModel):
    ok: bool
    version: str
    commit: str
    default_saves: bool
    world_built: bool
    in_use: bool


class WorldOut(BaseModel):
    built: bool
    file: str
    season: int


class SlotOut(BaseModel):
    slot: int
    has_save: bool
    has_autosave: bool
    saved_at: str | None
    meta: dict[str, Any]


class SavesOut(BaseModel):
    slots: list[SlotOut]


class CareerOut(BaseModel):
    slot: int
    meta: dict[str, Any]


class OkOut(BaseModel):
    ok: bool = True


@router.get("/health")
def health(session: Session) -> HealthOut:
    """Liveness and which build this is. ``default_saves``: this server keeps its saves in the
    repo's own saves/ folder, where the user's careers live; browser checks refuse such a
    server, as they overwrite slots. ``in_use``: a game is being played or simulated."""
    build = build_info()
    return HealthOut(ok=True, version=str(build["version"]), commit=str(build["commit"]),
                     default_saves=session.saves.root.resolve() == DEFAULT_SAVES.resolve(),
                     world_built=session.base_world.exists(), in_use=session.busy)


@router.get("/game")
def game() -> GameDef:
    """The game's name, first season, ratings source and build roadmap (data/config/game.yaml)."""
    return load_game()


@router.get("/world")
def world(session: Session) -> WorldOut:
    """Whether the base world, the database every career starts from, has been built."""
    return WorldOut(built=session.base_world.exists(), file=session.base_world.name,
                    season=load_game().first_season)


@router.get("/saves")
def saves(session: Session) -> SavesOut:
    return SavesOut(slots=[
        SlotOut(slot=s.slot, has_save=s.has_save, has_autosave=s.has_autosave,
                saved_at=s.saved_at, meta=s.meta)
        for s in session.saves.list_slots()])


@router.post("/saves/{slot}/load")
def load_career(slot: int, session: Session, autosave: bool = False) -> OkOut:
    session.load(slot, autosave=autosave)
    return OkOut()


@router.delete("/saves/{slot}")
def delete_career(slot: int, session: Session) -> OkOut:
    """Delete a slot's career for good: its save, autosave and backups."""
    if session.slot == slot and session.busy:
        raise HTTPException(409, "this career is playing a game: wait for it to finish")
    session.delete(slot)
    return OkOut()


@router.get("/career")
def career(session: Session) -> CareerOut:
    """The loaded career: its slot and game metadata for now (M3 fleshes it out)."""
    slot = session.slot
    if slot is None:
        raise NoCareer("no career loaded")
    return CareerOut(slot=slot, meta=read_meta(session.engine))


@router.post("/career/save")
def save_career(session: Session) -> OkOut:
    session.save()
    return OkOut()
