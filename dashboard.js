// Forecast-based driving weather advisory, not a road-surface or safety guarantee.
export function drivingRisk(row) {
  const { weatherCode: code, rawTemperature: temp, precipitation: rain,
    windGusts: gust, visibility: vis, snowfall: snow } = row;
  const wind = row["Вятър км/ч"];
  const finite = Number.isFinite;
  const issues = [];
  const add = (level, reason) => issues.push({ level, reason });
  if ([95, 96, 99].includes(code)) add(3, "Thunderstorm");
  if ([56, 57, 66, 67].includes(code)) add(3, "Freezing precipitation");
  if (code === 48) add(2, "Freezing fog");
  else if (code === 45) add(1, "Fog");
  if ([75, 86].includes(code) || (finite(snow) && snow >= 2)) add(2, "Heavy snow");
  else if ([73, 85].includes(code) || (finite(snow) && snow >= 1)) add(2, "Snowfall");
  else if ([71, 77].includes(code) || (finite(snow) && snow > 0)) add(1, "Light snow");
  if (finite(rain) && rain >= 25) add(3, "Extreme precipitation");
  else if ([65, 82].includes(code) || (finite(rain) && rain >= 7.5)) add(2, "Heavy precipitation");
  else if ([63, 81].includes(code) || (finite(rain) && rain >= 2.5)) add(1, "Moderate precipitation");
  if ((finite(gust) && gust >= 90) || (finite(wind) && wind >= 75)) add(3, "Severe wind");
  else if ((finite(gust) && gust >= 65) || (finite(wind) && wind >= 50)) add(2, "Strong wind");
  else if ((finite(gust) && gust >= 45) || (finite(wind) && wind >= 35)) add(1, "Gusty wind");
  if (finite(vis) && vis < 50) add(3, "Extremely low visibility");
  else if (finite(vis) && vis < 200) add(2, "Very low visibility");
  else if (finite(vis) && vis < 1000) add(1, "Low visibility");
  if (finite(temp) && temp <= 1 && ((finite(rain) && rain > 0) || (finite(snow) && snow > 0) || [45, 48, 51, 53, 55, 61, 63, 65, 71, 73, 75, 77, 80, 81, 82, 85, 86].includes(code)))
    add(2, "Possible ice");
  const incomplete = ![0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99].includes(code) ||
    ![temp, rain, wind, gust, vis, snow].every(finite);
  const level = issues.length ? Math.max(...issues.map(i => i.level)) : incomplete ? -1 : 0;
  const colors = { "-1": "#9ca7ba", 0: "#51e5d1", 1: "#ffcb71", 2: "#ff876f", 3: "#ff4757" };
  const labels = { "-1": "Incomplete data", 0: "No significant weather hazard forecast", 1: "Caution", 2: "High weather risk", 3: "Severe weather risk" };
  return { level, color: colors[level], label: labels[level], reasons: [...new Set(issues.sort((a,b) => b.level-a.level).map(i => i.reason))], incomplete };
}

