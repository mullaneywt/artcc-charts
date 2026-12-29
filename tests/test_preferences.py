"""The Preferences page and the scripts that use its settings."""

import re
import unittest

from artcc_charts import render
from artcc_charts.config import MOVER_URL, SITE_URL

STATIC = render.HERE / "static"


class LookTest(unittest.TestCase):
    """The colors and text sizes are written in two files, which must agree."""

    def test_every_page_accepts_the_choices(self):
        """applyLook in head.html knows each color scheme and text size of the Preferences page."""
        head = (render.HERE / "templates" / "head.html").read_text(encoding="utf-8")
        page = (render.HERE / "templates" / "preferences.html").read_text(encoding="utf-8")
        sizes = re.findall(r'name="text" value="(\w+)"', page)
        schemes = re.findall(r'\("(\w+)", "', re.search(r"for value, .*? in \[(.*?)\] %}", page, re.DOTALL).group(1))
        for name, choices in (("colors", schemes), ("text", sizes)):
            accepted = re.search(rf"/\^\((.*?)\)\$/\.test\({name}\)", head).group(1).split("|")
            self.assertCountEqual(accepted, choices)


class ApproachKindsTest(unittest.TestCase):
    """The kinds of approach are written in three files, which must agree."""

    def test_page_lists_the_kinds_in_app_js(self):
        """The Preferences page has a checkbox for each switch that app.js can show, in the same order."""
        order = re.search(r"KIND_ORDER = \[(.*?)\]", (STATIC / "app.js").read_text(encoding="utf-8")).group(1)
        page = (render.HERE / "templates" / "preferences.html").read_text(encoding="utf-8")
        loop = re.search(r"for kind, words in \[(.*?)\] %}", page, re.DOTALL).group(1)
        self.assertEqual(re.findall(r'\("(\w+)",', loop), re.findall(r'"(\w+)"', order))

    def test_same_default_in_both_scripts(self):
        """Both scripts start with the same kinds switched on."""
        defaults = {re.search(r"DEFAULT_APPROACH_KINDS = \[.*?\]", (STATIC / name).read_text(encoding="utf-8")).group()
                    for name in ("app.js", "preferences.js")}
        self.assertEqual(len(defaults), 1)


class ClearButtonsTest(unittest.TestCase):
    """The clear buttons name the same stored data as app.js."""

    def test_app_js_uses_every_name_that_is_cleared(self):
        """A stored name that changes in app.js must change on the Preferences page too."""
        script = (STATIC / "preferences.js").read_text(encoding="utf-8")
        clears = script[script.index("const CLEARS"):script.index("let clearing")]
        names = re.findall(r"`\$\{STORAGE_PREFIX\}([\w.-]+)`", clears)
        self.assertEqual(names, ["recent", "echo.", "opened-airports.", "pages", "pins", "echo-pins."])
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        for name in names:
            end = "${CENTER}`" if name.endswith(".") else "`"
            self.assertIn("`${STORAGE_PREFIX}" + name + end, app)

    def test_page_has_every_button(self):
        """Each entry in CLEARS has its button, in the order recents, pins, all."""
        page = (render.HERE / "templates" / "preferences.html").read_text(encoding="utf-8")
        script = (STATIC / "preferences.js").read_text(encoding="utf-8")
        buttons = re.findall(r'id="(clear-(?:recents|pins|all))"', page)
        self.assertEqual(buttons, ["clear-recents", "clear-pins", "clear-all"])
        self.assertEqual(re.findall(r'^    "(clear-\w+)": \{', script, re.MULTILINE), buttons)


class MoveTest(unittest.TestCase):
    """The page at the old address and the site must agree about how saved data moves."""

    def test_both_sides_agree(self):
        """The old page sends data only to the site's own address, and pages ask for it only there."""
        old = (render.HERE.parent / "old-address" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f'NEW_SITE = "{SITE_URL}"', old)
        self.assertIn(f"stays at the site's old address, {MOVER_URL}.", old)
        self.assertIn('"preferences.html#moved=" + asked[4] + "."', old)
        self.assertIn(r"/^#moved=([0-9a-f]{32})\.", (STATIC / "preferences.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
