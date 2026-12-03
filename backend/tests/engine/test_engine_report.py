"""The GameReport (engine/report.py) against docs/ENGINE.md's JSON contract, and the statistics
agreeing with each other: team totals are the sums of the player lines, plays are rushes plus
pass attempts, and the score is the sum of the scoring plays."""

from collections.abc import Callable
from typing import Any

import pytest

from cfbcoach.engine import GameReport, GameSetup, play_game

Make = Callable[..., GameSetup]

TOP = {"version", "key", "seed", "season", "neutral", "home", "away", "overtimes", "winner",
       "team_stats", "players", "scoring", "drives", "plays", "injuries"}
TEAM_LINE = {"key", "school", "nickname", "abbr", "color_primary", "color_secondary", "level",
             "score", "periods", "offense", "defense"}
TEAM_STATS = {"first_downs", "first_downs_rush", "first_downs_pass", "first_downs_penalty",
              "plays", "total_yards", "yards_per_play", "rush_att", "rush_yds", "rush_td",
              "pass_comp", "pass_att", "pass_yds", "pass_td", "pass_int", "sacked", "sacked_yds",
              "third_conv", "third_att", "fourth_conv", "fourth_att", "red_zone_att",
              "red_zone_td", "penalties", "penalty_yds", "fumbles", "fumbles_lost", "turnovers",
              "punts", "punt_yds", "kick_returns", "kick_return_yds", "punt_returns",
              "punt_return_yds", "fg_made", "fg_att", "xp_made", "xp_att", "two_made", "two_att",
              "possession_seconds"}
REF = {"id", "name", "pos", "jersey"}
LINES = {
    "passing": {"comp", "att", "yds", "td", "int", "sacked", "long", "rating"},
    "rushing": {"car", "yds", "td", "long", "fum_lost"},
    "receiving": {"rec", "tgt", "yds", "td", "long"},
    "defense": {"tkl", "solo", "ast", "tfl", "sacks", "int", "pd", "ff", "fr", "td"},
    "kicking": {"fgm", "fga", "long", "xpm", "xpa", "pts"},
    "punting": {"punts", "yds", "long", "in20", "tb"},
    "returns": {"kr", "kr_yds", "pr", "pr_yds", "long", "td"},
}
SCORING = {"period", "clock", "team", "kind", "text", "home", "away"}
DRIVE = {"n", "team", "period", "start_clock", "start", "plays", "yards", "seconds", "result",
         "points"}
PLAY = {"n", "drive", "period", "clock", "offense", "down", "distance", "ball_on", "yardline",
        "kind", "text", "yards", "home", "away", "tags", "call", "ids"}
KINDS = {"run", "pass", "sack", "scramble", "kneel", "spike", "punt", "kickoff", "onside", "fg",
         "xp", "two_point", "penalty", "timeout", "period_end"}
TAGS = {"score", "td", "turnover", "first_down", "big", "sack", "fg", "punt", "penalty",
        "fourth_down", "two_point", "safety", "blocked", "missed", "injury"}
RESULTS = {"TD", "FG", "MISSED_FG", "PUNT", "DOWNS", "INT", "FUMBLE", "SAFETY", "HALF", "GAME",
           "BLOCKED_KICK"}
SCORE_KINDS = {"TD", "FG", "SAFETY", "DEF_2PT", "TWO_PT"}
SIDES = {"home", "away"}


@pytest.fixture(scope="module")
def reports(make_setup: Make) -> list[GameReport]:
    pairs = [("ohio-state", "michigan"), ("georgia", "kent-state"), ("kent-state", "ohio-state"),
             ("michigan", "georgia"), ("ohio-state", "montana-state"),
             ("weber-state", "kent-state")]
    return [play_game(make_setup(h, a, seed=40 + i)) for i, (h, a) in enumerate(pairs)]


def test_the_json_has_the_contracts_shape(reports: list[GameReport]) -> None:
    for report in reports:
        j = report.to_json()
        assert set(j) == TOP and j["version"] == 1 and j["winner"] in SIDES
        for side in SIDES:
            assert set(j[side]) == TEAM_LINE and j[side]["level"] in ("FBS", "FCS")
            assert set(j["team_stats"][side]) == TEAM_STATS
            assert set(j["players"][side]) == set(LINES)
            for group, keys in LINES.items():
                for line in j["players"][side][group]:
                    assert set(line) == REF | keys
        for s in j["scoring"]:
            assert set(s) == SCORING and s["kind"] in SCORE_KINDS and s["team"] in SIDES
        for d in j["drives"]:
            assert set(d) == DRIVE and d["result"] in RESULTS and d["team"] in SIDES
        for p in j["plays"]:
            assert set(p) == PLAY and p["kind"] in KINDS and set(p["tags"]) <= TAGS
            assert p["offense"] in SIDES and 0 <= p["yardline"] <= 100
            if p["call"] is not None:
                assert set(p["call"]) == {"formation", "play", "front", "coverage", "blitz"}
            if p["kind"] in ("punt", "kickoff", "onside", "fg", "xp", "two_point"):
                assert p["down"] is None and p["distance"] is None
            if p["kind"] in ("kickoff", "onside"):
                assert p["drive"] is None
        for i in j["injuries"]:
            assert set(i) == {"player", "team", "period", "clock", "kind", "weeks"}
            assert set(i["player"]) == REF and i["weeks"] >= 0
        assert [p["n"] for p in j["plays"]] == list(range(1, len(j["plays"]) + 1))


