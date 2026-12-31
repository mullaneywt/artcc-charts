"""Check that the FAA's files, and the site's other sources, still look the way this site expects.

    python -m artcc_charts.check_formats

It gets one of each kind of file the site uses (the chart index, the airport, airspace, approach control,
boundary, navaid, fix and route files, and a chart PDF of each type) and compares them with the lists below. It takes the coming cycle's files
where the FAA has posted them, so a change is found before the site needs them, and otherwise the
current ones. Nothing is built or published.

check_others.py does the same for everything else the site relies on: VATSIM, the weather page, the maps and
the FAA's orders. This command runs it too.

A normal build has checks of its own (checks.py), which stop it when the data is unusable. This one
also finds quieter changes, which would leave the site up but with something missing: chart names
written another way, a new code, or charts that a page may no longer show.

.github/workflows/check-formats.yml runs this every day, and opens an issue if something changed.

When the site starts to use another FAA file, column or pattern in a name, add it here too:
a file in faa_files() in fetch.py, and what it must hold in the lists below.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from .boundaries import is_inside, read_boundaries
from .cache_cleanup import prune_old_cycles
from .check_others import NotReached, check_others, read_state, refuses_frames, saved_problems, write_state
from .config import CENTERS, CHART_BASE, CHART_TYPES
from .cycle import Cycle
from .directions import NAVAID_TYPES, direction_of, point_places, read_procedures
from .fetch import NotAtFAA, _open, download, faa_files, reject_wrong_file
from .parse import (IDENT, PDF_NAME, POINT_IDENT, TYPE_BY_FAA_CODE, _procedure_code, clean, read_airport_places, read_airports,
                    read_airspace_classes, read_approach_controls, read_csv, read_fixes, read_index, read_index_xml, read_navaids, read_runway_headings)

ROOT = Path(__file__).resolve().parent.parent

# ---- What the files must hold ----
# The numbers in the comments are the real ones in cycle 2613 (December 2026). The limits are well
# below them, because the numbers move a little every cycle.

# The parts of the chart index that parse.py reads: each element, and its attributes or inner elements.
INDEX_ATTRIBUTES = {
    "state_code": ["ID"],
    "city_name": ["ID"],
    "airport_name": ["ID", "apt_ident", "icao_ident", "alnum"],
}
RECORD_PARTS = ["chart_code", "chart_name", "useraction", "pdf_name", "faanfd18"]

# What the FAA marks a chart with: nothing, added, changed or deleted.
USER_ACTIONS = {"", "A", "C", "D"}

# The fewest charts of each of our types, in the whole country.
MIN_CHARTS = {
    "iap": 8000,  # 10,994
    "star": 2000,  # 3,040
    "dp": 2200,  # 3,253
    "apd": 600,  # 932
    "min": 3500,  # 5,385
    "hot": 150,  # 283
    "lah": 40,  # 84
}

# The patterns that static/app.js looks for in chart names, written exactly as they are there.
# A test compares the two files.
REVISION = r"\s(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|\d)(?=\s*(\(|,|$)|\sRWYS?\s)"
RUNWAY = r" RWYS? (\d+) ?([LCR](?:\/[LCR])*)?"
LATER_PAGE = r"^(.+), CONT\.(\d+)$"
APPROACH_KINDS = [r"CONVERGING", r"CAT I", r"\(RNP\)", r"^(HI-)?(RNAV \(GPS\)|GPS)", r"VISUAL",
                  r"^(HI-)?(ILS|LOC|LDA|GLS)", r"^(HI-)?(VOR|TACAN|NDB)", r"^PRM AAUP"]

# Which share of the charts of a type must have the pattern in their name.
# Each line is: our type, what the pattern is for, the pattern, and the smallest share.
NAME_PATTERNS = [
    ("iap", "a runway, such as RWY 16L", RUNWAY, 0.85),  # 0.94. The others are circling, such as VOR-A
    ("iap", "a kind of approach that the site knows", "|".join(APPROACH_KINDS), 0.95),  # 0.99
    # parse.py reads the revision too, to form codes such as DEN3 (PROCEDURE_NAME).
    ("star", "a revision number, such as FOUR", REVISION, 0.95),  # 1.00
    ("dp", "a revision number, such as FOUR", REVISION, 0.95),  # 0.99
    ("star", "a page number, such as CONT.1", LATER_PAGE, 0.20),  # 0.35
    ("dp", "a page number, such as CONT.1", LATER_PAGE, 0.12),  # 0.24
]
# Which share of departures and arrivals must have a short code, such as BAYLR6.
MIN_WITH_CODE = {"star": 0.90, "dp": 0.85}  # 1.00 and 0.94
MIN_WITH_ICAO = 0.60  # share of airports with an ICAO code such as KDEN. 0.75

# Degrees with decimals. South and west are negative.
DEGREES = r"-?[0-9]{1,3}(\.[0-9]+)?"
# A point in the route of an arrival or departure: a navaid, or a fix, of which the FAA has several kinds.
POINT_TYPE = "|".join(sorted(map(re.escape, NAVAID_TYPES))) + "|WP|RP|CN|MR|MW"

# The columns we read from each airport file, and the only values each may hold.
# Both files with routes have these. The FAA lists the points in the order they are flown.
ROUTE_COLUMNS = {
    "ROUTE_PORTION_TYPE": "BODY|TRANSITION",
    "ROUTE_NAME": ".*",
    "BODY_SEQ": "[0-9]*",
    "TRANSITION_COMPUTER_CODE": ".*",
    "POINT_SEQ": "[0-9]{1,6}",
    "POINT": "[A-Z0-9]{1,5}",
    "POINT_TYPE": POINT_TYPE,
    "ARPT_RWY_ASSOC": ".*",  # DEN/16L, DEN/16R, APA
}
CSV_FILES = {
    "airports": ("APT_BASE.csv", {
        "ARPT_ID": IDENT.pattern,
        "SITE_TYPE_CODE": "[ABCGHU]",  # airport, balloonport, seaplane base, gliderport, heliport, ultralight
        "RESP_ARTCC_ID": "[A-Z]{3,4}|",  # new codes are found by the build, if the airport has charts
        "TWR_TYPE_CODE": "NON-ATCT|ATCT(-.+)?",
        "LAT_DECIMAL": DEGREES,
        "LONG_DECIMAL": DEGREES,
    }),
    # In the same file from the FAA as the one above, so it has no download of its own.
    "runways": ("APT_RWY_END.csv", {
        "ARPT_ID": IDENT.pattern,
        "SITE_TYPE_CODE": "[ABCGHU]",
        "RWY_END_ID": ".+",  # 07 and 16L, but also H1 for a helipad and 04W for a water runway
        "TRUE_ALIGNMENT": "[0-9]{0,3}",  # true degrees, or empty
        "LAT_DECIMAL": r"(-?[0-9]{1,2}(\.[0-9]+)?)?",  # where the runway starts, or empty
        "LONG_DECIMAL": r"(-?[0-9]{1,3}(\.[0-9]+)?)?",
    }),
    "airspace": ("CLS_ARSP.csv", {
        "ARPT_ID": IDENT.pattern,
        "CLASS_B_AIRSPACE": "Y?",
        "CLASS_C_AIRSPACE": "Y?",
        "CLASS_D_AIRSPACE": "Y?",
    }),
    "control": ("ATC_BASE.csv", {
        "FACILITY_ID": IDENT.pattern,
        "SITE_TYPE_CODE": "[ABCGHU]?",  # as above, or empty for a TRACON or a center
        "FACILITY_TYPE": "NON-ATCT|ATCT(-.+)?|TRACON|ARTCC|CERAP",
        "FACILITY_NAME": ".+",
        "CITY": ".*",
        "APCH_P_PROVIDER": ".*",  # a code, but the FAA writes a sentence for a few
        "APCH_P_PROV_TYPE_CD": "[ACST]?",  # tower with approach control, center, something else, TRACON
    }),
    "boundaries": ("ARB_SEG.csv", {
        "LOCATION_ID": "[A-Z]{3,4}",
        "ALTITUDE": "HIGH|LOW|UNLIMITED",
        "TYPE": "ARTCC|CTA|FIR|CTA/FIR|UTA",  # we use only the first. The others are oceanic
        "POINT_SEQ": "[0-9]{1,6}",
        "LAT_DECIMAL": DEGREES,
        "LONG_DECIMAL": DEGREES,
    }),
    "navaids": ("NAV_BASE.csv", {
        "NAV_ID": POINT_IDENT.pattern,
        "NAV_TYPE": "VOR|VORTAC|VOR/DME|TACAN|DME|NDB|NDB/DME|MARINE NDB|VOT|FAN MARKER",
        "NAV_STATUS": "OPERATIONAL.*|SHUTDOWN",
        "NAME": ".+",
        "CITY": ".*",
        "STATE_CODE": "[A-Z]{0,2}",
        "LOW_ALT_ARTCC_ID": "[A-Z]{3,4}|",
        "LAT_DECIMAL": DEGREES,
        "LONG_DECIMAL": DEGREES,
        "CHAN": "[0-9]{1,3}[XY]|",
        "FREQ": "[0-9]{2,4}([.][0-9]+)?|",
    }),
    "fixes": ("FIX_BASE.csv", {
        "FIX_ID": POINT_IDENT.pattern,
        "LAT_DECIMAL": DEGREES,
        "LONG_DECIMAL": DEGREES,
        "ARTCC_ID_LOW": "[A-Z]{3,4}|",
    }),
    "arrivals": ("STAR_RTE.csv", {
        "STAR_COMPUTER_CODE": r"[A-Z0-9]+\.[A-Z0-9]+|NOT ASSIGNED",
        **ROUTE_COLUMNS,
    }),
    "departures": ("DP_RTE.csv", {
        "DP_COMPUTER_CODE": r"[A-Z0-9]+\.[A-Z0-9]+|NOT ASSIGNED",
        **ROUTE_COLUMNS,
    }),
}
MIN_TOWERED = 500  # airports with a control tower. 737
MIN_IN_CLASS = {"B": 25, "C": 80, "D": 350}  # airports of each airspace class. 37, 122 and 552
MIN_APPROACH_CONTROLS = 150  # approach controls that work at least one airport. 203
MIN_WITH_APPROACH_CONTROL = 1500  # airports that have one. 2,005
MIN_WITH_HEADINGS = 1200  # airports with two or more runways whose directions are known. 1,527
MIN_NAVAIDS = 900  # VORs and other navaids. 1,511. The FAA is shutting some down
MIN_FIXES = 50000  # 70,170
MIN_PROCEDURES = {"star": 500, "dp": 750}  # arrivals and departures with a route. 692 and 1,050
MIN_POINTS_FOUND = 0.97  # share of the points in their routes whose place is known. 1.00
MIN_MATCHED = 0.97  # share of airports with charts that are in the airport file. 1.00

# An airport whose facts do not change, to see that every file is still read the right way round.
KNOWN_AIRPORT, KNOWN_ICAO, KNOWN_CENTER, KNOWN_CLASS = "DEN", "KDEN", "ZDV", "B"
KNOWN_RUNWAY, KNOWN_HEADING = "16R", 181  # true degrees
KNOWN_APPROACH, KNOWN_APPROACH_NAME = "D01", "Denver"
# The Denver VOR and a fix west of it, with the place of each. The FAA may move one a little.
KNOWN_NAVAID, KNOWN_NAVAID_PLACE = "DEN", (39.81, -104.66)
KNOWN_FIX, KNOWN_FIX_PLACE = "BAYLR", (39.55, -105.62)

# One arrival and one departure at the known airport, by their codes without the revision number.
KNOWN_DIRECTIONS = [("star", "SSKII", "SW"), ("dp", "EEONS", "E")]

# The FAA posts the airport files about a month early, and the chart index one to three weeks early.
# A file still missing this long before its cycle starts is reported.
LATEST_POSTING = timedelta(days=5)
PDFS_TO_TRY = 3  # of each type. The FAA lists a few charts that it has not posted
MAX_EXAMPLES = 5  # how many odd values one message shows

FAA_FILES = "The FAA's files"  # what the last result is saved under, beside those of the sources in check_others.py

# How the command ends. Python itself ends with 1 after a crash, which must not pass for "all well".
FINE, CHANGED, NOT_REACHED = 0, 1, 3


def _examples(values) -> str:
    """List the most common of some odd values, such as: 'STR' (12), 'XYZ' (3)."""
    common = Counter(values).most_common(MAX_EXAMPLES + 1)
    text = ", ".join(f"{clean(value)!r} ({count})" for value, count in common[:MAX_EXAMPLES])
    return text + (" and others" if len(common) > MAX_EXAMPLES else "")


# ---- Getting the files ----

def is_late(now: datetime) -> bool:
    """True if the coming cycle is so close that a file that is missing or out of reach needs a look."""
    return now > Cycle.at(now).end - LATEST_POSTING


def get_files(now: datetime, cache: Path) -> tuple[dict[str, tuple[Cycle, Path]], list[str]]:
    """Get the newest one of each FAA file. Return the cycle and place of each, and what is wrong."""
    current = Cycle.at(now)
    coming = current.next
    files, found = {}, []
    for name, (url, path) in faa_files(coming, cache).items():
        cycle = coming
        try:
            try:
                download(url, path)
            except NotAtFAA:
                if is_late(now):
                    found.append(f"the FAA has not posted {url}, and its cycle starts {coming.start:%Y-%m-%d}. "
                                 "It may have moved")
                cycle = current
                url, path = faa_files(current, cache)[name]
                download(url, path)
        except NotAtFAA as error:  # the site was built from this one, so it was there before
            found.append(f"a file of the current cycle is gone: {error}")
            continue
        except RuntimeError as error:
            raise NotReached(str(error)) from error
        try:
            reject_wrong_file(path)
        except RuntimeError as error:
            found.append(f"{url} is not the kind of file it was: {error}")
            continue
        files[name] = (cycle, path)
    return files, found


# ---- The chart index ----

def check_index(path: Path, cycle: Cycle) -> list[str]:
    """List what changed in the FAA's XML chart index."""
    try:
        root, index = read_index_xml(path), read_index(path)
    except RuntimeError as error:
        return [str(error)]
    found = []
    if (index.cycle, index.start, index.end) != (cycle.id, cycle.start, cycle.end):
        found.append(f"the chart index of cycle {cycle.id} says it is cycle {index.cycle}, from "
                     f"{index.start:%Y-%m-%d %H:%MZ} to {index.end:%Y-%m-%d %H:%MZ}")
    found += _check_index_parts(root)
    found += _check_records(list(root.iter("record")))

    airports = index.airports.values()
    with_icao = sum(bool(airport.icao) for airport in airports)
    if with_icao < len(airports) * MIN_WITH_ICAO:
        found.append(f"only {with_icao} of {len(airports)} airports have an ICAO code, such as KDEN")
    # The build stops at this too (MAX_MISPLACED_CHARTS in config.py), but this check sees the coming cycle days before.
    misplaced = [f"{airport.ident} {chart.name}" for airport in airports for chart in airport.charts if chart.is_misplaced]
    if misplaced:
        found.append(f"charts that seem to belong to another airport or type: {_examples(misplaced)}. The site is not "
                     f"updated if a center has too many")
    known = index.airports.get(KNOWN_AIRPORT)
    if not known or known.icao != KNOWN_ICAO:
        found.append(f"the chart index has no airport {KNOWN_AIRPORT} with the ICAO code {KNOWN_ICAO}")
    return found


