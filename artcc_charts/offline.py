"""Save chart PDFs next to the site, so that it works without a network.

Only used with --offline. The live website never runs this. main() calls collect_charts() to get the
PDFs, and copy_charts_into_site() to put them in the new site's charts/ folder.

Most of the code here avoids downloads. A chart that did not change is kept from the old copy:

    find_reusable_charts()    Which saved charts are still good, going by the FAA's "changed" marks
    find_corrected_charts()   Which of those the FAA corrected without a mark, going by file dates

A chart kept from an earlier cycle is still valid, but the dates printed in its margin are
old. build.json and data/site.js list these as "carried", and the viewer tells the visitor.
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median

from .config import CHART_BASE, CORRECTION_AFTER_SECONDS, MAX_MISSING_CHARTS, ALWAYS_DOWNLOAD_TYPES
from .cycle import Cycle
from .fetch import Connection, NotAtFAA, download, is_link, last_changed
from .parse import PDF_NAME, SiteData

# The folder for the PDFs, inside the offline copy and inside the cache.
FOLDER = "charts"


@dataclass
class SavedCharts:
    """The PDFs for one offline copy, and what is imperfect about them."""

    files: dict[str, Path]  # PDF name, and where its copy is now
    kept_from_earlier_cycle: list[str]  # kept from an earlier cycle, so the dates printed on them are old
    missing: list[str]  # in the index, but not on the FAA's server
    downloaded: int  # how many are new in this run

    @property
    def summary(self) -> dict:
        """What build.json records, for the next run to compare with."""
        return {"carried": self.kept_from_earlier_cycle, "missing": self.missing}


def find_reusable_charts(data: SiteData, cycle: Cycle, previous: dict | None, old: Path) -> tuple[set[str], set[str]]:
    """Charts in the old copy that are still current, and those of them with old dates."""
    # There is no old copy, or it is a normal site without PDFs.
    if not previous or "offline" not in previous:
        return set(), set()
    folder = old / FOLDER
    if is_link(folder) or not folder.is_dir():
        return set(), set()
    have = {path.name for path in folder.iterdir() if PDF_NAME.fullmatch(path.name)
            and not path.is_symlink() and path.is_file()}
    # Same cycle: everything is good, and the old dates are the ones already recorded.
    if previous["cycle"] == cycle.id:
        return have, have & set(previous["offline"]["carried"])
    # The FAA marks what changed since the cycle before. After a longer gap, that is not enough.
    if Cycle(datetime.fromisoformat(previous["start"])).next == cycle:
        have -= data.changed_pdfs
        have -= {c.pdf for airports in data.centers.values() for a in airports for c in a.charts
                 if c.type in ALWAYS_DOWNLOAD_TYPES}
        return have, have  # all of them now come from an earlier cycle
    return set(), set()  # more than one cycle behind, so start again


def find_corrected_charts(dates: dict[str, float | None], has_old_dates: set[str], folder: Path) -> set[str]:
    """Charts that the FAA corrected after we saved them, going by when it last changed each file.

    dates has the FAA's date for each chart, or None if its server has no such file. has_old_dates is
    the charts we kept from an earlier cycle. folder is where our saved PDFs are.
    """
    known = [date for date in dates.values() if date is not None]
    if not known:
        return set()
    # The FAA posts a whole cycle within an hour, weeks ahead. A file with a later date is a correction.
    posted = median(known)
    found = set()
    for name, date in dates.items():
        if date is None:
            continue
        if name in has_old_dates:  # our file is from an earlier cycle, so its own date says nothing
            corrected = date > posted + CORRECTION_AFTER_SECONDS
        else:  # downloads keep the FAA's date. Some drives round it to 2 seconds.
            corrected = abs(date - (folder / name).stat().st_mtime) > 2
        if corrected:
            found.add(name)
    return found


def collect_charts(data: SiteData, cycle: Cycle, previous: dict | None, old: Path, cache: Path,
                   every_chart: bool) -> SavedCharts:
    """Download the charts that the old copy cannot supply. The old copy is left as it is."""
    # wanted: every chart this copy needs. keep: the ones to take from the old copy.
    # has_old_dates: the ones in keep with an earlier cycle's dates printed on them.
    wanted = {c.pdf for airports in data.centers.values() for a in airports for c in a.charts}
    keep, has_old_dates = find_reusable_charts(data, cycle, previous, old)
    if every_chart:
        keep -= has_old_dates
    keep &= wanted
    base = CHART_BASE.format(cycle=cycle.id)
    folder = cache / cycle.id / FOLDER  # kept if this run fails, so that the next one carries on
    files, missing = {}, []
    # Eight downloads run at once. Each thread sees its own `worker.connection`.
    worker = threading.local()
    connections = []

    def connect() -> None:
        """Give each worker its own connection, for all of its charts."""
        worker.connection = Connection()
        connections.append(worker.connection)

    def ask(url: str) -> float | None:
        """Get the date of one chart on the FAA's server."""
        return last_changed(url, worker.connection)

    def get(name: str) -> Path:
        """Download one chart, unless a run that failed already got the latest one."""
        return download(base + name, folder / name, quiet=True, starts_with=b"%PDF", connection=worker.connection)

    with ThreadPoolExecutor(max_workers=8, initializer=connect) as pool:
        try:
            if keep:
                print(f"Asking the FAA whether it corrected any of {len(keep)} saved charts", flush=True)
                names = sorted(keep)
                dates = dict(zip(names, pool.map(ask, [base + n for n in names])))
                corrected = find_corrected_charts(dates, has_old_dates, old / FOLDER)
                if previous["cycle"] != cycle.id:
                    # Also look for corrections to the cycle we saved, in case the new marks leave them out.
                    before = CHART_BASE.format(cycle=previous["cycle"])
                    dates = dict(zip(names, pool.map(ask, [before + n for n in names])))
                    corrected |= find_corrected_charts(dates, set(previous["offline"]["carried"]), old / FOLDER)
                keep -= corrected
                if corrected:
                    print(f"Corrected: {', '.join(sorted(corrected))}")
            files = {name: old / FOLDER / name for name in keep}
            to_get = sorted(wanted - keep)
            print(f"{len(wanted)} charts: {len(keep)} already here, {len(to_get)} to download")
            # Start all downloads, and handle each as it finishes, in whatever order that is.
            jobs = {pool.submit(get, name): name for name in to_get}
            for done, job in enumerate(as_completed(jobs), 1):
                try:
                    files[jobs[job]] = job.result()
                except NotAtFAA:
                    missing.append(jobs[job])
                    if len(missing) > MAX_MISSING_CHARTS:
                        raise RuntimeError(f"more than {MAX_MISSING_CHARTS} charts are not on the FAA's "
                                           f"server, such as {missing[0]}") from None
                if done % 100 == 0:
                    print(f"  {done} of {len(to_get)}", flush=True)
        except BaseException:
            # Also on Ctrl+C: drop the downloads that have not started, so that the script stops soon.
            pool.shutdown(cancel_futures=True)
            raise
    for connection in connections:
        connection.close()
    return SavedCharts(files, sorted(keep & has_old_dates), sorted(missing), len(to_get) - len(missing))


