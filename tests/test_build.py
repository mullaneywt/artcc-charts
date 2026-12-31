"""The cycle dates, the FAA file reader, the checks and the build command."""

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from base64 import b64encode
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import checks, fetch, parse, render
from artcc_charts.cycle import Cycle, parse_faa_date
from tests import sample

UTC = timezone.utc
# The moment the tests pretend it is, during cycle 2612.
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def load(files, overrides=None):
    """Read a set of FAA files the way the build command does."""
    return parse.sort_airports_into_centers(parse.read_index(files["metafile"]),
                         *parse.read_airports(files["airports"]),
                         parse.read_airspace_classes(files["airspace"]), overrides or {})


class CycleTest(unittest.TestCase):
    """Cycle names and dates."""

    def test_known_cycles(self):
        """Dates map to the right cycle, including the minute one takes over."""
        for moment, expected in [
            (datetime(2026, 11, 26, 9, 0, tzinfo=UTC), "2611"),
            (datetime(2026, 11, 26, 9, 1, tzinfo=UTC), "2612"),
            (datetime(2026, 12, 24, 9, 1, tzinfo=UTC), "2613"),
            (datetime(2027, 1, 21, 9, 1, tzinfo=UTC), "2701"),
            (datetime(2024, 9, 5, 12, 0, tzinfo=UTC), "2409"),
        ]:
            self.assertEqual(Cycle.at(moment).id, expected)

    def test_bad_date(self):
        """A date in an unknown format is refused."""
        with self.assertRaises(ValueError):
            parse_faa_date("Nov 26, 2026")


