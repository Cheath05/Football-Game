"""The live session (docs/LIVE.md): a game watched with no commands is the same game, snap by
snap, as the one played instantly; a commanded game plays again from its command log; the modes
skip and stop where they should; the decision carries what the user owes and the menus."""

from typing import Any

from conftest import MakeSetup

from cfbcoach.engine import Game
from cfbcoach.live.session import LiveGame, is_highlight


def _drain(live: LiveGame, limit: int = 2000) -> list[dict[str, Any]]:
    """``next`` until the end: every message."""
    out: list[dict[str, Any]] = []
    for _ in range(limit):
        answer = live.handle({"type": "next"})
        assert answer[-1] == {"type": "done"}
        assert sum(m["type"] == "done" for m in answer) == 1
        out.extend(answer)
        if live.ended:
            return out
    raise AssertionError("the game never ended")


def test_watched_is_the_instant_game(make_setup: MakeSetup) -> None:
    setup = make_setup("ohio-state", "michigan", seed=12)
    instant = Game(setup).run()
    live = LiveGame("t", setup)
    opening = live.opening()
    assert [m["type"] for m in opening] == ["init"]
    assert opening[0]["home"]["key"] == "ohio-state" and len(opening[0]["roster"]) > 100
    messages = _drain(live)
    plays = [m["play"] for m in messages if m["type"] == "play"]
    assert plays == [p.to_json() for p in instant.plays]  # snap by snap
    end = next(m for m in messages if m["type"] == "end")
    report = dict(end["report"])
    assert report.pop("commands") == [] and end["game_id"] is None
    assert report == instant.to_json()
    snaps = [m for m in messages if m["type"] == "play" and m["anim"] is not None]
    assert snaps and all(m["tempo"] in ("huddle", "no_huddle") for m in snaps)
    assert all(m["state"]["snap"] == m["snap"] for m in snaps)
    drives = [m for m in messages if m["type"] == "drive"]
    assert len(drives) == len(instant.drives)


def test_highlights_skip_to_the_highlights(make_setup: MakeSetup) -> None:
    live = LiveGame("t", make_setup("georgia", "kent-state", seed=5), mode="highlights")
    answers = 0
    for _ in range(500):
        answer = live.handle({"type": "next"})
        answers += 1
        plays = [m for m in answer if m["type"] == "play"]
        shown = [m for m in plays if m["anim"] is not None]
        assert len(shown) <= 1
        if shown:
            assert plays[-1] is shown[0] or all(p["anim"] is None for p in plays[-1:])
        for m in plays:
            if m["anim"] is None and m["play"]["kind"] not in ("timeout", "end_period",
                                                                "end_half", "end_game"):
                assert not m["highlight"] or m["play"]["period"] >= 4
        if live.ended:
            break
    assert live.ended and answers < 120  # far fewer stops than snaps
    live = LiveGame("t", make_setup("georgia", "kent-state", seed=5), mode="scores")
    for m in _drain(live):
        if m["type"] == "play" and m["anim"] is not None and m["play"]["period"] < 4:
            assert "score" in m["play"]["tags"]


