"""Tests of the pages in a real browser, with made-up charts. They need Playwright, which the build does not.

Once:

    pip install -r tests/browser/requirements.txt
    playwright install chromium

Then:

    python -m tests.browser                                in Chromium
    python -m tests.browser firefox                        in Firefox (or webkit, the engine of Safari)
    python -m tests.browser chromium check_clicks pins     one file, and in it the tests with "pins" in their name
    python -m tests.browser chromium hostile               hostile text, before each release (see hostile.py)

"python -m unittest" does not run any of these, because their files do not start with "test". GitHub runs both on every
pull request, these in all three browsers, but not hostile.py. No test asks anything of another website: base.py answers in
place of the FAA, VATSIM, the maps and Wikimedia.
"""
