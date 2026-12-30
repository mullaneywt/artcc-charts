"""Download FAA files, keeping copies so that a repeat run only asks whether they changed.

fetch_cycle() is the way in for a normal build. It gets these files:

    metafile.xml   The chart index: every airport, its charts and their PDF names
    apt.zip        Airport facts. We use the responsible center, the kind of tower and the direction of runways
    cls_arsp.zip   Which airports are in Class B, C or D airspace
    atc.zip        Which approach control works each airport
    arb.zip        The boundaries of the centers
    nav.zip        VORs and other navaids, for the map and the directions of arrivals and departures
    fix.zip        Fixes, for the same
    star.zip       The routes of arrivals, for their directions
    dp.zip         The routes of departures, for the same

The site can do without the last six.

How a repeat download is avoided: each saved file is given the date the FAA last changed it. The
next request sends that date back as If-Modified-Since, and the FAA answers 304 (not modified),
without the file, if ours is still the latest.

Connection and last_changed() are for the thousands of small PDFs of an offline copy.
"""

from __future__ import annotations

import errno
import gzip
import http.client
import os
import secrets
import stat
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from base64 import b64encode
from contextlib import ExitStack, contextmanager
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from .config import METAFILE_URL, NASR_URL
from .cycle import Cycle

# How the script names itself to the FAA, and how often it tries a failed download.
HEADERS = {"User-Agent": "artcc-charts/1.0"}
ATTEMPTS = 4
# The files from faa_files() that a site can be built without. Charts matter more than positions, the map, directions
# and the inbound and departing aircraft in the airport row.
OPTIONAL_FILES = {"control", "boundaries", "navaids", "fixes", "arrivals", "departures"}
# No single FAA file comes near this size. The index is 16 MB, and the largest chart a few MB.
MAX_BYTES = 200_000_000
MAX_DRAIN_BYTES = 1_000_000


class NotAtFAA(RuntimeError):
    """The FAA has no file at this address."""