def test_score_tags_mark_every_play_that_scores(reports: list[GameReport]) -> None:
    for report in reports:
        before = (0, 0)
        for p in report.to_json()["plays"]:
            after = (p["home"], p["away"])
            assert ("score" in p["tags"]) == (after != before), p["text"]
            before = after


def test_team_totals_are_the_sum_of_the_player_lines(reports: list[GameReport]) -> None:
    for report in reports:
        j = report.to_json()
        for side in SIDES:
            t, lines = j["team_stats"][side], j["players"][side]

            def total(group: str, key: str, lines: dict[str, Any] = lines) -> int:
                return sum(int(line[key]) for line in lines[group])

            assert t["rush_att"] == total("rushing", "car")
            assert t["rush_yds"] == total("rushing", "yds")
            assert t["rush_td"] == total("rushing", "td")
            assert t["pass_att"] == total("passing", "att")
            assert t["pass_comp"] == total("passing", "comp") == total("receiving", "rec")
            assert t["pass_yds"] == total("passing", "yds") == total("receiving", "yds")
            assert t["pass_td"] == total("passing", "td") == total("receiving", "td")
            assert t["pass_int"] == total("passing", "int")
            assert t["sacked"] == total("passing", "sacked")
            assert t["fg_made"] == total("kicking", "fgm")
            assert t["fg_att"] == total("kicking", "fga")
            assert t["xp_made"] == total("kicking", "xpm")
            assert t["xp_att"] == total("kicking", "xpa")
            assert t["punts"] == total("punting", "punts")
            assert t["punt_yds"] == total("punting", "yds")
            assert t["kick_returns"] == total("returns", "kr")
            assert t["punt_return_yds"] == total("returns", "pr_yds")
            assert t["fumbles_lost"] == total("rushing", "fum_lost")
            assert t["plays"] == t["rush_att"] + t["pass_att"]
            assert t["total_yards"] == t["rush_yds"] + t["pass_yds"]
            assert t["turnovers"] == t["pass_int"] + t["fumbles_lost"]
            other = "away" if side == "home" else "home"
            assert total("defense", "int") == j["team_stats"][other]["pass_int"]
            assert total("defense", "sacks") == j["team_stats"][other]["sacked"]


def test_the_score_is_the_sum_of_the_scoring_plays(reports: list[GameReport]) -> None:
    for report in reports:
        j = report.to_json()
        for side in SIDES:
            assert sum(j[side]["periods"]) == j[side]["score"]
        last = j["scoring"][-1]
        assert (last["home"], last["away"]) == (j["home"]["score"], j["away"]["score"])
        assert j["plays"][-1]["home"] == j["home"]["score"]
        assert j["plays"][-1]["away"] == j["away"]["score"]
        home = away = 0
        for s in j["scoring"]:  # the score only goes up, by a score's worth
            gained = (s["home"] - home, s["away"] - away)
            assert min(gained) >= 0 and 2 <= sum(gained) <= 8
            home, away = s["home"], s["away"]


def test_points_add_up_from_touchdowns_kicks_and_tries(reports: list[GameReport]) -> None:
    for report in reports:
        j = report.to_json()
        for side in SIDES:
            t = j["team_stats"][side]
            tds = sum(1 for s in j["scoring"] if s["team"] == side and s["kind"] == "TD")
            safeties = sum(1 for s in j["scoring"] if s["team"] == side and s["kind"] == "SAFETY")
            two_pts = sum(1 for s in j["scoring"] if s["team"] == side and s["kind"] == "DEF_2PT")
            ot_twos = sum(1 for s in j["scoring"] if s["team"] == side and s["kind"] == "TWO_PT")
            points = (6 * tds + 3 * t["fg_made"] + t["xp_made"] + 2 * t["two_made"]
                      + 2 * safeties + 2 * two_pts)
            assert points == j[side]["score"], (side, ot_twos)


def test_drives_and_possession_cover_the_game(reports: list[GameReport]) -> None:
    for report in reports:
        j = report.to_json()
        seconds = sum(j["team_stats"][s]["possession_seconds"] for s in SIDES)
        assert abs(seconds - 3600) <= 2
        assert [d["n"] for d in j["drives"]] == list(range(1, len(j["drives"]) + 1))
        for d in j["drives"]:
            if d["result"] == "TD":
                assert d["points"] in (6, 7, 8)
            elif d["result"] == "FG":
                assert d["points"] == 3
            else:
                assert d["points"] == 0
