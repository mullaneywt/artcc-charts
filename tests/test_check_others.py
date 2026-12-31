"""The check of the sources that are not FAA cycle files, check_others.py, with made-up answers."""

import contextlib
import gzip
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from unittest import mock

from artcc_charts import check_others
from artcc_charts.check_others import Changed, NotReached, Source
from artcc_charts.config import FAA_TILES, MAP_LAYERS

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 29, 14, tzinfo=timezone.utc)
METARS = ("KDEN 290453Z 21007KT 10SM BKN220 M02/M13 A3008 RMK AO2\n"
          "KJFK 290451Z 35022G32KT 10SM OVC036 06/02 A2944 RMK AO2 PK WND 35038/0415\n")
PILOT = {"latitude": 39.8, "longitude": -104.6, "groundspeed": 250, 
         "flight_plan": {"arrival": "KDEN", "departure": "KASE", "route": "DBL LARKS3"}}
ORDER = """<title>Order JO 7360.1K</title><dl class="documentInfoList"><dt>Number</dt> <dd>JO 7360.1K</dd>
<dt>Content</dt><dd><a href="https://www.faa.gov/media/Order/Basic.pdf">JO 7360.1K</a></dd>
<dt>Current notices</dt><dd><td>JO 7360.7</td></dd><dt>Cancels</dt><dd><td>JO 7360.1J</td></dd></dl>
<a href="/other.pdf">Not about this order</a>"""


def answer(content="", **headers):
    """Return a stand-in for ask() that sends this. Headers are given as X_Frame_Options="DENY"."""
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return mock.patch.object(check_others, "ask", return_value=(message, content.encode()))


