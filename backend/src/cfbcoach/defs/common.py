# Adapted from footsim backend/src/footsim/defs/common.py @124b08b
"""Shared building blocks for the game's definition files (data/config)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class DefModel(BaseModel):
    """Base for all definition models: immutable, and unknown keys are errors (catches typos)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


Unit = Annotated[float, Field(ge=0.0, le=1.0)]
SignedUnit = Annotated[float, Field(ge=-1.0, le=1.0)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
"""Text shown to the player: never blank."""
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
"""A content key such as "ohio-state": lower case, digits and single hyphens. Random streams and
references between files use these, never row ids."""
