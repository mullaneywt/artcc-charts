"""The issue about changed FAA files, .github/report-formats.sh, with the stand-in for gh from test_report.py."""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from .test_report import BOT, FAKE_GH, issue

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "report-formats.sh"
TITLE = "A data source of the site may have changed"
# Also saves the text of the issue, which is the argument after --body.
SAVE_BODY = '\nwhile [ $# -gt 1 ]; do if [ "$1" = --body ] && [ ! -s "$BODY" ]; then printf %s "$2" > "$BODY"; fi; shift; done\n'


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq, which GitHub's runners have")
@unittest.skipIf(os.name == "nt", "GitHub runs this script on Linux only")
class ReportFormatsTest(unittest.TestCase):
    """Which issue commands each outcome of the check leads to."""

    def run_script(self, status, report, *issues) -> tuple[list[str], str]:
        """Run the script after a pretend check. Return the gh commands it made, and the first text it wrote."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            gh = folder / "gh"
            gh.write_text(FAKE_GH + SAVE_BODY)
            gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
            (folder / "issues").write_text(json.dumps(issues))
            for file in ("calls", "body"):
                (folder / file).write_text("")
            if report is not None:
                (folder / "report").write_text(report)
            env = {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
                   "CALLS": str(folder / "calls"), "ISSUES": str(folder / "issues"), "BODY": str(folder / "body"),
                   "GITHUB_REPOSITORY": "someone/charts", "STATUS": status, "REPORT": str(folder / "report"),
                   "RUN_URL": "https://example.com/run", "OWNER": "someone"}
            subprocess.run(["bash", str(SCRIPT)], env=env, check=True, capture_output=True)
            return (folder / "calls").read_text().splitlines(), (folder / "body").read_text()

    def test_a_change_opens_an_issue(self):
        """The first change opens an issue for the owner, with the list as a block of code."""
        calls, body = self.run_script("1", "first @someone\nsecond\n")
        self.assertEqual(calls, [f"issue create --title {TITLE}", "issue edit 7 --add-assignee"])
        self.assertIn("\n\n    first @someone\n    second\n\n", body)

    def test_the_same_list_adds_nothing(self):
        """The check runs every day, so an unchanged list must not lead to a message each time."""
        _, body = self.run_script("1", "first\nsecond\n")
        # GitHub may hand the text back with Windows line ends.
        for text in (body, body.replace("\n", "\r\n")):
            opened = {**issue(4, TITLE), "body": text}
            self.assertEqual(self.run_script("1", "first\nsecond\n", opened)[0], [])
            for other in ("first\n", "second\n", "first\nsecond\nthird\n"):
                self.assertEqual(self.run_script("1", other, opened)[0], ["issue edit 4 --body", "issue comment 4 --body"])

    def test_all_well_closes_the_issue(self):
        """A check that finds nothing closes the issue, if there is one."""
        self.assertEqual(self.run_script("0", "", {**issue(4, TITLE), "body": "x"})[0], ["issue close 4 --comment"])
        self.assertEqual(self.run_script("0", "")[0], [])

    def test_no_answer_changes_nothing(self):
        """When the FAA cannot be reached, an open issue stays open and no new one is made."""
        self.assertEqual(self.run_script("3", None, {**issue(4, TITLE), "body": "x"})[0], [])
        self.assertEqual(self.run_script("3", None)[0], [])

    def test_a_check_that_crashed_is_reported(self):
        """A crash, or a check that never ran, must not look like good news."""
        for status in ("1", "2", ""):
            calls, body = self.run_script(status, None)
            self.assertEqual(calls[0], f"issue create --title {TITLE}")
            self.assertIn("stopped with an error", body)

    def test_an_issue_from_someone_else_does_not_count(self):
        """Anyone can open an issue with the same title."""
        stranger = {**issue(4, TITLE, "stranger"), "body": "x"}
        self.assertNotEqual(stranger["user"]["login"], BOT)
        self.assertEqual(self.run_script("0", "", stranger)[0], [])
        self.assertEqual(self.run_script("1", "first\n", stranger)[0][0], f"issue create --title {TITLE}")


if __name__ == "__main__":
    unittest.main()
