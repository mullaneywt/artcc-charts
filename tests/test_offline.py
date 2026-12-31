"""Offline copies, with made-up charts in place of the FAA's server."""

import contextlib
import errno
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli
from artcc_charts import cache_cleanup, checks, fetch, offline
from artcc_charts.cycle import Cycle, parse_faa_date
from artcc_charts.fetch import NotAtFAA
from tests import sample

# The cycle most tests start in, and every ZDV chart in tests/sample.py.
FIRST = Cycle(parse_faa_date("0901Z  11/26/26"))
ZDV = {"09077PLAINS.PDF", "09077AALLE.PDF", "09077AALLE_C.PDF", "09077IL7.PDF", "SW1TO.PDF",
       "09077AD.PDF", "09077XYZ.PDF", "DBRRY.PDF", "R29.PDF", "R14.PDF"}


class OfflineTest(unittest.TestCase):
    """Runs the whole command and looks at the folder it leaves."""

    by_path = False  # True tests what Windows does, where a folder cannot be held open

    def setUp(self):
        """Start with an empty folder and a server that has every chart."""
        if self.by_path:
            for patch in (mock.patch.object(cli, "DIR_FD_CLEANUP", False), mock.patch.object(cli, "ATOMIC_SUMMARY", False),
                          mock.patch.object(fetch, "_CACHE_DIR_FDS", False), mock.patch.object(offline, "_PLAIN_FDS", False),
                          mock.patch.object(cache_cleanup, "SAFE_CACHE_CLEANUP", False),
                          mock.patch.object(os, "supports_fd", os.supports_fd - {os.utime})):
                patch.start()
                self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.out = self.folder / "offline"
        # PDF names that the pretend server does not have, and ones that fail to download.
        self.absent, self.down = set(), set()
        self.corrections = {}  # (cycle, PDF name) and how many days after the cycle was posted

    def index(self, cycle: Cycle, marked=()):
        """Write the FAA index for a cycle, with some charts marked as changed."""
        def edit(text):
            """Set the cycle's dates and the marks."""
            text = text.replace("11/26/26", "START").replace("12/24/26", f"{cycle.end:%m/%d/%y}")
            text = text.replace("START", f"{cycle.start:%m/%d/%y}")
            for name in marked:
                text = text.replace(f"<useraction></useraction><pdf_name>{name}",
                                    f"<useraction>C</useraction><pdf_name>{name}")
            return text
        return sample.write(self.folder / "index" / cycle.id, cycle=cycle.id, index_edit=edit)

    def run_command(self, cycle: Cycle, *extra, marked=(), centers="ZDV"):
        """Return the exit code and the charts that were downloaded."""
        got = set()

        def last_changed(url, _connection=None):
            """Date a chart: some weeks before its cycle, or later if it was corrected."""
            number, name = url.split("/")[-2:]
            # A chart's address ends in its cycle and PDF name. 21 is days before the cycle, 86400 seconds a day.
            start = {c.id: c.start for c in (FIRST, FIRST.next, FIRST.next.next)}[number]
            return start.timestamp() + (self.corrections.get((number, name), 0) - 21) * 86400

        def download(url, target, **_):
            """Stand in for the FAA's server."""
            if target.name in self.absent:
                raise NotAtFAA(url)
            if target.name in self.down:
                raise RuntimeError(url)
            date = last_changed(url)
            if not target.exists() or target.stat().st_mtime != date:
                got.add(target.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(url)
                os.utime(target, (date, date))
            return target

        argv = ["x", "--offline", "--out", str(self.out), "--cache", str(self.folder / "cache"),
                *(["--centers", centers] if centers else []), *extra]
        (self.folder / "cache").mkdir(exist_ok=True)
        with mock.patch("sys.argv", argv), mock.patch.object(Cycle, "current", return_value=cycle), \
                mock.patch.object(cli, "fetch_cycle", return_value=self.index(cycle, marked)), \
                mock.patch.object(offline, "download", download), \
                mock.patch.object(offline, "last_changed", last_changed), \
                mock.patch.object(checks, "MIN_CHARTS_PER_CENTER", 1), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(), got

    def saved(self):
        """The cycle each saved chart came from."""
        return {p.name: p.read_text().split("/")[-2] for p in (self.out / "charts").iterdir()}

    def record(self):
        """What the last run recorded about the charts."""
        return json.loads((self.out / "build.json").read_text())["offline"]

    def test_saves_charts_and_points_the_site_at_them(self):
        """The first run downloads everything, and a repeat does nothing."""
        self.assertEqual(self.run_command(FIRST), (0, ZDV))
        self.assertEqual(self.saved(), dict.fromkeys(ZDV, "2612"))
        self.assertIn('"base":"charts/"', (self.out / "data" / "site.js").read_text())
        self.assertEqual(self.run_command(FIRST), (0, set()))

    def test_about_page_says_who_is_contacted(self):
        """An offline copy still gets weather, maps and photos from others, and its About page says so."""
        self.run_command(FIRST)
        about = (self.out / "about.html").read_text(encoding="utf-8")
        for words in ("<h2>Privacy</h2>", "open from your computer", "VATSIM", "Digital Analytics Program", "Wikimedia"):
            self.assertIn(words, about)
        self.assertNotIn("Your browser loads the pages from GitHub", about)
        # An offline copy was never at the old address.
        self.assertNotIn("mullaneywt.github.io", (self.out / "preferences.html").read_text(encoding="utf-8"))

    def test_next_cycle_downloads_only_changes(self):
        """Marked charts and shared PDFs are downloaded. The rest are kept and recorded."""
        self.run_command(FIRST)
        self.assertEqual(self.run_command(FIRST.next, marked=["R14.PDF"]), (0, {"R14.PDF", "SW1TO.PDF"}))
        self.assertEqual(self.saved()["R14.PDF"], "2613")
        self.assertEqual(self.saved()["R29.PDF"], "2612")
        self.assertEqual(set(self.record()["carried"]), ZDV - {"R14.PDF", "SW1TO.PDF"})
        self.assertEqual(self.run_command(FIRST.next), (0, set()))
        # Asking for every chart then gets just the ones with old dates.
        self.assertEqual(self.run_command(FIRST.next, "--every-chart"), (0, ZDV - {"R14.PDF", "SW1TO.PDF"}))
        self.assertEqual(self.record()["carried"], [])

    def test_same_cycle_downloads_only_corrected_charts(self):
        """A chart the FAA replaced under the same name is fetched once, and nothing else is."""
        self.run_command(FIRST)
        self.corrections["2612", "R14.PDF"] = 27
        self.assertEqual(self.run_command(FIRST), (0, {"R14.PDF"}))
        self.assertEqual(self.run_command(FIRST), (0, set()))

    def test_finds_corrections_to_charts_with_old_dates(self):
        """A kept chart is still from the last cycle, so its own date cannot show a correction."""
        self.run_command(FIRST)
        self.run_command(FIRST.next)
        self.corrections["2613", "R14.PDF"] = 7
        self.assertEqual(self.run_command(FIRST.next), (0, {"R14.PDF"}))
        self.assertNotIn("R14.PDF", self.record()["carried"])
        self.assertEqual(self.run_command(FIRST.next), (0, set()))

    def test_new_cycle_finds_corrections_the_marks_leave_out(self):
        """Corrections to the last cycle since our copy, and to the new one since it was posted."""
        self.run_command(FIRST)
        self.corrections.update({("2612", "R14.PDF"): 27, ("2613", "R29.PDF"): 7})
        self.assertEqual(self.run_command(FIRST.next), (0, {"R14.PDF", "R29.PDF", "SW1TO.PDF"}))

    def test_same_cycle_without_changes_leaves_the_copy_alone(self):
        """The folder is not even rewritten, so files in it can stay open."""
        self.run_command(FIRST)
        before = (self.out / "index.html").stat().st_ino
        self.run_command(FIRST)
        self.assertEqual((self.out / "index.html").stat().st_ino, before)

    def test_skipped_cycle_downloads_everything(self):
        """The FAA's marks only cover one cycle."""
        self.run_command(FIRST)
        self.assertEqual(self.run_command(FIRST.next.next), (0, ZDV))

    def test_adding_a_center_keeps_the_charts_already_here(self):
        """Only the new center's charts are downloaded."""
        self.run_command(FIRST)
        self.assertEqual(self.run_command(FIRST, centers="ZDV,ZOB"), (0, {"CLEAD.PDF"}))

    def test_reused_chart_link_is_not_copied(self):
        """A link in an older copy must not become a chart in the new copy."""
        old = self.folder / "old"
        (old / "charts").mkdir(parents=True)
        victim = self.folder / "private.txt"
        victim.write_text("keep")
        source = old / "charts" / "R14.PDF"
        try:
            source.symlink_to(victim)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        previous = {"cycle": FIRST.id, "offline": {"carried": []}}
        keep, _ = offline.find_reusable_charts(None, FIRST, previous, old)
        self.assertNotIn("R14.PDF", keep)
        site = self.folder / "copy"
        site.mkdir()
        with self.assertRaises(OSError):
            offline.copy_charts_into_site(offline.SavedCharts({"R14.PDF": source}, [], [], 0), site)
        self.assertEqual(victim.read_text(), "keep")
        self.assertFalse((site / "charts" / "R14.PDF").exists())

    def test_reused_chart_folder_link_is_not_read(self):
        """A replacement charts folder cannot redirect reuse outside the old copy."""
        outside = self.folder / "outside"
        outside.mkdir()
        (outside / "R14.PDF").write_text("private")
        old = self.folder / "old"
        old.mkdir()
        try:
            sample.link_folder(old / "charts", outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        previous = {"cycle": FIRST.id, "offline": {"carried": []}}
        self.assertEqual(offline.find_reusable_charts(None, FIRST, previous, old), (set(), set()))
        site = self.folder / "copy"
        site.mkdir()
        with self.assertRaises(OSError):
            offline.copy_charts_into_site(offline.SavedCharts(
                {"R14.PDF": old / "charts" / "R14.PDF"}, [], [], 0), site)
        self.assertEqual((outside / "R14.PDF").read_text(), "private")

    def test_copy_fallback_uses_an_exclusive_destination(self):
        """A drive without hard links copies a regular chart but never opens an existing link."""
        source = self.folder / "R14.PDF"
        source.write_text("chart")
        os.utime(source, (1234567890, 1234567890))
        site = self.folder / "copy"
        site.mkdir()
        with mock.patch.object(offline.os, "link", side_effect=OSError(errno.EXDEV, "other drive")):
            offline.copy_charts_into_site(offline.SavedCharts({"R14.PDF": source}, [], [], 0), site)
        copied = site / "charts" / "R14.PDF"
        self.assertEqual(copied.read_text(), "chart")
        self.assertEqual(copied.stat().st_mtime, source.stat().st_mtime)

        if not offline._PLAIN_FDS:
            return
        victim = self.folder / "private.txt"
        victim.write_text("keep")
        second = self.folder / "second"
        (second / "charts").mkdir(parents=True)
        try:
            (second / "charts" / "R14.PDF").symlink_to(victim)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        destination_fd = offline._directory_fd(second / "charts")
        try:
            with self.assertRaises(FileExistsError):
                offline._copy_chart(source, second / "charts" / "R14.PDF", destination_fd)
        finally:
            os.close(destination_fd)
        self.assertTrue((second / "charts" / "R14.PDF").is_symlink())
        self.assertEqual(victim.read_text(), "keep")

    def test_failure_keeps_the_old_copy_and_carries_on_later(self):
        """A failed update changes nothing, and the next run does not start over."""
        self.run_command(FIRST)
        self.down = {"SW1TO.PDF"}  # last in order, so R14 is already saved
        self.assertEqual(self.run_command(FIRST.next, marked=["R14.PDF"])[0], 1)
        self.assertEqual(set(self.saved().values()), {"2612"})
        self.down = set()
        self.assertEqual(self.run_command(FIRST.next, marked=["R14.PDF"]), (0, {"SW1TO.PDF"}))

    def test_chart_missing_at_faa_is_left_out_and_tried_again(self):
        """An outdated version must not stand in for a missing chart."""
        self.run_command(FIRST)
        self.absent = {"R14.PDF"}
        self.assertEqual(self.run_command(FIRST.next, marked=["R14.PDF"])[0], 0)
        self.assertNotIn("R14.PDF", self.saved())
        self.assertEqual(self.record()["missing"], ["R14.PDF"])
        site = (self.out / "data" / "site.js").read_text()
        self.assertEqual(json.loads(site.removeprefix("window.SITE=").removesuffix(";\n"))["missing"], ["R14.PDF"])
        self.assertIn("R14.PDF", (self.out / "data" / "ZDV.js").read_text())
        self.absent = set()
        self.assertEqual(self.run_command(FIRST.next, marked=["R14.PDF"]), (0, {"R14.PDF"}))
        site = (self.out / "data" / "site.js").read_text()
        self.assertEqual(json.loads(site.removeprefix("window.SITE=").removesuffix(";\n"))["missing"], [])

    def test_never_replaces_other_files(self):
        """Pointing --out at someone's own folder, or beside one that ends in .old, deletes nothing."""
        for name in ("offline", "offline.old", "offline.new"):
            with self.subTest(name=name):
                mine = self.folder / name / "charts" / "mine.txt"
                mine.parent.mkdir(parents=True)
                mine.write_text("keep")
                with self.assertRaises(SystemExit):
                    self.run_command(FIRST)
                self.assertEqual(mine.read_text(), "keep")
                mine.unlink()
                mine.parent.rmdir()

    def test_saves_denver_unless_told_otherwise(self):
        """All 21 centers would be several gigabytes, so the default is one."""
        self.assertEqual(self.run_command(FIRST, centers=None), (0, ZDV))

    def test_reused_charts_take_no_extra_space_and_keep_their_date(self):
        """A chart is a second name for the saved file, with the FAA's date that the next run compares."""
        source = self.folder / "R14.PDF"
        source.write_text("chart")
        os.utime(source, (1234567890, 1234567890))
        site = self.folder / "copy"
        site.mkdir()
        offline.copy_charts_into_site(offline.SavedCharts({"R14.PDF": source}, [], [], 0), site)
        self.assertTrue((site / "charts" / "R14.PDF").samefile(source))
        self.assertEqual((site / "charts" / "R14.PDF").stat().st_mtime, 1234567890)

    def test_spare_charts_are_cleared_from_the_cache(self):
        """Once the copy is finished, the cache does not keep a second set."""
        self.run_command(FIRST)
        self.assertFalse((self.folder / "cache" / "2612" / "charts").exists())


class OfflineByPathTest(OfflineTest):
    """The same on Windows. These also run on other systems, so that a mistake shows there too."""

    by_path = True


if __name__ == "__main__":
    unittest.main()
