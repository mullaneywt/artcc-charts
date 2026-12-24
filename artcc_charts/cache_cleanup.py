"""Remove cached FAA files without deleting other files in the cache."""

from __future__ import annotations

import errno
import os
import re
import stat
from pathlib import Path

from .parse import PDF_NAME, read_index

_CYCLE = re.compile(r"[0-9]{4}")
_CYCLE_FILES = {"metafile.xml", "apt.zip", "cls_arsp.zip"}
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
# Without directory-relative operations, automatic cleanup cannot safely follow a changing path.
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


def prune_chart_copies(folder: Path, names: set[str]) -> None:
    """Remove only named chart copies, leaving any other files in this cache folder."""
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
        for name in ("apt.zip", "cls_arsp.zip", "metafile.xml"):
            if name in remaining:
                os.unlink(name, dir_fd=cycle_fd)
        if _same_dir_entry(cache_fd, cycle, cycle_fd):
            os.rmdir(cycle, dir_fd=cache_fd)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
        # A partial, changed or inaccessible cache is left for review.
        return
