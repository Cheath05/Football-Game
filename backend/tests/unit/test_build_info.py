# Adapted from footsim backend/tests/unit/test_build_info.py @124b08b
"""The build the game reports: from git, or from the CFBCOACH_* variables where there's none
(the phone)."""

import subprocess
from collections.abc import Iterator

import pytest

from cfbcoach.core import build_info as module
from cfbcoach.core.build_info import build_info


@pytest.fixture(autouse=True)
def fresh_cache() -> Iterator[None]:
    build_info.cache_clear()
    yield
    build_info.cache_clear()  # don't leave this test's answer for the next one


def test_without_git_the_environment_stands_in(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", no_git)
    monkeypatch.setenv("CFBCOACH_VERSION", "1.12")
    monkeypatch.setenv("CFBCOACH_COMMIT", "abc1234")
    monkeypatch.delenv("CFBCOACH_COMMIT_DATE", raising=False)
    monkeypatch.setenv("CFBCOACH_BRANCH", "main")
    assert build_info() == {"version": "1.12", "commit": "abc1234", "commit_date": "unknown",
                            "branch": "main", "dirty": False}
    build_info.cache_clear()
    monkeypatch.delenv("CFBCOACH_VERSION")
    assert build_info()["version"] == "unknown"


def test_a_git_that_hangs_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def hangs(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired("git", 5)

    monkeypatch.setattr(subprocess, "run", hangs)
    monkeypatch.delenv("CFBCOACH_COMMIT", raising=False)
    assert build_info()["commit"] == "unknown"


def test_the_version_is_the_tags_major_and_the_commits_since(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def git_says(described: str | None, commits: str | None) -> None:
        answers = {"describe": described, "rev-list": commits}
        monkeypatch.setattr(module, "_git", lambda *args: answers.get(args[0]))
        build_info.cache_clear()

    git_says("v1.0-12-gabc1234", "99")
    assert build_info()["version"] == "1.12"
    git_says("v2.0-0-gabc1234", "99")  # on the tag itself
    assert build_info()["version"] == "2.0"
    git_says(None, "7")  # no tag yet
    assert build_info()["version"] == "0.7"
