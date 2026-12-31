# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

ARTCC Charts is a static site of FAA terminal charts for all 21 ARTCCs, used by VATSIM controllers
during a session. A Python script turns FAA data into HTML and JavaScript files. There is no server,
database, bundler or linter. The only dependencies are Jinja and MarkupSafe, and CI uses Python 3.13.

[MAINTAINING.md](MAINTAINING.md) has the table of common changes and the file to edit for each, the
saved browser data, the release steps, the build error messages and a glossary. Read it before
changing anything. [BUILDING.md](BUILDING.md) covers the build options and offline copies, and
[WARNINGS.md](WARNINGS.md) explains every warning to visitors, with pictures from `docs/warnings/`.

## Commands

    pip install -r requirements.txt
    python -m unittest                                    # all tests, no network needed
    python -m unittest tests.test_build                   # one file
    python -m unittest tests.test_build.CycleTest.test_known_cycles
    python -m tests.browser                               # click through the pages. Needs tests/browser/requirements.txt
    python -m tests.browser chromium hostile              # hostile text, before each release
    python -m artcc_charts.check_formats                  # do the site's sources still look as expected? Needs network
    python -m artcc_charts --centers ZDV --force          # quick build of one center, into site/
    python -m artcc_charts --force                        # all centers, plus the ZDV site in site/zdv/

- Without `--force`, a build does nothing if `site/` already has the current cycle, even when the code changed.
- With one center you get the single-center version (no center menu). Check changes to the menu, the
  first page or search in a full build too.
- A build downloads about 16 MB from the FAA once per cycle, then reuses `cache/`. Keep requests to
  the FAA to a minimum.
- `python -m unittest` hardly touches the browser code. Only `backup.js` has tests there, in `tests/backup_checks.js`,
  which need Node and are skipped without it. `tests/browser/` tests the pages in a real browser, with made-up charts. Add
  a step there for a new feature. After changing JavaScript, HTML or CSS, still open `site/index.html`
  in a browser, use the affected feature, and look for errors in the console.
- Pull requests run the tests on Linux and Windows, the browser tests in three browsers (not the hostile text),
  a CodeQL scan, and checks of `.github/` when it changes.

## Branches

- Branch from `dev` and open pull requests against `dev`. Do not commit directly to `dev` without the
  owner's approval, and never commit or merge to `main`.
- `main` is the live site, and a push to it publishes. `dev` reaches it through a release pull request,
  which only the owner merges, with a merge commit and not a squash. MAINTAINING.md has the steps.
- `publish.yml` on `main` publishes everything, including the dev copy (`dev.yml` and `new-cycle.yml` only start it). A
  change to the workflows or scripts in `.github/` on `dev` has no effect on publishing or on scheduled runs
  until it is released. A push that changes only `.md` files publishes nothing.
- In `publish.yml`, the dev branch builds in its own job so that unreleased code cannot touch the live
  site. Keep it that way.

## Architecture

### The build

`__main__.py` runs `fetch.py` → `parse.py` → `checks.py` → `render.py`. The new site is written to
`site.new/` and swapped in only when complete, so a failed download or check leaves the old site up.
`build.json` is written last and marks a folder as a finished site. The next build compares itself with
it, and the publish workflow reads it from the live site.

- The chart index, airports and airspace are required. The rest is optional: approach controls, runway directions,
  the area of each center (`boundaries.py`), the side each arrival and departure serves (`directions.py`), and
  navaids and fixes. Without one of these, the build prints a `Note:` and the site goes up without that
  feature. Treat new FAA data the same way, unless the site is useless without it.
- `overrides.csv` moves an airport to another center, and `approach-overrides.csv` to another approach control.
- `aircraft.csv`, `aircraft-photos.csv` and `WAKE_TABLES` in `static/wake.js` do not follow the FAA cycle. They
  are updated by hand (see MAINTAINING.md). `update_aircraft.py` makes the first one, and is not part of a build.
- `offline.py` runs only with `--offline`. The live site never uses it.

### In the browser

The scripts are plain files that share globals, not modules. Each page loads the script inside `head.html`,
then `data/site.js` (`window.SITE`), then:

| Page | Its scripts, in order |
| --- | --- |
| A center, such as `ZDV.html` | `data/ZDV.js` (`window.CHARTS.ZDV` and more), `shared.js`, `clock.js`, `tools.js`, `app.js` |
| `index.html` | `shared.js`, `tools.js`, `index.js`, `clock.js` |
| `preferences.html` | `backup.js`, `preferences.js`, `clock.js`. It has its own storage code, not that of `shared.js` |
| `map.html`, the VOR and fix map | `data/map.js`, `leaflet.js`, `shared.js`, `clock.js`, `map.js`, which loads `data/fixes.js` once the map shows |
| `about.html` | `clock.js` |

`tools.js` is the wrench menu, and loads `aircraft.js`, `wake.js` and their data only when a tool is opened.
`leaflet.js` and `leaflet.css` are unchanged copies of Leaflet. Never edit them.