def _check_index_parts(root: ET.Element) -> list[str]:
    """List the elements and attributes that are missing, or no longer inside each other as before."""
    found = []
    # The same way down as read_index, which skips anything that is somewhere else.
    levels = {
        "state_code": root.findall("state_code"),
        "city_name": root.findall("state_code/city_name"),
        "airport_name": root.findall("state_code/city_name/airport_name"),
        "record": root.findall("state_code/city_name/airport_name/record"),
    }
    for tag, nodes in levels.items():
        everywhere = sum(1 for _ in root.iter(tag))
        if not nodes or len(nodes) != everywhere:
            found.append(f"the chart index has {everywhere} <{tag}> elements, {len(nodes)} of them where they belong")
        for name in INDEX_ATTRIBUTES.get(tag, []):
            without = sum(name not in node.attrib for node in nodes)
            if without:
                found.append(f"{without} of {len(nodes)} <{tag}> elements have no {name} attribute")
    for name in RECORD_PARTS:
        without = sum(record.find(name) is None for record in levels["record"])
        if without:
            found.append(f"{without} of {len(levels['record'])} charts have no <{name}>")
    odd = [ident for node in levels["airport_name"] if not IDENT.fullmatch(ident := node.get("apt_ident", "").strip())]
    if odd:
        found.append(f"airport identifiers of an unknown form, which the site leaves out: {_examples(odd)}")
    return found


