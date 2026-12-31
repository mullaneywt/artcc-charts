"""Check the sources that are not one of the FAA's cycle files: VATSIM, the weather page, the maps and the FAA's orders.

    python -m artcc_charts.check_formats

That command (check_formats.py) checks the FAA's files, and then calls check_others() here. There are three kinds:

    Read by the visitor's browser   VATSIM's METARs and list of aircraft. A browser gets them only while VATSIM
                                    allows every website to read them, so that permission is checked too
    Shown by the visitor's browser  The weather page behind the windsock, the pictures of each map, and the photos
                                    of aircraft from Wikimedia Commons
    Copied into this site by hand   The FAA orders and database behind the aircraft and wake tools. Nothing
                                    breaks when a new edition comes out, but ours is then out of date

Every source gets one request (Commons one for every 50 photos), daily or weekly (see SOURCES). One that does not answer is tried again the next
day, and reported only after OUTAGE_DAYS. To know that, other-sources.json in the cache folder keeps, for each
source, when it was last fine, since when it has not answered, and what was wrong with it. Delete that file to
have everything asked again.

When the site starts to use another source, add a check for it here, and a line in SOURCES.
"""

from __future__ import annotations

import gzip
import html
import json
import math
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

from .aircraft import read_aircraft, read_photos
from .config import COMMONS_URL, FAA_TILES, MAP_LAYERS, PHOTO_HOSTS
from .fetch import HEADERS, _opener

# ---- What the sources must look like ----

# The same addresses and patterns as in static/app.js. A test compares them.
METAR_URL = "https://metar.vatsim.net/"
FEED_URL = "https://data.vatsim.net/v3/vatsim-data.json"
WEATHER_URL = "https://aviationweather.gov/data/metar/?ids="
METAR_PARTS = {
    "time": r" (\d\d)(\d\d)(\d\d)Z ",
    "wind": r" ((?:VRB|\d{3})\d{2,3}(?:G\d{2,3})?(?:KT|MPS)) ",
    "altimeter": r" ([AQ]\d{4}) ",
}
# Large airports, whose reports are hardly ever missing. Three, because one station can be silent.
METAR_AIRPORTS = ["KDEN", "KJFK", "KLAX"]

# Where the maps are tried: the Denver VOR.
MAP_PLACE = (39.81, -104.66)

# The editions that this site has copied. After an update by hand (see "Update the aircraft and the wake
# minimums" in MAINTAINING.md), change them here too. A test compares them with the other places that name them.
ORDER_PAGE = "https://www.faa.gov/regulations_policies/orders_notices/index.cfm/go/document.current/documentNumber/"
AIRCRAFT_ORDER = "7360.1K"
WAKE_ORDER = "7110.65CC"
DATABASE_PAGE = "https://www.faa.gov/airports/engineering/aircraft_char_database"
DATABASE_EDITION = "October 2024"
# The files on the page of each order that someone has looked at. The FAA adds one for each change between editions.
AIRCRAFT_ORDER_FILES = {"FAA_Order_JO_7360.1K_Aircraft_Type_Designators.pdf"}
WAKE_ORDER_FILES = {"7110.65CC_Basic_dtd_12-24-26_Corrected.pdf", "7110.65CC_Basic_dtd_12-24-26_Errata.pdf"}
# Notices that add aircraft between editions, and that someone has looked at. 7360.7 is about one experimental
# aircraft (EL2) with a temporary code, and has ended.
AIRCRAFT_NOTICES = {"JO 7360.7"}

# Commons tells about at most 50 photos in one answer. It often refuses for a moment, above all on a network that many
# share, such as GitHub's. So the check waits and asks again, this many times in all.
PHOTOS_AT_ONCE = 50
PHOTO_RETRIES = 8
PHOTO_WAIT = 15  # seconds

OUTAGE_DAYS = 3  # a source that has not answered for this many days is reported
TIMEOUT = 20  # seconds to wait for an answer. All sources together must fit in the 10 minutes of the workflow
MAX_BYTES = 20_000_000  # VATSIM's list is the largest, about 1 MB
STATE_FILE = "other-sources.json"


class NotReached(RuntimeError):
    """A server did not answer, which says nothing about its data."""


class Changed(RuntimeError):
    """A server answered, but not with what the site needs. The text says what is wrong."""


# ---- Asking ----