class _StaysAtFAA(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to the same server, or to another FAA one over https."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Refuse the redirect, or leave it to the standard library."""
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        same_server = (old.scheme, old.netloc) == (new.scheme, new.netloc)
        if not same_server and not (new.scheme == "https" and (new.hostname or "").endswith(".faa.gov")):
            raise urllib.error.HTTPError(req.full_url, code, f"redirected away from the FAA, to {newurl!r}", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_StaysAtFAA)


def _open(url: str, method: str = "GET", **headers: str):
    """Send a request to the FAA and return the open response."""
    request = urllib.request.Request(url, headers={**HEADERS, **headers}, method=method)
    return _opener.open(request, timeout=120)


class Connection:
    """One connection to one server, kept open between requests. For many small files, that is
    about twice as fast as a new connection each time. Not for sharing between threads."""

    def __init__(self):
        """Wait to connect until the first request."""
        self.http = None

    def _connect(self, url: str) -> http.client.HTTPConnection:
        """Prepare a connection, through a proxy if this computer uses one."""
        site = urlsplit(url)
        kind = http.client.HTTPSConnection if site.scheme == "https" else http.client.HTTPConnection
        # The standard library reads the proxy from the environment, or from Windows or macOS settings.
        proxy = None if urllib.request.proxy_bypass(site.netloc) else urllib.request.getproxies().get(site.scheme)
        if not proxy:
            return kind(site.netloc, timeout=120)
        via = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        # A proxy address may hold a name and password: http://name:password@host:port
        login = f"{unquote(via.username)}:{unquote(via.password or '')}" if via.username else ""
        connection = kind(via.hostname, via.port or 80, timeout=120)
        # Connect to the proxy, which passes everything on to the FAA's server.
        connection.set_tunnel(site.netloc, headers={
            "Proxy-Authorization": f"Basic {b64encode(login.encode()).decode()}"} if login else {})
        return connection

    def _send(self, url: str, method: str, headers: dict[str, str]) -> http.client.HTTPResponse:
        """Send a request on the open connection, or on a new one if there is none."""
        if self.http is None:
            self.http = self._connect(url)
        site = urlsplit(url)
        # On an open connection, a request names only the path, not the whole address.
        self.http.request(method, site.path + (f"?{site.query}" if site.query else ""), headers={**HEADERS, **headers})
        return self.http.getresponse()

    def _drain(self, response: http.client.HTTPResponse) -> None:
        """Read a small remainder for reuse, or close a connection with a larger response."""
        left = MAX_DRAIN_BYTES
        while left > 0:
            piece = response.read(min(left, 1 << 16))
            if not piece:
                return
            left -= len(piece)
        self.close()

    @contextmanager
    def open(self, url: str, method: str = "GET", **headers: str):
        """Give the open response, like _open. After any problem, the next request connects again."""
        try:
            # An error on a connection used before may only mean that it went stale. On a new one it is real.
            reused = self.http is not None
            try:
                response = self._send(url, method, headers)
            except ConnectionError:
                if not reused:
                    raise
                self.close()  # servers drop idle connections, so that is no failure yet
                response = self._send(url, method, headers)
            if response.status != 200:
                self._drain(response)
                raise urllib.error.HTTPError(url, response.status, response.reason, response.headers, None)
            # The caller's `with` block runs here, and then this carries on.
            yield response
            self._drain(response)  # anything left over would get in the way of the next answer
        except urllib.error.HTTPError:
            raise  # an answer like any other, so the connection is still good
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Hang up, if connected."""
        if self.http:
            self.http.close()
            self.http = None


def _save(response, out: BinaryIO) -> float | None:
    """Write an unzipped response and return the date the FAA last changed it."""
    zipped = response.headers.get("Content-Encoding") == "gzip"
    # A download cut short raises EOFError when zipped. Otherwise the size shows it.
    source = gzip.GzipFile(fileobj=response) if zipped else response
    # In pieces, to stop at MAX_BYTES. A small zipped answer can unpack to any size.
    size = 0
    while piece := source.read(1 << 16):
        size += len(piece)
        if size > MAX_BYTES:
            raise OSError("far larger than any FAA file")
        out.write(piece)
    expected = response.headers.get("Content-Length")
    if expected and not zipped:
        if not expected.isascii() or not expected.isdecimal():
            raise OSError("invalid Content-Length")
        try:
            length = int(expected)
        except ValueError:
            raise OSError("invalid Content-Length") from None
        if size != length:
            raise OSError("incomplete download")
    # Put the FAA's date on the file, for If-Modified-Since next time.
    changed = response.headers.get("Last-Modified")
    if changed:
        try:
            return parsedate_to_datetime(changed).timestamp()
        except (TypeError, ValueError, OverflowError):
            raise OSError("invalid Last-Modified") from None
    return None


_CACHE_DIR_FDS = os.name != "nt" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") \
    and {os.open, os.mkdir, os.stat, os.unlink, os.rename} <= os.supports_dir_fd \
    and os.stat in os.supports_follow_symlinks


def is_link(path: Path) -> bool:
    """True for a symbolic link, or a Windows junction, which is a link that anyone may make."""
    return path.is_symlink() or path.is_junction()


def _open_cache_parent(target: Path, create: bool = True) -> int | None:
    """Open the file's parent without following a replaceable ancestor link."""
    parent = Path(os.path.abspath(target.parent))
    if not _CACHE_DIR_FDS:
        if any(is_link(part) for part in (parent, *parent.parents)):
            raise OSError("a cache folder contains a link")
        if create:
            parent.mkdir(parents=True, exist_ok=True)
        elif not parent.is_dir():
            raise OSError("cache folder is missing")
        if any(is_link(part) for part in (parent, *parent.parents)):
            raise OSError("a cache folder contains a link")
        return None

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(parent.anchor, flags)
    try:
        for part in parent.parts[1:]:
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
                # A system-owned link such as /var cannot be replaced by a regular user.
                link = os.stat(part, dir_fd=fd, follow_symlinks=False)
                ancestor = os.fstat(fd)
                if not stat.S_ISLNK(link.st_mode) or link.st_uid != 0 or ancestor.st_uid != 0 \
                        or ancestor.st_mode & 0o022:
                    raise
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _cache_stat(target: Path, parent_fd: int | None = None) -> os.stat_result | None:
    """Inspect a cached file without following a link placed at its path."""
    try:
        found = (target.lstat() if parent_fd is None else
                 os.stat(target.name, dir_fd=parent_fd, follow_symlinks=False))
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(found.st_mode):
        raise OSError("cached file is not a regular file")
    return found


def _same_file(before: os.stat_result | None, after: os.stat_result | None) -> bool:
    """True if a conditional response still refers to the cached file we asked about."""
    if before is None or after is None:
        return before is after
    # Windows gives one ctime for a path and another for the same file once it is open, so it says
    # nothing there. Comparing it would refuse every FAA file.
    if os.name != "nt" and before.st_ctime_ns != after.st_ctime_ns:
        return False
    return (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) \
        == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)


