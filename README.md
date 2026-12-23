# ARTCC Charts

FAA terminal charts for every ARTCC, in the style of the ZDV charts site. A Python
script downloads the FAA's data for each 28-day cycle and writes the whole site as
HTML and JavaScript files. Any web host can serve them.

| Site | Address | Updated when |
| --- | --- | --- |
| Full site, every ARTCC | <https://mullaneywt.github.io/artcc-charts/> | `main` changes, or a new FAA cycle starts |
| ZDV only | <https://mullaneywt.github.io/artcc-charts/zdv/> | The same |
| Dev copy of the full site | <https://mullaneywt.github.io/artcc-charts/dev/> | `dev` changes too |
| Dev copy of the ZDV site | <https://mullaneywt.github.io/artcc-charts/dev/zdv/> | `dev` changes too |

## Build the site

    pip install -r requirements.txt
    python -m artcc_charts

The site is written to `site/`. Open `site/index.html`, or upload the folder to a host.

| Option | Use |
| --- | --- |
| `--centers ZDV` | Build only some centers, separated by commas. See below for one center |
| `--cycle next` | Build the coming cycle early, with `--out` to keep it apart |
| `--force` | Rebuild a cycle that is already built |
| `--out FOLDER` | Write the site somewhere else |

## Make a site for one center

A single-center site has every feature of the full site, but no center menu, and its search
finds only that center's airports. It is named after the center, such as "ZDV Charts".

- **Next to the full site:** add the center to `SINGLE_CENTER_SITES` in
  `artcc_charts/config.py`. It is then built and published with the full site, in a folder
  such as `zdv/`, from the same FAA data. ZDV is there already.
- **On its own**, to put on another host: `python -m artcc_charts --centers ZDV --out zdv-site`

## Keep it current

Run the same command once a day, soon after 0901Z, when new cycles take effect. It does
nothing, and contacts nobody, until there is a new cycle. A cycle's data is about 10 MB
and is kept in `cache/`, so a rebuild only asks the FAA whether the files changed. If a download or a check fails, it exits with an
error and leaves the existing site in place. The site then warns visitors once its
charts expire.

On GitHub, `.github/workflows/publish.yml` does all of this and publishes to GitHub
Pages. In the repository's settings, set Pages to publish from GitHub Actions.
`last-build.json` records the cycle that is online.

## Branches

- `main` is the live full site and the live ZDV site.
- `dev` is where changes go first. It has its own copy of both.

Pushing to either one updates its sites in a few minutes. Every publish is done by the
workflow on `main`, which builds `main` and then puts `dev` in the `dev/` folder. If `dev`
does not build, the live site still updates. The dev copy is marked at the bottom of each
page, and saves its pins and preferences apart from the live site's.

To make a change, branch from `dev`, or commit to it, and open pull requests against `dev`.

### Release dev to main

1. Bring `main` into `dev`, so that the release holds only new work:
   `git checkout dev && git pull && git merge origin/main && git push`
2. Try the changes on the dev copy.
3. Open a [pull request from `dev` to `main`](https://github.com/mullaneywt/artcc-charts/compare/main...dev),
   and list what changes for visitors.
4. The site's owner approves it, and it is merged with **Create a merge commit**. Squashing
   would make the next release conflict. Keep the `dev` branch.
5. Check the live site once the publish run finishes.

To undo a release, revert its merge commit on `main`, then bring `main` into `dev`.

An urgent fix can go straight to `main`. Then do step 1, so that `dev` has it too.

## Change what it shows

- `artcc_charts/static/flyer.webp` is the flyer that opens over the first page and heads the About
  page. To change it, replace the file, and update its description and size in
  `artcc_charts/templates/flyer-image.html`.
- `overrides.csv` moves an airport to a different center.
- `artcc_charts/config.py` lists the centers, single-center sites, chart types and check limits.
- `artcc_charts/templates/` and `artcc_charts/static/` hold the page layout, colors and
  browser code.

## What visitors' browsers save

The site saves these in `localStorage`. Each site keeps its own:
the names start with `artcc-zdv.` on the ZDV site, and with `artcc-dev.` or `artcc-dev-zdv.`
on the dev copies. Changes must keep reading what earlier versions
saved: add a new name instead of changing a format, or convert the old data.

| Name | Holds |
| --- | --- |
| `artcc.pins` | Pinned charts: center, airport, type, name, expiry (none if long-term) |
| `artcc.recent` | Opened charts: center, airport, type, name, times opened and added |
| `artcc.echo.ZDV` | Opened ECHO airports, newest first, for each center |
| `artcc.echo-pins.ZDV` | Pinned ECHO airports: airport, expiry, for each center |
| `artcc.codes.ZDV` | `faa` or `icao`, for each center where the switch was used |
| `artcc.default-codes` | `faa` or `icao` |
| `artcc.center-order` | `code` or `name` |
| `artcc.colors` | `blue`, `dark` or `light` |
| `artcc.center` | The last center opened |
| `artcc.turned` | Turned charts: file name and degrees |
| `artcc.flyer` | `hidden` once "Don't show again" is ticked |

## Test

    python -m unittest

The tests use made-up data and need no network.
