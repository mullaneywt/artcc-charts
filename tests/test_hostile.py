"""FAA files with content that should never be there, by accident or on purpose."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import checks
from artcc_charts import parse
from artcc_charts.cycle import Cycle
from tests import sample
from tests.test_build import NOW, load


class HostileTest(unittest.TestCase):
    """What the build refuses, and what it makes harmless."""

    def setUp(self):
        """Make a temporary folder."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_wrong_end_date_is_a_problem(self):
        """A cycle must end 28 days after it starts, or the warning about expired charts would come too late."""
        with mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 0):
            for end, count in (("12/24/26", 0), ("12/24/99", 1)):
                data = load(sample.write(self.folder, index_edit=lambda text: text.replace("12/24/26", end)))
                self.assertEqual(len(checks.find_problems(data, Cycle(data.start), None)), count, end)

    @unittest.skipIf(os.name == "nt", "directory links require privileges on Windows")
    def test_cached_faa_files_reject_linked_parent(self):
        """Parsing must not follow a cache cycle redirected outside the cache."""
        files = sample.write(self.folder / "outside")
        cache = self.folder / "cache"
        cache.mkdir()
        (cache / "2612").symlink_to(files["metafile"].parent, target_is_directory=True)
        with self.assertRaises(RuntimeError):
            parse.read_index(cache / "2612" / "metafile.xml")
        with self.assertRaises(RuntimeError):
            parse.read_airports(cache / "2612" / "apt.zip")
        with self.assertRaises(RuntimeError):
            parse.read_airspace_classes(cache / "2612" / "cls_arsp.zip")

    def test_nested_elements_are_not_read_many_times(self):
        """States, cities and airports nested inside themselves must not multiply an airport's charts."""
        def edit(text):
            """Wrap every state in 30 more states, and the same for cities and airports."""
            for tag in ("state_code", "city_name", "airport_name"):
                text = text.replace(f"<{tag} ", f"<{tag}>" * 30 + f"<{tag} ").replace(f"</{tag}>", f"</{tag}>" * 31)
            return text

        plain = parse.read_index(sample.write(self.folder / "plain")["metafile"])
        nested = parse.read_index(sample.write(self.folder / "nested", index_edit=edit)["metafile"])
        self.assertGreater(len(plain.airports["DEN"].charts), 5)
        # Nothing sits where the index puts it any more, so nothing is read, and the checks stop the build.
        self.assertEqual(nested.airports, {})

    def test_pdf_names_that_windows_takes_for_devices_are_refused(self):
        """An offline copy saves each chart under its FAA name, which must be an ordinary file name."""
        for name in ("CON.PDF", "nul.pdf", "Aux.x.pdf", "COM1.PDF", "LPT9.pdf", ".pdf", "..pdf", ".hidden.pdf"):
            self.assertIsNone(parse.PDF_NAME.fullmatch(name), name)
        for name in ("09077AD.PDF", "CONT.PDF", "COMET.PDF", "NULL.pdf", "SW1TO.PDF", "00000IL16L_C.PDF"):
            self.assertIsNotNone(parse.PDF_NAME.fullmatch(name), name)

    def test_summary_with_wrong_kinds_of_values_is_not_used(self):
        """A build.json with text or nonsense in place of its numbers must not stop the build with an error."""
        good = {"cycle": "2612", "centers": {"ZDV": {"airports": 4, "charts": 11}}}
        self.assertTrue(cli.is_summary(good))
        for bad in ({"cycle": 2612, "centers": {}}, {"cycle": "2612", "centers": []}, {"cycle": "2612", "centers": {"ZDV": 5}},
                    {"cycle": "2612", "centers": {"ZDV": {"airports": 4, "charts": "many"}}},
                    {"cycle": "2612", "centers": {"ZDV": {"airports": 4, "charts": None}}},
                    {"cycle": "2612", "centers": {"ZDV": {"airports": 4, "charts": 1e12}}},
                    {"cycle": "2612", "centers": {"ZDV": {"airports": True, "charts": -1}}}, [], None):
            self.assertFalse(cli.is_summary(bad), bad)
        (self.folder / "build.json").write_text('{"cycle": "2612", "centers": {"ZDV": {"airports": 4, "charts": "many"}}}')
        with contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertIsNone(cli.load_previous(self.folder))
        self.assertIn("damaged", log.getvalue())

    def test_faa_text_cannot_give_orders_to_github(self):
        """GitHub obeys a log line that starts with ::, so FAA text must never start a line."""
        def edit(text):
            """Put line breaks and an order in a chart type, a chart name and an airport's name."""
            for old in ("<chart_code>XYZ", "<chart_name>AIRPORT DIAGRAM", 'ID="NOWHERE'):
                text = text.replace(old, f"{old}&#10;::add-mask::true&#13;::error::x")
            return text

        files = sample.write(self.folder / "cache" / "2612", index_edit=edit)
        argv = ["x", "--force", "--out", str(self.folder / "site"), "--cache", str(self.folder / "cache")]
        for smallest in (0, 1000):  # a build that works, and one that prints failed checks
            log = io.StringIO()
            with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)), \
                    mock.patch.object(cli, "fetch_cycle", return_value=files), \
                    mock.patch.object(cli, "find_broken_charts", side_effect=lambda data: [c.name for a in data.centers["ZOB"] for c in a.charts]), \
                    mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", smallest), \
                    contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                cli.main()
            self.assertIn("::", log.getvalue())
            for line in log.getvalue().splitlines():
                self.assertFalse(line.lstrip().startswith("::"), line)


if __name__ == "__main__":
    unittest.main()
