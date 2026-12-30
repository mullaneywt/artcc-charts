"""Turn the FAA's XML chart index and CSV airport files into one structure.

The steps, as main() in __main__.py calls them:

    read_index()                   metafile.xml  -> ChartIndex: airports with their charts
    read_airports()                apt.zip       -> each airport's center, and which have a tower
    read_runway_headings()         apt.zip       -> the true direction of the runways of each airport
    read_airspace_classes()        cls_arsp.zip  -> each airport's airspace class
    read_overrides()               overrides.csv -> airports we move by hand
    read_approach_controls()       atc.zip       -> the approach control of each airport, and their names
    read_approach_overrides()      approach-overrides.csv -> airports whose approach control we change by hand
    add_approach_controls()        puts the last two into SiteData
    read_navaids()                 nav.zip       -> VORs and other navaids, for the map
    read_fixes()                   fix.zip       -> fixes, for the map
    sort_airports_into_centers()   all of these  -> SiteData, which the pages are written from
    add_missing_codes()            forms a short code for procedures without one, such as DEN3. After directions.py

"Ident" always means the FAA identifier (DEN), and "icao" the ICAO code (KDEN), which small
airports do not have.
"""

from __future__ import annotations

import csv
import io
import lzma
import os
import math
import re
import stat
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .config import CENTER_FOR_OTHER_FAA_CODE, CENTERS, CHART_TYPES, EXCLUDED_FACILITIES
from .cycle import parse_faa_date
from .fetch import _open_cache_parent

# Lookups made from CHART_TYPES: display order by type, and type by FAA code.
# For example, TYPE_ORDER["star"] is 1, and TYPE_BY_FAA_CODE["ODP"] is "dp".
TYPE_ORDER = {code: index for index, (code, *_) in enumerate(CHART_TYPES)}
TYPE_BY_FAA_CODE = {faa: code for code, _, _, faa_codes in CHART_TYPES for faa in faa_codes}
# A plain PDF file name, with no folders or other characters. ASCII keeps \w to letters, digits and _.
# Not a name that starts with a dot, and not one that Windows takes for a device, such as CON.pdf or
# NUL.x.pdf: an offline copy saves each chart under its own name.
PDF_NAME = re.compile(r"(?!\.|(?:CON|PRN|AUX|NUL|COM\d|LPT\d)\.)[\w.-]+\.pdf", re.IGNORECASE | re.ASCII)
# An FAA identifier: capital letters and digits, such as DEN or 9V5.
IDENT = re.compile(r"[A-Z0-9]{2,5}")
# Characters that end a line or do not print. A build prints some FAA text, which must stay on its line.
UNPRINTABLE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
# The short code of a procedure, such as BAYLR6: up to six letters or digits, and the revision number.
PROCEDURE_CODE = re.compile(r"[A-Z0-9]{2,6}[0-9]")
# The revision number that ends a procedure's name, as a word or a digit: DENVER THREE, or DEVLN 1.
NUMBER_WORDS = ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")
# A procedure's name and its revision, without what may follow: BAYLR SIX (RNAV), CONT.1 gives BAYLR and SIX.
PROCEDURE_NAME = re.compile(rf"(.+?) ({'|'.join(NUMBER_WORDS)}|[1-9])(?=[ ,]|$)")
# How the name of an approach starts, such as ILS OR LOC or RNAV (GPS). No arrival or departure starts like this.
APPROACH_NAME = re.compile(r"(HI-|COPTER )?(ILS|LOC|LDA|GLS|RNAV \((GPS|RNP)\)|GPS|VOR|TACAN|NDB)\b")
DIAGRAM_NAME = "AIRPORT DIAGRAM"  # a few have more after it
# The FAA's number for an airport, which the PDFs of its own charts start with: 09077 at DEN, for 09077IL16L.PDF.
PDF_NUMBER = re.compile(r"[0-9]{5}")
AIRPORT_NUMBER = re.compile(r"[0-9]{1,5}")  # the same number in the index, without zeros in front
# The types whose PDFs start with the number of the airport itself. Airports share arrivals, minimums and the rest.
NUMBERED_TYPES = {"iap", "dp", "apd"}
# The code of an approach control: D01 for a TRACON, or COS for one in the tower of that airport.
APPROACH_CODE = re.compile(r"[A-Z0-9]{3}")
# What follows the place in the name of a TRACON: DENVER TRACON, SEATTLE-TACOMA APPROACH CONTROL.
TRACON_WORDS = re.compile(r"( LARGE| CONSOLIDATED)? (TRACON|APPROACH CONTROL)$")
# A runway as chart names write it: 07 or 16L. The FAA also lists water and grass ones, such as 04W.
DECIMAL = re.compile(r"-?[0-9]{1,3}(\.[0-9]+)?")  # degrees of latitude or longitude, such as -104.68680550
RUNWAY = re.compile(r"\d\d[LCR]?", re.ASCII)
# The identifier of a navaid or fix: DEN or BAYLR. A few are shorter or longer.
POINT_IDENT = re.compile(r"[A-Z0-9]{1,12}")
# Navaids that nobody navigates to: VOTs only test receivers, and some share the identifier of a real VOR nearby.
LEFT_OUT_NAVAIDS = {"VOT", "FAN MARKER"}
MAX_TEXT = 200  # characters. The longest name in the index is under half of this
MAX_CSV_BYTES = 50_000_000  # the FAA's airport file is about 10 MB
MAX_CSV_ROWS = 200_000  # the airport file has about 20,000 rows
MAX_XML_BYTES = 32_000_000  # the chart index is about 16 MB. Reading one takes about 50 times its size in memory


