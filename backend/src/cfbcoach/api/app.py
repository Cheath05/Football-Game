# Adapted from footsim backend/src/footsim/api/app.py @124b08b
"""FastAPI application: the /api routes plus, when built, the frontend itself.

Presentation layer only: no simulation logic lives here. Every error is JSON
``{"detail": "..."}``, so the pages can always show what went wrong.
"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.convertors import Convertor, register_url_convertor

from cfbcoach import __version__
from cfbcoach.api.calendar import router as calendar_router
from cfbcoach.api.career import router as career_router
from cfbcoach.api.changelog import router as changelog_router
from cfbcoach.api.coach import router as coach_router
from cfbcoach.api.exhibition import router as exhibition_router
from cfbcoach.api.history_routes import router as history_router
from cfbcoach.api.league import router as league_router
from cfbcoach.api.live import router as live_router
from cfbcoach.api.manage import router as manage_router
from cfbcoach.api.money import router as money_router
from cfbcoach.api.nfl import router as nfl_router
from cfbcoach.api.nfl_gm import router as nfl_gm_router
from cfbcoach.api.player_routes import router as player_router
from cfbcoach.api.recruiting import router as recruiting_router
from cfbcoach.api.roster_tools import router as roster_tools_router
from cfbcoach.api.routes import router
from cfbcoach.api.session import CareerSession, LiveOpen, NoCareer, NoWorld, default_session
from cfbcoach.api.weekly import router as weekly_router
from cfbcoach.api.world import router as world_router
from cfbcoach.core.build_info import build_info
from cfbcoach.core.paths import REPO_ROOT
from cfbcoach.persistence.database import SchemaMismatch
from cfbcoach.persistence.saves import NoSave, SaveError

FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


class _PagePath(Convertor[str]):
    """Any path outside /api. The page's route never matches an /api path, so an unknown one
    is a JSON 404 whatever the method, just as when no page is built."""

    regex = r"(?!api(?:/|$)).*"

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return value


register_url_convertor("page", _PagePath())


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


def create_app(session: CareerSession | None = None,
               frontend: Path | None = FRONTEND_DIST) -> FastAPI:
    """The app around ``session`` (tests, the phone), else around the configured one: saves in
    ``saves_dir()``, the base world under ``data_dir()``."""
    build_info()  # read git now, so the build reported is the code this process loaded
    app = FastAPI(title="CFB Coach", version=__version__)
    app.state.session = session if session is not None else default_session()

    @app.exception_handler(NoCareer)
    def _no_career(_request: Request, exc: NoCareer) -> JSONResponse:
        return _error(409, str(exc))

    @app.exception_handler(LiveOpen)
    def _live_open(_request: Request, exc: LiveOpen) -> JSONResponse:
        return _error(409, str(exc))

    @app.exception_handler(NoWorld)
    def _no_world(_request: Request, exc: NoWorld) -> JSONResponse:
        return _error(409, str(exc))

    @app.exception_handler(SchemaMismatch)
    def _schema(_request: Request, exc: SchemaMismatch) -> JSONResponse:
        return _error(409, str(exc))

    @app.exception_handler(NoSave)
    def _no_save(_request: Request, exc: NoSave) -> JSONResponse:
        return _error(404, str(exc))

    @app.exception_handler(SaveError)
    def _save_error(_request: Request, exc: SaveError) -> JSONResponse:
        return _error(400, str(exc))  # a slot out of range, or a save that failed its check

    @app.exception_handler(RequestValidationError)
    def _invalid(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # One sentence like every other error, rather than FastAPI's list of objects.
        problems = "; ".join(f"{' '.join(str(part) for part in e['loc'])}: {e['msg']}"
                             for e in exc.errors())
        return _error(422, problems or "invalid request")

    @app.exception_handler(Exception)
    def _crash(_request: Request, exc: Exception) -> JSONResponse:
        return _error(500, f"internal error ({type(exc).__name__}: {exc})")

    app.include_router(router)
    app.include_router(world_router)
    app.include_router(exhibition_router)
    app.include_router(career_router)
    app.include_router(money_router)
    app.include_router(coach_router)
    app.include_router(live_router)
    app.include_router(recruiting_router)  # M7
    app.include_router(history_router)  # M9: awards, the draft, records, the Hall of Fame
    app.include_router(manage_router)  # saved game plans, alumni, a team's recent moves
    app.include_router(changelog_router)  # the update log under the version tag
    app.include_router(player_router)  # asking a player to stay
    app.include_router(calendar_router)  # the calendar page
    app.include_router(league_router)  # national leaders, rivalry trophies, quick results
    app.include_router(weekly_router)  # to-do, scouting, game summary, undo last sim
    app.include_router(roster_tools_router)  # compare two players, thin positions next season
    app.include_router(nfl_router)  # N2b: the NFL season's pages
    app.include_router(nfl_gm_router)  # N4b: the user as an NFL club's general manager

    if frontend is not None and (frontend / "index.html").exists():
        if (frontend / "assets").is_dir():  # a missing asset is a 404, never the page
            app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

        @app.get("/{path:page}", include_in_schema=False)
        def page(path: str) -> FileResponse:
            candidate = (frontend / path).resolve()
            if path and candidate.is_file() and frontend.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(frontend / "index.html")

    return app


_app: FastAPI | None = None


def __getattr__(name: str) -> FastAPI:
    """``cfbcoach.api.app:app`` (uvicorn, the justfile): the configured app, built the first
    time it is asked for. Importing this module builds nothing, so the phone
    (cfbcoach.phone.main) and the tests can make their own with ``create_app``."""
    global _app
    if name != "app":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if _app is None:
        _app = create_app()
    return _app
