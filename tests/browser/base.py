"""What the browser tests share: a small site with made-up charts, a web server for it, and a browser.

Every page gets the same time (NOW), and its answers from other websites from here. A test fails by itself when a
script on the page stops with an error, or when the page's own security policy blocks something of ours.
"""

import contextlib
import functools
import io
import itertools
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from artcc_charts import __main__ as cli
from artcc_charts import checks
from artcc_charts.cycle import Cycle
from tests import sample
from tests.sample import record

BROWSER = "chromium"  # __main__.py changes it
# The moment the pages think it is, in the cycle of the made-up files.
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc)
CENTERS = "ZOB,ZDV,ZAN"  # those with airports in sample.py

# A picture of one pixel, for the maps and the aircraft photos.
PIXEL = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b550000000a49444154789c636800000082008177cd72b6"
                      "0000000049454e44ae426082")
METAR = "KDEN 230853Z 34005KT 10SM CLR 05/M03 A3012"


def pilot(**changes) -> dict:
    """Return an aircraft in the air near DEN, on its way there with the AALLE4 arrival, in VATSIM's format."""
    return {"latitude": 39.9, "longitude": -104.5, "groundspeed": 250,
            "flight_plan": {"departure": "KCLE", "arrival": "KDEN", "route": "DCT AALLE AALLE4"}, **changes}


def many_airports() -> dict:
    """Return changes for sample.py that make a site as large as the real one: 3,000 more airports, and 150 more charts at DEN."""
    letters = "BCDFGHJKLMNPQRSTVWXYZ"  # without vowels, so that none is an airport of sample.py
    codes = ["".join(three) for three in itertools.islice(itertools.product(letters, repeat=3), 3000)]
    added = [("OH", f"CITY {code}", f"{code} MUNI", code, f"K{code}", "ZDV" if number < 400 else "ZOB", "D" if number < 80 else "",
              [record("IAP", f"RNAV (GPS) RWY {runway:02}", f"{code}{runway}.PDF") for runway in range(1, 8)])
             for number, code in enumerate(codes)]
    denver, *others = sample.AIRPORTS
    charts = [record("IAP", f"{kind} RWY {runway:02}{side}", f"09077{kind[0]}{runway}{side}.PDF")
              for kind in ("ILS OR LOC", "RNAV (GPS) Y") for runway in range(1, 26) for side in "LCR"]
    return {"AIRPORTS": [(*denver[:-1], [*denver[-1], *charts]), *others, *added]}


# Text that would run as a script, or break out of the page or the file it is in, if it were not written as plain text.
HOSTILE = (
    "<img src=x onerror=window.ran=1>",
    "<svg onload=window.ran=1>",
    "\"><script>window.ran=1</script>",
    "</script><script>window.ran=1</script>",
    "'\" autofocus onfocus=window.ran=1 x='",
    "</title></select></textarea><img src=x onerror=window.ran=1>",
    "\\\"];window.ran=1;//",
    "'-(window.ran=1)-'",
    "`${window.ran=1}`",
    "{{ 7*7 }}{% raw %}",
    "javascript:window.ran=1//",
    "\"] , body, [x=\"",
    "&lt;img src=x onerror=window.ran=1&gt;",
    "__proto__",
)


def hostile_names() -> dict:
    """Return changes for sample.py that put hostile text wherever the FAA writes a name."""
    airports = [*sample.AIRPORTS]
    state, _, _, *code, records = airports[0]
    charts = [record(kind, escape(text), f"09077H{number}{kind}.PDF", filed=escape(text))
              for number, text in enumerate(HOSTILE) for kind in ("IAP", "STAR", "MIN")]
    airports[0] = (state, escape(HOSTILE[2], quote=True), escape(HOSTILE[0], quote=True), *code, [*records, *charts])
    for number, text in enumerate(HOSTILE):  # airports in the lists, the search and the map
        ident = f"X{number:02}"
        airports.append(("CO", escape(text, quote=True), escape(text, quote=True), ident, f"K{ident}", "ZDV", "D",
                         [record("IAP", "RNAV (GPS) RWY 01", f"{ident}.PDF")]))
    quoted = [text.replace('"', '""') for text in HOSTILE]
    return {"AIRPORTS": airports,
            "PLACES": {**sample.PLACES, **{f"X{number:02}": (39.0, -104.0 + number / 10) for number in range(len(HOSTILE))}},
            "NAVAIDS": sample.NAVAIDS + "".join(f'"H{number:02}","VOR","OPERATIONAL IFR","{text}","{text}","CO","ZDV",39.5,-104.5,"",113\n'
                                                for number, text in enumerate(quoted)),
            "CONTROLS": sample.CONTROLS.replace("DENVER TRACON", quoted[0])}


def build(out: Path, centers=CENTERS, **changes) -> None:
    """Write a site from the made-up files. "changes" are for other values in sample.py, such as AIRPORTS=[...]."""
    with tempfile.TemporaryDirectory() as name, contextlib.ExitStack() as patches:
        for key, value in changes.items():
            patches.enter_context(mock.patch.object(sample, key, value))
        files = sample.write(Path(name) / "2612")
        argv = ["x", "--out", str(out), "--cache", name, "--centers", centers]
        for patch in (mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)),
                      mock.patch.object(cli, "fetch_cycle", return_value=files),
                      mock.patch.object(cli, "find_broken_charts", return_value=[]),
                      mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1)):
            patches.enter_context(patch)
        log = patches.enter_context(contextlib.redirect_stdout(io.StringIO()))
        if cli.main():
            raise RuntimeError(f"the made-up site was not built:\n{log.getvalue()}")