def _open_faa_file(path: Path):
    """Open a cached FAA file without following a replaced cache directory or file link."""
    try:
        parent_fd = _open_cache_parent(path, create=False)
        try:
            if parent_fd is None and path.is_symlink():
                raise OSError("cached FAA file is a link")
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            descriptor = os.open(path.name if parent_fd is not None else path, flags,
                                 **({"dir_fd": parent_fd} if parent_fd is not None else {}))
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise OSError("cached FAA file is not a regular file")
                return os.fdopen(descriptor, "rb")
            except BaseException:
                os.close(descriptor)
                raise
        finally:
            if parent_fd is not None:
                os.close(parent_fd)
    except OSError as error:
        raise RuntimeError(f"could not safely read cached FAA file {path.name}") from error


def clean(text: str | None) -> str:
    """Return FAA text as one line of ordinary characters, and not longer than a name can be."""
    return UNPRINTABLE.sub(" ", text or "").strip()[:MAX_TEXT]


@dataclass
class Chart:
    """One FAA chart: its type (a code from CHART_TYPES), name and PDF file name."""

    type: str  # such as "iap"
    name: str  # as the FAA writes it, such as "ILS OR LOC RWY 16L"
    pdf: str  # such as "09077IL16L.PDF"
    code: str = ""  # such as "BAYLR6" for BAYLR SIX. Only departures and arrivals have one, and not all of them
    direction: str = ""  # such as "NE": where an arrival comes from, or a departure goes. See directions.py
    is_misplaced: bool = False  # True if the FAA lists it under the wrong airport or type. See _is_misplaced


@dataclass
class Airport:
    """One airport with its charts and its airspace class, B to E."""

    ident: str  # the FAA identifier, such as "DEN"
    icao: str  # such as "KDEN", or empty if it has none
    name: str
    city: str
    state: str  # two letters
    charts: list[Chart] = field(default_factory=list)
    airspace_class: str = "E"  # decides the color, and the row: E goes under the ECHO button
    approach: str = ""  # its approach control, such as "D01", or empty if its center does that itself
    # Each runway's true direction, and where it starts: {"16L": [181, 340, 625]}. See read_runway_headings.
    headings: dict[str, list[int]] = field(default_factory=dict)


@dataclass
class Navaid:
    """A VOR, VORTAC, TACAN, DME or NDB, for the map."""

    ident: str  # such as "BJC". Not unique: some NDBs and VORs share one
    type: str  # as the FAA writes it, such as "VOR/DME"
    name: str  # such as "JEFFCO"
    signal: str  # such as "115.4 CH 101X"
    latitude: float  # degrees, north is positive
    longitude: float  # degrees, east is positive
    place: str  # such as "DENVER, CO"
    center: str  # the ARTCC, such as "ZDV". Sometimes a foreign one, or empty
    shut_down: bool = False


@dataclass
class Fix:
    """A fix, waypoint or intersection, for the map."""

    ident: str  # such as "BAYLR"
    latitude: float
    longitude: float
    center: str  # as for a navaid


