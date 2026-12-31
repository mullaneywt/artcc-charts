"""Write the site's HTML and JavaScript files.

What write_site() puts in the site folder, with ZDV as the example center:

    index.html, about.html, preferences.html, map.html   From the templates of the same names
    ZDV.html                  The chart page of one center, from templates/center.html
    data/site.js              window.SITE: the cycle, the chart types and the centers
    data/airports.js          window.AIRPORTS: every airport, for the search
    data/aircraft.js          window.AIRCRAFT: every aircraft type, and AIRCRAFT_PHOTOS, for the tools
    data/map.js               window.MAP_LAYERS, NAVAIDS and AIRPORT_PLACES: for the VOR and fix map
    data/fixes.js             window.FIXES: also for that map, which loads it once it shows, because it is large
    data/ZDV.js               window.CHARTS.ZDV: the charts of one center, and
                              window.APPROACHES.ZDV: its approach controls, for the session window
                              window.HEADINGS.ZDV: the true directions and places of its runways, for the same window
                              window.BOUNDARIES.ZDV: its area and where its airports are, for the aircraft in the airport row
    style.css, app.js ...     Copied from static/ as they are
    build.json                Summary of the build, for the next one to compare with
    zdv/                      The same again for one center (see SINGLE_CENTER_SITES)

The pages ask for each of these files with the build's version, as in app.js?v=1a2b3c4d5e6f (see _version).
The browser code depends on the exact shape of the data files. When you change one below, also
change where static/app.js, static/shared.js or static/preferences.js reads it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from base64 import b64encode
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader

from . import offline
from .checks import summarize
from .config import CENTERS, CHART_BASE, CHART_TYPES, COMMONS_URL, FAA_TILES, MAP_LAYERS, MOVER_URL, PHOTO_HOSTS, SINGLE_CENTER_SITES, SITE_NAME, SITE_URL
from .parse import Airport, Chart, SiteData, code_from_name

# This package's folder, which holds the templates and static files.
HERE = Path(__file__).parent
# Where head.html leaves room for the page's policy, and the scripts written inside a page.
POLICY_MARK = "@@policy@@"
# Where head.html leaves room for the early loading of the page's script files. See _add_preloads.
PRELOAD_MARK = "@@preloads@@"
# A script file loaded by a page, such as <script src="app.js"></script>. The group is the file.
SCRIPT_FILE = re.compile(r'<script src="([^"]+)"></script>')
# The pages beside index.html and the center pages. To add one, put its template in templates/ and its
# name here. __main__.py uses this too, to recognize a site that stopped partway.
OTHER_PAGES = ("about.html", "map.html", "preferences.html")
MAP_PAGE = "map.html"  # the only page that may load pictures from the map servers
INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.DOTALL)


def _script(target: Path, *parts: tuple[str, object]) -> None:
    """Write data as a JavaScript file that a page can load. Each part is the start of a statement and its value."""
    # Script files, not JSON, so that the site also works opened from a folder.
    # ASCII output keeps every character valid inside a script.
    # These separators leave out the spaces, which makes the files smaller.
    lines = [f"{statement}{json.dumps(value, separators=(',', ':'))};\n" for statement, value in parts]
    target.write_text("".join(lines), encoding="utf-8")


def _version(*data) -> str:
    """Return a short code that changes whenever a script, the styles or the data change.

    Browsers keep each file of the site for ten minutes. After an update, a visitor could so have a
    new page with an old script, which does not work, or new pages that open last cycle's charts.
    The pages add this code to the address of every file they load (app.js?v=1a2b3c4d5e6f), so a
    new page never gets an old file. It is also in data/site.js, so that an old page that was sent
    new files notices, and loads itself again (checkVersion in templates/head.html).
    """
    digest = hashlib.sha256()
    for asset in sorted((HERE / "static").iterdir()):
        digest.update(asset.name.encode())
        digest.update(asset.read_bytes())
    digest.update(json.dumps(data, sort_keys=True).encode())
    return digest.hexdigest()[:12]


def _flyer_code() -> str:
    """Return a short code that changes only when a picture of the flyer does (flyer.webp, flyer-2.webp).

    The first page saves it for a visitor who ticks "Don't show again". When a build has another code, the
    flyer shows again. A new cycle or any other change of the site keeps the code, so that it stays away.
    """
    digest = hashlib.sha256()
    for picture in sorted((HERE / "static").glob("flyer*.webp")):
        digest.update(picture.read_bytes())
    return digest.hexdigest()[:12]


def _chart_parts(chart: Chart) -> list[str]:
    """Return one chart as the data files hold it: [type, name, PDF, direction, code], without empty parts at the end.

    The code is there only if its name does not give it away: PLAIN2 for PLAINS TWO, but none for BAYLR SIX.
    """
    parts = [chart.type, chart.name, chart.pdf, chart.direction, chart.code if chart.code != code_from_name(chart.name) else ""]
    while not parts[-1]:
        parts.pop()
    return parts


def _procedures(airport: Airport) -> list[list[str]]:
    """List an airport's procedures for the search, as [type, code, name]: first pages that have a code."""
    return [[c.type, c.code, c.name] for c in airport.charts if c.code and ", CONT." not in c.name]


