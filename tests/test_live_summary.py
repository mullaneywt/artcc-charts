"""Reading what is online before a build, .github/get-live-summary.sh, against a small local web server."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "get-live-summary.sh"
SUMMARY = json.dumps({"cycle": "2612", "centers": {"ZDV": {"airports": 125, "charts": 1066}}})


@unittest.skipUnless(all(map(shutil.which, ("bash", "curl", "jq"))), "needs bash, curl and jq, which GitHub's runners have")
@unittest.skipIf(os.name == "nt", "GitHub runs this script on Linux only")
class LiveSummaryTest(unittest.TestCase):
    """What the script does with each answer from the site."""

    def run_script(self, status, body="", moved=False, root_status=404):
        """Run the script against a pretend site. Return its exit code and the file it wrote, or None."""
        class Site(BaseHTTPRequestHandler):
            """A site that gives one answer."""

            def do_GET(self):
                """Answer for build.json, after a redirect if asked for one."""
                if moved and self.path.startswith("/charts/"):
                    self.send_response(301)
                    self.send_header("Location", "/moved/build.json")
                    self.end_headers()
                    return
                path = self.path.split("?")[0]
                self.send_response(status if path.endswith("/build.json") else root_status if path == "/charts/" else 400)
                self.send_header("Content-Length", str(len(body.encode())))
                self.end_headers()
                try:
                    self.wfile.write(body.encode())
                except BrokenPipeError:
                    pass  # curl can stop at the declared size limit before reading the body

            def log_message(self, *_):
                """Keep the test's output quiet."""

        server = HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            return self.run_against(f"http://127.0.0.1:{server.server_port}/charts")
        finally:
            server.shutdown()
            server.server_close()

    def run_against(self, address):
        """Run the script for one address. Return its exit code and the file it wrote, or None."""
        with tempfile.TemporaryDirectory() as name:
            out = Path(name) / "build.json"
            env = {**os.environ, "RETRIES": "0", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
            done = subprocess.run(["bash", str(SCRIPT), address, str(out)], env=env, capture_output=True)
            left = [path.name for path in Path(name).iterdir()]
            self.assertIn(left, ([], ["build.json"]))  # nothing half finished
            return done.returncode, out.read_text() if left else None

    def test_reads_the_summary(self):
        """The site's valid summary is saved."""
        self.assertEqual(self.run_script(200, SUMMARY), (0, SUMMARY))

    def test_rejects_http_redirect(self):
        """Redirects must use HTTPS even when the first test address is local HTTP."""
        code, saved = self.run_script(200, SUMMARY, moved=True)
        self.assertNotEqual(code, 0)
        self.assertIsNone(saved)

    def test_nothing_published_yet(self):
        """The first publish has nothing to compare with, and goes ahead."""
        self.assertEqual(self.run_script(404, "Not found", root_status=404), (0, None))

    def test_missing_summary_on_existing_site_stops_build(self):
        """A missing build.json cannot bypass chart-count checks when the site is online."""
        for root_status in (200, 500):
            with self.subTest(root_status=root_status):
                code, saved = self.run_script(404, "Not found", root_status=root_status)
                self.assertNotEqual(code, 0)
                self.assertIsNone(saved)

    def test_oversized_summary_stops_build(self):
        """A large response cannot fill the build runner's disk before JSON validation."""
        code, saved = self.run_script(200, "x" * 1048577)
        self.assertNotEqual(code, 0)
        self.assertIsNone(saved)

    def test_anything_else_stops_the_build(self):
        """A site that does not answer properly is never replaced without the comparison."""
        for status, body in ((500, ""), (503, SUMMARY), (403, ""), (200, ""), (200, "<!DOCTYPE html>"),
                             (200, "[]"), (200, "{}"), (200, '{"cycle": 2612, "centers": {}}')):
            with self.subTest(status=status, body=body):
                code, saved = self.run_script(status, body)
                self.assertNotEqual(code, 0)
                self.assertIsNone(saved)
        self.assertNotEqual(self.run_against("http://127.0.0.1:1")[0], 0)


if __name__ == "__main__":
    unittest.main()
