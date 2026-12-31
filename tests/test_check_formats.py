"""The check of the FAA's file formats, with made-up files that are changed in one way at a time."""

import contextlib
import io
import re
import tempfile
import unittest
import urllib.error
import zipfile
from datetime import timedelta
from email.message import Message
from pathlib import Path
from unittest import mock

from artcc_charts import check_formats
from artcc_charts.check_others import write_state
from artcc_charts.cycle import Cycle, parse_faa_date
from artcc_charts.fetch import NotAtFAA

from .sample import ARRIVALS, DEPARTURES, FIXES, NAVAIDS, XML, record

APP_JS = Path(check_formats.__file__).parent / "static" / "app.js"
CYCLE = Cycle(parse_faa_date("0901Z  11/26/26"))  # the one in sample.XML, 2612

# One airport with a chart of every type, and everything the check looks for in a name.
CHARTS = "".join([
    record("IAP", "ILS OR LOC RWY 16L", "IL16L.PDF", "C"),
    record("STR", "AALLE FOUR (RNAV)", "AALLE.PDF", filed="AALLE.AALLE4"),
    record("STR", "AALLE FOUR (RNAV), CONT.1", "AALLE_C.PDF", filed="AALLE.AALLE4"),
    record("DP", "BAYLR SIX (RNAV)", "BAYLR.PDF", filed="BAYLR6.BAYLR"),
    record("DP", "BAYLR SIX (RNAV), CONT.1", "BAYLR_C.PDF", filed="BAYLR6.BAYLR"),
    record("MIN", "TAKEOFF MINIMUMS", "SW1TO.PDF"),
    record("APD", "AIRPORT DIAGRAM", "AD.PDF"),
    record("HOT", "HOT SPOT", "HOT.PDF"),
    record("LAH", "LAHSO", "LAH.PDF"),
    record("IAP", "GONE RWY 09", "DELETED_JOB.PDF", "D"),
])
INDEX = XML.format(cycle="2612", cycle_name="cycle", states=(
    '<state_code ID="CO"><city_name ID="DENVER"><airport_name ID="DENVER INTL" apt_ident="DEN" '
    f'icao_ident="KDEN" alnum="9077">{CHARTS}</airport_name></city_name></state_code>'))
AIRPORTS = ('"ARPT_ID","SITE_TYPE_CODE","RESP_ARTCC_ID","TWR_TYPE_CODE","LAT_DECIMAL","LONG_DECIMAL"\n'
            '"DEN","A","ZDV","ATCT","39.86","-104.67"\n"CLE","A","ZOB","ATCT-TRACON","41.41","-81.85"\n'
            '"9V5","A","ZDV","NON-ATCT","42.74","-102.44"\n')
BOUNDARIES = '"LOCATION_ID","ALTITUDE","TYPE","POINT_SEQ","LAT_DECIMAL","LONG_DECIMAL"\n' + "".join(
    f'"{center}","LOW","ARTCC","{number}","{lat}","{lon}"\n' for center, west in (("ZDV", -109), ("ZOB", -85))
    for number, (lat, lon) in enumerate([(41, west), (41, west + 5), (37, west + 5), (37, west)]))
CONTROL = ('"FACILITY_ID","SITE_TYPE_CODE","FACILITY_TYPE","FACILITY_NAME","CITY","APCH_P_PROVIDER","APCH_P_PROV_TYPE_CD"\n'
           '"DEN","A","ATCT","DENVER INTL","DENVER","D01","T"\n"D01","","TRACON","DENVER TRACON","DENVER","",""\n')
RUNWAYS = ('"ARPT_ID","SITE_TYPE_CODE","RWY_END_ID","TRUE_ALIGNMENT","LAT_DECIMAL","LONG_DECIMAL"\n'
           '"DEN","A","16R","181","39.89","-104.69"\n"DEN","A","34L","1","39.85","-104.69"\n"DEN","A","07","90","",""\n"DEN","A","H1","","",""\n')
AIRSPACE = ('"ARPT_ID","CLASS_B_AIRSPACE","CLASS_C_AIRSPACE","CLASS_D_AIRSPACE"\n'
            '"DEN","Y","",""\n"COS","","Y",""\n"FNL","","","Y"\n')