Our own data comes as script files, not with `fetch()`, because the site must also work opened from a folder.
`fetch()` is only for what is not in our files, and the page must still work when there is no answer:

- `clock.js` asks our own server for the time, and falls back to the computer's clock.
- `app.js` asks VATSIM for METARs, for the wind beside an airport and the runways that **Set up session** picks.
- `app.js` asks VATSIM for the aircraft online, for the inbound and departing aircraft in the airport row and the procedures they filed, highlighted in the chart list. Never do this unless
  the preference is not off and the session includes the center or an approach control, and not more often than now.
- `map.js` asks for the date of the FAA's maps, and `aircraft.js` asks Wikimedia Commons for a photo and its credit.

`app.js` keeps its state in localStorage and a few variables. A click changes the state, then a `draw...`
function rebuilds that part of the page from scratch.

The same code makes four published sites (full, ZDV only, and a dev copy of each) on one web address.
`STORAGE_PREFIX` in `head.html` keeps their saved data apart, so build every storage key from it.

The site moved from `mullaneywt.github.io/artcc-charts/` to `artcc-charts.com`. Code to bring saved data over, by way of
`old-address/index.html`, is there but switched off (`MOVER_URL` in `config.py`). See "The move to artcc-charts.com" in MAINTAINING.md.

## Things that break easily

- **Saved browser data.** Pins, recent charts and preferences must survive every change. Do not rename
  keys or change their formats without still reading the old ones. The codes in `CHART_TYPES`, `CENTERS`,
  `APPROACH_KINDS` and `MAP_LAYERS` are saved too. List new keys in MAINTAINING.md.
- **Backups.** Every saved key also needs a rule in `RULES` in `static/backup.js`, except settings with radio
  buttons, which `preferences.js` passes in. A pasted backup is untrusted: save or show nothing that a rule did not check.
- **Files of two versions.** Browsers keep files for ten minutes, so pages ask for every script, style
  and data file by the build's version (`app.js?v=...`) and check it against `data/site.js`
  (`checkVersion` in `head.html`). Give a new file in a template the same `?v={{ version }}`. `loadScript` adds it by itself.
  GitHub may still send the page of the version before for some minutes after a release, even after that check reloads it. So a
  script must still show the charts if an element that is new in a template is missing.
- **Data files are read by position**, such as `[type, name, pdf]`, with a fourth part like `"NE"` for an arrival
  or departure with a direction, and a fifth like `"DEN3"` for a short code that its name does not give away. Change `render.py` and the JavaScript together.
- **Repeated values.** Approach kinds are in `app.js`, `preferences.js` and `preferences.html`, and the 12 hours of
  pins, runways and sessions in `app.js`, `backup.js` and many texts. They must agree. Tests catch only some of it.
- **Content-Security-Policy.** `_add_policy` in `render.py` lists every website a page may use, so a new outside
  source must be added there. Only `map.html` may load the maps, and only pages with the tools the aircraft photos.
  Scripts inside templates are allowed by hash, which finds only plain `<script>` tags without attributes. Inline
  handlers such as `onclick="..."` are blocked.
- **Script files load early.** Chrome stops looking ahead in a page at the policy tag, so `_add_preloads` in
  `render.py` writes a preload line for every `<script src="..."></script>` right after it. It finds only tags
  written exactly like that. Without the lines the scripts load one after another, about three times slower.
- **Sources change.** `check_formats.py` lists what we rely on in the FAA's files, and `check_others.py` does the
  same for every other source. Both run daily on GitHub. When the site starts to use another file, column or
  pattern in a chart name, add it to the first, and a new website or publication to `SOURCES` in the second. The name
  patterns are copies of those in `app.js`, and a test compares them.
- **Credits and privacy.** A new source also goes in the lists in MAINTAINING.md, README.md and `about.html`, and in
  the Privacy paragraph there if browsers contact it. The credits on maps and photos must stay visible.
- **FAA text is untrusted.** `parse.py` cleans it, Jinja escapes it, and the JavaScript adds it with
  `make()` or `textContent`. `innerHTML` is only for our own fixed icons.
- **The flyer.** Any change to `flyer.webp` or `flyer-2.webp` shows the flyer again to everyone who hid it.
- **Failed checks.** Find out what changed in the FAA's data before loosening a limit in `config.py`.

## Conventions

- The owner wants people to be able to maintain this code by hand. Every Python module, class, method and
  function needs at least a one-line docstring, tests included. Comment the other languages as generously,
  and use `{# #}` in templates so that comments do not reach visitors.
- Keep comments, MAINTAINING.md, BUILDING.md and this file in step with the code, and WARNINGS.md with any change to
  a warning. README.md and WARNINGS.md are for the site's visitors, so keep maintainer details out of them.
- The site must keep running without anyone's help. Work that comes with each FAA cycle belongs in the build.
- Use ZDV as the example and default ARTCC in documentation and options, unless told otherwise.
