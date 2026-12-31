"""The wait for a new cycle, .github/wait-for-cycle.sh, with stand-ins for sleep, gh and the time that is left."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".github" / "wait-for-cycle.sh"

PUBLISH = "gh workflow run publish.yml --repo someone/charts --ref main"
AGAIN = "gh workflow run new-cycle.yml --repo someone/charts --ref main"


@unittest.skipUnless(shutil.which("bash"), "needs bash, which GitHub's runners have")
@unittest.skipIf(os.name == "nt", "GitHub runs this script on Linux only")
class WaitTest(unittest.TestCase):
    """How long each run waits, and what it starts after that."""

    def run_script(self, left: int | None) -> list[str]:
        """Run the script with so many seconds left in the cycle, or the real number, and return the commands it ran."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for command in ("sleep", "gh"):  # they only write down what they were asked
                (folder / command).write_text(f'#!/usr/bin/env bash\necho "{command} $*" >> "$CALLS"\n')
            if left is not None:
                (folder / "python3").write_text(f"#!/usr/bin/env bash\necho {left}\n")
            for file in folder.iterdir():
                file.chmod(0o755)
            (folder / "calls").write_text("")
            env = {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
                   "CALLS": str(folder / "calls"), "GITHUB_REPOSITORY": "someone/charts"}
            subprocess.run(["bash", str(SCRIPT)], env=env, cwd=ROOT, check=True, capture_output=True)
            return (folder / "calls").read_text().splitlines()

    def test_waits_only_shortly_before_a_new_cycle(self):
        """More than 16 hours before, it does nothing. Close to it, it waits and publishes. In between, it goes on in a new run."""
        hour = 3600
        for left, expected in ((28 * 24 * hour, []), (16 * hour + 1, []),
                               (16 * hour, [f"sleep {5 * hour}", AGAIN]), (5 * hour + 1, [f"sleep {5 * hour}", AGAIN]),
                               (5 * hour, [f"sleep {5 * hour + 60}", PUBLISH]), (0, ["sleep 60", PUBLISH])):
            with self.subTest(left=left):
                self.assertEqual(self.run_script(left), expected)

    @unittest.skipUnless(shutil.which("python3"), "needs python3")
    def test_reads_the_time_left(self):
        """With the real clock and cycle.py, it works out how long the cycle still lasts."""
        self.assertIn(len(self.run_script(None)), (0, 2))

    def test_every_schedule_is_kept_on(self):
        """GitHub pauses schedules after 60 days without activity. Publishing a cycle switches every one of them on again."""
        folder = ROOT / ".github" / "workflows"
        scheduled = {file.name for file in folder.glob("*.yml") if re.search(r"^  schedule:", file.read_text(encoding="utf-8"), re.M)}
        kept = re.search(r"for workflow in (.+); do", (folder / "publish.yml").read_text(encoding="utf-8"))
        self.assertEqual(set(kept[1].split()), scheduled)


if __name__ == "__main__":
    unittest.main()
