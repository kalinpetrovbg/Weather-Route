// Static deployment adapter. Uses the same dashboard and URL contract as Streamlit.
import render from "./dashboard.js";
const cache = new Map();
const now = () => Math.floor(Date.now() / 1000);
async function get(url, params, ttl = 900) {
  const key = url + "?" + new URLSearchParams(params);
  if (cache.get(key)?.until > now()) return cache.get(key).value;
  const res = await fetch(key, { signal: AbortSignal.timeout(18000) });
  if (!res.ok) throw Error(res.status);
  const value = await res.json();
  if (cache.size >= 50) cache.delete(cache.keys().next().value);
  cache.set(key, { value, until: now() + ttl });
  return value;
}
async function resolve(d, key) {
  const name = d[key].trim();
  if (name.length < 2) throw Error("city");
  const { results = [] } = await get(
    "https://geocoding-api.open-meteo.com/v1/search",
    { name, count: 8, language: /[А-я]/.test(name) ? "bg" : d.lang },
    86400,
  );
  const places = results.filter((p) => p.timezone);
  if (!places.length) throw Error("city");
  const labels = places.map(
    (p) =>
      [...new Set([p.name, p.admin1, p.country].filter(Boolean))].join(", ") +
      " (" +
      p.latitude.toFixed(2) +
      ", " +
      p.longitude.toFixed(2) +
      ")",
  );
  d[key + "List"] = labels;
  const idx = Math.max(
    0,
    labels.findIndex(
      (l) => l.split(" (").at(-1) === d[key + "Choice"]?.split(" (").at(-1),
    ),
  );
  d[key + "Choice"] = labels[idx];
  const p = places[idx];
  return { pos: [p.longitude, p.latitude], name: p.name, zone: p.timezone };
}
function routePoints(route, places) {
  let offset = 0,
    elapsed = 0,
    dist = 0;
  const points = [];
  route.legs.forEach((leg, j) => {
    const a = leg.annotation,
      count = Math.min(9, Math.ceil(leg.duration / 2700));
    if (!count) throw Error("route");
    let t = 0,
      m = 0,
      next = 1;
    const total = a.duration.reduce((acc, x) => acc + x, 0);
    function point(i, name) {
      points.push({
        pos: route.geometry.coordinates[offset + i],
        name: name || "км " + Math.round((dist + m) / 1000),
        elapsed: Math.round(elapsed + (t / total) * leg.duration),
      });
    }
    if (!j) point(0, places[0].name);
    a.duration.forEach((v, i) => {
      t += v;
      m += a.distance[i];
      if (i === a.duration.length - 1) point(i + 1, places[j + 1].name);
      else if (next < count && t >= (total * next) / count) {
        point(i + 1);
        next = Math.floor((t * count) / total) + 1;
      }
    });
    elapsed += leg.duration;
    dist += leg.distance;
    offset += a.duration.length;
  });
  return points;
}
const keys = [
  "temperature_2m",
  "apparent_temperature",
  "relative_humidity_2m",
  "precipitation_probability",
  "wind_speed_10m",
  "weather_code",
];
async function forecasts(points) {
  const unique = [
    ...new Map(points.map((p) => [String(p.pos), p.pos])).values(),
  ];
  const out = new Map();
  for (let n = 0; n < unique.length; n += 10) {
    const batch = unique.slice(n, n + 10);
    const result = await get("https://api.open-meteo.com/v1/forecast", {
      latitude: batch.map((p) => p[1]),
      longitude: batch.map((p) => p[0]),
      hourly: keys,
      forecast_days: 7,
      timeformat: "unixtime",
      timezone: "auto",
    });
    batch.forEach((pos, i) =>
      out.set(String(pos), Array.isArray(result) ? result[i] : result),
    );
  }
  return out;
}
const formats = new Map();
function clock(t, zone) {
  if (!formats.has(zone))
    formats.set(
      zone,
      new Intl.DateTimeFormat("en-GB", {
        timeZone: zone,
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
      }),
    );
  return formats
    .get(zone)
    .format(t * 1000)
    .replace("/", ".")
    .replace(",", "");
}
function condition(c) {
  if (c == null) return "—";
  if (c === 0) return "Ясно";
  if (c <= 2) return "Разкъсана облачност";
  if (c === 3) return "Облачно";
  if (c <= 48) return "Мъгла";
  if ([56, 57, 66, 67].includes(c)) return "Леден дъжд";
  if (c <= 55) return "Ръмеж";
  if (c <= 65 || [80, 81, 82].includes(c)) return "Дъжд";
  if (c <= 86) return "Сняг";
  return "Буря";
}
function reading(report, stamp) {
  const h = report.hourly;
  const i = Math.ceil((stamp - h.time[0]) / 3600 - 0.5);
  if (h.time[i] == null || Math.abs(h.time[i] - stamp) > 1800)
    throw Error("range");
  const [temp, feels, rh, rain, wind, code] = keys.map((k) => h[k][i]);
  return {
    Час: clock(stamp, report.timezone),
    Време: condition(code),
    "°C": temp,
    "Усеща се °C": feels,
    "Влажност %": rh,
    "Валеж %": rain,
    "Вятър км/ч": wind,
  };
}
async function plan(d) {
  const origin = await resolve(d, "origin");
  const start = now(),
    first = Math.ceil(start / 1800) * 1800;
  d.zone = origin.zone;
  d.times = Array.from({ length: 240 }, (_, i) => [
    first + i * 1800,
    clock(first + i * 1800, d.zone),
  ]);
  if (d.city) {
    const report = (await forecasts([origin])).get(String(origin.pos));
    d.rows = report.hourly.time
      .filter((t) => t > start - 3600 && t <= start + 119 * 3600)
      .map((t) => ({ ...reading(report, t), name: origin.name }));
    return;
  }
  const stops = await Promise.all(
    ["via1", "via2"].filter((k) => d[k].trim()).map((k) => resolve(d, k)),
  );
  const places = [origin, ...stops, await resolve(d, "destination")];
  const coords = places.map((p) => String(p.pos));
  if (coords.some((c, i) => c === coords[i - 1])) throw Error("same");
  const { routes } = await get(
    "https://router.project-osrm.org/route/v1/driving/" + coords.join(";"),
    {
      overview: "full",
      geometries: "geojson",
      annotations: "duration,distance",
      radiuses: places.map(() => "5000").join(";"),
      alternatives: true,
    },
    3600,
  );
  if (!routes?.length) throw Error("route");
  const list = routes.slice(0, 3).map((r) => routePoints(r, places));
  const reports = await forecasts(list.flat());
  if (d.depart && (d.depart < start || d.depart >= first + 432000)) {
    d.expired = true;
    d.depart = 0;
  }
  const depart = d.depart || start;
  const sample = (pts, delay) =>
    pts.map((p) => ({
      ...p,
      ...reading(reports.get(String(p.pos)), depart + p.elapsed + delay),
    }));
  function peak(pts, delay) {
    const values = sample(pts, delay).map((r) => r["Валеж %"]);
    return values.includes(null) ? null : Math.max(...values);
  }
  d.options = list.map((pts, i) => [
    Math.round(routes[i].distance / 1000),
    Math.round(routes[i].duration / 60),
    peak(pts, 0),
  ]);
  d.alt = Math.min(d.alt, list.length - 1);
  const route = routes[d.alt],
    minutes = Math.round(route.duration / 60);
  d.rows = sample(list[d.alt], 0);
  d.path = route.geometry.coordinates;
  d.distance = (route.distance / 1000).toFixed(1);
  d.duration =
    Math.floor(minutes / 60) +
    " ч " +
    String(minutes % 60).padStart(2, "0") +
    " мин";
  d.later = [0, 3600, 7200].map((delay) => {
    const when = clock(depart + delay, d.zone).slice(0, 11);
    try {
      return [when, peak(list[d.alt], delay)];
    } catch {
      return [when, null];
    }
  });
}
let cleanup,
  request = 0;
