"""Downloads, against a small web server on this machine."""

import contextlib
import gzip
import io
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from artcc_charts import fetch

# The file the server offers, and the dates of its first and second versions.
BODY = b"<charts/>" * 1000
FIRST = "Tue, 03 Nov 2026 16:07:44 GMT"
REVISED = "Wed, 04 Nov 2026 10:00:00 GMT"


class Server(BaseHTTPRequestHandler):
    """A stand-in for the FAA's server that records its answers."""

    def setup(self):
        """Count connections, and keep them open if the test wants that."""
        self.server.connections += 1
        self.protocol_version = "HTTP/1.1" if self.server.stays_open else "HTTP/1.0"
        super().setup()

    def do_GET(self):
        """Send the file, or 304 if the caller already has the latest one. Can cut the file short."""
        site = self.server
        if self.path == "/missing":
            self.send_error(404)
            return
        if self.path.startswith("/moved-to/"):
            self.send_response(302)
            self.send_header("Location", self.path.removeprefix("/moved-to/"))
            self.end_headers()
            return
        if self.path == "/odd-date":
            self.send_response(200)
            self.send_header("Last-Modified", "yesterday")
            self.end_headers()
            return
        if self.headers.get("If-Modified-Since") == site.changed:
            site.answers.append(304)
            self.send_response(304)
            self.end_headers()
            return
        site.answers.append(200)
        zipped = site.zips and "gzip" in self.headers.get("Accept-Encoding", "")
        body = gzip.compress(site.body) if zipped else site.body
        self.send_response(200)
        self.send_header("Last-Modified", site.changed)
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        else:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        # Leave this many bytes off the end, to act like a connection that broke.
        cut = site.cuts.pop() if site.cuts else 0
        if site.damages:  # a few wrong bytes near the start
            body = body[:10] + site.damages.pop() + body[14:]
        self.wfile.write(body[:len(body) - cut])
        if cut or site.hangs_up:  # without the warning that a "Connection: close" header would give
            self.close_connection = True

    def do_HEAD(self):
        """Send only the date of the file."""
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Last-Modified", self.server.changed)
        self.send_header("Content-Length", str(len(self.server.body)))
        self.end_headers()

    def log_message(self, *args):
        """Keep the server's request log out of the test output."""
        pass


