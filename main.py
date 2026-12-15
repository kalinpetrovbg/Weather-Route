"""Streamlit entry point for Weather Route."""
from datetime import datetime
from math import ceil, log2
from time import time
from zoneinfo import ZoneInfo

import pydeck as pdk
import streamlit as st

from backend import ForecastError, cities, directions, forecast, reading

st.set_page_config(page_title="Weather Route", page_icon="🌦️", layout="wide")
lookup = st.cache_data(ttl=86400, max_entries=150, show_spinner=False)(cities)
road = st.cache_data(ttl=3600, max_entries=30, show_spinner=False)(directions)
weather = st.cache_data(ttl=900, max_entries=60, show_spinner=False)(forecast)


def place(column, label, default):
    with column:
        query = st.text_input(label, default, max_chars=80).strip()
        if len(query) < 2:
            st.info("Въведи поне две букви.")
            st.stop()
        matches = lookup(query)
        if not matches:
            st.warning("Няма намерен град. Провери изписването.")
            st.stop()
        choice = st.selectbox("Населено място", list(matches), key=label)
        return choice.split(",")[0], matches[choice]


def peak(rows):
    values = [r["Валеж %"] for r in rows]
    return None if None in values else max(values)


def display_map(path, points, rows):
    pins = []
    for (pos, _, _), row in zip(points, rows):
        rain = row["Валеж %"]
        color = ([118, 127, 145] if rain is None else [223, 87, 47] if rain >= 60
                 else [230, 159, 21] if rain >= 30 else [0, 136, 117])
        pins.append(dict(pos=pos, color=color, label=str(row["№"]),
                         info=f"{row['Точка']} · {row['Час']}\n{row['Време']} · {row['°C']} °C"))
    xs, ys = zip(*path)
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * 2.8, .015)
    view = pdk.ViewState(longitude=(max(xs) + min(xs)) / 2,
                         latitude=(max(ys) + min(ys)) / 2, zoom=max(0, log2(295 / span)))
    layers = [
        pdk.Layer("PathLayer", data=[{"route": path}], get_path="route",
                  get_color=[45, 93, 197], width_min_pixels=5),
        pdk.Layer("ScatterplotLayer", data=pins, get_position="pos", get_fill_color="color",
                  radius_min_pixels=14, radius_max_pixels=14, pickable=True),
        pdk.Layer("TextLayer", data=pins, get_position="pos", get_text="label",
                  get_color=[255, 255, 255], get_size=14),
    ]
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_style="light",
                             tooltip={"text": "{info}"}), height=365)
    st.caption("Вероятност за валеж · 🟢 под 30%　🟡 30–59%　🟠 60% и повече　⚪ няма данни")


def trip():
    left, right = st.columns(2)
    origin, start = place(left, "От", "София")
    destination, end = place(right, "До", "Бургас")
    zone = ZoneInfo(start[2])
    now = int(time())
    first = ceil(now / 1800) * 1800
    options = [0] + list(range(first, first + 5 * 86400, 1800))
    depart = st.selectbox(f"Тръгване · {start[2]}", options,
                          format_func=lambda t: "Сега" if not t else
                          datetime.fromtimestamp(t, zone).strftime("%d.%m · %H:%M %Z")) or now
    with st.spinner("Изчислявам маршрута и прогнозата…"):
        path, points = road(start, end)
        series = weather([p[0] for p in points])

    def sample(delay):
        return [reading(item, depart + elapsed + delay)
                for (_, elapsed, _), item in zip(points, series)]

    rows = sample(0)
    for i, (row, (_, _, km)) in enumerate(zip(rows, points)):
        name = origin if not i else destination if i == len(rows) - 1 else f"км {km:.0f}"
        rows[i] = {"№": i + 1, "Точка": name, **row}
    st.subheader(f"{origin} → {destination}")
    _, duration, distance = points[-1]
    h, m = divmod(round(duration / 60), 60)
    a, b, c = st.columns(3)
    a.metric("Разстояние", f"{distance:.1f} км")
    b.metric("Време зад волана", f"{h} ч {m:02} мин")
    c.metric("Пристигане", rows[-1]["Час"])
    display_map(path, points, rows)
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Местни часове на преминаване. Прогнозата е за най-близкия кръгъл час. "
               "Времето за път е ориентировъчно, без трафик на живо и почивки.")
    st.subheader("А ако тръгнеш по-късно?")
    st.caption("Най-висока вероятност за валеж сред проверените точки при всяко тръгване.")
    for col, delay in zip(st.columns(3), range(3)):
        try:
            risk = peak(sample(delay * 3600))
        except ForecastError:
            risk = None
        clock = datetime.fromtimestamp(depart + delay * 3600, zone)
        col.metric(clock.strftime("%d.%m · %H:%M"), "—" if risk is None else f"{risk}%")


def city():
    _, location = place(st.container(), "Град", "София")
    days = st.slider("Дни", 1, 5, 2)
    item = weather([location[:2]])[0]
    now = int(time())
    rows = [reading(item, t) for t in item["hourly"]["time"]
            if now - 3600 < t <= now + days * 86400 - 3600]
    st.line_chart(rows, x="Час", y=["°C", "Усеща се °C"])
    st.dataframe(rows, hide_index=True, width="stretch")


st.title("Weather Route")
st.caption("Прогноза за местата, през които ще минеш, в часа, в който ще си там.")
mode = st.radio("Прогноза", ["С кола", "В града"], horizontal=True, label_visibility="collapsed")
try:
    trip() if mode == "С кола" else city()
except ForecastError as exc:
    st.error(str(exc))
except (LookupError, ValueError, TypeError, AttributeError, OverflowError):
    st.error("Получени са непълни данни. Опитай друг град или по-късно.")
st.caption("Време и градове · [Open-Meteo](https://open-meteo.com/) и GeoNames　"
           "Маршрут · [OSRM](https://project-osrm.org/) · "
           "[© OpenStreetMap](https://www.openstreetmap.org/copyright)")
