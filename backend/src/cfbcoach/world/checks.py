"""A world build's self-checks (world/build.py, world/nfl_checks.py): each PASS, FAIL or n/a."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool | None  # None: doesn't apply to this world
    detail: str

    @property
    def verdict(self) -> str:
        return {True: "PASS", False: "FAIL", None: "n/a "}[self.passed]