def _check_records(records: list[ET.Element]) -> list[str]:
    """List what changed in the charts themselves: their codes, names and file names."""
    found = []

    def text(record: ET.Element, tag: str) -> str:
        """Return the text inside a tag, or an empty string."""
        return clean(record.findtext(tag))

    actions = [text(record, "useraction") for record in records]
    odd = [action for action in actions if action not in USER_ACTIONS]
    if odd:
        found.append(f"charts are marked in a new way in <useraction>: {_examples(odd)}")
    # Every cycle changes well over a thousand charts. An offline copy goes by these marks.
    if "C" not in actions:
        found.append("no chart is marked as changed (C) in <useraction>")

    # Withdrawn charts are left out, as in _read_chart in parse.py. They have no real PDF.
    records = [record for record in records if text(record, "useraction") != "D"]
    odd = [code for record in records if (code := text(record, "chart_code").upper()) not in TYPE_BY_FAA_CODE]
    if odd:
        found.append(f"unknown chart types in <chart_code>: {_examples(odd)}. Add them to CHART_TYPES in config.py")
    odd = [name for record in records if not PDF_NAME.fullmatch(name := text(record, "pdf_name"))
           and "DELETED" not in name.upper()]
    if odd:
        found.append(f"PDF names of an unknown form, which the site leaves out: {_examples(odd)}")

    # Our type -> the name and filed code of each chart. The notes for RNAV departures (DAU) have neither
    # a revision nor a code, but there are only a few.
    charts: dict[str, list[tuple[str, str]]] = {code: [] for code, *_ in CHART_TYPES}
    for record in records:
        charts[TYPE_BY_FAA_CODE.get(text(record, "chart_code").upper(), "dau")].append(
            (text(record, "chart_name"), text(record, "faanfd18")))
    for code, fewest in MIN_CHARTS.items():
        if len(charts[code]) < fewest:
            found.append(f"only {len(charts[code])} charts of type {code!r}, expected at least {fewest}")
    for code, what, pattern, share in NAME_PATTERNS:
        without = [name for name, _ in charts[code] if not re.search(pattern, name)]
        if charts[code] and len(without) > len(charts[code]) * (1 - share):
            found.append(f"{len(without)} of {len(charts[code])} names of type {code!r} do not have {what}, "
                         f"such as {_examples(without)}")
    for code, share in MIN_WITH_CODE.items():
        without = [filed for _, filed in charts[code] if not _procedure_code(code, filed)]
        if charts[code] and len(without) > len(charts[code]) * (1 - share):
            found.append(f"{len(without)} of {len(charts[code])} charts of type {code!r} have no short code that "
                         f"can be read in <faanfd18>, such as {_examples(without)}")
    return found