@dataclass
class ChartIndex:
    """Everything read from the FAA's XML chart index."""

    cycle: str
    start: datetime
    end: datetime
    airports: dict[str, Airport]  # by identifier
    unknown_types: Counter  # FAA chart codes missing from CHART_TYPES, and how many charts have each
    changed_pdfs: set[str]  # PDFs the FAA marks as added or changed since the cycle before


@dataclass
class SiteData:
    """All the data the site is built from, with airports sorted into centers."""

    cycle: str
    start: datetime
    end: datetime
    centers: dict[str, list[Airport]]  # by center code, with airports in the order they are shown
    excluded: list[tuple[str, str]]  # (airport, facility) under one of EXCLUDED_FACILITIES
    unplaced: list[tuple[str, str]]  # (airport, FAA code) that match no center we know
    unknown_types: Counter  # copied from ChartIndex, like the next one
    changed_pdfs: set[str]
    unused_overrides: list[str]  # airports in overrides.csv that have no charts, so perhaps a typing mistake
    approach_names: dict[str, str] = field(default_factory=dict)  # such as {"D01": "Denver"}
    boundaries: dict[str, dict] = field(default_factory=dict)  # the area of each center. See boundaries.py
    # By center: how many of its airports lie outside its own area and inside that of another center. See boundaries.py.
    in_other_areas: dict[str, int] = field(default_factory=dict)
    aircraft: list[list] = field(default_factory=list)  # for the tools, as read_aircraft in aircraft.py returns them
    photos: dict[str, str] = field(default_factory=dict)  # their photos, from read_photos there
    navaids: list[Navaid] = field(default_factory=list)  # of the whole country, whatever centers the site has
    fixes: list[Fix] = field(default_factory=list)
    index_changed: int | None = None  # when the FAA last changed its chart index, in seconds since 1970


def read_index_xml(path: Path) -> ET.Element:
    """Read the FAA's XML chart index safely, and return its outermost element."""
    # The file is nested like this:
    # <digital_tpp cycle="2612" from_edate=... to_edate=...>
    #   <state_code ID="CO"> <city_name ID="DENVER">
    #     <airport_name ID="DENVER INTL" apt_ident="DEN" icao_ident="KDEN" alnum="9077">
    #       <record> <chart_code>IAP</chart_code> <chart_name>...</chart_name> <pdf_name>... </record>
    # The index has never declared a document type. One could define text that grows without end
    # when it is read, or that is taken from other files.
    # Read once, with a cap that also applies to a cached file returned by a 304 response.
    with _open_faa_file(path) as source:
        raw = source.read(MAX_XML_BYTES + 1)
    if len(raw) > MAX_XML_BYTES:
        raise RuntimeError("the FAA index is far larger than expected")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RuntimeError("the FAA index must be UTF-8 XML") from None
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise RuntimeError("the FAA index declares a document type, which it should not have")
    # An alternate declared encoding could make the XML parser see different markup.
    declaration = text.split("?>", 1)[0] if text.startswith("<?xml") else ""
    encoding = re.search(r"\bencoding\s*=\s*(['\"])(.*?)\1", declaration)
    if encoding and encoding.group(2).lower() != "utf-8":
        raise RuntimeError("the FAA index must be UTF-8 XML")
    try:
        return ET.fromstring(text)
    except ET.ParseError as error:
        raise RuntimeError(f"the FAA's chart index cannot be read: {error}") from error


