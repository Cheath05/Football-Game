"""`cfbcoach info`: the build and where everything is."""

import pytest

from cfbcoach.cli import main
from cfbcoach.core.paths import config_dir, data_dir, saves_dir
from cfbcoach.persistence.database import create_database


def test_info(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["info"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("CFB Coach ")
    for folder in (config_dir(), data_dir(), saves_dir()):
        assert str(folder) in out
    assert "not built yet" in out
    assert "your own careers" not in out  # the tests' saves are a temporary folder


def test_info_sees_a_built_world(capsys: pytest.CaptureFixture[str]) -> None:
    create_database(data_dir() / "worlds" / "base-2026.sqlite").dispose()
    main(["info"])
    assert "(built)" in capsys.readouterr().out
