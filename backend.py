"""Weather Route • road geometry, elapsed time and hourly forecasts."""
from bisect import bisect_left
from datetime import datetime
from itertools import accumulate
from math import ceil, isfinite
from zoneinfo import ZoneInfo

import requests

FIELDS = ("temperature_2m", "apparent_temperature", "relative_humidity_2m",
          "precipitation_probability", "wind_speed_10m", "weather_code")


class ForecastError(Exception):
    pass


def fetch(url, **params):
    try:
        response = requests.get(url, params=params, timeout=(5, 15),
                                headers={"User-Agent": "WeatherRoute/1.0 (github.com/kalinpetrovbg/weather-forecast)"})
        if response.status_code == 429:
            raise ForecastError("Достигнат е лимитът за заявки. Опитай по-късно.")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        service = "маршрути" if "osrm" in url else "метеорологични данни"
        raise ForecastError(f"Услугата за {service} не отговаря. Опитай отново.") from exc


def cities(query):
    data = fetch("https://geocoding-api.open-meteo.com/v1/search",
                 name=query.strip(), count=8, language="bg")
    return {
        ", ".join(dict.fromkeys(filter(None, [c["name"], c.get("admin1"), c.get("country")])))
        + f" ({c['latitude']:.2f}, {c['longitude']:.2f})":
        (c["longitude"], c["latitude"], c["timezone"])
        for c in data.get("results", []) if c.get("timezone")
    }


def checkpoints(route):
    """Sample by driving time, retaining both endpoints and cumulative distance."""
    path = route["geometry"]["coordinates"]
    leg = route["legs"][0]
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


def directions(start, end):
    if start[:2] == end[:2]:
        raise ForecastError("Избери различни градове за начало и край.")
    coords = ";".join(f"{lon},{lat}" for lon, lat, _ in (start, end))
    result = fetch("https://router.project-osrm.org/route/v1/driving/" + coords,
                   overview="full", geometries="geojson", annotations="duration,distance",
                   radiuses="5000;5000")
    if not result.get("routes"):
        raise ForecastError("Не е намерен автомобилен маршрут.")
    route = result["routes"][0]
    return route["geometry"]["coordinates"], checkpoints(route)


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
        if not hourly["time"] or any(len(hourly[k]) != len(hourly["time"]) for k in FIELDS):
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
    temp, feels, humidity, rain, wind, code = values
    zone = ZoneInfo(item["timezone"])
    return {"Час": datetime.fromtimestamp(stamp, zone).strftime("%d.%m %H:%M %Z"),
            "Време": condition(code), "°C": temp, "Усеща се °C": feels,
            "Валеж %": rain, "Вятър км/ч": wind, "Влажност %": humidity}
