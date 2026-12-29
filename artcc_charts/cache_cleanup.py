"""Remove cached FAA files without deleting other files in the cache."""

from __future__ import annotations

import errno
import os
import re
import stat
from pathlib import Path

from .fetch import is_link
from .parse import PDF_NAME, read_index

_CYCLE = re.compile(r"[0-9]{4}")
# Every file from faa_files() in fetch.py, but not the index, which is always deleted last.
_ZIP_FILES = ("apt.zip", "cls_arsp.zip", "atc.zip", "arb.zip", "nav.zip", "fix.zip", "star.zip", "dp.zip")
_CYCLE_FILES = {"metafile.xml", *_ZIP_FILES}
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
# True where files can be deleted through a folder that is held open. Windows cannot, so the functions
# that end in _by_path check each path just before they delete it.
SAFE_CACHE_CLEANUP = os.name != "nt" and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW") \
    and {os.open, os.stat, os.unlink, os.rmdir} <= os.supports_dir_fd and os.listdir in os.supports_fd


def _open_dir(path: Path) -> int | None:
    """Open every directory component without following a link in the cache path."""
    if not SAFE_CACHE_CLEANUP:
        return None
    absolute = Path(os.path.abspath(path))
    try:
        fd = os.open(absolute.anchor, _FLAGS)
    except OSError:
        return None
    try:
        for part in absolute.parts[1:]:
            try:
                next_fd = os.open(part, _FLAGS, dir_fd=fd)
            except OSError as error:
                if error.errno not in (errno.ELOOP, errno.ENOTDIR):
                    raise
                # A system-owned link in a system-owned directory may be an alias such
                # as /var. A link inside a writable cache must never redirect cleanup.
                link = os.stat(part, dir_fd=fd, follow_symlinks=False)
                parent = os.fstat(fd)
                if not stat.S_ISLNK(link.st_mode) or link.st_uid != 0 or parent.st_uid != 0 \
                        or parent.st_mode & 0o022:
                    raise
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except OSError:
        os.close(fd)
        return None


def _regular_at(folder_fd: int, name: str) -> bool:
    """A regular file at this directory entry, without following a link."""
    try:
        return stat.S_ISREG(os.stat(name, dir_fd=folder_fd, follow_symlinks=False).st_mode)
    except OSError:
        return False


def _same_dir_entry(parent_fd: int, name: str, opened_fd: int) -> bool:
    """True if this name still refers to the directory already opened."""
    try:
        current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        opened = os.fstat(opened_fd)
        return stat.S_ISDIR(current.st_mode) and (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino)
    except OSError:
        return False


def _plain_folder(folder: Path) -> bool:
    """True for a folder that is not reached through a link, for the functions that end in _by_path."""
    folder = Path(os.path.abspath(folder))
    return folder.is_dir() and not any(is_link(part) for part in (folder, *folder.parents))


def _plain_file(path: Path) -> bool:
    """True for a regular file that is not a link."""
    return path.is_file() and not is_link(path)


def _prune_charts_by_path(folder: Path, names: set[str]) -> None:
    """Do the work of prune_chart_copies on Windows."""
    for name in names:
        try:
            if PDF_NAME.fullmatch(name) and _plain_folder(folder) and _plain_file(folder / name):
                (folder / name).unlink()
        except OSError:
            pass  # cache cleanup must not turn a finished build into a failure
    try:
        if _plain_folder(folder):
            folder.rmdir()  # an added file keeps it in place
    except OSError:
        pass


def _prune_cycle_by_path(folder: Path) -> None:
    """Do the work of _prune_cycle on Windows: delete one old cycle, if every entry in it is known."""
    try:
        if not _plain_folder(folder) or not _plain_file(folder / "metafile.xml"):
            return
        index = read_index(folder / "metafile.xml")
        if index.cycle != folder.name:
            return
        pdf_names = {chart.pdf for airport in index.airports.values() for chart in airport.charts}
        charts = folder / "charts"
        saved = []
        for path in folder.iterdir():
            if path == charts and _plain_folder(charts):
                saved = list(charts.iterdir())
            elif path.name not in _CYCLE_FILES or not _plain_file(path):
                return
        if any(path.name not in pdf_names or not _plain_file(path) for path in saved):
            return
        # The index goes last, because without it a later run could not recognize what is left.
        for path in (*saved, *(folder / name for name in _ZIP_FILES)):
            if _plain_folder(path.parent) and _plain_file(path):
                path.unlink()
        if charts.exists():
            charts.rmdir()
        if [path.name for path in folder.iterdir()] == ["metafile.xml"]:
            (folder / "metafile.xml").unlink()
            folder.rmdir()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
        return  # a partial, changed or inaccessible cache is left for review


