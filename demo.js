// Static deployment adapter. Uses the same dashboard and URL contract as Streamlit.
import render from "./dashboard.js";
import { createConfiguredProviders, clearProviderCache, forecastFields as keys } from "./providers.js";
// Backwards-compatible exports for existing tests and consumers.
export { get, routePoints, validateForecast } from "./providers.js";
const providers = createConfiguredProviders();
const now = () => Math.floor(Date.now() / 1000);
async function resolve(d, key, services) {
  const name = d[key].trim();
  if (name.length < 2) throw Error("city");
  const places = await services.geocoding.search(name, {
    count: d[key + "Choice"] ? 100 : 8,
    language: /[А-я]/.test(name) ? "bg" : "en",
  });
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
export async function plan(d, services = providers) {
  d.routingProvider = services.routing.id || "osrm";
  d.weatherProvider = services.weather.id || "open-meteo";
  const origin = await resolve(d, "origin", services);
  const start = now(),
    first = Math.ceil(start / 1800) * 1800;
  d.zone = origin.zone;
  d.times = Array.from({ length: 240 }, (_, i) => [
    first + i * 1800,
    clock(first + i * 1800, d.zone),
  ]);
  if (d.city) {
    const report = (await services.weather.hourly([origin])).get(String(origin.pos));
    d.rows = report.hourly.time
      .filter((t) => t > start - 3600 && t <= start + 119 * 3600)
      .map((t) => ({ ...reading(report, t), name: origin.name }));
    if (!d.rows.length) throw Error("range");
    return;
  }
  const stops = [];
  for (const k of ["via1", "via2"].filter(k => d[k].trim())) stops.push(await resolve(d,k,services));
  const places = [origin, ...stops, await resolve(d, "destination", services)];
  if (places.some((p, i) => i > 0 && String(p.pos) === String(places[i-1].pos))) throw Error("same");
  if (d.depart && (d.depart < start || d.depart >= first + 432000)) {
    d.expired = true;
    d.depart = 0;
  }
  const depart = d.depart || start;
  const routes = await services.routing.alternatives(places,{depart:d.depart || null});
  if (!routes?.length) throw Error("route");
  const list = routes.map(route => route.points);
  const reports = await services.weather.hourly(list.flat());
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
  d.path = route.path;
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
let exampleData;
async function show(params) {
  if (params.refresh) clearProviderCache();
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
    if (d.city || d.destination.trim()) {
      await plan(d);
      if (!d.city && d.origin === "Rome" && d.destination === "Munich") exampleData = {...d};
    } else {
      const example = exampleData || {lang:"en",city:false,origin:"Rome",destination:"Munich",via1:"",via2:"",alt:0,depart:0};
      if (!exampleData) { await plan(example); exampleData = {...example}; }
      for (const key of ["rows","path","distance","duration","later","options","zone","weatherProvider","routingProvider"]) d[key] = example[key];
      d.example = true;
      d.focusDestination = params.focusDestination === true;
    }
  } catch (e) {
    const errors = {
      city: ["Провери имената на градовете.", "Check the city names."],
      same: ["Избери различни градове.", "Choose different locations."],
      range: ["Избери по-ранно тръгване.", "Choose an earlier departure."],
      route: ["Няма маршрут или данните за него са непълни.", "No route available or route data is incomplete."],
      rate: ["Достигнат е лимитът за заявки. Опитай по-късно.", "Rate limit reached. Try again later."],
      quota: ["Достигнат е лимитът на услугата.", "Provider quota reached. Try again later."],
      busy: ["Услугата е заета.", "Service is busy. Please try again shortly."],
      plan: ["Прогнозата не покрива целия период.", "The forecast provider does not cover the required period."],
      data: ["Непълни данни за времето. Опитай отново.", "Incomplete weather data. Please try again."],
    };
    [d.error, d.errorEN] = errors[e.message] || [
      "Временна грешка. Опитай отново.",
      "Service unavailable. Please try again.",
    ];
  }
  if (sequence !== request) return;
  if (!d.error && !d.autoLocate && !d.city) {
    const saved = {origin:d.origin,destination:d.destination,via1:d.via1,via2:d.via2,originChoice:d.originChoice,destinationChoice:d.destinationChoice,via1Choice:d.via1Choice,via2Choice:d.via2Choice};
    try { localStorage.setItem("wr-last-route", JSON.stringify(saved)); } catch {}
  }
  cleanup?.();
  document.documentElement.lang = d.lang;
  cleanup = render({
    parentElement: document,
    data: d,
    geocoder: providers.geocoding,
    setTriggerValue: (_, p) => show(p),
  });
}
if (typeof document !== "undefined") {
  const initial = Object.fromEntries(new URLSearchParams(location.search));

  const explicitTrip = ["origin","destination","via1","via2","originChoice","destinationChoice","via1Choice","via2Choice","depart","alt"].some(k => k in initial);
  let saved = null;
  if (!explicitTrip) try {
    const value = JSON.parse(localStorage.getItem("wr-last-route"));
    if (value && typeof value.origin === "string" && typeof value.destination === "string") {
      saved = Object.fromEntries(Object.entries(value).filter(([k,v]) => ["origin","destination","via1","via2","originChoice","destinationChoice","via1Choice","via2Choice"].includes(k) && typeof v === "string"));
    }
  } catch {}
  show({...saved, ...initial, autoLocate: !explicitTrip && !saved});
}