# ---- The airport, airspace and approach control files ----

def check_csv(name: str, path: Path) -> list[str]:
    """List the columns that are gone from an airport file, and the values we have not seen before."""
    file_name, columns = CSV_FILES[name]
    try:
        rows = read_csv(path, file_name, list(columns))
    except RuntimeError as error:
        return [str(error)]
    found = []
    for column, pattern in columns.items():
        odd = [row[column] for row in rows if not re.fullmatch(pattern, row[column])]
        if odd:
            found.append(f"new values in {column} of {file_name}: {_examples(odd)}")
    return found


def check_airports(path: Path, with_charts: set[str]) -> list[str]:
    """List what is wrong with the centers and towers read from the airport file."""
    centers, towered = read_airports(path)
    found = []
    gone = sorted(set(CENTERS) - set(centers.values()))
    if gone:
        found.append(f"no airport is under {', '.join(gone)} in the airport file")
    if len(towered) < MIN_TOWERED:
        found.append(f"only {len(towered)} airports have a control tower, expected at least {MIN_TOWERED}")
    if centers.get(KNOWN_AIRPORT) != KNOWN_CENTER or KNOWN_AIRPORT not in towered:
        found.append(f"the airport file does not have {KNOWN_AIRPORT} under {KNOWN_CENTER} with a control tower")
    # The two files must write identifiers the same way, or no airport finds its center.
    unmatched = sorted(with_charts - set(centers))
    if len(unmatched) > len(with_charts) * (1 - MIN_MATCHED):
        found.append(f"{len(unmatched)} of {len(with_charts)} airports with charts are not in the airport file, "
                     f"such as {', '.join(unmatched[:MAX_EXAMPLES])}")
    return found