// Streamlit's inline component does not import the static provider module.
const legacyGeocoder = {
  async search(name, {count, language, countryCode, signal} = {}) {
    const params = {name, count, language};
    if (countryCode) params.countryCode = countryCode;
    const response = await fetch("https://geocoding-api.open-meteo.com/v1/search?" +
      new URLSearchParams(params), {signal: signal || AbortSignal.timeout(10000), credentials: "omit"});
    if (!response.ok) throw Error("location");
    const data = await response.json();
    return Array.isArray(data.results) ? data.results : [];
  },
};
export default function render({ parentElement, data: d, setTriggerValue, geocoder = legacyGeocoder }) {
  const root = parentElement.querySelector("#weather");
  const $ = (sel) => root.querySelector(sel);
  const esc = (value) =>
    String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll('"', "&quot;");
  const icons = {
    settings: "M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7 M9.5 2h5l.6 3 2 .9 2.6-1.6 2 3.5-2.2 2 .2 2.4 2.3 2-2.5 4.3-2.8-.9-1.9 1.1-.7 3.3h-4.9l-.7-3.3-1.9-1.1-2.8.9-2.5-4.3 2.3-2 .2-2.4-2.2-2 2-3.5 2.6 1.6 2-.9Z",
    route:
      "M5 19h11a4 4 0 0 0 0-8H8a3 3 0 0 1 0-6h10 M15 2l3 3-3 3 M3 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    city: "M2 21h20M4 21V8h7v13m0-16V3h8v18M7 12h1m-1 4h1m6-9h2m-2 4h2m-2 4h2",
    pin: "M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 0-6 0 3 3 0 1 0 6 0",
    from: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    swap: "M3 8h17l-4-4M21 16H4l4 4",
    clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2",
    go: "M4 12h16m-6-6 6 6-6 6",
    wind: "M2 8h10a3 3 0 1 0-3-3M2 12h17a3 3 0 1 0-3-3M3 16h10a3 3 0 1 1-3 3",
    drop: "M12 2C10 6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8-7-12Z",
    rain: "M6 15a5 5 0 0 1 0-10 6 6 0 0 1 11 2 4 4 0 0 1 1 8M9 14l-2 6m6-6-2 6m6-6-2 6",
    fit: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
    back: "M15 6l-6 6 6 6",
    next: "M9 6l6 6-6 6",
    down: "M6 9l6 6 6-6",
    car: "M3 17h18v-6l-2-6H5l-2 6v6m0-6h18M6 17v2m12-2v2M6 14h2m8 0h2",
  };
  const icon = (key) =>
    `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[key]}"/></svg>`;
  const en = true, t = (_, english) => english;
  root.lang = "en";
  const conditions = {
    Ясно: "Clear",
    "Разкъсана облачност": "Partly cloudy",
    Облачно: "Cloudy",
    Мъгла: "Fog",
    "Леден дъжд": "Freezing rain",
    Ръмеж: "Drizzle",
    Дъжд: "Rain",
    Сняг: "Snow",
    Буря: "Thunderstorm",
  };
  const translateCondition = (value) => {
    const label = value.replace(/^[^А-Яа-я]+ /, "");
    return en ? conditions[label] || label : label;
  };
  const rows = d.rows || [];
  if (en)
    rows.forEach((r) => {
      r.name = r.name.replace(/^км /, "km ");
    });
  const val = (v, unit = "") => (v == null ? "—" : v + unit);
  const userZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const userClock = new Intl.DateTimeFormat("en-GB", {timeZone:userZone,day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZoneName:"short"});
  function displayClock(stamp, fallback = "") {
    if (!Number.isFinite(stamp)) return fallback;
    const parts = Object.fromEntries(userClock.formatToParts(new Date(stamp * 1000)).map(p=>[p.type,p.value]));
    return parts.day + "." + parts.month + " " + parts.hour + ":" + parts.minute + " " + parts.timeZoneName;
  }
  const rowClock = (r) => displayClock(r.timestamp, r["Час"]);
  const hour = (row) => rowClock(row).split(" ")[1];
  const zoneLabel = esc(userZone);
  const dayFormat = new Intl.DateTimeFormat("en-GB", {timeZone:userZone, weekday:"long", day:"numeric", month:"long", year:"numeric"});
  const dayGroups = [];
  if (d.city) {
    rows.forEach((r, i) => {
      const label = Number.isFinite(r.timestamp) ? dayFormat.format(new Date(r.timestamp * 1000)) : rowClock(r).slice(0, 5);
      if (dayGroups.at(-1)?.label !== label) dayGroups.push({label, entries: []});
      dayGroups.at(-1).entries.push({r, i});
    });
  }
  const riskText = (r) => {
    const risk = drivingRisk(r);
    return risk.label + (risk.reasons.length ? " · " + risk.reasons.join(", ") : "") +
      (risk.incomplete && risk.level >= 0 ? " · Some forecast data missing" : "");
  };
  const selectedPlaces = new Map();
  const suggestionsCache = new Map();
  const field = (
    key,
    title,
    ico,
  ) => `<label class="field">${icon(ico)}<span>${title}
    <input ${key.startsWith("via") ? "" : "required"} maxlength="80" minlength="2" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="suggest-${key}" name="${key}" ${key === "destination" ? 'placeholder="Enter destination"' : ""} value="${esc(d[key])}">
    <div class="suggestions" id="suggest-${key}" role="listbox" hidden></div></span>
    <div class="picker">${icon("down")}<select aria-label="${title} · ${t("населено място", "location")}" name="${key}Choice">
    ${(d[key + "List"] || []).map((s) => `<option ${s === d[key + "Choice"] ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></div></label>`;
  root.innerHTML = `<header><div class="brand" aria-label="Weather Route"><svg width="40" height="40" viewBox="0 0 40 40">
    <path d="M4 31 16 7Q20 0 24 7L36 31Q38 36 32 34L20 28 8 34Q2 36 4 31" fill="#52ebd4"/>
    <path d="M20 12 20 28 32 34Z" fill="#128d9d"/><path d="M20 12 20 28 8 34Z" fill="#126574"/></svg>
    Weather<span>Route</span></div>
    <nav><button type="button" class="${d.city ? "" : "on"}" aria-pressed="${!d.city}">${icon("route")}Route</button>
    <button type="button" class="${d.city ? "on" : ""}" aria-pressed="${!!d.city}">${icon("city")}City</button></nav>
    <div class="date" hidden>${new Intl.DateTimeFormat("en", { day: "numeric", month: "long", year: "numeric", timeZone: d.zone || "UTC" }).format(new Date())}</div><div class="actions"><div class="settings-wrap"><button type="button" id="settings-toggle" aria-label="Settings" title="Settings" aria-expanded="false" aria-controls="settings-panel">${icon("settings")}</button><div id="settings-panel" hidden><button type="button" id="locate">${icon("from")}Use my location</button></div></div><button id="share">${t("Сподели", "Share")}</button></div></header>
    <form class="${d.city ? "city" : ""}">${field("origin", d.city ? t("Град", "City") : t("От", "From"), "from")}
    ${
      d.city
        ? ""
        : `<button type="button" id="swap" aria-label="${t("Размени градовете", "Swap cities")}">${icon("swap")}</button>
      ${field("destination", t("До", "To"), "pin")}
      <label class="field depart">${icon("clock")}<span>${t("Тръгване", "Departure")} · Your time
      <select aria-label="${t("Тръгване", "Departure")}" name="depart"><option value="0">${t("Сега", "Now")}</option>
      ${(d.times || []).map(([v, s]) => `<option value="${v}" ${v === d.depart ? "selected" : ""}>${esc(displayClock(v,s))}</option>`).join("")}</select></span>${icon("down")}</label>`
    }
    <div class="route-actions"><button class="primary">${d.city ? t("Прогноза", "Forecast") : t("Покажи маршрута", "Show route")}</button></div>
    ${d.city ? "" : `<details class="via" ${d.via1 || d.via2 ? "open" : ""}><summary>${t("Междинни спирки", "Waypoints")}</summary><div>${field("via1", t("Спирка 1", "Stop 1"), "pin")}${field("via2", t("Спирка 2", "Stop 2"), "pin")}</div></details>`}</form>
    <small id="location-status" role="status" aria-live="polite"></small>
    <div class="user-timezone" aria-label="Your time zone">${icon("clock")}<span>Your time zone: ${zoneLabel}</span></div>
    <div id="options"></div>
    <div id="result"></div>
    <footer>${t("Прогноза от", "Forecast by")} ${d.weatherProvider === "weatherapi" ? '<a href="https://www.weatherapi.com/" target="_blank">WeatherAPI.com</a>' : '<a href="https://open-meteo.com/" target="_blank">Open-Meteo</a>'} · <a href="https://www.geonames.org/" target="_blank">GeoNames</a> (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank">CC BY 4.0</a>)　 /　 ${t("Маршрут от", "Route by")} ${d.routingProvider === "tomtom-orbis" ? '<a href="https://www.tomtom.com/" target="_blank">TomTom</a>' : '<a href="https://project-osrm.org/" target="_blank">OSRM</a>'}<div class="app-version" style="margin-top:8px;text-align:center;opacity:.8">WeatherRoute v1.0.21</div></footer>`;
  root
    .querySelectorAll("input")
    .forEach((input) => (input.onfocus = () => input.select()));
  const form = $("form");
  const settingsToggle = $("#settings-toggle"), settingsPanel = $("#settings-panel");
  function setSettings(open) {
    settingsPanel.hidden = !open;
    settingsToggle.setAttribute("aria-expanded", String(open));
  }
  settingsToggle.onclick = () => setSettings(settingsPanel.hidden);
  root.onclick = (event) => {
    if (!event.target.closest(".settings-wrap")) setSettings(false);
  };
  root.onkeydown = (event) => {
    if (event.key === "Escape" && !settingsPanel.hidden) {
      setSettings(false);
      settingsToggle.focus();
    }
  };
  // Suggestions are progressive enhancement: manual city entry remains available.
  for (const input of root.querySelectorAll("input[role=combobox]")) {
    const key = input.name, menu = $("#suggest-" + key);
    let timer, controller, sequence = 0, items = [], active = -1;
    const close = () => {
      clearTimeout(timer);
      controller?.abort();
      sequence++;
      items = [];
      active = -1;
      menu.hidden = true;
      menu.replaceChildren();
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    };
    const highlight = index => {
      active = index;
      for (const [i, el] of Array.from(menu.children).entries())
        el.setAttribute("aria-selected", String(i === index));
      const el = menu.children[index];
      if (el) {
        input.setAttribute("aria-activedescendant", el.id);
        el.scrollIntoView({ block: "nearest" });
      }
    };
    const choosePlace = place => {
      input.value = place.name;
      selectedPlaces.set(key, { name: place.name, label: place.label });
      const select = form.elements.namedItem(key + "Choice");
      select.replaceChildren(new Option(place.label, place.label, true, true));
      close();
      input.focus();
    };
    const display = list => {
      items = list;
      menu.replaceChildren();
      active = -1;
      input.removeAttribute("aria-activedescendant");
      for (const [i, place] of list.entries()) {
        const option = document.createElement("div");
        option.id = menu.id + "-" + i;
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        const name = document.createElement("strong");
        name.textContent = place.name;
        const region = document.createElement("small");
        region.textContent = place.region || place.coords;
        option.append(name, region);
        option.onpointerdown = event => event.preventDefault();
        option.onclick = () => choosePlace(place);
        menu.append(option);
      }
      menu.hidden = !list.length;
      input.setAttribute("aria-expanded", String(!!list.length));
    };
    input.addEventListener("input", () => {
      close();
      selectedPlaces.delete(key);
      const query = input.value.trim();
      if (Array.from(query).length < 3) return;
      const id = sequence;
      const language = /[А-я]/.test(query) ? "bg" : "en";
      const cacheKey = language + ":" + query.toLocaleLowerCase();
      timer = setTimeout(async () => {
        try {
          let list = suggestionsCache.get(cacheKey);
          if (!list) {
            controller = new AbortController();
            const results = await geocoder.search(query, {count: 8, language,
              signal: AbortSignal.any([controller.signal, AbortSignal.timeout(6000)])});
            list = results.filter(p => p.timezone &&
              typeof p.name === "string" && Number.isFinite(p.latitude) &&
              Number.isFinite(p.longitude)).map(p => {
              const region = [...new Set([p.admin1, p.country].filter(Boolean))]
                .filter(s => s !== p.name).join(", ");
              const coords = p.latitude.toFixed(2) + ", " + p.longitude.toFixed(2);
              return { name: p.name, region, coords,
                label: [...new Set([p.name, p.admin1, p.country].filter(Boolean))].join(", ") +
                  " (" + coords + ")" };
            });
            if (suggestionsCache.size >= 50) suggestionsCache.delete(suggestionsCache.keys().next().value);
            suggestionsCache.set(cacheKey, list);
          }
          if (sequence === id && input.isConnected && input.value.trim() === query) display(list);
        } catch { /* Keep manual entry usable during a provider outage. */ }
      }, 300);
    });
    input.addEventListener("keydown", event => {
      if (event.key === "Escape") { close(); return; }
      if (!items.length || menu.hidden) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        highlight(active < 0 ? (event.key === "ArrowDown" ? 0 : items.length - 1) :
          (active + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length);
      } else if (event.key === "Enter" && active >= 0) {
        event.preventDefault();
        choosePlace(items[active]);
      }
    });
    input.addEventListener("blur", close);
  }
  // One-shot consent; only city-centre data is stored or included in share links.
  const locate = $("#locate");
  const locationStatus = $("#location-status");
  let autoCancelled = false;
  const invitation = document.createElement("dialog");
  invitation.setAttribute("aria-label", "Personalize WeatherRoute");
  invitation.style.cssText = "padding:24px;margin:auto;position:fixed;inset:0;width:min(380px,calc(100% - 32px));box-sizing:border-box;border:1px solid #426477;border-radius:18px;background:#142333;color:#eef6ff;z-index:10000;box-shadow:0 20px 70px #0008";
  invitation.innerHTML = '<p>Personalize WeatherRoute with your current location.</p><button type="button">Use my location</button> <button type="button">Not now</button>';
  invitation.children[1].style.cssText = "background:#51e5d1;color:#102333;padding:12px 18px;border-radius:10px;font-weight:700";
  invitation.children[2].style.cssText = "padding:12px 18px";
  const modalStyle = document.createElement("style");
  modalStyle.textContent = "dialog::backdrop{background:rgba(5,10,20,.55)}";
  invitation.append(modalStyle);
  locationStatus.after(invitation);
  invitation.addEventListener("cancel", e => { e.preventDefault(); dismissInvitation(); });
  function dismissInvitation() {
    if (invitation.open) invitation.close();
    try { localStorage.setItem("wr-location-intro", "seen"); } catch {}
  }
  function cancelAutomatic() { autoCancelled = true; dismissInvitation(); }
  form.addEventListener("input", cancelAutomatic);
  form.addEventListener("change", cancelAutomatic);
  async function locateCity(automatic = false) {
    const input = form.elements.namedItem("origin");
    const initial = input.value;
    const select = form.elements.namedItem("originChoice");
    const initialChoice = select.value;
    if (!navigator.geolocation || !window.isSecureContext) {
      if (!automatic) locationStatus.textContent = "Location is unavailable. Enter a city manually.";
      return;
    }
    locate.disabled = true;
    locate.setAttribute("aria-busy", "true");
    locationStatus.textContent = "Finding your city…";
    try {
      const position = await new Promise((resolve, reject) =>
        navigator.geolocation.getCurrentPosition(resolve, reject, {
          enableHighAccuracy: false, timeout: 15000, maximumAge: 0
        }));
      if (!locate.isConnected || (automatic && autoCancelled)) return;
      const {latitude, longitude} = position.coords;
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude) ||
          Math.abs(latitude) > 90 || Math.abs(longitude) > 180) throw Error("location");
      const reverse = await fetch("https://api.bigdatacloud.net/data/reverse-geocode-client?" +
        new URLSearchParams({latitude, longitude, localityLanguage:"en"}), {
          signal: AbortSignal.timeout(10000), credentials:"omit"
        });
      if (!reverse.ok) throw Error("location");
      const place = await reverse.json();
      const city = [place.city, place.locality].find(v => typeof v === "string" && v.trim());
      const country = typeof place.countryCode === "string" && /^[A-Z]{2}$/.test(place.countryCode)
        ? place.countryCode : "";
      if (!city || !country) throw Error("location");
      const results = await geocoder.search(city, {count: 100, language: "en",
        countryCode: country, signal: AbortSignal.timeout(10000)});
      const distance = p => {
        const rad = Math.PI / 180;
        const h = Math.sin((p.latitude-latitude)*rad/2)**2 +
          Math.cos(latitude*rad)*Math.cos(p.latitude*rad)*Math.sin((p.longitude-longitude)*rad/2)**2;
        return 6371*2*Math.asin(Math.sqrt(Math.min(1,h)));
      };
      const candidates = results.filter(p => p.timezone && typeof p.name==="string" &&
        Number.isFinite(p.latitude) && Math.abs(p.latitude)<=90 &&
        Number.isFinite(p.longitude) && Math.abs(p.longitude)<=180 &&
        (!p.country_code || p.country_code===country));
      const exact = candidates.filter(p => p.name.trim().toLowerCase() === city.trim().toLowerCase() && distance(p)<=100);
      const nearest = (exact.length ? exact : candidates).sort((a,b)=>distance(a)-distance(b))[0];
      if (!nearest || distance(nearest)>100) throw Error("location");
      if (!locate.isConnected || (automatic && autoCancelled) || input.value!==initial || select.value!==initialChoice) return;
      const label = [...new Set([nearest.name,nearest.admin1,nearest.country].filter(Boolean))].join(", ") +
        " (" + nearest.latitude.toFixed(2) + ", " + nearest.longitude.toFixed(2) + ")";
      input.value = nearest.name;
      selectedPlaces.set("origin",{name:nearest.name,label});
      select.replaceChildren(new Option(label,label,true,true));
      setSettings(false);
      if (automatic) {
        const destination = form.elements.namedItem("destination");
        if (destination) {
          destination.value = "";
          form.elements.namedItem("destinationChoice").replaceChildren();
          setTriggerValue("submit", {...paramsFor(false, false), destination: "", destinationChoice: "", alt: 0, focusDestination: true});
        } else send(true);
      } else {
        locationStatus.textContent = d.city ? "City selected. Tap Forecast." : "Starting city selected. Tap Show route.";
      }
    } catch (error) {
      if (locate.isConnected && !(automatic && autoCancelled)) locationStatus.textContent = error?.code===1
        ? "Location permission denied. Allow location in app or browser settings, or enter a city manually."
        : "Unable to find your city. Enter it manually or try again.";
    } finally { if (locate.isConnected) { locate.disabled = false; locate.removeAttribute("aria-busy"); if (automatic && autoCancelled) locationStatus.textContent = ""; } }
  }
  locate.onclick = () => locateCity(false);
  invitation.children[1].onclick = () => { dismissInvitation(); locateCity(true); };
  invitation.children[2].onclick = dismissInvitation;
  let introSeen = false;
  try { introSeen = localStorage.getItem("wr-location-intro") === "seen"; } catch {}
  if (d.autoLocate && !d.error && rows.length && !introSeen) setTimeout(() => {
    if (invitation.isConnected && !autoCancelled) invitation.showModal();
  }, 8000);
  function paramsFor(city, swap) {
    const params = {
      lang: "en",
      via1: d.via1 || "",
      via2: d.via2 || "",
      via1Choice: d.via1Choice || "",
      via2Choice: d.via2Choice || "",
      origin: d.origin,
      destination: d.destination,
      depart: d.depart || 0,
      destinationChoice: d.destinationChoice || "",
      ...Object.fromEntries(new FormData(form)),
      city,
    };
    for (const k of ["origin", "destination", "via1", "via2"]) {
      const chosen = selectedPlaces.get(k);
      if (chosen && chosen.name === params[k]) params[k + "Choice"] = chosen.label;
      else if (params[k] !== d[k]) params[k + "Choice"] = "";
    }
    if (swap) {
      for (const suffix of ["", "Choice"]) {
        const k = "origin" + suffix,
          j = "destination" + suffix;
        [params[k], params[j]] = [params[j], params[k]];
      }
      if (params.via2)
        for (const suffix of ["", "Choice"]) {
          const a = "via1" + suffix,
            b = "via2" + suffix;
          [params[a], params[b]] = [params[b], params[a]];
        }
      params.depart = 0;
    }
    return params;
  }
  function send(city = d.city, swap = false, alt = 0) {
    cancelAutomatic();
    const params = { ...paramsFor(city, swap), alt };
    $(".primary").textContent = t("Зареждане…", "Loading…");
    setTriggerValue("submit", params);
  }
  $("#share").onclick = async () => {
    const params = paramsFor(d.city, false);
    params.alt = d.alt || 0;
    const url = new URL(location.pathname, location.origin);
    for (const [key, value] of Object.entries(params)) {
      if (d.city && !["city", "origin", "originChoice", "lang"].includes(key))
        continue;
      if (value && value !== "0") url.searchParams.set(key, value);
    }
    try {
      if (location.origin === "https://appassets.androidplatform.net") {
        location.assign("/share" + url.search);
        return;
      }
      await navigator.clipboard.writeText(url.href);
      const share = $("#share");
      if (share) {
        share.textContent = t("Копирано", "Copied");
        setTimeout(() => { if (share.isConnected) share.textContent = t("Сподели", "Share"); }, 1800);
      }
    } catch {
      window.prompt(t("Копирай адреса", "Copy link"), url.href);
    }
  };
  if (location.origin === "https://appassets.androidplatform.net") {
    window.dispatchEvent(new CustomEvent("weather-render", {
      detail: { data: d, open: (params) => setTriggerValue("submit", params) },
    }));
  }
  form.onsubmit = (e) => {
    e.preventDefault();
    send();
  };
  root.querySelectorAll("nav button").forEach((b, i) => {
    b.onclick = () => { if (!!i !== !!d.city) send(!!i); };
  });
  if (!d.city) $("#swap").onclick = () => send(false, true);
  root
    .querySelectorAll(".picker select")
    .forEach((s) => (s.onchange = () => send()));
  if (!d.city && !d.destination && !rows.length) {
    $("#result").textContent = "Enter a destination to see weather along your route.";
    return;
  }
  if (d.error || !rows.length) {
    $("#result").textContent = en
      ? d.errorEN || "Check the locations or try again later."
      : d.error || "Няма налични данни.";
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = t("Обнови", "Retry");
    retry.onclick = () => {
      $(".primary").textContent = t("Зареждане…", "Loading…");
      setTriggerValue("submit", { ...paramsFor(d.city, false), alt: d.alt || 0, refresh: true });
    };
    $("#result").append(" ", retry);
    return;
  }
  if (d.example) {
    $("#options").textContent = "Example route · Enter a destination to see weather along your route.";
    if (d.focusDestination) form.elements.namedItem("destination").focus();
  } else if (!d.city) {
    const options = $("#options");
    if (d.expired)
      options.textContent = t(
        "Часът е извън периода на прогнозата. Показваме тръгване сега.",
        "Departure outside forecast range. Showing departure now.",
      );
    if (d.options.length === 1)
      options.append(t("Наличен е един маршрут.", "One route available."));
    else
      d.options.forEach(([km, minutes, rain], i) => {
        const b = document.createElement("button");
        b.textContent =
          t("Маршрут ", "Route ") +
          (i + 1) +
          " · " +
          km +
          t(" км", " km") +
          " · " +
          minutes +
          t(" мин", " min") +
          " · " +
          t("валеж ", "precip. ") +
          val(rain, "%");
        b.setAttribute("aria-pressed", i === d.alt);
        b.onclick = () => send(false, false, i);
        options.append(b);
      });
  }
  // Procedural weather artwork shares the same conditions as the forecast.
  function art(r, id) {
    const name = r["Време"],
      snow = name.includes("Сняг"),
      rain = /дъжд|ръмеж|буря/i.test(name);
    const localHour = Number(r["Час"].split(" ")[1].slice(0, 2));
    const night = localHour < 6 || localHour >= 20;
    const clear = name.includes("Ясно"),
      sun = clear || name.includes("Разкъсана");
    const cloud = "M36 88a22 22 0 0 1-2-44 32 32 0 0 1 61-1 23 23 0 1 1 4 45Z";
    return `<svg class="art" viewBox="0 0 136 112" aria-hidden="true"><defs>
    <linearGradient id="cloud${id}" x1=".26" y1=".04" x2=".68" y2="1">
    <stop stop-color="#fff"/><stop offset=".34" stop-color="#cfedff"/><stop offset=".75" stop-color="#79aeff"/><stop offset="1" stop-color="#5360bc"/></linearGradient>
    <radialGradient id="sun${id}" cx=".3" cy=".2" r=".8"><stop stop-color="#fffcc2"/><stop offset=".72" stop-color="#ffcd56"/><stop offset="1" stop-color="#ff9143"/></radialGradient></defs>
    ${sun ? `<g transform="translate(${clear ? "68 55" : "94 33"}) scale(${clear ? 1.35 : 1})">${night ? '<path d="M12-28A30 30 0 1 0 31 9A27 27 0 0 1 12-28" fill="#fff6d8"/>' : `<circle r="26" fill="url(#sun${id})"/>`}</g>` : ""}
    ${
      clear
        ? ""
        : `<g transform="translate(0 ${rain || snow ? -7 : 6})"><path d="${cloud}" transform="translate(38 -8) scale(.74)" fill="url(#cloud${id})" opacity=".8"/>
    <path d="${cloud}" fill="url(#cloud${id})" stroke="#dcf3ff" stroke-width=".8"/>
    <path d="M17 59q10-21 34-6-21-19-34 6" fill="#fff" opacity=".55"/></g>`
    }
    ${rain || snow ? [41, 66, 91].map((x) => (snow ? `<circle cx="${x}" cy="95" r="5" fill="white"/>` : `<path d="M${x} 89l-6 13" stroke="#69ecff" stroke-width="6" stroke-linecap="round"/>`)).join("") : ""}</svg>`;
  }
  let selected = 0,
    days = 2,
    draw = () => {};
  const visibleCount = () => d.city ? dayGroups.slice(0, days).reduce((n, group) => n + group.entries.length, 0) : rows.length;
  const details = () => {
    const r = rows[selected];
    const hazard = drivingRisk(r);
    $("#details").innerHTML =
      `<div class="top"><b>${esc(r.name)}</b><div class="arrows">
      <button aria-label="${t("Предишна точка", "Previous point")}" ${selected === 0 ? "disabled" : ""}>${icon("back")}</button>
      <button aria-label="${t("Следваща точка", "Next point")}" ${selected >= visibleCount() - 1 ? "disabled" : ""}>${icon("next")}</button></div></div>
      <small>${esc(rowClock(r))}${r["Час"] !== rowClock(r) ? ` · Local: ${esc(r["Час"])}` : ""}</small>
      <div class="sky">${art(r, "big")}<div><strong>${val(r["°C"], "°")}</strong>
      <div class="condition">${translateCondition(r["Време"])}</div></div></div>
      <small>${t("Усеща се като", "Feels like")} ${val(r["Усеща се °C"], "°C")}</small>
      <div class="stats">${[
        ["rain", t("Валеж", "Precip."), "Валеж %", "%"],
        ["wind", t("Вятър", "Wind"), "Вятър км/ч", t(" км/ч", " km/h")],
        ["drop", t("Влажност", "Humidity"), "Влажност %", "%"],
      ]
        .map(
          ([i, title, k, u]) =>
            `<div>${icon(i)}${title}<b>${val(r[k], u)}</b></div>`,
        )
        .join("")}</div>${d.city ? "" : `<div class="weather-risk" style="border-top:1px solid rgba(160,180,210,.2);margin-top:12px;padding-top:12px;color:${hazard.color};font-size:.9rem;line-height:1.5">${esc(riskText(r))}</div>`}`;
    root
      .querySelectorAll(".arrows button")
      .forEach((b, i) => (b.onclick = () => choose(selected + (i ? 1 : -1))));
  };
  // Place temperature labels without obscuring any marker or other visible label.
  function placePinLabels() {
    const scene = $("#scene");
    const pins = [...(scene?.querySelectorAll(".pin") || [])];
    if (!pins.length) return;
    const bounds = scene.getBoundingClientRect();
    const markers = pins.map(pin => pin.getBoundingClientRect());
    const overlaps = (a,b) => a.left < b.right + 3 && a.right > b.left - 3 &&
      a.top < b.bottom + 3 && a.bottom > b.top - 3;
    const occupied = [];
    pins.forEach(pin => pin.querySelector("span").removeAttribute("data-placement"));
    const order = [selected, ...pins.map((_,i)=>i).filter(i=>i!==selected)];
    for (const i of order) {
      if (i !== selected && scene.clientWidth < 500) continue;
      const label = pins[i].querySelector("span");
      for (const side of ["right","left","above","below"]) {
        label.dataset.placement = side;
        const rect = label.getBoundingClientRect();
        if (rect.left >= bounds.left + 3 && rect.right <= bounds.right - 3 &&
            rect.top >= bounds.top + 3 && rect.bottom <= bounds.bottom - 3 &&
            !markers.some(m=>overlaps(rect,m)) && !occupied.some(m=>overlaps(rect,m))) {
          occupied.push(rect);
          break;
        }
        label.removeAttribute("data-placement");
      }
    }
  }
  function choose(i) {
    selected = i;
    details();
    if (!d.city)
      root.querySelectorAll(".pin").forEach((pin, n) => {
        pin.classList.toggle("current", n === i);
        pin.setAttribute("aria-pressed", String(n === i));
      });
    if (!d.city) placePinLabels();
    root
      .querySelectorAll(".stop")
      .forEach((el, n) => el.classList.toggle("active", n === i));
    const active = $(".stop.active");
    if (active) {
      const track = $("#track");
      if (d.city) {
        const card = active.getBoundingClientRect();
        const bounds = track.getBoundingClientRect();
        if (card.top < bounds.top) track.scrollTop += card.top - bounds.top;
        else if (card.bottom > bounds.bottom) track.scrollTop += card.bottom - bounds.bottom;
      } else {
        track.scrollLeft = active.offsetLeft - (track.clientWidth - active.offsetWidth) / 2;
      }
    }
  }
  const last = rows.at(-1);
  $("#result").innerHTML =
    `<div class="headline"><h1>${esc(rows[0].name)}${d.city ? "" : icon("go") + esc(last.name)}</h1>
    ${
      d.city
        ? `<select id="days" aria-label="${t("Дни", "Days")}">${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${n === 2 ? "selected" : ""}>${n} ${n === 1 ? t("ден", "day") : t("дни", "days")}</option>`).join("")}</select>`
        : `<div class="facts">${icon("car")} ${d.distance} ${t("км", "km")} <i></i> ${en ? d.duration.replace(" ч", " h").replace(" мин", " min") : d.duration} <i></i> ${icon("clock")} ${hour(last)} <small>${t("пристигане", "arrival")}</small></div>`
    }</div>
    ${d.city ? '<div class="city-workspace">' : ""}
    <div class="layout${d.city ? " city-layout" : ""}">${
      d.city
        ? ""
        : `<div id="map"><div id="scene"></div>
      <div class="tools"><button aria-label="${t("Приближи", "Zoom in")}">+</button><button aria-label="${t("Отдалечи", "Zoom out")}">−</button><button aria-label="${t("Покажи целия маршрут", "Fit route")}">${icon("fit")}</button></div>
      <div id="map-status" role="status" hidden></div><div class="credits"><a href="https://openfreemap.org/" target="_blank" rel="noopener">OpenFreeMap</a> · <a href="https://openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a></div></div>`
    }
    <section id="details"></section></div>
    ${d.city ? '<section class="city-hours">' : ""}
    <div class="sub"><h2>${d.city ? t("По часове", "Hourly forecast") : t("Прогноза по маршрута", "Route forecast")}</h2><small>${d.city ? zoneLabel : rows.length + " points · " + zoneLabel}</small></div>
    <div id="track" aria-label="${t("Прогнози", "Forecasts")}"></div>
    ${d.city ? "</section></div>" : ""}
    ${d.city ? "" : `<p style="font-size:.85rem;line-height:1.6;text-align:center" aria-label="Weather risk legend"><span style="color:#51e5d1;white-space:nowrap">● Normal</span> · <span style="color:#ffcb71;white-space:nowrap">● Caution</span> · <span style="color:#ff876f;white-space:nowrap">● High</span> · <span style="color:#ff4757;white-space:nowrap">● Severe</span> · <span style="color:#9ca7ba;white-space:nowrap">● Unknown</span></p>`}
    ${
      d.city
        ? ""
        : `<div class="later"><div><h2>${t("Кога да тръгна?", "When to leave?")}</h2><small>${t("Максимална вероятност за валеж по пътя", "Highest chance of rain/snow along route")}</small></div>
    ${d.later.map(([t, v, stamp]) => `<div>${esc(displayClock(stamp,t))} <b>${val(v, "%")}</b></div>`).join("")}</div>
    <p>${t("Часовете са местни. Прогнозата е за най-близкия кръгъл час. Времето за път е без трафик на живо и почивки.", `Times shown in your device time zone. Point details also show local time when different. Forecasts use the nearest hourly reading. ${d.routingProvider === "tomtom-orbis" ? "Driving time uses selected-departure traffic estimates and excludes breaks. Later departure comparisons reuse the route duration." : "Driving time excludes live traffic and breaks."} Weather risk is advisory, not a road-condition or safety guarantee.`)}</p>`
    }`;
  function timeline() {
    const renderStop = (r, i) => `<button class="stop" data-i="${i}">
      ${d.city ? "" : `<small>${esc(r.name)}</small>`}<b>${hour(r)}</b>
      <div>${art(r, i)}${val(r["°C"], "°")}</div>
      <small>${icon("drop")}${val(r["Валеж %"], "%")}</small>${d.city ? "" : `<small style="color:${drivingRisk(r).color}" title="${esc(riskText(r))}">● ${esc(["Normal","Caution","High risk","Severe risk"][drivingRisk(r).level] || "Unknown")}</small>`}</button>`;
    $("#track").innerHTML = d.city
      ? dayGroups.slice(0, days).map(group => `<section class="forecast-day" aria-label="${esc(group.label)}">
          <h3 class="forecast-day-title">${esc(group.label)}</h3>
          <div class="forecast-day-grid">${group.entries.map(({r, i}) => renderStop(r, i)).join("")}</div>
        </section>`).join("")
      : rows.map(renderStop).join("");
    root
      .querySelectorAll(".stop")
      .forEach((b, i) => (b.onclick = () => choose(i)));
  }
  timeline();
  if (d.city) {
    $("#days").onchange = (e) => {
      days = +e.target.value;
      timeline();
      choose(0);
    };
    choose(0);
    return;
  }
  const scene = $("#scene");
  scene.innerHTML = '<div class="vector-basemap"></div><div class="route-overlay"></div>';
  const basemap = scene.querySelector(".vector-basemap");
  const overlay = scene.querySelector(".route-overlay");
  const notice = $("#map-status");
  const credits = $("#map .credits");
  const project = ([lon, lat]) => [
    (lon + 180) / 360,
    (1 - Math.asinh(Math.tan(Math.min(85, Math.max(-85, lat)) * Math.PI / 180)) / Math.PI) / 2,
  ];
  const path = d.path.map(project);
  // Long routes can contain hundreds of thousands of vertices. Avoid passing
  // all of them as function arguments (which can overflow the JS stack).
  let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
  for (const [x, y] of path) {
    left = Math.min(left, x); right = Math.max(right, x);
    top = Math.min(top, y); bottom = Math.max(bottom, y);
  }
  let map = null, zoom = 0, dx = 0, dy = 0, frame = 0, stopped = false;
  function paint(screen) {
    overlay.innerHTML =
      `<svg class="line" width="100%" height="100%"><polyline points="${d.path.map(screen).join(" ")}" fill="none" stroke="#44ffe0" stroke-width="4" stroke-linejoin="round"/></svg>` +
      rows
        .map((r, i) => {
          const [x, y] = screen(r.pos);
          const hazard = drivingRisk(r);
          return `<button aria-label="${esc(r.name)} ${hour(r)}: ${esc(riskText(r))}" title="${esc(riskText(r))}" aria-pressed="${i === selected}" class="pin ${i === selected ? "current" : ""}" data-id="${i}" data-risk-level="${hazard.level}" style="left:${x}px;top:${y}px;--risk:${hazard.color}">${i + 1}
          <span>${i === 0 || i === rows.length - 1 ? esc(r.name) + " " : ""}${val(r["°C"], "°")}</span></button>`;
        })
        .join("");
    overlay
      .querySelectorAll(".pin")
      .forEach((b, i) => (b.onclick = () => choose(i)));
    placePinLabels();
  }
  function schematic() {
    const w = scene.clientWidth, h = scene.clientHeight;
    if (!w || !h) return;
    const scale = Math.min(2 ** 22,
      Math.min(Math.max(1,w - 126) / Math.max(1e-9,right-left), Math.max(1,h - 120) / Math.max(1e-9,bottom-top)) * 2 ** zoom);
    const ox = w / 2 - (left + right) * scale / 2 + dx;
    const oy = h / 2 - (top + bottom) * scale / 2 + dy;
    paint(pos => {
      const [x,y] = project(pos);
      return [(ox + x * scale).toFixed(1), (oy + y * scale).toFixed(1)];
    });
  }
  draw = () => {
    if (stopped) return;
    if (map) paint(pos => {
      const p = map.project(pos);
      return [p.x.toFixed(1), p.y.toFixed(1)];
    });
    else schematic();
  };
  function queueDraw() {
    if (!frame && !stopped) frame = requestAnimationFrame(() => {frame = 0; draw();});
  }
  function fit() {
    if (!map) {zoom = dx = dy = 0; draw(); return;}
    const bounds = new globalThis.maplibregl.LngLatBounds();
    for (const pos of d.path) bounds.extend(pos);
    const padding = Math.min(60, Math.floor(Math.min(scene.clientWidth,scene.clientHeight) / 4));
    map.fitBounds(bounds, {padding, duration:0, maxZoom:15});
    queueDraw();
  }
  function useSchematic() {
    if (map) {try {map.remove();} catch {} map = null;}
    basemap.hidden = true;
    scene.dataset.mapEngine = "schematic";
    credits.hidden = true;
    notice.hidden = false;
    notice.textContent = "Basemap unavailable · route schematic";
    schematic();
  }
  try {
    if (!globalThis.maplibregl?.Map) throw Error("MapLibre unavailable");
    map = new globalThis.maplibregl.Map({
      container:basemap, style:"https://tiles.openfreemap.org/styles/liberty",
      center:d.path[0], zoom:4, attributionControl:false,
      dragRotate:false, pitchWithRotate:false, touchPitch:false,
      renderWorldCopies:false, maxPitch:0,
    });
    map.touchZoomRotate?.disableRotation();
    scene.dataset.mapEngine = "maplibre";
    notice.hidden = false;
    notice.textContent = "Loading map…";
    map.on("move",queueDraw);
    map.on("load",()=>{notice.hidden=true; queueDraw();});
    map.on("error",()=>{notice.hidden=false; notice.textContent="Some map data is unavailable";});
    map.on("webglcontextlost",useSchematic);
    fit();
  } catch {useSchematic();}
  root.querySelectorAll(".tools button").forEach((button,i)=>{
    button.onclick=()=>{
      if(i===2){fit();return;}
      if(map) map.jumpTo({zoom:Math.max(map.getMinZoom(),Math.min(map.getMaxZoom(),map.getZoom()+(i?-1:1)))});
      else {
        const next=Math.max(-1,Math.min(4,zoom+(i?-1:1)));
        dx*=2**(next-zoom);dy*=2**(next-zoom);zoom=next;draw();
      }
    };
  });
  scene.onpointerdown = e => {
    if(map || e.target.closest("button")) return;
    scene.setPointerCapture(e.pointerId);
    const x=e.clientX-dx,y=e.clientY-dy;
    scene.onpointermove=p=>{dx=p.clientX-x;dy=p.clientY-y;queueDraw();};
  };
  scene.onlostpointercapture=()=>{scene.onpointermove=null;};
  choose(0);
  draw();
  const observer = new ResizeObserver(()=>{
    if(map) {map.resize();fit();}
    else queueDraw();
  });
  observer.observe(scene);
  return ()=>{
    stopped=true;
    observer.disconnect();
    cancelAnimationFrame(frame);
    map?.remove();
  };
}

