"""Weather Route • road geometry, elapsed time and hourly forecasts."""
from bisect import bisect_left
from datetime import datetime
from itertools import accumulate
from math import ceil, floor, isfinite
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

FIELDS = ("temperature_2m", "apparent_temperature", "relative_humidity_2m",
          "precipitation_probability", "wind_speed_10m", "weather_code",
          "precipitation", "wind_gusts_10m", "visibility", "snowfall")


class ForecastError(Exception):
    pass


def fetch(url, **params):
    try:
        retries = Retry(total=1, allowed_methods={"GET"}, status_forcelist=(502, 503, 504),
                        respect_retry_after_header=False)
        with requests.Session() as session:
            session.mount("https://", HTTPAdapter(max_retries=retries))
            response = session.get(url, params=params, timeout=(6, 15),
                                   headers={"User-Agent": "WeatherRoute/1.0 (github.com/kalinpetrovbg/Weather-Route)"})
        if response.status_code == 429:
            raise ForecastError("Достигнат е лимитът за заявки. Опитай по-късно.")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        service = "маршрути" if "osrm" in url else "метеорологични данни"
        raise ForecastError(f"Услугата за {service} не отговаря. Опитай отново.") from exc


def cities(query, lang="en", count=8):
    data = fetch("https://geocoding-api.open-meteo.com/v1/search",
                 name=query.strip(), count=count, language=lang)
    return {
        ", ".join(dict.fromkeys(filter(None, [c["name"], c.get("admin1"), c.get("country")])))
        + f" ({c['latitude']:.2f}, {c['longitude']:.2f})":
        (c["longitude"], c["latitude"], c["timezone"])
        for c in data.get("results", []) if c.get("timezone")
    }


def checkpoints(route):
    """Retain every waypoint. Slice the road at annotation boundaries."""
    offset = seconds = metres = 0
    points = []
    geometry = route["geometry"]["coordinates"]
    for leg in route["legs"]:
        size = len(leg["annotation"]["duration"])
        segment = geometry[offset:offset + size + 1]
        local = leg_points(segment, leg)
        points.extend((pos, round(seconds + elapsed), metres / 1000 + km)
                      for pos, elapsed, km in local[bool(points):])
        offset += size
        seconds += leg["duration"]
        metres += leg["distance"]
    if not points or offset != len(geometry) - 1:
        raise ForecastError("Непълна геометрия на маршрута.")
    return points


def leg_points(path, leg):
    """Sample by driving time, retaining both endpoints and cumulative distance."""
    annotation = leg["annotation"]
    times = list(accumulate(annotation["duration"], initial=0))
    distances = list(accumulate(annotation["distance"], initial=0))
    if (len(times) != len(path) or len(distances) != len(path)
            or times[-1] <= 0 or distances[-1] <= 0):
        raise ForecastError("Няма достатъчно данни за този маршрут.")
    segments = min(9, max(1, ceil(leg["duration"] / 2700)))
    indices = sorted({0, len(path) - 1} | {
        bisect_left(times, times[-1] * i / segments) for i in range(1, segments)
    })
    return [(path[i], round(leg["duration"] * times[i] / times[-1]),
             leg["distance"] * distances[i] / distances[-1] / 1000) for i in indices]


def directions(start, end, stops=()):
    places = (start, *stops, end)
    if any(a[:2] == b[:2] for a, b in zip(places, places[1:])):
        raise ForecastError("Избери различни градове за начало и край.")
    coords = ";".join(f"{lon},{lat}" for lon, lat, _ in places)
    result = fetch("https://router.project-osrm.org/route/v1/driving/" + coords,
                   overview="full", geometries="geojson", annotations="duration,distance",
                   radiuses=";".join(["5000"] * len(places)), alternatives="true")
    if not result.get("routes"):
        raise ForecastError("Не е намерен автомобилен маршрут.")
    options = []
    for route in result["routes"][:3]:
        points = checkpoints(route)
        boundaries = list(accumulate(leg["distance"] for leg in route["legs"]))[:-1]
        via = [min(range(len(points)), key=lambda i: abs(points[i][2]*1000 - m))
               for m in boundaries]
        options.append((route["geometry"]["coordinates"], points, via))
    return options


def forecast(points):
    data = fetch("https://api.open-meteo.com/v1/forecast",
                 longitude=",".join(str(p[0]) for p in points),
                 latitude=",".join(str(p[1]) for p in points),
                 hourly=",".join(FIELDS), forecast_days=7, timezone="auto",
                 timeformat="unixtime", temperature_unit="celsius", wind_speed_unit="kmh")
    series = data if isinstance(data, list) else [data]
    if len(series) != len(points):
        raise ForecastError("Липсва прогноза за част от маршрута.")
    for item in series:
        hourly = item["hourly"]
        if (not hourly["time"]
                or any(not isfinite(t) for t in hourly["time"])
                or any(a >= b for a, b in zip(hourly["time"], hourly["time"][1:]))
                or any(len(hourly[k]) != len(hourly["time"]) for k in FIELDS)):
            raise ForecastError("Непълна почасова прогноза.")
    return series


def condition(code):
    if code is None:
        return "—"
    for codes, label in [
        ((0,), "☀ Ясно"), ((1, 2), "🌤 Разкъсана облачност"), ((3,), "☁ Облачно"),
        ((45, 48), "🌫 Мъгла"), ((56, 57, 66, 67), "Леден дъжд"),
        ((51, 53, 55), "Ръмеж"), ((61, 63, 65, 80, 81, 82), "🌧 Дъжд"),
        ((71, 73, 75, 77, 85, 86), "❄ Сняг"), ((95, 96, 99), "⛈ Буря"),
    ]:
        if code in codes:
            return label
    return "—"


def round_temperature(value):
    """Round to nearest whole Celsius degree, ties away from zero."""
    if value is None:
        return None
    magnitude = abs(value)
    whole = floor(magnitude)
    rounded = whole + int(magnitude - whole >= 0.5)
    return -rounded if value < 0 else rounded


def reading(item, stamp):
    hourly = item["hourly"]
    times = hourly["time"]
    i = bisect_left(times, stamp)
    if i and (i == len(times) or stamp - times[i-1] <= times[i] - stamp):
        i -= 1
    if abs(times[i] - stamp) > 1800:
        raise ForecastError("Пътуването излиза извън прогнозата. Избери по-ранно тръгване.")
    values = [hourly[k][i] for k in FIELDS]
    if any(v is not None and not isfinite(v) for v in values):
        raise ForecastError("Невалидни данни за времето.")
    temp, feels, humidity, rain, wind, code, precipitation, gusts, visibility, snowfall = values
    zone = ZoneInfo(item["timezone"])
    return {"Час": datetime.fromtimestamp(stamp, zone).strftime("%d.%m %H:%M %Z"), "timestamp": stamp,
            "Време": condition(code), "°C": round_temperature(temp), "Усеща се °C": round_temperature(feels),
            "Валеж %": rain, "Вятър км/ч": wind, "Влажност %": humidity,
            "weatherCode": code, "rawTemperature": temp, "precipitation": precipitation,
            "windGusts": gusts, "visibility": visibility, "snowfall": snowfall}
