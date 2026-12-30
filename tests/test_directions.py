"""The directions of arrivals and departures, such as NE for an arrival that comes from the northeast."""

import contextlib
import io
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from artcc_charts import __main__ as cli
from artcc_charts import directions, parse, render

from . import sample

DEN = (39.86, -104.67)


def around(degrees_north: float, degrees_east: float) -> tuple[float, float]:
    """Return a place this far from DEN. One degree north is 60 NM, and one degree east there is 46 NM."""
    return DEN[0] + degrees_north, DEN[1] + degrees_east


class MeasureTest(unittest.TestCase):
    """Which direction some routes have."""

    def side(self, *routes) -> str:
        """Return the direction of routes that are written as places."""
        places, named = {}, []
        for number, route in enumerate(routes):
            points = [(f"P{number}{at}", "") for at, _ in enumerate(route)]
            places.update({point: [place] for point, place in zip(points, route)})
            named.append(points)
        return directions.direction_of(DEN, named, places)

    def test_every_side(self):
        """A route straight out has the direction it leads to."""
        for (north, east), side in zip([(1, 0), (1, 1.3), (0, 1.3), (-1, 1.3), (-1, 0), (-1, -1.3), (0, -1.3), (1, -1.3)],
                                       directions.COMPASS):
            self.assertEqual(self.side([around(north / 10, east / 10), around(north, east)]), side)

    def test_direction_counts_at_the_circle(self):
        """What a route does near the airport, or far away, does not matter."""
        self.assertEqual(self.side([around(-0.2, 0), around(0, 0.5), around(0, 1.5), around(5, 1.5)]), "E")

    def test_no_guess(self):
        """Without routes, close to the airport, on several sides, or with a bend outside the circle there is none."""
        self.assertEqual(self.side(), "")
        self.assertEqual(self.side([around(0.3, 0)]), "")
        self.assertEqual(self.side([around(1, 0)], [around(-1, 0)]), "")
        self.assertEqual(self.side([around(1, 0)], [around(0, 1.3)]), "")
        self.assertEqual(self.side([around(0.7, 0), around(0.7, 5)]), "N")  # bends, but not that far
        self.assertEqual(self.side([around(0.67, 0), around(-0.6, 1.2)]), "")

    def test_a_point_in_the_wrong_place(self):
        """A point that the FAA places across the country is left out, at the start of a route and later on."""
        self.assertEqual(self.side([around(0, 40), around(1, 0)]), "N")
        self.assertEqual(self.side([around(0.1, 0), around(0, 40), around(1, 0)]), "N")

    def test_short_routes(self):
        """A route that ends early can show that there is no single side. One that ends at the airport cannot."""
        self.assertEqual(self.side([around(1, 0)], [around(0, 0.4)]), "")
        self.assertEqual(self.side([around(1, 0)], [around(0, 0.1)]), "N")

    def test_sides_around_north(self):
        """350 and 10 degrees are 20 apart, with north in the middle."""
        middle, spread = directions.middle_and_spread([350, 10])
        self.assertEqual((round(middle) % 360, round(spread)), (0, 20))
        self.assertEqual(directions.middle_and_spread([90, 90]), (90, 0))

    def test_across_the_date_line(self):
        """A leg from 179.9 east to 179 west is short, and leads east."""
        place = directions.crossing((52.0, 179.5), [(52.0, 179.9), (52.0, -179.0)], 40)
        self.assertAlmostEqual(directions.distance((52.0, 179.5), place), 40, delta=0.1)
        self.assertAlmostEqual(directions.bearing((52.0, 179.5), place), 90, delta=2)