class ParseTest(unittest.TestCase):
    """Reading the FAA files, and the checks on the result."""

    def setUp(self):
        """Make a temporary folder for the made-up files."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_centers_order_and_charts(self):
        """Airports and charts land in the right center, order, type and airspace class."""
        data = load(sample.write(self.folder))
        self.assertEqual([a.ident for a in data.centers["ZDV"]], ["DEN", "COS", "AKO", "9V5"])
        self.assertEqual([c.type for c in data.centers["ZDV"][0].charts],
                         ["iap", "star", "star", "dp", "apd", "dau", "min"])
        self.assertEqual(data.centers["ZDV"][1].charts[0].type, "star")  # the FAA's new STR code
        self.assertEqual([a.airspace_class for a in data.centers["ZDV"]], ["B", "C", "D", "E"])  # AKO has a tower
        self.assertEqual(data.excluded, [("HNL", "ZHN")])
        self.assertEqual(data.unplaced, [("NWR", "")])
        self.assertEqual(data.unknown_types["XYZ"], 1)
        self.assertEqual(parse.TYPE_BY_FAA_CODE["DAU"], "dp")  # the notes for RNAV departures

    def test_procedure_codes(self):
        """Departures and arrivals get the FAA's short code, and anything else in its place is left out."""
        den = load(sample.write(self.folder)).centers["ZDV"][0]
        self.assertEqual([(c.name, c.code) for c in den.charts if c.code],
                         [("AALLE FOUR (RNAV)", "AALLE4"), ("AALLE FOUR (RNAV), CONT.1", "AALLE4"), ("PLAINS TWO", "PLAIN2")])
        for chart_type, filed, code in [
                ("dp", "BAYLR6.BAYLR", "BAYLR6"), ("star", "AALLE.AALLE4", "AALLE4"),
                ("dp", "O431.O43", "O431"),  # named after an airport with digits in its identifier
                ("dp", "", ""), ("star", "AALLE4", ""), ("dp", "BAYLR.BAYLR6", ""), ("iap", "BAYLR6.BAYLR", ""),
                ("dp", "<b>6.BAYLR", ""), ("dp", "BAYLR\u0666.BAYLR", ""), ("dp", "MUCHTOOLONG6.BAYLR", "")]:
            with self.subTest(type=chart_type, filed=filed):
                self.assertEqual(parse._procedure_code(chart_type, filed), code)

    def test_search_finds_procedure_codes(self):
        """The search data lists each airport's procedures that have a code, once, whatever their number of pages."""
        site = self.folder / "site"
        render.write_site(load(sample.write(self.folder / "faa")), site)
        airports = (site / "data" / "airports.js").read_text(encoding="utf-8")
        self.assertIn('"B",[["star","AALLE4","AALLE FOUR (RNAV)"],["dp","PLAIN2","PLAINS TWO"]]]', airports)
        self.assertIn('"ZDV","C",[]]', airports)  # COS has an arrival, but no code for it

    def test_missing_procedure_codes_are_formed(self):
        """Procedures without an FAA code get one from a five-letter name or their airport, or none if unsure."""
        def airport(ident, name, city, letter, *charts):
            """Make an airport with departures, each given as a name or as a name and its FAA code."""
            pairs = [chart if isinstance(chart, tuple) else (chart, "") for chart in charts]
            made = [parse.Chart("dp", chart_name, "X.PDF", code) for chart_name, code in pairs]
            return parse.Airport(ident, "", name, city, "CO", made, letter)
        airports = [
            airport("APA", "CENTENNIAL", "DENVER", "D", "DENVER THREE"),
            airport("DEN", "DENVER INTL", "DENVER", "B", "DENVER THREE", "DENVER THREE, CONT.1", ("PLAINS TWO", "PLAIN2")),
            airport("FNL", "NORTHERN COLORADO RGNL", "LOVELAND", "D", "DENVER THREE"),  # not in Denver, same procedure
            airport("MDW", "CHICAGO MIDWAY INTL", "CHICAGO", "C", "MIDWAY EIGHT", "BESSA TWO (RNAV)", "DEVLN 1", "COPTER PRIDE TWO"),
            airport("NTU", "OCEANA NAS (APOLLO SOUCEK FIELD)", "VIRGINIA BEACH", "D", "OCEANA SIX", "APOLLO FOUR"),
            airport("ABQ", "ALBUQUERQUE INTL SUNPORT", "ALBUQUERQUE", "C", ("SUNPORT ONE", "ABQ1"), "ALBUQUERQUE THREE"),
            airport("BDN", "BEND MUNI", "BEND", "E", "CINDER ONE", "RNAV DP AAUP")]
        parse.add_missing_codes(airports)
        self.assertEqual({a.ident: [c.code for c in a.charts] for a in airports}, {
            "APA": ["DEN3"], "DEN": ["DEN3", "DEN3", "PLAIN2"], "FNL": ["DEN3"],
            "MDW": ["MDW8", "BESSA2", "DEVLN1", "PRIDE2"],
            "NTU": ["", ""],  # two procedures are named after this airport
            "ABQ": ["ABQ1", ""],  # the FAA uses this airport's identifier for another procedure
            "BDN": ["", ""]})  # not named after the airport, and no revision

    def test_codes_that_a_name_gives_away(self):
        """The code guessed from a name leaves out signs, spaces and what follows the revision."""
        for name, code in [("BAYLR SIX (RNAV), CONT.1", "BAYLR6"), ("PLAINS TWO", "PLAINS2"), ("O'HARE NINE", "OHARE9"),
                           ("GRAND MESA TWO", "GRANDMESA2"), ("DEVLN 1", "DEVLN1"), ("RNAV DP AAUP", "")]:
            self.assertEqual(parse.code_from_name(name), code)

    def test_codes_in_the_data_files(self):
        """Only a code that its name does not give away is in the data, after a direction that may be empty."""
        site = self.folder / "site"
        render.write_site(load(sample.write(self.folder / "faa")), site)
        text = (site / "data" / "ZDV.js").read_text(encoding="utf-8")
        self.assertIn('["dp","PLAINS TWO","09077PLAINS.PDF","","PLAIN2"]', text)
        self.assertIn('["star","AALLE FOUR (RNAV)","09077AALLE.PDF"]', text)

    def test_override_and_capital_cycle(self):
        """Overrides move an airport, and a capitalized 'Cycle' attribute still works."""
        data = load(sample.write(self.folder, cycle_name="Cycle"), {"AKO": "ZOB"})
        self.assertIn("AKO", [a.ident for a in data.centers["ZOB"]])

    def test_self_closing_tags(self):
        """Empty tags written the short way are read like any others."""
        files = sample.write(self.folder, index_edit=lambda t: t.replace("<useraction></useraction>", "<useraction/>"))
        self.assertEqual(len(load(files).centers["ZDV"]), 4)

    def test_unusual_identifiers_and_file_names_are_left_out(self):
        """An airport or chart whose identifier or PDF name could mean something to a browser is skipped."""
        def add(text):
            """Add records to the index."""
            charts = "".join(sample.record("IAP", name, pdf) for name, pdf in [
                ("GOOD", "GOOD.PDF"), ("FOLDER", "../UP.PDF"), ("ADDRESS", "javascript:X.PDF"), ("LETTERS", "&#1072;.PDF")])
            airports = "".join(
                f'<airport_name ID="ODD" apt_ident="{ident}" icao_ident="">{charts}</airport_name>'
                for ident in ["__proto__", "constructor", "X/Y", "A B", "den", "ODD"])
            return text.replace("</digital_tpp>", f'<state_code ID="CO"><city_name ID="X">{airports}</city_name></state_code></digital_tpp>')
        index = parse.read_index(sample.write(self.folder, index_edit=add)["metafile"])
        self.assertEqual(sorted(set(index.airports) - {a[3] for a in sample.AIRPORTS}), ["ODD"])
        self.assertEqual([c.pdf for c in index.airports["ODD"].charts], ["GOOD.PDF"])

    def test_text_from_the_faa_stays_on_one_line(self):
        """Text from the FAA with a line break in it is read as one line."""
        def edit(text):
            """Change the index."""
            return (text.replace('ID="DENVER INTL"', 'ID="DENVER&#10;INTL"')
                    .replace("<chart_code>XYZ", "<chart_code>XYZ\nX")
                    .replace("<chart_name>NEW KIND", "<chart_name>NEW\r\nKIND"))
        files = sample.write(self.folder, index_edit=edit)
        index = parse.read_index(files["metafile"])
        den = index.airports["DEN"]
        everything = [den.name, den.city, *index.unknown_types, *(c.name for c in den.charts)]
        self.assertIn("DENVER INTL", everything)
        for text in everything:
            self.assertIsNone(re.search(r"[\r\n]", text), text)

    def test_an_index_with_a_document_type_is_refused(self):
        """An index that defines its own entities is not read at all."""
        files = sample.write(self.folder, index_edit=lambda t: t.replace(
            "<digital_tpp", '<!DOCTYPE digital_tpp [<!ENTITY a "aaaa">]>\n<digital_tpp', 1))
        with self.assertRaisesRegex(RuntimeError, "document type"):
            parse.read_index(files["metafile"])

    def test_utf16_index_cannot_hide_a_document_type(self):
        """A second XML encoding must not bypass the check for entity declarations."""
        path = sample.write(self.folder)["metafile"]
        text = path.read_text().replace('encoding="utf-8"', 'encoding="utf-16"')
        text = text.replace("<digital_tpp", '<!DOCTYPE digital_tpp [<!ENTITY a "aaaa">]>\n<digital_tpp', 1)
        path.write_bytes(text.encode("utf-16"))
        with mock.patch.object(parse.ET, "fromstring") as parser, self.assertRaisesRegex(RuntimeError, "UTF-8"):
            parse.read_index(path)
        parser.assert_not_called()

    def test_index_size_limit_applies_to_cached_files(self):
        """The parser checks the size even when the file came from an earlier download."""
        path = sample.write(self.folder)["metafile"]
        with mock.patch.object(parse, "MAX_XML_BYTES", 100), \
                self.assertRaisesRegex(RuntimeError, "far larger"):
            parse.read_index(path)

    def test_pages_allow_only_their_own_scripts(self):
        """Every page names each script written inside it in its policy, and allows no others."""
        data = load(sample.write(self.folder))
        render.write_site(data, self.folder / "site")
        pages = sorted((self.folder / "site").rglob("*.html"))
        self.assertGreater(len(pages), 6)
        for page in pages:
            text = page.read_text(encoding="utf-8")
            policy = re.search(r'Content-Security-Policy" content="([^"]+)"', text).group(1)
            self.assertNotIn("unsafe-inline", policy.split("style-src")[0], page.name)
            self.assertIn("object-src https://aeronav.faa.gov;", policy)
            # Only the map may load maps from elsewhere, and only from the servers of its maps.
            on_map = page.name == "map.html"
            tiles = " https://tiles.arcgis.com" if on_map else ""
            # Only pages with the tools may load the photos of the aircraft lookup.
            if 'src="tools.js' in text:
                tiles = " https://commons.wikimedia.org"
            self.assertIn(f"connect-src 'self' https://metar.vatsim.net https://data.vatsim.net{tiles};", policy)
            others = " https://tile.openstreetmap.org https://basemap.nationalmap.gov https://tiles.arcgis.com" if on_map else ""
            if 'src="tools.js' in text:
                others = " https://upload.wikimedia.org https://thumb.wikimedia.org"
            self.assertIn(f"img-src 'self' file: data:{others};", policy)
            self.assertIn("frame-src https://aeronav.faa.gov https://aviationweather.gov;", policy)
            # A script is either written in the page, with no attributes, or a file of the site.
            for tag in re.findall(r"<script\b[^>]*>", text):
                self.assertRegex(tag, r'^<script( src="[\w./-]+\?v=[0-9a-f]{12}")?>$', page.name)
            scripts = re.findall(r"<script>(.*?)</script>", text, re.DOTALL)
            self.assertTrue(scripts, page.name)
            for script in scripts:
                self.assertIn(f"'sha256-{b64encode(hashlib.sha256(script.encode()).digest()).decode()}'", policy, page.name)
            # Nothing in a page may need a policy that it does not have.
            self.assertIsNone(re.search(r"<[^>]+\son[a-z]+=|javascript:", text), page.name)

    def test_old_address_is_asked_only_when_switched_on(self):
        """Pages ask the old address for saved data only if config.py names the page there, and then all say so."""
        data = load(sample.write(self.folder))
        for number, address in enumerate(("", "https://old.example/move/")):
            with mock.patch.object(render, "MOVER_URL", address):
                render.write_site(data, self.folder / f"site{number}")
            for page in sorted((self.folder / f"site{number}").rglob("*.html")):
                text = page.read_text(encoding="utf-8")
                self.assertEqual(f'fetch("{address}"' in text, bool(address), page.name)
                self.assertEqual(" https://old.example;" in text, bool(address), page.name)
            about = (self.folder / f"site{number}" / "about.html").read_text(encoding="utf-8")
            self.assertEqual("old address, mullaneywt.github.io" in about, bool(address))
            # Until the old address hands the data over, the Preferences page says how to delete it there.
            preferences = (self.folder / f"site{number}" / "preferences.html").read_text(encoding="utf-8")
            self.assertEqual("delete the data of mullaneywt.github.io" in preferences, not address)

    def test_pages_and_files_carry_the_same_version(self):
        """A page asks for its files by the build's version, which changes with the data and the scripts."""
        data = load(sample.write(self.folder))

        def build(name):
            """Write a site, check that all of it agrees on one version, and return that version."""
            site = self.folder / name
            render.write_site(data, site)
            version = re.search(r'"version":"([0-9a-f]{12})"', (site / "data" / "site.js").read_text()).group(1)
            for page in ("index.html", "ZDV.html", "preferences.html", "about.html"):
                text = (site / page).read_text(encoding="utf-8")
                self.assertIn(f'var VERSION = "{version}";', text, page)
                self.assertIn(f'href="style.css?v={version}"', text, page)
                # Every file a page loads is asked for by version, and the check follows site.js at once.
                files = re.findall(r'<script src="([^"]+)"', text)
                self.assertTrue(all(file.endswith(f"?v={version}") for file in files), page)
                if files:
                    self.assertIn(f'<script src="data/site.js?v={version}"></script>\n<script>checkVersion();</script>', text, page)
            return version

        first = build("site")
        self.assertEqual(first, build("same"))
        # A single-center site has other data, so its own version.
        self.assertNotEqual(first, re.search(r'"version":"(\w+)"', (self.folder / "site/zdv/data/site.js").read_text()).group(1))
        data.centers["ZDV"][0].charts[0].name += " CHANGED"
        changed = build("changed")
        self.assertNotEqual(first, changed)
        with mock.patch.object(render, "HERE", self.folder / "package"):
            # The same site from a copy of the package with one more character in a script.
            shutil.copytree(Path(render.__file__).parent, self.folder / "package")
            with open(self.folder / "package" / "static" / "app.js", "a", encoding="utf-8") as script:
                script.write("\n")
            self.assertNotEqual(changed, build("script-changed"))

    def test_only_a_changed_picture_changes_the_flyer_code(self):
        """The flyer shows again after a change to one of its pictures, and not after a new cycle or script."""
        data = load(sample.write(self.folder))
        shutil.copytree(Path(render.__file__).parent, self.folder / "package")
        static = self.folder / "package" / "static"

        def build(name):
            """Write a site and return the flyer's code on its first page."""
            render.write_site(data, self.folder / name)
            page = (self.folder / name / "index.html").read_text(encoding="utf-8")
            code = re.search(r'var FLYER_CODE = "([0-9a-f]{12})";', page).group(1)
            self.assertIn(f'src="flyer.webp?v={code}"', page)
            return code

        with mock.patch.object(render, "HERE", self.folder / "package"):
            first = build("site")
            data.centers["ZDV"][0].charts[0].name += " CHANGED"
            with open(static / "app.js", "a", encoding="utf-8") as script:
                script.write("\n")
            self.assertEqual(first, build("other-data"))
            for picture in ("flyer.webp", "flyer-2.webp"):
                with open(static / picture, "ab") as file:
                    file.write(b"x")
                changed = build(picture)
                self.assertNotEqual(first, changed)
                first = changed

    def test_missing_column_is_clear(self):
        """A column the FAA has removed is named in the error."""
        files = sample.write(self.folder)
        with self.assertRaisesRegex(RuntimeError, "RESP_ARTCC_ID"):
            parse.read_csv(files["airspace"], "CLS_ARSP.csv", ["RESP_ARTCC_ID"])

    def test_checks_catch_shrinking_and_wrong_cycle(self):
        """The checks pass good data, and report lost charts and the wrong cycle."""
        data = load(sample.write(self.folder))
        data.centers = {"ZDV": data.centers["ZDV"]}
        with mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
            self.assertEqual(checks.find_problems(data, Cycle.at(NOW), None), [])
            found = checks.find_problems(data, Cycle.at(NOW).next, {"centers": {"ZDV": {"charts": 100}}})
        self.assertEqual(len(found), 2)

    def test_bad_files_are_clear(self):
        """A damaged index and a badly written override end in a message, not in a Python error."""
        files = sample.write(self.folder)
        text = files["metafile"].read_text()
        for wrong in (text[:len(text) // 2], text.replace("0901Z", "soon")):
            files["metafile"].write_text(wrong)
            with self.assertRaisesRegex(RuntimeError, "chart index"):
                parse.read_index(files["metafile"])
        moves = self.folder / "overrides.csv"
        for wrong in ("DEN ZLC", "DEN,ZLC,why", ",ZLC", "DEN,"):
            moves.write_text(wrong)
            with self.subTest(wrong=wrong), self.assertRaisesRegex(RuntimeError, "overrides.csv"):
                parse.read_overrides(moves)

    def test_reports_overrides_that_match_nothing(self):
        """An override written with the ICAO code has no effect, so it is named."""
        self.assertEqual(load(sample.write(self.folder), {"DEN": "ZLC", "KCOS": "ZLC"}).unused_overrides, ["KCOS"])

    def test_approach_controls(self):
        """Airports get their approach control and its name. Centers, and sentences in place of a code, do not count."""
        controls, names = parse.read_approach_controls(sample.write(self.folder)["control"])
        self.assertEqual(controls, {"DEN": "D01", "COS": "COS", "AKO": "D01", "9V5": "D01"})
        self.assertEqual(names, {"D01": "Denver", "COS": "Colorado Springs"})

    def test_approach_control_names(self):
        """Only the word for the kind of facility is taken off the name of a TRACON."""
        for name, expected in (("ATLANTA LARGE TRACON", "ATLANTA"), ("BOSTON CONSOLIDATED TRACON", "BOSTON"),
                               ("SEATTLE-TACOMA APPROACH CONTROL", "SEATTLE-TACOMA"),
                               ("JOSHUA CONTROL FACILITY", "JOSHUA CONTROL FACILITY")):
            self.assertEqual(parse.TRACON_WORDS.sub("", name), expected)

    def test_approach_controls_in_the_data_file(self):
        """A center's data file lists its approach controls, with the ECHO airports (9V5) apart from the others."""
        files = sample.write(self.folder)
        data = load(files)
        self.assertEqual(parse.add_approach_controls(data, *parse.read_approach_controls(files["control"]), ({}, {})), [])
        render.write_site(data, self.folder / "site")
        for center, expected in (("ZDV", [["D01", "Denver", ["DEN", "AKO"], ["9V5"]], ["COS", "Colorado Springs", ["COS"], []]]), ("ZOB", [])):
            line = (self.folder / "site" / "data" / f"{center}.js").read_text(encoding="utf-8").splitlines()[1]
            self.assertEqual(json.loads(line.partition(f".{center}=")[2].rstrip(";")), expected)

    def test_approach_overrides(self):
        """Our own lines win over the FAA's, and ones that match nothing are named."""
        files = sample.write(self.folder)
        data = load(files)
        controls, names = parse.read_approach_controls(files["control"])
        moves = self.folder / "approach-overrides.csv"
        moves.write_text("# a comment\nako,cos\nCLE, D01 # why\nKDEN,D01\nDEN,X99\n9V5, 9v5, Rushville\n")
        unused = parse.add_approach_controls(data, controls, names, parse.read_approach_overrides(moves))
        self.assertEqual(unused, ["DEN", "KDEN"])
        found = {airport.ident: airport.approach for group in data.centers.values() for airport in group}
        self.assertEqual(found, {"DEN": "D01", "COS": "COS", "AKO": "COS", "9V5": "9V5", "CLE": "D01", "ANC": ""})
        self.assertEqual(data.approach_names, {"D01": "Denver", "COS": "Colorado Springs", "9V5": "Rushville"})
        for wrong in ("DEN D01", "DEN,", ",D01", "DEN,DENVER", "DEN,,Denver"):
            moves.write_text(wrong)
            with self.subTest(wrong=wrong), self.assertRaisesRegex(RuntimeError, "approach-overrides.csv"):
                parse.read_approach_overrides(moves)

    def test_runway_headings(self):
        """Airports with a choice of runways get their true directions and places, and a center's data file has them."""
        files = sample.write(self.folder)
        expected = {"DEN": {"07": [90, 0, 0], "25": [271, 365, -3], "16R": [181, 261, 611], "34L": [1]}}
        self.assertEqual(parse.read_runway_headings(files["airports"]), expected)
        data = load(files)
        cli.read_headings(data, files["airports"])
        render.write_site(data, self.folder / "site")
        for center, found in (("ZDV", expected), ("ZOB", {})):
            line = (self.folder / "site" / "data" / f"{center}.js").read_text(encoding="utf-8").splitlines()[2]
            self.assertEqual(json.loads(line.partition(f".{center}=")[2].rstrip(";")), found)

    def test_site_is_built_without_runway_headings(self):
        """A change to the file with runways only leaves a note, because the charts do not depend on it."""
        files = sample.write(self.folder)
        with zipfile.ZipFile(files["airports"], "w") as archive:
            archive.writestr("APT_RWY_END.csv", sample.RUNWAYS.replace("TRUE_ALIGNMENT", "HEADING"))
        data, log = parse.SiteData("2612", NOW, NOW, {}, [], [], Counter(), set(), []), io.StringIO()
        with contextlib.redirect_stdout(log):
            cli.read_headings(data, files["airports"])
        self.assertIn("no longer has columns: TRUE_ALIGNMENT", log.getvalue())

    def test_our_own_approach_overrides(self):
        """The file in the repository can be read, and has the sectors of D01 apart, each with a name."""
        controls, names = parse.read_approach_overrides(cli.ROOT / "approach-overrides.csv")
        self.assertEqual((controls["GJT"], controls["PUB"]), ("GJT", "PUB"))
        self.assertEqual((names["GJT"], names["PUB"]), ("Grand Junction", "Pueblo"))

    def test_navaids_and_fixes(self):
        """The map gets the real navaids and fixes, with VORs before NDBs of the same code, and nothing without a place."""
        files = sample.write(self.folder)
        navaids = parse.read_navaids(files["navaids"])
        self.assertEqual([(n.ident, n.type, n.signal, n.shut_down) for n in navaids], [
            ("AA", "VORTAC", "112.0 CH 57X", False), ("AA", "NDB", "365 kHz", True), ("DEN", "VOR/DME", "117.9 CH 126X", False),
            ("GLD", "VORTAC", "115.1 CH 98X", False), ("GLD", "VORTAC", "115.1 CH 98X", False)])
        fixes = parse.read_fixes(files["fixes"])
        self.assertEqual([fix.ident for fix in fixes], ["AAALL", "AALLE", "BAYLR", "CRUNK", "PLAIN"])
        self.assertEqual(fixes[2], parse.Fix("BAYLR", 39.5533, -105.6183, "ZDV"))

    def test_map_data_file(self):
        """data/map.js has the maps and navaids, and data/fixes.js the fixes, in the order that map.js reads them."""
        data = load(sample.write(self.folder))
        files = sample.write(self.folder)
        cli.read_map_points(data, files["navaids"], files["fixes"])
        render.write_site(data, self.folder / "site")
        text = (self.folder / "site" / "data" / "map.js").read_text()
        self.assertIn('["DEN","VOR/DME","DENVER","117.9 CH 126X",39.8125,-104.6607,"DENVER, CO","ZDV",0]', text)
        self.assertIn('window.FIXES=[["AAALL",42.1202,-71.1418,"ZBW"],["AALLE",40.45,-103.75,"ZDV"],["BAYLR",39.5533,-105.6183,"ZDV"],', (self.folder / "site" / "data" / "fixes.js").read_text())
        self.assertIn('window.MAP_LAYERS=[["street","World",', text)
        self.assertIn("window.AIRPORT_PLACES=[];", text)  # the places come with the boundaries, which were not read

    def test_site_is_built_without_the_map_files(self):
        """A navaid or fix file that is missing or changed leaves an empty list and a note, and does not stop the build."""
        files = sample.write(self.folder)
        data = load(files)
        with zipfile.ZipFile(files["fixes"], "w") as archive:
            archive.writestr("FIX_BASE.csv", '"FIX","WHERE"\n"BAYLR","HERE"\n')
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            cli.read_map_points(data, None, files["fixes"])
        self.assertIn("Note: the map is built without fixes: FIX_BASE.csv no longer has columns", printed.getvalue())
        self.assertEqual((data.navaids, data.fixes), ([], []))

    def test_site_is_built_without_approach_controls(self):
        """A file that the FAA changed only leaves a note, because the charts do not depend on it."""
        files = sample.write(self.folder)
        with zipfile.ZipFile(files["control"], "w") as archive:
            archive.writestr("ATC_BASE.csv", sample.CONTROLS.replace("APCH_P_PROVIDER", "PROVIDER"))
        for path in (files["control"], None):
            data, log = load(files), io.StringIO()
            with contextlib.redirect_stdout(log):
                cli.read_positions(data, path)
            self.assertEqual(data.approach_names, {})
            self.assertEqual("no longer has columns: APCH_P_PROVIDER" in log.getvalue(), bool(path))

    def test_pages_load_their_script_files_early(self):
        """Every page with a policy has a preload line for each of its script files, right after the policy."""
        data = load(sample.write(self.folder))
        render.write_site(data, self.folder / "site")
        for page in sorted((self.folder / "site").rglob("*.html")):
            text = page.read_text(encoding="utf-8")
            self.assertNotIn(render.PRELOAD_MARK, text, page.name)
            files = re.findall(r'<script src="([^"]+)"></script>', text)
            # The dates in the footer and the warning about expired charts need the right time on every page.
            self.assertTrue(any(src.startswith("clock.js?") for src in files), page.name)
            lines = "".join(f'\n<link rel="preload" href="{src}" as="script">' for src in files)
            # Right after the policy and before the styles, or Chrome and Edge find the scripts too late.
            self.assertRegex(text, r'<meta http-equiv="Content-Security-Policy"[^>]*>' + re.escape(lines) + r'\n', page.name)
            self.assertEqual(text.count('rel="preload"'), len(files), page.name)
        # A center page has six script files, and the first page five.
        self.assertEqual((self.folder / "site" / "ZDV.html").read_text(encoding="utf-8").count('rel="preload"'), 6)
        self.assertEqual((self.folder / "site" / "index.html").read_text(encoding="utf-8").count('rel="preload"'), 5)

    def test_offline_pages_have_no_preload_mark(self):
        """A page without a policy, as in an offline copy, is left as it is."""
        self.assertEqual(render._add_policy("<head></head>"), "<head></head>")


class CommandTest(unittest.TestCase):
    """The build command from start to finish."""

    def test_the_cache_folder_may_be_a_link(self):
        """Someone may keep the cache on another drive. A link inside the cache is still refused."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "drive").mkdir()
            sample.write(root / "drive" / "2612")
            try:
                (root / "cache").symlink_to(root / "drive", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable")

            def fetch_from(cycle, cache):
                """Give the files where the build looks for them, without downloading any."""
                return {key: cache / cycle.id / name for key, name in
                        (("metafile", "metafile.xml"), ("airports", "apt.zip"), ("airspace", "cls_arsp.zip"), ("control", "atc.zip"),
                         ("boundaries", "arb.zip"), ("fixes", "fix.zip"), ("navaids", "nav.zip"), ("arrivals", "star.zip"),
                         ("departures", "dp.zip"))}

            argv = ["x", "--out", str(root / "site"), "--cache", str(root / "cache"), "--centers", "ZOB,ZDV,ZAN"]
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", side_effect=fetch_from), \
                    mock.patch.object(cli, "find_broken_charts", return_value=[]), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                self.assertEqual(cli.main(), 0)

    def test_a_new_page_needs_no_other_change(self):
        """A site with a page added to OTHER_PAGES can be replaced, also if its build stopped partway."""
        with tempfile.TemporaryDirectory() as name:
            site = Path(name) / "site"
            render.write_site(load(sample.write(Path(name) / "faa")), site)
            (site / "help.html").write_text("a page")
            self.assertFalse(cli.is_safe_to_replace(site))
            with mock.patch.object(cli, "OTHER_PAGES", (*cli.OTHER_PAGES, "help.html")):
                self.assertTrue(cli.is_safe_to_replace(site))

    def test_build_creates_missing_output_parents(self):
        """An output under new nested directories can still be built."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            files = sample.write(root / "cache" / "2612")
            out = root / "new" / "nested" / "site"
            argv = ["x", "--out", str(out), "--cache", str(root / "cache"), "--centers", "ZOB,ZDV,ZAN"]
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", return_value=files), \
                    mock.patch.object(cli, "find_broken_charts", return_value=[]), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                self.assertEqual(cli.main(), 0)
            self.assertTrue((out / "build.json").is_file())

    @unittest.skipUnless(cli.DIR_FD_CLEANUP and hasattr(os, "fchdir"),
                         "descriptor-relative site writes are unavailable")
    def test_offline_build_uses_source_paths_from_before_site_chdir(self):
        """A relative saved chart still names the original source during site writes."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            files = sample.write(root / "cache" / "2612")
            source = root / "seed" / "A.PDF"
            source.parent.mkdir()
            source.write_text("saved chart")
            relative_source = Path(os.path.relpath(source, Path.cwd()))
            saved = cli.offline.SavedCharts({"A.PDF": relative_source}, [], [], 1)
            out = root / "offline"
            argv = ["x", "--offline", "--out", str(out), "--cache", str(root / "cache")]
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", return_value=files), \
                    mock.patch.object(cli.offline, "collect_charts", return_value=saved), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                self.assertEqual(cli.main(), 0)
            self.assertEqual((out / "charts" / "A.PDF").read_text(), "saved chart")

    @unittest.skipUnless(cli.DIR_FD_CLEANUP and hasattr(os, "fchdir"),
                         "descriptor-relative site writes are unavailable")
    def test_render_stays_in_open_parent_after_ancestor_swap(self):
        """Replacing the output parent during rendering cannot overwrite an external site."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            parent = root / "work"
            parent.mkdir()
            outside = root / "outside"
            external = outside / "site.new"
            (external / "data").mkdir(parents=True)
            sentinel = external / "build.json"
            sentinel.write_text("PRIVATE")
            files = sample.write(root / "cache" / "2612")
            out = parent / "site"
            original_cwd = Path.cwd()
            real_copy = render.shutil.copy
            swapped = False

            def copy_then_swap(source, target):
                """Swap the folder after the first file is copied."""
                nonlocal swapped
                result = real_copy(source, target)
                if not swapped:
                    swapped = True
                    parent.rename(root / "holding")
                    parent.symlink_to(outside, target_is_directory=True)
                return result

            argv = ["x", "--out", str(out), "--cache", str(root / "cache"), "--centers", "ZOB,ZDV,ZAN"]
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", return_value=files), \
                    mock.patch.object(cli, "find_broken_charts", return_value=[]), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1), \
                    mock.patch.object(render.shutil, "copy", side_effect=copy_then_swap):
                self.assertEqual(cli.main(), 1)
            self.assertTrue(swapped)
            self.assertEqual(sentinel.read_text(), "PRIVATE")
            self.assertTrue((root / "holding" / "site.new" / "build.json").is_file())
            self.assertEqual(Path.cwd(), original_cwd)

    @unittest.skipUnless(cli.DIR_FD_CLEANUP and hasattr(os, "fchdir"),
                         "descriptor-relative site writes are unavailable")
    def test_render_stays_in_open_site_after_site_swap(self):
        """Replacing site.new during rendering cannot overwrite an external site."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            parent = root / "work"
            parent.mkdir()
            outside = root / "outside"
            external = outside / "site.new"
            (external / "data").mkdir(parents=True)
            sentinel = external / "build.json"
            sentinel.write_text("PRIVATE")
            files = sample.write(root / "cache" / "2612")
            new = parent / "site.new"
            original_cwd = Path.cwd()
            real_copy = render.shutil.copy
            swapped = False

            def copy_then_swap(source, target):
                """Swap the folder after the first file is copied."""
                nonlocal swapped
                result = real_copy(source, target)
                if not swapped:
                    swapped = True
                    new.rename(parent / "holding_new")
                    new.symlink_to(external, target_is_directory=True)
                return result

            argv = ["x", "--out", str(parent / "site"), "--cache", str(root / "cache"),
                    "--centers", "ZOB,ZDV,ZAN"]
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", return_value=files), \
                    mock.patch.object(cli, "find_broken_charts", return_value=[]), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1), \
                    mock.patch.object(render.shutil, "copy", side_effect=copy_then_swap):
                self.assertEqual(cli.main(), 1)
            self.assertTrue(swapped)
            self.assertEqual(sentinel.read_text(), "PRIVATE")
            self.assertTrue((parent / "holding_new" / "build.json").is_file())
            self.assertEqual(Path.cwd(), original_cwd)

    def test_build_then_skip_then_keep_old_site_on_failure(self):
        """A repeat run does nothing, and a failed build leaves the old site alone."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            files = sample.write(folder / "cache" / "2612")
            out = folder / "site"

            def run(*extra, fetched=files, broken=()):
                """Run the command with made-up files, and return its exit code and whether it asked for FAA files."""
                argv = ["x", "--out", str(out), "--cache", str(folder / "cache"), "--centers", "ZOB,ZDV,ZAN", *extra]
                with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                        mock.patch.object(cli, "fetch_cycle", return_value=fetched) as fetch, \
                        mock.patch.object(cli, "find_broken_charts", return_value=list(broken)), \
                        mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                    return cli.main(), fetch.called

            self.assertEqual(run(), (0, True))
            self.assertEqual(sorted(p.name for p in out.glob("Z*.html")), ["ZAN.html", "ZDV.html", "ZOB.html"])
            self.assertEqual(run(), (0, False))
            before = (out / "ZDV.html").read_text()
            self.assertEqual(run("--force", broken=["ZDV DEN", "ZDV COS", "ZOB CLE", "ZAN ANC"]), (1, True))
            self.assertEqual((out / "ZDV.html").read_text(), before)
            # With enough centers, one chart that does not open is only noted.
            with mock.patch.object(cli, "CENTERS_PER_BROKEN_CHART", 3):
                self.assertEqual(run("--force", broken=["ZDV DEN"]), (0, True))
                self.assertEqual(run("--force", broken=["ZDV DEN", "ZOB CLE"]), (1, True))
            # A damaged summary does not stop later builds.
            (out / "build.json").write_text('{"cycle": "26')
            self.assertEqual(run(), (0, True))
            self.assertEqual(run(), (0, False))

    def test_check_list_rebuilds_only_after_a_change(self):
        """With --check-list, a finished cycle is built again if the FAA's chart index is newer than the one used."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            files = sample.write(folder / "cache" / "2612")
            os.utime(files["metafile"], (1000, 1000))

            def run(*extra, latest=1000):
                """Run the command, and return whether it asked for the FAA's date and whether it built the site."""
                argv = ["x", "--out", str(folder / "site"), "--cache", str(folder / "cache"),
                        "--centers", "ZOB,ZDV,ZAN", *extra]
                answer = {"side_effect": latest} if isinstance(latest, Exception) else {"return_value": latest}
                with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                        mock.patch.object(cli, "fetch_cycle", return_value=files) as fetch, \
                        mock.patch.object(cli, "last_changed", **answer) as ask, \
                        mock.patch.object(cli, "find_broken_charts", return_value=[]), \
                        mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1):
                    self.assertEqual(cli.main(), 0)
                    return ask.called, fetch.called

            self.assertEqual(run("--check-list"), (False, True))  # nothing built yet, so no need to ask
            self.assertEqual(run(), (False, False))
            self.assertEqual(run("--check-list"), (True, False))
            self.assertEqual(run("--check-list", latest=None), (True, False))  # the FAA took the file down
            self.assertEqual(run("--check-list", latest=RuntimeError("no answer")), (True, False))
            os.utime(files["metafile"], (2000, 2000))
            self.assertEqual(run("--check-list", latest=2000), (True, True))
            self.assertEqual(run("--check-list", latest=2000), (True, False))  # the new site knows the new date
            # A site from before the date was recorded is built once more.
            summary = json.loads((folder / "site" / "build.json").read_text())
            del summary["index_changed"]
            (folder / "site" / "build.json").write_text(json.dumps(summary))
            self.assertEqual(run("--check-list", latest=2000), (True, True))
            self.assertEqual(run("--check-list", latest=2000), (True, False))

    def test_refuses_a_folder_with_other_files(self):
        """A folder this script did not write is left alone, and so are the ones beside it that a build uses."""
        with tempfile.TemporaryDirectory() as name:
            for used in ("mine", "mine.new", "mine.old"):
                with self.subTest(used=used):
                    folder = Path(name) / used
                    folder.mkdir()
                    (folder / "taxes.txt").write_text("keep")
                    argv = ["x", "--out", str(Path(name) / "mine")]
                    with mock.patch("sys.argv", argv), mock.patch.object(cli, "fetch_cycle") as fetched, \
                            mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        cli.main()
                    self.assertFalse(fetched.called)
                    self.assertTrue((folder / "taxes.txt").exists())
                    (folder / "taxes.txt").unlink()

    def test_knows_its_own_folders(self):
        """Missing, empty, finished and half-written sites can be replaced. Other build.json files do not count."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "site"
            self.assertTrue(cli.is_safe_to_replace(folder))
            folder.mkdir()
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"scripts": {}}')
            self.assertFalse(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"cycle": "2612", "centers": {}, "offline": {}}')
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "build.json").unlink()
            (folder / "data").mkdir()
            (folder / "data" / "site.js").write_text("window.SITE={};")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "data" / "site.js").write_text("window.SITE={")  # stopped during the write
            self.assertTrue(cli.is_safe_to_replace(folder))

    def test_files_the_system_adds_do_not_stop_a_build(self):
        """Looking into a site with Finder or Explorer leaves files behind, and the site can still be rebuilt."""
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "site"
            (out / "data").mkdir(parents=True)
            (out / "build.json").write_text('{"cycle": "2612", "centers": {}}')
            (out / "data" / "site.js").write_text('window.SITE={"centers":{}};')
            generated = cli.site_entries(out)
            cli.mark_site_files(out, generated)
            for added in (".DS_Store", "data/.DS_Store", "Thumbs.db", "desktop.ini"):
                (out / added).write_text("")
            self.assertTrue(cli.is_safe_to_replace(out))
            self.assertEqual(cli.find_unsafe_folders(out), [])
            # They are not listed as part of the site, and a real file beside them still counts.
            cli.mark_site_files(out, generated)
            self.assertNotIn(".DS_Store", (out / "build.json").read_text())
            (out / "personal.txt").write_text("keep")
            self.assertFalse(cli.is_safe_to_replace(out))
            alone = Path(name) / "empty"
            alone.mkdir()
            (alone / ".DS_Store").write_text("")
            self.assertTrue(cli.is_safe_to_replace(alone))
            cli.remove_generated(alone)
            self.assertFalse(alone.exists())
            staged = Path(name) / "staged"
            staged.mkdir()
            (staged / "build.json").write_text('{"cycle":"2612","centers":{}}')
            (staged / ".DS_Store").write_text("")
            self.assertTrue(cli.is_safe_to_replace(staged))

    def test_added_files_in_generated_folders_are_not_deleted(self):
        """A site marker does not make later files in site, site.new or site.old disposable."""
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "site"
            for used in (out, out.with_name("site.new"), out.with_name("site.old")):
                with self.subTest(folder=used.name):
                    (used / "data").mkdir(parents=True)
                    (used / "build.json").write_text('{"cycle": "2612", "centers": {}}')
                    (used / "data" / "site.js").write_text('window.SITE={"centers":{}};')
                    self.assertTrue(cli.is_safe_to_replace(used))
                    (used / "personal.txt").write_text("keep")
                    self.assertFalse(cli.is_safe_to_replace(used))
                    self.assertIn(used, cli.find_unsafe_folders(out))
                    with mock.patch("sys.argv", ["x", "--out", str(out)]), \
                            mock.patch.object(cli, "fetch_cycle") as fetched, \
                            mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        cli.main()
                    self.assertFalse(fetched.called)
                    self.assertEqual((used / "personal.txt").read_text(), "keep")
                    (used / "personal.txt").unlink()
                    cli.mark_site_files(used, cli.site_entries(used))
                    self.assertTrue(cli.is_safe_to_replace(used))
                    (used / "data" / "personal.txt").write_text("keep")
                    self.assertFalse(cli.is_safe_to_replace(used))
                    (used / "data" / "personal.txt").unlink()
                    self.assertTrue(cli.is_safe_to_replace(used))

    def test_older_offline_copy_accepts_only_its_listed_charts(self):
        """An existing offline copy can update, but not delete a file added to charts."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "offline"
            (folder / "data").mkdir(parents=True)
            (folder / "charts").mkdir()
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}},"offline":{}}')
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"},"faa":"https://aeronav.faa.gov/"};')
            (folder / "data" / "ZDV.js").write_text(
                '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","A.PDF"]]}};')
            (folder / "charts" / "A.PDF").write_bytes(b"%PDF")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "charts" / "personal.pdf").write_text("keep")
            self.assertFalse(cli.is_safe_to_replace(folder))

    def test_legacy_metadata_cannot_claim_unwritten_names(self):
        """Old build data must name a real center and plain PDF files."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "offline"
            (folder / "data").mkdir(parents=True)
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}},"offline":{}}')
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"},"faa":"https://aeronav.faa.gov/"};')
            (folder / "data" / "ZDV.js").write_text(
                '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","A.PDF"]]}};')
            self.assertTrue(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"TAXES":{}},"offline":{}}')
            self.assertFalse(cli.is_safe_to_replace(folder))
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}},"offline":{}}')
            (folder / "data" / "ZDV.js").write_text(
                '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","../A.PDF"]]}};')
            self.assertFalse(cli.is_safe_to_replace(folder))

    def test_manifest_rejects_noncanonical_names(self):
        """A malformed file list cannot expand what the script is allowed to delete."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "site"
            (folder / "data").mkdir(parents=True)
            (folder / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}}}')
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"}};')
            cli.mark_site_files(folder, cli.site_entries(folder))
            summary = json.loads((folder / "build.json").read_text())
            for invalid in ("../private.txt", "/private.txt", "data//private.txt", "data\\private.txt"):
                with self.subTest(invalid=invalid):
                    summary["files"].append(invalid)
                    (folder / "build.json").write_text(json.dumps(summary))
                    self.assertFalse(cli.is_safe_to_replace(folder))
                    summary["files"].pop()

    def test_generated_subsites_are_checked_too(self):
        """An older single-center site and a later dev preview remain replaceable without losing added files."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / "site"
            (folder / "data").mkdir(parents=True)
            centers = {code: {} for code in cli.CENTERS}
            (folder / "build.json").write_text(json.dumps({"cycle": "2612", "centers": centers}))
            (folder / "data" / "site.js").write_text('window.SITE={"centers":{}};')
            sub = folder / "zdv"
            (sub / "data").mkdir(parents=True)
            (sub / "build.json").write_text('{"cycle":"2612","centers":{"ZDV":{}}}')
            (sub / "data" / "site.js").write_text('window.SITE={"centers":{"ZDV":"Denver"}};')
            self.assertTrue(cli.is_safe_to_replace(folder))
            cli.mark_site_files(folder, cli.site_entries(folder))
            dev = folder / "dev"
            dev.mkdir()
            (dev / "index.html").write_text(
                "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment.\n")
            (dev / "Thumbs.db").write_text("")
            self.assertTrue(cli.is_safe_to_replace(folder))
            (dev / "personal.txt").write_text("keep")
            self.assertFalse(cli.is_safe_to_replace(folder))

    def test_clears_only_old_cycles_from_the_cache(self):
        """Old FAA files are deleted, and other folders are kept, even one named like a cycle."""
        with tempfile.TemporaryDirectory() as name:
            cache = Path(name)
            for cycle in ("2611", "2612"):
                sample.write(cache / cycle, cycle=cycle)
            for other in ("photos", "2019"):
                (cache / other).mkdir()
            cli.clear_old_cycles(cache, {"2612"})
            self.assertEqual(sorted(p.name for p in cache.iterdir()), ["2019", "2612", "photos"])


class SampleTest(unittest.TestCase):
    """Asking the FAA whether sample charts open."""

    def test_asks_again_only_about_failures(self):
        """A chart that fails once passes on the second try, and one that keeps failing is reported."""
        with tempfile.TemporaryDirectory() as name:
            data = load(sample.write(Path(name)))
        asked = []

        def answer(url):
            """Fail one chart the first time, and another every time."""
            asked.append(url)
            return not (url.endswith("CLEAD.PDF") or url.endswith("DBRRY.PDF") and asked.count(url) == 1
                        or url.endswith("09077AD.PDF") and asked.count(url) == 1)

        with mock.patch.object(checks, "is_pdf", side_effect=answer), mock.patch.object(checks.time, "sleep"):
            found = checks.find_broken_charts(data)
        self.assertEqual(found, ["ZOB CLE AIRPORT DIAGRAM (CLEAD.PDF)"])
        self.assertEqual(len([url for url in asked if url.endswith("09077AD.PDF")]), 2)
        self.assertEqual(len([url for url in asked if url.endswith("ANCAD.PDF")]), 1)


class FetchTest(unittest.TestCase):
    """What happens to FAA files of the wrong kind."""

    def test_good_files_with_the_faas_date_are_accepted(self):
        """A download is dated by the FAA after it is written, which must not look like a change."""
        with tempfile.TemporaryDirectory() as name:
            files = sample.write(Path(name) / "2612")
            for path in files.values():
                os.utime(path, (1790000000, 1790000000))
            with mock.patch.object(fetch, "download", side_effect=lambda url, target: target):
                self.assertEqual(fetch.fetch_cycle(Cycle.at(NOW), Path(name)), files)

    def test_error_page_is_not_kept(self):
        """An error page in place of any FAA file is deleted and reported. Good files are accepted."""
        for wrong in (None, "metafile", "airports", "airspace", "control", "boundaries", "fixes", "navaids", "arrivals", "departures"):
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as name:
                files = sample.write(Path(name) / "2612")
                if wrong:
                    files[wrong].write_text("<html>Down for maintenance</html>")
                with mock.patch.object(fetch, "download", side_effect=lambda url, target: target):
                    if not wrong:
                        self.assertEqual(fetch.fetch_cycle(Cycle.at(NOW), Path(name)), files)
                        continue
                    with self.assertRaisesRegex(RuntimeError, files[wrong].name):
                        fetch.fetch_cycle(Cycle.at(NOW), Path(name))
                self.assertFalse(files[wrong].exists())

    def test_only_the_extras_may_be_missing(self):
        """The site can be built without the approach controls, boundaries, navaids, fixes or routes, but not without the other files."""
        for gone in ("metafile", "airports", "airspace", "control", "boundaries", "navaids", "fixes", "arrivals", "departures"):
            with self.subTest(gone=gone), tempfile.TemporaryDirectory() as name:
                files = sample.write(Path(name) / "2612")

                def answer(url, target, missing=files[gone]):
                    """Say that the FAA does not have this one file."""
                    if target == missing:
                        raise fetch.NotAtFAA("no such file")
                    return target

                with mock.patch.object(fetch, "download", side_effect=answer), contextlib.redirect_stdout(io.StringIO()):
                    if gone in fetch.OPTIONAL_FILES:
                        self.assertEqual(set(fetch.fetch_cycle(Cycle.at(NOW), Path(name))), set(files) - {gone})
                    else:
                        with self.assertRaises(fetch.NotAtFAA):
                            fetch.fetch_cycle(Cycle.at(NOW), Path(name))


if __name__ == "__main__":
    unittest.main()
