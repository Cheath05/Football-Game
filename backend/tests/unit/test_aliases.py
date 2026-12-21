"""What fans call the schools and conferences (data/config/world/aliases.yaml): every name belongs
to a real team or conference, the well-known ones are there, and the conferences API sends them."""

from pathlib import Path

import pytest
import yaml

from cfbcoach.defs.aliases import AliasesDef, load_aliases
from cfbcoach.defs.loader import DefinitionError, load_world, load_yaml


def test_every_alias_names_a_team_or_conference() -> None:
    aliases, world, nfl = load_aliases(), load_world(), load_world("nfl")
    teams = {t.key for t in (*world.fbs, *world.fcs)} | {t.key for t in nfl.teams}
    conferences = {c.key for c in world.conferences} | {c.key for c in nfl.conferences}
    assert set(aliases.teams) <= teams, set(aliases.teams) - teams
    assert set(aliases.conferences) <= conferences, set(aliases.conferences) - conferences
    assert set(aliases.conferences) == conferences  # every conference: the pickers search them


def test_the_well_known_names() -> None:
    aliases = load_aliases()
    osu = {key for key, names in aliases.teams.items() if "osu" in names}
    assert {"ohio-state", "oklahoma-state", "oregon-state"} <= osu
    assert "bama" in aliases.team("alabama")
    assert "b1g" in aliases.conference("big-ten")
    assert aliases.team("nowhere") == []
    assert {"chiefs", "kc"} <= set(aliases.team("kansas-city-chiefs"))
    assert "niners" in aliases.team("san-francisco-49ers")
    assert "pats" in aliases.team("new-england-patriots")
    assert "bucs" in aliases.team("tampa-bay-buccaneers")


def test_names_are_lower_case(tmp_path: Path) -> None:
    path = tmp_path / "aliases.yaml"
    path.write_text(yaml.safe_dump({"teams": {"alabama": ["Bama"]}, "conferences": {}}))
    with pytest.raises(DefinitionError, match="lower case"):
        load_yaml(path, AliasesDef)