async function show(params) {
  if (params.refresh) cache.clear();
  const sequence = ++request;
  const d = {
    lang: params.lang === "en" ? "en" : "bg",
    city: String(params.city) === "true",
    alt: [1, 2].includes(+params.alt) ? +params.alt : 0,
    depart: Number.isSafeInteger(+params.depart) ? +params.depart : 0,
  };
  for (const [k, v] of Object.entries({
    origin: "София",
    destination: "Бургас",
    via1: "",
    via2: "",
  })) {
    d[k] = (params[k] ?? v).slice(0, 80);
    d[k + "Choice"] = (params[k + "Choice"] || "").slice(0, 250);
  }
  if (location.origin === "https://appassets.androidplatform.net" && !navigator.onLine) {
    d.error = "Няма интернет. Включи връзката и натисни Обнови.";
    d.errorEN = "Offline. Reconnect and tap Refresh.";
  } else try {
    await plan(d);
  } catch (e) {
    const errors = {
      city: ["Провери имената на градовете.", "Check the city names."],
      same: ["Избери различни градове.", "Choose different locations."],
      range: ["Избери по-ранно тръгване.", "Choose an earlier departure."],
      route: ["Няма маршрут.", "No route available."],
    };
    [d.error, d.errorEN] = errors[e.message] || [
      "Временна грешка. Опитай отново.",
      "Service unavailable. Please try again.",
    ];
  }
  if (sequence !== request) return;
  cleanup?.();
  document.documentElement.lang = d.lang;
  cleanup = render({
    parentElement: document,
    data: d,
    setTriggerValue: (_, p) => show(p),
  });
}
const initial = Object.fromEntries(new URLSearchParams(location.search));
if (location.origin === "https://appassets.androidplatform.net") {
  initial.lang = localStorage.getItem("weather-route.lang") ||
    (navigator.language.startsWith("bg") ? "bg" : "en");
}
show(initial);
