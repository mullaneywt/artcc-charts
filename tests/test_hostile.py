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
