"""How much a visitor downloads. A change that makes a page much heavier fails here, before it is merged."""

import contextlib
import gzip
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import checks
from artcc_charts.cycle import Cycle
from tests import sample
from tests.test_build import NOW

# The most that a page may weigh in thousands of bytes, compressed as GitHub sends it, with its scripts and styles but not
# the charts, fixes and airports of the FAA, which here are made up and few. Behind each: what it was on December 31, 2026.
# If a change is worth more than the limit, raise it.
PAGES = {
    "ZDV.html": 90,  # 78
    "index.html": 38,  # 33
    "map.html": 95,  # 82
    "preferences.html": 41,  # 35
    "about.html": 28,  # 24
}
# The same for pictures. The flyer is most of what a first visit downloads.
PICTURES = {"flyer.webp": 200, "flyer-2.webp": 200}  # 180 and 165


class SizeTest(unittest.TestCase):
    """The limits."""

    def test_sizes(self):
        """No page and no picture is above its limit."""
        with tempfile.TemporaryDirectory() as name, contextlib.redirect_stdout(io.StringIO()):
            files = sample.write(Path(name) / "2612")
            site = Path(name) / "site"
            with (mock.patch("sys.argv", ["x", "--out", str(site), "--cache", name, "--centers", "ZDV,ZOB"]),
                  mock.patch.object(Cycle, "current", return_value=Cycle.at(NOW)),
                  mock.patch.object(cli, "fetch_cycle", return_value=files),
                  mock.patch.object(cli, "find_broken_charts", return_value=[]),
                  mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1)):
                self.assertEqual(cli.main(), 0)
            for page, limit in PAGES.items():
                text = (site / page).read_text(encoding="utf-8")
                used = set(re.findall(r'(?:src|href)="([\w./-]+\.(?:js|css))\?v=', text))
                self.assertTrue(used, page)
                size = sum(len(gzip.compress((site / file).read_bytes())) for file in [page, *used]) / 1000
                with self.subTest(page=page):
                    self.assertLess(size, limit)
            for picture, limit in PICTURES.items():
                with self.subTest(picture=picture):
                    self.assertLess((site / picture).stat().st_size / 1000, limit)
