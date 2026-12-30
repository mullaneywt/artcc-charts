"""Work out the area of each center, to tell which aircraft are inside it.

The browser needs this for the inbound and departing aircraft in the airport row ("Inbound and departing aircraft" in
static/app.js).
It comes from two FAA files:

    arb.zip   The boundaries of the centers, as lists of points
    apt.zip   Where each airport is

add_boundaries() puts this into SiteData for each center, and render.py writes it for the browser:

    {"areas": [[[41.0, -109.05], ...], ...], "places": {"PHL": [39.872, -75.241], ...}, "outside": ["PHL", ...]}

"areas" has one or two outlines, because a few centers have another boundary at high altitudes than at
low ones. An aircraft inside either is in the center. "places" has where each airport of the center is, to tell
which aircraft are on the ground there. "outside" names the airports that the FAA gives to a center although they
lie outside its boundary, such as PHL, which is under ZNY. Aircraft to those also count when they are close to the
airport.
"""

from __future__ import annotations

import re
from pathlib import Path

from .config import CENTERS
from .parse import SiteData, read_airport_places, read_csv

DEGREES = re.compile(r"-?[0-9]{1,3}(\.[0-9]+)?", re.ASCII)
MIN_POINTS = 4  # an outline with fewer is not a real one. ZDV has 32
MAX_POINTS = 2000  # of one center, in all of its outlines. ZHU has the most, 240. Far more would take minutes to work through
DECIMALS = 4  # of a degree, which is about 11 meters


def _place(row: dict[str, str], file_name: str) -> tuple[float, float]:
    """Return the latitude and longitude in a row. North and east are positive."""
    latitude, longitude = row["LAT_DECIMAL"], row["LONG_DECIMAL"]
    if not DEGREES.fullmatch(latitude) or not DEGREES.fullmatch(longitude) \
            or abs(float(latitude)) > 90 or abs(float(longitude)) > 180:
        raise RuntimeError(f"{file_name} has a place that cannot be read: {latitude!r}, {longitude!r}")
    return round(float(latitude), DECIMALS), round(float(longitude), DECIMALS)


def read_boundaries(zip_path: Path) -> dict[str, list[list[tuple[float, float]]]]:
    """Return the outlines of each center, such as {"ZDV": [[(41.0, -109.05), ...]]}. The last point joins the first."""
    file_name = "ARB_SEG.csv"
    points: dict[tuple[str, str], list[tuple[int, tuple[float, float]]]] = {}
    for row in read_csv(zip_path, file_name, ["LOCATION_ID", "ALTITUDE", "TYPE", "POINT_SEQ", "LAT_DECIMAL", "LONG_DECIMAL"]):
        # The FAA also lists oceanic areas there, whose TYPE is CTA or FIR. Aircraft to SFO are not in ZOA halfway to Hawaii.
        if row["TYPE"] != "ARTCC" or row["LOCATION_ID"] not in CENTERS:
            continue
        if not re.fullmatch("[0-9]{1,6}", row["POINT_SEQ"], re.ASCII):
            raise RuntimeError(f"{file_name} has points without an order")
        points.setdefault((row["LOCATION_ID"], row["ALTITUDE"]), []).append((int(row["POINT_SEQ"]), _place(row, file_name)))
    for center in {center for center, _ in points}:
        if (count := sum(len(numbered) for (other, _), numbered in points.items() if other == center)) > MAX_POINTS:
            raise RuntimeError(f"{file_name} has {count} points for the boundary of {center}, far more than ever")
    areas: dict[str, list[list[tuple[float, float]]]] = {}
    for (center, _), numbered in sorted(points.items()):
        outline = _join_across_180([place for _, place in sorted(numbered)])
        if len(outline) < MIN_POINTS:
            raise RuntimeError(f"{file_name} has only {len(outline)} points for a boundary of {center}")
        # At most centers, the high and low boundaries are the same.
        if outline not in areas.setdefault(center, []):
            areas[center].append(outline)
    return areas


def _join_across_180(outline: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Keep an outline in one piece where it crosses 180 degrees, as ZAN's does: after -179 comes -181, not 179."""
    joined: list[tuple[float, float]] = []
    for latitude, longitude in outline:
        if joined:
            while longitude - joined[-1][1] > 180:
                longitude -= 360
            while longitude - joined[-1][1] < -180:
                longitude += 360
        joined.append((latitude, round(longitude, DECIMALS)))
    return joined


def is_inside(place: tuple[float, float], areas: list[list[tuple[float, float]]]) -> bool:
    """True if a place is inside any of the outlines. isInArea in static/app.js does the same."""
    # A line drawn from a place inside an outline to far away crosses it an odd number of times.
    latitude, longitude = place
    for outline in areas:
        for shift in (0, 360, -360):  # see _join_across_180
            crossings = 0
            for (lat1, lon1), (lat2, lon2) in zip(outline, outline[-1:] + outline[:-1]):
                if (lat1 > latitude) != (lat2 > latitude) \
                        and longitude + shift < (lon2 - lon1) * (latitude - lat1) / (lat2 - lat1) + lon1:
                    crossings += 1
            if crossings % 2:
                return True
    return False


def add_boundaries(data: SiteData, boundaries: Path, airports: Path) -> None:
    """Give each center its areas, the places of its airports, and which of those lie outside the areas.

    A center that is missing from the FAA's file gets nothing. The daily check in check_formats.py reports it.
    Also counts the airports that lie in the area of another center, for the checks (see MAX_IN_OTHER_AREAS in config.py).
    """
    areas, places = read_boundaries(boundaries), read_airport_places(airports)
    data.boundaries, data.in_other_areas = {}, {}
    for center, group in data.centers.items():
        if center in areas:
            own = {airport.ident: places[airport.ident] for airport in group if airport.ident in places}
            outside = [ident for ident, place in own.items() if not is_inside(place, areas[center])]
            data.boundaries[center] = {"areas": areas[center], "places": own, "outside": outside}
            others = [outline for other, outlines in areas.items() if other != center for outline in outlines]
            data.in_other_areas[center] = sum(is_inside(own[ident], others) for ident in outside)