def read_index(path: Path) -> ChartIndex:
    """Read the FAA's XML chart index into airports, each with its charts in display order."""
    root = read_index_xml(path)
    # The FAA has changed the capitalization of these attributes before.
    header = {key.lower(): clean(value) for key, value in root.attrib.items()}
    # The cycle becomes part of every chart's address.
    if not re.fullmatch(r"\d{4}", header.get("cycle", "")):
        raise RuntimeError("the FAA index does not name its cycle")
    airports: dict[str, Airport] = {}
    unknown: Counter = Counter()

    # findall looks only one level down. Looking at every level would read an airport once for each
    # state and city around it, so a small file with these nested inside themselves could take hours.
    for state in root.findall("state_code"):
        for city in state.findall("city_name"):
            for node in city.findall("airport_name"):
                ident = node.get("apt_ident", "").strip()
                # The identifier becomes part of links and a name in the data files, so refuse anything unusual.
                if not IDENT.fullmatch(ident):
                    continue
                icao = node.get("icao_ident", "").strip()
                # setdefault adds to the airport already there if the FAA lists it twice.
                airport = airports.setdefault(ident, Airport(
                    ident=ident,
                    icao=icao if IDENT.fullmatch(icao) else "",
                    name=clean(node.get("ID")),
                    city=clean(city.get("ID")),
                    state=clean(state.get("ID")),
                ))
                number = node.get("alnum", "").strip()
                for record in node.findall("record"):
                    chart = _read_chart(record, unknown, number)
                    if chart:
                        airport.charts.append(chart)

    for airport in airports.values():
        # Sorting keeps the FAA's own order among charts of the same type.
        airport.charts.sort(key=lambda chart: TYPE_ORDER[chart.type])
    try:
        cycle, start, end = header["cycle"], parse_faa_date(header["from_edate"]), parse_faa_date(header["to_edate"])
    except (KeyError, ValueError) as error:
        raise RuntimeError(f"the FAA's chart index has no usable cycle dates: {error}") from error
    return ChartIndex(
        cycle=cycle,
        start=start,
        end=end,
        airports={ident: a for ident, a in airports.items() if a.charts},
        unknown_types=unknown,
        # From every record: airports share some PDFs, and only one of them may be marked.
        changed_pdfs={(record.findtext("pdf_name") or "").strip() for record in root.iter("record")
                 if (record.findtext("useraction") or "").strip()},
    )


def _read_chart(record: ET.Element, unknown: Counter, number: str) -> Chart | None:
    """Turn one XML record into a chart, or None if the chart has been withdrawn. "number" is the airport's alnum."""
    def text(tag: str) -> str:
        """Return the text inside a tag, or an empty string if the tag is missing or empty."""
        return clean(record.findtext(tag))

    pdf = text("pdf_name")
    # Withdrawn charts stay in the index for a cycle, without a real PDF.
    if text("useraction").upper() == "D" or "DELETED" in pdf.upper():
        return None
    # The name becomes part of an address and a file name, so refuse anything unusual.
    if not PDF_NAME.fullmatch(pdf):
        return None
    code = text("chart_code").upper()
    if code not in TYPE_BY_FAA_CODE:
        unknown[code] += 1
    chart_type = TYPE_BY_FAA_CODE.get(code, "dau")
    name, filed = text("chart_name"), text("faanfd18")
    return Chart(chart_type, name, pdf, _procedure_code(chart_type, filed),
                 is_misplaced=_is_misplaced(chart_type, name, pdf, filed, number))


def _is_misplaced(chart_type: str, name: str, pdf: str, filed: str, number: str) -> bool:
    """True if a chart's own record shows that it belongs to another airport or another type.

    It takes a clear sign, and not only a name or number that is missing or written in a new way. So a new way of
    writing cannot stop the build (see MAX_MISPLACED_CHARTS in config.py). In cycle 2613, no chart has such a sign.
    """
    found = PDF_NUMBER.match(pdf)
    if chart_type in NUMBERED_TYPES and found and AIRPORT_NUMBER.fullmatch(number) and found[0] != number.zfill(5):
        return True
    looks_like = {
        "iap": bool(APPROACH_NAME.match(name)),
        "apd": name.startswith(DIAGRAM_NAME),
        # An arrival too, as both have a revision number. The number of a runway is not one.
        "dp": bool(PROCEDURE_NAME.match(name)) and " RWY" not in name,
    }
    if chart_type in ("dp", "star"):
        # The code is on one side of the dot for a departure, and on the other for an arrival. See _procedure_code.
        other = "star" if chart_type == "dp" else "dp"
        return looks_like["iap"] or looks_like["apd"] or bool(
            _procedure_code(other, filed) and not _procedure_code(chart_type, filed))
    return chart_type in looks_like and any(looks_like[other] for other in looks_like if other != chart_type)


def _procedure_code(chart_type: str, filed: str) -> str:
    """Return the short code of a departure or arrival, such as BAYLR6, or an empty string if it has none."""
    # The FAA writes the code and a fix with a dot between them, in the order they are flown:
    # BAYLR6.BAYLR for a departure, and AALLE.AALLE4 for an arrival. Charts print it the same way.
    # Some procedures, such as DENVER THREE, have none, on the printed chart either. See add_missing_codes.
    first, _, last = filed.partition(".")
    code = {"dp": first, "star": last}.get(chart_type, "")
    return code if PROCEDURE_CODE.fullmatch(code) else ""


def _plain(text: str) -> str:
    """Return a name as words of letters and digits only, so that O'HARE and OHARE are the same."""
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", text.upper().replace("'", "")).split())


