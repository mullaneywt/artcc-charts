"""Replacing the old site when Windows, or anything else, has a file in it open."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from artcc_charts import __main__ as cli


class SwapTest(unittest.TestCase):
    """Whatever fails, a complete copy must be left, and be found by the next run."""

    def setUp(self):
        """Make an old site, a new one, and skip the waiting."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "offline"
        self.new, self.old = (self.out.with_name("offline" + end) for end in (".new", ".old"))
        self.make(self.out, "2612")
        self.make(self.new, "2613")
        patch = mock.patch.object(cli.time, "sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, folder: Path, cycle: str):
        """Write a site folder with just its summary and one chart."""
        (folder / "charts").mkdir(parents=True)
        (folder / "data").mkdir()
        (folder / "build.json").write_text(
            f'{{"cycle":"{cycle}","centers":{{"ZDV":{{}}}},"offline":{{}}}}')
        (folder / "data" / "site.js").write_text(
            'window.SITE={"centers":{"ZDV":"Denver"},"faa":"https://aeronav.faa.gov/"};')
        (folder / "data" / "ZDV.js").write_text(
            '(window.CHARTS=window.CHARTS||{}).ZDV={"DEN":{"charts":[["iap","ILS","A.PDF"]]}};')
        (folder / "charts" / "A.PDF").write_text(cycle)

    def cycle(self) -> str:
        """The cycle of the site in place."""
        return cli.load_previous(self.out)["cycle"]

    def block(self, *sources: Path, times=99):
        """Make renaming these folders fail, as Windows does while a file in them is open."""
        # Keep the real rename, and count down how many more times each folder should fail.
        left = {source: times for source in sources}
        if cli.ATOMIC_SUMMARY:
            real = os.rename

            def rename(source, target, **kwargs):
                """Fail for a blocked source, and otherwise rename it."""
                for path in left:
                    if source == path.name and left[path] > 0:
                        left[path] -= 1
                        raise PermissionError(13, "in use", str(path))
                return real(source, target, **kwargs)

            return mock.patch.object(cli.os, "rename", rename)

        real = Path.rename

        def rename(source, target):
            """Fail for a blocked folder, and otherwise rename it."""
            if left.get(source, 0) > 0:
                left[source] -= 1
                raise PermissionError(13, "in use", str(source))
            return real(source, target)
        return mock.patch.object(Path, "rename", rename)

    @unittest.skipUnless(cli.DIR_FD_CLEANUP, "descriptor-relative cleanup is unavailable")
    def test_cleanup_rejects_a_linked_site_ancestor(self):
        """A swapped ancestor cannot redirect cleanup into another site."""
        parent = self.out.parent / "work"
        site = parent / "site.old"
        self.make(site, "2612")
        outside = self.out.parent / "outside"
        external = outside / "site.old"
        self.make(external, "2613")
        entries = cli.checked_site_entries(site)
        parent.rename(self.out.parent / "holding")
        parent.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(OSError):
            cli.remove_generated(site, entries)
        self.assertEqual((external / "build.json").read_text(),
                         '{"cycle":"2613","centers":{"ZDV":{}},"offline":{}}')
        self.assertEqual((external / "charts" / "A.PDF").read_text(), "2613")

    @unittest.skipUnless(cli.DIR_FD_CLEANUP, "descriptor-relative cleanup is unavailable")
    def test_cleanup_final_rmdir_rejects_a_linked_ancestor(self):
        """The final directory removal uses the held parent, not a replaced path."""
        parent = self.out.parent / "work"
        site = parent / "site.old"
        self.make(site, "2612")
        entries = cli.checked_site_entries(site)
        outside = self.out.parent / "outside"
        external = outside / "site.old"
        external.mkdir(parents=True)
        real_open = cli._open_site_dir

        def swap_before_parent_open(folder):
            """Put a link in place of the parent at the last moment."""
            if folder == parent:
                parent.rename(self.out.parent / "holding")
                parent.symlink_to(outside, target_is_directory=True)
            return real_open(folder)

        with mock.patch.object(cli, "_open_site_dir", side_effect=swap_before_parent_open):
            with self.assertRaises(OSError):
                cli.remove_generated(site, entries)
        self.assertTrue(external.is_dir())

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_manifest_rejects_a_linked_site_ancestor(self):
        """A swapped ancestor cannot redirect the manifest write."""
        parent = self.out.parent / "work"
        site = parent / "site.new"
        self.make(site, "2612")
        outside = self.out.parent / "outside"
        external = outside / "site.new"
        self.make(external, "2613")
        expected = cli.site_entries(site)
        real_entries = cli.site_entries

        def swap_after_scan(folder):
            """Put a link in place of the parent once the files are listed."""
            entries = real_entries(folder)
            if folder == site:
                parent.rename(self.out.parent / "holding")
                parent.symlink_to(outside, target_is_directory=True)
            return entries

        with mock.patch.object(cli, "site_entries", side_effect=swap_after_scan):
            with self.assertRaises(OSError):
                cli.mark_site_files(site, expected)
        self.assertNotIn("files", cli.load_previous(external))
        self.assertEqual((external / "charts" / "A.PDF").read_text(), "2613")

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_rename_rejects_a_linked_site_ancestor(self):
        """A swapped ancestor cannot move an external directory during site replacement."""
        parent = self.out.parent / "work"
        site = parent / "site.old"
        self.make(site, "2612")
        outside = self.out.parent / "outside"
        external = outside / "site.old"
        self.make(external, "2613")
        parent.rename(self.out.parent / "holding")
        parent.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(OSError):
            cli.rename(site, parent / "site")
        self.assertTrue(external.is_dir())
        self.assertFalse((outside / "site").exists())

    def test_replaces_the_old_site(self):
        """Nothing is left over after a normal swap."""
        self.assertFalse(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertFalse(self.old.exists() or self.new.exists())

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_substituted_staged_site_is_quarantined_and_old_site_restored(self):
        """A final link swapped into site.new cannot become the published site."""
        outside = self.out.parent / "outside"
        self.make(outside, "2614")
        parked = self.out.parent / "parked"
        real_rename = os.rename

        def substitute(source, target, **kwargs):
            """Put a link in place of the new site at the last moment."""
            if source == self.new.name and target == self.out.name:
                real_rename(self.new, parked)
                self.new.symlink_to(outside, target_is_directory=True)
            return real_rename(source, target, **kwargs)

        with mock.patch.object(cli.os, "rename", side_effect=substitute), \
                self.assertRaisesRegex(OSError, "staged site changed"):
            cli.replace_site(self.new, self.out)
        self.assertFalse(self.out.is_symlink())
        self.assertEqual(self.cycle(), "2612")
        self.assertFalse(self.old.exists())
        self.assertEqual(cli.load_previous(parked)["cycle"], "2613")
        self.assertEqual(cli.load_previous(outside)["cycle"], "2614")
        quarantines = list(self.out.parent.glob(f".{self.out.name}.rejected-*"))
        self.assertEqual(len(quarantines), 1)
        self.assertTrue((quarantines[0] / "entry").is_symlink())
        self.assertEqual((quarantines[0] / "entry").resolve(), outside.resolve())

    def test_portable_swap_rejects_a_staged_site_link(self):
        """The path-based fallback also stops before deleting the old site."""
        outside = self.out.parent / "outside"
        self.make(outside, "2614")
        parked = self.out.parent / "parked"
        real_rename = Path.rename

        def substitute(source, target):
            """Put a link in place of the new site at the last moment."""
            if source == self.new and target == self.out:
                real_rename(self.new, parked)
                try:
                    self.new.symlink_to(outside, target_is_directory=True)
                except (OSError, NotImplementedError):
                    self.skipTest("symlinks are unavailable")
            return real_rename(source, target)

        with mock.patch.object(cli, "ATOMIC_SUMMARY", False), \
                mock.patch.object(Path, "rename", substitute), \
                self.assertRaisesRegex(OSError, "staged site changed"):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2612")
        self.assertFalse(self.out.is_symlink())
        self.assertFalse(self.old.exists())
        self.assertEqual(cli.load_previous(outside)["cycle"], "2614")
        quarantines = list(self.out.parent.glob(f".{self.out.name}.rejected-*"))
        self.assertEqual(len(quarantines), 1)
        self.assertTrue((quarantines[0] / "entry").is_symlink())

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_failed_rollback_keeps_the_old_site(self):
        """An unavailable restore fails the build while keeping the backup intact."""
        outside = self.out.parent / "outside"
        self.make(outside, "2614")
        parked = self.out.parent / "parked"
        real_rename = os.rename

        def substitute_then_block_restore(source, target, **kwargs):
            """Do the same, and make putting the old site back fail."""
            if source == self.new.name and target == self.out.name:
                real_rename(self.new, parked)
                self.new.symlink_to(outside, target_is_directory=True)
            if source == self.old.name and target == self.out.name:
                raise PermissionError(13, "in use")
            return real_rename(source, target, **kwargs)

        with mock.patch.object(cli.os, "rename", side_effect=substitute_then_block_restore), \
                self.assertRaisesRegex(OSError, "rollback failed"):
            cli.replace_site(self.new, self.out)
        self.assertFalse(self.out.exists() or self.out.is_symlink())
        self.assertEqual(cli.load_previous(self.old)["cycle"], "2612")
        self.assertEqual(cli.load_previous(outside)["cycle"], "2614")
        quarantines = list(self.out.parent.glob(f".{self.out.name}.rejected-*"))
        self.assertEqual(len(quarantines), 1)
        self.assertTrue((quarantines[0] / "entry").is_symlink())

    def test_file_added_just_before_old_site_rename_is_kept(self):
        """A last-moment addition to the live site aborts and restores that site."""
        real = os.rename

        def add_then_rename(source, target, **kwargs):
            """Add a file just before the rename."""
            if source in (self.out, self.out.name) and target in (self.old, self.old.name):
                (self.out / "personal.txt").write_text("keep")
            real(source, target, **kwargs)

        with mock.patch.object(cli.os, "rename", side_effect=add_then_rename), self.assertRaises(OSError):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2612")
        self.assertEqual((self.out / "personal.txt").read_text(), "keep")
        self.assertTrue(self.new.exists())

    def test_file_added_just_before_backup_cleanup_is_kept(self):
        """Cleanup removes listed generated paths only, leaving a late file in the backup."""
        real = cli.remove_generated

        def add_then_remove(folder, entries=None, expected_fd=None):
            """Add a file just before the cleanup."""
            if folder == self.old and folder.exists() and self.out.exists():
                (folder / "personal.txt").write_text("keep")
            real(folder, entries, expected_fd=expected_fd)

        with mock.patch.object(cli, "remove_generated", side_effect=add_then_remove):
            self.assertTrue(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertEqual((self.old / "personal.txt").read_text(), "keep")

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_backup_cleanup_rejects_a_substituted_ordinary_directory(self):
        """Cleanup cannot remove snapshot names from a different directory at site.old."""
        substitute = self.out.parent / "substitute"
        self.make(substitute, "2614")
        (substitute / "personal.txt").write_text("keep")
        parked = self.out.parent / "parked-old"
        real_remove = cli.remove_generated

        def swap_before_cleanup(folder, entries=None, expected_fd=None):
            """Put another folder in place of the backup."""
            if folder == self.old and expected_fd is not None and self.out.exists():
                self.old.rename(parked)
                substitute.rename(self.old)
            return real_remove(folder, entries, expected_fd=expected_fd)

        with mock.patch.object(cli, "remove_generated", side_effect=swap_before_cleanup):
            self.assertTrue(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertEqual(cli.load_previous(parked)["cycle"], "2612")
        self.assertEqual(cli.load_previous(self.old)["cycle"], "2614")
        self.assertEqual((self.old / "charts" / "A.PDF").read_text(), "2614")
        self.assertEqual((self.old / "personal.txt").read_text(), "keep")

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_initial_backup_cleanup_rejects_a_substituted_ordinary_directory(self):
        """An old backup changed after validation is kept before the live site moves."""
        self.make(self.old, "2610")
        substitute = self.out.parent / "substitute"
        self.make(substitute, "2614")
        (substitute / "personal.txt").write_text("keep")
        parked = self.out.parent / "parked-old"
        real_remove = cli.remove_generated

        def swap_before_cleanup(folder, entries=None, expected_fd=None):
            """Put another folder in place of the backup."""
            if folder == self.old and expected_fd is not None:
                self.old.rename(parked)
                substitute.rename(self.old)
            return real_remove(folder, entries, expected_fd=expected_fd)

        with mock.patch.object(cli, "remove_generated", side_effect=swap_before_cleanup), \
                self.assertRaisesRegex(OSError, "backup site changed"):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2612")
        self.assertEqual(cli.load_previous(self.new)["cycle"], "2613")
        self.assertEqual(cli.load_previous(parked)["cycle"], "2610")
        self.assertEqual(cli.load_previous(self.old)["cycle"], "2614")
        self.assertEqual((self.old / "charts" / "A.PDF").read_text(), "2614")
        self.assertEqual((self.old / "personal.txt").read_text(), "keep")

    @unittest.skipUnless(cli.ATOMIC_SUMMARY, "descriptor-relative site operations are unavailable")
    def test_no_original_site_keeps_a_late_backup_folder(self):
        """A backup name added while publishing is not an old copy to clean."""
        shutil.rmtree(self.out)
        real_rename = os.rename

        def insert_backup(source, target, **kwargs):
            """Add a backup folder just after the rename."""
            result = real_rename(source, target, **kwargs)
            if source == self.new.name and target == self.out.name:
                self.old.mkdir()
            return result

        with mock.patch.object(cli.os, "rename", side_effect=insert_backup):
            self.assertFalse(cli.replace_site(self.new, self.out))
        self.assertEqual(self.cycle(), "2613")
        self.assertTrue(self.old.is_dir())

    def test_manifest_does_not_claim_file_added_while_writing(self):
        """The generated-file list must come from the writer, not a late directory scan."""
        expected = cli.site_entries(self.new)
        (self.new / "personal.txt").write_text("keep")
        with self.assertRaisesRegex(OSError, "changed while"):
            cli.mark_site_files(self.new, expected)
        self.assertEqual((self.new / "personal.txt").read_text(), "keep")
        self.assertNotIn("files", cli.load_previous(self.new))

    @unittest.skipUnless(os.name != "nt", "symlink creation requires special permission on Windows")
    def test_cleanup_does_not_follow_a_swapped_parent_link(self):
        """A nested generated path cannot point cleanup into another folder."""
        nested = self.out / "zdv" / "data"
        nested.mkdir(parents=True)
        (nested / "site.js").write_text("old")
        entries = cli.site_entries(self.out)
        outside = self.out.parent / "outside"
        (outside / "data").mkdir(parents=True)
        (outside / "data" / "site.js").write_text("keep")
        shutil.rmtree(self.out / "zdv")
        (self.out / "zdv").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            cli.remove_generated(self.out, entries)
        self.assertEqual((outside / "data" / "site.js").read_text(), "keep")

    @unittest.skipUnless(os.name != "nt", "descriptor-relative cleanup is available on POSIX")
    def test_cleanup_stays_in_open_directory_after_a_swap(self):
        """Replacing a parent after it is opened cannot redirect deletion outside the site."""
        nested = self.out / "zdv" / "data"
        nested.mkdir(parents=True)
        (nested / "site.js").write_text("old")
        entries = cli.site_entries(self.out)
        outside = self.out.parent / "outside"
        (outside / "data").mkdir(parents=True)
        (outside / "data" / "site.js").write_text("keep")
        real_open, swapped = os.open, False

        def swap_after_open(path, flags, **kwargs):
            """Swap the folder once it is open."""
            nonlocal swapped
            fd = real_open(path, flags, **kwargs)
            if path == "zdv" and not swapped:
                swapped = True
                (self.out / "zdv").rename(self.out / "holding")
                (self.out / "zdv").symlink_to(outside, target_is_directory=True)
            return fd

        with mock.patch.object(cli.os, "open", side_effect=swap_after_open), self.assertRaises(OSError):
            cli.remove_generated(self.out, entries)
        self.assertTrue(swapped)
        self.assertEqual((outside / "data" / "site.js").read_text(), "keep")

    @unittest.skipUnless(os.name != "nt", "symlink creation requires special permission on Windows")
    def test_manifest_write_does_not_follow_a_swapped_summary_link(self):
        """A link inserted after entry validation cannot redirect the build summary write."""
        expected = cli.site_entries(self.new)
        outside = self.out.parent / "outside.json"
        outside.write_text('{"private":"keep"}')
        real = cli.site_entries

        def swap_summary(folder):
            """Put a link in place of build.json."""
            entries = real(folder)
            if folder == self.new:
                (folder / "build.json").unlink()
                (folder / "build.json").symlink_to(outside)
            return entries

        with mock.patch.object(cli, "site_entries", side_effect=swap_summary), self.assertRaises(OSError):
            cli.mark_site_files(self.new, expected)
        self.assertEqual(outside.read_text(), '{"private":"keep"}')

    def test_waits_for_a_file_that_is_open_briefly(self):
        """A virus scanner may hold a file for a moment."""
        with self.block(self.out, self.new, times=2):
            cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2613")

    def test_old_site_stays_when_either_folder_is_busy(self):
        """Both renames can fail, and neither may lose the old site."""
        for busy in (self.out, self.new):
            with self.subTest(busy=busy.name), self.block(busy), self.assertRaises(PermissionError):
                cli.replace_site(self.new, self.out)
            self.assertEqual(self.cycle(), "2612")

    def test_next_run_recovers_a_swap_that_stopped_halfway(self):
        """If even putting it back fails, the next run does so before anything is deleted."""
        with self.block(self.new, self.old), self.assertRaises(PermissionError):
            cli.replace_site(self.new, self.out)
        self.assertFalse(self.out.exists())
        cli.restore_interrupted_swap(self.out)
        self.assertEqual(self.cycle(), "2612")

    def test_recovery_ignores_other_folders(self):
        """A folder that only happens to end in .old is not a site."""
        self.out.rename(self.old)
        (self.old / "build.json").unlink()
        cli.restore_interrupted_swap(self.out)
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(os.name == "nt", "only Windows refuses this")
    def test_really_open_files_on_windows(self):
        """The same, with files that really are open."""
        for busy in (self.out, self.new):
            with self.subTest(busy=busy.name), open(busy / "charts" / "A.PDF"), self.assertRaises(PermissionError):
                cli.replace_site(self.new, self.out)
            self.assertEqual(self.cycle(), "2612")
        cli.replace_site(self.new, self.out)
        self.assertEqual(self.cycle(), "2613")


if __name__ == "__main__":
    unittest.main()
