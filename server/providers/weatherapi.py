"""WeatherAPI.com evaluation adapter. Not enabled by either application.

The caller supplies route/city centres as (longitude, latitude). The result is a
list of canonical hourly reports in the same order. No keys reach the client.
"""
from bisect import bisect_left
from math import isfinite
import os
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

FORECAST_URL = "https://api.weatherapi.com/v1/forecast.json"
FREE_FORECAST_DAYS = 3
MAX_POINTS = 90  # Up to three alternatives with three legs of sampled points.
ATTRIBUTION = "WeatherAPI.com"
ATTRIBUTION_URL = "https://www.weatherapi.com/"

# Approximate conversion to WeatherRoute's existing WMO condition groups.
# Do not convert dust, sleet, ice pellets, blizzards or ambiguous conditions
# to a falsely precise WMO code. Keep the vendor code in the report instead.
WMO_CODES = {
    1000: 0, 1003: 2, 1006: 3, 1009: 3,
    1030: 45, 1063: 80, 1066: 71, 1072: 56, 1087: 95,
    1135: 45, 1147: 48, 1150: 51, 1153: 51, 1168: 56, 1171: 57,
    1180: 61, 1183: 61, 1186: 63, 1189: 63, 1192: 65, 1195: 65,
    1198: 66, 1201: 67,
    1210: 71, 1213: 71, 1216: 73, 1219: 73, 1222: 75, 1225: 75,
    1240: 80, 1243: 81, 1246: 82, 1255: 85, 1258: 86,
    1273: 95, 1276: 95, 1279: 95, 1282: 95,
}
FIELD_MAP = {
    "temperature_2m": "temp_c",
    "apparent_temperature": "feelslike_c",
    "relative_humidity_2m": "humidity",
    "wind_speed_10m": "wind_kph",
    "precipitation": "precip_mm",
    "wind_gusts_10m": "gust_kph",
    "visibility": "vis_km",
    "snowfall": "snow_cm",
}
FIELDS = (*FIELD_MAP, "precipitation_probability", "weather_code")


class WeatherAPIError(Exception):
    """Stable, sanitized error code; never contains a vendor URL or API key."""


def _number(value, minimum=None, maximum=None):
    if type(value) not in (int, float):
        return None
    if ((minimum is not None and value < minimum)
            or (maximum is not None and value > maximum)):
        return None
    try:
        return value if isfinite(value) else None
    except OverflowError:
        return None


def _probability(rain, snow):
    # The API reports two separate probabilities, not their union. An exact
    # union is known only if one event is impossible or certain.
    if rain == 100 or snow == 100:
        return 100
    if rain is None or snow is None:
        return None
    if rain == 0:
        return snow
    if snow == 0:
        return rain
    return None


def normalize_forecast(payload):
    """Convert provider response to the P02 hourly contract, without filling gaps."""
    if not isinstance(payload, dict):
        raise WeatherAPIError("data")
    try:
        timezone = payload["location"]["tz_id"]
        if not isinstance(timezone, str) or not timezone:
            raise ValueError
        ZoneInfo(timezone)
        days = payload["forecast"]["forecastday"]
        if not isinstance(days, list) or not days:
            raise ValueError
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        raise WeatherAPIError("data") from None

    hourly = {key: [] for key in ("time", *FIELDS, "weatherapi_condition_code",
                                   "chance_of_rain", "chance_of_snow")}
    for day in days:
        if not isinstance(day, dict) or not isinstance(day.get("hour"), list) or not day["hour"]:
            raise WeatherAPIError("data")
        for hour in day["hour"]:
            if not isinstance(hour, dict):
                raise WeatherAPIError("data")
            stamp = hour.get("time_epoch")
            if (type(stamp) is not int or not 0 <= stamp <= 253402300799
                    or (hourly["time"] and stamp <= hourly["time"][-1])):
                raise WeatherAPIError("data")
            hourly["time"].append(stamp)
            for target, source in FIELD_MAP.items():
                minimum = None if target in ("temperature_2m", "apparent_temperature") else 0
                maximum = 100 if target == "relative_humidity_2m" else None
                value = _number(hour.get(source), minimum, maximum)
                if target == "visibility" and value is not None:
                    # km -> m; reject overflow as missing data.
                    value = _number(value * 1000)
                hourly[target].append(value)
            rain = _number(hour.get("chance_of_rain"), 0, 100)
            snow = _number(hour.get("chance_of_snow"), 0, 100)
            condition = hour.get("condition")
            code = condition.get("code") if isinstance(condition, dict) else None
            code = code if type(code) is int else None
            hourly["chance_of_rain"].append(rain)
            hourly["chance_of_snow"].append(snow)
            hourly["weatherapi_condition_code"].append(code)
            hourly["weather_code"].append(WMO_CODES.get(code))
            hourly["precipitation_probability"].append(_probability(rain, snow))
    return {"timezone": timezone, "hourly": hourly, "provider": "weatherapi"}