def check_runway_headings(path: Path) -> list[str]:
    """List what is wrong with the directions of runways. Without them the session window ignores the wind."""
    headings = read_runway_headings(path)
    found = []
    if len(headings) < MIN_WITH_HEADINGS:
        found.append(f"only {len(headings)} airports have runway directions, expected at least {MIN_WITH_HEADINGS}")
    # Within a few degrees, because the FAA measures runways again now and then.
    if abs(headings.get(KNOWN_AIRPORT, {}).get(KNOWN_RUNWAY, [0])[0] - KNOWN_HEADING) > 3:
        found.append(f"the airport file does not have runway {KNOWN_RUNWAY} at {KNOWN_AIRPORT} pointing to {KNOWN_HEADING} degrees")
    # The first runway listed is the origin, so every place is 0, 0 or missing if positions can no longer be read.
    if not any(any(place) for runways in headings.values() for _, *place in runways.values()):
        found.append("the airport file has no positions of runways that can be read")
    return found


def check_airspace(path: Path) -> list[str]:
    """List what is wrong with the airspace classes read from the airspace file."""
    classes = read_airspace_classes(path)
    counts = Counter(classes.values())
    found = [f"only {counts[letter]} Class {letter} airports, expected at least {fewest}"
             for letter, fewest in MIN_IN_CLASS.items() if counts[letter] < fewest]
    if classes.get(KNOWN_AIRPORT) != KNOWN_CLASS:
        found.append(f"the airspace file does not have {KNOWN_AIRPORT} in Class {KNOWN_CLASS}")
    return found