class SourceTest(unittest.TestCase):
    """What is said about each kind of source."""

    def test_metars(self):
        """The three parts we show are looked for in the reports, but not in their remarks."""
        anyone = {"Access_Control_Allow_Origin": "*"}
        for text, headers, problem in (
                (METARS, anyone, None),
                (METARS, {}, "lets other websites read"),
                (METARS, {"Access_Control_Allow_Origin": "https://vatsim.net"}, "lets other websites read"),
                (METARS.replace("KT ", " KNOTS "), anyone, "the wind in another way"),
                (METARS.replace(" A", " Q"), anyone, None),
                (METARS.replace(" A3008", "").replace(" A2944", ""), anyone, "the altimeter in another way"),
                (METARS.replace("Z ", " "), anyone, "the time in another way"),
                (METARS.splitlines()[0], anyone, "a line for each airport"),
                ("<html>", anyone, "a line for each airport")):
            with self.subTest(text=text, headers=headers), answer(text, **headers):
                found = check_others.check_metars()
                self.assertEqual(len(found), 1 if problem else 0, found)
                self.assertIn(problem or "", "".join(found))

    def test_feed(self):
        """A pilot without a flight plan is normal, but a part that no pilot has is not."""
        def check(pilots):
            """Check a feed with this in place of its pilots."""
            with answer(json.dumps({"pilots": pilots}), Access_Control_Allow_Origin="*"):
                return "".join(check_others.check_feed())
        self.assertEqual(check([{**PILOT, "flight_plan": None}, PILOT]), "")
        for name in ("latitude", "longitude", "groundspeed"):
            self.assertIn(f"no {name}", check([{**PILOT, name: "1"}]))
        for plan in (None, {}, {"arrival": None}, {"destination": "KDEN"}):
            self.assertIn("arrival airport", check([{**PILOT, "flight_plan": plan}]))
        self.assertIn("departure airport", check([{**PILOT, "flight_plan": {"arrival": "KDEN"}}]))
        for route in (None, "DBL J60 LARKS"):
            self.assertIn("in the route", check([{**PILOT, "flight_plan": {**PILOT["flight_plan"], "route": route}}]))
        self.assertIn("no list of pilots", check({"1": PILOT}))
        with answer("<html>"):
            self.assertEqual(len(check_others.check_feed()), 2)  # nor may a page read it

    def test_weather_page(self):
        """It must be the right page, and allow being shown inside ours."""
        page = "<title>METAR and TAF Data</title>"
        for text, headers, count in ((page, {}, 0), (page, {"X_Frame_Options": "DENY"}, 1), ("<title>Home</title>", {}, 1),
                                     (page, {"Content_Security_Policy": "frame-ancestors 'self'"}, 1)):
            with self.subTest(text=text, headers=headers), answer(text, **headers):
                self.assertEqual(len(check_others.check_weather_page()), count)

    def test_maps(self):
        """Every map must send pictures, and only the FAA's must also tell their date."""
        dated = {"Access_Control_Allow_Origin": "*", "Last_Modified": "Wed, 23 Dec 2026 18:26:51 GMT"}
        for _, name, url, _, _, zoom, *_ in MAP_LAYERS:
            faa = url.startswith(FAA_TILES)
            for headers, count in (({"Content_Type": "image/png", **dated}, 0), ({"Content_Type": "image/png"}, int(faa)),
                                   ({"Content_Type": "text/html", **dated}, 1),
                                   ({"Content_Type": "image/png", "Cross_Origin_Resource_Policy": "same-origin", **dated}, 1)):
                with self.subTest(map=name, headers=headers), answer("", **headers):
                    self.assertEqual(len(check_others.check_map(url, zoom)), count)
        # The Denver VOR on the sectional, as x and y are written there.
        self.assertEqual(check_others.tile_address("{z}/{y}/{x}", 11, check_others.MAP_PLACE), "11/776/428")

    def test_photos(self):
        """A photo that is gone or has no credit is named by its aircraft. A renamed one is fine."""
        def facts(**given):
            """Return what Commons says about a photo with these facts."""
            return {"thumburl": "https://thumb.wikimedia.org/a.jpg", "extmetadata": {k: {"value": v} for k, v in given.items()} or []}

        good = facts(Artist="<b>Pat</b>", LicenseShortName="CC BY 2.0")
        for info, problem in ((good, None), (None, "no longer has the photo of B738"),
                              (facts(LicenseShortName="Public domain"), None),
                              (facts(LicenseShortName="CC BY 2.0", Artist="<i></i>"), "license of the photo of B738"),
                              (facts(), "license of the photo of B738"),
                              ({**good, "thumburl": "https://example.org/a.jpg"}, "at another address")):
            pages = [{"title": "File:New.jpg", **({"imageinfo": [info]} if info else {"missing": True})}]
            text = json.dumps({"query": {"redirects": [{"from": "File:Old.jpg", "to": "File:New.jpg"}], "pages": pages}})
            with self.subTest(info=info), answer(text, Access_Control_Allow_Origin="*"), \
                    mock.patch.object(check_others, "read_photos", return_value={"B738": "Old.jpg"}):
                found = check_others.check_photos()
                self.assertEqual(len(found), 1 if problem else 0, found)
                self.assertIn(problem or "", "".join(found))
        with answer("<html>"), self.assertRaises(Changed):
            check_others.ask_photos(["Old.jpg"])

    def test_aircraft_that_share_a_photo(self):
        """One photo for two aircraft is asked for once, and the check ends."""
        photo = {"thumburl": "https://upload.wikimedia.org/a.jpg",
                 "extmetadata": {"LicenseShortName": {"value": "CC BY 2.0"}, "Artist": {"value": "Someone"}}}
        # A second question would fail, where it once went on forever.
        with mock.patch.object(check_others, "ask_photos", side_effect=[(True, {"Same.jpg": photo})]) as asked, \
                mock.patch.object(check_others, "read_photos", return_value={"E75L": "Same.jpg", "E75S": "Same.jpg"}):
            self.assertEqual(check_others.check_photos(), [])
        asked.assert_called_once_with(["Same.jpg"])

    def test_photos_are_asked_for_again(self):
        """Commons often refuses for a moment, so the check waits, but not forever."""
        with mock.patch.object(check_others, "ask", side_effect=NotReached("429")) as asked, \
                mock.patch.object(check_others.time, "sleep") as slept, self.assertRaises(NotReached):
            check_others.check_photos()
        self.assertEqual((asked.call_count, slept.call_count), (check_others.PHOTO_RETRIES + 1, check_others.PHOTO_RETRIES))

    def test_orders(self):
        """A new edition, file or notice is reported, but not what the order replaced."""
        def check(text, notices=frozenset({"JO 7360.7"})):
            """Check a page with this text."""
            with answer(text):
                return check_others.check_order("7360.1", "7360.1K", {"Basic.pdf"}, notices)
        self.assertEqual(check(ORDER), [])
        self.assertEqual(check(ORDER.replace("<dd>JO 7360.1K", "<dd>JO 7360.1L")),
                         ["has a new edition, 7360.1L. This site has the numbers of 7360.1K"])
        changed = ORDER.replace("</a></dd>", '</a><a href="/media/Chg%201.pdf">1</a></dd>')
        self.assertEqual(check(changed), ["has a new file: Chg%201.pdf"])
        notice = ORDER.replace("<td>JO 7360.7</td>", "<td>JO 7360.7</td><td>JO 7360.8</td>")
        self.assertEqual(check(notice), ["has a new notice: JO 7360.8"])
        self.assertEqual(check(notice, None), [])
        self.assertIn("files can no longer be found", check(ORDER.replace(".pdf", ".doc"))[0])
        self.assertIn("edition can no longer be found", check("<html>")[0])

    def test_database(self):
        """The edition is in the text of the link."""
        for text, problem in ((f"Aircraft Characteristics ({check_others.DATABASE_EDITION})", ""),
                              ("Aircraft Characteristics (May 2027)", "new edition, May 2027"), ("", "no longer be found")):
            with self.subTest(text=text), answer(text):
                self.assertIn(problem, "".join(check_others.check_database()))
                self.assertEqual(bool(problem), bool(check_others.check_database()))


