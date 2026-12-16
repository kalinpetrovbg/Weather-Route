// Static deployment adapter. Uses the same dashboard and URL contract as Streamlit.
import render from "./dashboard.js";
const cache = new Map();
const now = () => Math.floor(Date.now() / 1000);
export async function get(url, params, ttl = 900, transport = fetch) {
  const key = url + "?" + new URLSearchParams(params);
  if (cache.get(key)?.until > now()) return cache.get(key).value;
  let res;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      res = await transport(key, { signal: AbortSignal.timeout(10000) });
    } catch (error) {
      if (attempt === 1) throw Error("unavailable", { cause: error });
      continue;
    }
    if (res.ok) break;
    if (res.status === 429) throw Error("rate");
    if (attempt === 1 || ![502, 503, 504].includes(res.status))
      throw Error("unavailable");
  }
  const value = await res.json().catch(() => { throw Error("data"); });
  if (cache.size >= 50) cache.delete(cache.keys().next().value);
  cache.set(key, { value, until: now() + ttl });
  return value;
}
async function resolve(d, key) {
  const name = d[key].trim();
  if (name.length < 2) throw Error("city");
  const { results = [] } = await get(
    "https://geocoding-api.open-meteo.com/v1/search",
    { name, count: d[key + "Choice"] ? 100 : 8, language: /[А-я]/.test(name) ? "bg" : "en" },
    86400,
  );
  const places = results.filter((p) => p.timezone && typeof p.name === "string" &&
    Number.isFinite(p.latitude) && Math.abs(p.latitude) <= 90 &&
    Number.isFinite(p.longitude) && Math.abs(p.longitude) <= 180);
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
export function routePoints(route, places) {
  const geometry = route.geometry?.coordinates;
  if (!Array.isArray(geometry) || route.legs?.length !== places.length - 1 ||
      geometry.some(p => !Array.isArray(p) || p.length !== 2 ||
        !p.every(Number.isFinite) || Math.abs(p[0]) > 180 || Math.abs(p[1]) > 90))
    throw Error("route");
  let offset = 0,
    elapsed = 0,
    dist = 0;
  const points = [];
  route.legs.forEach((leg, j) => {
    const a = leg.annotation,
      count = Math.min(9, Math.ceil(leg.duration / 2700));
    if (!count || !Number.isFinite(leg.duration) || leg.duration <= 0 ||
        !Number.isFinite(leg.distance) || leg.distance <= 0 ||
        !Array.isArray(a?.duration) || !Array.isArray(a?.distance) ||
        a.duration.length !== a.distance.length || !a.duration.length ||
        offset + a.duration.length >= geometry.length ||
        [...a.duration, ...a.distance].some(v => !Number.isFinite(v) || v < 0))
      throw Error("route");
    let t = 0,
      m = 0,
      next = 1;
    const total = a.duration.reduce((acc, x) => acc + x, 0);
    if (total <= 0) throw Error("route");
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
  if (offset !== geometry.length - 1 || !points.length) throw Error("route");
  return points;
}
const keys = [
  "temperature_2m",
  "apparent_temperature",
  "relative_humidity_2m",
  "precipitation_probability",
  "wind_speed_10m",
  "weather_code",
  "precipitation",
  "wind_gusts_10m",
  "visibility",
  "snowfall",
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
      temperature_unit: "celsius",
      wind_speed_unit: "kmh",
      precipitation_unit: "mm",
      forecast_days: 7,
      timeformat: "unixtime",
      timezone: "auto",
    });
    const series = Array.isArray(result) ? result : [result];
    if (series.length !== batch.length) throw Error("data");
    series.forEach(validateForecast);
    batch.forEach((pos, i) => out.set(String(pos), series[i]));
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
export function condition(c) {
  if (c == null) return "—";
  if (c === 0) return "Ясно";
  if ([1, 2].includes(c)) return "Разкъсана облачност";
  if (c === 3) return "Облачно";
  if ([45, 48].includes(c)) return "Мъгла";
  if ([56, 57, 66, 67].includes(c)) return "Леден дъжд";
  if ([51, 53, 55].includes(c)) return "Ръмеж";
  if ([61, 63, 65, 80, 81, 82].includes(c)) return "Дъжд";
  if ([71, 73, 75, 77, 85, 86].includes(c)) return "Сняг";
  if ([95, 96, 99].includes(c)) return "Буря";
  return "—";
}
export function validateForecast(report) {
  const h = report?.hourly;
  if (!Array.isArray(h?.time) || !h.time.length ||
      h.time.some((v, i) => !Number.isFinite(v) || (i > 0 && v <= h.time[i - 1])) ||
      keys.some(k => !Array.isArray(h[k]) || h[k].length !== h.time.length ||
        h[k].some(v => v !== null && !Number.isFinite(v))))
    throw Error("data");
  try { clock(h.time[0], report.timezone); } catch { throw Error("data"); }
  if (typeof report.timezone !== "string" || !report.timezone) throw Error("data");
}
// Match Python: nearest integer, half-degree ties away from zero.
export function roundTemperature(value) {
  if (value == null) return null;
  const magnitude = Math.abs(value);
  const whole = Math.floor(magnitude);
  const rounded = whole + Number(magnitude - whole >= 0.5);
  return value < 0 && rounded !== 0 ? -rounded : rounded;
}
export function reading(report, stamp) {
  const h = report?.hourly;
  if (!h?.time?.length || !Number.isFinite(stamp)) throw Error("data");
  let lo = 0, hi = h.time.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (h.time[mid] < stamp) lo = mid + 1;
    else hi = mid;
  }
  const i = lo > 0 && (lo === h.time.length ||
    stamp - h.time[lo - 1] <= h.time[lo] - stamp) ? lo - 1 : lo;
  if (h.time[i] == null || Math.abs(h.time[i] - stamp) > 1800)
    throw Error("range");
  const [temp, feels, rh, rain, wind, code, precipitation, windGusts, visibility, snowfall] = keys.map((k) => h[k][i]);
  return {
    Час: clock(stamp, report.timezone),
    timestamp: stamp,
    Време: condition(code),
    "°C": roundTemperature(temp),
    "Усеща се °C": roundTemperature(feels),
    "Влажност %": rh,
    "Валеж %": rain,
    "Вятър км/ч": wind,
    weatherCode: code, rawTemperature: temp, precipitation, windGusts, visibility, snowfall,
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
    if (!d.rows.length) throw Error("range");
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
      return [when, peak(list[d.alt], delay), depart + delay];
    } catch {
      return [when, null, depart + delay];
    }
  });
}
let cleanup,
  request = 0;
async function show(params) {
  if (params.refresh) cache.clear();
  const sequence = ++request;
  const d = {
    lang: "en",
    autoLocate: params.autoLocate === true,
    city: String(params.city) === "true",
    alt: [1, 2].includes(+params.alt) ? +params.alt : 0,
    depart: Number.isSafeInteger(+params.depart) ? +params.depart : 0,
  };
  for (const [k, v] of Object.entries({
    origin: "Rome",
    destination: "Munich",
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
      route: ["Няма маршрут или данните за него са непълни.", "No route available or route data is incomplete."],
      rate: ["Достигнат е лимитът за заявки. Опитай по-късно.", "Rate limit reached. Try again later."],
      data: ["Непълни данни за времето. Опитай отново.", "Incomplete weather data. Please try again."],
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
if (typeof document !== "undefined") {
  const initial = Object.fromEntries(new URLSearchParams(location.search));

  const explicitTrip = ["origin","destination","via1","via2","originChoice","destinationChoice","via1Choice","via2Choice","depart","alt"].some(k => k in initial);
  show({...initial, autoLocate: !explicitTrip});
}
