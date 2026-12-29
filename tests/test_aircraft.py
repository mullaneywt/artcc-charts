"""The list of aircraft behind the tools, and the files that the tools load."""

import re
import tempfile
import unittest
from pathlib import Path

from artcc_charts import __main__ as cli
from artcc_charts.aircraft import COLUMNS, read_aircraft, read_photos

STATIC = cli.ROOT / "artcc_charts" / "static"
# A good line, which the tests spoil one part at a time.
LINE = "B738,Boeing 737-800;Boeing 737-800 BBJ2,Fixed-wing,2,Jet,Large,Medium,F,III,8,D,144,117.4,129.5,174200,2484764"


class AircraftTest(unittest.TestCase):
    """Reading aircraft.csv."""

    def read(self, *lines):
        """Read a file with these lines below the first one."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "aircraft.csv"
            path.write_text("\n".join([",".join(COLUMNS), *lines]) + "\n", encoding="utf-8")
            return read_aircraft(path)

    def test_reads_a_line(self):
        """Names become a list, numbers become numbers, and an empty number is 0."""
        self.assertEqual(self.read(LINE.replace(",117.4,", ",,")), [[
            "B738", ["Boeing 737-800", "Boeing 737-800 BBJ2"], "Fixed-wing", 2, "Jet", "Large", "Medium", "F", "III", "8",
            "D", 144, 0, 129.5, 174200, 2484764]])

    def test_mistakes_name_the_line(self):
        """A mistake made by hand stops the build with the number of its line."""
        for wrong in (LINE.replace(",F,", ",K,"), LINE.replace(",D,", ",CD,"), LINE.replace(",144,", ",fast,"),
                      LINE.replace("B738", "B7388"), re.sub(r"Boeing.*?,", ",", LINE), LINE + ",more", LINE[:20], LINE):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(RuntimeError, "aircraft.csv, line 3"):
                self.read(LINE, wrong)

    def test_our_own_file(self):
        """The file in the repository has the aircraft that controllers see most, with the right categories."""
        found = {row[0]: dict(zip(COLUMNS, row)) for row in read_aircraft(cli.ROOT / "aircraft.csv")}
        self.assertGreater(len(found), 2500)
        for code, cwt in {"A388": "A", "B77W": "B", "B763": "C", "A124": "D", "B752": "E", "B738": "F", "CRJ9": "G",
                          "C56X": "H", "C172": "I"}.items():
            self.assertEqual(found[code]["cwt"], cwt, code)

    def test_browser_reads_the_same_columns(self):
        """aircraft.js reads the parts by position, so it must name as many as aircraft.py writes."""
        parts = re.search(r"window\.AIRCRAFT\.map\(\(\[(.*?)\]\)", (STATIC / "aircraft.js").read_text(encoding="utf-8"))
        self.assertEqual(len(parts[1].split(",")), len(COLUMNS))

    def test_photos(self):
        """A photo is read by its code. A name with commas keeps them."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "aircraft-photos.csv"
            path.write_text('code,file\nB738,"Boeing 737-800, United.jpg"\n', encoding="utf-8")
            self.assertEqual(read_photos(path, {"B738"}), {"B738": "Boeing 737-800, United.jpg"})
            for wrong in ("B738,A.jpg", "B737,A.jpg", "A320,", "A320,A.pdf", "A320,A.jpg|File:B.jpg", "A320,A, B.jpg", "A320"):
                with self.subTest(wrong=wrong), self.assertRaisesRegex(RuntimeError, "aircraft-photos.csv, line 3"):
                    path.write_text(f"code,file\nB738,A.jpg\n{wrong}\n", encoding="utf-8")
                    read_photos(path, {"B738", "A320"})

    def test_our_own_photos(self):
        """The photos in the repository are of aircraft we have, and no two aircraft share one."""
        codes = {row[0] for row in read_aircraft(cli.ROOT / "aircraft.csv")}
        photos = read_photos(cli.ROOT / "aircraft-photos.csv", codes)
        self.assertGreater(len(photos), 300)
        self.assertEqual(len(set(photos.values())), len(photos))

    def test_files_of_the_tools_exist(self):
        """Every file that tools.js names is one that the site has."""
        files = set(re.findall(r'"([\w/]+\.js)"', (STATIC / "tools.js").read_text(encoding="utf-8")))
        self.assertLessEqual({"aircraft.js", "wake.js"}, files)
        self.assertEqual({name for name in files if not (STATIC / name).is_file()}, {"data/aircraft.js"})


if __name__ == "__main__":
    unittest.main()