def test_calls_stop_the_skipping(make_setup: MakeSetup) -> None:
    live = LiveGame("t", make_setup("ohio-state", "michigan", seed=3), user_side="home",
                    mode="highlights")
    first = live.handle({"type": "caller", "offense": "user", "defense": "ai"})
    assert all(m["type"] == "decision" for m in first)
    decisions = called = 0
    for _ in range(400):
        answer = live.handle({"type": "next"})
        d = [m for m in answer if m["type"] == "decision"]
        if d:
            decisions += 1
            dec = d[0]
            assert dec["team"] == "home" and "offense" in dec["need"] or dec["kind"] == "kickoff"
            if "offense" in dec["need"]:
                book = dec["offense"]["playbook"]
                assert book and {"key", "name", "formation", "formation_name",
                                 "tags"} <= set(book[0])
                pick = book[len(book) // 2]
                assert live.handle({"type": "call", "offense": {
                    "play": pick["key"], "formation": pick["formation"]}}) == []
                called += 1
            assert answer.index(dec) == len(answer) - 2  # just before done
        if live.ended:
            break
    assert live.ended and decisions > 20
    report = live.handle({"type": "next"})
    commands = next(m for m in live.opening() if m["type"] == "end")["report"]["commands"]
    assert len(commands) == called and report[-1] == {"type": "done"}


def test_a_commanded_game_plays_again(make_setup: MakeSetup) -> None:
    setup = make_setup("michigan", "georgia", seed=8)
    live = LiveGame("t", setup, user_side="away")
    live.handle({"type": "caller", "offense": "user", "defense": "user"})
    calls = 0
    while not live.ended and calls < 400:
        answer = live.handle({"type": "next"})
        for d in (m for m in answer if m["type"] == "decision"):
            if "defense" in d["need"]:
                opts = d["defense"]["options"]
                live.handle({"type": "call", "defense": {
                    "front": opts["fronts"][0]["key"], "coverage": opts["coverages"][-1]["key"],
                    "blitz": opts["blitzes"][0]["key"]}})
            if "offense" in d["need"]:
                top = d["offense"]["top"][0] if d["offense"]["top"] else d["offense"]["suggested"]
                live.handle({"type": "call", "offense": {"play": top["play"],
                                                         "formation": top["formation"]}})
            if "fourth" in d["need"]:
                live.handle({"type": "choice", "kind": "fourth", "choice": "go"})
            if d["kind"] == "play" and d["period"] == 2 and d["timeouts"]["away"] == 3 \
                    and d["team"] == "away":
                answer = live.handle({"type": "timeout", "side": "away"})
                assert answer[0]["type"] == "state" and answer[0]["timeouts"]["away"] == 2
            calls += 1
    end = live.finish()[-1]
    report = end["report"]
    assert report["commands"] and report != Game(setup).run().to_json()
    again = LiveGame("r", setup, replay=report["commands"])
    assert again.handle({"type": "call", "offense": {"play": "power"}})[0]["type"] == "error"
    replayed = again.finish()[-1]["report"]
    assert replayed == report
    assert Game.replay(setup, [(n, c) for n, c in report["commands"]]).report().to_json() == {
        k: v for k, v in report.items() if k != "commands"}


def test_mistakes_are_errors(make_setup: MakeSetup) -> None:
    live = LiveGame("t", make_setup("ohio-state", "kent-state", seed=2), user_side="home")
    for message in ({"type": "mode", "mode": "fast"}, {"type": "timeout", "side": "away"},
                    {"type": "caller", "offense": "me", "defense": "ai"}, {"type": "jump"},
                    "next", {"type": "call", "offense": {"play": "nonsense", "formation": None}}):
        answer = live.handle(message)
        assert answer[0]["type"] == "error", message
    watcher = LiveGame("w", make_setup("ohio-state", "kent-state", seed=2))
    assert watcher.handle({"type": "timeout", "side": "home"})[0]["type"] == "error"
    assert watcher.handle({"type": "mode", "mode": "scores"}) == []


def test_what_is_a_highlight(make_setup: MakeSetup) -> None:
    report = Game(make_setup("ohio-state", "michigan", seed=12)).run()
    marked = [p for p in report.plays if is_highlight(p)]
    assert any("score" in p.tags for p in marked)
    assert not any(p.kind == "run" and not p.tags and p.down != 4 for p in marked)


def test_a_new_game_plan_from_the_next_snap(make_setup: MakeSetup) -> None:
    setup = make_setup("ohio-state", "michigan", seed=21)
    live = LiveGame("t", setup, user_side="home")
    plan = live.opening()[0]["gameplan"]
    assert set(plan) >= {"run_pass", "tempo", "blitz_rate"}
    for _ in range(10):
        live.handle({"type": "next"})
    answer = live.handle({"type": "gameplan", "run_pass": 95, "tempo": 100, "blitz_rate": None})
    assert answer[0]["type"] == "gameplan" and answer[0]["run_pass"] == 95
    assert answer[0]["blitz_rate"] == plan["blitz_rate"]  # null: the playbook's own
    assert live.handle({"type": "gameplan", "run_pass": 150})[0]["type"] == "error"
    assert live.handle({"type": "gameplan", "speed": 3})[0]["type"] == "error"
    report = live.finish()[-1]["report"]
    assert any(c["type"] == "gameplan" for _, c in report["commands"])
    assert report != Game(setup).run().to_json()
    again = LiveGame("r", setup, replay=report["commands"]).finish()[-1]["report"]
    assert again == report


def test_the_users_own_calls_are_always_shown(make_setup: MakeSetup) -> None:
    """In scores mode a snap the user called is still animated; an exhibition can start with the
    user calling the offense."""
    live = LiveGame("t", make_setup("ohio-state", "michigan", seed=6), user_side="home",
                    mode="scores", callers={"offense": "user", "defense": "ai"})
    assert live.opening()[0]["callers"] == {"offense": "user", "defense": "ai"}
    shown = called = 0
    for _ in range(600):
        answer = live.handle({"type": "next"})
        for m in answer:
            if m["type"] == "play" and m["anim"] is not None:
                shown += 1
        d = next((m for m in answer if m["type"] == "decision"), None)
        if d is not None and "offense" in d["need"] and called < 12:
            s = d["offense"]["suggested"]
            live.handle({"type": "call", "offense": {"play": s["play"],
                                                     "formation": s["formation"]}})
            called += 1
            nxt = live.handle({"type": "next"})
            plays = [m for m in nxt if m["type"] == "play" and m["play"]["kind"] not in (
                "timeout", "end_period", "end_half", "end_game")]
            assert plays and plays[0]["anim"] is not None, plays[0]["play"]["text"]
            shown += 1
        if live.ended or called >= 12:
            break
    assert called >= 12 and shown >= 12


def test_the_sheet_has_pictures(make_setup: MakeSetup) -> None:
    """Every play in every playbook has a diagram from each of its formations; the decision
    carries the coordinators' pick for each simple intent, and the defense's calls drawn against
    the coming formation."""
    from cfbcoach.engine.config import load_football
    from cfbcoach.live import diagrams

    fb = load_football()
    for key, book in fb.offense_books.items():
        drawn = diagrams.offense_book(fb, key)
        assert len(drawn["diagrams"]) == sum(
            len(book.play_formations[p.index][0]) for p, _ in book.plays)
        for dg in drawn["diagrams"]:
            info = drawn["plays"][dg["play"]]
            assert info["intent"] in diagrams.OFFENSE_INTENTS and info["text"]
            assert len(drawn["formations"][dg["formation"]]["spots"]) == 22
            assert dg["routes"] or "run" in dg
            assert sum(r[1] for r in dg["routes"]) <= 1  # one primary read
    live = LiveGame("t", make_setup("ohio-state", "michigan", seed=2), user_side="home",
                    callers={"offense": "user", "defense": "user"})
    seen = {"offense": False, "defense": False}
    for _ in range(60):
        for d in (m for m in live.handle({"type": "next"}) if m["type"] == "decision"):
            if "offense" in d["need"]:
                intents = d["offense"]["intents"]
                assert {"run_inside", "short_pass"} <= set(intents)
                seen["offense"] = True
            if "defense" in d["need"]:
                defense = d["defense"]
                assert defense["suggested"]["picture"]["words"]
                assert set(defense["intents"]) <= set(diagrams.DEFENSE_INTENTS)
                assert len(defense["intents"]) >= 3
                c = defense["suggested"]
                again = live.defense_picture(c["front"], c["coverage"], c["blitz"])
                assert again == c["picture"]
                seen["defense"] = True
        if all(seen.values()):
            break
    assert all(seen.values())


def test_real_time_calls_carry_their_seconds(make_setup: MakeSetup) -> None:
    """A call made in real time sends the play clock's seconds: the snap comes then (clamped to
    when the offense can line up and to the play clock), a timeout's seconds run first, letting it
    run out can be a delay of game, and the game plays again the same (docs/LIVE.md, "Clocks")."""
    setup = make_setup("michigan", "georgia", seed=8)
    live = LiveGame("t", setup, user_side="away", callers={"offense": "user", "defense": "ai"})
    first = live.opening()[0]["state"]
    assert {"seconds", "play_clock", "clock_mode", "next_used"} <= first.keys()
    n = timeouts = delays = matched = 0
    expect: float | None = None  # the play clock used, for the snap just called
    while not live.ended and n < 400:
        answer = live.handle({"type": "next"})
        snaps = [m for m in answer if m["type"] == "play" and "used" in m]  # the snap itself
        if expect is not None and snaps and snaps[0]["used"] is not None:
            assert snaps[0]["used"] == round(expect, 1)
            matched += 1
        expect = None
        for d in (m for m in answer if m["type"] == "decision"):
            plan = d["play_clock"]
            if "offense" not in d["need"] or plan is None:
                continue
            n += 1
            assert plan["play_clock"] in (25, 40) and plan["min_used"] <= plan["used"] <= 40
            if n % 9 == 0 and timeouts < 2 and plan["mode"] == "running" and d["period"] in (1, 3):
                reply = live.handle({"type": "timeout", "side": "away", "elapsed": 11.5})
                assert reply[0]["type"] == "state"
                timeouts += 1
                continue
            if n % 31 == 0 and delays < 2:
                assert live.handle({"type": "call", "elapsed": 40, "delay": True}) == []
                delays += 1
                continue
            sent = [2.0, 18.0, 33.3, 500.0][n % 4]
            s = d["offense"]["suggested"]
            assert live.handle({"type": "call", "elapsed": sent, "offense": {
                "play": s["play"], "formation": s["formation"]}}) == []
            if plan["mode"] == "running" and "fourth" not in d["need"]:
                expect = min(40.0, max(plan["min_used"], min(60.0, sent)))
    assert matched > 20 and timeouts and delays
    assert live.handle({"type": "call", "elapsed": "soon"})[0]["type"] == "error"
    report = live.finish()[-1]["report"]
    assert any(c["type"] == "clock" and c["delay"] for _, c in report["commands"])
    again = LiveGame("r", setup, replay=report["commands"]).finish()[-1]["report"]
    assert again == report


def test_giving_up_the_calls_clears_the_sheet(make_setup: MakeSetup) -> None:
    """Just watch, picked before kickoff: the decision owed (a kickoff choice, a call) goes away,
    with an empty one, so the viewer drops its sheet; taking a call back brings it back."""
    live = LiveGame("t", make_setup("ohio-state", "michigan", seed=3), user_side="home",
                    callers={"offense": "user", "defense": "user"})
    owed = live.handle({"type": "caller", "offense": "user", "defense": "user"})
    assert owed and owed[0]["need"]
    assert live.handle({"type": "caller", "offense": "ai", "defense": "ai"}) == [
        {"type": "decision", "need": []}]
    back = live.handle({"type": "caller", "offense": "user", "defense": "user"})
    assert back[0]["need"] == owed[0]["need"]
