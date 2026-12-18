"""Read-only, local GeoNames city search for the future API gateway."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import unicodedata

ATTRIBUTION = "GeoNames (https://www.geonames.org/), CC BY 4.0"
SCHEMA_VERSION = 1
COUNTRY_CODE = re.compile(r"[A-Z]{2}")


class GeocodingError(RuntimeError):
    """The local geocoding database cannot serve requests."""


def normalize(value: str) -> str:
    """Unicode case-folding with accent-insensitive matching, not ASCII-only."""
    folded = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


def prefix_end(prefix: str) -> str:
    """Exclusive upper bound for SQLite BINARY prefix range."""
    return prefix[:-1] + chr(ord(prefix[-1]) + 1)


class GeoNamesGeocoder:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def search(self, name, *, count=8, language="en", country_code=None):
        """Return P02 city objects; aliases are searchable, display names canonical."""
        if not isinstance(name, str) or not 2 <= len(name.strip()) <= 80:
            raise ValueError("City search must contain 2–80 characters")
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 100:
            raise ValueError("Count must be 1–100")
        if language != "en":
            raise ValueError("Only English UI is supported")
        if country_code is not None:
            if not isinstance(country_code, str) or not COUNTRY_CODE.fullmatch(country_code.upper()):
                raise ValueError("Country must be a two-letter ISO code")
            country_code = country_code.upper()
        query = normalize(name)
        if len(query) < 2:
            return []
        if any(unicodedata.category(c).startswith("C") for c in query):
            raise ValueError("Invalid city search")
        params = [query, query, prefix_end(query)]
        filter_sql = ""
        if country_code:
            filter_sql = "AND c.country_code = ?"
            params.append(country_code)
        params.append(count)
        sql = f"""
            SELECT c.id, c.name, c.latitude, c.longitude, c.timezone,
                   c.admin1, c.country, c.country_code
            FROM aliases AS a JOIN cities AS c ON c.id = a.city_id
            WHERE a.name >= ?2 AND a.name < ?3 {filter_sql}
            GROUP BY c.id
            ORDER BY MIN(CASE WHEN a.name = ?1 THEN 0 ELSE 1 END),
                     c.population DESC, c.id
            LIMIT ?
        """
        try:
            # mode=ro prevents an absent file becoming an empty database.
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA cache_size=-4096")
                if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                    raise GeocodingError("Unsupported GeoNames database version")
                return [dict(row) for row in db.execute(sql, params)]
        except sqlite3.Error:
            raise GeocodingError("GeoNames database is unavailable") from None
