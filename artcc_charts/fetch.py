"""Download FAA files, keeping copies so that a repeat run only asks whether they changed.

fetch_cycle() is the way in for a normal build. It gets three files:

    metafile.xml   The chart index: every airport, its charts and their PDF names
    apt.zip        Airport facts. We use the responsible center and the kind of tower
    cls_arsp.zip   Which airports are in Class B, C or D airspace

How a repeat download is avoided: each saved file is given the date the FAA last changed it. The
next request sends that date back as If-Modified-Since, and the FAA answers 304 (not modified),
without the file, if ours is still the latest.

Connection and last_changed() are for the thousands of small PDFs of an offline copy.
"""

from __future__ import annotations

import gzip
import http.client
import os
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from base64 import b64encode
from contextlib import contextmanager
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .config import METAFILE_URL, NASR_URL
from .cycle import Cycle

# How the script names itself to the FAA, and how often it tries a failed download.
HEADERS = {"User-Agent": "artcc-charts/1.0"}
ATTEMPTS = 4
# No single FAA file comes near this size. The index is 16 MB, and the largest chart a few MB.
MAX_BYTES = 200_000_000
# The most to read of an answer nobody needs, to keep its connection for the next request.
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


def _save(response, partial: Path) -> None:
    """Write a response to a file, unzipped, and give the file the date the FAA last changed it."""
    zipped = response.headers.get("Content-Encoding") == "gzip"
    with open(partial, "wb") as out:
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
        if partial.stat().st_size != length:
            raise OSError("incomplete download")
    # Put the FAA's date on the file, for If-Modified-Since next time.
    changed = response.headers.get("Last-Modified")
    if changed:
        try:
            moment = parsedate_to_datetime(changed).timestamp()
            os.utime(partial, (moment, moment))
        except (TypeError, ValueError, OverflowError):
            raise OSError("invalid Last-Modified") from None


def download(url: str, target: Path, quiet: bool = False, starts_with: bytes = b"",
             connection: Connection | None = None) -> Path:
    """Download a file, unless the copy already here is still the FAA's latest.

    quiet leaves out the message for each file. starts_with is what the file must begin with,
    such as b"%PDF". connection is an open Connection to use, in place of a new one each time.
    Raises NotAtFAA if there is no such file, or RuntimeError after ATTEMPTS failed tries.
    """
    open_url = connection.open if connection else _open
    headers = {"Accept-Encoding": "gzip"}  # the chart index is 16 MB, or 0.6 MB zipped
    if target.exists():
        headers["If-Modified-Since"] = formatdate(target.stat().st_mtime, usegmt=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Written under another name first, so that a half-finished file never looks like a good one.
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with open_url(url, **headers) as response:
                _save(response, partial)
            with open(partial, "rb") as file:
                if file.read(len(starts_with)) != starts_with:
                    raise OSError("not the expected kind of file")
            partial.replace(target)
            if not quiet:
                print(f"Downloaded {url}")
            return target
        # The last two: a size or date that makes no sense, and damaged zipped data.
        except (OSError, EOFError, http.client.HTTPException, ValueError, zlib.error) as error:
            # Any answer but 200 arrives here as an error, also the harmless 304.
            code = error.code if isinstance(error, urllib.error.HTTPError) else None
            if code == 304:  # not modified
                if not quiet:
                    print(f"No change to {url}")
                return target
            _wait_or_give_up(url, attempt, error)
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
    if path.suffix == ".zip":
        good = zipfile.is_zipfile(path)
    else:
        with open(path, "rb") as file:
            good = b"<digital_tpp" in file.read(1000)
            # The end must be there too. The FAA could post a file that is cut short.
            file.seek(max(0, path.stat().st_size - 1000))
            good = good and b"</digital_tpp>" in file.read()
    if not good:
        path.unlink()
        raise RuntimeError(f"the FAA sent something else in place of {path.name}. Run this again later.")


def fetch_cycle(cycle: Cycle, cache: Path) -> dict[str, Path]:
    """Get a cycle's three FAA files and return where each one is."""
    folder = cache / cycle.id
    # The airport files are named after the first day of the cycle, such as 26_Nov_2026.
    date = f"{cycle.start:%d_%b_%Y}"
    files = {
        "metafile": download(METAFILE_URL.format(cycle=cycle.id), folder / "metafile.xml"),
        "airports": download(NASR_URL.format(date=date, group="APT"), folder / "apt.zip"),
        "airspace": download(NASR_URL.format(date=date, group="CLS_ARSP"), folder / "cls_arsp.zip"),
    }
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
