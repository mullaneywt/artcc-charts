"""Wrong data that the build's checks used to let through, found by changing the real FAA files."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from artcc_charts import checks, config, parse
from artcc_charts.cycle import Cycle
from tests import sample
from tests.test_build import load

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "get-live-summary.sh"


class OddDataTest(unittest.TestCase):
    """FAA files with enough charts in every center, but wrong in a way that only shows on the pages."""

    def setUp(self):
        """Read the sample files, and keep the three centers that have airports in them."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def problems(self, index_edit=lambda text: text, airspace_rows=None, previous=None):
        """Return what the checks find in the sample files after a change to the index or the airspace file."""
        files = sample.write(self.folder, index_edit=index_edit)
        if airspace_rows is not None:
            with zipfile.ZipFile(files["airspace"], "w") as archive:
                archive.writestr("CLS_ARSP.csv", "\n".join(
                    ['"ARPT_ID","CLASS_B_AIRSPACE","CLASS_C_AIRSPACE","CLASS_D_AIRSPACE"', *airspace_rows]))
        data = load(files)
        return checks.find_problems(data, Cycle(data.start), previous)

    def test_sample_files_pass(self):
        """The unchanged sample has nothing odd in it."""
        self.assertEqual(self.problems(), [])

    def test_empty_airspace_file_is_a_problem(self):
        """With no airspace classes, every airport would show as Class D or E."""
        found = self.problems(airspace_rows=[])
        self.assertEqual(len(found), 3)  # one for each center with airports
        self.assertIn("ZDV has 0 Class B or C airports", found[0] + found[1] + found[2])

    def test_every_airport_in_class_b_is_a_problem(self):
        """An airspace file that marks every airport Class B is wrong too."""
        with mock.patch.object(config, "MAX_CLASS_B_PER_CENTER", 2):
            found = self.problems(airspace_rows=[f'"{a[3]}","Y","",""' for a in sample.AIRPORTS])
        self.assertEqual([text for text in found if "Class B airports" in text],
                         ["ZDV has 4 Class B airports, expected at most 2"])

    def test_unknown_chart_types_are_a_problem(self):
        """If the FAA renamed its chart codes, every chart would land under Other."""
        with mock.patch.object(config, "MAX_OTHER_CHARTS_PER_CENTER", 1):  # the sample has one, on purpose
            self.assertEqual(self.problems(), [])
            found = self.problems(lambda text: text.replace("<chart_code>IAP<", "<chart_code>NEW<"))
        self.assertTrue(any("ZDV has 4 charts of a type this site does not know" in text for text in found), found)

    def test_missing_names_are_a_problem(self):
        """Charts and airports need names to be found."""
        with mock.patch.object(config, "MAX_UNNAMED_PER_CENTER", 0):
            found = self.problems(lambda text: text.replace("<chart_name>AIRPORT DIAGRAM<", "<chart_name><"))
            self.assertEqual(len(found), 3, found)
            self.assertIn("without a name", found[0])
            found = self.problems(lambda text: text.replace('ID="DENVER INTL"', 'ID=""'))
            self.assertEqual(found, ["ZDV has 1 charts or airports without a name, expected at most 0"])

    def test_repeated_charts_are_a_problem(self):
        """Every record twice doubles a center, which the count of charts alone would pass."""
        def twice(text):
            """Write each record of the index a second time."""
            return re.sub(r"<record>.*?</record>", lambda record: record.group() * 2, text)

        with mock.patch.object(config, "MAX_REPEATED_CHARTS_PER_CENTER", 0):
            found = self.problems(twice)
        self.assertTrue(any("ZDV has 10 charts listed twice at the same airport" in text for text in found), found)

    def test_one_pdf_for_every_chart_is_a_problem(self):
        """If every chart opened the same PDF, the sample of charts asked for at the FAA would still pass."""
        found = self.problems(lambda text: re.sub(r"<pdf_name>(?!DELETED)[^<]*<", "<pdf_name>SAME.PDF<", text))
        self.assertIn("ZDV has 10 charts but only 1 different PDFs", found)

    def test_a_center_that_grows_too_much_is_a_problem(self):
        """A center may gain a quarter of its charts in one cycle, not more. It may lose 15%."""
        def before(charts):
            """A summary of an earlier build in which ZDV had this many charts."""
            return {"cycle": "2611", "centers": {"ZDV": {"airports": 4, "charts": charts}}}

        self.assertEqual(self.problems(previous=before(8)), [])
        self.assertEqual(self.problems(previous=before(7)), ["ZDV grew from 7 charts to 10"])
        self.assertEqual(self.problems(previous=before(11)), [])
        self.assertEqual(self.problems(previous=before(12)), ["ZDV dropped from 12 charts to 10"])
        # Nothing to compare with, as on a first build or for a new center.
        self.assertEqual(self.problems(previous=before(0)), [])
        self.assertEqual(self.problems(previous={"cycle": "2611", "centers": {}}), [])

    def test_a_small_loss_in_every_center_is_a_problem(self):
        """The whole country may lose 5%, even if no center loses 15%. A build of one center is not held to that."""
        data = load(sample.write(self.folder))
        now = {center: {"charts": sum(len(airport.charts) for airport in airports)} for center, airports in data.centers.items()}
        for lost, stopped in ((0, False), (1, True)):
            before = {"centers": {**now, "ZDV": {"charts": now["ZDV"]["charts"] + lost}}}
            found = checks.find_problems(data, Cycle(data.start), before)
            self.assertEqual(any("all centers together dropped from 13 charts to 12" in text for text in found), stopped, found)
        data.centers = {"ZDV": data.centers["ZDV"]}
        self.assertEqual(checks.find_problems(data, Cycle(data.start), before), [])

    def test_large_airports_without_approaches_are_a_problem(self):
        """Every Class B and C airport has approaches and a diagram. The sample has three that lack one of them."""
        self.assertEqual(self.problems(), [])
        found = self.problems(lambda text: text.replace("<chart_code>APD<", "<chart_code>HOT<"))
        self.assertEqual(found, ["4 Class B and C airports have no approach or no airport diagram, such as ANC, CLE, COS, DEN"])

    def test_charts_of_another_airport_are_a_problem(self):
        """The PDFs of an airport's own charts start with its number in the index. Those it shares do not count."""
        found = self.problems(lambda text: text.replace('alnum="9077"', 'alnum="237"'))
        self.assertEqual(found, ["ZDV has 3 charts that seem to belong to another airport or type"])
        # Without the number, there is nothing to compare with.
        self.assertEqual(self.problems(lambda text: text.replace('alnum="9077"', "")), [])

    def test_charts_of_another_type_are_a_problem(self):
        """If the FAA's codes for approaches, arrivals and departures were mixed up, the names would show it."""
        def swap(one, other):
            """Exchange two of the FAA's chart codes in the index."""
            return lambda text: re.sub(f"<chart_code>({one}|{other})<", lambda found: f"<chart_code>{other if found[1] == one else one}<", text)

        for one, other in (("IAP", "DP"), ("IAP", "STAR"), ("DP", "STAR"), ("IAP", "APD"), ("APD", "DP")):
            with self.subTest(one=one, other=other):
                self.assertIn("seem to belong to another airport or type", " ".join(self.problems(swap(one, other))))

    def test_names_in_a_new_form_do_not_count_as_misplaced(self):
        """Only a clear sign counts, so that the FAA can write names in a new way without stopping the site."""
        for kind, name, filed in (("iap", "INSTRUMENT 16L", ""), ("iap", "RNAV (GPS) RWY 9", ""), ("iap", "RIVER VISUAL RWY 9", ""),
                                  ("dp", "TIN CITY FIVE RWY 17", ""), ("dp", "BAYLR6", "BAYLR6"), ("star", "AALLE 4", "AALLE"),
                                  ("apd", "DIAGRAM", ""), ("min", "TAKEOFF MINIMUMS", ""), ("hot", "HOT SPOT", "")):
            with self.subTest(name=name):
                self.assertFalse(parse._is_misplaced(kind, name, "X.PDF", filed, "9077"))
        self.assertFalse(parse._is_misplaced("star", "SUNSS EIGHT", "00322SUNSS.PDF", "", "6494"))  # shared with PHX
        self.assertTrue(parse._is_misplaced("dp", "SUNSS EIGHT", "00322SUNSS.PDF", "", "6494"))

    def test_swapped_centers_are_a_problem(self):
        """If the FAA's airport file swapped two centers, nearly every airport would lie in the other one's area."""
        data = load(sample.write(self.folder))
        data.in_other_areas = {"ZDV": 2}  # of 4
        self.assertEqual(checks.find_problems(data, Cycle(data.start), None), [])
        data.in_other_areas = {"ZDV": 3}
        self.assertIn("3 of the 4 airports of ZDV lie in other centers", checks.find_problems(data, Cycle(data.start), None)[0])


