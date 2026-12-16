"""A player's actions (docs/SEASON.md, "Player information"): asking one of the user's players who
may leave early for the NFL Draft to stay another season (career/stay.py). The reads are
``GET /api/players/{id}`` (api/world.py)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from cfbcoach.api.career import _answers
from cfbcoach.api.routes import Session
from cfbcoach.career.coach import require_job
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.stay import ask_to_stay
from cfbcoach.persistence.schema import player

router = APIRouter(prefix="/api")


class StayOut(BaseModel):
    stays: bool  # he agreed: he won't declare for the draft this season
    chance: float  # what his chance was, 0-1
    message: str


@router.post("/players/{player_id}/stay")
def ask_player_to_stay(player_id: int, session: Session) -> StayOut:
    """Ask him to stay (once a season, before the draft class is set). 404 for no such player,
    422 when he can't be asked, 409 while the user isn't coaching."""
    with session.write() as conn, _answers():
        row = conn.execute(select(player.c.first_name, player.c.last_name)
                           .where(player.c.id == player_id)).first()
        if row is None:
            raise HTTPException(404, f"no player {player_id}")
        try:
            require_job(conn)
        except CareerError as exc:
            raise HTTPException(409, str(exc)) from exc
        meta = read_career(conn)
        stays, chance = ask_to_stay(conn, meta, player_id)
    name = f"{row.first_name} {row.last_name}"
    return StayOut(stays=stays, chance=chance, message=(
        f"{name} will stay for the {meta.season + 1} season: he won't declare for the draft."
        if stays else f"{name} still means to test the draft when the season ends."))
