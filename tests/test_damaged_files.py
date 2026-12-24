"""Damaged airport and airspace zips that random testing found the build mishandled."""

import struct
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from artcc_charts import parse

HEADING = "ARPT_ID,SITE_TYPE_CODE,RESP_ARTCC_ID,TWR_TYPE_CODE\n"
ROW = "DEN,A,ZDV,ATCT\n"


class DamagedZipTest(unittest.TestCase):
    """A broken airport or airspace zip must fail with the build's own message, and without using much memory."""

    def setUp(self):
        """Make a temporary folder."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def zipped(self, text, method=zipfile.ZIP_DEFLATED, edit=lambda raw: None):
        """Write a zip holding APT_BASE.csv with this text, change its bytes with edit, and return its path."""
        path = self.folder / "apt.zip"
        with zipfile.ZipFile(path, "w", method) as archive:
            archive.writestr("APT_BASE.csv", text)
        raw = bytearray(path.read_bytes())
        raw = edit(raw) or raw
        path.write_bytes(raw)
        return path

    def test_damaged_zips_fail_with_a_plain_message(self):
        """Python has several errors for a broken zip. Each must become the error that the build reports."""
        def bad_checksum(raw):
            """Change one byte of the stored text."""
            raw[45] ^= 1

        def bad_packed_data(raw):
            """Write over the start of the packed data."""
            raw[44:60] = b"\xff" * 16

        def bad_file_list(raw):
            """Spoil the mark that starts the list of files at the end."""
            at = raw.rfind(b"PK\x01\x02")
            raw[at:at + 4] = b"XXXX"

        def bad_offset(raw):
            """Point the end of the zip at a file list far outside it."""
            at = raw.rfind(b"PK\x05\x06")
            raw[at + 16:at + 20] = b"\xff\xff\xff\x7f"

        def unknown_method(raw):
            """Say the file is packed with method 99, which Python cannot unpack."""
            for at in (8, raw.rfind(b"PK\x01\x02") + 10):
                raw[at:at + 2] = struct.pack("<H", 99)

        for method, edit in ((zipfile.ZIP_STORED, bad_checksum), (zipfile.ZIP_DEFLATED, bad_packed_data),
                             (zipfile.ZIP_DEFLATED, bad_file_list), (zipfile.ZIP_DEFLATED, bad_offset),
                             (zipfile.ZIP_DEFLATED, unknown_method)):
            with self.subTest(edit.__name__):
                with self.assertRaises(RuntimeError):
                    parse.read_airports(self.zipped(HEADING + ROW * 50, method, edit))

    def test_line_break_inside_a_field_is_read(self):
        """A bare carriage return, which older FAA text files used as a line end, must not stop the build."""
        centers, towered = parse.read_airports(self.zipped(HEADING + "DEN,A,ZDV,ATCT\rAKO,A,ZDV,NON-ATCT\r\nCOS,A,ZDV,ATCT\n"))
        self.assertEqual(centers, {"DEN": "ZDV", "AKO": "ZDV", "COS": "ZDV"})
        self.assertEqual(towered, {"DEN", "COS"})
        # Inside quotes it is part of the field, and is then cleaned like any other control character.
        centers, _ = parse.read_airports(self.zipped(HEADING + 'DEN,A,"Z\rDV",ATCT\n'))
        self.assertEqual(centers, {"DEN": "Z DV"})

    def test_field_too_long_for_the_csv_reader_fails_with_a_plain_message(self):
        """Python's CSV reader refuses a field over 131,072 characters."""
        with self.assertRaisesRegex(RuntimeError, "not a readable CSV"):
            parse.read_airports(self.zipped(HEADING + "DEN,A,ZDV," + "A" * 140000 + "\n"))

    def test_too_many_rows_are_refused(self):
        """A few packed bytes can stand for a row, and each row takes far more memory than that."""
        with mock.patch.object(parse, "MAX_CSV_ROWS", 100):
            self.assertEqual(len(parse.read_csv(self.zipped(HEADING + ROW * 100), "APT_BASE.csv", ["ARPT_ID"])), 100)
            with self.assertRaisesRegex(RuntimeError, "far more rows"):
                parse.read_airports(self.zipped(HEADING + ROW * 101))

    def test_size_limit_does_not_trust_the_size_in_the_zip(self):
        """A zip can say its file is small while the packed data unpacks to far more."""
        packer = zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = packer.compress(ROW.encode() * 200000) + packer.flush()  # 3 MB unpacked

        def swap_in_large_data(raw):
            """Keep the list that says 100 bytes, and put the large packed data in place of the small."""
            start = 30 + len("APT_BASE.csv")
            central = raw[raw.find(b"PK\x01\x02"):]
            new = raw[:start] + packed
            new[18:22] = central[20:24] = struct.pack("<I", len(packed))
            end = central.rfind(b"PK\x05\x06")
            central[end + 16:end + 20] = struct.pack("<I", len(new))
            return new + central

        path = self.zipped("x" * 100, edit=swap_in_large_data)
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(archive.getinfo("APT_BASE.csv").file_size, 100)
        asked = []
        real_open = zipfile.ZipFile.open

        def watched_open(archive, *args, **kwargs):
            """Open the file in the zip as usual, but record how many bytes each read asks for."""
            source = real_open(archive, *args, **kwargs)
            real_read = source.read
            source.read = lambda size=-1: (asked.append(size), real_read(size))[1]
            return source

        with mock.patch.object(parse, "MAX_CSV_BYTES", 1000), mock.patch.object(zipfile.ZipFile, "open", watched_open), \
                self.assertRaises(RuntimeError):
            parse.read_airports(path)
        # Reading without a size would unpack all 3 MB at once. One byte over the limit is enough to tell.
        self.assertEqual(asked, [1001])