def ask(url: str):
    """Get something the way a page of this site does. Return the headers and the content."""
    # Pages opened from a folder, such as an offline copy, have the origin "null". So what is allowed for that
    # is allowed for every website.
    request = urllib.request.Request(url, headers={**HEADERS, "Origin": "null", "Accept-Encoding": "gzip"})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            source = gzip.GzipFile(fileobj=response) if response.headers.get("Content-Encoding") == "gzip" else response
            content = source.read(MAX_BYTES + 1)
            headers = response.headers
            if source is response and len(content) < min(int(headers.get("Content-Length") or 0), MAX_BYTES):
                raise NotReached("the answer was cut short")
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:  # _opener follows other redirects, but not to another website
            raise Changed("has moved to another website, from which the pages may not load anything") from error
        # 403 can also mean that only programs like this one are refused, or only for now. 408 and 429 are
        # "too slow" and "too often", and 500 and up mean that the server has a problem.
        if error.code in (403, 408, 429) or error.code >= 500:
            raise NotReached(str(error)) from error
        raise Changed(f"is no longer at its address ({error.code})") from error
    except (OSError, EOFError, HTTPException, ValueError, zlib.error) as error:  # ValueError: a length that is no number
        raise NotReached(str(error)) from error
    if len(content) > MAX_BYTES:
        raise Changed("is far larger than it was")
    return headers, content


def is_readable(headers) -> bool:
    """True if a browser lets the pages of any website read this answer."""
    return headers.get("Access-Control-Allow-Origin", "").strip() in ("*", "null")


def refuses_frames(headers) -> bool:
    """True if a browser refuses to show this answer inside a page of another website."""
    return bool(headers.get("X-Frame-Options")) or "frame-ancestors" in headers.get("Content-Security-Policy", "").lower()


# ---- One check for each kind of source ----
# Each returns what is wrong, as the rest of a sentence that starts with the name of the source. Leave out what
# differs from day to day, such as counts. Every new text puts another comment on the issue.

def check_metars() -> list[str]:
    """Look for the time, wind and altimeter in the reports of a few airports."""
    headers, content = ask(METAR_URL + ",".join(METAR_AIRPORTS))
    found = [] if is_readable(headers) else ["no longer lets other websites read it"]
    lines = [" ".join(line.split()) for line in content.decode("utf-8", "replace").splitlines()]
    reports = [line for line in lines if line.startswith(tuple(f"{icao} " for icao in METAR_AIRPORTS))]
    if len(reports) < 2:  # the site asks for many airports at once, and expects a line for each
        return [*found, "does not send a line for each airport that is asked for"]
    for part, pattern in METAR_PARTS.items():
        if not any(re.search(pattern, report.split(" RMK ")[0] + " ") for report in reports):
            found.append(f"writes the {part} in another way")
    return found


def check_feed() -> list[str]:
    """Look for what the inbound and departing aircraft and the procedures they filed need from each aircraft online."""
    headers, content = ask(FEED_URL)
    found = [] if is_readable(headers) else ["no longer lets other websites read it"]
    try:
        pilots = json.loads(content)["pilots"]
    except (ValueError, KeyError, TypeError, RecursionError):
        pilots = None
    if not isinstance(pilots, list):
        return [*found, "has no list of pilots"]
    pilots = [pilot for pilot in pilots if isinstance(pilot, dict)]
    # Someone is always online, and most have filed a flight plan.
    for name in ("latitude", "longitude", "groundspeed"):
        if not any(type(pilot.get(name)) in (int, float) for pilot in pilots):
            found.append(f"has no {name} for any pilot")
    plans = [plan for pilot in pilots if isinstance(plan := pilot.get("flight_plan"), dict)]
    for name in ("arrival", "departure"):
        if not any(re.fullmatch("[A-Z]{4}", str(plan.get(name))) for plan in plans):
            found.append(f"has no flight_plan with {'an' if name == 'arrival' else 'a'} {name} airport for any pilot")
    # The highlighted arrivals and departures. Someone always has one, such as LAWGR4, in the route.
    if not any(re.search(r"\b[A-Z]{3,5}[0-9]\b", str(plan.get("route"))) for plan in plans):
        found.append("has no flight_plan with an arrival or departure in the route for any pilot")
    return found


def check_weather_page() -> list[str]:
    """Check that the page behind the windsock is there, and may be shown inside ours."""
    headers, content = ask(f"{WEATHER_URL}{METAR_AIRPORTS[0]}&taf=1")
    found = ["may no longer be shown inside a page of another website"] if refuses_frames(headers) else []
    title = re.search(rb"<title>(.*?)</title>", content, re.DOTALL | re.IGNORECASE)
    if not title or b"METAR" not in title[1].upper():
        found.append("is not the METAR and TAF page any more")
    return found