class DownloadTest(unittest.TestCase):
    """When files are downloaded, and when they are not."""

    def setUp(self):
        """Start the server and make a temporary folder."""
        self.site = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        # What the server offers, whether it zips, what it answered, how many bytes to cut from coming
        # answers, how often it was connected to, and whether it keeps or drops connections.
        self.site.body, self.site.changed, self.site.zips = BODY, FIRST, True
        self.site.answers, self.site.cuts, self.site.damages = [], [], []
        self.site.connections, self.site.stays_open, self.site.hangs_up = 0, False, False
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "2612" / "file"

    def get(self, path="file") -> bytes:
        """Download the file from the server and return its contents."""
        url = f"http://127.0.0.1:{self.site.server_port}/{path}"
        with mock.patch.object(fetch.time, "sleep"), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1"}):
            return fetch.download(url, self.target).read_bytes()

    def test_downloads_again_only_after_a_change(self):
        """A file is downloaded once, then again only when the server has a newer one."""
        self.assertEqual(self.get(), BODY)
        self.assertEqual(self.get(), BODY)
        self.assertEqual(self.site.answers, [200, 304])
        self.site.body, self.site.changed = b"new", REVISED
        self.assertEqual(self.get(), b"new")

    def test_gives_up_on_a_file_that_is_far_too_large(self):
        """A file past the size limit is refused, however small it was while zipped, and nothing is kept."""
        for zips in (True, False):
            with self.subTest(zips=zips), mock.patch.object(fetch, "MAX_BYTES", len(BODY) - 1):
                self.site.zips = zips
                with self.assertRaisesRegex(RuntimeError, "far larger"):
                    self.get()
                self.assertFalse(self.target.exists())

    def test_retries_a_download_cut_short(self):
        """An incomplete download is tried again, zipped or not."""
        for zips in (True, False):
            with self.subTest(zips=zips):
                self.site.zips, self.site.cuts = zips, [20]
                self.target.unlink(missing_ok=True)
                self.assertEqual(self.get(), BODY)

    def test_retries_a_damaged_download(self):
        """A zipped download that cannot be unzipped is tried again."""
        self.site.damages = [b"\xff\xff\xff\xff"]
        self.assertEqual(self.get(), BODY)
        self.assertEqual(self.site.answers, [200, 200])

    def test_a_date_that_makes_no_sense_is_a_failed_download(self):
        """A bad header ends in the usual message, not in a Python error."""
        with self.assertRaisesRegex(RuntimeError, "could not download"):
            self.get("odd-date")

    def test_follows_redirects_only_within_the_faa(self):
        """The same server may send us on, and so may one FAA server to another, but nobody else."""
        here = f"http://127.0.0.1:{self.site.server_port}/file"
        self.assertEqual(self.get(f"moved-to/{here}"), BODY)
        for address in ("http://localhost:1/file", "https://example.com/file", "https://faa.gov.example.com/file",
                        "http://aeronav.faa.gov/file"):
            with self.subTest(address=address), self.assertRaisesRegex(RuntimeError, "redirected away"):
                self.get(f"moved-to/{address}")
        request = fetch.urllib.request.Request("https://aeronav.faa.gov/a.pdf")
        moved = fetch._StaysAtFAA().redirect_request(request, None, 302, "", {}, "https://charts.faa.gov/a.pdf")
        self.assertEqual(moved.full_url, "https://charts.faa.gov/a.pdf")

    def test_index_that_is_cut_short_is_not_kept(self):
        """An index without its end is deleted, so that the next run gets it again."""
        index = self.target.with_name("metafile.xml")
        index.parent.mkdir()
        index.write_text("<digital_tpp cycle='2612'><state_code ID='CO'>")
        with self.assertRaises(RuntimeError):
            fetch.reject_wrong_file(index)
        self.assertFalse(index.exists())

    def get_many(self, count: int, path="file") -> list[bytes]:
        """Download new copies of the file one after another on one connection."""
        self.site.stays_open, self.site.zips = True, False
        connection = fetch.Connection()
        self.addCleanup(connection.close)
        url = f"http://127.0.0.1:{self.site.server_port}/{path}"
        with mock.patch.object(fetch.time, "sleep") as self.sleep, \
                mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1"}):
            return [fetch.download(url, self.target.with_name(str(n)), quiet=True, connection=connection).read_bytes()
                    for n in range(count)]

    def test_reuses_a_connection(self):
        """Several files need only one connection."""
        self.assertEqual(self.get_many(5), [BODY] * 5)
        self.assertEqual(self.site.connections, 1)

    def test_asks_for_a_date_without_downloading(self):
        """The date matches the one a download leaves on its file, and a missing file has none."""
        self.get_many(1)
        connection, base = fetch.Connection(), f"http://127.0.0.1:{self.site.server_port}"
        self.addCleanup(connection.close)
        with mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1"}):
            dates = [fetch.last_changed(f"{base}/{name}", connection) for name in ("file", "missing", "file")]
        saved = self.target.with_name("0").stat().st_mtime
        self.assertEqual(dates, [saved, None, saved])
        self.assertEqual(self.site.connections, 2)  # one for the download, one for all the questions

    def test_connects_again_when_the_server_hangs_up(self):
        """A dropped connection is replaced at once, without counting as a failed try."""
        self.site.hangs_up = True
        self.assertEqual(self.get_many(3), [BODY] * 3)
        self.assertEqual(self.site.connections, 3)
        self.sleep.assert_not_called()

    def test_reused_connection_survives_a_file_cut_short(self):
        """The rest of a broken answer must not end up in the next file."""
        self.site.cuts = [0, 20, 0]
        self.assertEqual(self.get_many(3), [BODY] * 3)

    def test_missing_file_on_a_reused_connection(self):
        """A file the FAA does not have is told apart from a failure."""
        with self.assertRaises(fetch.NotAtFAA):
            self.get_many(1, "missing")


class InputGuardTest(unittest.TestCase):
    """Refuse malformed or oversized responses without a network connection."""

    def test_malformed_response_headers_fail_cleanly(self):
        """An invalid length or date fails as a download error and leaves no target file."""
        class Response(io.BytesIO):
            """An answer with the headers given."""

            def __init__(self, headers):
                """Keep the headers, and give BODY as the content."""
                super().__init__(BODY)
                self.headers = headers

        with tempfile.TemporaryDirectory() as name, mock.patch.object(fetch, "ATTEMPTS", 1):
            target = Path(name) / "file"
            for headers, message in (
                ({"Content-Length": "not-a-length", "Last-Modified": FIRST}, "invalid Content-Length"),
                ({"Content-Length": str(len(BODY)), "Last-Modified": "not-a-date"}, "invalid Last-Modified"),
            ):
                with self.subTest(message=message), mock.patch.object(fetch, "_open", return_value=Response(headers)):
                    with self.assertRaisesRegex(RuntimeError, message):
                        fetch.download("https://example.invalid/file", target, quiet=True)
                    self.assertFalse(target.exists())

    def test_connection_drain_has_a_limit(self):
        """An oversized remainder or error response closes the connection after a bounded read."""
        class EndlessResponse:
            """An answer that never ends, which notes how much of it was read."""

            headers = {}
            reason = "error"

            def __init__(self, status):
                """Start with nothing read."""
                self.status = status
                self.requested = []

            def read(self, size):
                """Give as much as is asked for."""
                self.requested.append(size)
                return b"x" * size

        for status in (200, 404):
            with self.subTest(status=status):
                connection = fetch.Connection()
                connection.http = mock.Mock()
                response = EndlessResponse(status)
                with mock.patch.object(connection, "_send", return_value=response):
                    if status == 200:
                        with connection.open("http://example.invalid/file"):
                            pass
                    else:
                        with self.assertRaises(urllib.error.HTTPError) as caught:
                            with connection.open("http://example.invalid/file"):
                                pass
                        caught.exception.close()
                self.assertEqual(sum(response.requested), fetch.MAX_DRAIN_BYTES)
                self.assertIsNone(connection.http)


if __name__ == "__main__":
    unittest.main()
