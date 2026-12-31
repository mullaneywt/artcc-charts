"""The areas of the centers, and the places of their airports, for the aircraft in the airport row."""

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from artcc_charts import __main__ as cli
from artcc_charts import boundaries, render

from . import sample
from .test_build import load

SQUARE = [(41.0, -109.0), (41.0, -104.0), (37.0, -104.0), (37.0, -109.0)]
PLACES = {"DEN": [39.8617, -104.6732], "COS": [38.8058, -104.7008], "AKO": [40.1756, -103.222], "9V5": [42.7375, -102.4447]}


class BoundariesTest(unittest.TestCase):
    """Reading the FAA's boundaries, and what the site gets from them."""

    def setUp(self):
        """Make a folder with the made-up files."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.files = sample.write(self.folder / "faa")

    def rewrite(self, old, new):
        """Replace some text in the boundary file."""
        self.assertIn(old, sample.BOUNDARIES)
        with zipfile.ZipFile(self.files["boundaries"], "w") as archive:
            archive.writestr("ARB_SEG.csv", sample.BOUNDARIES.replace(old, new))

    def test_outlines(self):
        """Points are put in order, equal outlines count once, and one across 180 degrees stays in one piece."""
        self.assertEqual(boundaries.read_boundaries(self.files["boundaries"]), {
            "ZDV": [SQUARE],
            "ZAN": [[(70.0, -140.0), (50.0, -140.0), (50.0, -190.0), (70.0, -190.0)]],
        })

    def test_inside(self):
        """A place is found inside or outside, also on the other side of 180 degrees."""
        areas = boundaries.read_boundaries(self.files["boundaries"])
        for center, place, expected in (("ZDV", (39.9, -104.7), True), ("ZDV", (39.9, -103.9), False), ("ZDV", (41.1, -105), False),
                                        ("ZAN", (61, -150), True), ("ZAN", (55, 175), True), ("ZAN", (55, 165), False)):
            with self.subTest(center=center, place=place):
                self.assertEqual(boundaries.is_inside(place, areas[center]), expected)

    def test_a_boundary_with_far_too_many_points_is_refused(self):
        """Working through such a file would hold up the build for minutes."""
        rows = "".join(f'"ZDV","LOW","ARTCC","{i}","{40 + i % 2}","-105"\n' for i in range(boundaries.MAX_POINTS + 1))
        with zipfile.ZipFile(self.files["boundaries"], "w") as archive:
            archive.writestr("ARB_SEG.csv", sample.BOUNDARIES + rows)
        with self.assertRaisesRegex(RuntimeError, "far more than ever"):
            boundaries.read_boundaries(self.files["boundaries"])

    def test_airports_in_the_area_of_another_center_are_counted(self):
        """The checks use this to notice two centers that were swapped. Airports in no area at all do not count."""
        data = load(self.files)
        boundaries.add_boundaries(data, self.files["boundaries"], self.files["airports"])
        self.assertEqual(data.in_other_areas, {"ZAN": 0, "ZDV": 0})
        data.centers["ZDV"], data.centers["ZAN"] = data.centers["ZAN"], data.centers["ZDV"]
        boundaries.add_boundaries(data, self.files["boundaries"], self.files["airports"])
        self.assertEqual(data.in_other_areas, {"ZAN": 2, "ZDV": 1})  # DEN and COS, and ANC

    def test_data_file(self):
        """A center's data file has its area, where its airports are and which are outside. One without a boundary has null."""
        data = load(self.files)
        cli.read_areas(data, self.files["boundaries"], self.files["airports"])
        render.write_site(data, self.folder / "site")
        for center, expected in (("ZDV", {"areas": [[list(point) for point in SQUARE]],
                                          "places": PLACES, "outside": ["AKO", "9V5"]}), ("ZOB", None)):
            line = (self.folder / "site" / "data" / f"{center}.js").read_text(encoding="utf-8").splitlines()[3]
            self.assertEqual(json.loads(line.partition(f".{center}=")[2].rstrip(";")), expected)

    def test_airports_on_the_map(self):
        """data/map.js has where the airports of the site are, in the order that map.js reads them."""
        data = load(self.files)
        cli.read_areas(data, self.files["boundaries"], self.files["airports"])
        render.write_site(data, self.folder / "site")
        line = (self.folder / "site" / "data" / "map.js").read_text(encoding="utf-8").splitlines()[2]
        places = json.loads(line.removeprefix("window.AIRPORT_PLACES=").rstrip(";"))
        self.assertIn(["DEN", "KDEN", "DENVER INTL", *PLACES["DEN"], "ZDV", "DENVER, CO"], places)

    def test_site_is_built_without_boundaries(self):
        """A missing or changed file only leaves a note, because the charts do not depend on it."""
        for old, new, message in (("LAT_DECIMAL", "LATITUDE", "no longer has columns: LAT_DECIMAL"),
                                  ('"41","-104"', '"41N","-104"', "cannot be read"), ('"41","-104"', '"91","-104"', "cannot be read"),
                                  ('"20"', '"b"', "without an order"), ('"ZAN","LOW","ARTCC","40"', '"ZAN","HIGH","ARTCC","40"', "only 1 points")):
            with self.subTest(new=new):
                self.rewrite(old, new)
                data, log = load(self.files), io.StringIO()
                with contextlib.redirect_stdout(log):
                    cli.read_areas(data, self.files["boundaries"], self.files["airports"])
                self.assertIn(message, log.getvalue())
                self.assertEqual(data.boundaries, {})
        data = load(self.files)
        cli.read_areas(data, None, self.files["airports"])
        self.assertEqual(data.boundaries, {})


if __name__ == "__main__":
    unittest.main()
