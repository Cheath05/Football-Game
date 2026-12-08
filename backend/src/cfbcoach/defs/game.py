"""The game itself (data/config/game.yaml): its name, when a career starts and where the ratings
come from."""

from datetime import date

from cfbcoach.defs.common import DefModel, Label


class GameDef(DefModel):
    name: Label
    first_season: int  # the season a new career starts in
    career_start: date  # written in ISO 8601 ("2026-07-01")
    ratings_source: Label