def download(url: str, target: Path, quiet: bool = False, starts_with: bytes = b"",
             connection: Connection | None = None) -> Path:
    """Download a file, unless the copy already here is still the FAA's latest.

    quiet leaves out the message for each file. starts_with is what the file must begin with,
    such as b"%PDF". connection is an open Connection to use, in place of a new one each time.
    Raises NotAtFAA if there is no such file, or RuntimeError after ATTEMPTS failed tries.
    """
    try:
        parent_fd = _open_cache_parent(target)
    except OSError as error:
        raise RuntimeError("unsafe cache folder") from error
    try:
        return _download_in_cache(url, target, quiet, starts_with, connection, parent_fd)
    finally:
        if parent_fd is not None:
            os.close(parent_fd)


def _download_in_cache(url: str, target: Path, quiet: bool, starts_with: bytes,
                       connection: Connection | None, parent_fd: int | None) -> Path:
    """Use one held cache folder for all checks, temporary files, and replacements."""
    open_url = connection.open if connection else _open
    headers = {"Accept-Encoding": "gzip"}  # the chart index is 16 MB, or 0.6 MB zipped
    try:
        cached = _cache_stat(target, parent_fd)
    except OSError as error:
        raise RuntimeError(f"unsafe cached file {target.name}: {error}") from error
    if cached is not None:
        headers["If-Modified-Since"] = formatdate(cached.st_mtime, usegmt=True)
    # An exclusive, unpredictable name avoids opening an existing .part link or file.
    for attempt in range(1, ATTEMPTS + 1):
        partial = None
        written_file = None
        try:
            # Keep the temporary descriptor open through the identity check. If its path is
            # replaced, the original inode cannot be reused while that descriptor is open.
            with ExitStack() as opened:
                with open_url(url, **headers) as response:
                    if parent_fd is None:
                        file = opened.enter_context(tempfile.NamedTemporaryFile(
                            mode="w+b", prefix=f".{target.name}.", suffix=".part",
                            dir=target.parent, delete=False))
                        partial = Path(file.name)
                    else:
                        temp_name = f".{target.name}.{secrets.token_hex(16)}.part"
                        temp_fd = os.open(temp_name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                          0o600, dir_fd=parent_fd)
                        partial = temp_name
                        try:
                            file = os.fdopen(temp_fd, "w+b")
                        except BaseException:
                            os.close(temp_fd)
                            raise
                        opened.enter_context(file)
                    changed = _save(response, file)
                    file.flush()
                    file.seek(0)
                    if file.read(len(starts_with)) != starts_with:
                        raise OSError("not the expected kind of file")
                    if changed is not None and parent_fd is not None:
                        if os.utime in os.supports_fd:
                            os.utime(file.fileno(), (changed, changed))
                        else:
                            os.utime(partial, (changed, changed), dir_fd=parent_fd,
                                     follow_symlinks=False)
                    written_file = os.fstat(file.fileno())
                if not _same_file(cached, _cache_stat(target, parent_fd)):
                    raise OSError("cached file changed during download")
                current_temp = _cache_stat(partial if parent_fd is None else Path(partial), parent_fd)
                if current_temp is None or (written_file.st_dev, written_file.st_ino) != (
                        current_temp.st_dev, current_temp.st_ino):
                    raise OSError("temporary file changed during download")
                if parent_fd is None:
                    # Windows cannot replace a file that is open here, or date it other than by name.
                    # An offline copy needs the FAA's date, to know which charts it already has.
                    file.close()
                    if changed is not None:
                        os.utime(partial, (changed, changed))
                    partial.replace(target)
                else:
                    os.rename(partial, target.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
            if not quiet:
                print(f"Downloaded {url}")
            return target
        # The last two: a size or date that makes no sense, and damaged zipped data.
        except (OSError, EOFError, http.client.HTTPException, ValueError, zlib.error) as error:
            # Any answer but 200 arrives here as an error, also the harmless 304.
            code = error.code if isinstance(error, urllib.error.HTTPError) else None
            if code == 304:  # not modified
                try:
                    current = _cache_stat(target, parent_fd)
                except OSError as changed:
                    raise RuntimeError(f"unsafe cached file {target.name}: {changed}") from changed
                if cached is None or not _same_file(cached, current):
                    raise RuntimeError(f"cached file {target.name} changed during download") from error
                if not quiet:
                    print(f"No change to {url}")
                return target
            _wait_or_give_up(url, attempt, error)
        finally:
            if partial is not None:
                if parent_fd is None:
                    partial.unlink(missing_ok=True)
                else:
                    try:
                        os.unlink(partial, dir_fd=parent_fd)
                    except FileNotFoundError:
                        pass
    raise AssertionError("unreachable")  # the last try above always returns or raises


def _wait_or_give_up(url: str, attempt: int, error: Exception) -> None:
    """After a failed try, wait before the next one, or raise if there is no point in one."""
    # The server refuses the file or does not have it, so asking again won't help.
    if isinstance(error, urllib.error.HTTPError) and error.code in (403, 404):
        raise NotAtFAA(f"could not download {url}: {error}") from error
    if attempt == ATTEMPTS:
        raise RuntimeError(f"could not download {url}: {error}") from error
    time.sleep(5 * attempt)  # 5 seconds, then 10, then 15


def last_changed(url: str, connection: Connection) -> float | None:
    """Ask when the FAA last changed a file, without downloading it. None if it has no such file."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with connection.open(url, "HEAD") as response:
                return parsedate_to_datetime(response.headers["Last-Modified"]).timestamp()
        except (OSError, http.client.HTTPException, TypeError, ValueError, OverflowError) as error:
            try:
                _wait_or_give_up(url, attempt, error)
            except NotAtFAA:
                return None
    raise AssertionError("unreachable")


def reject_wrong_file(path: Path) -> None:
    """Delete a file that is not what the FAA should have sent, such as an error page, so a later run gets it again."""
    try:
        parent_fd = _open_cache_parent(path, create=False)
    except OSError as error:
        raise RuntimeError("unsafe cache folder") from error
    try:
        if parent_fd is None and path.is_symlink():
            raise RuntimeError(f"unsafe cached file {path.name}")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(path.name if parent_fd is not None else path, flags,
                         **({"dir_fd": parent_fd} if parent_fd is not None else {}))
        except OSError as error:
            raise RuntimeError(f"unsafe cached file {path.name}") from error
        with os.fdopen(fd, "rb") as file:
            original = os.fstat(file.fileno())
            if not stat.S_ISREG(original.st_mode):
                raise RuntimeError(f"unsafe cached file {path.name}")
            if path.suffix == ".zip":
                good = zipfile.is_zipfile(file)
            else:
                good = b"<digital_tpp" in file.read(1000)
                # The end must be there too. The FAA could post a file that is cut short.
                file.seek(max(0, original.st_size - 1000))
                good = good and b"</digital_tpp>" in file.read()
        try:
            current = _cache_stat(path, parent_fd)
        except OSError as error:
            raise RuntimeError(f"unsafe cached file {path.name}: {error}") from error
        if not _same_file(original, current):
            raise RuntimeError(f"cached file {path.name} changed during validation")
        if not good:
            if parent_fd is None:
                path.unlink()
            else:
                os.unlink(path.name, dir_fd=parent_fd)
            raise RuntimeError(f"the FAA sent something else in place of {path.name}. Run this again later.")
    finally:
        if parent_fd is not None:
            os.close(parent_fd)


def faa_files(cycle: Cycle, cache: Path) -> dict[str, tuple[str, Path]]:
    """Return the address of each of a cycle's FAA files, and where its copy is kept."""
    folder = cache / cycle.id
    # The airport files are named after the first day of the cycle, such as 26_Nov_2026.
    date = f"{cycle.start:%d_%b_%Y}"
    return {
        "metafile": (METAFILE_URL.format(cycle=cycle.id), folder / "metafile.xml"),
        "airports": (NASR_URL.format(date=date, group="APT"), folder / "apt.zip"),
        "airspace": (NASR_URL.format(date=date, group="CLS_ARSP"), folder / "cls_arsp.zip"),
        "control": (NASR_URL.format(date=date, group="ATC"), folder / "atc.zip"),
        "boundaries": (NASR_URL.format(date=date, group="ARB"), folder / "arb.zip"),
        "navaids": (NASR_URL.format(date=date, group="NAV"), folder / "nav.zip"),
        "fixes": (NASR_URL.format(date=date, group="FIX"), folder / "fix.zip"),
        "arrivals": (NASR_URL.format(date=date, group="STAR"), folder / "star.zip"),
        "departures": (NASR_URL.format(date=date, group="DP"), folder / "dp.zip"),
    }


def fetch_cycle(cycle: Cycle, cache: Path) -> dict[str, Path]:
    """Get a cycle's FAA files and return where each one is, without those the site can do without."""
    files = {}
    for name, (url, path) in faa_files(cycle, cache).items():
        try:
            files[name] = download(url, path)
        except NotAtFAA as error:
            if name not in OPTIONAL_FILES:
                raise
            print(f"Note: {error}")
    for path in files.values():
        reject_wrong_file(path)
    return files


def is_pdf(url: str) -> bool:
    """True if the FAA serves a PDF at this address."""
    # HEAD asks for the details of a file without the file itself.
    try:
        with _open(url, "HEAD") as response:
            return response.status == 200 and "pdf" in response.headers.get("Content-Type", "").lower()
    except (OSError, http.client.HTTPException, ValueError):  # the last: a name that cannot be an address
        return False
