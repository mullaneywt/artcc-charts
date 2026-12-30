"""Checks a build must pass before it replaces the site that is already up.

The limits are in config.py. To add a check, append a message to `found` in find_problems(): any
message there stops the build, is printed, and leaves the existing site as it is.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from . import config
from .config import (CHART_BASE, CHECK_RETRY_SECONDS, MAX_CENTER_SHRINK, MAX_UNPLACED_AIRPORTS,
                     MIN_CHARTS_PER_CENTER)
from .cycle import LENGTH, Cycle
from .fetch import is_pdf
from .parse import SiteData


def summarize(data: SiteData) -> dict:
    """Return the cycle and each center's airport and chart counts, as saved in build.json."""
    return {
        "cycle": data.cycle,
        "start": data.start.isoformat(),
        "end": data.end.isoformat(),
        # Which version of the FAA's chart index this is. --check-list compares it with the FAA's.
        "index_changed": data.index_changed,
        "centers": {
            center: {"airports": len(airports), "charts": sum(len(a.charts) for a in airports)}
            for center, airports in data.centers.items()
        },
    }


def find_problems(data: SiteData, cycle: Cycle, previous: dict | None) -> list[str]:
    """List the reasons not to publish: wrong cycle, too few or too many charts, odd data, or airports without a center."""
    found = []
    # The date on this computer and the FAA's own index must agree on the cycle.
    if data.cycle != cycle.id or data.start != cycle.start:
        found.append(f"asked for cycle {cycle.id} but the FAA index is cycle {data.cycle}, "
                     f"effective {data.start:%Y-%m-%d}")
    # The pages warn visitors once the end date has passed, so a wrong one could hide that.
    if data.end != data.start + LENGTH:
        found.append(f"the FAA index says the cycle ends {data.end:%Y-%m-%d}, not 28 days after it starts")
    counts = summarize(data)["centers"]
    # Compare each center with the fixed minimum, then with the site that is up now.
    for center in data.centers:
        now = counts[center]["charts"]
        if now < MIN_CHARTS_PER_CENTER:
            found.append(f"{center} has only {now} charts, expected at least {MIN_CHARTS_PER_CENTER}")
            continue
        # How many charts the center had in the last build. Each {} stands in for a part that is
        # missing, such as on the first build or for a new center, and gives 0, which always passes.
        before = (previous or {}).get("centers", {}).get(center, {}).get("charts", 0)
        if now < before * (1 - MAX_CENTER_SHRINK):
            found.append(f"{center} dropped from {before} charts to {now}")
        # before is 0 when there is nothing to compare with, and then any number passes.
        if before and now > before * (1 + config.MAX_CENTER_GROWTH):
            found.append(f"{center} grew from {before} charts to {now}")
        # A center without airports has already failed the minimum above, unless a test set that to 0.
        if data.centers[center]:
            found += find_odd_data(center, data.centers[center])
            # Counted in boundaries.py, and missing if the FAA's file with the boundaries was.
            elsewhere = data.in_other_areas.get(center, 0)
            if elsewhere > len(data.centers[center]) * config.MAX_IN_OTHER_AREAS:
                found.append(f"{elsewhere} of the {len(data.centers[center])} airports of {center} lie in other centers. "
                             "The FAA's airport file may have centers mixed up")
    found += find_missing_charts(data, counts, previous)
    if len(data.unplaced) > MAX_UNPLACED_AIRPORTS:
        names = ", ".join(ident for ident, _ in data.unplaced[:20])
        found.append(f"{len(data.unplaced)} airports have no center: {names}")
    return found