def require_coverage(report, timestamps):
    """Reject uncovered ETAs using the same 30-minute tolerance as Web/Android."""
    hours = report["hourly"]["time"]
    for timestamp in timestamps:
        if _number(timestamp) is None:
            raise WeatherAPIError("range")
        i = bisect_left(hours, timestamp)
        nearest = min((abs(hours[j] - timestamp) for j in (i - 1, i)
                       if 0 <= j < len(hours)), default=float("inf"))
        if nearest > 1800:
            raise WeatherAPIError("range")


def _position(point):
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise WeatherAPIError("input")
    lon, lat = point
    if _number(lon, -180, 180) is None or _number(lat, -90, 90) is None:
        raise WeatherAPIError("input")
    return float(lon), float(lat)


def _error_code(status, payload):
    detail = payload.get("error") if isinstance(payload, dict) else None
    code = detail.get("code") if isinstance(detail, dict) else None
    if status == 429 or code == 2012:
        return "rate"
    if code in (2007, 2011):
        return "quota"
    if code == 2009:
        return "plan"
    if status in (401, 403) or code in (1002, 2006, 2008, 2010):
        return "auth"
    if code == 1006:
        return "location"
    if status >= 500 or code == 9999:
        return "unavailable"
    if status != 200 or detail is not None:
        return "data"
    return None


class WeatherAPIProvider:
    id = "weatherapi"
    max_forecast_days = FREE_FORECAST_DAYS

    def __init__(self, api_key=None, *, transport=None):
        key = os.environ.get("WEATHERAPI_KEY", "") if api_key is None else api_key
        if not isinstance(key, str) or not key.strip():
            raise WeatherAPIError("configuration")
        self._api_key = key.strip()
        self._transport = transport if transport is not None else requests.get

    def forecast(self, points, *, days=FREE_FORECAST_DAYS):
        """One request per unique point; no automatic retries or paid top-ups.

        Returns reports aligned with positions (including duplicates). Validate
        every input before issuing any network requests and stop on first error.
        The pilot intentionally cannot request forecast days outside the free plan.
        """
        if type(days) is not int or not 1 <= days <= self.max_forecast_days:
            raise WeatherAPIError("plan")
        if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= MAX_POINTS:
            raise WeatherAPIError("input")
        positions = [_position(point) for point in points]
        reports = {}
        for pos in dict.fromkeys(positions):
            reports[pos] = self._fetch(pos, days)
        return [reports[pos] for pos in positions]

    def _fetch(self, pos, days):
        lon, lat = pos
        # The provider requires a key in the query string: keep all calls on
        # the server, disable redirects, and never log raw request URLs.
        try:
            response = self._transport(
                FORECAST_URL,
                params={"key": self._api_key, "q": f"{lat},{lon}", "days": days,
                        "aqi": "no", "alerts": "no"},
                timeout=(4, 10),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise WeatherAPIError("unavailable") from None
        status = response.status_code
        try:
            payload = response.json()
        except ValueError:
            raise WeatherAPIError(_error_code(status, None) or "data") from None
        error = _error_code(status, payload)
        if error:
            raise WeatherAPIError(error)
        # Reject accidental trial-only extra days instead of exposing a larger
        # horizon than the requested plan supports.
        if isinstance(payload, dict) and isinstance(payload.get("forecast"), dict):
            forecast_days = payload["forecast"].get("forecastday")
            if isinstance(forecast_days, list) and len(forecast_days) > days:
                raise WeatherAPIError("data")
        return normalize_forecast(payload)
