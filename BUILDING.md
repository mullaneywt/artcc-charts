# Build and run your own copy

This is for anyone who wants to build the site on their own computer, keep an offline copy of
the charts, or publish a copy of their own. To use the site, see the [README](README.md). To
change the code, see [MAINTAINING.md](MAINTAINING.md). Examples use ZDV.

A Python script downloads the FAA's data for a 28-day cycle and writes the whole site as HTML
and JavaScript files. Any web host can serve them. You need Python. The project is tested
with Python 3.13.

## Build the site

    pip install -r requirements.txt
    python -m artcc_charts

The site is written to `site/`. Open `site/index.html`, or upload the folder to a host.

| Option | Use |
| --- | --- |
| `--centers ZDV` | Build only some centers, separated by commas. See below for one center |
| `--cycle next` | Build the coming cycle early, with `--out` to keep it apart |
| `--force` | Rebuild a cycle that is already built |
| `--check-list` | If the cycle is already built, ask the FAA whether its chart list changed since, and rebuild if so |
| `--offline` | Save the charts too. See below |
| `--out FOLDER` | Write the site somewhere else. The folder must be new, empty, or a site built earlier |

## Save an offline copy

This is optional, and does not affect the website. It saves the site and the chart PDFs of
one or more centers, to use without a network. This saves Denver (ZDV):

    python -m artcc_charts --offline

For other centers, add `--centers`, such as `--centers ZDV,ZLC`. Open `offline/index.html`
when it is done. One center is 120 to 290 MB. If the download
stops partway, run it again to carry on.

Run the same command after each new cycle. It then downloads only the charts that the FAA
marks as changed, about a tenth of them. The rest still show the dates of an earlier cycle in the
margin, and the viewer says so. To download those again too, add `--every-chart`. After a
gap of more than one cycle, it downloads everything.

The FAA sometimes corrects a chart in the middle of a cycle. To pick up corrections, run the
command again at any time. It asks the FAA for the date of each saved chart, which takes about
1 MB in all, and downloads only the ones that were replaced.

## Make a site for one center

A single-center site has every feature of the full site, but no center menu, and its search
finds only that center's airports. It is named after the center, such as "ZDV Charts".

- **Next to the full site:** add the center to `SINGLE_CENTER_SITES` in
  `artcc_charts/config.py`. It is then built and published with the full site, in a folder
  such as `zdv/`, from the same FAA data. ZDV is there already.
- **On its own**, to put on another host: `python -m artcc_charts --centers ZDV --out zdv-site`

## Keep it current

Run the same command once a day, soon after 0901Z, when new cycles take effect. It does nothing, and
contacts nobody, until there is a new cycle. With `--check-list`, it also asks the FAA whether the
list of charts changed, which is one small request. A cycle's data is about 16 MB and is kept in
`cache/`, so a rebuild only asks the FAA whether the files changed. If a download or a check fails,
it exits with an error and leaves the existing site in place. The site then warns visitors once its
charts expire.

On GitHub, a failed run also opens an issue, assigned to the repository's owner, with a link to the
log. The issue closes by itself once the site is published again, or, for a failed check for a new
cycle, once the check works again. A run that never starts, such as during a GitHub outage, reports
nothing.

On GitHub, `.github/workflows/publish.yml` does all of this, trying every hour and using
`--check-list` once a day, and publishes to GitHub Pages. In the repository's settings, set Pages to
publish from GitHub Actions. To see which cycle is online, it reads `build.json` from the site
itself, so it never commits anything. `.github/workflows/new-cycle.yml` starts it as soon as a new
cycle takes effect, because GitHub runs the hourly tries late.

`.github/workflows/check-formats.yml` checks every day that the FAA's files and the site's
other sources still look as expected, and opens an issue if not. To run that check yourself: `python -m artcc_charts.check_formats`.
[MAINTAINING.md](MAINTAINING.md) explains it.

`.github/dependabot.yml` has GitHub open a pull request against `dev`, once a month, when Jinja
or one of the GitHub actions has a newer version. A version is offered only once it is a week old.
It works once the file is on `main`.

`requirements.txt` also lists a fingerprint for each official file of a package, so an altered file is
refused. Dependabot changes them with the version. To do it by hand, install
[uv](https://docs.astral.sh/uv/), run this with the new version, and replace that package's lines
with the ones it prints:

    echo "markupsafe==3.0.4" | uv pip compile - --universal --no-deps --generate-hashes

`.github/workflows/check-workflows.yml` checks the files in `.github/` when a pull request changes
them. A message that is wrong can be hidden in `.github/actionlint.yaml`, with the reason beside it.
