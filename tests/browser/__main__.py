"""Runs the browser tests: python -m tests.browser [browser] [file] [part of the name of a test].

The browser is chromium, firefox or webkit. Without a file, it runs every one whose name starts with "check".
"""

import sys
import unittest
from pathlib import Path

from tests.browser import base


def main() -> int:
    """Run the tests that were asked for, and return 1 if any failed."""
    base.BROWSER, wanted, part = [*sys.argv[1:4], *("chromium", "check_*", "")[len(sys.argv) - 1:]]
    if base.BROWSER not in ("chromium", "firefox", "webkit"):
        print(__doc__)
        return 2
    here = Path(__file__).parent
    unittest.defaultTestLoader.testNamePatterns = [f"*{part}*"]
    found = unittest.defaultTestLoader.discover(str(here), pattern=f"{wanted}.py", top_level_dir=str(here.parents[1]))
    if not found.countTestCases():
        print(f"There is no such test in {wanted}.py")
        return 2
    try:
        result = unittest.TextTestRunner(verbosity=2).run(found)
    finally:
        base.stop()
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