def check_approach_controls(path: Path) -> list[str]:
    """List what is wrong with the approach controls. Without them the session window offers fewer positions."""
    controls, names = read_approach_controls(path)
    found = []
    if len(names) < MIN_APPROACH_CONTROLS:
        found.append(f"only {len(names)} approach controls, expected at least {MIN_APPROACH_CONTROLS}")
    if len(controls) < MIN_WITH_APPROACH_CONTROL:
        found.append(f"only {len(controls)} airports have an approach control, expected at least {MIN_WITH_APPROACH_CONTROL}")
    if controls.get(KNOWN_AIRPORT) != KNOWN_APPROACH or names.get(KNOWN_APPROACH) != KNOWN_APPROACH_NAME:
        found.append(f"the approach control file does not have {KNOWN_AIRPORT} under {KNOWN_APPROACH}, "
                     f"with the name {KNOWN_APPROACH_NAME}")
    return found


def check_boundaries(path: Path, airports: Path) -> list[str]:
    """List what is wrong with the areas of the centers. Without them no airport shows its inbound and departing aircraft."""
    areas = read_boundaries(path)
    found = []
    if gone := sorted(set(CENTERS) - set(areas)):
        found.append(f"the boundary file has no boundary for {', '.join(gone)}")
    place = read_airport_places(airports).get(KNOWN_AIRPORT)
    # Inside its own center and no other, or the outlines are not what they were.
    inside = sorted(center for center, outlines in areas.items() if place and is_inside(place, outlines))
    if inside != [KNOWN_CENTER]:
        found.append(f"by the boundary file, {KNOWN_AIRPORT} is in {', '.join(inside) or 'no center'}, expected {KNOWN_CENTER}")
    return found