def _digit(number: str) -> str:
    """Return the revision number of a procedure as a digit: 3 for THREE, and 1 for 1."""
    return number if number.isdigit() else str(NUMBER_WORDS.index(number) + 1)


def code_from_name(name: str) -> str:
    """Return the code that anyone would guess from a name: BAYLR6 for BAYLR SIX, but PLAINS2 for PLAINS TWO.

    Empty if the name has no revision. codeFromName in static/app.js makes the same one, for the Find chart
    box and to match the procedures in flight plans.
    """
    match = PROCEDURE_NAME.match(name)
    return _plain(match[1]).replace(" ", "") + _digit(match[2]) if match else ""


def add_missing_codes(airports: list[Airport]) -> None:
    """Form a short code for departures and arrivals that the FAA lists without one, such as DEN3 for DENVER THREE.

    Controllers type the revision as a digit. What comes before it follows two rules, tried in this order:
      1. A name of five letters is used as it is: BESSA TWO is BESSA2. In cycle 2613 this gives the FAA's
         own code for nearly all procedures that have both.
      2. A procedure named after an airport it serves gets that airport's identifier: DENVER THREE is DEN3,
         at every airport that has it. The FAA itself does this for most, but not all, such procedures.
    Other names get no code, because the FAA shortens them in ways that cannot be guessed. The FAA's own
    codes are never changed. The airports need their airspace class, which picks DEN among Denver's airports.

    Call it after add_directions in directions.py, which looks up routes by the FAA's codes, so that a code
    formed here can never find the route of another procedure.
    """
    # Each procedure, by type, name and revision, with every page of it: (airport, chart).
    procedures: dict[tuple, list] = {}
    for airport in airports:
        for chart in airport.charts:
            match = PROCEDURE_NAME.match(chart.name) if chart.type in ("dp", "star") else None
            if match:
                name, number = match.groups()
                # Without the COPTER that some names start with: COPTER PRIDE TWO is PRIDE2.
                key = (chart.type, _plain(name).removeprefix("COPTER "), _digit(number))
                procedures.setdefault(key, []).append((airport, chart))

    # The names of the procedures that would use an airport's identifier. With two, such as OCEANA and
    # APOLLO at NTU, neither gets it, because one code must not mean two procedures.
    names_by_ident: dict[str, set] = {}
    formed = []  # (identifier, digit, name, pages) of each procedure to name after an airport
    for (_, name, digit), pages in procedures.items():
        if any(chart.code for _, chart in pages):
            for _, chart in pages:
                names_by_ident.setdefault(chart.code[:-1], set()).add(name)
        elif re.fullmatch(r"[A-Z]{5}", name):
            for _, chart in pages:
                chart.code = name + digit
        else:
            named = {airport.ident: airport.airspace_class for airport, _ in pages
                     if name == _plain(airport.city) or f" {name} " in f" {_plain(airport.name)} "}
            # Of several airports, the one in the highest class of airspace, if there is only one.
            best = [ident for ident, letter in named.items() if letter == min(named.values())]
            for ident in best:
                names_by_ident.setdefault(ident, set()).add(name)
            if len(best) == 1:
                formed.append((best[0], digit, name, pages))
    for ident, digit, name, pages in formed:
        if names_by_ident[ident] == {name}:
            for _, chart in pages:
                chart.code = ident + digit


def read_csv(zip_path: Path, file_name: str, columns: list[str]) -> list[dict[str, str]]:
    """Read one CSV from an FAA zip, failing clearly if it is damaged or a needed column is gone."""
    try:
        with _open_faa_file(zip_path) as source, zipfile.ZipFile(source) as archive:
            # Find the file in the zip by name, whatever folder or capitals the FAA gave it.
            member = next((n for n in archive.namelist()
                           if n.rsplit("/", 1)[-1].upper() == file_name.upper()), None)
            if member is None:
                raise RuntimeError(f"{file_name} is missing from {zip_path.name}")
            # The zip's own list gives a size, but the packed data can hold more than the list says.
            # So the cap is applied again while unpacking, which stops at one byte over it.
            with archive.open(member) as packed:
                raw = packed.read(MAX_CSV_BYTES + 1)
        if len(raw) > MAX_CSV_BYTES:
            raise RuntimeError(f"{file_name} in {zip_path.name} is far larger than it has ever been")
    # What Python raises for a zip with damaged contents, or packed in a way it cannot read.
    except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, OSError, NotImplementedError, ValueError) as error:
        raise RuntimeError(f"{zip_path.name} is damaged and cannot be unpacked: {error}") from error
    # utf-8-sig drops the invisible mark some files start with, which would spoil the first name.
    # newline="" leaves line ends to the csv reader, which then accepts any kind, also inside a field.
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace"), newline=""))
    rows = []
    try:
        missing = set(columns) - set(reader.fieldnames or [])
        if missing:
            raise RuntimeError(f"{file_name} no longer has columns: {', '.join(sorted(missing))}")
        for row in reader:
            # A few bytes can stand for a row, and each row takes far more memory than that.
            if len(rows) >= MAX_CSV_ROWS:
                raise RuntimeError(f"{file_name} in {zip_path.name} has far more rows than it has ever had")
            rows.append({c: clean(row[c]) for c in columns})
    except csv.Error as error:
        raise RuntimeError(f"{file_name} in {zip_path.name} is not a readable CSV file: {error}") from error
    return rows


