"""What fans call the schools and conferences (data/config/world/aliases.yaml): "osu", "bama",
"b1g". The header's team search and the conference pickers match them as well as the names the
world's files give. Matching is the pages' (case, accents and punctuation ignored)."""

from functools import cache
from pathlib import Path

from pydantic import field_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.loader import load_yaml


class AliasesDef(DefModel):
    teams: dict[Slug, tuple[Label, ...]]  # team key -> what else it's called
    conferences: dict[Slug, tuple[Label, ...]]  # conference key -> the same

    @field_validator("teams", "conferences")
    @classmethod
    def _lower_case(cls, names: dict[str, tuple[str, ...]]) -> dict[str, tuple[str, ...]]:
        for key, found in names.items():
            for name in found:
                if name != name.lower():
                    raise ValueError(f"{key}: write {name!r} in lower case")
        return names

    def team(self, key: str) -> list[str]:
        return list(self.teams.get(key, ()))

    def conference(self, key: str) -> list[str]:
        return list(self.conferences.get(key, ()))


def load_aliases() -> AliasesDef:
    """data/config/world/aliases.yaml, read once per config folder. A folder without one (a
    test's small world) has no aliases: the names alone still find everything."""
    return _aliases(config_dir())


@cache
def _aliases(root: Path) -> AliasesDef:
    path = root / "world" / "aliases.yaml"
    if not path.exists():
        return AliasesDef(teams={}, conferences={})
    return load_yaml(path, AliasesDef)