def check_directions(files: dict[str, Path]) -> list[str]:
    """List what is wrong with the routes of arrivals and departures. Without them their charts show no direction."""
    places = point_places(read_fixes(files["fixes"]), read_navaids(files["navaids"]))
    airport = read_airport_places(files["airports"]).get(KNOWN_AIRPORT)
    found = [] if airport else [f"the airport file does not say where {KNOWN_AIRPORT} is"]
    for chart_type, name in (("star", "arrivals"), ("dp", "departures")):
        procedures = read_procedures(files[name], chart_type)
        if len(procedures) < MIN_PROCEDURES[chart_type]:
            found.append(f"only {len(procedures)} {name} have a route, expected at least {MIN_PROCEDURES[chart_type]}")
        points = {point for procedure in procedures.values()
                  for route in (*(body for body, _ in procedure.bodies), *procedure.transitions) for point in route}
        unknown = sorted(name for name, kind in points if (name, kind) not in places)
        if len(unknown) > len(points) * (1 - MIN_POINTS_FOUND):
            found.append(f"{len(unknown)} of {len(points)} points in the routes of {name} are not in the files of fixes "
                         f"and navaids, such as {', '.join(unknown[:MAX_EXAMPLES])}")
        for known_type, start, direction in KNOWN_DIRECTIONS:
            if known_type != chart_type or not airport:
                continue
            # Withdrawn one day, so only a direction that is wrong counts, not a procedure that is gone.
            for code, procedure in procedures.items():
                if code[:-1] == start and (routes := procedure.routes_for(KNOWN_AIRPORT)):
                    now = direction_of(airport, routes, places)
                    if now != direction:
                        found.append(f"{code} at {KNOWN_AIRPORT} has the direction {now or 'none'}, expected {direction}")
    return found


def _is_near(point, place: tuple[float, float]) -> bool:
    """True if a navaid or fix is within about 10 miles of a place."""
    return abs(point.latitude - place[0]) < 0.15 and abs(point.longitude - place[1]) < 0.15


def check_navaids(path: Path) -> list[str]:
    """List what is wrong with the navaids. Without them the map finds only fixes."""
    navaids = read_navaids(path)
    found = []
    if len(navaids) < MIN_NAVAIDS:
        found.append(f"only {len(navaids)} navaids, expected at least {MIN_NAVAIDS}")
    if not any(n.ident == KNOWN_NAVAID and "VOR" in n.type and _is_near(n, KNOWN_NAVAID_PLACE) for n in navaids):
        found.append(f"the navaid file does not have the VOR {KNOWN_NAVAID} in its place")
    return found


def check_fixes(path: Path) -> list[str]:
    """List what is wrong with the fixes. Without them the map finds only navaids."""
    fixes = read_fixes(path)
    found = []
    if len(fixes) < MIN_FIXES:
        found.append(f"only {len(fixes)} fixes, expected at least {MIN_FIXES}")
    if not any(fix.ident == KNOWN_FIX and _is_near(fix, KNOWN_FIX_PLACE) for fix in fixes):
        found.append(f"the fix file does not have {KNOWN_FIX} in its place")
    return found


# ---- The chart PDFs ----

def check_pdf(url: str) -> str:
    """Open one chart the way a page does, and return what is wrong with it, or an empty string."""
    try:
        with _open(url) as response:
            start = response.read(5)  # enough to tell, and the rest is not downloaded
            headers, address = response.headers, response.url
    except urllib.error.HTTPError as error:
        # 404 and the like are an answer. 500 and up only mean that the server has a problem.
        if error.code >= 500:
            raise NotReached(f"{url}: {error}") from error
        return f"does not open: {error}"
    except (OSError, HTTPException) as error:
        raise NotReached(f"{url}: {error}") from error
    if start != b"%PDF-" or "pdf" not in headers.get("Content-Type", "").lower():
        return "is not a PDF"
    # The pages allow charts from this one server only. See _add_policy in render.py.
    if urlsplit(address).netloc != urlsplit(url).netloc:
        return f"was moved to {urlsplit(address).netloc}, from which the pages may not load anything"
    # With any of these, a browser refuses to show the chart inside a page, or saves it as a file.
    if refuses_frames(headers):
        return "may no longer be shown inside a page of another website"
    if headers.get("Content-Disposition", "").lower().startswith("attachment"):
        return "is sent as a download, so a page cannot show it"
    return ""


