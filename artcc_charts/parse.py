"""Turn the FAA's XML chart index and CSV airport files into one structure.

The steps, as main() in __main__.py calls them:

    read_index()                   metafile.xml  -> ChartIndex: airports with their charts
    read_airports()                apt.zip       -> each airport's center, and which have a tower
    read_airspace_classes()        cls_arsp.zip  -> each airport's airspace class
    read_overrides()               overrides.csv -> airports we move by hand
    sort_airports_into_centers()   all of these  -> SiteData, which the pages are written from

"Ident" always means the FAA identifier (DEN), and "icao" the ICAO code (KDEN), which small
airports do not have.
"""

from __future__ import annotations

import csv
import io
import lzma
import os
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
# A procedure's name and its revision, without what may follow: COPTER PRIDE TWO, CONT.1 gives PRIDE and TWO.
PROCEDURE_NAME = re.compile(rf"(?:COPTER )?(.+?) ({'|'.join(NUMBER_WORDS)}|[1-9])(?=[ ,]|$)")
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
    index_changed: int | None = None  # when the FAA last changed its chart index, in seconds since 1970


def read_index(path: Path) -> ChartIndex:
    """Read the FAA's XML chart index into airports, each with its charts in display order."""
    # The file is nested like this:
    # <digital_tpp cycle="2612" from_edate=... to_edate=...>
    #   <state_code ID="CO"> <city_name ID="DENVER">
    #     <airport_name ID="DENVER INTL" apt_ident="DEN" icao_ident="KDEN">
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
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise RuntimeError(f"the FAA's chart index cannot be read: {error}") from error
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
                for record in node.findall("record"):
                    chart = _read_chart(record, unknown)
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


def _read_chart(record: ET.Element, unknown: Counter) -> Chart | None:
    """Turn one XML record into a chart, or None if the chart has been withdrawn."""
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
    return Chart(chart_type, text("chart_name"), pdf, _procedure_code(chart_type, text("faanfd18")))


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


def add_missing_codes(airports: list[Airport]) -> None:
    """Form a short code for departures and arrivals that the FAA lists without one, such as DEN3 for DENVER THREE.

    Controllers type the revision as a digit. What comes before it follows two rules, tried in this order:
      1. A name of five letters is used as it is: BESSA TWO is BESSA2. In cycle 2613 this gives the FAA's
         own code for nearly all procedures that have both.
      2. A procedure named after an airport it serves gets that airport's identifier: DENVER THREE is DEN3,
         at every airport that has it. The FAA itself does this for most, but not all, such procedures.
    Other names get no code, because the FAA shortens them in ways that cannot be guessed. The FAA's own
    codes are never changed. The airports need their airspace class, which picks DEN among Denver's airports.
    """
    # Each procedure, by type, name and revision, with every page of it: (airport, chart).
    procedures: dict[tuple, list] = {}
    for airport in airports:
        for chart in airport.charts:
            match = PROCEDURE_NAME.match(chart.name) if chart.type in ("dp", "star") else None
            if match:
                name, number = match.groups()
                digit = number if number.isdigit() else str(NUMBER_WORDS.index(number) + 1)
                procedures.setdefault((chart.type, _plain(name), digit), []).append((airport, chart))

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


def read_overrides(path: Path) -> dict[str, str]:
    """Airports to move to another center: lines of 'airport,center'."""
    if not path.exists():
        return {}
    moves = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        # Anything after a # is a comment.
        line = line.split("#")[0].strip()
        if line:
            ident, comma, center = (part.strip().upper() for part in line.partition(","))
            if not ident or not comma:
                raise RuntimeError(f"{path.name}: write an airport, a comma and a center, not {line!r}")
            if center not in CENTERS:
                raise RuntimeError(f"{path.name}: {center} is not a center")
            moves[ident] = center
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
    add_missing_codes(list(index.airports.values()))
    for airports in centers.values():
        # Identifiers made of letters first, as on the ZDV site.
        # Class B first, then C, D and E, each in alphabetical order.
        airports.sort(key=lambda a: (a.airspace_class, a.ident[0].isdigit(), a.ident))
    return SiteData(index.cycle, index.start, index.end, centers,
                    sorted(excluded), sorted(unplaced), index.unknown_types, index.changed_pdfs,
                    sorted(set(overrides) - set(index.airports)))
