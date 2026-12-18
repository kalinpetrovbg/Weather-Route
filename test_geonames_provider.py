import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

from server.providers.geonames import GeoNamesGeocoder, GeocodingError
from server.providers.geonames_import import build_database


def city(id_, name, ascii_name, aliases, lat, lon, country, region, pop, zone, feature="P"):
    return "\t".join(map(str, [id_, name, ascii_name, aliases, lat, lon, feature,
                              "PPL", country, "", region, "", "", "", pop,
                              "", "0", zone, "2026-01-01"])) + "\n"


class GeoNamesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.cities = root / "cities500.zip"
        self.countries = root / "countryInfo.txt"
        self.admin = root / "admin1CodesASCII.txt"
        self.out = root / "cities.sqlite"
        self.countries.write_text("# ISO\nBG\tBGR\t100\tBU\tBulgaria\nDE\tDEU\t276\tGM\tGermany\nUS\tUSA\t840\tUS\tUnited States\n", encoding="utf-8")
        self.admin.write_text("BG.39\tBurgas\tBurgas\t1\nDE.02\tBavaria\tBavaria\t2\nUS.GA\tGeorgia\tGeorgia\t3\n", encoding="utf-8")
        self.data = "".join([
            city(1, "Burgas", "Burgas", "Бургас,Bourgas", 42.5, 27.47, "BG", "39", 200000, "Europe/Sofia"),
            city(2, "Burgas", "Burgas", "", 33, -85, "US", "GA", 200, "America/New_York"),
            city(3, "München", "Munchen", "Munich,Muenchen", 48.14, 11.58, "DE", "02", 1500000, "Europe/Berlin"),
            city(4, "Burgas Plains", "Burgas Plains", "", 33, -85, "US", "GA", 999999, "America/New_York"),
            city(5, "Invalid Zone", "Invalid Zone", "", 1, 2, "BG", "39", 900, "Unknown/Zone"),
            city(6, "Not a city", "Not a city", "", 1, 2, "BG", "39", 900, "Europe/Sofia", "H"),
        ])
        self.write_zip(self.data)
        self.stats = self.build()
        self.geo = GeoNamesGeocoder(self.out)

    def write_zip(self, data, name="cities500.txt"):
        with zipfile.ZipFile(self.cities, "w") as archive:
            archive.writestr(name, data)

    def build(self, **kw):
        return build_database(self.cities, self.countries, self.admin, self.out,
                              max_db_bytes=16 * 1024**2, reserve_bytes=0, **kw)

    def test_prefix_autocomplete(self):
        names = [c["name"] for c in self.geo.search("Bur")]
        self.assertIn("Burgas", names)
        self.assertEqual(len(names), 3)

    def test_exact_preferred_then_population(self):
        rows = self.geo.search("burgas")
        self.assertEqual([r["id"] for r in rows], [1, 2, 4])
        self.assertEqual(rows[0]["timezone"], "Europe/Sofia")
        self.assertEqual(rows[0]["latitude"], 42.5)
        self.assertEqual(rows[0]["longitude"], 27.47)
        self.assertEqual(rows[0]["country"], "Bulgaria")
        self.assertEqual(rows[0]["admin1"], "Burgas")

    def test_unicode_aliases_and_accent_fold(self):
        for query in ("München", "Munchen", "MUNICH", "Muen", "mün"):
            self.assertEqual([r["id"] for r in self.geo.search(query)], [3])
        self.assertEqual(self.geo.search("Бургас")[0]["id"], 1)
        self.assertEqual(self.geo.search("Bourgas")[0]["id"], 1)

    def test_country_and_limit(self):
        self.assertEqual([r["id"] for r in self.geo.search("Burgas", country_code="us")], [2, 4])
        self.assertEqual(len(self.geo.search("Bur", count=1)), 1)
        self.assertEqual(self.geo.search("Burgas", country_code="DE"), [])

    def test_no_duplicates_or_invalid_records(self):
        self.assertEqual(self.stats["cities"], 4)
        self.assertEqual(self.stats["skipped"], 2)
        self.assertEqual(self.geo.search("Invalid"), [])
        self.assertEqual(self.geo.search("Not a city"), [])
        self.assertEqual(len(self.geo.search("mun")), 1)

    def test_validation(self):
        for query in ("x", "x"*81, "ab\x00c", None):
            with self.assertRaises(ValueError):
                self.geo.search(query)
        for kwargs in ({"count": 0}, {"count": 101}, {"count": True},
                       {"country_code": "USA"}, {"language": "bg"}):
            with self.assertRaises(ValueError):
                self.geo.search("Bur", **kwargs)

    def test_sql_literal_not_injection(self):
        self.assertEqual(self.geo.search("B%' OR 1=1 --"), [])
        self.assertEqual(self.geo.search("B_"), [])

    def test_missing_database_no_creation(self):
        missing = self.out.with_name("missing.sqlite")
        with self.assertRaises(GeocodingError):
            GeoNamesGeocoder(missing).search("Bur")
        self.assertFalse(missing.exists())

    def test_database_version(self):
        with closing(sqlite3.connect(self.out)) as db:
            db.execute("PRAGMA user_version=9")
        with self.assertRaises(GeocodingError):
            self.geo.search("Bur")

    def test_failed_import_preserves_previous_snapshot(self):
        previous = self.out.read_bytes()
        self.write_zip(self.data + "broken\n")
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(self.out.read_bytes(), previous)
        self.assertFalse(list(self.out.parent.glob(".geonames-*")))

    def test_incomplete_extract_preserves_previous_snapshot(self):
        previous = self.out.read_bytes()
        with self.assertRaises(ValueError):
            self.build(minimum_cities=5)
        self.assertEqual(self.out.read_bytes(), previous)

    def test_archive_path_not_extracted(self):
        self.write_zip(self.data, "../cities500.txt")
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(len(self.geo.search("Bur")), 3)

    def test_safe_disk_gate(self):
        with patch("server.providers.geonames_import.shutil.disk_usage") as disk:
            disk.return_value.free = 1024
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(len(self.geo.search("Bur")), 3)

    def test_update_visible_to_readers(self):
        self.write_zip(self.data + city(7, "Sofia", "Sofia", "София", 42.7, 23.3,
                                        "BG", "39", 1000000, "Europe/Sofia"))
        self.build()
        self.assertEqual(self.geo.search("Sofia")[0]["id"], 7)


if __name__ == "__main__":
    unittest.main()