def check_pdfs(path: Path, cycle: Cycle) -> list[str]:
    """Open a chart of each type. A type is fine if one of the first few works."""
    airports = read_index(path).airports
    # The known airport first, because it has nearly every type.
    ordered = sorted(airports.values(), key=lambda airport: airport.ident != KNOWN_AIRPORT)
    found = []
    for code in MIN_CHARTS:
        names = dict.fromkeys(chart.pdf for airport in ordered for chart in airport.charts if chart.type == code)
        wrong = []
        for name in list(names)[:PDFS_TO_TRY]:
            problem = check_pdf(CHART_BASE.format(cycle=cycle.id) + name)
            if not problem:
                break
            wrong.append(f"{name} {problem}")
        else:
            if wrong:
                found.append(f"no chart of type {code!r} works: {'; '.join(wrong)}")
    return found


# ---- All of it ----

def check_all(now: datetime, cache: Path) -> list[str]:
    """Check every kind of FAA file and list what changed. Raises NotReached if the FAA does not answer."""
    files, found = get_files(now, cache)
    for name, (cycle, path) in files.items():
        print(f"Checking {path.name} of cycle {cycle.id}")
    with_charts: set[str] = set()
    if "metafile" in files:
        cycle, path = files["metafile"]
        found += check_index(path, cycle)
        try:
            with_charts = set(read_index(path).airports)
        except RuntimeError:
            pass  # in the list already
    if "airports" in files:
        files["runways"] = files["airports"]
    # What an airport file means is only looked at once its columns are right.
    for name, check in (("airports", lambda path: check_airports(path, with_charts)), ("runways", check_runway_headings),
                        ("airspace", check_airspace),
                        ("control", check_approach_controls), ("navaids", check_navaids), ("fixes", check_fixes),
                        ("boundaries", lambda path: check_boundaries(path, files["airports"][1]))):
        if name in files and (name != "boundaries" or "airports" in files):
            path = files[name][1]
            odd = check_csv(name, path)
            found += odd
            try:
                found += check(path)
            except RuntimeError as error:
                if str(error) not in odd:
                    found.append(str(error))
    found += [text for name in ("arrivals", "departures") if name in files for text in check_csv(name, files[name][1])]
    # The routes only mean something together with the places of their points.
    if {"airports", "navaids", "fixes", "arrivals", "departures"} <= set(files):
        try:
            found += check_directions({name: path for name, (_, path) in files.items()})
        except RuntimeError as error:
            if str(error) not in found:
                found.append(str(error))
    try:
        if with_charts:
            cycle, path = files["metafile"]
            found += check_pdfs(path, cycle)
    except NotReached:
        if not found:
            raise
    return found


def main() -> int:
    """Run the check, print what changed, and return FINE, CHANGED or NOT_REACHED."""
    parser = argparse.ArgumentParser(prog="artcc_charts.check_formats",
                                     description="Check that the FAA's files and the other sources still look the way this site expects.")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--report", type=Path, help="also write what changed to this file, one line each")
    args = parser.parse_args()
    now, cache = datetime.now(timezone.utc), args.cache.resolve()
    state = read_state(cache)
    not_reached = ""
    try:
        found = check_all(now, cache)
    except NotReached as error:
        # Usually over by the next day. Shortly before a new cycle there may be no next day, and a
        # server that moved for good would also end up here.
        if is_late(now):
            found = [f"the FAA's server could not be reached, and a new cycle starts {Cycle.at(now).end:%Y-%m-%d}: {error}"]
        else:
            not_reached = clean(str(error))
            # What was wrong before still counts, so that an issue about it stays as it is.
            found = saved_problems(state.get(FAA_FILES, {}))
    if not not_reached:
        state[FAA_FILES] = {"found": found}
        prune_old_cycles(cache, {Cycle.at(now).id, Cycle.at(now).next.id})
    # Not +=, which would also change the list in state.
    found = found + check_others(now, state)
    write_state(cache, state)
    # Some of this is text from other websites, so each message is kept to one printable line.
    found = [" ".join("".join(c if c.isprintable() else " " for c in text).split()) for text in found]
    if args.report:
        args.report.write_text("".join(f"{text}\n" for text in found), encoding="utf-8")
    if not_reached:
        print(f"NOT CHECKED. The FAA's server could not be reached: {not_reached}", file=sys.stderr)
    if found:
        print("CHANGED. The site's sources are not as expected:", *found, sep="\n  ", file=sys.stderr)
        return CHANGED
    if not_reached:
        return NOT_REACHED
    print("Fine. The sources that answered have everything the site expects.")
    return FINE


if __name__ == "__main__":
    sys.exit(main())
