"""Work out which side of an airport each arrival comes from, and which side each departure leaves toward.

add_directions() is the way in. It gives a chart such as EEONS EIGHT at DEN the direction "E". The FAA does not
publish this, so it is measured along the routes that the FAA does publish:

    star.zip, dp.zip   The routes of arrivals and departures, as lists of points
    fix.zip, nav.zip   Where those points are
    apt.zip            Where the airports are

How: each route is followed outward from the airport, to where it crosses a circle of 40 NM around it. That
is about where approach control and the center hand traffic to each other. The compass direction of that
place, seen from the airport, is the answer. A route that ends before the circle counts where it ends.

A procedure gets no direction, instead of a guess, if
    it has no route, such as DENVER THREE, where controllers give headings (radar vectors)
    all its routes end close to the airport, as many obstacle departures do
    its routes leave on sides too far apart
    its routes bend to another side a little further out

Directions are true, not magnetic. With only eight of them, that seldom matters.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

from .parse import Fix, Navaid, SiteData, _procedure_code, read_airport_places, read_csv

# In nautical miles. The first circle decides the direction, and the second one only confirms it.
CIRCLE, OUTER_CIRCLE = 40, 60
# Also in nautical miles from the airport. A procedure needs a route that reaches the first distance. Of its
# other routes, those that end within the second one are left out, because they say little about where they lead.
MIN_LENGTH, MIN_OTHER_LENGTH = 25, 10
# A point further than this from the one before it is a mistake in the FAA's files, and is left out. In cycle 2613 they
# place GWYNN, a point just off San Diego, in the east of the country. The longest real leg is 321.
MAX_LEG = 600
MAX_SPREAD = 60  # degrees between the outermost routes of one procedure
MAX_BEND = 60  # degrees between the directions at the two circles
# No procedure comes near these. Far more would take the build hours, or all of the computer's memory.
MAX_ROUTES = 200  # of one procedure: its bodies times its transitions. The most is 80
MAX_POINTS = 500  # in all bodies and transitions of one procedure. The most is 150
MAX_SAME_NAME = 50  # fixes or navaids of one kind that share a name. The most is 4
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
EARTH_RADIUS = 3440  # nautical miles

# The file with the routes of each of our chart types, and its column with the procedure's code.
ROUTE_FILES = {"star": ("STAR_RTE.csv", "STAR_COMPUTER_CODE"), "dp": ("DP_RTE.csv", "DP_COMPUTER_CODE")}
# The kinds of point that are navaids. All other kinds are fixes. Both files use the same words.
NAVAID_TYPES = {"VORTAC", "VOR/DME", "VOR", "TACAN", "DME", "NDB", "NDB/DME"}
NUMBER = re.compile(r"[0-9]{1,6}")

Place = tuple[float, float]  # latitude and longitude, in degrees. South and west are negative
Point = tuple[str, str]  # the name of a point in a route, and its kind: ("EEONS", "RP") or ("DEN", "VOR/DME")


class Procedure:
    """The routes of one arrival or departure, each written from the airport outward."""

    def __init__(self):
        """Start without routes."""
        self.bodies: list[tuple[list[Point], set[str]]] = []  # the shared parts, each with the airports it serves
        self.transitions: list[list[Point]] = []  # the branches at the far end of the bodies

    def routes_for(self, ident: str) -> list[list[Point]]:
        """Return every complete route for one airport: its bodies, with each of the transitions that join them."""
        routes = []
        for body, airports in self.bodies:
            if airports and ident not in airports:
                continue
            joined = [(body.index(branch[0]), branch) for branch in self.transitions if branch[0] in body]
            routes += [body[:at] + branch for at, branch in joined]
            # Without a branch from its last point, the body is a route of its own.
            if not any(at == len(body) - 1 for at, _ in joined):
                routes.append(body)
        # A few procedures have only branches.
        return routes if self.bodies else self.transitions


# ---- Reading the files ----

def point_places(fixes: list[Fix], navaids: list[Navaid]) -> dict[Point, list[Place]]:
    """Return where each fix and navaid is. Several navaids can share a name, so each point has a list."""
    places = defaultdict(list)
    for fix in fixes:
        places[fix.ident, ""].append((fix.latitude, fix.longitude))
    for navaid in navaids:
        places[navaid.ident, navaid.type].append((navaid.latitude, navaid.longitude))
    for (ident, _), same in places.items():
        if len(same) > MAX_SAME_NAME:
            raise RuntimeError(f"{len(same)} fixes or navaids are called {ident}, far more than ever")
    return dict(places)


def read_procedures(zip_path: Path, chart_type: str) -> dict[str, Procedure]:
    """Return the routes of all arrivals ("star") or departures ("dp"), by short code, such as EEONS8."""
    file_name, code_column = ROUTE_FILES[chart_type]
    # Each row is one point. These columns tell the routes apart.
    names = [code_column, "ROUTE_PORTION_TYPE", "ROUTE_NAME", "BODY_SEQ", "TRANSITION_COMPUTER_CODE"]
    routes = defaultdict(list)
    for row in read_csv(zip_path, file_name, [*names, "POINT_SEQ", "POINT", "POINT_TYPE", "ARPT_RWY_ASSOC"]):
        # Procedures without a code of their own are all called NOT ASSIGNED.
        if _procedure_code(chart_type, row[code_column]) and NUMBER.fullmatch(row["POINT_SEQ"]):
            routes[tuple(row[name] for name in names)].append(row)
    procedures = defaultdict(Procedure)
    for (filed, portion, *_), rows in routes.items():
        # Points are listed in the order they are flown, which for arrivals is toward the airport.
        rows.sort(key=lambda row: int(row["POINT_SEQ"]), reverse=chart_type == "star")
        points = [(row["POINT"], row["POINT_TYPE"] if row["POINT_TYPE"] in NAVAID_TYPES else "") for row in rows]
        procedure = procedures[_procedure_code(chart_type, filed)]
        if portion == "BODY":
            # Such as "DEN/16L, DEN/16R, APA": airports, some with a runway.
            airports = {part.split("/")[0].strip() for row in rows for part in row["ARPT_RWY_ASSOC"].split(",")}
            procedure.bodies.append((points, airports - {""}))
        elif portion == "TRANSITION":
            procedure.transitions.append(points)
    for code, procedure in procedures.items():
        bodies = [points for points, _ in procedure.bodies]
        if len(bodies) * len(procedure.transitions) > MAX_ROUTES or sum(map(len, bodies + procedure.transitions)) > MAX_POINTS:
            raise RuntimeError(f"{file_name} has far more routes or points for {code} than any procedure has")
    return dict(procedures)


# ---- Measuring ----

def distance(a: Place, b: Place) -> float:
    """Return the distance between two places, in nautical miles."""
    (lat1, lon1), (lat2, lon2) = (map(math.radians, a), map(math.radians, b))
    part = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS * math.asin(min(1, math.sqrt(part)))


def bearing(a: Place, b: Place) -> float:
    """Return the true direction from one place to another, in degrees from 0 to 360."""
    (lat1, lon1), (lat2, lon2) = (map(math.radians, a), map(math.radians, b))
    east = math.sin(lon2 - lon1) * math.cos(lat2)
    north = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return math.degrees(math.atan2(east, north)) % 360


def crossing(airport: Place, route: list[Place], circle: float) -> Place:
    """Return where a route first crosses a circle around the airport, or its last point if it ends inside."""
    inside = None
    for place in route:
        if distance(airport, place) < circle:
            inside = place
            continue
        if inside is None:
            return place  # the route only starts out here, after radar vectors
        # Halve the leg again and again, keeping the half with the crossing. After 12 times it is well under
        # a mile long. The first line lets a leg cross the date line, as near Shemya: 181 instead of -179.
        place = (place[0], inside[1] + (place[1] - inside[1] + 180) % 360 - 180)
        for _ in range(12):
            middle = ((inside[0] + place[0]) / 2, (inside[1] + place[1]) / 2)
            if distance(airport, middle) < circle:
                inside = middle
            else:
                place = middle
        return place
    return route[-1]


def middle_and_spread(bearings: list[float]) -> tuple[float, float]:
    """Return the middle of some directions, and how many degrees they are apart. 350 and 10 give 0 and 20."""
    ordered = sorted(bearings)
    # The widest gap between neighbors, going around the compass, is the side without any routes.
    gaps = [((after - before) % 360, after) for before, after in zip(ordered, ordered[1:] + ordered[:1])]
    gap, first = max(gaps)
    # With a single direction, or only equal ones, there is no gap to measure.
    spread = 360 - gap if gap else 0
    return (first + spread / 2) % 360, spread


def direction_of(airport: Place, routes: list[list[Point]], places: dict[Point, list[Place]]) -> str:
    """Return the side of the airport that these routes serve, such as "NE", or "" if there is no clear one."""
    located, lengths = [], []
    for route in routes:
        found, last = [], airport
        for point in route:
            if point in places:
                # Of navaids that share a name, the one meant is the nearest to the point before it.
                nearest = min(places[point], key=lambda place: distance(last, place))
                if distance(last, nearest) <= MAX_LEG:
                    last = nearest
                    found.append(last)
        length = max((distance(airport, place) for place in found), default=0)
        if length >= MIN_OTHER_LENGTH:
            located.append(found)
            lengths.append(length)
    if not located or max(lengths) < MIN_LENGTH:
        return ""
    middle, spread = middle_and_spread([bearing(airport, crossing(airport, route, CIRCLE)) for route in located])
    further, _ = middle_and_spread([bearing(airport, crossing(airport, route, OUTER_CIRCLE)) for route in located])
    bend = abs((further - middle + 180) % 360 - 180)
    if spread > MAX_SPREAD or bend > MAX_BEND:
        return ""
    return COMPASS[round(middle / 45) % 8]


def add_directions(data: SiteData, files: dict[str, Path]) -> None:
    """Give the arrivals and departures of every airport their direction, where there is a clear one.

    "data" has the navaids and fixes already, and "files" is what fetch_cycle in fetch.py returns.
    """
    airport_places = read_airport_places(files["airports"])
    places = point_places(data.fixes, data.navaids)
    procedures = {"star": read_procedures(files["arrivals"], "star"), "dp": read_procedures(files["departures"], "dp")}
    for airports in data.centers.values():
        for airport in airports:
            if airport.ident not in airport_places:
                continue
            known: dict[tuple[str, str], str] = {}  # the pages of one chart share a code
            for chart in airport.charts:
                procedure = procedures.get(chart.type, {}).get(chart.code)
                if not procedure:
                    continue
                key = (chart.type, chart.code)
                if key not in known:
                    known[key] = direction_of(airport_places[airport.ident], procedure.routes_for(airport.ident), places)
                chart.direction = known[key]
