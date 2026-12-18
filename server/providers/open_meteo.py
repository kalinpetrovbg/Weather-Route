"""Explicit non-commercial development forecast provider for the private pilot."""
from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from .weatherapi import FIELDS

URL = "https://api.open-meteo.com/v1/forecast"


class OpenMeteoError(Exception):
    pass


def valid_number(value):
    return type(value) in (float, int) and isfinite(value)


class OpenMeteoDevelopmentProvider:
    id = "open-meteo-development"
    max_forecast_days = 7

    def __init__(self, *, transport=None):
        self._get = transport or requests.get

    def forecast(self, points, *, days=7):
        if type(days) is not int or not 1 <= days <= 7:
            raise OpenMeteoError("plan")
        if not 1 <= len(points) <= 10:
            raise OpenMeteoError("input")
        unique = list(dict.fromkeys(tuple(p) for p in points))
        if any(len(p) != 2 or not all(valid_number(v) for v in p)
               or abs(p[0]) > 180 or abs(p[1]) > 90 for p in unique):
            raise OpenMeteoError("input")
        try:
            response = self._get(URL, params={
                "longitude": ",".join(str(p[0]) for p in unique),
                "latitude": ",".join(str(p[1]) for p in unique),
                "hourly": ",".join(FIELDS), "forecast_days": days,
                "timeformat": "unixtime", "timezone": "auto",
                "temperature_unit": "celsius", "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
            }, timeout=(4, 15), allow_redirects=False)
        except requests.RequestException:
            raise OpenMeteoError("unavailable") from None
        if response.status_code == 429:
            raise OpenMeteoError("rate")
        if response.status_code != 200:
            raise OpenMeteoError("unavailable")
        try:
            payload = response.json()
            reports = payload if isinstance(payload, list) else [payload]
            if len(reports) != len(unique):
                raise ValueError
            result = {}
            for pos, report in zip(unique, reports):
                zone = report["timezone"]
                if not isinstance(zone, str):
                    raise ValueError
                ZoneInfo(zone)
                h = report["hourly"]
                stamps = h["time"]
                if not isinstance(stamps, list) or not 1 <= len(stamps) <= days * 25:
                    raise ValueError
                if any(type(t) is not int for t in stamps) or any(
                        a >= b for a, b in zip(stamps, stamps[1:])):
                    raise ValueError
                for key in FIELDS:
                    if (not isinstance(h[key], list) or len(h[key]) != len(stamps)
                            or any(v is not None and not valid_number(v) for v in h[key])):
                        raise ValueError
                result[pos] = {"timezone": zone, "hourly": {
                    key: h[key] for key in ("time", *FIELDS)
                }, "provider": self.id}
            return [result[tuple(pos)] for pos in points]
        except (ValueError, KeyError, TypeError, ZoneInfoNotFoundError, OverflowError):
            raise OpenMeteoError("data") from None
