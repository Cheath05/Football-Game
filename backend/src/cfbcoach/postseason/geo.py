"""Distances between places, for sending teams to bowls near home."""

import math

from cfbcoach.defs.postseason import Point

EARTH_RADIUS_MILES = 3958.8


def miles(a: Point, b: Point) -> float:
    """The great-circle distance between two (latitude, longitude) points, in miles."""
    lat1, lon1, lat2, lon2 = (math.radians(x) for x in (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(min(1.0, h)))
