"""Watching a game live (docs/LIVE.md): ``POST /api/live`` starts one (the user's next career
game, an NFL game of the coming game day, an exhibition, or a stored game again) and its
WebSocket ``/api/live/{live_id}/ws`` plays it with the viewer.

Presentation layer only: the game is a ``live.session.LiveGame``; a career game is checked and
stored by ``career.live``. One live game at a time: starting another ends the one open. While a
career game is open the career is busy (``session.busy``). A viewer that drops its connection can
come back to the same game (it gets ``init`` again); a game nobody comes back to is closed after
``GRACE`` seconds, and a career game closed unfinished isn't stored.
"""

import asyncio
import secrets
import threading
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from cfbcoach.api.exhibition import PLAYBOOK_SLOTS, RANDOM_SEEDS, ExhibitionIn, _check_playbooks
from cfbcoach.api.routes import Session
from cfbcoach.api.session import CareerSession

router = APIRouter(prefix="/api")

GRACE = 120.0  # seconds a dropped game waits for its viewer


class LiveIn(BaseModel):
    """POST /api/live: one of ``game_id``, ``exhibition`` (with ``user_side``) or ``replay``.
    With ``league`` "nfl", ``game_id`` and ``replay`` are NFL games' ids (just watched)."""

    model_config = ConfigDict(extra="forbid")

    game_id: int | None = Field(default=None, ge=1)
    exhibition: ExhibitionIn | None = None
    replay: int | None = Field(default=None, ge=1)
    user_side: Literal["home", "away"] | None = None
    league: Literal["ncaa", "nfl"] = "ncaa"


class LiveOut(BaseModel):
    live_id: str


class Registry:
    """The open live game (one at a time) and whether a viewer is connected to it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.live: Any = None  # a LiveGame
        self.session: CareerSession | None = None  # the career it holds busy, if any
        self.viewers = 0

    def open(self, live: Any, session: CareerSession | None) -> None:
        with self.lock:
            self._close()
            self.live = live
            self.session = session
            self.viewers = 0
            if session is not None:
                session.hold_live(live.live_id)

    def close(self, live: Any | None = None) -> None:
        with self.lock:
            if live is None or live is self.live:
                self._close()

    def release(self, live: Any) -> None:
        """A career game has ended (and been stored): the career is free again."""
        with self.lock:
            if live is self.live and self.session is not None:
                self.session.release_live(live.live_id)
                self.session = None

    def _close(self) -> None:
        if self.session is not None and self.live is not None:
            self.session.release_live(self.live.live_id)
        self.live, self.session, self.viewers = None, None, 0

    def get(self, live_id: str) -> Any:
        with self.lock:
            live = self.live
            return live if live is not None and live.live_id == live_id else None


def registry(app: Any) -> Registry:
    reg = getattr(app.state, "live", None)
    if reg is None:
        reg = Registry()
        app.state.live = reg
    return reg


def _engine_live() -> Any:
    from cfbcoach.live import session as live_session

    return live_session


@router.post("/live")
def start_live(body: LiveIn, session: Session, request: Request) -> LiveOut:
    """Start watching a game; returns its ``live_id`` for the WebSocket."""
    given = [k for k in ("game_id", "exhibition", "replay") if getattr(body, k) is not None]
    if len(given) != 1:
        raise HTTPException(422, "give one of game_id, exhibition or replay")
    reg = registry(request.app)
    if session.busy and session.live is None:
        raise HTTPException(409, "the career is busy: try again when it's done")
    from cfbcoach.engine import exhibition_setup

    live_mod = _engine_live()
    live_id = secrets.token_hex(8)
    if body.exhibition is not None:
        ex = body.exhibition
        chosen = {slot: key for slot in PLAYBOOK_SLOTS if (key := getattr(ex, slot)) is not None}
        _check_playbooks(chosen)
        seed = ex.seed if ex.seed is not None else secrets.randbelow(RANDOM_SEEDS)
        with session.read_world() as conn:
            try:
                setup = exhibition_setup(conn, ex.home, ex.away, seed=seed, neutral=ex.neutral,
                                         playbooks=chosen)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        # coaching a side of an exhibition, the user calls the offense from the start
        reg.open(live_mod.LiveGame(live_id, setup, user_side=body.user_side,
                                   callers={"offense": "user", "defense": "ai"}), None)
        return LiveOut(live_id=live_id)
    if body.league == "nfl":
        return _start_nfl(body, session, reg, live_id)
    if body.replay is not None:
        from cfbcoach.career.store import read_report
        from cfbcoach.live.setup import setup_from_json

        with session.read() as conn:
            report = read_report(conn, body.replay)
        if report is None:
            raise HTTPException(404, f"no stored report for game {body.replay}")
        if "live_setup" not in report:
            raise HTTPException(400, "only games watched live can be watched again")
        setup = setup_from_json(report["live_setup"])
        reg.open(live_mod.LiveGame(live_id, setup, replay=report.get("commands", [])), None)
        return LiveOut(live_id=live_id)
    assert body.game_id is not None
    from cfbcoach.career import live as career_live
    from cfbcoach.career.sim import default_sim
    from cfbcoach.live.setup import setup_json

    reg.close()  # the game open (if any) gives the career back before this one checks it
    sim = session.sim or default_sim()
    with session.lock, session.engine.connect() as conn:
        try:
            started = career_live.start(conn, body.game_id, sim)
        except career_live.LiveCareerError as exc:
            raise HTTPException(400, str(exc)) from exc
    holder: dict[str, Any] = {}

    def on_end(report: dict[str, Any]) -> int | None:
        report["live_setup"] = setup_json(started.setup)
        try:
            with session.lock, session.engine.connect() as conn:
                career_live.finish(conn, started, report)
            session.autosave()
        finally:
            reg.release(holder["live"])
        return started.game_id

    live = live_mod.LiveGame(live_id, started.setup, user_side=started.user_side,
                             on_end=on_end)
    holder["live"] = live
    reg.open(live, session)
    return LiveOut(live_id=live_id)


def _start_nfl(body: LiveIn, session: CareerSession, reg: Registry, live_id: str) -> LiveOut:
    """An NFL game (nfl/watch.py): one of the coming game day's, stored when it ends, or a
    finished one again. The user coaches his own club's; the rest are just watched."""
    from cfbcoach.career.meta import CareerError
    from cfbcoach.career.sim import default_sim
    from cfbcoach.nfl import watch

    live_mod = _engine_live()
    if body.user_side is not None:
        raise HTTPException(422, "the side is the club's he coaches: it isn't given")
    if body.replay is not None:
        with session.read() as conn:
            try:
                setup, commands = watch.again(conn, body.replay)
            except (watch.NflWatchError, CareerError) as exc:
                raise HTTPException(400, str(exc)) from exc
        reg.open(live_mod.LiveGame(live_id, setup, replay=commands), None)
        return LiveOut(live_id=live_id)
    if body.game_id is None:
        raise HTTPException(422, "give an NFL game's game_id or replay")
    reg.close()  # as for the user's own game: the one open gives the career back first
    sim = session.sim or default_sim()
    with session.lock, session.engine.connect() as conn:
        try:
            started = watch.start(conn, body.game_id, sim)
        except (watch.NflWatchError, CareerError) as exc:
            raise HTTPException(400, str(exc)) from exc
    holder: dict[str, Any] = {}

    def on_end(report: dict[str, Any]) -> int | None:
        try:
            with session.lock, session.engine.connect() as conn:
                watch.finish(conn, started, report, sim)
            session.autosave()
        finally:
            reg.release(holder["live"])
        return started.game_id

    live = live_mod.LiveGame(live_id, started.setup, user_side=started.user_side, on_end=on_end)
    holder["live"] = live
    reg.open(live, session)
    return LiveOut(live_id=live_id)