def tile_address(url: str, zoom: int, place: tuple[float, float]) -> str:
    """Return the address of the picture of a map that shows a place, at a zoom."""
    latitude, longitude = place
    size = 2 ** zoom  # the world is this many pictures wide and high
    x = int((longitude + 180) / 360 * size)
    y = int((1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2 * size)
    return url.format(z=zoom, x=x, y=y)


def check_map(url: str, zoom: int) -> list[str]:
    """Get one picture of Denver from a map, and check that a page may show it."""
    headers, _ = ask(tile_address(url, zoom, MAP_PLACE))
    if not headers.get("Content-Type", "").lower().startswith("image/"):
        return ["sends something other than pictures"]
    found = []
    if headers.get("Cross-Origin-Resource-Policy", "").strip().lower() in ("same-origin", "same-site"):
        found.append("no longer lets other websites show its pictures")
    # showEdition in static/map.js reads the date of the FAA's charts from this.
    if url.startswith(FAA_TILES) and not (is_readable(headers) and headers.get("Last-Modified")):
        found.append("no longer tells the page the date of its charts")
    return found


def ask_photos(names: list[str]) -> tuple[bool, dict[str, dict | None]]:
    """Ask Commons about some photos. Return if a page may read the answer, and what it says about each photo."""
    headers, content = ask(COMMONS_URL + "?" + urlencode({
        "action": "query", "format": "json", "formatversion": 2, "origin": "*", "redirects": 1,
        "titles": "|".join(f"File:{name}" for name in names), "prop": "imageinfo", "iiprop": "url|extmetadata",
        "iiurlwidth": 500, "iiextmetadatafilter": "Artist|Attribution|LicenseShortName"}))
    try:
        query = json.loads(content)["query"]
        # Commons answers with its own spelling of a name, or the new name of a renamed photo.
        renamed = {new["from"]: new["to"] for kind in ("normalized", "redirects") for new in query.get(kind, [])}
        pages = {page["title"]: (page.get("imageinfo") or [None])[0] for page in query["pages"]}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Changed("answers in another way") from None
    found = {}
    for name in names:
        title = f"File:{name}"
        for _ in range(2):  # first the spelling, then the new name
            title = renamed.get(title, title)
        found[name] = pages.get(title)
    return is_readable(headers), found


def has_credit(photo: dict) -> bool:
    """True if the lookup can show the credit of this photo. The same rules as in fetchPhoto in static/aircraft.js."""
    facts = photo.get("extmetadata") or {}  # an empty list when there are none
    texts = {}
    for name in ("Artist", "Attribution", "LicenseShortName"):
        value = str((facts.get(name) or {}).get("value") or "")
        texts[name] = html.unescape(re.sub(r"<[^>]*>", " ", value)).strip()
    license_name = texts["LicenseShortName"]
    return bool(license_name and (texts["Artist"] or texts["Attribution"] or license_name == "Public domain"))


def check_photos() -> list[str]:
    """Look for every photo in aircraft-photos.csv, with its credit."""
    root = Path(__file__).resolve().parent.parent
    photos = read_photos(root / "aircraft-photos.csv", {aircraft[0] for aircraft in read_aircraft(root / "aircraft.csv")})
    # Each name once. With one twice, there would never be as many answers as names, and this would ask forever.
    names, answers, readable, retries = list(dict.fromkeys(photos.values())), {}, True, PHOTO_RETRIES
    while len(answers) < len(names):
        try:
            allowed, some = ask_photos(names[len(answers):len(answers) + PHOTOS_AT_ONCE])
        except NotReached:
            if not retries:
                raise
            retries -= 1
            time.sleep(PHOTO_WAIT)
            continue
        readable = readable and allowed
        answers.update(some)
    found = [] if readable else ["no longer lets other websites read it"]
    gone = [code for code, name in photos.items() if not answers[name]]
    there = {code: answers[name] for code, name in photos.items() if answers[name]}
    unnamed = [code for code, photo in there.items() if not has_credit(photo)]
    if gone:
        found.append(f"no longer has the photo of {', '.join(gone)}")
    if unnamed:
        found.append(f"does not name the photographer or license of the photo of {', '.join(unnamed)}")
    if any(not str(photo.get("thumburl")).startswith(tuple(f"{host}/" for host in PHOTO_HOSTS)) for photo in there.values()):
        found.append("keeps its pictures at another address, from which the pages may not load them")
    return found


def check_order(number: str, edition: str, files: set[str], notices: set[str] | None = None) -> list[str]:
    """Look for a new edition of an FAA order, or an addition to it that nobody has looked at.

    With notices, also look for new notices about it, which change an order for a while. Without, leave them
    out: 7110.65 has several a year, and hardly any are about wake separation.
    """
    text = ask(ORDER_PAGE + number)[1].decode("utf-8", "replace")
    details = text.partition('class="documentInfoList"')[2].partition("</dl>")[0]
    current = re.search(r"<dt>Number</dt>\s*<dd>\s*(?:JO\s+)?([\w.]+)\s*</dd>", details)
    if not current:
        return ["has a page on which its edition can no longer be found"]
    if current[1] != edition:
        return [f"has a new edition, {current[1]}. This site has the numbers of {edition}"]
    names = {html.unescape(name) for name in re.findall(r'href="[^"]*/([^"/]+\.pdf)"', details, re.IGNORECASE)}
    found = [f"has a new file: {name}" for name in sorted(names - files)]
    if not names:
        found.append("has a page on which its files can no longer be found")
    if notices is not None:
        section = details.partition("<dt>Current notices</dt>")[2].partition("<dt>")[0]
        found += [f"has a new notice: {name}" for name in sorted(set(re.findall(r"<td>\s*(JO [\d.]+)\s*</td>", section)) - notices)]
    return found


def check_database() -> list[str]:
    """Look for a new edition of the FAA's Aircraft Characteristics Database."""
    current = re.search(r"Aircraft Characteristics \(([A-Z][a-z]+ \d{4})\)", ask(DATABASE_PAGE)[1].decode("utf-8", "replace"))
    if not current:
        return ["has a page on which its edition can no longer be found"]
    if current[1] != DATABASE_EDITION:
        return [f"has a new edition, {current[1]}. This site has the numbers of {DATABASE_EDITION}"]
    return []


# ---- All of them ----

class Source(NamedTuple):
    """One source: its name, how many days to leave it alone after it was fine, and its check."""

    name: str
    days: int
    check: Callable[[], list[str]]


SOURCES = [
    Source("VATSIM's METAR service", 1, check_metars),
    Source("VATSIM's data feed", 1, check_feed),
    Source("The weather page of aviationweather.gov", 1, check_weather_page),
    # Weekly for the maps that are not the FAA's. OpenStreetMap's rules ask for no needless requests, and to
    # keep a picture for a week.
    *(Source(f"The map {name!r}", 1 if url.startswith(FAA_TILES) else 7, lambda url=url, zoom=zoom: check_map(url, zoom))
      for _, name, url, _, _, zoom, *_ in MAP_LAYERS),
    Source("Wikimedia Commons (photos of aircraft)", 7, check_photos),
    # These change about once a year.
    Source("FAA Order JO 7360.1 (aircraft types)", 7,
           lambda: check_order("7360.1", AIRCRAFT_ORDER, AIRCRAFT_ORDER_FILES, AIRCRAFT_NOTICES)),
    Source("FAA Order JO 7110.65 (wake minimums)", 7, lambda: check_order("7110.65", WAKE_ORDER, WAKE_ORDER_FILES)),
    Source("The FAA's Aircraft Characteristics Database", 7, check_database),
]


def _day(text: object) -> date | None:
    """Read a date from the saved file, or return None if there is none."""
    try:
        return date.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def check_others(now: datetime, state: dict[str, dict]) -> list[str]:
    """Check every source whose turn it is, and list what is wrong with any of them.

    state is what read_state returned, and is brought up to date. For each source it holds:
        fine    the day it was last asked and all was well
        down    the first of the days on which it did not answer, until it answers again
        found   what was wrong when it last answered
    """
    today = now.date()
    everything = []
    for name, days, check in SOURCES:
        old = state.get(name, {})
        fine, down = _day(old.get("fine")), _day(old.get("down"))
        if fine and not down and 0 <= (today - fine).days < days:
            continue  # not its turn
        print(f"Checking {name}")
        try:
            found = [f"{name} {problem}" for problem in check()]
        except Changed as error:
            found = [f"{name} {error}"]
        except NotReached as error:
            print(f"  No answer: {error}")
            down = min(down or today, today)
            # What was wrong before still counts, or a day without an answer would close the issue.
            found = saved_problems(old)
            state[name] = {"down": down.isoformat(), "found": found}
            if (today - down).days >= OUTAGE_DAYS:
                found = [*found, f"{name} has not answered since {down}. It may have moved, or refuse this check"]
            everything += found
            continue
        state[name] = {"found": found} if found else {"fine": today.isoformat()}
        everything += found
    return everything


def saved_problems(entry: dict) -> list[str]:
    """Return what was wrong with a source when it last answered."""
    found = entry.get("found")
    return [text for text in found if isinstance(text, str)] if isinstance(found, list) else []


def read_state(cache: Path) -> dict[str, dict]:
    """Read what the last run saved. A file that is missing or damaged counts as empty, so everything is asked again."""
    try:
        state = json.loads((cache / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {name: entry for name, entry in state.items() if isinstance(entry, dict)} if isinstance(state, dict) else {}


def write_state(cache: Path, state: dict[str, dict]) -> None:
    """Save what the next run needs to know."""
    cache.mkdir(parents=True, exist_ok=True)
    # Written under another name first, so that a run that is cut short leaves the old file whole.
    with tempfile.NamedTemporaryFile("w", dir=cache, suffix=".part", delete=False, encoding="utf-8") as file:
        json.dump(state, file, indent=1)
    os.replace(file.name, cache / STATE_FILE)
