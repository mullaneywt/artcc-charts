"""Command line: python -m artcc_charts [--force] [--cycle next]

main(), at the end of this file, runs a build from start to finish:

    1. Read the options, and refuse to write over a folder that is not ours
    2. Stop if the site already has the current FAA cycle
    3. Download the FAA's files and read them
    4. Check the result, and stop if it looks wrong
    5. With --offline, download the chart PDFs
    6. Write the new site beside the old one, then swap them

The functions above it protect the files on disk. While a build runs there can be three
folders: site (the good one), site.new (being written) and site.old (the previous one, for the
moment of the swap). Whatever goes wrong, one complete site is left.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import secrets
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import offline
from .aircraft import read_aircraft, read_photos
from .boundaries import add_boundaries
from .cache_cleanup import prune_chart_copies, prune_old_cycles as clear_old_cycles
from .checks import find_broken_charts, find_problems
from .config import CENTERS, CENTERS_PER_BROKEN_CHART, DEFAULT_CENTER, METAFILE_URL, SINGLE_CENTER_SITES
from .cycle import Cycle
from .directions import add_directions
from .fetch import Connection, fetch_cycle, is_link, last_changed
from .parse import (PDF_NAME, SiteData, add_approach_controls, add_missing_codes, read_airports, read_airspace_classes,
                    read_approach_controls, read_approach_overrides, read_index, read_overrides,
                    read_fixes, read_navaids, read_runway_headings,
                    sort_airports_into_centers)
from .render import OTHER_PAGES, write_site

# The repository folder.
ROOT = Path(__file__).resolve().parent.parent
MANIFEST_KEY = "files"
DIR_FD_CLEANUP = os.name != "nt" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") \
    and {os.open, os.stat, os.mkdir, os.unlink, os.rmdir} <= os.supports_dir_fd
ATOMIC_SUMMARY = DIR_FD_CLEANUP and os.rename in os.supports_dir_fd


def _open_site_dir(folder: Path, create: bool = False) -> int:
    """Open every component of a site directory without following a writable link."""
    absolute = Path(os.path.abspath(folder))
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(absolute.anchor, flags)
    try:
        for part in absolute.parts[1:]:
            try:
                next_fd = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
                next_fd = os.open(part, flags, dir_fd=fd)
            except OSError as error:
                if error.errno not in (errno.ELOOP, errno.ENOTDIR):
                    raise
                # A system-owned alias such as /var cannot be replaced by a regular user.
                link = os.stat(part, dir_fd=fd, follow_symlinks=False)
                parent = os.fstat(fd)
                if not stat.S_ISLNK(link.st_mode) or link.st_uid != 0 or parent.st_uid != 0 \
                        or parent.st_mode & 0o022:
                    raise
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def _site_write_location(new: Path):
    """Keep site writes in the opened new directory if its path is replaced."""
    if not DIR_FD_CLEANUP or not hasattr(os, "fchdir"):
        yield new, False
        return
    parent_fd = _open_site_dir(new.parent, create=True)
    try:
        os.mkdir(new.name, dir_fd=parent_fd)
        site_fd = os.open(new.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            previous_fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fchdir(site_fd)
                yield Path("."), True
            finally:
                try:
                    os.fchdir(previous_fd)
                finally:
                    os.close(previous_fd)
        finally:
            os.close(site_fd)
    finally:
        os.close(parent_fd)


# Files added by file browsers. Other names still block replacement.
OS_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


# build.json records the cycle and each center's counts. Once all files are in place,
# mark_site_files adds their names so a later build can protect files added by the user.
def load_previous(out: Path) -> dict | None:
    """Read the summary of the site already in the output folder, if there is a usable one."""
    try:
        summary = json.loads((out / "build.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:  # damaged
        summary = None
    if is_summary(summary):
        return summary
    print(f"Note: {out / 'build.json'} is damaged, so this build is not compared with the last one")
    return None


def is_summary(summary) -> bool:
    """True if this is a build summary with values of the right kinds, which the checks can compare with."""
    def is_count(value) -> bool:
        """True for a whole number that is not negative. Python counts True and False as numbers."""
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0

    return (isinstance(summary, dict) and isinstance(summary.get("cycle"), str)
            and isinstance(summary.get("centers"), dict)
            # A count that is missing is read as 0, which every comparison passes.
            and all(isinstance(counts, dict) and is_count(counts.get("charts", 0)) and is_count(counts.get("airports", 0))
                    for counts in summary["centers"].values()))


def site_entries(folder: Path) -> set[str]:
    """List all files and folders in a site, including system metadata and empty folders."""
    entries = set()
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            if is_link(path) or not (path.is_file() or path.is_dir()):
                raise ValueError("a site contains a link or special file")
            name = path.relative_to(folder).as_posix()
            if path.is_dir():
                entries.add(name + "/")
                pending.append(path)
            else:
                entries.add(name)
    return entries


def disposable_entries(entries: set[str]) -> set[str]:
    """Regular browser metadata files may be removed, but are never claimed as site output."""
    return {name for name in entries if not name.endswith("/") and name.rsplit("/", 1)[-1] in OS_FILES}


def mark_site_files(folder: Path, expected: set[str]) -> None:
    """Record only files this build wrote, never a file added while it was running."""
    try:
        actual = site_entries(folder)
    except ValueError as error:
        raise OSError(str(error)) from error
    if disposable_entries(expected) or actual - disposable_entries(actual) != expected:
        raise OSError(f"{folder} changed while the site was being written")
    summary_path = folder / "build.json"

    def with_manifest(summary: dict | None) -> str:
        """The text of build.json, with the names of the files added."""
        if not isinstance(summary, dict) or "build.json" not in expected:
            raise OSError(f"{folder} has no finished build summary")
        summary[MANIFEST_KEY] = sorted(expected - {"build.json"})
        return json.dumps(summary, indent=2) + "\n"

    if ATOMIC_SUMMARY:
        root_fd = _open_site_dir(folder)
        temporary = None
        try:
            try:
                with os.fdopen(os.open("build.json", os.O_RDONLY | os.O_NOFOLLOW,
                                       dir_fd=root_fd), "r", encoding="utf-8") as source:
                    contents = with_manifest(json.load(source))
            except ValueError as error:
                raise OSError(f"{summary_path} changed while the site was being written") from error
            temporary = f".build-{secrets.token_hex(8)}"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(temporary, flags, 0o600, dir_fd=root_fd), "w", encoding="utf-8") as target:
                target.write(contents)
            os.rename(temporary, "build.json", src_dir_fd=root_fd, dst_dir_fd=root_fd)
        finally:
            if temporary:
                try:
                    os.unlink(temporary, dir_fd=root_fd)
                except FileNotFoundError:
                    pass
            os.close(root_fd)
    else:
        if summary_path.is_symlink():
            raise OSError(f"{summary_path} changed while the site was being written")
        try:
            contents = with_manifest(load_previous(folder))
        except ValueError as error:
            raise OSError(f"{summary_path} changed while the site was being written") from error
        fd, temporary = tempfile.mkstemp(prefix=".build-", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as target:
                target.write(contents)
            os.replace(temporary, summary_path)
        finally:
            Path(temporary).unlink(missing_ok=True)


def is_dev_placeholder(folder: Path) -> bool:
    """Recognize the page the publish job writes when its dev preview fails."""
    try:
        entries = site_entries(folder)
        return entries - disposable_entries(entries) == {"index.html"} and (folder / "index.html").read_text(
            encoding="utf-8").strip() == (
                "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment.")
    except (OSError, ValueError):
        return False


def legacy_site_entries(folder: Path, summary: dict | None, entries: set[str]) -> set[str] | None:
    """Recognize files written by older builds, which did not record a manifest."""
    # The publish job also stages only the live site's build.json before a new build.
    if entries - disposable_entries(entries) == {"build.json"}:
        return entries if summary is not None else None
    try:
        text = (folder / "data" / "site.js").read_text(encoding="utf-8")
        if not text.startswith("window.SITE="):
            return None
        try:
            site = json.loads(text[len("window.SITE="):].strip().removesuffix(";"))
        except ValueError:
            # An interrupted write may have left this file incomplete, before build.json exists.
            if summary is not None:
                return None
            site = {"centers": CENTERS}
        if not isinstance(site, dict):
            return None
        centers = (summary or {}).get("centers", site.get("centers", {}))
        if not isinstance(centers, dict) or not centers.keys() <= CENTERS.keys():
            return None
        allowed = {"data/", "data/site.js", "data/airports.js", "data/aircraft.js", "data/map.js", "data/fixes.js", "index.html", *OTHER_PAGES}
        if "build.json" in entries:
            allowed.add("build.json")
        allowed.update(path.name for path in (ROOT / "artcc_charts" / "static").iterdir() if path.is_file())
        for center in centers:
            allowed.update((f"{center}.html", f"data/{center}.js"))
        if (summary and "offline" in summary) or "faa" in site:
            allowed.add("charts/")
            for center in centers:
                path = folder / "data" / f"{center}.js"
                if not path.exists():
                    continue  # a build that stopped partway may have no charts yet
                prefix = f"(window.CHARTS=window.CHARTS||{{}}).{center}="
                contents = path.read_text(encoding="utf-8")
                if not contents.startswith(prefix):
                    return None
                airports = json.loads(contents[len(prefix):].strip().removesuffix(";"))
                for airport in airports.values():
                    for chart in airport["charts"]:
                        pdf = chart[2]
                        if not isinstance(pdf, str) or not PDF_NAME.fullmatch(pdf):
                            return None
                        allowed.add(f"charts/{pdf}")
        # Single-center sites and the dev preview are sites in their own right.
        subfolders = [code.lower() for code in SINGLE_CENTER_SITES if code in centers] \
            if len(centers) == len(CENTERS) and "faa" not in site else []
        if "dev/" in entries:
            subfolders.append("dev")
        for name in subfolders:
            sub = folder / name
            if not sub.is_dir() or sub.is_symlink():
                continue
            sub_entries = checked_site_entries(sub)
            if sub_entries is None and name == "dev" and is_dev_placeholder(sub):
                sub_entries = {"index.html"}
            if sub_entries is None:
                return None
            allowed.add(f"{name}/")
            allowed.update(f"{name}/{entry}" for entry in sub_entries)
        return allowed
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def checked_site_entries(folder: Path) -> set[str] | None:
    """A snapshot of validated generated entries, or None if the folder has other files."""
    if is_link(folder):
        return None
    if not folder.exists():
        return set()
    if not folder.is_dir():
        return None
    if not any(folder.iterdir()):
        return set()
    try:
        entries = site_entries(folder)
    except (OSError, ValueError):
        return None
    system = disposable_entries(entries)
    if entries == system:
        return entries
    try:
        summary = json.loads((folder / "build.json").read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not {"cycle", "centers"} <= summary.keys():
            return None
    except (FileNotFoundError, ValueError):
        summary = None  # missing or damaged; site.js can identify an older build
    except OSError:
        return None
    if summary and MANIFEST_KEY in summary:
        listed = summary[MANIFEST_KEY]
        if not isinstance(listed, list) or not all(
                isinstance(name, str) and name and name != "build.json"
                and all(part not in ("", ".", "..") for part in name.rstrip("/").split("/"))
                and "\\" not in name for name in listed):
            return None
        allowed = set(listed) | {"build.json"}
        # Publishing adds the dev preview after the main site's own build is finished.
        dev = folder / "dev"
        if "dev/" in entries and "dev/" not in allowed and dev.is_dir():
            dev_entries = checked_site_entries(dev)
            if dev_entries is None and is_dev_placeholder(dev):
                dev_entries = {"index.html"}
            if dev_entries is not None:
                allowed.add("dev/")
                allowed.update(f"dev/{entry}" for entry in dev_entries)
        return entries if entries <= allowed | system else None
    allowed = legacy_site_entries(folder, summary, entries)
    return entries if allowed is not None and entries <= allowed | system else None


def is_safe_to_replace(folder: Path) -> bool:
    """True if replacing this folder would remove only files written by this script."""
    return checked_site_entries(folder) is not None


def remove_generated(folder: Path, entries: set[str] | None = None, expected_fd: int | None = None) -> None:
    """Remove only validated generated paths; leave a file added later in place."""
    if entries is None:
        entries = checked_site_entries(folder)
    if entries is None:
        raise OSError(f"{folder} contains files this script did not write")
    if not folder.exists():
        if expected_fd is not None:
            raise OSError("the backup site changed before cleanup")
        return

    root_fd = _open_site_dir(folder) if DIR_FD_CLEANUP else None
    if expected_fd is not None:
        try:
            if root_fd is None:
                raise OSError("backup identity check is unavailable")
            current, expected = os.fstat(root_fd), os.fstat(expected_fd)
            if (current.st_dev, current.st_ino) != (expected.st_dev, expected.st_ino):
                raise OSError("the backup site changed before cleanup")
        except BaseException:
            if root_fd is not None:
                os.close(root_fd)
            raise

    def plain_parents(name: str) -> None:
        """Check ancestors on systems without descriptor-relative operations."""
        parent = folder
        if is_link(parent):
            raise OSError(f"{parent} changed while removing generated files")
        for part in name.rstrip("/").split("/")[:-1]:
            parent /= part
            if is_link(parent):
                raise OSError(f"{parent} changed while removing generated files")

    def remove_one(name: str, directory: bool) -> None:
        """Remove one expected entry without following a replaced parent link."""
        parts = name.rstrip("/").split("/")
        if root_fd is None:
            plain_parents(name)
            path = folder / name.rstrip("/")
            if directory:
                path.rmdir()
            else:
                path.unlink()
            return
        parent_fd = os.dup(root_fd)
        try:
            for part in parts[:-1]:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                  dir_fd=parent_fd)
                os.close(parent_fd)
                parent_fd = next_fd
            if directory:
                os.rmdir(parts[-1], dir_fd=parent_fd)
            else:
                os.unlink(parts[-1], dir_fd=parent_fd)
        finally:
            os.close(parent_fd)

    # The list was captured before cleanup. A new file will never become a deletion target.
    try:
        for directory in (False, True):
            names = sorted((name for name in entries if name.endswith("/") == directory),
                           key=lambda name: (name.count("/"), name), reverse=True)
            for name in names:
                try:
                    remove_one(name, directory)
                except FileNotFoundError:
                    pass
        if root_fd is None:
            folder.rmdir()
        else:
            parent_fd = _open_site_dir(folder.parent)
            try:
                current = os.stat(folder.name, dir_fd=parent_fd, follow_symlinks=False)
                opened = os.fstat(root_fd)
                if not stat.S_ISDIR(current.st_mode) or (current.st_dev, current.st_ino) != (
                        opened.st_dev, opened.st_ino):
                    raise OSError(f"{folder} changed while removing generated files")
                os.rmdir(folder.name, dir_fd=parent_fd)
            finally:
                os.close(parent_fd)
    finally:
        if root_fd is not None:
            os.close(root_fd)


def find_unsafe_folders(out: Path) -> list[Path]:
    """List the folders a build would replace or delete that this script did not write."""
    beside = [out.with_name(out.name + ending) for ending in (".new", ".old")]
    return [folder for folder in (out, *beside) if not is_safe_to_replace(folder)]


def restore_interrupted_swap(out: Path) -> None:
    """Put the old site back if an earlier run stopped between the two renames in replace_site."""
    old = out.with_name(out.name + ".old")
    if not out.exists() and load_previous(old):
        rename(old, out)


def rename(source: Path, target: Path) -> None:
    """Rename a folder, waiting a little in case Windows has a file in it open."""
    # Seconds to wait after each failed try. None marks the last try, which gives up.
    for wait in (0.5, 1, 2, None):
        try:
            if ATOMIC_SUMMARY:
                source_fd = _open_site_dir(source.parent)
                try:
                    target_fd = source_fd if source.parent == target.parent else _open_site_dir(target.parent)
                    try:
                        os.rename(source.name, target.name, src_dir_fd=source_fd, dst_dir_fd=target_fd)
                    finally:
                        if target_fd != source_fd:
                            os.close(target_fd)
                finally:
                    os.close(source_fd)
            else:
                source.rename(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def replace_site(new: Path, out: Path) -> bool:
    """Swap in the new site. Return true if added files kept the old folder from being removed."""
    old = out.with_name(out.name + ".old")
    parent_fd = _open_site_dir(out.parent) if ATOMIC_SUMMARY else None
    new_fd = None
    out_fd = None
    old_fd = None

    def same_directory(name: str, expected_fd: int) -> bool:
        """Check a directory name against one held since before validation."""
        try:
            found = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        expected = os.fstat(expected_fd)
        return stat.S_ISDIR(found.st_mode) and (found.st_dev, found.st_ino) == (
            expected.st_dev, expected.st_ino)

    def move(source: Path, target: Path) -> None:
        """Keep every rename in the same parent directory used for the identity check."""
        if parent_fd is None:
            rename(source, target)
            return
        for wait in (0.5, 1, 2, None):
            try:
                os.rename(source.name, target.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                return
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)

    def quarantine_unexpected() -> None:
        """Move a substituted output entry aside without following it or discarding it."""
        if parent_fd is None:
            if not (out.exists() or out.is_symlink()):
                return
            for _ in range(10):
                quarantine = out.with_name(f".{out.name}.rejected-{secrets.token_hex(8)}")
                try:
                    quarantine.mkdir()
                except FileExistsError:
                    continue
                out.rename(quarantine / "entry")
                return
            raise OSError("could not reserve a quarantine directory")
        try:
            os.stat(out.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        for _ in range(10):
            quarantine = f".{out.name}.rejected-{secrets.token_hex(8)}"
            try:
                os.mkdir(quarantine, 0o700, dir_fd=parent_fd)
            except FileExistsError:
                continue
            break
        else:
            raise OSError("could not reserve a quarantine directory")
        quarantine_fd = os.open(quarantine, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                dir_fd=parent_fd)
        try:
            try:
                os.rename(out.name, "entry", src_dir_fd=parent_fd, dst_dir_fd=quarantine_fd)
            except FileNotFoundError:
                os.rmdir(quarantine, dir_fd=parent_fd)
        finally:
            os.close(quarantine_fd)

    try:
        if parent_fd is not None:
            new_fd = os.open(new.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                             dir_fd=parent_fd)
            try:
                out_fd = os.open(out.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                 dir_fd=parent_fd)
            except FileNotFoundError:
                pass
            try:
                old_fd = os.open(old.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                 dir_fd=parent_fd)
            except FileNotFoundError:
                pass
        if checked_site_entries(new) is None:
            raise OSError(f"{new} contains files this script did not write")
        if new_fd is not None and not same_directory(new.name, new_fd):
            raise OSError("staged site changed during validation")
        old_entries = checked_site_entries(old)
        out_entries = checked_site_entries(out)
        if old_entries is None or out_entries is None:
            raise OSError("an output folder now contains files this script did not write")
        if old_fd is not None and not same_directory(old.name, old_fd):
            raise OSError("backup site changed during validation")
        if parent_fd is not None and old_fd is None:
            try:
                os.stat(old.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise OSError("backup site appeared during validation")
        if out_fd is not None and not same_directory(out.name, out_fd):
            raise OSError("output site changed during validation")
        if parent_fd is not None and out_fd is None:
            try:
                os.stat(out.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise OSError("output site appeared during validation")
        if old_fd is not None or parent_fd is None:
            remove_generated(old, old_entries, expected_fd=old_fd)
        moved_old = False
        had_out = out_fd is not None if parent_fd is not None else out.exists()
        if had_out:
            # Only while the site itself is in place, because this could be the last good copy.
            if out_fd is not None and not same_directory(out.name, out_fd):
                raise OSError("output site changed before replacement")
            move(out, old)
            moved_old = True
            if out_fd is not None and not same_directory(old.name, out_fd):
                raise OSError("output site changed during replacement")
            # A file may have arrived in the old site between the last check and its rename.
            if checked_site_entries(old) is None:
                if out_fd is not None and not same_directory(old.name, out_fd):
                    raise OSError("backup site changed before rollback")
                move(old, out)
                raise OSError(f"{out} changed while the site was being replaced")
        try:
            move(new, out)
        except OSError:
            if moved_old:
                if out_fd is not None and not same_directory(old.name, out_fd):
                    raise OSError("backup site changed before rollback")
                move(old, out)
            raise
        if (new_fd is not None and not same_directory(out.name, new_fd)) or (new_fd is None and out.is_symlink()):
            try:
                quarantine_unexpected()
                if moved_old:
                    if out_fd is not None and not same_directory(old.name, out_fd):
                        raise OSError("backup site changed before rollback")
                    move(old, out)
            except OSError as error:
                raise OSError("staged site changed; rollback failed and the old site was kept") from error
            raise OSError("staged site changed during replacement")
        if not moved_old:
            return False
        try:
            remove_generated(old, out_entries, expected_fd=out_fd)
        except OSError:
            # The new site is already in place. Leave a newly added file in the backup.
            return True
        return False
    finally:
        if old_fd is not None:
            os.close(old_fd)
        if out_fd is not None:
            os.close(out_fd)
        if new_fd is not None:
            os.close(new_fd)
        if parent_fd is not None:
            os.close(parent_fd)


def chart_list_changed(cycle: Cycle, previous: dict) -> bool:
    """Ask the FAA whether its chart index is newer than the one the last build used. One small request."""
    connection = Connection()
    try:
        latest = last_changed(METAFILE_URL.format(cycle=cycle.id), connection)
    except RuntimeError as error:
        print(f"Note: could not ask the FAA whether its chart list changed: {error}")
        return False
    finally:
        connection.close()
    if latest is None:
        print("Note: the FAA no longer has the chart list of this cycle")
        return False
    built_from = previous.get("index_changed")
    # Sites built before this was recorded do not say, so they are built once more.
    return not isinstance(built_from, int) or latest > built_from


def read_positions(data: SiteData, path: Path | None) -> None:
    """Add the approach controls to the data, for the session window. The site also works without them.

    So a file that is missing, or that the FAA changed, only leaves a note in the log. The daily check in
    check_formats.py opens an issue about it.
    """
    if not path:
        return
    try:
        controls, names = read_approach_controls(path)
    except RuntimeError as error:
        print(f"Note: the site is built without approach controls: {error}")
        return
    for ident in add_approach_controls(data, controls, names, read_approach_overrides(ROOT / "approach-overrides.csv")):
        print(f"Note: approach-overrides.csv has a line for {ident} that was not used. Either the FAA lists no charts "
              "there, or it has no approach control with that code and the line gives no name for it")


def read_headings(data: SiteData, path: Path) -> None:
    """Add the direction of the runways to the data, to pick the ones into the wind in the session window.

    The site also works without them, so a change by the FAA only leaves a note, as in read_positions.
    """
    try:
        headings = read_runway_headings(path)
    except RuntimeError as error:
        print(f"Note: the site is built without the directions of runways: {error}")
        return
    for airports in data.centers.values():
        for airport in airports:
            airport.headings = headings.get(airport.ident, {})


def read_areas(data: SiteData, boundaries: Path | None, airports: Path) -> None:
    """Add the area of each center to the data, for the inbound and departing aircraft in the airport row.

    The site also works without them, so a file that is missing or changed only leaves a note, as in read_positions.
    """
    if not boundaries:
        return  # fetch_cycle has printed a note
    try:
        add_boundaries(data, boundaries, airports)
    except RuntimeError as error:
        print(f"Note: the site is built without the boundaries of centers: {error}")


def read_map_points(data: SiteData, navaids: Path | None, fixes: Path | None) -> None:
    """Add the VORs and fixes to the data, for the map and read_directions. The site also works without them.

    As in read_positions, problems only leave a note. Without either, the map page says so.
    """
    for path, read, name in ((navaids, read_navaids, "navaids"), (fixes, read_fixes, "fixes")):
        if not path:
            continue
        try:
            setattr(data, name, read(path))
        except RuntimeError as error:
            print(f"Note: the map is built without {name}: {error}")


def read_directions(data: SiteData, files: dict[str, Path]) -> None:
    """Add the directions of arrivals and departures to the data. The site also works without them.

    It needs the navaids and fixes from read_map_points. A file that is missing, or that the FAA changed,
    only leaves a note, as in read_positions.
    """
    missing = [name for name in ("arrivals", "departures") if name not in files]
    missing += [name for name in ("navaids", "fixes") if not getattr(data, name)]
    if missing:
        print(f"Note: the site is built without the directions of arrivals and departures, without {', '.join(missing)}")
        return
    try:
        add_directions(data, files)
    except RuntimeError as error:
        print(f"Note: the site is built without the directions of arrivals and departures: {error}")


def main() -> int:
    """Build the site if there is a new cycle, and return the exit code: 0 for success, 1 for failure."""
    # ---- 1. Options ----
    # To add one, add it here, use it below as args.name, and describe it in BUILDING.md.
    parser = argparse.ArgumentParser(prog="artcc_charts", description=(
        "Build the charts site for the current FAA cycle. Safe to run every day: "
        "it does nothing if the site is already up to date."))
    parser.add_argument("--cycle", choices=["current", "next"], default="current",
                        help="'next' builds ahead of time, to preview the coming cycle")
    parser.add_argument("--out", type=Path, help="where to write the site (default: site, or offline with --offline)")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--force", action="store_true", help="rebuild even if up to date")
    parser.add_argument("--check-list", action="store_true",
                        help="if up to date, ask the FAA whether its chart list changed since, and rebuild if so")
    parser.add_argument("--centers", type=lambda text: text.upper().split(","), help="build only these, for example ZDV or ZDV,ZLC (default: all, or ZDV with --offline)")
    parser.add_argument("--offline", action="store_true",
                        help="also save the charts, to use without a network. One center is 120 to 290 MB")
    parser.add_argument("--every-chart", action="store_true",
                        help="with --offline, download unchanged charts too, for the new dates on them")
    args = parser.parse_args()
    if args.every_chart and not args.offline:
        parser.error("--every-chart only works with --offline")
    # Fill in the defaults that depend on --offline.
    args.centers = args.centers or ([DEFAULT_CENTER] if args.offline else list(CENTERS))
    args.out = args.out or ROOT / ("offline" if args.offline else "site")
    unknown = set(args.centers) - set(CENTERS)
    if unknown:
        parser.error(f"unknown center: {', '.join(sorted(unknown))}")
    args.out = args.out.resolve()
    # The cache may itself be a link, such as to a larger drive, because the person running this chose
    # it. Its real place is looked up once, here. Links found later, or inside it, are refused.
    args.cache = args.cache.resolve()
    blocked = find_unsafe_folders(args.out)
    if blocked:
        parser.error(f"{', '.join(map(str, blocked))} holds files that this script did not write, and building "
                     "would delete them. Choose a new or empty folder for --out.")

    # ---- 2. Is there anything to do? ----
    cycle = Cycle.current()
    if args.cycle == "next":
        cycle = cycle.next
    try:
        restore_interrupted_swap(args.out)
    except OSError as error:
        print(f"FAILED: {error}\nClose any open files from {args.out}.old and run this again.", file=sys.stderr)
        return 1
    previous = load_previous(args.out)
    # True if the site in the output folder is what this run would build: the same cycle, the same
    # centers and the same kind, offline or not. --force always counts as different.
    already_built = bool(previous) and previous["cycle"] == cycle.id and not args.force \
        and set(previous["centers"]) == set(args.centers) and ("offline" in previous) == args.offline
    if already_built and args.check_list and not args.offline and chart_list_changed(cycle, previous):
        print(f"The FAA changed its chart list for cycle {cycle.id}")
        already_built = False
    if already_built and not args.offline:  # an offline copy always looks for changes
        print(f"Cycle {cycle.id} is already built. Nothing to do.")
        return 0

    # ---- 3. Download and read the FAA's files ----
    print(f"Building cycle {cycle.id}, effective {cycle.start:%Y-%m-%d %H:%MZ}")
    try:
        files = fetch_cycle(cycle, args.cache)
        # read_airports returns two things, and the * passes them on as two arguments.
        data = sort_airports_into_centers(
            read_index(files["metafile"]),
            *read_airports(files["airports"]),
            read_airspace_classes(files["airspace"]),
            read_overrides(ROOT / "overrides.csv"),
        )
        data.index_changed = int(files["metafile"].stat().st_mtime)  # the FAA's date, see fetch.py
        data.aircraft = read_aircraft(ROOT / "aircraft.csv")
        data.photos = read_photos(ROOT / "aircraft-photos.csv", {aircraft[0] for aircraft in data.aircraft})
        read_positions(data, files.get("control"))
        read_headings(data, files["airports"])
        read_areas(data, files.get("boundaries"), files["airports"])
        read_map_points(data, files.get("navaids"), files.get("fixes"))
        read_directions(data, files)
        add_missing_codes([airport for airports in data.centers.values() for airport in airports])
        # Everything is read, and then only the centers asked for are kept.
        data.centers = {c: a for c, a in data.centers.items() if c in args.centers}
    except RuntimeError as error:
        print(f"FAILED: {error}\nThe existing site was left as it is.", file=sys.stderr)
        return 1

    # Things worth knowing that do not stop the build. The GitHub run's log shows them too.
    for code, count in data.unknown_types.items():
        print(f"Note: unknown FAA chart type {code!r} on {count} charts, shown under Other")
    for ident, center in data.unplaced:
        print(f"Note: {ident} left out, no matching center (FAA says {center or 'nothing'})")
    for ident in data.unused_overrides:
        print(f"Note: overrides.csv moves {ident}, but the FAA lists no charts there. Use the FAA identifier, such as DEN")
    print(f"{len(data.excluded)} airports left out because they are not under an ARTCC")

    # ---- 4. Checks ----
    found = find_problems(data, cycle, previous)
    if not found and not args.offline:  # an offline copy downloads them all instead
        broken = [f"chart does not open: {name}" for name in find_broken_charts(data)]
        if len(broken) > len(data.centers) // CENTERS_PER_BROKEN_CHART:
            found = broken
        else:
            for text in broken:
                print(f"Note: {text!r}")  # !r keeps text from the FAA on one line of the log
    if found:
        print("FAILED checks:", *found, sep="\n  ", file=sys.stderr)
        print("The existing site was left as it is.", file=sys.stderr)
        return 1

    # ---- 5. The chart PDFs, only for an offline copy ----
    saved = None
    if args.offline:
        try:
            saved = offline.collect_charts(data, cycle, previous, args.out, args.cache, args.every_chart)
        except RuntimeError as error:
            print(f"FAILED: {error}\nThe existing copy was left as it is. Run this again to carry on.",
                  file=sys.stderr)
            return 1
        for name in saved.missing:
            print(f"Note: {name} is not on the FAA's server, so it was not saved")
        # Same cycle, no new charts and the same list of old and missing ones: leave the folder alone.
        if already_built and not saved.downloaded and saved.summary == previous["offline"]:
            print(f"The offline copy of cycle {cycle.id} is up to date. Nothing to do.")
            return 0

    # ---- 6. Write the new site, then swap it in ----
    new = args.out.with_name(args.out.name + ".new")
    try:
        # Clear away what a run that stopped partway may have left.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        remove_generated(new)
        if saved:
            saved.files = {name: Path(os.path.abspath(source)) for name, source in saved.files.items()}
        with _site_write_location(new) as (write_path, already_created):
            expected = write_site(data, write_path, saved, already_created=already_created)
            if saved:
                expected.update(offline.copy_charts_into_site(saved, write_path))
            mark_site_files(write_path, expected)
        # A file may have been added to an old site while this build was running.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        backup_kept = replace_site(new, args.out)
    except OSError as error:
        print(f"FAILED: {error}\nThe existing copy was kept. If a file or folder in it is open, close it "
              "and run this again.", file=sys.stderr)
        return 1
    if backup_kept:
        print(f"Note: {args.out}.old could not be fully removed and was kept", file=sys.stderr)
    if saved:
        # The charts are in the finished copy now, so the ones in the cache are spare.
        cache_charts = args.cache / cycle.id / offline.FOLDER
        prune_chart_copies(cache_charts, {name for name, source in saved.files.items()
                                          if source.parent == cache_charts})
    # Both, because with "--cycle next" the cycle just built is not the current one.
    clear_old_cycles(args.cache, {cycle.id, Cycle.current().id})

    airports = sum(len(a) for a in data.centers.values())
    charts = sum(len(a.charts) for group in data.centers.values() for a in group)
    print(f"Done: {charts} charts at {airports} airports in {len(data.centers)} centers, in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
