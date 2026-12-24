"""Command line: python -m artcc_charts [--force] [--cycle next]

main(), at the end of this file, runs a build from start to finish:

    1. Read the options, and refuse to write over a folder that is not ours
    2. Stop if the site already has the current FAA cycle
    3. Download the FAA's files and read them
    4. Check the result, and stop if it looks wrong
    5. With --offline, download the chart PDFs
    6. Write the new site beside the old one, then swap them

The functions above it protect the files on disk. While a build runs there can be three
folders: site (the good one), site.new (being written) and site.old (the previous one, for the
moment of the swap). Whatever goes wrong, one complete site is left.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import offline
from .checks import find_broken_charts, find_problems
from .config import CENTERS, CENTERS_PER_BROKEN_CHART, DEFAULT_CENTER, SINGLE_CENTER_SITES
from .cycle import Cycle
from .fetch import fetch_cycle
from .parse import (PDF_NAME, sort_airports_into_centers, read_airports, read_airspace_classes,
                    read_index, read_overrides)
from .render import OTHER_PAGES, write_site

# The repository folder.
ROOT = Path(__file__).resolve().parent.parent
# The entry of build.json that lists every file of the site. See mark_site_files.
MANIFEST_KEY = "files"
# Files that macOS and Windows add on their own to a folder that someone has looked into. They are
# nobody's work, so they do not make a folder one that must be kept, and they go when it is replaced.
OS_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


# build.json records the cycle and each center's counts. Once all files are in place,
# mark_site_files adds their names so a later build can protect files added by the user.
def load_previous(out: Path) -> dict | None:
    """Read the summary of the site already in the output folder, if there is a usable one."""
    try:
        summary = json.loads((out / "build.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:  # damaged
        summary = None
    if isinstance(summary, dict) and {"cycle", "centers"} <= summary.keys():
        return summary
    print(f"Note: {out / 'build.json'} is damaged, so this build is not compared with the last one")
    return None


def site_entries(folder: Path) -> set[str]:
    """List all files and folders in a site, including empty folders, but not what the system added."""
    entries = set()
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError("a site contains a link or special file")
            if path.is_file() and path.name in OS_FILES:
                continue
            name = path.relative_to(folder).as_posix()
            if path.is_dir():
                entries.add(name + "/")
                pending.append(path)
            else:
                entries.add(name)
    return entries


def mark_site_files(folder: Path) -> None:
    """Record what a finished build wrote, so later builds can spot added files."""
    summary = load_previous(folder)
    summary[MANIFEST_KEY] = sorted(site_entries(folder) - {"build.json"})
    (folder / "build.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def is_dev_placeholder(folder: Path) -> bool:
    """Recognize the page the publish job writes when its dev preview fails."""
    try:
        return site_entries(folder) == {"index.html"} and (folder / "index.html").read_text(
            encoding="utf-8").strip() == (
                "<!DOCTYPE html><title>Dev copy</title><p>The dev branch does not build at the moment.")
    except (OSError, ValueError):
        return False


def legacy_site_entries(folder: Path, summary: dict | None, entries: set[str]) -> set[str] | None:
    """Recognize files written by older builds, which did not record a manifest."""
    # The publish job puts only the summary of the site that is online here before a build.
    if entries == {"build.json"}:
        return entries
    try:
        text = (folder / "data" / "site.js").read_text(encoding="utf-8")
        if not text.startswith("window.SITE="):
            return None
        try:
            site = json.loads(text[len("window.SITE="):].strip().removesuffix(";"))
        except ValueError:
            # An interrupted write may have left this file incomplete, before build.json exists.
            if summary is not None:
                return None
            site = {"centers": CENTERS}
        if not isinstance(site, dict):
            return None
        centers = (summary or {}).get("centers", site.get("centers", {}))
        if not isinstance(centers, dict) or not centers.keys() <= CENTERS.keys():
            return None
        allowed = {"data/", "data/site.js", "data/airports.js", "index.html", *OTHER_PAGES}
        if summary:
            allowed.add("build.json")
        allowed.update(path.name for path in (ROOT / "artcc_charts" / "static").iterdir() if path.is_file())
        for center in centers:
            allowed.update((f"{center}.html", f"data/{center}.js"))
        if (summary and "offline" in summary) or "faa" in site:
            allowed.add("charts/")
            for center in centers:
                path = folder / "data" / f"{center}.js"
                if not path.exists():
                    continue  # a build that stopped partway may have no charts yet
                prefix = f"(window.CHARTS=window.CHARTS||{{}}).{center}="
                contents = path.read_text(encoding="utf-8")
                if not contents.startswith(prefix):
                    return None
                airports = json.loads(contents[len(prefix):].strip().removesuffix(";"))
                for airport in airports.values():
                    for chart in airport["charts"]:
                        pdf = chart[2]
                        if not isinstance(pdf, str) or not PDF_NAME.fullmatch(pdf):
                            return None
                        allowed.add(f"charts/{pdf}")
        # Single-center sites and the dev preview are sites in their own right.
        subfolders = [code.lower() for code in SINGLE_CENTER_SITES if code in centers] \
            if len(centers) == len(CENTERS) and "faa" not in site else []
        if "dev/" in entries:
            subfolders.append("dev")
        for name in subfolders:
            sub = folder / name
            if not sub.is_dir() or sub.is_symlink():
                continue
            if not (is_safe_to_replace(sub) or name == "dev" and is_dev_placeholder(sub)):
                return None
            allowed.add(f"{name}/")
            allowed.update(f"{name}/{entry}" for entry in site_entries(sub))
        return allowed
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def is_safe_to_replace(folder: Path) -> bool:
    """True if replacing this folder would remove only files written by this script."""
    if folder.is_symlink():
        return False
    if not folder.exists():
        return True
    if not folder.is_dir():
        return False
    if not any(folder.iterdir()):
        return True
    try:
        entries = site_entries(folder)
    except (OSError, ValueError):
        return False
    damaged = False
    try:
        summary = json.loads((folder / "build.json").read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not {"cycle", "centers"} <= summary.keys():
            return False
    except FileNotFoundError:
        summary = None  # a build that stopped partway has no build.json yet
    except ValueError:
        # A summary that was cut short says nothing, so the other files are checked as for a build
        # that stopped partway. Refusing here would stop every later build.
        summary, damaged = None, True
    except OSError:
        return False
    if summary and MANIFEST_KEY in summary:
        listed = summary[MANIFEST_KEY]
        if not isinstance(listed, list) or not all(
                isinstance(name, str) and name and name != "build.json"
                and all(part not in ("", ".", "..") for part in name.rstrip("/").split("/"))
                and "\\" not in name for name in listed):
            return False
        allowed = set(listed) | {"build.json"}
        # Publishing adds the dev preview after the main site's own build is finished.
        dev = folder / "dev"
        if "dev/" in entries and "dev/" not in allowed and dev.is_dir() and (
                is_safe_to_replace(dev) or is_dev_placeholder(dev)):
            allowed.add("dev/")
            allowed.update(f"dev/{entry}" for entry in site_entries(dev))
        return entries <= allowed
    allowed = legacy_site_entries(folder, summary, entries)
    return allowed is not None and entries <= allowed | ({"build.json"} if damaged else set())


def find_unsafe_folders(out: Path) -> list[Path]:
    """List the folders a build would replace or delete that this script did not write."""
    beside = [out.with_name(out.name + ending) for ending in (".new", ".old")]
    return [folder for folder in (out, *beside) if not is_safe_to_replace(folder)]


def clear_old_cycles(cache: Path, keep: set[str]) -> None:
    """Delete the FAA files of other cycles, and leave anything else in the cache folder alone."""
    for folder in cache.iterdir():
        # Only folders that are named like a cycle and hold the FAA's index.
        if re.fullmatch(r"\d{4}", folder.name) and folder.name not in keep and (folder / "metafile.xml").is_file():
            shutil.rmtree(folder)


def restore_interrupted_swap(out: Path) -> None:
    """Put the old site back if an earlier run stopped between the two renames in replace_site."""
    old = out.with_name(out.name + ".old")
    if not out.exists() and load_previous(old):
        rename(old, out)


def rename(source: Path, target: Path) -> None:
    """Rename a folder, waiting a little in case Windows has a file in it open."""
    # Seconds to wait after each failed try. None marks the last try, which gives up.
    for wait in (0.5, 1, 2, None):
        try:
            source.rename(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def replace_site(new: Path, out: Path) -> None:
    """Replace the old site only once the new one is complete, and put it back if that fails."""
    old = out.with_name(out.name + ".old")
    if out.exists():
        # Only while the site itself is in place, because this could be the last good copy.
        shutil.rmtree(old, ignore_errors=True)
        rename(out, old)
    try:
        rename(new, out)
    except OSError:
        restore_interrupted_swap(out)
        raise
    shutil.rmtree(old, ignore_errors=True)


def main() -> int:
    """Build the site if there is a new cycle, and return the exit code: 0 for success, 1 for failure."""
    # ---- 1. Options ----
    # To add one, add it here, use it below as args.name, and describe it in BUILDING.md.
    parser = argparse.ArgumentParser(prog="artcc_charts", description=(
        "Build the charts site for the current FAA cycle. Safe to run every day: "
        "it does nothing if the site is already up to date."))
    parser.add_argument("--cycle", choices=["current", "next"], default="current",
                        help="'next' builds ahead of time, to preview the coming cycle")
    parser.add_argument("--out", type=Path, help="where to write the site (default: site, or offline with --offline)")
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="where to keep FAA files")
    parser.add_argument("--force", action="store_true", help="rebuild even if up to date")
    parser.add_argument("--centers", type=lambda text: text.upper().split(","), help="build only these, for example ZDV or ZDV,ZLC (default: all, or ZDV with --offline)")
    parser.add_argument("--offline", action="store_true",
                        help="also save the charts, to use without a network. One center is 120 to 290 MB")
    parser.add_argument("--every-chart", action="store_true",
                        help="with --offline, download unchanged charts too, for the new dates on them")
    args = parser.parse_args()
    if args.every_chart and not args.offline:
        parser.error("--every-chart only works with --offline")
    # Fill in the defaults that depend on --offline.
    args.centers = args.centers or ([DEFAULT_CENTER] if args.offline else list(CENTERS))
    args.out = args.out or ROOT / ("offline" if args.offline else "site")
    unknown = set(args.centers) - set(CENTERS)
    if unknown:
        parser.error(f"unknown center: {', '.join(sorted(unknown))}")
    args.out = args.out.resolve()
    blocked = find_unsafe_folders(args.out)
    if blocked:
        parser.error(f"{', '.join(map(str, blocked))} holds files that this script did not write, and building "
                     "would delete them. Choose a new or empty folder for --out.")

    # ---- 2. Is there anything to do? ----
    cycle = Cycle.current()
    if args.cycle == "next":
        cycle = cycle.next
    try:
        restore_interrupted_swap(args.out)
    except OSError as error:
        print(f"FAILED: {error}\nClose any open files from {args.out}.old and run this again.", file=sys.stderr)
        return 1
    previous = load_previous(args.out)
    # True if the site in the output folder is what this run would build: the same cycle, the same
    # centers and the same kind, offline or not. --force always counts as different.
    already_built = bool(previous) and previous["cycle"] == cycle.id and not args.force \
        and set(previous["centers"]) == set(args.centers) and ("offline" in previous) == args.offline
    if already_built and not args.offline:  # an offline copy first looks for corrected charts
        print(f"Cycle {cycle.id} is already built. Nothing to do.")
        return 0

    # ---- 3. Download and read the FAA's files ----
    print(f"Building cycle {cycle.id}, effective {cycle.start:%Y-%m-%d %H:%MZ}")
    try:
        files = fetch_cycle(cycle, args.cache)
        # read_airports returns two things, and the * passes them on as two arguments.
        data = sort_airports_into_centers(
            read_index(files["metafile"]),
            *read_airports(files["airports"]),
            read_airspace_classes(files["airspace"]),
            read_overrides(ROOT / "overrides.csv"),
        )
        # Everything is read, and then only the centers asked for are kept.
        data.centers = {c: a for c, a in data.centers.items() if c in args.centers}
    except RuntimeError as error:
        print(f"FAILED: {error}\nThe existing site was left as it is.", file=sys.stderr)
        return 1

    # Things worth knowing that do not stop the build. The GitHub run's log shows them too.
    for code, count in data.unknown_types.items():
        print(f"Note: unknown FAA chart type {code!r} on {count} charts, shown under Other")
    for ident, center in data.unplaced:
        print(f"Note: {ident} left out, no matching center (FAA says {center or 'nothing'})")
    for ident in data.unused_overrides:
        print(f"Note: overrides.csv moves {ident}, but the FAA lists no charts there. Use the FAA identifier, such as DEN")
    print(f"{len(data.excluded)} airports left out because they are not under an ARTCC")

    # ---- 4. Checks ----
    found = find_problems(data, cycle, previous)
    if not found and not args.offline:  # an offline copy downloads them all instead
        broken = [f"chart does not open: {name}" for name in find_broken_charts(data)]
        if len(broken) > len(data.centers) // CENTERS_PER_BROKEN_CHART:
            found = broken
        else:
            for text in broken:
                print(f"Note: {text!r}")  # !r keeps text from the FAA on one line of the log
    if found:
        print("FAILED checks:", *found, sep="\n  ", file=sys.stderr)
        print("The existing site was left as it is.", file=sys.stderr)
        return 1

    # ---- 5. The chart PDFs, only for an offline copy ----
    saved = None
    if args.offline:
        try:
            saved = offline.collect_charts(data, cycle, previous, args.out, args.cache, args.every_chart)
        except RuntimeError as error:
            print(f"FAILED: {error}\nThe existing copy was left as it is. Run this again to carry on.",
                  file=sys.stderr)
            return 1
        for name in saved.missing:
            print(f"Note: {name} is not on the FAA's server, so it was not saved")
        # Same cycle, no new charts and the same list of old and missing ones: leave the folder alone.
        if already_built and not saved.downloaded and saved.summary == previous["offline"]:
            print(f"The offline copy of cycle {cycle.id} is up to date. Nothing to do.")
            return 0

    # ---- 6. Write the new site, then swap it in ----
    new = args.out.with_name(args.out.name + ".new")
    try:
        # Clear away what a run that stopped partway may have left.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        shutil.rmtree(new, ignore_errors=True)
        write_site(data, new, saved)
        if saved:
            offline.copy_charts_into_site(saved, new)
        if not is_safe_to_replace(new):
            raise OSError(f"{new} contains files this script did not write")
        mark_site_files(new)
        # A file may have been added to an old site while this build was running.
        if blocked := find_unsafe_folders(args.out):
            raise OSError(f"{', '.join(map(str, blocked))} now contains files this script did not write")
        replace_site(new, args.out)
    except OSError as error:
        print(f"FAILED: {error}\nThe existing copy was kept. If a file or folder in it is open, close it "
              "and run this again.", file=sys.stderr)
        return 1
    if saved:
        # The charts are in the finished copy now, so the ones in the cache are spare.
        shutil.rmtree(args.cache / cycle.id / offline.FOLDER, ignore_errors=True)
    # Both, because with "--cycle next" the cycle just built is not the current one.
    clear_old_cycles(args.cache, {cycle.id, Cycle.current().id})

    airports = sum(len(a) for a in data.centers.values())
    charts = sum(len(a.charts) for group in data.centers.values() for a in group)
    print(f"Done: {charts} charts at {airports} airports in {len(data.centers)} centers, in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
