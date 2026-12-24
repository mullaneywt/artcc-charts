"""Cache cleanup leaves files outside the generated FAA set alone."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import cache_cleanup as cleanup
from artcc_charts.cache_cleanup import prune_chart_copies, prune_old_cycles
from tests import sample


class CacheCleanupTest(unittest.TestCase):
    def setUp(self):
        if not cleanup.SAFE_CACHE_CLEANUP:
            self.skipTest("descriptor-relative cache cleanup is unavailable")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "cache"
        self.cycle = self.cache / "2612"

    def make_cycle(self):
        sample.write(self.cycle)
        charts = self.cycle / "charts"
        charts.mkdir()
        (charts / "09077IL7.PDF").write_bytes(b"%PDF")
        return charts

    def test_removes_only_complete_known_old_cycle(self):
        self.make_cycle()
        prune_old_cycles(self.cache, set())
        self.assertFalse(self.cycle.exists())

    def test_preserves_old_cycle_with_added_files(self):
        charts = self.make_cycle()
        (charts / "personal.txt").write_text("keep")
        prune_old_cycles(self.cache, set())
        self.assertEqual((charts / "personal.txt").read_text(), "keep")
        self.assertTrue((self.cycle / "metafile.xml").exists())
        (charts / "personal.txt").unlink()
        (self.cycle / "notes.txt").write_text("keep")
        prune_old_cycles(self.cache, set())
        self.assertEqual((self.cycle / "notes.txt").read_text(), "keep")
        self.assertTrue((self.cycle / "metafile.xml").exists())

    def test_skips_untrusted_index_and_chart_link(self):
        charts = self.make_cycle()
        (self.cycle / "metafile.xml").write_text("not XML")
        prune_old_cycles(self.cache, set())
        self.assertTrue(charts.exists())
        self.assertTrue((self.cycle / "metafile.xml").exists())
        (self.cycle / "metafile.xml").unlink()
        try:
            (self.cycle / "metafile.xml").symlink_to(self.root / "private.xml")
        except OSError:
            self.skipTest("symlinks unavailable")
        prune_old_cycles(self.cache, set())
        self.assertTrue(charts.exists())

    def test_concurrent_addition_survives_old_cycle_cleanup(self):
        charts = self.make_cycle()
        original = cleanup._regular_at
        added = False

        def add_before_unlink(folder_fd, name):
            nonlocal added
            if name == "09077IL7.PDF" and not added:
                added = True
                (charts / "personal.txt").write_text("keep")
            return original(folder_fd, name)

        with mock.patch.object(cleanup, "_regular_at", add_before_unlink):
            prune_old_cycles(self.cache, set())
        self.assertEqual((charts / "personal.txt").read_text(), "keep")
        self.assertTrue((self.cycle / "metafile.xml").exists())

    def test_current_chart_parent_swap_cannot_delete_elsewhere(self):
        """A replacement link at the charts pathname cannot redirect file removal."""
        charts = self.cycle / "charts"
        charts.mkdir(parents=True)
        (charts / "09077IL7.PDF").write_text("cached")
        other = self.root / "other"
        other.mkdir()
        (other / "09077IL7.PDF").write_text("keep")
        original = cleanup._regular_at
        moved = False

        def swap(folder_fd, name):
            nonlocal moved
            if name == "09077IL7.PDF" and not moved:
                moved = True
                charts.rename(self.cycle / "moved")
                charts.symlink_to(other, target_is_directory=True)
            return original(folder_fd, name)

        try:
            with mock.patch.object(cleanup, "_regular_at", swap):
                prune_chart_copies(charts, {"09077IL7.PDF"})
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.assertEqual((other / "09077IL7.PDF").read_text(), "keep")
        self.assertFalse((self.cycle / "moved" / "09077IL7.PDF").exists())

    def test_linked_cycle_cannot_redirect_chart_cleanup(self):
        """A cache cycle link cannot send cleanup into another directory."""
        outside = self.root / "outside"
        charts = outside / "charts"
        charts.mkdir(parents=True)
        (charts / "09077IL7.PDF").write_text("keep")
        self.cache.mkdir()
        try:
            self.cycle.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        prune_chart_copies(self.cycle / "charts", {"09077IL7.PDF"})
        prune_old_cycles(self.cache, set())
        self.assertEqual((charts / "09077IL7.PDF").read_text(), "keep")

    def test_old_cycle_chart_parent_swap_cannot_delete_elsewhere(self):
        """Old-cycle pruning keeps a PDF outside the opened charts directory."""
        charts = self.make_cycle()
        other = self.root / "other"
        other.mkdir()
        (other / "09077IL7.PDF").write_text("keep")
        original = cleanup._regular_at
        moved = False

        def swap(folder_fd, name):
            nonlocal moved
            if name == "09077IL7.PDF" and not moved:
                moved = True
                charts.rename(self.cycle / "moved")
                charts.symlink_to(other, target_is_directory=True)
            return original(folder_fd, name)

        try:
            with mock.patch.object(cleanup, "_regular_at", swap):
                prune_old_cycles(self.cache, set())
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.assertEqual((other / "09077IL7.PDF").read_text(), "keep")
        self.assertFalse((self.cycle / "moved" / "09077IL7.PDF").exists())

    def test_current_chart_cleanup_preserves_other_files(self):
        charts = self.cycle / "charts"
        charts.mkdir(parents=True)
        (charts / "09077IL7.PDF").write_bytes(b"%PDF")
        (charts / "personal.txt").write_text("keep")
        prune_chart_copies(charts, {"09077IL7.PDF"})
        self.assertFalse((charts / "09077IL7.PDF").exists())
        self.assertEqual((charts / "personal.txt").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