@router.get("/live/diagrams/{book}")
def offense_diagrams(book: str) -> dict[str, Any]:
    """An offensive playbook's play diagrams (docs/LIVE.md, "Play diagrams"): fixed while the
    server runs."""
    from cfbcoach.engine.config import load_football
    from cfbcoach.live import diagrams

    fb = load_football()
    if book not in fb.offense_books:
        raise HTTPException(404, f"no playbook {book!r}")
    return diagrams.offense_book(fb, book)


@router.get("/live/{live_id}/defense")
def defense_picture(live_id: str, front: str, coverage: str, blitz: str,
                    request: Request) -> dict[str, Any]:
    """A defensive call drawn against the open game's coming formation."""
    live = registry(request.app).get(live_id)
    if live is None:
        raise HTTPException(404, "no such live game")
    try:
        picture: dict[str, Any] = live.defense_picture(front, coverage, blitz)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return picture


@router.websocket("/live/{live_id}/ws")
async def live_socket(ws: WebSocket, live_id: str) -> None:
    """The game's messages (docs/LIVE.md, "WebSocket")."""
    await ws.accept()
    reg = registry(ws.app)
    live = reg.get(live_id)
    if live is None:
        await ws.send_json({"type": "error", "message": "no such live game (it has ended or "
                                                        "another one started)"})
        await ws.close(code=4404)
        return
    with reg.lock:
        reg.viewers += 1
    try:
        for message in await asyncio.to_thread(live.opening):
            await ws.send_json(message)
        while True:
            try:
                incoming = await ws.receive_json()
            except ValueError:
                await ws.send_json({"type": "error", "message": "messages are JSON"})
                continue
            try:
                answer = await asyncio.to_thread(live.handle, incoming)
            except Exception as exc:  # a career game that couldn't be stored, say
                answer = [{"type": "error", "message": str(exc)}]
                if isinstance(incoming, dict) and incoming.get("type") == "next":
                    answer.append({"type": "done"})
            for message in answer:
                await ws.send_json(message)
    except WebSocketDisconnect:
        pass
    finally:
        with reg.lock:
            reg.viewers = max(0, reg.viewers - 1)
            left = reg.viewers == 0 and reg.live is live

        if left:
            def drop() -> None:
                with reg.lock:
                    idle = reg.viewers == 0
                if idle:
                    reg.close(live)

            asyncio.get_running_loop().call_later(GRACE, drop)
