"""Backups of saved browser data: static/backup.js, which checks what a visitor pastes."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from artcc_charts import render
from artcc_charts.config import MAP_LAYERS

STATIC = render.HERE / "static"
BACKUP = (STATIC / "backup.js").read_text(encoding="utf-8")


class BackupTest(unittest.TestCase):
    """What a backup holds, and what is refused."""

    @unittest.skipUnless(shutil.which("node"), "needs Node.js, which GitHub has")
    def test_checks_in_node(self):
        """The checks in backup_checks.js pass: a backup comes back as it was, and wrong ones are refused."""
        run = subprocess.run(["node", str(Path(__file__).with_name("backup_checks.js"))],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_every_saved_name_is_considered(self):
        """Each name that the site saves has a rule in backup.js, is a radio button, or is left out on purpose."""
        rules = set(re.findall(r'^    "?([a-z-]+\.?)"?: \{ ', BACKUP[BACKUP.index("const RULES"):], re.MULTILINE))
        script = (STATIC / "preferences.js").read_text(encoding="utf-8")
        settings = set(re.findall(r"\{ key: `\$\{STORAGE_PREFIX\}([\w-]+)`", script))
        # "moved" and "moving" are about the move from the old address (see head.html). The last two: the first name of the code switch (see head.html), and one that lasts only until the tab closes.
        # "map" saves nothing: it names the channel between an airport's page and the map (see "Enroute map" in app.js).
        left_out = {"expired-closed", "inbound-airports.", "opened-airports.", "moved", "moving", "codes", "reloaded", "map"}
        used = set()
        for file in [*STATIC.glob("*.js"), *(render.HERE / "templates").glob("*.html")]:
            text = file.read_text(encoding="utf-8")
            used |= set(re.findall(r'(?:STORAGE_PREFIX|\bPREFIX)(?:\}| \+ ")([a-z-]+\.?)', text))
        self.assertIn("pins", used)
        self.assertEqual(used - rules - settings - left_out, set())
        self.assertEqual((rules | settings) - used, set())

    def test_same_lists_and_limits_elsewhere(self):
        """The maps and the 12 hours in backup.js are the same as in config.py and app.js."""
        maps = re.search(r'"map-layer": \{ check: oneOf\(\[(.*?)\]\)', BACKUP).group(1)
        self.assertEqual(re.findall(r'"(\w+)"', maps), [layer[0] for layer in MAP_LAYERS])
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        for ours, theirs in (("SHORT_MS", "SHORT_PIN_MS"), ("SHORT_MS", "RUNWAYS_OFF_MS"), ("MAX_ENTRIES", "MAX_STORED_ENTRIES")):
            value = [re.search(rf"const {name} = (.*?);", text).group(1) for name, text in ((ours, BACKUP), (theirs, app))]
            self.assertEqual(value[0], value[1], theirs)


if __name__ == "__main__":
    unittest.main()
