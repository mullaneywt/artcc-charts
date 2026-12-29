"""Read aircraft.csv, the list behind the aircraft lookup and the wake separation tool, and aircraft-photos.csv.

aircraft.csv is our own file, made from two FAA publications and kept by hand, because the FAA changes them
about once a year and one is only a PDF. MAINTAINING.md says how to update it. aircraft-photos.csv, also ours,
names the photo of each common aircraft on Wikimedia Commons.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

# The columns of aircraft.csv, in the order that static/aircraft.js reads them. The first two must be filled in.
COLUMNS = ["code", "names", "kind", "engines", "engine", "weight_class", "icao_wake", "cwt", "same_runway", "lahso",
           "approach", "approach_knots", "wingspan_ft", "length_ft", "takeoff_lb", "flights"]
# The columns that hold a number. The browser gets 0 for an empty one.
NUMBERS = {"engines", "approach_knots", "wingspan_ft", "length_ft", "takeoff_lb", "flights"}
# What some of the others may hold.
ALLOWED = {
    "code": re.compile(r"[A-Z0-9]{2,4}"),
    "cwt": re.compile(r"[A-I]?"),
    "approach": re.compile(r"[A-E]?"),
}


def _value(row: dict[str, str], column: str, where: str) -> object:
    """Return one part of a line as the browser gets it: names as a list, numbers as numbers, the rest as text."""
    text = (row[column] or "").strip()
    if column in ALLOWED and not ALLOWED[column].fullmatch(text):
        raise RuntimeError(f"{where}: {text!r} cannot be right for {column}")
    if column == "names":
        names = [name.strip() for name in text.split(";") if name.strip()]
        if not names:
            raise RuntimeError(f"{where}: an aircraft needs a name")
        return names
    if column in NUMBERS:
        try:
            number = float(text or 0)
        except ValueError:
            raise RuntimeError(f"{where}: {text!r} is not a number, for {column}") from None
        return int(number) if number == int(number) else number
    return text


def read_aircraft(path: Path) -> list[list]:
    """Read every aircraft, as lists in the order of COLUMNS. A mistake in the file stops the build, naming its line."""
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != COLUMNS:
            raise RuntimeError(f"{path.name}: the first line must be {','.join(COLUMNS)}")
        found: dict[str, list] = {}
        for row in reader:
            where = f"{path.name}, line {reader.line_num}"
            if None in row or None in row.values():
                raise RuntimeError(f"{where}: needs {len(COLUMNS)} parts with commas between them")
            aircraft = [_value(row, column, where) for column in COLUMNS]
            if aircraft[0] in found:
                raise RuntimeError(f"{where}: {aircraft[0]} is listed twice")
            found[aircraft[0]] = aircraft
    return list(found.values())


def read_photos(path: Path, codes: set[str]) -> dict[str, str]:
    """Read which photo on Wikimedia Commons shows each aircraft: {"B738": "Boeing 737-800.jpg", ...}.

    The site has only the names. The visitor's browser gets the photo and its credit from Commons. See photoOf
    in static/aircraft.js. "codes" are the aircraft we have, because a photo of another one is a typing mistake.
    """
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        if next(reader, None) != ["code", "file"]:
            raise RuntimeError(f"{path.name}: the first line must be code,file")
        found: dict[str, str] = {}
        for row in reader:
            where = f"{path.name}, line {reader.line_num}"
            if len(row) != 2:
                raise RuntimeError(f"{where}: needs 2 parts, with quotes around a file name that has commas")
            code, name = row
            if code not in codes or code in found:
                raise RuntimeError(f"{where}: {code!r} is not in aircraft.csv, or is listed twice")
            # Commons does not allow these signs in a name. "|" would also ask for a second file.
            if not re.fullmatch(r"[^|#<>\[\]{}\x00-\x1f]+\.(jpe?g|png)", name, re.IGNORECASE):
                raise RuntimeError(f"{where}: {name!r} is not the name of a photo, such as Example.jpg")
            found[code] = name
    return found