def read_airports(zip_path: Path) -> tuple[dict[str, str], set[str]]:
    """Return each airport's responsible center, and the airports with a control tower."""
    rows = read_csv(zip_path, "APT_BASE.csv",
                    ["ARPT_ID", "SITE_TYPE_CODE", "RESP_ARTCC_ID", "TWR_TYPE_CODE"])
    # Airports win over heliports and seaplane bases that share an identifier.
    # False sorts before True, so airports ("A") come last, and the last row wins below.
    rows.sort(key=lambda row: row["SITE_TYPE_CODE"] == "A")
    towered = {row["ARPT_ID"] for row in rows if row["TWR_TYPE_CODE"].startswith("ATCT")}
    return {row["ARPT_ID"]: row["RESP_ARTCC_ID"] for row in rows}, towered


def read_runway_headings(zip_path: Path) -> dict[str, dict[str, list[int]]]:
    """Return the true direction of each runway in degrees, and where it starts, by airport and runway.

    For example, {"DEN": {"07": [90, 0, 0], "16L": [181, 340, 625]}}. The second and third numbers say how far
    the runway starts to the east and north of the first one listed there, in tens of meters. They put
    parallel runways in the order in which they lie, and are left out if the FAA gives no position.

    METARs give the wind in true degrees too, but runway numbers are magnetic, which is 16 degrees off at ANC.
    Airports with a single runway are left out, because the site has nothing to choose there. The FAA does
    not list the direction of every runway.
    """
    headings: dict[str, dict[str, list[int]]] = {}
    origins: dict[str, tuple[float, float]] = {}  # where the first runway of each airport starts
    for row in read_csv(zip_path, "APT_RWY_END.csv", ["ARPT_ID", "SITE_TYPE_CODE", "RWY_END_ID", "TRUE_ALIGNMENT",
                                                          "LAT_DECIMAL", "LONG_DECIMAL"]):
        runway, degrees = row["RWY_END_ID"], row["TRUE_ALIGNMENT"]
        if row["SITE_TYPE_CODE"] == "A" and RUNWAY.fullmatch(runway) and re.fullmatch("[0-9]{1,3}", degrees):
            found = [int(degrees)]
            if DECIMAL.fullmatch(row["LAT_DECIMAL"]) and DECIMAL.fullmatch(row["LONG_DECIMAL"]):
                latitude, longitude = float(row["LAT_DECIMAL"]), float(row["LONG_DECIMAL"])
                south, west = origins.setdefault(row["ARPT_ID"], (latitude, longitude))
                # A degree of latitude is 111.32 km, and one of longitude gets shorter toward the poles.
                found += [round((longitude - west) * 11132 * math.cos(math.radians(south))), round((latitude - south) * 11132)]
            headings.setdefault(row["ARPT_ID"], {})[runway] = found
    return {ident: runways for ident, runways in headings.items() if len(runways) > 2}


def read_airspace_classes(zip_path: Path) -> dict[str, str]:
    """Return the airspace class, B, C or D, of each airport that has one."""
    letters = ["B", "C", "D"]
    columns = [f"CLASS_{letter}_AIRSPACE" for letter in letters]
    classes: dict[str, str] = {}
    for row in read_csv(zip_path, "CLS_ARSP.csv", ["ARPT_ID", *columns]):
        for letter, column in zip(letters, columns):
            if row[column].upper() == "Y":
                # If an airport has several rows, keep the highest class. "B" is less than "C", and so on.
                classes[row["ARPT_ID"]] = min(letter, classes.get(row["ARPT_ID"], "E"))
                break
    return classes