class AskTest(unittest.TestCase):
    """Which answers mean that something changed, and which only that there was no answer."""

    def ask(self, **answered):
        """Ask with this as the outcome of the request."""
        with mock.patch.object(check_others._opener, "open", **answered) as opened:
            result = check_others.ask("https://example.com/")
        self.assertEqual(opened.call_args.args[0].get_header("Origin"), "null")
        return result

    def test_errors(self):
        """Being refused may pass, but an address that is gone does not come back."""
        for code, kind in ((302, Changed), (404, Changed), (410, Changed), (403, NotReached), (429, NotReached), (503, NotReached)):
            with self.subTest(code=code), self.assertRaises(kind):
                self.ask(side_effect=urllib.error.HTTPError("https://x", code, "no", Message(), None))
        for error in (TimeoutError(), urllib.error.URLError("no such server")):
            with self.subTest(error=error), self.assertRaises(NotReached):
                self.ask(side_effect=error)

    def test_zipped_answer(self):
        """A zipped answer is unzipped, one that was cut short is no answer, and a huge one is not read to its end."""
        def response(content, name="Content-Encoding", value="gzip"):
            """Return an open response with this content and header."""
            result = mock.MagicMock(wraps=io.BytesIO(content), headers=Message())
            result.headers[name] = value
            result.__enter__.return_value = result
            return result
        zipped = gzip.compress(b"hello" * 100)
        self.assertEqual(self.ask(return_value=response(zipped))[1], b"hello" * 100)
        with self.assertRaises(NotReached):
            self.ask(return_value=response(zipped[:-12]))
        self.assertEqual(self.ask(return_value=response(b"hello", "Content-Length", "5"))[1], b"hello")
        with self.assertRaises(NotReached):
            self.ask(return_value=response(b"hel", "Content-Length", "5"))
        with mock.patch.object(check_others, "MAX_BYTES", 10), self.assertRaises(Changed):
            self.ask(return_value=response(zipped))


