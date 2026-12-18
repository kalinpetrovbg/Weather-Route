// Provider boundary for the shared Web/Android planner.
// All positions are [longitude, latitude]; durations are seconds, distances metres.
// All hourly timestamps are Unix seconds, with an explicit IANA timezone.
const cache = new Map();
const now = () => Math.floor(Date.now() / 1000);
export async function get(url, params, ttl = 900, transport = fetch, signal) {
  signal?.throwIfAborted();
  const key = url + "?" + new URLSearchParams(params);
  if (cache.get(key)?.until > now()) return cache.get(key).value;
  let res;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      res = await transport(key, { signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000), credentials: "omit" });
    } catch (error) {
      if (signal?.aborted) throw error;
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
export function clearProviderCache() {
  cache.clear();
}

export function routePoints(route, places) {
  const geometry = route?.geometry?.coordinates;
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
export const forecastFields = Object.freeze([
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
]);
export function validateForecast(report) {
  const h = report?.hourly;
  if (!Array.isArray(h?.time) || !h.time.length ||
      h.time.some((v, i) => !Number.isFinite(v) || (i > 0 && v <= h.time[i - 1])) ||
      forecastFields.some(k => !Array.isArray(h[k]) || h[k].length !== h.time.length ||
        h[k].some(v => v !== null && !Number.isFinite(v))))
    throw Error("data");
  if (typeof report.timezone !== "string" || !report.timezone) throw Error("data");
  try { new Intl.DateTimeFormat("en-GB", {timeZone: report.timezone}); }
  catch { throw Error("data"); }
}

const validCoordinate = (value, limit) => Number.isFinite(value) && Math.abs(value) <= limit;

// Geocoding contract: normalized city records. No API credentials in the client.
export function openMeteoGeocoder(request = get) {
  return {
    id: "open-meteo-geocoding",
    async search(name, {count = 8, language = "en", countryCode, signal} = {}) {
      const params = {name, count, language};
      if (countryCode) params.countryCode = countryCode;
      const result = await request("https://geocoding-api.open-meteo.com/v1/search",
        params, 86400, undefined, signal);
      if (result?.results == null) return [];
      if (!Array.isArray(result.results)) throw Error("data");
      return result.results.filter(p => p && typeof p.name === "string" &&
        typeof p.timezone === "string" && p.timezone &&
        validCoordinate(p.latitude, 90) && validCoordinate(p.longitude, 180))
        .map(({name, latitude, longitude, timezone, admin1, country, country_code}) =>
          ({name, latitude, longitude, timezone, admin1, country, country_code}));
    },
  };
}

// Routing contract: alternatives with geometry and sampled, cumulative road ETA.
// Do not invent additional routes or infer times from straight-line distances.
export function osrmRouter(request = get) {
  return {
    id: "osrm",
    async alternatives(places) {
      const coords = places.map(p => String(p.pos));
      if (coords.some((c, i) => c === coords[i - 1])) throw Error("same");
      const result = await request(
        "https://router.project-osrm.org/route/v1/driving/" + coords.join(";"),
        {
          overview: "full",
          geometries: "geojson",
          annotations: "duration,distance",
          radiuses: places.map(() => "5000").join(";"),
          alternatives: true,
        }, 3600);
      if (!Array.isArray(result?.routes) || !result.routes.length) throw Error("route");
      return result.routes.slice(0, 3).map(route => {
        if (!Number.isFinite(route?.distance) || route.distance <= 0 ||
            !Number.isFinite(route.duration) || route.duration <= 0) throw Error("route");
        return {distance: route.distance, duration: route.duration,
          path: route.geometry?.coordinates, points: routePoints(route, places)};
      });
    },
  };
}

// Weather contract: a Map from position string to canonical hourly forecast.
// Provider-specific batching stays here, rather than in the trip planner.
export function openMeteoWeather(request = get) {
  return {
    id: "open-meteo",
    async hourly(points) {
      const unique = [...new Map(points.map(p => [String(p.pos), p.pos])).values()];
      const out = new Map();
      for (let n = 0; n < unique.length; n += 10) {
        const batch = unique.slice(n, n + 10);
        const result = await request("https://api.open-meteo.com/v1/forecast", {
          latitude: batch.map(p => p[1]),
          longitude: batch.map(p => p[0]),
          hourly: forecastFields,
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
    },
  };
}

// Inject a single adapter without changing the others or the UI. Future
// credentialed adapters must call our own HTTPS gateway, not expose keys here.
export function createProviders({
  request = get,
  geocoding = openMeteoGeocoder(request),
  routing = osrmRouter(request),
  weather = openMeteoWeather(request),
} = {}) {
  return Object.freeze({geocoding, routing, weather});
}

// P08: explicitly selected HTTPS gateway. No client secrets, redirects,
// retries, cookies, or implicit fallback to another provider.
export const GATEWAY_ROLLOUT = Object.freeze({
  origin: "https://api.weatherroute.kalin-petrov.com",
  geocoding: false,
  routing: false,
  weather: false,
});

function gatewayOrigin(value) {
  const url = new URL(value);
  if (url.protocol !== "https:" || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash)
    throw Error("configuration");
  return url.origin;
}
const gatewayErrors = new Set(["input", "same", "route", "location", "range",
  "plan", "rate", "quota", "data", "unavailable", "disabled", "busy", "unauthorized"]);
export function gatewayTransport(origin, transport = fetch) {
  const base = gatewayOrigin(origin);
  return async (path, body, {signal, timeout = 15000} = {}) => {
    if (!["/v1/capabilities", "/v1/geocode", "/v1/routes", "/v1/forecast"].includes(path))
      throw Error("configuration");
    signal?.throwIfAborted();
    let response;
    try {
      response = await transport(base + path, {
        method: body === undefined ? "GET" : "POST",
        ...(body === undefined ? {} : {headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}),
        credentials: "omit", redirect: "error", cache: "no-store",
        signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(timeout)]) : AbortSignal.timeout(timeout),
      });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw Error("unavailable");
    }
    const result = await response.json().catch(() => { throw Error("data"); });
    if (!response.ok) {
      const code = result?.detail?.code;
      throw Error(gatewayErrors.has(code) ? code : response.status === 429 ? "rate" : "unavailable");
    }
    return result;
  };
}

function gatewayPosition(pos) {
  return Array.isArray(pos) && pos.length === 2 &&
    validCoordinate(pos[0], 180) && validCoordinate(pos[1], 90);
}
function samePosition(a, b) {
  return gatewayPosition(a) && gatewayPosition(b) && a[0] === b[0] && a[1] === b[1];
}
function validZone(zone) {
  if (typeof zone !== "string" || !zone) return false;
  try { new Intl.DateTimeFormat("en-GB", {timeZone: zone}); return true; }
  catch { return false; }
}

export function gatewayGeocoder(call) {
  return {
    id: "geonames",
    async search(name, {count = 8, countryCode, signal} = {}) {
      // The English UI still accepts searchable Cyrillic and other aliases.
      const result = await call("/v1/geocode", {name, count, language:"en",
        ...(countryCode ? {countryCode} : {})}, {signal, timeout:15000});
      if (result?.provider !== "geonames" || !Array.isArray(result.results) || result.results.length > count ||
          result.results.some(p => !p || typeof p.name !== "string" || !p.name ||
            !validCoordinate(p.latitude,90) || !validCoordinate(p.longitude,180) || !validZone(p.timezone)))
        throw Error("data");
      return result.results;
    },
  };
}

export function gatewayRouter(call) {
  return {
    id: "tomtom-orbis",
    async alternatives(places, {depart = null} = {}) {
      const result = await call("/v1/routes", {
        places: places.map(({name,pos})=>({name,pos})), depart,
        maxAlternatives:2, traffic:"live",
      }, {timeout:55000});
      if (result?.provider !== "tomtom-orbis" || !Array.isArray(result.routes) ||
          result.routes.length === 0 || result.routes.length > 3) throw Error("route");
      for (const r of result.routes) {
        if (r?.provider !== "tomtom-orbis" ||
            !Number.isFinite(r.distance) || r.distance <= 0 ||
            !Number.isFinite(r.duration) || r.duration <= 0 ||
            !Array.isArray(r.path) || r.path.length < 2 || r.path.length > 1000000 ||
            !r.path.every(gatewayPosition) || !Array.isArray(r.points) ||
            r.points.length < places.length || r.points.length > 28 ||
            r.etaMethod !== "provider-progress-with-geometry-interpolation" ||
            !Number.isFinite(r.maxProgressGapSeconds) || r.maxProgressGapSeconds <= 0)
          throw Error("route");
        let last = -1, elapsed = -1;
        for (const p of r.points) {
          if (!Number.isInteger(p?.pathIndex) || p.pathIndex <= last || p.pathIndex >= r.path.length ||
              !samePosition(p.pos,r.path[p.pathIndex]) || !Number.isFinite(p.elapsed) ||
              p.elapsed < elapsed || p.elapsed > Math.round(r.duration) ||
              typeof p.name !== "string" || typeof p.etaInterpolated !== "boolean")
            throw Error("route");
          last = p.pathIndex; elapsed = p.elapsed;
        }
        if (r.points[0].pathIndex !== 0 || r.points[0].elapsed !== 0 ||
            last !== r.path.length - 1 || elapsed !== Math.round(r.duration) ||
            r.points[0].name !== places[0].name || r.points.at(-1).name !== places.at(-1).name)
          throw Error("route");
      }
      return result.routes;
    },
  };
}

export function gatewayWeather(call, provider = "open-meteo-development") {
  return {
    id: provider,
    async hourly(points) {
      const unique = [...new Map(points.map(p => [String(p.pos), p.pos])).values()];
      const out = new Map();
      for (let i=0; i<unique.length; i+=10) {
        const batch=unique.slice(i,i+10);
        const result=await call("/v1/forecast",{points:batch,days:7},{timeout:75000});
        if (result?.provider !== provider || result.days !== 7 ||
            !Array.isArray(result.reports) || result.reports.length !== batch.length)
          throw Error("data");
        result.reports.forEach((value,i)=>{
          if (!samePosition(value?.pos,batch[i]) || value.report?.provider !== provider) throw Error("data");
          validateForecast(value.report);
          out.set(String(batch[i]),value.report);
        });
      }
      return out;
    },
  };
}

// Pure composition: rollout toggles are checked in source, not a URL/user input.
// A capabilities mismatch fails explicitly rather than silently switching providers.
export function createConfiguredProviders(config = GATEWAY_ROLLOUT, transport = fetch) {
  if (!config.geocoding && !config.routing && !config.weather) return createProviders();
  const raw = gatewayTransport(config.origin, transport);
  let pending, capabilityUntil = 0;
  async function capabilities() {
    if (!pending || capabilityUntil <= Date.now()) {
      capabilityUntil = Date.now() + 60000;
      pending = raw("/v1/capabilities", undefined).catch(error => {
        pending = undefined; capabilityUntil = 0; throw error;
      });
    }
    const cap = await pending;
    if (cap?.apiVersion !== "1") throw Error("unavailable");
    return cap;
  }
  async function call(path, body, options) {
    options?.signal?.throwIfAborted();
    const cap = await capabilities();
    options?.signal?.throwIfAborted();
    if (path === "/v1/geocode" && cap.geocoding !== "geonames") throw Error("disabled");
    if (path === "/v1/routes" && cap.routing !== "tomtom-orbis") throw Error("disabled");
    if (path === "/v1/forecast" && (cap.weather !== "open-meteo-development" || cap.maxForecastDays < 7 ||
        cap.maxForecastPointsPerRequest < 10)) throw Error("plan");
    return raw(path, body, options);
  }
  return createProviders({
    ...(config.geocoding ? {geocoding:gatewayGeocoder(call)} : {}),
    ...(config.routing ? {routing:gatewayRouter(call)} : {}),
    ...(config.weather ? {weather:gatewayWeather(call)} : {}),
  });
}