def _approaches(airports: list[Airport], names: dict[str, str]) -> list[list]:
    """List a center's approach controls, as [code, name, airports, ECHO airports], with the one with the most airports first.

    Only the airports in the row at the top of the page are in the session window: Class B, C and D, and those with
    a tower. An approach control without any is left out. The ECHO airports are for the inbound and departing aircraft.
    """
    by_code: dict[str, list[str]] = {}
    echo: dict[str, list[str]] = {}
    for airport in airports:
        if airport.approach:
            (echo if airport.airspace_class == "E" else by_code).setdefault(airport.approach, []).append(airport.ident)
    ordered = sorted(by_code.items(), key=lambda item: (-len(item[1]), item[0]))
    return [[code, names.get(code, code), idents, echo.get(code, [])] for code, idents in ordered]


def _origin(url: str) -> str:
    """Return the start of an address, such as https://aeronav.faa.gov."""
    return "{0.scheme}://{0.netloc}".format(urlsplit(url))


def _add_policy(page: str, maps: bool = False) -> str:
    """Fill in a page's Content-Security-Policy, which tells the browser what the page may load and run.

    Only our own files, the scripts written inside this page (each named by its hash), charts from
    the FAA and the weather page are allowed. If text from the FAA or from storage ever reached the page as HTML, the
    browser would refuse to run it. A script changed in a template gets its new hash by itself.
    A page with the tools may also load photos of aircraft from Wikimedia Commons.
    With maps, the page may also load the pictures of the maps in MAP_LAYERS, and ask how old the FAA's are.
    """
    hashes = [b64encode(hashlib.sha256(script.encode()).digest()).decode() for script in INLINE_SCRIPT.findall(page)]
    faa = _origin(CHART_BASE)
    old_address = f" {_origin(MOVER_URL)}" if MOVER_URL else ""
    # dict.fromkeys leaves out repeats and keeps the order.
    pictures = "".join(f" {origin}" for origin in dict.fromkeys(_origin(layer[2]) for layer in MAP_LAYERS)) if maps else ""
    # The aircraft lookup shows photos from Wikimedia Commons.
    if 'src="tools.js' in page:
        photos, photo_facts = "".join(f" {host}" for host in PHOTO_HOSTS), f" {_origin(COMMONS_URL)}"
    else:
        photos = photo_facts = ""
    editions = f" {_origin(FAA_TILES)}" if maps else ""  # showEdition in static/map.js
    policy = "; ".join([
        "default-src 'none'",
        # file: is for a build opened from its folder, where browsers do not agree on what 'self' is.
        # On the web it allows nothing, because a web page may not load files from a computer.
        "script-src 'self' file: " + " ".join(f"'sha256-{value}'" for value in hashes),
        "style-src 'self' file: 'unsafe-inline'",  # the dark chart filter in center.html has a style of its own
        f"img-src 'self' file: data:{pictures}{photos}",
        # The clock asks our own server for the time (static/clock.js), and the page of a center asks VATSIM
        # for the wind and altimeter (askWind in static/app.js) and for the aircraft online (askInbound there).
        # The aircraft lookup asks Wikimedia Commons who took a photo. The last one is the old address of this site,
        # which head.html asks once for what was saved there, if MOVER_URL is set.
        f"connect-src 'self' https://metar.vatsim.net https://data.vatsim.net{editions}{photo_facts}{old_address}",
        f"object-src {faa}",  # the chart viewer. Some browsers count it as a frame
        f"frame-src {faa} https://aviationweather.gov",  # the second is the page in the weather window. See app.js
        "base-uri 'none'",
        "form-action 'self'",
    ])
    return _add_preloads(page.replace(POLICY_MARK, policy))


