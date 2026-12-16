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
    matches = lookup(query, "bg" if any("А" <= c <= "я" for c in query) else "en", 100 if data.get(key + "Choice") else 8)
    if not matches:
        raise ForecastError(f"Няма резултати за „{query}“. Провери името.")
    data[key + "List"] = list(matches)
    choice = data.get(key + "Choice")
    if choice not in matches:
        coords = choice.rsplit(" (", 1)[-1] if choice else ""
        choice = next((name for name in matches if coords and name.endswith(" ("+coords)),
                      next(iter(matches)))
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

    stops = [resolve(data, k) for k in ("via1", "via2") if data.get(k, "").strip()]
    destination, end = resolve(data, "destination")
    depart = int(data.get("depart", 0))
    if depart < now or depart >= first + 5 * 86400:
        depart = 0
    data["expired"] = bool(data.get("depart") and not depart)
    data["depart"] = depart
    depart = depart or now
    options = road(start, end, tuple(s[1] for s in stops))
    data["alt"] = min(data["alt"], len(options)-1)
    locations = list(dict.fromkeys(tuple(p[0]) for _, pts, _ in options for p in pts))
    reports = {}
    for offset in range(0, len(locations), 10):
        batch = locations[offset:offset+10]
        reports.update(zip(batch, weather(batch)))
    data["options"] = []
    for _, pts, _ in options:
        probabilities = [reading(reports[tuple(pos)], depart + t)["Валеж %"]
                         for pos, t, _ in pts]
        data["options"].append([round(pts[-1][2]), round(pts[-1][1]/60),
                                None if None in probabilities else max(probabilities)])
    path, points, via = options[data["alt"]]
    series = [reports[tuple(p[0])] for p in points]
    rows = []
    for i, ((pos, elapsed, km), item) in enumerate(zip(points, series)):
        name = origin if not i else destination if i == len(points)-1 else f"км {km:.0f}"
        if i in via:
            name = stops[via.index(i)][0]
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
        data["later"].append([clock.strftime("%d.%m · %H:%M"), risk, depart + delay])


def submit():
    params = st.session_state.route.submit
    if isinstance(params, dict):
        st.session_state.search = params


def clean(params):
    data = {"lang": "en",
            "city": str(params.get("city")).lower() == "true"}
    for key, default in [("origin", "Rome"),
                         ("destination", "Munich"),
                         ("via1", ""), ("via2", "")]:
        data[key] = str(params.get(key, default))[:80]
        data[key+"Choice"] = str(params.get(key+"Choice", ""))[:250]
    for key, limit in [("alt", 2), ("depart", 9999999999)]:
        value = str(params.get(key, 0))
        data[key] = min(int(value), limit) if value.isdecimal() and len(value)<=10 else 0
    return data


params = st.session_state.get("search", st.query_params.to_dict())
data = clean(params)
data["autoLocate"] = not st.session_state.get("location_started", False) and not any(
    key in params for key in ("origin", "destination", "via1", "via2", "originChoice",
                              "destinationChoice", "via1Choice", "via2Choice", "depart", "alt"))
st.session_state["location_started"] = True
try:
    plan(data, int(time()))
except ForecastError as exc:
    data["error"] = str(exc)
    data["errorEN"] = next((msg for prefix, msg in [
        ("Въведи", "Enter at least two characters."),
        ("Няма резултати", "Location not found. Check the spelling."),
        ("Избери", "Choose different cities for adjacent stops."),
        ("Не е намерен", "No driving route found."),
        ("Пътуването", "Choose an earlier departure."),
        ("Достигнат", "Rate limit reached. Try again later."),
    ] if str(exc).startswith(prefix)), "Service unavailable. Please try again.")
except (LookupError, ValueError, TypeError, AttributeError, OverflowError):
    data["error"] = "Непълни данни. Опитай друг град или по-късно."
dashboard(key="route", data=data, on_submit_change=submit)