class TurnsTest(unittest.TestCase):
    """When each source is asked, and when an outage is reported."""

    def setUp(self):
        """Start with nothing saved, and one weekly source that is fine."""
        self.state, self.asked = {}, 0
        self.outcome = []

    def day(self, number):
        """Check on this day, and return what is reported."""
        def check():
            """Do what the test wants."""
            self.asked += 1
            if isinstance(self.outcome, Exception):
                raise self.outcome
            return self.outcome
        self.state = json.loads(json.dumps(self.state))  # as it comes back from the file
        with mock.patch.object(check_others, "SOURCES", [Source("Map", 7, check)]), contextlib.redirect_stdout(io.StringIO()):
            return check_others.check_others(NOW + timedelta(days=number), self.state)

    def test_a_fine_source_is_left_alone(self):
        """A weekly source is asked on the first day, and again after a week."""
        for number in range(8):
            self.assertEqual(self.day(number), [])
        self.assertEqual(self.asked, 2)

    def test_a_problem_is_asked_about_every_day(self):
        """So that the issue closes soon after it is over. A day without an answer changes nothing."""
        self.outcome = ["is odd"]
        self.assertEqual([self.day(0), self.day(1)], [["Map is odd"]] * 2)
        self.outcome = NotReached("down")
        self.assertEqual(self.day(2), ["Map is odd"])
        self.outcome = Changed("is gone")
        self.assertEqual(self.day(3), ["Map is gone"])
        self.outcome = []
        self.assertEqual(self.day(4), [])
        self.assertEqual(self.asked, 5)

    def test_outage(self):
        """Only a long outage is reported, always in the same words, so that the issue gets no comment each day."""
        self.day(0)
        self.outcome = NotReached("down")
        reports = [self.day(number) for number in range(7, 13)]
        self.assertEqual(reports[:3], [[]] * 3)
        self.assertIn("has not answered since 2027-01-05", reports[3][0])
        self.assertEqual(reports[3], reports[5])
        self.outcome = []
        self.assertEqual(self.day(13), [])
        self.outcome = NotReached("down")
        self.assertEqual(self.day(20), [])  # a new outage counts from its own start

    def test_saved_file(self):
        """What is saved comes back, and a damaged file only means that everything is asked again."""
        with tempfile.TemporaryDirectory() as name:
            cache = Path(name) / "cache"
            self.assertEqual(check_others.read_state(cache), {})
            check_others.write_state(cache, {"Map": {"fine": "2026-12-29"}})
            self.assertEqual(check_others.read_state(cache), {"Map": {"fine": "2026-12-29"}})
            self.assertEqual([path.name for path in cache.iterdir()], [check_others.STATE_FILE])
            for text in ("", "[]", '{"Map": 3}', "\ufeff{"):
                (cache / check_others.STATE_FILE).write_text(text, encoding="utf-8")
                self.assertEqual(check_others.read_state(cache), {})
        for entry in ({"fine": 3}, {"fine": "soon", "down": []}, {"fine": "2030-01-01"}, {"found": "x"}):
            self.state = {"Map": entry}
            self.assertEqual(self.day(0), [])
        self.assertEqual(self.asked, 4)


class SameEverywhereTest(unittest.TestCase):
    """What is written both in check_others.py and elsewhere."""

    def test_addresses_and_patterns(self):
        """The check asks for what app.js asks for, and reads it the same way."""
        script = (ROOT / "artcc_charts/static/app.js").read_text(encoding="utf-8")
        for text in (check_others.METAR_URL, check_others.FEED_URL, check_others.WEATHER_URL, *check_others.METAR_PARTS.values()):
            self.assertIn(text, script)
        lookup = (ROOT / "artcc_charts/static/aircraft.js").read_text(encoding="utf-8")
        self.assertIn(f'"{check_others.COMMONS_URL}"', lookup)

    def test_editions(self):
        """Every place that names an edition names the same one."""
        aircraft, wake, database = check_others.AIRCRAFT_ORDER, check_others.WAKE_ORDER, check_others.DATABASE_EDITION
        for name, editions in (("README.md", (aircraft, wake, database)), ("MAINTAINING.md", (aircraft, wake, database)),
                               ("artcc_charts/templates/about.html", (aircraft, wake, database)),
                               ("artcc_charts/static/wake.js", (wake,))):
            text = (ROOT / name).read_text(encoding="utf-8")
            for edition in editions:
                self.assertIn(edition, text, name)


if __name__ == "__main__":
    unittest.main()