_PLAIN_FDS = os.name != "nt" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") \
    and {os.open, os.link, os.stat, os.unlink} <= os.supports_dir_fd


def _directory_fd(path: Path) -> int | None:
    """Open each directory without following a link inserted in an ancestor."""
    absolute = Path(os.path.abspath(path))
    if not _PLAIN_FDS:
        if any(is_link(part) for part in (absolute, *absolute.parents)):
            raise OSError("a chart folder contains a link")
        return None
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(absolute.anchor, flags)
    try:
        for part in absolute.parts[1:]:
            try:
                next_fd = os.open(part, flags, dir_fd=fd)
            except OSError as error:
                if error.errno not in (errno.ELOOP, errno.ENOTDIR):
                    raise
                # Some systems name their temporary folder through a system-owned link
                # (for example /var). It cannot be replaced by a regular user.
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


def _copy_chart(source: Path, target: Path, destination_fd: int | None) -> None:
    """Reuse a regular PDF without following a link at either path."""
    if not PDF_NAME.fullmatch(source.name) or source.name != target.name:
        raise OSError("not a plain PDF name")
    parent_fd = _directory_fd(source.parent)
    try:
        if parent_fd is None and source.is_symlink():
            raise OSError("saved chart is a link")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        source_fd = os.open(source.name if parent_fd is not None else source, flags,
                            **({"dir_fd": parent_fd} if parent_fd is not None else {}))
        try:
            source_stat = os.fstat(source_fd)
            if not stat.S_ISREG(source_stat.st_mode):
                raise OSError("saved chart is not a regular file")
            # A hard link keeps the file's date and takes no extra space. Never follow a link
            # substituted at the source pathname between the open and the link operation.
            linked = False
            by_folder = parent_fd is not None and destination_fd is not None
            if not by_folder or os.link in os.supports_follow_symlinks:
                try:
                    if by_folder:
                        os.link(source.name, target.name, src_dir_fd=parent_fd, dst_dir_fd=destination_fd,
                                follow_symlinks=False)
                    else:  # Windows links by path only. What was linked is compared just below
                        os.link(source, target)
                    linked = True
                except FileExistsError:
                    raise
                except OSError:
                    pass  # a drive without hard links gets a copy from the open descriptor
            if linked:
                made = os.stat(target.name, dir_fd=destination_fd, follow_symlinks=False) if by_folder else target.lstat()
                if not stat.S_ISREG(made.st_mode) or (made.st_dev, made.st_ino) != (
                        source_stat.st_dev, source_stat.st_ino):
                    raise OSError("saved chart changed while it was being linked")
                return
            create = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            target_fd = os.open(target.name if destination_fd is not None else target, create, 0o644,
                                **({"dir_fd": destination_fd} if destination_fd is not None else {}))
            with os.fdopen(target_fd, "wb") as out, os.fdopen(os.dup(source_fd), "rb") as opened:
                shutil.copyfileobj(opened, out)
                out.flush()
                if os.utime in os.supports_fd:
                    os.utime(out.fileno(), ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
            # Without the date, the next run would download this chart again.
            if os.utime not in os.supports_fd:
                os.utime(target, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
        finally:
            os.close(source_fd)
    finally:
        if parent_fd is not None:
            os.close(parent_fd)


def copy_charts_into_site(saved: SavedCharts, site: Path) -> set[str]:
    """Put the gathered PDFs into the new site folder and return their relative names."""
    folder = site / FOLDER
    folder.mkdir()
    written = {f"{FOLDER}/"}
    destination_fd = _directory_fd(folder)
    try:
        for name, source in saved.files.items():
            if not PDF_NAME.fullmatch(name):
                raise OSError("not a plain PDF name")
            _copy_chart(source, folder / name, destination_fd)
            written.add(f"{FOLDER}/{name}")
    finally:
        if destination_fd is not None:
            os.close(destination_fd)
    return written
