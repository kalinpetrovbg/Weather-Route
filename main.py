"""Weather Route • Streamlit handles services and state, the map runs locally."""
from datetime import datetime
from math import ceil
from pathlib import Path
from time import time
from zoneinfo import ZoneInfo

import streamlit as st

from backend import ForecastError, cities, directions, forecast, reading

st.set_page_config(page_title="Weather Route", page_icon="🌦️", layout="wide")
st.html("""<style>
.stApp,html,body {background:#080e19!important}
[data-testid="stHeader"],[data-testid="stToolbar"] {display:none}
.stMainBlockContainer {max-width:1450px;padding:0 clamp(12px,4vw,70px) 25px}
[data-testid="stVerticalBlock"] {gap:0}
</style>""")
lookup = st.cache_data(ttl=86400, max_entries=150, show_spinner=False)(cities)
road = st.cache_data(ttl=3600, max_entries=30, show_spinner=False)(directions)
weather = st.cache_data(ttl=900, max_entries=60, show_spinner=False)(forecast)
root = Path(__file__).parent
dashboard = st.components.v2.component(
    "weather_route", html='<div id="weather"></div>',
    css=(root / "style.css").read_text(encoding="utf-8"),
    js=(root / "dashboard.js").read_text(encoding="utf-8"),
)


def resolve(data, key):
    query = data[key].strip()[:80]
    if len(query) < 2:
        raise ForecastError("Въведи поне две букви за населено място.")
    matches = lookup(query)
    if not matches:
        raise ForecastError(f"Няма резултати за „{query}“. Провери името.")
    data[key + "List"] = list(matches)
    choice = data.get(key + "Choice")
    if choice not in matches:
        choice = next(iter(matches))
    data[key + "Choice"] = choice
    return choice.split(",")[0], matches[choice]


def plan(data, now):
    origin, start = resolve(data, "origin")
    zone = ZoneInfo(start[2])
    data["zone"] = start[2]
    first = ceil(now / 1800) * 1800
    data["times"] = [[t, datetime.fromtimestamp(t, zone).strftime("%d.%m · %H:%M %Z")]
                     for t in range(first, first + 5 * 86400, 1800)]
    if data["city"]:
        item = weather([start[:2]])[0]
        data["rows"] = [dict(reading(item, t), name=origin)
                        for t in item["hourly"]["time"]
                        if now - 3600 < t <= now + 119 * 3600]
        return

    destination, end = resolve(data, "destination")
    depart = int(data.get("depart", 0))
    if depart < now or depart >= first + 5 * 86400:
        depart = 0
    data["depart"] = depart
    depart = depart or now
    path, points = road(start, end)
    series = weather([p[0] for p in points])
    rows = []
    for i, ((pos, elapsed, km), item) in enumerate(zip(points, series)):
        name = origin if not i else destination if i == len(points)-1 else f"км {km:.0f}"
        rows.append(dict(reading(item, depart + elapsed), name=name, pos=pos))
    _, duration, distance = points[-1]
    h, m = divmod(round(duration / 60), 60)
    data.update(rows=rows, path=path, distance=f"{distance:.1f}", duration=f"{h} ч {m:02} мин")
    data["later"] = []
    for delay in (0, 3600, 7200):
        clock = datetime.fromtimestamp(depart + delay, zone)
        try:
            values = [reading(item, depart + elapsed + delay)["Валеж %"]
                      for (_, elapsed, _), item in zip(points, series)]
            risk = None if None in values else max(values)
        except ForecastError:
            risk = None
        data["later"].append([clock.strftime("%d.%m · %H:%M"), risk])


def submit():
    params = st.session_state.route.submit
    if isinstance(params, dict):
        st.session_state.search = {
            k: v for k, v in params.items()
            if k in ("origin", "destination", "originChoice", "destinationChoice",
                     "city", "depart") and isinstance(v, (str, bool, int))
        }


data = {"origin": "София", "destination": "Бургас", "city": False,
        **st.session_state.get("search", {})}
try:
    plan(data, int(time()))
except ForecastError as exc:
    data["error"] = str(exc)
except (LookupError, ValueError, TypeError, AttributeError, OverflowError):
    data["error"] = "Непълни данни. Опитай друг град или по-късно."
dashboard(key="route", data=data, on_submit_change=submit)