class FilesTest(unittest.TestCase):
    """Reading the FAA's files, and what reaches the site."""

    def setUp(self):
        """Write the made-up files."""
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.files = sample.write(self.folder)
        self.data = parse.sort_airports_into_centers(
            parse.read_index(self.files["metafile"]), *parse.read_airports(self.files["airports"]),
            parse.read_airspace_classes(self.files["airspace"]), {})

    def found(self) -> tuple[dict[str, str], str]:
        """Add the directions, and return those at DEN by chart, and what was printed."""
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            cli.read_map_points(self.data, self.files.get("navaids"), self.files.get("fixes"))
            cli.read_directions(self.data, self.files)
        den = next(airport for airport in self.data.centers["ZDV"] if airport.ident == "DEN")
        return {chart.name: chart.direction for chart in den.charts if chart.direction}, log.getvalue()

    def test_directions_in_the_data_file(self):
        """Arrivals show where they come from, departures where they go, on every page. Other charts stay as they were."""
        expected = {"AALLE FOUR (RNAV)": "NE", "AALLE FOUR (RNAV), CONT.1": "NE", "PLAINS TWO": "E"}
        self.assertEqual(self.found(), (expected, ""))
        render.write_site(self.data, self.folder / "site")
        line = (self.folder / "site" / "data" / "ZDV.js").read_text(encoding="utf-8").splitlines()[0]
        charts = json.loads(line.partition(".ZDV=")[2].rstrip(";"))["DEN"]["charts"]
        self.assertEqual({chart[1]: chart[3] for chart in charts if len(chart) > 3 and chart[3]}, expected)
        self.assertEqual({chart[1]: chart[4] for chart in charts if len(chart) > 4}, {"PLAINS TWO": "PLAIN2"})
        self.assertTrue(all(len(chart) in (3, 4, 5) for chart in charts))

    def test_routes_of_other_airports_do_not_count(self):
        """A body that serves other airports is left out."""
        procedure = directions.read_procedures(self.files["arrivals"], "star")["AALLE4"]
        self.assertEqual(procedure.routes_for("DEN"), [[("CRUNK", ""), ("AALLE", "")]])
        self.assertEqual(procedure.routes_for("COS"), [])

    def test_far_too_many_routes_are_refused(self):
        """A small file can describe more combinations of routes than a computer can work through."""
        bodies = "".join(f'"AALLE.AALLE4","BODY","B{i}",1,"",{n},"{point}","WP",""\n'
                         for i in range(20) for n, point in ((10, "AALLE"), (20, "CRUNK")))
        branches = "".join(f'"AALLE.AALLE4","TRANSITION","T{i}",1,"T{i}",10,"AALLE","WP",""\n' for i in range(20))
        with zipfile.ZipFile(self.files["arrivals"], "w") as archive:
            archive.writestr("STAR_RTE.csv", sample.ARRIVALS + bodies + branches)
        found, log = self.found()
        self.assertEqual(found, {})
        self.assertIn("far more routes or points for AALLE4", log)

    def test_far_too_many_points_with_one_name_are_refused(self):
        """Each point of a route is compared with every place of that name."""
        fixes = [parse.Fix("AALLE", 40, -104, "ZDV")] * (directions.MAX_SAME_NAME + 1)
        with self.assertRaisesRegex(RuntimeError, "called AALLE"):
            directions.point_places(fixes, [])

    def test_site_is_built_without_directions(self):
        """A file that is gone or changed only leaves a note, because the charts do not depend on it."""
        with zipfile.ZipFile(self.files["arrivals"], "w") as archive:
            archive.writestr("STAR_RTE.csv", sample.ARRIVALS.replace("POINT_SEQ", "POINT_NUMBER"))
        found, log = self.found()
        self.assertEqual(found, {})
        self.assertIn("no longer has columns: POINT_SEQ", log)
        del self.files["departures"]
        self.assertIn("without departures", self.found()[1])
        self.data.fixes, self.files["departures"] = [], self.files["arrivals"]
        del self.files["fixes"]
        self.assertIn("without fixes", self.found()[1])


class PageTest(unittest.TestCase):
    """The browser code, which knows the same directions."""

    def test_page_has_words_for_every_direction(self):
        """app.js shows a direction only if it has words for it."""
        script = (render.HERE / "static" / "app.js").read_text(encoding="utf-8")
        sides = re.search(r"const SIDES = \{(.*?)\}", script).group(1)
        self.assertEqual(re.findall(r"(\w+):", sides), directions.COMPASS)


if __name__ == "__main__":
    unittest.main()