# The real limits are for the whole country.
SMALL_LIMITS = {
    "CENTERS": {"ZDV": "Denver", "ZOB": "Cleveland"},
    "MIN_CHARTS": dict.fromkeys(check_formats.MIN_CHARTS, 1),
    "MIN_TOWERED": 2,
    "MIN_IN_CLASS": {"B": 1, "C": 1, "D": 1},
    "MIN_WITH_HEADINGS": 1,
    "MIN_APPROACH_CONTROLS": 1,
    "MIN_PROCEDURES": {"star": 1, "dp": 1},
    "KNOWN_DIRECTIONS": [("star", "AALLE", "NE"), ("dp", "PLAIN", "E")],
    "MIN_WITH_APPROACH_CONTROL": 1,
    "MIN_NAVAIDS": 1,
    "MIN_FIXES": 1,
}


class Response:
    """A made-up answer of the FAA's server to a request for a chart."""

    def __init__(self, url="https://aeronav.faa.gov/d-tpp/2612/AD.PDF", start=b"%PDF-1.6", **headers):
        """Take what the answer holds. Headers are given as X_Frame_Options="DENY"."""
        self.url, self.start, self.headers = url, start, Message()
        for name, value in {"Content_Type": "application/pdf", **headers}.items():
            self.headers[name.replace("_", "-")] = value

    def read(self, size):
        """Return the start of the file."""
        return self.start[:size]

    def __enter__(self):
        """Allow `with`, like a real response."""
        return self

    def __exit__(self, *_):
        """Nothing to close."""