def _add_preloads(page: str) -> str:
    """Tell the browser at the top of a page which script files the bottom of it will load.

    A browser normally looks ahead in a page and starts loading every file at once. Chrome and Edge
    stop looking ahead at a Content-Security-Policy tag, and then load the scripts at the bottom one
    after another, each waiting for the one before it. That made a page take about three times as
    long to start on a slow connection. A preload line for each script, right after the policy,
    starts them all at once again. The scripts still run in the order they are written in.
    """
    lines = [f'<link rel="preload" href="{src}" as="script">' for src in SCRIPT_FILE.findall(page)]
    return page.replace(PRELOAD_MARK, "\n".join(lines))


def write_site(data: SiteData, out: Path, saved: offline.SavedCharts | None = None,
               *, already_created: bool = False) -> set[str]:
    """Write the site and return the relative names of the entries written.

    With only one center, the site is named after it and has no center menu. The full
    site also gets a folder for each of the SINGLE_CENTER_SITES, except in an offline
    copy, where those folders would open their charts from the FAA. The command passes
    already_created when it has opened the top-level output directory itself.
    """
    # Code and name of each center in this site, and its code alone if it is the only one.
    centers = {center: CENTERS[center] for center in data.centers}
    single = next(iter(centers)) if len(centers) == 1 else None
    # Only a build of every center gets the extra sites. This is also what ends the recursion at the
    # bottom, because the extra sites have one center each.
    extra_sites = SINGLE_CENTER_SITES if len(centers) == len(CENTERS) and not saved else []
    if not already_created:
        out.mkdir(parents=True)
    (out / "data").mkdir()
    written = {"data/"}
    for asset in (HERE / "static").iterdir():
        shutil.copy(asset, out / asset.name)
        written.add(asset.name)

    # ---- Data files ----
    base = CHART_BASE.format(cycle=data.cycle)
    # An offline copy opens charts from its own folder ("base"), keeps the FAA's address for the
    # "Open at FAA" link ("faa"), and lists charts with old dates or missing local PDFs.
    local = {"base": f"{offline.FOLDER}/", "faa": base, "carried": saved.kept_from_earlier_cycle,
             "missing": saved.missing} if saved else {}
    site = {
        "cycle": data.cycle,
        "start": data.start.isoformat(),
        "end": data.end.isoformat(),
        "base": base,  # goes in front of a PDF name to open it. Replaced by "local" when offline
        "types": {code: label for code, label, _, _ in CHART_TYPES},
        "short": {code: short for code, _, short, _ in CHART_TYPES},
        "centers": centers,
        **local,
    }
    # One short list per airport. The browser reads these by position, so keep the order.
    airport_list = [
        [a.ident, a.icao, a.name, a.city, a.state, center, a.airspace_class, _procedures(a)]
        for center, airports in data.centers.items() for a in airports
    ]
    # Each center's part of window.CHARTS, because a page may load several (for pins elsewhere):
    # {"DEN": {"name": ..., "icao": "KDEN", "charts": [[type, name, PDF], ...]}, ...}
    # Arrivals and departures can have two more parts: a direction, such as "NE", and a short code. See _chart_parts.
    charts = {
        center: {a.ident: {"name": a.name, "icao": a.icao, "charts": [_chart_parts(c) for c in a.charts]}
                 for a in airports}
        for center, airports in data.centers.items()
    }
    # Each center's part of window.APPROACHES: [["D01", "Denver", ["DEN", "APA", ...], ["LMO", ...]], ...]
    approaches = {center: _approaches(airports, data.approach_names) for center, airports in data.centers.items()}
    # Each center's part of window.HEADINGS: {"DEN": {"07": [90, 0, 0], ...}, ...}
    headings = {center: {a.ident: a.headings for a in airports if a.headings} for center, airports in data.centers.items()}
    # Each center's part of window.BOUNDARIES. See boundaries.py. null without the FAA's file, and the row then says so.
    boundaries = {center: data.boundaries.get(center) for center in data.centers}
    # For the map. The browser reads these by position too. See static/map.js.
    navaids = [[n.ident, n.type, n.name, n.signal, n.latitude, n.longitude, n.place, n.center, int(n.shut_down)]
               for n in data.navaids]
    fixes = [[f.ident, f.latitude, f.longitude, f.center] for f in data.fixes]
    # Where the airports of this site are, for the map's search and the map icon beside an airport's name. The places come with the
    # boundaries, so without those the map finds none, and the icon stays away.
    airport_places = [[a.ident, a.icao, a.name, *data.boundaries[center]["places"][a.ident], center, f"{a.city}, {a.state}"]
                      for center, airports in data.centers.items() if center in data.boundaries
                      for a in airports if a.ident in data.boundaries[center]["places"]]
    # Made from everything above, and then added to site.js for the pages to compare with their own.
    version = _version(site, airport_list, charts, approaches, headings, boundaries, data.aircraft, data.photos,
                       MAP_LAYERS, navaids, fixes, airport_places)
    _script(out / "data" / "site.js", ("window.SITE=", {**site, "version": version}))
    written.add("data/site.js")
    _script(out / "data" / "airports.js", ("window.AIRPORTS=", airport_list))
    written.add("data/airports.js")
    # The parts of each are named in aircraft.py. Only the tools load this file, once one is opened.
    _script(out / "data" / "aircraft.js", ("window.AIRCRAFT=", data.aircraft), ("window.AIRCRAFT_PHOTOS=", data.photos))
    written.add("data/aircraft.js")
    _script(out / "data" / "map.js", ("window.MAP_LAYERS=", MAP_LAYERS), ("window.NAVAIDS=", navaids),
            ("window.AIRPORT_PLACES=", airport_places))
    written.add("data/map.js")
    _script(out / "data" / "fixes.js", ("window.FIXES=", fixes))
    written.add("data/fixes.js")

    # ---- Pages ----
    # Jinja fills in the templates: {{ name }} prints a value, {% ... %} is logic, and {# ... #} is
    # a comment that never reaches the page. autoescape makes text from the FAA safe to put in HTML.
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True)
    # What every template can use. A name added here works as {{ name }} in all of them.
    shared = {"site_name": f"{single} Charts" if single else SITE_NAME, "site_url": SITE_URL,
              "site_origin": _origin(SITE_URL), "mover_url": MOVER_URL,
              "single": single, "extra_sites": extra_sites, "centers": centers, "cycle": data.cycle,
              "start": data.start, "end": data.end, "offline": bool(saved), "chart_types": CHART_TYPES,
              "version": version, "flyer_code": _flyer_code()}
    for center, airports in data.centers.items():
        # Adds one center to window.CHARTS, and leaves the centers that are there already.
        # The same for its approach controls, in window.APPROACHES, its runways, in
        # window.HEADINGS, and its area, in window.BOUNDARIES.
        _script(out / "data" / f"{center}.js",
                (f"(window.CHARTS=window.CHARTS||{{}}).{center}=", charts[center]),
                (f"(window.APPROACHES=window.APPROACHES||{{}}).{center}=", approaches[center]),
                (f"(window.HEADINGS=window.HEADINGS||{{}}).{center}=", headings[center]),
                (f"(window.BOUNDARIES=window.BOUNDARIES||{{}}).{center}=", boundaries[center]))
        written.add(f"data/{center}.js")
        page = env.get_template("center.html").render(
            **shared, center=center, center_name=CENTERS[center],
            # The row at the top, and the ones behind the ECHO button.
            main_airports=[a for a in airports if a.airspace_class != "E"],
            echo_airports=[a for a in airports if a.airspace_class == "E"])
        (out / f"{center}.html").write_text(_add_policy(page), encoding="utf-8")
        written.add(f"{center}.html")

    # ---- First page, other pages and the summary ----
    summary = summarize(data)
    if saved:
        summary["offline"] = saved.summary
    index = env.get_template("index.html").render(**shared, counts=summary["centers"])
    (out / "index.html").write_text(_add_policy(index), encoding="utf-8")
    written.add("index.html")
    for name in OTHER_PAGES:
        (out / name).write_text(_add_policy(env.get_template(name).render(**shared), maps=name == MAP_PAGE), encoding="utf-8")
        written.add(name)
    # Last, because a folder with build.json counts as a finished site.
    (out / "build.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    written.add("build.json")

    # ---- Sites for one center, each in a folder of this one ----
    for center in extra_sites:
        name = center.lower()
        written.add(f"{name}/")
        written.update(f"{name}/{entry}" for entry in write_site(
            replace(data, centers={center: data.centers[center]}), out / name))
    return written
