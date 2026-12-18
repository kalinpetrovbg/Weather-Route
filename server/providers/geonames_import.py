"""Build a compact read-only GeoNames database from official local extracts."""
import argparse
from contextlib import closing, contextmanager
import io
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import zipfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .geonames import COUNTRY_CODE, SCHEMA_VERSION, normalize

MAX_DB_BYTES = 512 * 1024**2
RESERVE_BYTES = 768 * 1024**2
MAX_SOURCE_BYTES = 512 * 1024**2
SCHEMA = """
CREATE TABLE cities (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, latitude REAL NOT NULL,
    longitude REAL NOT NULL, timezone TEXT NOT NULL, admin1 TEXT,
    country TEXT, country_code TEXT NOT NULL, population INTEGER NOT NULL
);
CREATE TABLE aliases (
    name TEXT NOT NULL, city_id INTEGER NOT NULL,
    PRIMARY KEY (name, city_id)
) WITHOUT ROWID;
"""


@contextmanager
def city_lines(path):
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            members = [x for x in archive.infolist() if re.fullmatch(r"cities(?:500|1000|5000|15000)\.txt", x.filename)]
            if len(members) != 1 or members[0].file_size > MAX_SOURCE_BYTES:
                raise ValueError("Expected one bounded GeoNames city extract")
            # Open directly; do not extract arbitrary archive paths to disk.
            with archive.open(members[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8") as lines:
                yield lines
    else:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError("City extract is too large")
        with path.open(encoding="utf-8") as lines:
            yield lines


def labels(path, key_column, label_column):
    out = {}
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) <= max(key_column, label_column):
                raise ValueError("Invalid GeoNames lookup extract")
            out[fields[key_column]] = fields[label_column]
    return out


def build_database(cities, countries, admin1, output, *, minimum_cities=1,
                   max_db_bytes=MAX_DB_BYTES, reserve_bytes=RESERVE_BYTES):
    """Stream rows into a temporary DB; replace the prior DB only on success."""
    output = Path(output).resolve()
    inputs = {Path(p).resolve() for p in (cities, countries, admin1)}
    if output in inputs:
        raise ValueError("Output must not overwrite an input extract")
    if shutil.disk_usage(output.parent).free < max_db_bytes + reserve_bytes:
        raise OSError("Insufficient free disk for safe database build")
    country_names = labels(countries, 0, 4)
    regions = labels(admin1, 0, 1)
    if not country_names or not regions:
        raise ValueError("Empty country or admin lookup")
    fd, filename = tempfile.mkstemp(prefix=".geonames-", suffix=".sqlite", dir=output.parent)
    os.close(fd)
    temporary = Path(filename)
    inserted = skipped = aliases = 0
    known_zones = {}
    try:
        with closing(sqlite3.connect(temporary)) as db:
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA synchronous=OFF")  # Disposable build, never the active DB.
            db.execute("PRAGMA cache_size=-8192")
            db.execute("PRAGMA temp_store=FILE")
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={max_db_bytes // page_size}")
            db.executescript(SCHEMA)
            with city_lines(cities) as lines:
                for line_no, line in enumerate(lines, 1):
                    fields = line.rstrip("\r\n").split("\t")
                    if len(fields) != 19:
                        raise ValueError(f"Invalid city row {line_no}")
                    id_, name, ascii_name, alternates, lat, lon, feature, _, country, _, region = fields[:11]
                    if feature != "P" or not name or country not in country_names or not COUNTRY_CODE.fullmatch(country):
                        skipped += 1
                        continue
                    lat, lon = float(lat), float(lon)
                    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                        raise ValueError(f"Invalid city coordinates at row {line_no}")
                    zone = fields[17]
                    if zone not in known_zones:
                        try:
                            ZoneInfo(zone)
                            known_zones[zone] = True
                        except (ZoneInfoNotFoundError, ValueError):
                            known_zones[zone] = False
                    if not known_zones[zone]:
                        skipped += 1
                        continue
                    pop = max(0, int(fields[14] or 0))
                    city_id = int(id_)
                    db.execute("INSERT INTO cities VALUES (?,?,?,?,?,?,?,?,?)", (
                        city_id, name, lat, lon, zone,
                        regions.get(f"{country}.{region}"), country_names[country], country, pop))
                    names = {normalize(v) for v in (name, ascii_name, *alternates.split(","))}
                    names = {v for v in names if 1 <= len(v) <= 80}
                    db.executemany("INSERT INTO aliases VALUES (?,?)",
                                   ((v, city_id) for v in sorted(names)))
                    aliases += len(names)
                    inserted += 1
                    if inserted % 10000 == 0:
                        if shutil.disk_usage(output.parent).free < reserve_bytes:
                            raise OSError("Disk reserve reached during import")
                        db.commit()
            if inserted < minimum_cities:
                raise ValueError(f"Incomplete extract: only {inserted} valid cities")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("GeoNames database integrity check failed")
        if shutil.disk_usage(output.parent).free < reserve_bytes:
            raise OSError("Disk reserve reached")
        # Flush completed file before atomically switching readers to the new snapshot.
        with temporary.open("rb") as file:
            os.fsync(file.fileno())
        os.replace(temporary, output)
        return {"cities": inserted, "aliases": aliases, "skipped": skipped,
                "bytes": output.stat().st_size}
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cities", required=True, help="cities500.zip or cities500.txt")
    parser.add_argument("--countries", required=True, help="countryInfo.txt")
    parser.add_argument("--admin1", required=True, help="admin1CodesASCII.txt")
    parser.add_argument("--output", required=True)
    parser.add_argument("--minimum-cities", type=int, default=100000,
                        help="Reject truncated cities500 extracts (lower only for smaller official extracts)")
    args = parser.parse_args()
    if args.minimum_cities < 1:
        parser.error("--minimum-cities must be positive")
    result = build_database(args.cities, args.countries, args.admin1, args.output,
                            minimum_cities=args.minimum_cities)
    print(result)


if __name__ == "__main__":
    main()
