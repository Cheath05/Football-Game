"""The engine's commands: `cfbcoach play-game`, `cfbcoach bench` and `cfbcoach calibrate`, on
the generated world (calibration reports go to the tests' temporary data folder)."""

import json
from pathlib import Path

import pytest

from cfbcoach.cli import main
from cfbcoach.core.paths import data_dir


def test_play_game_prints_a_box_score(gen_world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["play-game", "ohio-state", "michigan", "--seed", "4", "--world",
                 str(gen_world)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Michigan ") and "Ohio State" in out
    assert "Scoring:" in out and "Leaders:" in out and "First downs" in out


def test_play_game_json(gen_world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["play-game", "georgia", "weber-state", "--neutral", "--json", "--world",
                 str(gen_world)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["version"] == 1 and report["neutral"] and report["away"]["level"] == "FCS"


def test_play_game_errors(gen_world: Path, tmp_path: Path,
                          capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["play-game", "ohio-state", "atlantis", "--world", str(gen_world)]) == 1
    assert "unknown team" in capsys.readouterr().out
    assert main(["play-game", "ohio-state", "michigan", "--world",
                 str(tmp_path / "none.sqlite")]) == 1
    assert "no world" in capsys.readouterr().out


def test_bench(gen_world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["bench", "--games", "3", "--world", str(gen_world)]) == 0
    out = capsys.readouterr().out
    assert "3 games" in out and "ms a game" in out and "µs a snap" in out


def test_calibrate_writes_a_report(gen_world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["calibrate", "--games", "6", "--fcs", "2", "--world", str(gen_world)]) == 0
    out = capsys.readouterr().out
    assert "Points" in out and "Seconds per play" in out and "rating gap" in out
    report = data_dir() / "reports" / "calibration-6.md"
    text = report.read_text(encoding="utf-8")
    assert text.startswith("# Engine calibration: 6 games") and "| Points |" in text
    assert "by playbook (the AI's playbooks" in out


def test_calibrate_by_playbook(gen_world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Rotating the playbooks: 16 games give every offense and defense four team-games."""
    assert main(["calibrate", "--by-playbook", "--games", "16", "--world", str(gen_world)]) == 0
    out = capsys.readouterr().out
    assert "rotating playbooks" in out and "Points" not in out
    text = (data_dir() / "reports" / "playbooks-16.md").read_text(encoding="utf-8")
    assert text.startswith("# Playbooks: 16 games")
    for book in ("flexbone", "run-and-shoot", "46-bear", "3-2-6-dime", "air-raid", "4-3"):
        assert f"| {book} | 4 |" in text, book