def find_missing_charts(data: SiteData, counts: dict, previous: dict | None) -> list[str]:
    """List signs that charts are missing in many centers at once, with too few in each to notice there."""
    found = []
    # Only with every center, because a single one can change more than the whole country does.
    if len(data.centers) == len(config.CENTERS):
        before = sum(center.get("charts", 0) for center in (previous or {}).get("centers", {}).values())
        now = sum(center["charts"] for center in counts.values())
        if now < before * (1 - config.MAX_TOTAL_SHRINK):
            found.append(f"all centers together dropped from {before} charts to {now}")
    # Every large airport has approaches and a diagram, so one without them has lost charts.
    incomplete = [airport.ident for airports in data.centers.values() for airport in airports
                  if airport.airspace_class in ("B", "C") and not {"iap", "apd"} <= {chart.type for chart in airport.charts}]
    if len(incomplete) > config.MAX_INCOMPLETE_AIRPORTS:
        found.append(f"{len(incomplete)} Class B and C airports have no approach or no airport diagram, "
                     f"such as {', '.join(sorted(incomplete)[:10])}")
    return found


def find_odd_data(center: str, airports: list) -> list[str]:
    """List what looks wrong in one center's data even though it has enough charts.

    The counts above pass a file whose charts are all there but unnamed, repeated, of unknown types or
    all the same PDF, and an airspace file that arrived empty. The limits are in config.py.
    """
    found = []
    charts = [chart for airport in airports for chart in airport.charts]
    other = sum(chart.type == "dau" for chart in charts)
    unnamed = sum(not chart.name for chart in charts) + sum(not airport.name for airport in airports)
    # A chart is repeated when the same type, name and PDF come twice at one airport.
    repeated = sum(len(airport.charts) - len({(chart.type, chart.name, chart.pdf) for chart in airport.charts})
                   for airport in airports)
    class_b = sum(airport.airspace_class == "B" for airport in airports)
    # Each line is: what is counted, how many there are, and the most allowed.
    for what, count, limit in (
            ("charts of a type this site does not know, shown under Other", other, config.MAX_OTHER_CHARTS_PER_CENTER),
            ("charts or airports without a name", unnamed, config.MAX_UNNAMED_PER_CENTER),
            ("charts listed twice at the same airport", repeated, config.MAX_REPEATED_CHARTS_PER_CENTER),
            ("Class B airports", class_b, config.MAX_CLASS_B_PER_CENTER)):
        if count > limit:
            found.append(f"{center} has {count} {what}, expected at most {limit}")
    misplaced = sum(chart.is_misplaced for chart in charts)
    if misplaced > len(charts) * config.MAX_MISPLACED_CHARTS:
        found.append(f"{center} has {misplaced} charts that seem to belong to another airport or type")
    different = len({chart.pdf for chart in charts})
    if different < len(charts) * config.MIN_DIFFERENT_PDFS:
        found.append(f"{center} has {len(charts)} charts but only {different} different PDFs")
    class_b_or_c = sum(airport.airspace_class in ("B", "C") for airport in airports)
    if class_b_or_c < config.MIN_CLASS_B_OR_C_PER_CENTER:
        found.append(f"{center} has {class_b_or_c} Class B or C airports, expected at least "
                     f"{config.MIN_CLASS_B_OR_C_PER_CENTER}. The FAA's airspace file may be incomplete")
    return found


def find_broken_charts(data: SiteData) -> list[str]:
    """Ask the FAA server for one chart of each type from every center."""
    # About 8 charts for each of 21 centers is enough to notice that the FAA has moved or
    # renamed its files, without asking about all 23,000 or so.
    base = CHART_BASE.format(cycle=data.cycle)
    # Each sample is (center, airport identifier, chart).
    samples = []
    for center, airports in data.centers.items():
        # The first chart of each type in this center: setdefault keeps the one already there.
        by_type = {}
        for airport in airports:
            for chart in airport.charts:
                by_type.setdefault(chart.type, (center, airport.ident, chart))
        samples += by_type.values()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for wait in (0, *CHECK_RETRY_SECONDS):  # ask again only about the charts that failed
            if samples:
                time.sleep(wait)
            # True or False for each sample, in the same order.
            works = list(pool.map(lambda sample: is_pdf(base + sample[2].pdf), samples))
            samples = [sample for sample, ok in zip(samples, works) if not ok]
    return [f"{center} {ident} {chart.name} ({chart.pdf})" for center, ident, chart in samples]