def read_approach_controls(zip_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Return the approach control of each airport that has one, and the name of each approach control.

    For example, {"DEN": "D01", "COS": "COS"} and {"D01": "Denver", "COS": "Colorado Springs"}.
    """
    rows = read_csv(zip_path, "ATC_BASE.csv", ["FACILITY_ID", "SITE_TYPE_CODE", "FACILITY_TYPE", "FACILITY_NAME",
                                               "CITY", "APCH_P_PROVIDER", "APCH_P_PROV_TYPE_CD"])
    # As in read_airports, airports come last and so win over heliports with the same identifier.
    rows.sort(key=lambda row: row["SITE_TYPE_CODE"] == "A")
    facilities = {row["FACILITY_ID"]: row for row in rows}
    controls, names = {}, {}
    for ident, row in facilities.items():
        code = row["APCH_P_PROVIDER"]
        # C is a center. The FAA also writes a sentence here for a few airports, mostly near Canada, and
        # such a text is not the code of any facility.
        if row["APCH_P_PROV_TYPE_CD"] == "C" or code not in facilities or not APPROACH_CODE.fullmatch(code):
            continue
        controls[ident] = code
        # A TRACON has a name of its own, such as DENVER TRACON. Any other approach control is in the
        # tower of an airport, and is named after the city.
        unit = facilities[code]
        name = TRACON_WORDS.sub("", unit["FACILITY_NAME"]) if unit["FACILITY_TYPE"] == "TRACON" else unit["CITY"]
        names[code] = name.title()
    return controls, names


def _position(row: dict[str, str]) -> tuple[float, float] | None:
    """Return the latitude and longitude of an airport, navaid or fix, or None if the FAA gives none that makes sense."""
    try:
        # Four decimals are about 11 meters, and keep the data file small.
        latitude, longitude = round(float(row["LAT_DECIMAL"]), 4), round(float(row["LONG_DECIMAL"]), 4)
    except ValueError:
        return None
    # A comparison with nan is always false, so this refuses that too.
    return (latitude, longitude) if abs(latitude) <= 90 and abs(longitude) <= 180 else None


def read_airport_places(zip_path: Path) -> dict[str, tuple[float, float]]:
    """Return where each airport is, for boundaries.py and directions.py."""
    rows = read_csv(zip_path, "APT_BASE.csv", ["ARPT_ID", "SITE_TYPE_CODE", "LAT_DECIMAL", "LONG_DECIMAL"])
    # As in read_airports, airports come last and so win over heliports with the same identifier.
    rows.sort(key=lambda row: row["SITE_TYPE_CODE"] == "A")
    return {row["ARPT_ID"]: place for row in rows if (place := _position(row))}


def read_navaids(zip_path: Path) -> list[Navaid]:
    """Return the VORs and other navaids, by identifier. VORs come before NDBs that share theirs."""
    navaids = []
    for row in read_csv(zip_path, "NAV_BASE.csv", ["NAV_ID", "NAV_TYPE", "NAV_STATUS", "NAME", "CITY", "STATE_CODE",
                                                   "LOW_ALT_ARTCC_ID", "LAT_DECIMAL", "LONG_DECIMAL", "CHAN", "FREQ"]):
        position = _position(row)
        if row["NAV_TYPE"] in LEFT_OUT_NAVAIDS or not position or not POINT_IDENT.fullmatch(row["NAV_ID"]):
            continue
        frequency = row["FREQ"]
        if frequency and "NDB" in row["NAV_TYPE"]:
            frequency += " kHz"
        elif frequency and "." not in frequency:
            frequency += ".0"  # the FAA writes 113 for 113.0
        signal = " ".join(filter(None, [frequency, row["CHAN"] and f"CH {row['CHAN']}"]))
        place = ", ".join(filter(None, [row["CITY"], row["STATE_CODE"]]))
        navaids.append(Navaid(row["NAV_ID"], row["NAV_TYPE"], row["NAME"], signal, *position, place,
                              row["LOW_ALT_ARTCC_ID"], row["NAV_STATUS"] == "SHUTDOWN"))
    # False sorts before True. The rest of the order only keeps it the same in every build.
    navaids.sort(key=lambda n: (n.ident, "VOR" not in n.type, n.shut_down, n.name, n.type))
    return navaids


def read_fixes(zip_path: Path) -> list[Fix]:
    """Return the fixes, waypoints and intersections, by identifier."""
    fixes = []
    for row in read_csv(zip_path, "FIX_BASE.csv", ["FIX_ID", "LAT_DECIMAL", "LONG_DECIMAL", "ARTCC_ID_LOW"]):
        position = _position(row)
        if position and POINT_IDENT.fullmatch(row["FIX_ID"]):
            fixes.append(Fix(row["FIX_ID"], *position, row["ARTCC_ID_LOW"]))
    fixes.sort(key=lambda fix: (fix.ident, fix.center))
    return fixes


def _read_pairs(path: Path, example: str) -> dict[str, str]:
    """Read one of our own files with lines of 'airport,code'. Anything after a # is a comment.

    The part after the first comma is returned as it was written.
    """
    if not path.exists():
        return {}
    pairs = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            ident, comma, code = (part.strip() for part in line.partition(","))
            if not ident or not comma:
                raise RuntimeError(f"{path.name}: write an airport, a comma and {example}, not {line!r}")
            pairs[ident.upper()] = code
    return pairs


def read_approach_overrides(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Airports to put under another approach control: lines of 'airport,approach control,name'.

    Returns the approach control of each airport, and the names. The name may be left out for an approach
    control that the FAA has too. For example, {"PUB": "PUB"} and {"PUB": "Pueblo"}.
    """
    controls, names = {}, {}
    for ident, rest in _read_pairs(path, "an approach control").items():
        code, _, name = (part.strip() for part in rest.partition(","))
        code = code.upper()
        if not APPROACH_CODE.fullmatch(code):
            raise RuntimeError(f"{path.name}: {code or 'nothing'} is not the code of an approach control, for {ident}")
        controls[ident] = code
        if name:
            names[code] = name
    return controls, names


def add_approach_controls(data: SiteData, controls: dict[str, str], names: dict[str, str],
                          overrides: tuple[dict[str, str], dict[str, str]]) -> list[str]:
    """Give each airport its approach control. Return the airports whose override could not be used.

    "overrides" is what read_approach_overrides returns. Its names win over the FAA's.
    """
    moves, own_names = overrides
    names = names | own_names
    airports = {airport.ident: airport for group in data.centers.values() for airport in group}
    # An override for an airport without charts, or to an approach control that has no name.
    unused = sorted(ident for ident, code in moves.items() if ident not in airports or code not in names)
    for ident, airport in airports.items():
        airport.approach = moves[ident] if ident in moves and ident not in unused else controls.get(ident, "")
    data.approach_names = names
    return unused


def read_overrides(path: Path) -> dict[str, str]:
    """Airports to move to another center: lines of 'airport,center'."""
    moves = {ident: center.upper() for ident, center in _read_pairs(path, "a center").items()}
    for center in moves.values():
        if center not in CENTERS:
            raise RuntimeError(f"{path.name}: {center} is not a center")
    return moves


def sort_airports_into_centers(index: ChartIndex, responsible: dict[str, str], towered: set[str],
                               classes: dict[str, str], overrides: dict[str, str]) -> SiteData:
    """Put each airport under its center, and list the airports that are left out."""
    centers: dict[str, list[Airport]] = {center: [] for center in CENTERS}
    excluded, unplaced = [], []
    for airport in index.airports.values():
        # Like the ZDV site, group a towered airport in Class E or G with Class D.
        airport.airspace_class = classes.get(airport.ident, "D" if airport.ident in towered else "E")
        # Our own overrides win over the FAA's center. Then swap codes that are not ARTCCs, such as ZAP.
        center = overrides.get(airport.ident) or responsible.get(airport.ident, "")
        center = CENTER_FOR_OTHER_FAA_CODE.get(center, center)
        if center in centers:
            centers[center].append(airport)
        elif center in EXCLUDED_FACILITIES:
            excluded.append((airport.ident, center))
        else:
            unplaced.append((airport.ident, center))
    for airports in centers.values():
        # Identifiers made of letters first, as on the ZDV site.
        # Class B first, then C, D and E, each in alphabetical order.
        airports.sort(key=lambda a: (a.airspace_class, a.ident[0].isdigit(), a.ident))
    return SiteData(index.cycle, index.start, index.end, centers,
                    sorted(excluded), sorted(unplaced), index.unknown_types, index.changed_pdfs,
                    sorted(set(overrides) - set(index.airports)))
