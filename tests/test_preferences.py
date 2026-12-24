"""The Preferences page and the scripts that use its settings."""

import re
import unittest

from artcc_charts import render

STATIC = render.HERE / "static"


class LookTest(unittest.TestCase):
    """The colors and text sizes are written in two files, which must agree."""

    def test_every_page_accepts_the_choices(self):
        """applyLook in head.html knows each color scheme and text size of the Preferences page."""
        head = (render.HERE / "templates" / "head.html").read_text()
        page = (render.HERE / "templates" / "preferences.html").read_text()
        sizes = re.findall(r'name="text" value="(\w+)"', page)
        schemes = re.findall(r'\("(\w+)", "', re.search(r"for value, .*? in \[(.*?)\] %}", page, re.DOTALL).group(1))
        for name, choices in (("colors", schemes), ("text", sizes)):
            accepted = re.search(rf"/\^\((.*?)\)\$/\.test\({name}\)", head).group(1).split("|")
            self.assertCountEqual(accepted, choices)


class ApproachKindsTest(unittest.TestCase):
    """The kinds of approach are written in three files, which must agree."""

    def test_page_lists_the_kinds_in_app_js(self):
        """The Preferences page has a checkbox for each switch that app.js can show, in the same order."""
        order = re.search(r"KIND_ORDER = \[(.*?)\]", (STATIC / "app.js").read_text()).group(1)
        page = (render.HERE / "templates" / "preferences.html").read_text()
        loop = re.search(r"for kind, words in \[(.*?)\] %}", page, re.DOTALL).group(1)
        self.assertEqual(re.findall(r'\("(\w+)",', loop), re.findall(r'"(\w+)"', order))

    def test_same_default_in_both_scripts(self):
        """Both scripts start with the same kinds switched on."""
        defaults = {re.search(r"DEFAULT_APPROACH_KINDS = \[.*?\]", (STATIC / name).read_text()).group()
                    for name in ("app.js", "preferences.js")}
        self.assertEqual(len(defaults), 1)


if __name__ == "__main__":
    unittest.main()