class Handler(SimpleHTTPRequestHandler):
    """A web server like GitHub's, except that its clock shows NOW and it does not write a line for each file."""

    def date_time_string(self, timestamp=None):
        """The time for the Date header, which the clock on the pages is set from."""
        return format_datetime(NOW, usegmt=True) if timestamp is None else super().date_time_string(timestamp)

    def log_message(self, *args):
        """Write nothing."""


@functools.cache
def folder() -> Path:
    """The folder that is served, with a site in each folder in it."""
    return Path(_open(tempfile.TemporaryDirectory()))


# The sites, and what is different in their made-up files. A test chooses one with "site".
SITES = {"full": dict, "zdv": lambda: {"centers": "ZDV"}, "large": many_airports, "hostile": hostile_names}


@functools.cache
def make_site(name: str) -> None:
    """Build one of SITES, at its first use."""
    build(folder() / name, **SITES[name]())


@functools.cache
def address() -> str:
    """The address of the web server, which starts at the first use."""
    server = ThreadingHTTPServer(("localhost", 0), functools.partial(Handler, directory=str(folder())))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _cleanups.callback(server.server_close)
    _cleanups.callback(server.shutdown)
    return f"http://localhost:{server.server_port}"


@functools.cache
def browser():
    """The browser, started at the first use."""
    return getattr(_open(sync_playwright()), BROWSER).launch()


_cleanups = contextlib.ExitStack()
_open = _cleanups.enter_context


def stop() -> None:
    """Close the browser and the server, and delete the site."""
    if browser.cache_info().currsize:
        browser().close()
    _cleanups.close()


class PageTest(unittest.TestCase):
    """A test with a fresh browser profile: nothing saved, and no page open."""

    site = "full"  # one of SITES
    policy = True  # False switches off the security policy of the pages, to see what would happen without it
    touch = False  # True for a tablet. Not in Firefox, where Playwright cannot emulate one

    def setUp(self):
        """Open the profile. A test can change what the other websites answer in self.answers."""
        self.answers = {"metar.vatsim.net": METAR, "data.vatsim.net": json.dumps({"pilots": [pilot()]})}
        self.errors = []
        if self.touch and BROWSER == "firefox":
            self.skipTest("no tablet in Firefox")
        self.context = browser().new_context(viewport={"width": 1280, "height": 850}, bypass_csp=not self.policy,
                                             has_touch=self.touch, is_mobile=self.touch)
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(10_000)
        self.context.route(lambda url: urlsplit(url).hostname != "localhost", self._answer)
        self.context.on("page", self._watch)
        self.page = self.context.new_page()

    def tearDown(self):
        """Fail if a script stopped with an error, or the policy blocked something."""
        self.assertEqual(self.errors, [])

    def _watch(self, page):
        """Set the clock of a new page, and note its errors."""
        page.clock.install(time=NOW)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.on("console", lambda message: self.errors.append(message.text)
                if message.type == "error" and "Content Security Policy" in message.text else None)

    def _answer(self, route):
        """Answer in place of another website. The FAA's PDFs and everything unknown get no answer."""
        host = urlsplit(route.request.url).hostname
        headers = {"access-control-allow-origin": "*"}
        if host in self.answers:
            route.fulfill(body=self.answers[host], headers=headers)
        elif host in ("tiles.arcgis.com", "tile.openstreetmap.org", "basemap.nationalmap.gov", "upload.wikimedia.org"):
            route.fulfill(body=PIXEL, content_type="image/png", headers=headers)
        else:
            route.abort()

    def open(self, path: str, page=None, wait_until: str = "load"):
        """Open a page of the site, such as ZDV.html#DEN, and return it. From scratch, also if only the part after # is new.

        wait_until="domcontentloaded" does not wait for files that a script asked for, which a test may hold back.
        """
        page = page or self.page
        make_site(self.site)
        page.goto("about:blank")
        page.goto(f"{address()}/{self.site}/{path}", wait_until=wait_until)
        return page

    def save(self, values: dict[str, str]):
        """Save values in the browser before a page opens, under their whole names, such as artcc.pins."""
        make_site(self.site)
        self.page.goto(f"{address()}/{self.site}/favicon.svg")
        self.page.evaluate("(values) => { for (const [name, value] of Object.entries(values)) localStorage.setItem(name, value); }", values)

    def saved(self, name: str):
        """Return what the open page has saved under a name, such as pins."""
        return self.page.evaluate("(name) => localStorage.getItem(STORAGE_PREFIX + name)", name)

    def texts(self, selector: str) -> list[str]:
        """Return the text of every element that is seen, with each run of spaces and new lines as one space."""
        return [" ".join(node.inner_text().split()) for node in self.page.locator(selector).all() if node.is_visible()]

    def wait_until(self, check, what: str):
        """Wait up to 5 seconds until check() is true. Playwright's wait_for_function does not work here, because the
        policy of the pages forbids it to make a script from text."""
        end = time.monotonic() + 5
        while not check():
            self.assertLess(time.monotonic(), end, f"waited for {what}")
            self.page.wait_for_timeout(50)

    def see(self, selector: str, *expected: str):
        """Check that exactly these texts are seen, and give the page up to 5 seconds to get there."""
        with contextlib.suppress(AssertionError):
            self.wait_until(lambda: self.texts(selector) == [*expected], selector)
        self.assertEqual(self.texts(selector), [*expected])


def in_ms(moment: datetime = NOW, **later) -> int:
    """Return a moment as the pages save it, such as in_ms(hours=12)."""
    return int((moment + timedelta(**later)).timestamp() * 1000)
