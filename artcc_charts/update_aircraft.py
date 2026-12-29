"""Make aircraft.csv again from the FAA's own files, after the FAA publishes a new edition.

This is not part of the build. Run it by hand, about once a year, and look at what changed before committing:

    pip install pdfplumber openpyxl
    python -m artcc_charts.update_aircraft order.pdf aircraft_data.xlsx
    git diff aircraft.csv

The two files, which you download yourself (MAINTAINING.md has the addresses):

    order.pdf            FAA Order JO 7360.1, Aircraft Type Designators. Its Appendix A lists every type code
    aircraft_data.xlsx   The FAA's Aircraft Characteristics Database: approach categories, sizes and weights,
                         for the types that fly most in the US

Lines changed by hand in aircraft.csv are lost, so make them again if the FAA's files still lack them.
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

from .aircraft import COLUMNS, read_aircraft

ROOT = Path(__file__).resolve().parent.parent
# The number and type of the engines and the weight class, such as 2J/L or 1P/S+. Every line of Appendix A has one.
ENGINES = re.compile(r"(\d*)C?([CEJPRT])/([JHLS]\+?)?")
ENGINE_NAMES = {"E": "Electric", "J": "Jet", "P": "Piston", "R": "Rocket", "T": "Turboprop"}
WEIGHT_NAMES = {"J": "Super", "H": "Heavy", "L": "Large", "S": "Small", "S+": "Small+"}
KINDS = {"@Fixed-wing": "Fixed-wing amphibian", "$Fixed-wing": "Fixed-wing seaplane"}
# Makers' names in capitals that are abbreviations although they are long, and words although they are short.
ABBREVIATIONS = {"CASA", "EADS", "SOCATA", "HESA", "SIAI", "SEPECAT"}
SHORT_WORDS = {"ACE", "AIR", "CAP", "CUB", "DE", "DI", "EST", "FLY", "LET", "MAD", "MIL", "NEW", "ONE", "SKY", "SUD", "VAN", "WET", "S"}
MAX_OFFSET = 3  # points that a type code may be from the middle of its models. Lines are about 9 points apart


def _by_line(words: list[dict]) -> list[tuple[float, list[dict]]]:
    """Sort the words of a page into lines, each as its height on the page and its words from left to right."""
    lines: list[tuple[float, list[dict]]] = []
    for word in sorted(words, key=lambda word: word["top"]):
        if lines and abs(lines[-1][0] - word["top"]) < 3:
            lines[-1][1].append(word)
        else:
            lines.append((word["top"], [word]))
    return [(top, sorted(line, key=lambda word: word["x0"])) for top, line in lines]


def _clean_name(text: str) -> str:
    """Turn 'BOEING, 737-800' into 'Boeing 737-800', and 'AERO (1), L-26' into 'Aero L-26'."""
    text = re.sub(r"^\(any manufacturer\),? ", ",", text)
    maker, _, model = re.sub(r"^([A-Z -]+)\.", r"\1,", text).partition(",")  # the FAA types a few with a full stop
    maker = re.sub(r" *\(\d+\) *", "", maker).strip()
    # The FAA writes makers in capitals. Short ones are mostly abbreviations, such as ATR, and stay that way.
    maker = re.sub(r"[^\W\d_]+", lambda word: word[0] if (len(word[0]) <= 3 or word[0] in ABBREVIATIONS)
                   and word[0] not in SHORT_WORDS else word[0].capitalize(), maker)
    if model.strip().upper().startswith(f"{maker.upper()}-"):
        maker = ""  # ATR-72 is made by ATR
    return re.sub(r"\s+", " ", f"{maker} {model.strip()}").replace("Mcdonnell", "McDonnell").replace(";", ",").strip()


def _read_page(page) -> list[dict[str, str]]:
    """Read the aircraft on one page of Appendix A.

    The type code stands beside the middle of the list of its models, with nothing drawn between two aircraft.
    So each aircraft gets the next models from the top of which the code is exactly in the middle.
    """
    words = page.extract_words(x_tolerance=1.5)
    heading = next(word for word in words if word["text"].startswith("MANUFACTURER"))
    # The heading has up to six lines, of which the last is Class or the one with MANUFACTURER.
    columns = {word["text"]: (word["x0"] + word["x1"]) / 2 for word in words
               if word["text"] in ("CWT", "SRS", "LAHSO") and abs(word["top"] - heading["top"]) < 5}
    last = max(word["bottom"] for word in words if word["text"] in ("Class", "Weight", "WTC", "Designator")
               and abs(word["top"] - heading["top"]) < 40)
    body = [word for word in words if word["top"] > last - 1 and word["bottom"] < page.height - 45]
    split = heading["x0"] - 4
    models = [(top, " ".join(word["text"] for word in line)) for top, line in _by_line([w for w in body if w["x0"] >= split])]
    found, start = [], 0
    for top, line in _by_line([word for word in body if word["x0"] < split]):
        texts = [word["text"] for word in line]
        engines = next((match for text in texts if (match := ENGINES.fullmatch(text))), None)
        if re.fullmatch(r"A-\d+", " ".join(texts)):
            continue  # the page number
        # Only the codes for any balloon, glider and so on (BALL, GLID, ZZZZ) have nothing beside them.
        if not engines and len(texts) > 1:
            raise RuntimeError(f"page {page.page_number}: cannot read {' '.join(texts)!r}")
        end = min(range(start + 1, len(models) + 1), key=lambda end: abs((models[start][0] + models[end - 1][0]) / 2 - top),
                  default=start)
        if end == start or abs((models[start][0] + models[end - 1][0]) / 2 - top) > MAX_OFFSET:
            raise RuntimeError(f"page {page.page_number}: no models beside {texts[0]}")
        at = texts.index(engines[0]) if engines else 0
        count, engine, weight = engines.groups() if engines else ("", "", "")
        kind = " ".join(texts[1:at])
        row = {"code": texts[0].rstrip("*"), "names": [_clean_name(name) for _, name in models[start:end]],
               "kind": KINDS.get(kind, kind), "engines": count,
               "engine": "Turboshaft" if engine == "T" and kind == "Helicopter" else ENGINE_NAMES.get(engine, ""),
               "weight_class": WEIGHT_NAMES.get(weight, ""), "icao_wake": "", "cwt": "", "same_runway": "", "lahso": ""}
        for word in line[at + 1:]:
            middle = (word["x0"] + word["x1"]) / 2
            nearest = min(columns, key=lambda name: abs(columns[name] - middle))
            if middle < columns["CWT"] - 15:
                row["icao_wake"] += word["text"]
            else:
                row[{"CWT": "cwt", "SRS": "same_runway", "LAHSO": "lahso"}[nearest]] = word["text"]
        found.append(row)
        start = end
    if start != len(models):
        raise RuntimeError(f"page {page.page_number}: no type code beside {models[start][1]!r}")
    return found


def read_order(path: Path) -> dict[str, dict]:
    """Read Appendix A of JO 7360.1: every type code, with its models and categories."""
    import pdfplumber  # only this command needs it, so it is not in requirements.txt

    found: dict[str, dict] = {}
    with pdfplumber.open(path) as order:
        for page in order.pages:
            start = "\n".join((page.extract_text() or "").split("\n")[:3])
            if "Appendix B" in start and found:
                break
            if "Appendix A" in start:
                for row in _read_page(page):
                    # A long list of models goes on on the next page, with the code there again.
                    if row["code"] in found:
                        found[row["code"]]["names"] += row["names"]
                    else:
                        found[row["code"]] = row
            page.close()  # gives back the memory
    return found


def add_characteristics(aircraft: dict[str, dict], path: Path) -> None:
    """Add the approach categories, sizes, weights and numbers of flights from the FAA's spreadsheet."""
    import openpyxl

    rows = openpyxl.load_workbook(path, data_only=True)["ACD_Data"].iter_rows(values_only=True)
    names = next(rows)
    for values in rows:
        row = {name: "" if value is None or str(value).strip() in ("N/A", "TBD") else value for name, value in zip(names, values)}
        one = aircraft.get(str(row["FAA_Designator"]).strip())
        if not one:
            continue
        name = re.sub(r"\s+", " ", str(row["Model_FAA"]).replace(" ;", ",").replace(";", ",")).strip()
        one["names"].insert(0, name[0].upper() + name[1:])  # the most usual name
        one["approach"] = row["AAC"]
        numbers = {"approach_knots": row["Approach_Speed_knot"], "length_ft": row["Length_ft"], "takeoff_lb": row["MTOW_lb"],
                   "wingspan_ft": row["Wingspan_ft_with_winglets_sharklets"] or row["Wingspan_ft_without_winglets_sharklets"],
                   "flights": next((value for name, value in row.items() if name and str(name).startswith("TMFS_Operations")), "")}
        for column, value in numbers.items():
            if isinstance(value, (int, float)):
                one[column] = round(value, 1) if column in ("wingspan_ft", "length_ft") else round(value)


def main() -> None:
    """Read both files and write aircraft.csv."""
    parser = argparse.ArgumentParser(description="Make aircraft.csv from the FAA's files")
    parser.add_argument("order", type=Path, help="the PDF of FAA Order JO 7360.1")
    parser.add_argument("characteristics", type=Path, help="the FAA's Aircraft Characteristics Database, .xlsx")
    args = parser.parse_args()
    aircraft = read_order(args.order)
    add_characteristics(aircraft, args.characteristics)
    target = ROOT / "aircraft.csv"
    with target.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, restval="", lineterminator="\n")
        writer.writeheader()
        for _, row in sorted(aircraft.items()):
            # The same name spelled with other punctuation is left out: A320 and A-320.
            different = {re.sub(r"[^A-Z0-9]", "", name.upper()): name for name in reversed(row["names"])}
            writer.writerow({**row, "names": ";".join(reversed(different.values()))})
    print(f"Wrote {len(read_aircraft(target))} aircraft to {target.name}. Now look at: git diff {target.name}")


if __name__ == "__main__":
    main()