@unittest.skipUnless(all(map(shutil.which, ("bash", "jq"))), "needs bash and jq, which GitHub's runners have")
@unittest.skipIf(os.name == "nt", "GitHub runs this script on Linux only")
class OnlineSummaryTest(unittest.TestCase):
    """The publish job must stop at a summary that the build would set aside and not compare with."""

    def accepts(self, summary: str) -> bool:
        """True if the jq test in get-live-summary.sh lets this text through."""
        text = SCRIPT.read_text(encoding="utf-8")
        program = text[text.index("is_summary='") + len("is_summary='"):]
        program = program[:program.index("'\n")]
        return subprocess.run(["jq", "--exit-status", program], input=summary.encode(), capture_output=True).returncode == 0

    def test_only_usable_summaries_pass(self):
        """Counts must be whole numbers of 0 or more. A missing count is fine, as in older summaries."""
        for good in ('{"cycle": "2612", "centers": {"ZDV": {"airports": 125, "charts": 1066}}}',
                     '{"cycle": "2612", "centers": {}}', '{"cycle": "2612", "centers": {"ZDV": {}}}',
                     '{"cycle": "2612", "index_changed": 1798000000, "centers": {"ZDV": {"charts": 0}}, "files": ["a"]}'):
            self.assertTrue(self.accepts(good), good)
        for bad in ('{"cycle": "2612", "centers": {"ZDV": {"airports": 125, "charts": "1066"}}}',
                    '{"cycle": "2612", "centers": {"ZDV": {"airports": 125, "charts": 1066.5}}}',
                    '{"cycle": "2612", "centers": {"ZDV": {"airports": -1, "charts": 1066}}}',
                    '{"cycle": "2612", "centers": {"ZDV": {"airports": true, "charts": 1066}}}',
                    '{"cycle": "2612", "centers": {"ZDV": 1066}}', '{"cycle": "2612", "centers": {"ZDV": null}}',
                    '{"cycle": "2612", "centers": {"ZDV": {"charts": [1066]}}}',
                    '{"cycle": 2612, "centers": {}}', '{"cycle": "2612", "centers": []}', "[]", "", "{"):
            self.assertFalse(self.accepts(bad), bad)