def prune_chart_copies(folder: Path, names: set[str]) -> None:
    """Remove only named chart copies, leaving any other files in this cache folder."""
    if not SAFE_CACHE_CLEANUP:
        _prune_charts_by_path(folder, names)
        return
    parent_fd = _open_dir(folder.parent)
    if parent_fd is None:
        return
    try:
        try:
            chart_fd = os.open(folder.name, _FLAGS, dir_fd=parent_fd)
        except OSError:
            return
        try:
            for name in names:
                if PDF_NAME.fullmatch(name) and _regular_at(chart_fd, name):
                    try:
                        os.unlink(name, dir_fd=chart_fd)
                    except OSError:
                        pass  # cache cleanup must not turn a finished build into a failure
            if _same_dir_entry(parent_fd, folder.name, chart_fd):
                try:
                    os.rmdir(folder.name, dir_fd=parent_fd)  # an added file keeps it in place
                except OSError:
                    pass
        finally:
            os.close(chart_fd)
    finally:
        os.close(parent_fd)


def prune_old_cycles(cache: Path, keep: set[str]) -> None:
    """Remove old FAA cache entries only when every entry is recognized."""
    if not SAFE_CACHE_CLEANUP:
        try:
            cycles = [path for path in cache.iterdir() if _CYCLE.fullmatch(path.name) and path.name not in keep]
        except OSError:
            return
        for path in cycles:
            _prune_cycle_by_path(path)
        return
    cache_fd = _open_dir(cache)
    if cache_fd is None:
        return
    try:
        try:
            cycles = os.listdir(cache_fd)
        except OSError:
            return
        for cycle in cycles:
            if not _CYCLE.fullmatch(cycle) or cycle in keep:
                continue
            try:
                cycle_fd = os.open(cycle, _FLAGS, dir_fd=cache_fd)
            except OSError:
                continue
            try:
                _prune_cycle(cache, cache_fd, cycle, cycle_fd)
            finally:
                os.close(cycle_fd)
    finally:
        os.close(cache_fd)


def _prune_cycle(cache: Path, cache_fd: int, cycle: str, cycle_fd: int) -> None:
    """Delete known files through held descriptors, so a parent swap cannot redirect deletion."""
    if not _same_dir_entry(cache_fd, cycle, cycle_fd) or not _regular_at(cycle_fd, "metafile.xml"):
        return
    try:
        index = read_index(cache / cycle / "metafile.xml")
        if index.cycle != cycle or not _same_dir_entry(cache_fd, cycle, cycle_fd):
            return
        pdf_names = {chart.pdf for airport in index.airports.values() for chart in airport.charts}
        top = os.listdir(cycle_fd)
        if any(name not in _CYCLE_FILES | {"charts"} for name in top):
            return
        if any(not _regular_at(cycle_fd, name) for name in top if name != "charts"):
            return
        if "charts" in top:
            chart_fd = os.open("charts", _FLAGS, dir_fd=cycle_fd)
            try:
                chart_names = os.listdir(chart_fd)
                if any(name not in pdf_names or not _regular_at(chart_fd, name) for name in chart_names):
                    return
                for name in chart_names:
                    os.unlink(name, dir_fd=chart_fd)
                if not _same_dir_entry(cycle_fd, "charts", chart_fd):
                    return
                os.rmdir("charts", dir_fd=cycle_fd)
            finally:
                os.close(chart_fd)
        remaining = os.listdir(cycle_fd)
        if any(name not in _CYCLE_FILES or not _regular_at(cycle_fd, name) for name in remaining):
            return
        for name in (*_ZIP_FILES, "metafile.xml"):
            if name in remaining:
                os.unlink(name, dir_fd=cycle_fd)
        if _same_dir_entry(cache_fd, cycle, cycle_fd):
            os.rmdir(cycle, dir_fd=cache_fd)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
        # A partial, changed or inaccessible cache is left for review.
        return
