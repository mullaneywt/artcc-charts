# Maintaining the site by hand

This is for anyone who changes the code directly. It says where things are, how to try a
change, what to be careful with, and how changes are released. [BUILDING.md](BUILDING.md) covers
building and publishing, and the [README](README.md) is for the site's visitors. Examples use ZDV.

## How it fits together

There is no server and no database. A Python script turns FAA files into a folder of web pages, and
the pages do the rest in the visitor's browser.

```
FAA files  ->  fetch.py  ->  parse.py  ->  checks.py  ->  render.py  ->  site/
               download      sort by       stop if it     fill in the    ZDV.html
               to cache/     center        looks wrong    templates      data/ZDV.js ...
```

| Folder or file | Holds | Language |
| --- | --- | --- |
| `artcc_charts/config.py` | Settings: centers, chart types, limits | Python |
| `artcc_charts/boundaries.py` | The area of each center and the places of its airports, for the inbound and departing aircraft in the airport row | Python |
| `artcc_charts/directions.py` | Which side of an airport each arrival comes from and each departure goes to. Its first lines explain how | Python |
| `artcc_charts/*.py` | The build. `__main__.py` runs the steps in order | Python |
| `artcc_charts/templates/` | The fixed parts of each page | HTML with Jinja |
| `artcc_charts/static/style.css` | All colors, sizes and layout | CSS |
| `artcc_charts/static/app.js` | Everything that happens on a center's page | JavaScript |
| `artcc_charts/static/shared.js` | Search, storage and airport codes | JavaScript |
| `artcc_charts/static/index.js`, `preferences.js` | The first page and the Preferences page | JavaScript |
| `artcc_charts/static/backup.js` | Backups on the Preferences page: what they hold, and the checks of a pasted one | JavaScript |
| `artcc_charts/static/map.js` | The VOR and fix map, `map.html` | JavaScript |
| `artcc_charts/static/leaflet.js`, `leaflet.css` | [Leaflet](https://leafletjs.com/) 1.9.4, which draws the map. Not our code: see "Leaflet" below | JavaScript, CSS |
| `artcc_charts/static/clock.js` | The Zulu clock, and the time for the warning about expired charts and the age of weather reports. It takes the time from our web server's answers, not from the visitor's computer | JavaScript |
| `artcc_charts/static/tools.js` | The wrench, its menu and the window of the tools. `aircraft.js` and `wake.js` are the tools, loaded when first opened | JavaScript |
| `aircraft.csv` | Every aircraft type, for the tools. `artcc_charts/aircraft.py` reads it, and `update_aircraft.py` makes it from the FAA's files | CSV |
| `aircraft-photos.csv` | The name of a photo on Wikimedia Commons for each common aircraft type | CSV |
| `artcc_charts/check_formats.py`, `check_others.py` | What the FAA's files and the other sources must look like, checked every day. See "If a data source changes" | Python |
| `tests/` | Tests of the Python code, and in `test_limits.py` of how much a page may weigh | Python |
| `tests/browser/` | Tests of the pages in real browsers: clicks, speed limits, and hostile text | Python |
| `LICENSE` | The MIT License for our own code. "License" in README.md lists what it does not cover: add to it when you add someone else's code or pictures, and keep their license with them | Text |
| `.github/` | Publishing, testing, security scans and failure reports on GitHub | YAML and shell |

The larger files start with a list of their contents.

## Where the data comes from

The build gets these once per cycle, and they become part of the site:

| Data | From | Code |
| --- | --- | --- |
| Chart index: airports, their names, cities and codes, and the name and PDF of each chart | `aeronav.faa.gov`, the FAA's d-TPP metafile | `METAFILE_URL` in `config.py`, `read_index` in `parse.py` |
| Each airport's ARTCC, and which airports have a tower | `nfdc.faa.gov`, the FAA's NASR files (`APT`) | `NASR_URL` in `config.py`, `read_airports` in `parse.py` |
| The true direction of each runway, to match with the wind, and where it starts, to list parallel ones in order | The same file (`APT`) | `read_runway_headings` in `parse.py` |
| Airspace classes | The same (`CLS_ARSP`) | `read_airspace_classes` in `parse.py` |
| Approach controls | The same (`ATC`) | `read_approach_controls` in `parse.py` |
| The boundaries of the centers | The same (`ARB`), and `APT` for where the airports are | `boundaries.py` |
| The routes of arrivals and departures, and where their points are, for the directions on their buttons | The same (`STAR`, `DP`, `FIX` and `NAV`), and `APT` for where the airports are | `directions.py` |
| VORs and other navaids, and fixes, for the map | The same (`NAV` and `FIX`) | `read_navaids` and `read_fixes` in `parse.py` |
| Where the airports are, for the map's search and the map icon beside their names | The same (`APT`). They come with the boundaries, so without those the map finds no airports and there is no icon | `add_boundaries` in `boundaries.py`, `airport_places` in `render.py` |
| Changes to the FAA's data | Our own `overrides.csv`, `approach-overrides.csv` and `CENTER_FOR_OTHER_FAA_CODE` in `config.py` | `read_overrides` and `read_approach_overrides` in `parse.py` |

These do not change with the cycle, and are updated by hand. See "Update the aircraft and the wake minimums":

| Data | From | Code |
| --- | --- | --- |
| Aircraft types | `aircraft.csv`, made from FAA Order JO 7360.1K and the Aircraft Characteristics Database of October 2024 | `aircraft.py`, `update_aircraft.py` |
| Wake minimums (CWT) | FAA Order JO 7110.65CC, December 24, 2026 | `WAKE_TABLES` in `static/wake.js` |

The visitor's browser gets these itself, while the site is in use:

| Data | From | Code |
| --- | --- | --- |
| Chart PDFs | `aeronav.faa.gov`. An offline copy has its own | `CHART_BASE` in `config.py`, "Chart viewer" in `static/app.js` |
| Wind and altimeter beside the airport name, and the wind in **Set up session** | `metar.vatsim.net`, VATSIM's METAR service | `askReports` in `static/app.js` |
| Aircraft online, for the inbound and departing aircraft in the airport row and the procedures they filed. Only while that is not off (in Preferences or **Set up session**) and the session includes the center or an approach control | `data.vatsim.net`, VATSIM's data feed. It renews every 15 seconds, and we ask every 2½ minutes, up to 30 seconds late so that not every browser asks at once, when a page opens and when the visitor clicks the time, but at most every 15 seconds | "Inbound and departing aircraft" in `static/app.js` |
| METAR and TAF window | `aviationweather.gov`, whose own page is shown in a frame | "Weather" in `static/app.js` |
| Pictures of the map: World | `tile.openstreetmap.org`, [OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/). It must see the name of our site, and its credit must stay visible | `MAP_LAYERS` in `config.py`, `static/map.js` |
| Pictures of the map: Satellite | `basemap.nationalmap.gov`, the US Geological Survey. The United States only when zoomed in | The same |
| Pictures of the map: VFR sectional, IFR low, IFR high, and the date of these charts | `tiles.arcgis.com`, where the FAA publishes them. The FAA replaces them every 56 days, so the site has nothing to update | The same, and `showEdition` in `static/map.js` |
| Photos of aircraft, with the photographer and license | `commons.wikimedia.org`, and `upload.wikimedia.org` or `thumb.wikimedia.org` for the picture itself. Only for the aircraft that is open. The credit must stay visible | `fetchPhoto` in `static/aircraft.js`, `aircraft-photos.csv` |
| Time for the Zulu clock | Our own web server, from the `Date` header of its answers | `static/clock.js` |

Runways, kinds of approach and page numbers have no source of their own: `static/app.js` reads them from
the names of the charts.

When a source is added or changed, update this list, the shorter ones in `README.md` and
`templates/about.html`, and the Privacy paragraph on the About page if browsers contact it.
That paragraph is also in offline copies, with another start.

## Try a change

1. Start from `dev`: `git checkout dev && git pull && git checkout -b my-change`
2. Edit the files.
3. Run `python -m unittest`. The tests use made-up data and need no network. GitHub also runs
   them on every pull request.
4. Build one center: `python -m artcc_charts --centers ZDV --force`. The first build of a
   cycle downloads about 16 MB from the FAA.
5. Open `site/index.html` in a browser. Build and reload after each edit. With one center you see
   the ZDV version of the site. Leave out `--centers ZDV` to see the full one.
6. Commit, and open a pull request against `dev`.

`python -m unittest` covers little of the browser code. Only `backup.js` has tests there, in `tests/backup_checks.js`,
which need [Node.js](https://nodejs.org/) and are skipped without it. The browser tests click through a small site with
made-up charts, and fail if a page or a click takes far too long. GitHub runs them on every pull request, in Chromium,
Firefox and WebKit (the engine of Safari). To run them yourself:

    pip install -r tests/browser/requirements.txt
    playwright install chromium
    python -m tests.browser

`python -m tests.browser chromium hostile` puts hostile text into links, searches, saved data, backups, the FAA's names
and what VATSIM and Wikimedia answer. GitHub does not run it. Run it before each release, in all three browsers.

If a page grows past its limit in `tests/test_limits.py`, look at what was added, and raise the limit if it is worth it.

After changing JavaScript, HTML or CSS, still click through a page yourself: open an airport and a chart, pin it,
search, and reload. Press F12 and look at the Console tab, where a JavaScript error shows its file and line.

## Branches and sites

| Site | Address | Updated when |
| --- | --- | --- |
| Full site, every ARTCC | <https://artcc-charts.com/> | `main` changes, or a new FAA cycle starts |
| ZDV only | <https://artcc-charts.com/zdv/> | The same |
| Dev copy of the full site | <https://artcc-charts.com/dev/> | `dev` changes too |
| Dev copy of the ZDV site | <https://artcc-charts.com/dev/zdv/> | `dev` changes too |

- `main` is the live full site and the live ZDV site.
- `dev` is where changes go first. It has its own copy of both.

Pushing to either one updates its sites in a few minutes. Every publish is done by the
workflow on `main`, which builds `main` and then puts `dev` in the `dev/` folder. If `dev`
does not build, a change to `main` or a new cycle still updates the live site. The dev copy is
marked at the bottom of each page, and saves its pins and preferences apart from the live site's.

To make a change, branch from `dev` and open a pull request against `dev`. Do not commit straight to
`dev` unless the site's owner agrees, and never to `main`. The owner merges the pull requests.

### Release dev to main

1. Bring `main` into `dev`, so that the release holds only new work. Open a
   [pull request from `main` to `dev`](https://github.com/mullaneywt/artcc-charts/compare/dev...main),
   and merge it with **Create a merge commit**. Skip this if GitHub says there is nothing to compare.
2. Try the changes on the dev copy, and run the hostile text tests (see "Try a change") in all three browsers.
3. Open a [pull request from `dev` to `main`](https://github.com/mullaneywt/artcc-charts/compare/main...dev),
   and list what changes for visitors.
4. The site's owner approves it, and it is merged with **Create a merge commit**. Squashing
   would make the next release conflict. Keep the `dev` branch.
5. Check the live site once the publish run finishes.

To undo a release, revert its merge commit on `main`, then bring `main` into `dev` as in step 1. Both go through pull requests.

An urgent fix can skip `dev`: branch from `main`, and open a pull request against `main` for the owner
to merge. Then do step 1, so that `dev` has it too.

## Common changes

| To change | Edit |
| --- | --- |
| A color | `static/style.css`, under "Color schemes". Check Blue, Dark and Light. `--on` and `--on-text` are for buttons that are switched on: navy in Light, gray in the others |
| A size or spacing | `static/style.css`. Change the first number in `calc(...)`, and check all three text sizes |
| The words of a warning or message, or when it shows | The code that shows it, and `WARNINGS.md` with its picture in `docs/warnings/`, which explain it to visitors |
| Text on the About page | `templates/about.html` |
| Text on the first page | `templates/index.html`, and `static/index.js` for "Your centers" and similar headings |
| The name of a chart type, or their order | `CHART_TYPES` in `config.py` |
| Add a page | Put its template in `templates/`, and its name in `OTHER_PAGES` in `render.py` |
| Which center an airport is under | `overrides.csv` |
| Which approach control an airport is under in **Set up session**, where VATSIM differs from the FAA, such as the sectors of D01 | `approach-overrides.csv` |
| Add a site for one center | `SINGLE_CENTER_SITES` in `config.py` |
| How long a short-term pin lasts | `SHORT_PIN_MS` in `static/app.js`, `SHORT_MS` in `static/backup.js`, and the texts that say "12 hours" there |
| How long runways stay switched off | `RUNWAYS_OFF_MS` in `static/app.js`, `SHORT_MS` in `static/backup.js`, and the texts that say "12 hours" in `runwayPanel` there and in `templates/center.html`. A session lasts as long |
| How many recent charts show | `RECENT_SHOWN` in `static/app.js` |
| How long **Undo** shows after the recent charts are cleared | `UNDO_MS` in `static/app.js`, and the text that says "10 seconds" in `README.md` |
| What the airport row shows behind a code, or which airports without aircraft are dimmed or hidden | `drawAirportRow` in `static/app.js`, and `.tab-runways`, `.tab-inbound`, `#quiet-toggle` and `.tab.quiet` in `static/style.css` |
| How long and how many opened airports stay in the airport row while others are hidden | `OPENED_MS` and `OPENED_SHOWN` in `static/app.js`, and the texts that say "10 minutes" in `templates/preferences.html`, `templates/center.html` and `README.md` |
| How many recent ECHO airports show | `ECHO_SHOWN` in `static/app.js` |
| How many opened charts stay loaded, so that going back needs no download | `CHARTS_KEPT` in `static/app.js`. Each kept chart uses browser memory |
| Which approaches show first at busy airports, until a visitor picks others | `DEFAULT_APPROACH_KINDS` in `static/app.js` and `static/preferences.js` |
| How many approaches make an airport busy | `MANY_APPROACHES` in `static/app.js`, and the text in `templates/preferences.html` |
| The wind and altimeter: how often they are asked for, when they count as old, or how they look, with the arrow | The numbers above `askWind`, and `makeWindArrow`, in `static/app.js`, and `#wind` and `.wind-arrow` in `static/style.css` |
| How the wind picks runways in **Set up session**, the 5 knots below which it does not, or the 20 degrees within which two directions count as one | `readWind`, `CALM_KNOTS` and `SAME_WAY` in `static/app.js`, and the text in `README.md` and `WARNINGS.md` |
| The weather window: the address of its page, or the windsock | "Weather" in `static/app.js`. For another website, also `frame-src` in `_add_policy` in `render.py` |
| The map icon beside the windsock, or its M key | "Enroute map" in `static/app.js`, and `useEnrouteChart` in `static/map.js` for the chart it opens on |
| Inbound and departing aircraft in the airport row: how often VATSIM is asked, how long an airport stays after its last aircraft, the speed below which one counts as on the ground, or how close to the airport a departing one must be, or how far from it a filed departure stays highlighted after takeoff (`CLIMB_MILES`, also in `README.md`) | The numbers under "Inbound and departing aircraft" in `static/app.js`, and the texts that say "2½ minutes" or "5 minutes" there, in `templates/preferences.html`, `templates/center.html`, `templates/about.html`, `README.md` and `WARNINGS.md` |
| Which arrivals and departures are highlighted because aircraft filed them, or how that looks | `filedProcedure`, `countAircraft` and `filedProcedures` in `static/app.js`, and `--filed-tint`, `.chart.filed` and `.filed-count` in `static/style.css` |
| How many charts an airport needs for the "Find chart" box | `FEW_CHARTS` in `static/app.js` |
| When an arrival or departure shows a direction, such as NE | The numbers at the top of `directions.py`. For how it looks, `.compass` in `static/style.css` |
| Which arrivals and departures show their short code, such as DEN3 | `_chart_parts` in `render.py`: those whose name does not give it away. `code_from_name` in `parse.py` and `codeFromName` in `static/app.js` must agree on what a name gives away |
| How a procedure without an FAA code gets one, such as DEN3 | `add_missing_codes` in `parse.py` |
| How approaches are sorted into kinds | `APPROACH_KINDS` in `static/app.js`, and the list in `templates/preferences.html` |
| Add a preference | Follow the steps at the top of `static/preferences.js` |
| What a page may load and run, such as a new script or another website | `_add_policy` in `render.py`. Scripts written inside a template are allowed by themselves |
| A new script file for a page | Add `<script src="..."></script>` at the bottom of its template, written exactly like the others. `_add_preloads` in `render.py` then adds the line at the top of the page that loads it early |
| Save something new in the browser | Add its name to the list under "What visitors' browsers save", and a rule for it to `RULES` in `static/backup.js` |
| The maps to choose from, on the VOR and fix map | `MAP_LAYERS` in `config.py`, and their codes in `RULES` in `static/backup.js`. Read the rules of a new map's owner first |
| How often the clock checks the time, or how it looks | The numbers at the top of `static/clock.js`, and `#clock` in `static/style.css` |
| How dark charts look | The `dark-chart` filter in `templates/center.html` for Chrome and Edge, and `.dark-chart` in `static/style.css` for the others |
| Add a tool to the wrench's menu | `TOOLS` in `static/tools.js`, whose comment says how |
| One aircraft | Its line in `aircraft.csv`. The first line names the parts. Several names have `;` between them |
| The photo of an aircraft | Its line in `aircraft-photos.csv`. See "Choose a photo of an aircraft" |
| Add a color scheme | `static/style.css`, `templates/preferences.html` and `applyLook` in `templates/head.html` |
| The flyer | `static/flyer.webp` (page 1), `static/flyer-2.webp` (page 2) and `templates/flyer-image.html` |
| Use another FAA file, column or pattern in a chart name | Also add it to `artcc_charts/check_formats.py`, so that a change to it is noticed |
| Use another website or publication as a source | Also add it to `SOURCES` in `artcc_charts/check_others.py`, and to the three lists of sources: "Where the data comes from" above, `README.md` and `templates/about.html` |
| The address of the site | `SITE_URL` in `config.py`. Read "The move to artcc-charts.com" first, because visitors' saved data stays behind |
| When the site checks for a new cycle | `schedule` in `.github/workflows/publish.yml`, and in `new-cycle.yml` for the hours before one |
| Which languages are scanned for security flaws, and when | `.github/workflows/codeql.yml` |

Paths that start with `static/` or `templates/` are inside `artcc_charts/`, as is `config.py`.
When a flyer picture changes, even slightly, everyone who opens the first page sees the flyer again at least once, also after
"Don't show again". So change both pictures in one release. A new cycle does not bring it back.
The flyer pictures also show some of these numbers, such as the 12 hours and the eight recent charts.

## Be careful with

- **Anything saved in visitors' browsers.** Renaming a `localStorage` key, or changing what it holds,
  loses people's pins and preferences. They are all listed below. The codes in `CHART_TYPES`, `CENTERS`
  and `APPROACH_KINDS` are saved too.
- **Names used in two places.** The `id` and `data-` names in the templates are looked up in the
  JavaScript, and class names in the CSS. Search the whole project before you rename one.
- **The data files.** `render.py` writes lists that the JavaScript reads by position, such as
  `[type, name, PDF]`. Change both sides together.
- **Failed checks.** When a build says `FAILED checks`, the site that is up stays as it is. Find out
  what changed in the FAA's data before you loosen a limit in `config.py`.

## If the code scan finds something

GitHub looks for security flaws in every pull request, and once a week on `main`
(`.github/workflows/codeql.yml`). Findings are listed on GitHub under **Security**, **Code scanning**.
Fix a real one in a pull request. Some are false alarms. For those, open the finding, choose
**Dismiss alert**, and write why. It then stays dismissed for as long as that code is there.

Do not turn on CodeQL's "default setup" in the repository settings. It turns this scan off, and it
skips pull requests to `dev` and those from forks.

## What visitors' browsers save

The site saves these in `localStorage`. Each site keeps its own:
the names start with `artcc-zdv.` on the ZDV site, and with `artcc-dev.` or `artcc-dev-zdv.`
on the dev copies. Changes must keep reading what earlier versions
saved: add a new name instead of changing a format, or convert the old data.

On the Preferences page, **Clear recents** removes `recent`, `echo.` and `pages`, **Clear pins** removes
`pins` and `echo-pins.`, and **Clear all stored data** removes every name of that site and then saves `moved`. The lists are in
`CLEARS` in `preferences.js`. The × in the row of recent charts removes only the entries of `recent` that belong to the
open center.

| Name | Holds |
| --- | --- |
| `artcc.pins` | Pinned charts: center, airport, type, name, expiry (none if long-term). An entry with a name over 200 characters is skipped, here and in the next one. Only the last 1,000 entries are read, here and in the next one; earlier pins stay saved and show as later ones are removed |
| `artcc.recent` | Opened charts: center, airport, type, name, times opened and added |
| `artcc.echo.ZDV` | Opened ECHO airports, newest first, for each center |
| `artcc.echo-pins.ZDV` | Pinned ECHO airports: airport, expiry, for each center |
| `artcc.codes.ZDV` | `faa` or `icao`, for each center where the switch was used |
| `artcc.default-codes` | `faa` or `icao` |
| `artcc.center-order` | `code` or `name` |
| `artcc.menu-centers` | Centers to show in the ARTCC menu (not saved when it shows them all) |
| `artcc.pages` | Page last opened of each chart with several pages, if not the first |
| `artcc.default-type` | Chart type to show first: `all`, or a code from `CHART_TYPES` such as `iap` |
| `artcc.directions` | `off` hides the directions of arrivals and departures, and `on` shows them, as when nothing is saved |
| `artcc.default-approaches` | Kinds of approach to show first at busy airports. An empty list shows them all |
| `artcc.approaches.DEN` | Kinds of approach switched on, for each airport where the switches were changed. `ALL` is added when all are on |
| `artcc.runways-off.DEN` | Runways switched off with the wheel, for each airport where some are. Holds the ones that are off, so that a new runway shows, and when the choice runs out, 12 hours after the last change. `FIELD` stands for approaches without a runway, such as VOR-A |
| `artcc.session.ZDV` | The session set with **Set up session**, for each center: its positions and when it runs out, 12 hours after it was set. A position is a center (`ZDV`), an approach control (`D01`) or a tower (`DEN_TWR`). Its runways are in `artcc.runways-off.` |
| `artcc.inbound` | `off`, `on` (**Arrival**, only the inbound aircraft) or `both`: the aircraft in the airport row. Set on the Preferences page and in the **Set up session** window. Off when nothing is saved |
| `artcc.hide-quiet` | `on` or `off`: hide the airports that show no aircraft and the ECHO button. Set in the same two places, and with the − or + button in the airport row. It has no effect while `artcc.inbound` is off. Off when nothing is saved |
| `artcc.inbound-airports.ZDV` | Those numbers, for each center: when VATSIM was asked, when it answered or that it did not, and for each airport how many aircraft are inbound (`count`) and departing, or when the last inbound (`gone`) or departing one (`left`) was gone. `filed` is how many aircraft filed each arrival (`star`) and departure (`dp`), by its code. For a departure that includes aircraft that just took off, which `departing` leaves out, so an airport can be here with `filed` alone. Never who is flying |
| `artcc.opened-airports.ZDV` | The airports opened while the ones without aircraft are hidden, for each center, and when each was left. They stay in the airport row for 10 minutes after that |
| `artcc.map-layer` | The map chosen last on the VOR and fix map: a code from `MAP_LAYERS` in `config.py`, such as `low` |
| `artcc.colors` | `blue`, `dark` or `light` |
| `artcc.dark-charts` | `on` while the "Dark chart" button is on |
| `artcc.turned` | Charts turned with the "Rotate" button, by file name, and by how many degrees: 90, 180 or 270. The 1,000 turned last are kept |
| `artcc.text-size` | `smaller`, `normal` or `larger` |
| `artcc.center` | The last center opened. The first page ignores one that this site does not have |
| `artcc.flyer` | Which flyer was hidden with "Don't show again": a code for its pictures (`_flyer_code` in `render.py`). When the flyer changes, it shows again. Older versions saved `hidden`, which counts as an older flyer |
| `artcc.expired-closed` | When the warning about expired charts was closed, in milliseconds since 1970. It stays away for 12 hours, by the computer's own clock |
| `artcc.moved` | `yes` once the data saved at the old address was brought over, or everything was cleared. See "The move to artcc-charts.com" |

Three more are kept only until the tab closes, in `sessionStorage`: `artcc.flyer` (the code of the flyer shown
during this visit), `artcc.reloaded` (the page loaded itself again after an update, see below) and `artcc.moving`
(this tab asked the old address for its data).

### Backups

**Back up and restore** on the Preferences page turns all of these into one text, and back. The names in it have no
start such as `artcc.`, so a backup from one of the four sites works on the others. `artcc.expired-closed`,
`artcc.inbound-airports.`, `artcc.opened-airports.` and `artcc.moved` are not in it, and a restore leaves them alone.

Anyone can write such a text, so `static/backup.js` trusts none of it. `RULES` there says what each name may hold.
One wrong value refuses the whole text. A value that looks right but is not on this site, such as another ARTCC on the
ZDV site, is left out and counted. When you change a format above, change its rule too, and keep reading backups with the
old format. Never save or show anything from a pasted text that a rule did not check.

### The move to artcc-charts.com

Until the end of 2026 the site was at `mullaneywt.github.io/artcc-charts/`. GitHub sends every old address on to the same page
at `artcc-charts.com`, because that is the custom domain of this repository (**Settings**, **Pages**).

Pins, recent charts and preferences saved at the old address do not show at the new one. The owner chose to leave it
at that for now. The code to bring them over is there, but switched off with an empty `MOVER_URL` in `config.py`. To switch it
on, publish the page described here and put its address in `MOVER_URL`. This also works later: nothing is deleted at the old
address. Until then, a note under "Stored data" on the Preferences page says how to delete that data by hand. This is how it then works.

Browsers keep saved data for each address apart, and only a page at the old address can read what was saved there.
That page is `old-address/index.html`. It belongs at `mullaneywt.github.io/artcc-charts-move/`, in a small public repository of its
own, `artcc-charts-move`, which must never get a custom domain. Copy the file there after changing it.

On the first visit to the new address, the script at the end of `templates/head.html` goes to that page and back, which
takes a moment. The data returns in the part of the address after `#`, which browsers do not send to a server.
`receiveMoved` in `static/preferences.js` accepts it only with the code that this tab made, and `bringOver` in
`static/backup.js` checks it with the rules for backups. Settings already made at the new address stay, and pins and
recent charts of both are put together. Each of the four sites does this for its own data.

If the page at the old address does not answer, the site works as usual, but nothing is brought over. Keep it for as long as people may
return after a long time. To end it, remove that script, `receiveMoved`, `bringOver`, `MOVER_URL` and the words about the
old address on the About page, and only then the repository.

The domain is registered at Squarespace and must be renewed there. `artcc-charts.net` only forwards to it.
To use another domain, change it in **Settings**, **Pages**, and in `SITE_URL` in `config.py`, `old-address/index.html`,
the documentation and the flyer. Saved data then needs a new way to move.

## Files of two versions

Browsers keep each file of the site for ten minutes. Just after an update, a visitor could have a new
page with an old script, or the other way round, and the page would not work. Two things prevent it:

- Every build has a version, a code made from the scripts, the styles and the data (`_version` in
  `render.py`). The pages add it to the address of each file they load, such as `app.js?v=1a2b3c4d5e6f`,
  so a new page always gets new files. Do the same for a file you add to a template.
- `data/site.js` names its build too. Each page compares that with its own (`checkVersion` in
  `templates/head.html`), and an old page that was sent new files loads itself again, once.

GitHub's own servers can keep an old page for up to ten minutes too. Then the page is still old after it loaded itself
again, and works with the new scripts until GitHub sends the new one. So a script must not stop when an element that is
new in a template is missing, as with the map icon in `static/app.js`.

## Leaflet

`static/leaflet.js` and `static/leaflet.css` are exact copies from the npm package `leaflet` 1.9.4, `dist` folder.
Do not edit them: our own looks are under "VOR and fix map" in `style.css`. Nothing reports a new version, so look at
<https://leafletjs.com/> now and then. To update, replace both files, change the version here and in the
table above, and try every map, the search and the scale in the corner (`NauticalScale` in `map.js` uses
inner parts of Leaflet).

## If a data source changes

The FAA changes its files from time to time. For example, arrivals had the chart type `STAR`, and now have
`STR`. This command checks that they, and everything else the site relies on, still look the way the site expects:

    python -m artcc_charts.check_formats

It is not part of `python -m unittest`, which needs no network, and it changes nothing on the site.

**The FAA's files** (`check_formats.py`). It gets one of every kind of file the site uses: the chart index, the
airport, airspace, approach control, boundary, navaid, fix and route files, and a chart of each type. It checks
that the parts we read are there, that codes and names are written as before, that Denver still has the right
facts, and that a page may still show the charts. It uses the coming cycle's files if the FAA has posted them, so
there is usually a week or more to act. It downloads about 16 MB the first time, and after that only what the
FAA changed.

**The other sources** (`check_others.py`). Each gets one request, and Wikimedia Commons one for every 50 photos:

| Source | How often | What is checked |
| --- | --- | --- |
| VATSIM's METAR service and data feed | Daily | The parts we read are there, and VATSIM still lets other websites read them |
| The weather page behind the windsock | Daily | It is there, and may still be shown inside our page |
| The FAA's maps | Daily | A picture of Denver, and the date of the charts |
| The OpenStreetMap and USGS maps | Weekly | A picture of Denver |
| Wikimedia Commons | Weekly | It has every photo in `aircraft-photos.csv`, with the photographer and license that the lookup needs to show it |
| FAA orders 7360.1 and 7110.65, and the Aircraft Characteristics Database | Weekly | No new edition, and no new file for the orders. Also no new notice about 7360.1 |

It cannot see everything. It does not run the weather page's scripts, or notice when a source refuses only
visitors of our website. Notices about 7110.65 are not reported, because there are several a year and hardly any
are about wake separation.

GitHub runs the command every day (`.github/workflows/check-formats.yml`). If something changed, it opens the
issue "A data source of the site may have changed", with a list. The issue is updated when the list
changes, and closes by itself once nothing is wrong. A server that does not answer is tried again the next day.
The FAA's files are then reported only in the last five days before a new cycle, and another source only after
three days. `cache/other-sources.json` keeps when each source was last fine. Delete it to have all of them
asked again.

What to do about an issue:

1. Run the command, and look at the file it names, in the `cache/` folder. For another source, open its page
   in a browser first: it may refuse only programs.
2. If something was renamed or rewritten, change the code that reads it: `parse.py` or `config.py` for
   the FAA's files, `static/app.js` for patterns in chart names. Where possible, accept the old form too,
   because the coming cycle's files may differ from the current ones.
3. If it is harmless, such as a new kind of tower, add it to the lists at the top of `check_formats.py`
   or `check_others.py`.
4. Run the command again. The issue closes after the change is released to `main`.

| Message | Where to look |
| --- | --- |
| `... have no <...>`, `no longer has columns` | `read_index`, `read_airports`, `read_airspace_classes`, `read_runway_headings` or `read_approach_controls` in `parse.py` |
| `unknown chart types` | `CHART_TYPES` in `config.py` |
| `names of type ... do not have ...` | `static/app.js`: runways, approach kinds, revisions and later pages come from chart names |
| `seem to belong to another airport or type` | `_is_misplaced` in `parse.py`. With more than a few in one center, the next build stops. See "If a build fails" |
| `have no short code` | `_procedure_code` in `parse.py`. The search uses these |
| `no chart of type ... works` | `CHART_BASE` in `config.py`, `_add_policy` in `render.py`, and the viewer in `static/app.js` |
| `runway directions`, `pointing to ... degrees` | `read_runway_headings` in `parse.py`. Until it is fixed, **Set up session** does not pick runways by the wind |
| `no positions of runways` | The same function. Until it is fixed, parallel runways are listed by number |
| `approach controls`, `approach control file` | `read_approach_controls` in `parse.py`. Until it is fixed, **Set up session** offers only the center and towers |
| `boundary`, `boundary file` | `boundaries.py`. Until it is fixed, the airport row says that aircraft are not available |
| `have a route`, `points in the routes`, `has the direction`, `does not say where` | `directions.py`. Until it is fixed, directions may be missing from the arrival and departure buttons. A known procedure that the FAA moved for good needs its new direction in `KNOWN_DIRECTIONS` in `check_formats.py` |
| `navaid`, `fix` | `read_navaids` and `read_fixes` in `parse.py`. Until it is fixed, the map finds only the others |
| `The map ...` | `MAP_LAYERS` in `config.py`. Its owner may have moved it. For the date of the charts, `showEdition` in `static/map.js` |
| `VATSIM's METAR service` | `fetchReports` and `readReport` in `static/app.js`. Until it is fixed, the wind and altimeter may be missing, and **Set up session** may not pick runways by the wind |
| `VATSIM's data feed` | `askInbound` and `countAircraft` in `static/app.js`. Until it is fixed, the airport row may say that there is no traffic, or no arrivals and departures are highlighted |
| `The weather page` | `drawWeather` and `fillWeather` in `static/app.js`. The window's link to a new tab may still work |
| `Wikimedia Commons` | "Choose a photo of an aircraft" below, for the aircraft it names. If it is not about certain aircraft, `fetchPhoto` in `static/aircraft.js` and `PHOTO_HOSTS` in `config.py`. Until it is fixed, the lookup shows only the facts |
| `has a new edition`, `has a new file`, `has a new notice` | "Update the aircraft and the wake minimums" below. If it changes nothing for this site, add the file or notice to the lists in `check_others.py` |
| `can no longer be found` | The FAA rebuilt that page. `check_order` or `check_database` in `check_others.py` |
| `has not answered since` | Open it in a browser. If it works there, it may refuse only programs, and the site is fine |
| `has not posted`, `is gone` | `METAFILE_URL` and `NASR_URL` in `config.py` |

## Update the aircraft and the wake minimums

The daily check opens an issue when the FAA has a new edition of one of these. See "If a data source changes".
An edition's letter goes up when it is new: 7360.1K is followed by 7360.1L.

**Aircraft.** The list comes from [Order JO 7360.1](https://www.faa.gov/regulations_policies/orders_notices/index.cfm/go/document.current/documentNumber/7360.1),
which has every type code, and the [Aircraft Characteristics Database](https://www.faa.gov/airports/engineering/aircraft_char_database),
which adds approach categories, sizes and weights for about 390 common types. Download the PDF and the spreadsheet, then:

    pip install pdfplumber openpyxl
    python -m artcc_charts.update_aircraft order.pdf aircraft_data.xlsx
    git diff aircraft.csv

It takes about half a minute, and stops with the page number if it cannot read something. Where the two
disagree, the order wins, because it is newer. Check a few of the changed lines against the PDF. For one new
aircraft, it is easier to add a line to `aircraft.csv` by hand.

**Wake minimums.** Compare [Order JO 7110.65](https://www.faa.gov/air_traffic/publications/atpubs/atc_html/)
with `WAKE_TABLES` in `static/wake.js`, where each table names its paragraph: 5-5-4 (miles), 3-9-6 and 3-9-7
(departures) and 6-1-5 (arrivals). Then change `ORDER` there.

For both, also change the edition in `README.md`, `templates/about.html`, "Where the data comes from" above and
the top of `check_others.py`. A test fails while these differ.

## Choose a photo of an aircraft

1. Find the type on [Wikimedia Commons](https://commons.wikimedia.org/), and a photo that shows exactly that type from
   outside. Sister models are easy to mix up, such as the 737-800 and the 737-900. No photo is better than a wrong one.
2. Copy the name of its page without `File:`, such as `Boeing 737-600.jpg`, into the line of the type code in
   `aircraft-photos.csv`. Put quotes around a name with commas, and write a quote inside it twice.
3. Build the site, look up the aircraft, and check the photo and the credit below it.

Every file on Commons may be used by anyone who names the photographer and the license, which the lookup reads from
Commons with the photo. Our site keeps no copies, so if a photo is replaced or deleted there, it changes or disappears here
too. The daily check reports a photo that is gone, but not one that was replaced. A license is a link only if its page is on one of the `LICENSE_SITES` in
`static/aircraft.js`, because anyone can edit Commons. Otherwise it is only named. An aircraft without a photo shows only its facts.

## If a build fails

On GitHub, a failed run opens an issue with a link to its log (see `.github/report-update.sh`).
"The scheduled chart check failed" is about the check for a new cycle, which tries again every hour.
It gets no comment when the next try fails too, and closes by itself once one works.
"The site update failed" is about a change to `main` or `dev`. If the cause has passed, choose
**Re-run failed jobs** on the page of the log. The log shows one of these messages.

| Message | Usual meaning |
| --- | --- |
| `could not download ...` | The FAA's server is down, or a cycle's files are not posted yet. Try later |
| `asked for cycle ... but the FAA index is cycle ...` | The FAA's files do not match the date yet. The next hourly try may work |
| `the FAA index says the cycle ends ...` | The dates in the FAA's index do not add up, so the warning about expired charts could come too late |
| `Could not read the summary of the site that is online` | The live site did not answer properly, so there was nothing to compare the new one with. Try later |
| `... far larger than ...`, `redirected away from the FAA` | The FAA's server sent something it should not. Open the address in a browser. The limits are `MAX_BYTES` in `fetch.py`, and `MAX_XML_BYTES`, `MAX_CSV_BYTES` and `MAX_CSV_ROWS` in `parse.py` |
| `... is damaged and cannot be unpacked`, `... is not a readable CSV file` | The FAA's airport or airspace zip is broken. Nothing to do but wait for the FAA to replace it. A later run downloads it again once the FAA's copy changes |
| `... no longer has columns: ...` | The FAA renamed a column in its airport files. Update the names in `parse.py` |
| `... airports have no center` | Often a new FAA code. Add it to `CENTER_FOR_OTHER_FAA_CODE` in `config.py` |
| `... dropped from ... charts to ...` | Charts are missing from the FAA's index. One center may lose 15% in a cycle and all of them together 5%. The most seen from cycle 2612 to 2613 was 2% and 0.1%. If the FAA really withdrew that many, or stopped publishing a whole type (minimums are 23% of all charts), raise `MAX_CENTER_SHRINK` or `MAX_TOTAL_SHRINK` in `config.py`. Until then, the site stays on the old cycle |
| `... Class B and C airports have no approach or no airport diagram` | Charts of large airports are missing from the index. The limit is `MAX_INCOMPLETE_AIRPORTS` in `config.py` |
| `... charts that seem to belong to another airport or type` | The index lists charts under the wrong airport or heading, or the FAA names charts or PDFs in a new way. Compare a few with the FAA's own search, and see `_is_misplaced` in `parse.py` |
| `... airports of ... lie in other centers` | The FAA's airport file seems to have centers mixed up, or its boundary file does. If the FAA really moved a border that far, raise `MAX_IN_OTHER_AREAS` in `config.py` |
| `chart does not open: ...` | The FAA's server is slow, or it moved its PDFs. If it lasts, check `CHART_BASE` in `config.py` |
| `Note: 'chart does not open: ...'` | Not a failure. The FAA lists a chart that it has not posted. The site is published anyway |
| `aircraft.csv, line ...` | A mistake in that line of `aircraft.csv`, and the message says which part |
| `aircraft-photos.csv, line ...` | A mistake in that line of `aircraft-photos.csv` |
| `Note: overrides.csv moves ...` | Not a failure. The airport in that line has no charts. Check its identifier |
| `Note: the site is built without approach controls: ...`, or a `Note:` that `atc.zip` or its address could not be downloaded | Not a failure. **Set up session** offers only the center and towers until the FAA's file is back, or the code reads its new form |
| `Note: the site is built without the directions of runways: ...` | Not a failure. **Set up session** does not pick runways by the wind until the code reads the FAA's new form |
| `Note: the site is built without the boundaries of centers: ...`, or a `Note:` that `arb.zip` or its address could not be downloaded | Not a failure. The airport row says that aircraft are not available until the FAA's file is back, or the code reads its new form |
| `Note: the site is built without the directions of arrivals and departures...` | Not a failure. The buttons show no NE, SW and so on until the FAA's file is back, or the code reads its new form |
| `Note: the map is built without ...` | Not a failure. The VOR and fix map does not find the navaids or fixes until the code reads the FAA's new form |
| `Note: approach-overrides.csv has a line for ...` | Not a failure. Check the airport and the approach control in that line. One that the FAA does not have needs a name there |
| `holds files that this script did not write` | `--out` points at a folder with other files. Choose a new or empty one |
| `now contains files this script did not write`, `... changed while ...`, `... changed during ...` | A file was added or moved in the output folder during the build. The old site was kept. Look at what was added, then run it again |
| `unsafe cache folder`, `unsafe cached file` | Something inside `cache/` is a link to another place. Delete the link and run it again. `cache/` itself may be a link |
| `its build summary is missing` | The live site is up, but its `build.json` is not, so there was nothing to compare the new one with. Try later. If it lasts, look at the last publish |
| `Note: unknown FAA chart type ...` | Not a failure. Add the code to the right line of `CHART_TYPES` |

The check for a new cycle is set for every hour, all day, because GitHub often starts scheduled runs
late. On December 23, 2026, two runs started 5 to 7 hours after their time. A try that finds nothing
new stops within about a minute and publishes nothing. The first one each day (by UTC date) also
asks the FAA whether it changed the chart list since the site was built, and updates the site if it
did. The others contact only our own site. If the FAA does not answer, that waits for the next day.

**Wait for a new FAA cycle** (`new-cycle.yml`) makes a new cycle appear on time in spite of that. It tries every
hour from the Wednesday afternoon before a Thursday, and the first try that GitHub does start waits until 0901Z and then
starts the publishing. It looks as if it hangs for hours on that night, which is meant to be. In weeks without a new cycle
it stops within seconds. If it fails or never starts, the hourly check above still finds the new cycle.

To see only the other runs, filter the list under Actions by event. To publish a new cycle without
waiting, open Actions, choose **Update and publish charts**, then **Run workflow** on `main`.

If no scheduled run appears under Actions for a day, GitHub may have paused the schedule, which it
does after 60 days without activity in the repository. On the same page, choose **Enable workflow**,
then **Run workflow**.

## Words used in the code

| Word | Meaning |
| --- | --- |
| Center | An ARTCC, by its code, such as ZDV |
| Cycle | The FAA's 28-day chart period. 2612 is the 12th of 2026 |
| Ident | The FAA identifier of an airport, such as DEN. The ICAO code is KDEN |
| ECHO | Airports without a control tower or Class B, C or D airspace |
| `iap`, `star`, `dp` | Approach, arrival and departure charts |
| `apd`, `min`, `lah`, `hot`, `dau` | Airport diagram, minimums, LAHSO, hot spots, other |
| Metafile | The FAA's list of every chart |
| NASR | The FAA's airport and airspace data |
| Override | An airport we put under a different center than the FAA does |
| Approach control | A TRACON such as D01, or the approach control in the tower of an airport, such as COS. The GJT and PUB sectors of D01 count as their own |
| Session | The positions and active runways set with **Set up session** |
| Carried | In an offline copy, a chart kept from an earlier cycle because it did not change |
| Template | A page with gaps, which `render.py` fills in |
