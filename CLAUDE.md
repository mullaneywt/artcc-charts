# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

ARTCC Charts is a static site of FAA terminal charts for all 21 ARTCCs, used by VATSIM controllers
during a session. A Python script turns FAA data into HTML and JavaScript files. There is no server,
database, bundler or linter. The only dependencies are Jinja and MarkupSafe, and CI uses Python 3.13.

[MAINTAINING.md](MAINTAINING.md) has the table of common changes and the file to edit for each, the
saved browser data, the release steps, the build error messages and a glossary. Read it before
changing anything. [BUILDING.md](BUILDING.md) covers the build options and offline copies.

## Commands

    pip install -r requirements.txt
    python -m unittest                                    # all tests, no network needed
    python -m unittest tests.test_build                   # one file
    python -m unittest tests.test_build.CycleTest.test_known_cycles
    python -m artcc_charts.check_formats                  # do the site's sources still look as expected? Needs network
    python -m artcc_charts --centers ZDV --force          # quick build of one center, into site/
    python -m artcc_charts --force                        # all centers, plus the ZDV site in site/zdv/

- Without `--force`, a build does nothing if `site/` already has the current cycle, even when the code changed.
- With one center you get the single-center version (no center menu). Check changes to the menu, the
  first page or search in a full build too.
- A build downloads about 16 MB from the FAA once per cycle, then reuses `cache/`. Keep requests to
  the FAA to a minimum.
- The tests hardly touch the browser code (only `backup.js`, with Node, in `tests/backup_checks.js`). After changing JavaScript, HTML or CSS, open `site/index.html`
  in a browser, use the affected feature, and look for errors in the console.

## Branches

- Branch from `dev` and open pull requests against `dev`. Do not commit directly to `dev` without the
  owner's approval, and never commit or merge to `main`.
- `main` is the live site, and a push to it publishes. `dev` reaches it through a release pull request,
  which the owner approves and which must be a merge commit, not a squash.
- `publish.yml` on `main` publishes everything, including the dev copy (`dev.yml` only starts it). A
  change to `publish.yml` or the scripts in `.github/` on `dev` has no effect until it is released.
- In `publish.yml`, the dev branch builds in its own job so that unreleased code cannot touch the live
  site. Keep it that way.

## Architecture

`__main__.py` runs `fetch.py` → `parse.py` → `checks.py` → `render.py`. The new site is written to
`site.new/` and swapped in only when complete, so a failed download or check leaves the old site up.
`build.json` is written last and marks a folder as a finished site. The next build compares itself with
it, and the publish workflow reads it from the live site.

`boundaries.py` adds the area of each center, for the inbound aircraft in the airport row. A build works without it.
`directions.py` adds which side of the airport each arrival and departure serves (NE). A build works without it.

`aircraft-photos.csv` names photos on Wikimedia Commons. `aircraft.js` asks for one, with its credit, when an aircraft is opened.
`aircraft.csv` and `WAKE_TABLES` in `static/wake.js` hold FAA data that does not follow the cycle. They are
updated by hand (see MAINTAINING.md). `tools.js` loads the tools' files only when a tool is opened.

`offline.py` runs only with `--offline`. The live site never uses it.

In the browser, a center page such as `ZDV.html` loads, in order, the script inside `head.html`,
`data/site.js` (`window.SITE`), `data/ZDV.js` (`window.CHARTS.ZDV`), `shared.js`, `clock.js`, `tools.js` and `app.js`. These are
plain scripts that share globals, not modules. Data comes as script files, and `fetch()` is not used,
because the site must also work opened from a folder.
`map.html` is a page of its own, the VOR and fix map, with `data/map.js`, `leaflet.js` (an unchanged copy of Leaflet, never edit it) and `map.js`.
Only this page may load maps from other websites (`MAP_LAYERS` in `config.py`).
The exceptions are `clock.js`, which asks our own server for the time and falls back to the computer's clock,
and VATSIM's data in `app.js`: the METARs (the wind beside an airport, and the runways that `Set up session` picks),
which are left out when it does not answer, and the aircraft online (the inbound aircraft in the airport row), which must not be
asked for unless the preference is on and the session includes the center.
`map.js` asks for the date of the FAA's maps in the same way,
and `aircraft.js` asks Wikimedia Commons for a photo.

`app.js` keeps its state in localStorage and a few variables. A click changes the state, then a `draw...`
function rebuilds that part of the page from scratch.

The same code makes four published sites (full, ZDV only, and a dev copy of each) on one web address.
`STORAGE_PREFIX` in `head.html` keeps their saved data apart, so build every storage key from it.

## Things that break easily

- **Saved browser data.** Pins, recent charts and preferences must survive every change. Do not rename
  keys or change their formats without still reading the old ones. The codes in `CHART_TYPES`, `CENTERS`
  and `APPROACH_KINDS` are saved too. List new keys in MAINTAINING.md, and give each a rule in
  `static/backup.js`, which checks pasted backups. Its text is untrusted: save or show nothing that a rule did not check.
- **Files of two versions.** Browsers keep files for ten minutes, so pages ask for every script, style
  and data file by the build's version (`app.js?v=...`) and check it against `data/site.js`
  (`checkVersion` in `head.html`). Give a new file in a template the same `?v={{ version }}`.
- **Data files are read by position**, such as `[type, name, pdf]`, or `[type, name, pdf, "NE"]` for an arrival or departure with a direction. Change `render.py` and the JavaScript together.
- **Approach kinds** are repeated in `app.js`, `preferences.js` and `preferences.html`, and must agree.
- **Content-Security-Policy.** `_add_policy` in `render.py` allows only our own files, FAA charts, the weather page, VATSIM's METARs and data feed, on `map.html` the maps, on pages with the tools the photos of Wikimedia Commons, and
  scripts inside the templates, by hash. It finds only plain `<script>` tags without attributes. Inline
  handlers such as `onclick="..."` are blocked, and a new outside source must be added there.
- **Script files load early.** Chrome stops looking ahead in a page at the policy tag, so `_add_preloads` in
  `render.py` writes a preload line for every `<script src="..."></script>` right after it. It finds only tags
  written exactly like that. Without the lines the scripts load one after another, about three times slower.
- **The FAA changes its formats.** `check_formats.py` lists what we rely on in its files, and runs daily on
  GitHub. When the site starts to use another file, column or pattern in a chart name, add it there. Its
  name patterns are copies of those in `app.js`, and a test compares them. `check_others.py` does the same
  for every other source (VATSIM, the weather page, the maps, Wikimedia Commons, the FAA's orders). Add a new one to `SOURCES`.
- **FAA text is untrusted.** `parse.py` cleans it, Jinja escapes it, and the JavaScript adds it with
  `make()` or `textContent`, never `innerHTML`.
- **Failed checks.** Find out what changed in the FAA's data before loosening a limit in `config.py`.

## Conventions

- The owner wants people to be able to maintain this code by hand. Every Python module, class, method and
  function needs at least a one-line docstring, tests included. Comment the other languages as generously,
  and use `{# #}` in templates so that comments do not reach visitors.
- Keep comments, MAINTAINING.md and BUILDING.md in step with the code. README.md is only for the site's visitors.
- Use ZDV as the example and default ARTCC in documentation and options, unless told otherwise.
