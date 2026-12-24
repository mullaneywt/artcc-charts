"""The failure report, .github/report-update.sh, with a stand-in for GitHub's command line tool."""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "report-update.sh"

UPDATE, SCHEDULED = "The site update failed", "The scheduled chart check failed"
BOT = "github-actions[bot]"

# A pretend "gh". It writes down what it was asked, and searches the open issues with the script's own filter.
FAKE_GH = """#!/usr/bin/env bash
if [ "$1" = api ]; then
  while [ "$1" != --jq ]; do shift; done
  jq -r "$2" "$ISSUES"
  exit
fi
echo "$1 $2 $3 ${4:-}" | head -1 >> "$CALLS"
if [ "$2" = create ]; then echo "https://github.com/someone/charts/issues/7"; fi
"""


def issue(number, title, author=BOT) -> dict:
    """Return one open issue, with the parts of GitHub's answer that the script looks at."""
    return {"number": number, "title": title, "user": {"login": author}}


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq, which GitHub's runners have")
@unittest.skipIf(os.name == "nt", "GitHub runs this script on Linux only")
class ReportTest(unittest.TestCase):
    """Which issue commands each outcome of a publish run leads to."""

    def run_script(self, build, deploy, *issues, dev_failed="", nothing_new="", started_by="push") -> list[str]:
        """Run the script after a pretend publish run, and return the gh commands it made."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            gh = folder / "gh"
            gh.write_text(FAKE_GH)
            gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
            (folder / "issues").write_text(json.dumps(issues))
            (folder / "calls").write_text("")
            env = {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
                   "CALLS": str(folder / "calls"), "ISSUES": str(folder / "issues"),
                   "BUILD": build, "DEPLOY": deploy, "DEV_FAILED": dev_failed, "NOTHING_NEW": nothing_new,
                   "GITHUB_REPOSITORY": "someone/charts",
                   "STARTED_BY": started_by, "RUN_URL": "https://example.com/run", "OWNER": "someone"}
            subprocess.run(["bash", str(SCRIPT)], env=env, check=True, capture_output=True)
            return (folder / "calls").read_text().splitlines()

    def test_first_failure_opens_an_issue_for_the_owner(self):
        """A failed or timed-out build, or a failed publish, opens one issue and assigns it."""
        for started_by, title in (("push", UPDATE), ("workflow_dispatch", UPDATE), ("schedule", SCHEDULED)):
            for build, deploy in (("failure", "skipped"), ("cancelled", "skipped"), ("success", "failure")):
                with self.subTest(started_by=started_by, build=build, deploy=deploy):
                    self.assertEqual(self.run_script(build, deploy, started_by=started_by),
                                     [f"issue create --title {title}", "issue edit 7 --add-assignee"])

    def test_repeat_failure_comments_on_the_open_issue(self):
        """A second failure adds to the issue that is already open."""
        self.assertEqual(self.run_script("failure", "skipped", issue(3, "Other"), issue(4, UPDATE), issue(2, UPDATE)),
                         ["issue comment 4 --body"])

    def test_repeat_scheduled_failure_adds_nothing(self):
        """The check runs every hour, so an open issue about it must not get a comment, and a notification, each time."""
        self.assertEqual(self.run_script("failure", "skipped", issue(5, SCHEDULED), started_by="schedule"), [])
        self.assertEqual(self.run_script("failure", "skipped", issue(4, UPDATE), started_by="schedule")[0],
                         f"issue create --title {SCHEDULED}")

    def test_an_issue_from_someone_else_does_not_count(self):
        """Anyone can open an issue with the same title. The report must not end up there, or close it."""
        stranger = issue(4, UPDATE, "stranger")
        self.assertEqual(self.run_script("failure", "skipped", stranger)[0], f"issue create --title {UPDATE}")
        self.assertEqual(self.run_script("success", "success", stranger), [])

    def test_success_closes_the_open_issues(self):
        """Publishing again closes both reports."""
        self.assertEqual(self.run_script("success", "success", issue(4, UPDATE), issue(5, SCHEDULED)),
                         ["issue close 5 --comment", "issue close 4 --comment"])

    def test_nothing_to_report(self):
        """A good run with no open issue does nothing, and so does a run that had no new cycle to build."""
        self.assertEqual(self.run_script("success", "success"), [])
        self.assertEqual(self.run_script("success", "skipped", nothing_new="true"), [])

    def test_quiet_scheduled_run_closes_only_its_own_report(self):
        """With nothing new to publish, the scheduled check is fine again, but a failed change is still not online."""
        self.assertEqual(self.run_script("success", "skipped", issue(4, UPDATE), issue(5, SCHEDULED),
                                         nothing_new="true", started_by="schedule"),
                         ["issue close 5 --comment"])

    def test_a_build_that_is_not_published_is_reported(self):
        """A finished build whose publish was skipped is a failure, not a quiet run."""
        self.assertEqual(self.run_script("success", "skipped")[0], f"issue create --title {UPDATE}")

    def test_missing_dev_copy_is_reported(self):
        """The live site was published without the dev copy, which is reported and not closed."""
        self.assertEqual(self.run_script("success", "success", dev_failed="true", started_by="schedule")[0],
                         f"issue create --title {UPDATE}")
        self.assertEqual(self.run_script("success", "success", issue(4, UPDATE), issue(5, SCHEDULED), dev_failed="true"),
                         ["issue close 5 --comment", "issue comment 4 --body"])


if __name__ == "__main__":
    unittest.main()