class CheckFormatsTest(unittest.TestCase):
    """What the check says about each file."""

    def setUp(self):
        """Make a folder for the files, and fit the limits to them."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        limits = mock.patch.multiple(check_formats, **SMALL_LIMITS)
        limits.start()
        self.addCleanup(limits.stop)

    def index(self, old="", new="") -> str:
        """Check the chart index after replacing some text in it, and return what was found."""
        self.assertIn(old, INDEX)
        path = self.folder / "metafile.xml"
        path.write_text(INDEX.replace(old, new) if old else INDEX, encoding="utf-8")
        return "\n".join(check_formats.check_index(path, CYCLE))

    def csv(self, name, text) -> tuple[list[str], Path]:
        """Check the columns of an airport file, and return what was found and where the file is."""
        path = self.folder / f"{name}.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(check_formats.CSV_FILES[name][0], text)
        return check_formats.check_csv(name, path), path

    def test_good_files_pass(self):
        """Files as they are now lead to no message."""
        self.assertEqual(self.index(), "")
        found, path = self.csv("airports", AIRPORTS)
        self.assertEqual(found + check_formats.check_airports(path, {"DEN", "9V5"}), [])
        found, path = self.csv("airspace", AIRSPACE)
        self.assertEqual(found + check_formats.check_airspace(path), [])
        found, path = self.csv("runways", RUNWAYS)
        self.assertEqual(found + check_formats.check_runway_headings(path), [])
        found, path = self.csv("control", CONTROL)
        self.assertEqual(found + check_formats.check_approach_controls(path), [])

    def test_changes_in_the_boundaries(self):
        """A good file passes. A new kind of area, a missing center, and outlines that moved are noticed."""
        _, airports = self.csv("airports", AIRPORTS)
        found, path = self.csv("boundaries", BOUNDARIES)
        self.assertEqual(found + check_formats.check_boundaries(path, airports), [])
        found, path = self.csv("boundaries", BOUNDARIES.replace('"ZOB","LOW","ARTCC"', '"ZOB","LOW","CENTER"'))
        self.assertIn("new values in TYPE of ARB_SEG.csv: 'CENTER' (4)", found[0])
        self.assertIn("no boundary for ZOB", check_formats.check_boundaries(path, airports)[0])
        _, path = self.csv("boundaries", BOUNDARIES.replace("-104", "-105"))
        self.assertIn("DEN is in no center, expected ZDV", check_formats.check_boundaries(path, airports)[0])

    def test_changes_in_the_index(self):
        """Each change to the chart index is noticed, and the message names it."""
        for old, new, message in (
                ("faanfd18", "faa_nfd", "no <faanfd18>"),
                ("useraction", "action", "no <useraction>"),
                ("icao_ident", "icao", "no icao_ident attribute"),
                (' alnum="9077"', "", "no alnum attribute"),
                (">IL16L.PDF<", ">00237IL16L.PDF<", "another airport or type: 'DEN ILS OR LOC RWY 16L' (1)"),
                ('apt_ident="DEN"', 'apt_ident="DENVER1"', "'DENVER1'"),
                ('icao_ident="KDEN"', 'icao_ident=""', "ICAO code"),
                ("<state_code", "<region><state_code", "cannot be read"),
                ('from_edate="0901Z  11/26/26"', 'from_edate="2026-11-26T09:01Z"', "no usable cycle dates"),
                ('to_edate="0901Z  12/24/26"', 'to_edate="0901Z  12/25/26"', "2026-12-25"),
                ('cycle="2612"', 'cycle="2613"', "says it is cycle 2613"),
                ("<chart_code>LAH<", "<chart_code>LSO<", "unknown chart types in <chart_code>: 'LSO' (1)"),
                (">AD.PDF<", ">charts/AD.PDF<", "'charts/AD.PDF' (1)"),
                (">C</useraction>", ">M</useraction>", "marked in a new way in <useraction>: 'M' (1)"),
                (">C</useraction>", "></useraction>", "no chart is marked as changed"),
                ("RWY 16L", "RUNWAY 16L", "a runway, such as RWY 16L"),
                ("ILS OR LOC RWY", "INSTRUMENT RWY", "a kind of approach"),
                (" FOUR", " IV", "a revision number"),
                (", CONT.1", " PAGE 2", "a page number"),
                ("BAYLR6.BAYLR", "BAYLR.BAYLR6", "no short code"),
                ("AALLE.AALLE4", "", "no short code"),
        ):
            with self.subTest(new=new):
                self.assertIn(message, self.index(old, new))

    def test_charts_that_moved_to_another_level(self):
        """An extra layer around the airports would leave the build without any."""
        found = self.index("<city_name", "<county><city_name").splitlines()
        self.assertIn("cannot be read", found[0])  # not closed, so not XML
        path = self.folder / "metafile.xml"
        path.write_text(INDEX.replace("<city_name", "<county><city_name").replace("</city_name>", "</city_name></county>"))
        self.assertIn("1 <airport_name> elements, 0 of them where they belong",
                      "\n".join(check_formats.check_index(path, CYCLE)))

    def test_changes_in_the_airport_file(self):
        """A renamed column and a new value are noticed, and so are identifiers written another way."""
        self.assertIn("no longer has columns: TWR_TYPE_CODE", self.csv("airports", AIRPORTS.replace("TWR_", "TOWER_"))[0][0])
        self.assertIn("new values in TWR_TYPE_CODE of APT_BASE.csv: 'TOWER' (1)",
                      self.csv("airports", AIRPORTS.replace('"ATCT"', '"TOWER"'))[0][0])
        _, path = self.csv("airports", AIRPORTS.replace("DEN", "KDEN").replace("ZOB", "CLEV"))
        found = "\n".join(check_formats.check_airports(path, {"DEN", "9V5"}))
        for message in ("no airport is under ZOB", "does not have DEN under ZDV", "1 of 2 airports with charts are not"):
            self.assertIn(message, found)

    def test_changes_in_the_airspace_file(self):
        """Another mark than Y is noticed, and so is a class without airports."""
        found, path = self.csv("airspace", AIRSPACE.replace('"Y"', '"YES"'))
        self.assertIn("new values in CLASS_B_AIRSPACE of CLS_ARSP.csv: 'YES' (1)", found[0])
        self.assertIn("only 0 Class B airports, expected at least 1", check_formats.check_airspace(path))

    def test_changes_in_the_runways(self):
        """Directions written another way are noticed, and so are ones that no longer fit the runway."""
        self.assertIn("new values in TRUE_ALIGNMENT of APT_RWY_END.csv: '181T' (1)",
                      self.csv("runways", RUNWAYS.replace('"181"', '"181T"'))[0][0])
        _, path = self.csv("runways", RUNWAYS.replace('"181"', '"1"'))
        self.assertIn("does not have runway 16R at DEN pointing to 181 degrees", "".join(check_formats.check_runway_headings(path)))
        found, path = self.csv("runways", RUNWAYS.replace("39.8", "N39.8"))
        self.assertIn("new values in LAT_DECIMAL", found[0])
        self.assertIn("no positions of runways", check_formats.check_runway_headings(path)[0])
        _, path = self.csv("runways", RUNWAYS.replace("16R", "16").replace('"07"', '"7"'))
        self.assertIn("only 0 airports have runway directions", check_formats.check_runway_headings(path)[0])

    def test_changes_in_the_navaid_and_fix_files(self):
        """Renamed columns, new kinds of navaid and swapped positions are reported. The files as they are now pass."""
        good = FIXES.replace('"</SCR",40,-100,"ZDV"\n', "")
        for name, text, check in (("navaids", NAVAIDS.replace('"PL","VOR","OPERATIONAL IFR","PLACELESS","","","","",""', '"PL","VOR","OPERATIONAL IFR","PLACE","","","","1","1"'),
                                   check_formats.check_navaids), ("fixes", good, check_formats.check_fixes)):
            with self.subTest(name=name):
                found, path = self.csv(name, text)
                self.assertEqual(found + check(path), [])
                self.assertIn("no longer has columns: LAT_DECIMAL", self.csv(name, text.replace("LAT_DECIMAL", "LAT"))[0][0])
                _, path = self.csv(name, text.replace("39.", "29."))
                self.assertIn("in its place", check(path)[0])
        self.assertIn("NAV_TYPE", self.csv("navaids", NAVAIDS.replace("VORTAC", "LASER"))[0][0])

    def test_changes_in_the_approach_control_file(self):
        """A renamed column, a new kind of facility and codes written another way are noticed."""
        self.assertIn("no longer has columns: APCH_P_PROVIDER",
                      self.csv("control", CONTROL.replace("APCH_P_PROVIDER", "PROVIDER"))[0][0])
        self.assertIn("new values in FACILITY_TYPE of ATC_BASE.csv: 'APPROACH' (1)",
                      self.csv("control", CONTROL.replace('"TRACON"', '"APPROACH"'))[0][0])
        _, path = self.csv("control", CONTROL.replace('"D01","T"', '"DENVER","T"'))
        found = "\n".join(check_formats.check_approach_controls(path))
        for message in ("only 0 approach controls", "only 0 airports have", "does not have DEN under D01"):
            self.assertIn(message, found)

    def directions(self, **changes) -> str:
        """Check the files with routes after replacing some text in them, and return what was found."""
        files, found = {}, []
        # Without the lines of the made-up files that are wrong on purpose.
        fixes = FIXES.replace('"</SCR",40,-100,"ZDV"\n', "")
        navaids = "".join(line for line in NAVAIDS.splitlines(keepends=True) if "PLACELESS" not in line)
        for name, text in (("airports", AIRPORTS), ("fixes", fixes), ("navaids", navaids),
                           ("arrivals", ARRIVALS), ("departures", DEPARTURES)):
            odd, files[name] = self.csv(name, text.replace(*changes.get(name, ("", ""))))
            found += odd
        return "\n".join(found + check_formats.check_directions(files))

    def test_changes_in_the_routes(self):
        """Points, codes and places written another way are noticed, and so is a direction that is no longer right."""
        self.assertEqual(self.directions(), "")
        for name, old, new, message in (
                ("arrivals", '"WP   "', '"FIX"', "new values in POINT_TYPE of STAR_RTE.csv: 'FIX' (2)"),
                ("arrivals", "AALLE.AALLE4", "AALLE4", "only 0 arrivals have a route"),
                ("departures", '"PLAIN"', '"PLAINS"', "1 of 2 points in the routes of departures are not in"),
                ("fixes", "-103.75", "-105.75", "AALLE4 at DEN has the direction NW, expected NE"),
                ("fixes", "40.45", "40-27-00N", "new values in LAT_DECIMAL of FIX_BASE.csv"),
                ("airports", '"39.86"', '""', "does not say where DEN is"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(message, self.directions(**{name: (old, new)}))

    def test_charts_must_open_inside_a_page(self):
        """A chart that a browser would not show in a page is noticed."""
        url = "https://aeronav.faa.gov/d-tpp/2612/AD.PDF"
        for response, message in (
                (Response(), ""),
                (Response(start=b"<html>"), "not a PDF"),
                (Response(Content_Type="text/html"), "not a PDF"),
                (Response(url="https://charts.faa.gov/AD.PDF"), "moved to charts.faa.gov"),
                (Response(X_Frame_Options="SAMEORIGIN"), "inside a page"),
                (Response(Content_Security_Policy="frame-ancestors 'self'"), "inside a page"),
                (Response(Content_Disposition="attachment; filename=AD.PDF"), "download"),
        ):
            with self.subTest(message=message), mock.patch.object(check_formats, "_open", return_value=response):
                self.assertIn(message, check_formats.check_pdf(url))
                self.assertEqual(bool(message), bool(check_formats.check_pdf(url)))

    def test_a_missing_chart_is_not_a_busy_server(self):
        """A 404 is an answer about the chart. A 503 is not."""
        for code in (404, 503):
            error = urllib.error.HTTPError("https://aeronav.faa.gov/x", code, "no", Message(), None)
            with self.subTest(code=code), mock.patch.object(check_formats, "_open", side_effect=error):
                if code == 404:
                    self.assertIn("does not open", check_formats.check_pdf("https://aeronav.faa.gov/x"))
                else:
                    self.assertRaises(check_formats.NotReached, check_formats.check_pdf, "https://aeronav.faa.gov/x")

    def test_one_missing_chart_of_a_type_is_fine(self):
        """The FAA lists a few charts that it has not posted, so the next one of that type is tried."""
        path = self.folder / "metafile.xml"
        path.write_text(INDEX, encoding="utf-8")
        with mock.patch.object(check_formats, "check_pdf",
                               side_effect=lambda url: "" if url.endswith("_C.PDF") else "does not open"):
            found = check_formats.check_pdfs(path, CYCLE)
        self.assertEqual([text.split("'")[1] for text in found], ["iap", "apd", "min", "hot", "lah"])


class PatternsTest(unittest.TestCase):
    """The parts of the check that repeat something from another file."""

    def test_patterns_are_those_of_the_pages(self):
        """The check must look for what app.js looks for, so a change there has to be made here too."""
        code = APP_JS.read_text(encoding="utf-8")
        for pattern in (check_formats.REVISION, check_formats.RUNWAY, check_formats.LATER_PAGE):
            self.assertIn(f"/{pattern}/", code)
        kinds = re.search(r"const APPROACH_KINDS = \[(.*?)\n  \];", code, re.DOTALL).group(1)
        found = re.findall(r"/(.+)/\]", kinds)
        self.assertEqual(found, [*check_formats.APPROACH_KINDS, "^"])  # the last one in app.js matches everything

    def test_every_chart_type_is_expected(self):
        """A chart type added to config.py also needs a number here. Other (dau) should stay empty."""
        self.assertEqual({*check_formats.MIN_CHARTS, "dau"}, {code for code, *_ in check_formats.CHART_TYPES})


class GetFilesTest(unittest.TestCase):
    """Which cycle's files are checked, and what happens when the FAA does not send one."""

    def run_main(self, download, days_left=20, check_index=(), others=(), state=None) -> tuple[int, str, list[str]]:
        """Run the command with a made-up download, and return how it ended, its report and the addresses asked for.

        others is what is wrong with the other sources, and state is what the run before saved.
        """
        now, asked = CYCLE.end - timedelta(days=days_left), []

        def fake_download(url, path):
            """Write down the address, then do what the test wants."""
            asked.append(url)
            download(url)

        with tempfile.TemporaryDirectory() as name, contextlib.ExitStack() as patches:
            report = Path(name) / "report"
            write_state(Path(name), state or {})
            patches.enter_context(mock.patch.object(check_formats, "check_others", return_value=list(others)))
            patches.enter_context(mock.patch("sys.argv", ["check", "--cache", name, "--report", str(report)]))
            patches.enter_context(mock.patch.object(check_formats, "datetime", mock.Mock(now=lambda _: now)))
            patches.enter_context(mock.patch.object(check_formats, "download", fake_download))
            for check in ("reject_wrong_file", "read_index", "check_csv", "check_airports", "check_airspace",
                          "check_runway_headings",
                          "check_approach_controls", "check_boundaries", "check_navaids", "check_fixes",
                          "check_directions", "check_pdfs"):
                patches.enter_context(mock.patch.object(check_formats, check, mock.Mock(
                    return_value=mock.Mock(airports=["DEN"]) if check == "read_index" else [])))
            patches.enter_context(mock.patch.object(check_formats, "check_index", return_value=list(check_index)))
            patches.enter_context(contextlib.redirect_stdout(io.StringIO()))
            patches.enter_context(contextlib.redirect_stderr(io.StringIO()))
            ended = check_formats.main()
            return ended, report.read_text() if report.exists() else "", asked

    @staticmethod
    def not_posted(url):
        """Act as if the coming cycle's chart index is not there yet."""
        if "/2613/" in url:
            raise NotAtFAA(f"could not download {url}")

    @staticmethod
    def down(url):
        """Act as if the FAA's server is down."""
        raise RuntimeError(f"could not download {url}")

    def test_coming_cycle_is_checked_first(self):
        """With everything posted, only the coming cycle's nine files are asked for."""
        ended, report, asked = self.run_main(lambda url: None)
        self.assertEqual((ended, report, len(asked)), (check_formats.FINE, "", 9))
        self.assertTrue(all("2613" in url or "24_Dec_2026" in url for url in asked))

    def test_current_file_stands_in_for_one_not_posted(self):
        """A chart index that is not posted yet is normal, until just before its cycle starts."""
        ended, report, asked = self.run_main(self.not_posted)
        self.assertEqual((ended, report, len(asked)), (check_formats.FINE, "", 10))
        self.assertIn("/2612/", asked[1])
        ended, report, _ = self.run_main(self.not_posted, days_left=2)
        self.assertEqual(ended, check_formats.CHANGED)
        self.assertIn("has not posted https://aeronav.faa.gov/d-tpp/2613/", report)

    def test_server_that_is_down(self):
        """No answer is no news about the files, but just before a new cycle someone should know."""
        self.assertEqual(self.run_main(self.down)[0], check_formats.NOT_REACHED)
        ended, report, _ = self.run_main(self.down, days_left=2)
        self.assertEqual(ended, check_formats.CHANGED)
        self.assertIn("could not be reached", report)

    def test_other_sources_do_not_depend_on_the_faa(self):
        """They are reported also when the FAA is down, together with what was wrong with its files before."""
        state = {check_formats.FAA_FILES: {"found": ["old news"]}}
        for others, saved, ended, report in (((), None, check_formats.NOT_REACHED, ""),
                                             (["maps"], None, check_formats.CHANGED, "maps\n"),
                                             ((), state, check_formats.CHANGED, "old news\n"),
                                             (["maps"], state, check_formats.CHANGED, "old news\nmaps\n")):
            with self.subTest(others=others, saved=saved):
                self.assertEqual(self.run_main(self.down, others=others, state=saved)[:2], (ended, report))
        # Once the FAA answers, only what is wrong now counts.
        self.assertEqual(self.run_main(lambda url: None, state=state)[:2], (check_formats.FINE, ""))

    def test_report_has_one_line_for_each_change(self):
        """FAA text in a message cannot start a line of its own."""
        ended, report, _ = self.run_main(lambda url: None, check_index=["first\n# not a line", "second"])
        self.assertEqual((ended, report), (check_formats.CHANGED, "first # not a line\nsecond\n"))


if __name__ == "__main__":
    unittest.main()
