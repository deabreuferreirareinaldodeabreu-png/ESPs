const state = {
  view: "command",
  place: null,
  weather: null,
  maps: {},
  layers: { weather: true, quakes: true, events: true, radar: false, satellite: false },
  alertCount: 0,
  placeSeq: 0,
  alertSeq: 0,
  prefsDirty: false,
  bannerKind: null,
  radarError: null,
  satelliteError: null,
  locationSaved: true,
  radar: null,
  satellite: null,
  cities: [],
  hazards: null,
  seenAlerts: new Set(),
  poll: null,
};

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function safeLink(url, title) {
  const anchor = el("a", "", title);
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      anchor.href = parsed.href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      return anchor;
    }
  } catch (err) { /* citation stays text */ }
  return el("span", "", title);
}

function num(value, digits = 1) {
  return typeof value === "number" ? value.toFixed(digits) : "—";
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || "Request failed";
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return data;
}

function banner(text, kind = "general") {
  const node = $("banner");
  if (!text) {
    node.hidden = true;
    node.textContent = "";
    state.bannerKind = null;
    return;
  }
  node.hidden = false;
  node.textContent = text;
  state.bannerKind = kind;
}

function setView(name) {
  state.view = name;
  document.querySelectorAll(".nav-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.view === name));
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === `view-${name}`));
  if (name === "map" || name === "command") setTimeout(() => Object.values(state.maps).forEach((map) => map.invalidateSize()), 50);
  if (name === "weather") renderWeatherBoard();
  if (name === "monitor") loadMonitor().catch((err) => banner(err.message));
  if (name === "alerts") loadAlerts({ fill: !state.prefsDirty });
  if (name === "engine") loadEngine();
  if (name === "reports") loadReports();
  if (name === "map") loadCities();
}

function ensureMap(id) {
  if (state.maps[id]) return state.maps[id];
  const map = L.map(id, { worldCopyJump: true }).setView([20, 0], 2);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 12,
    className: "basemap-dark",
  }).addTo(map);
  state.maps[id] = map;
  map._jarvis = { markers: L.layerGroup().addTo(map), overlays: [] };
  return map;
}

function clearOverlays(map) {
  map._jarvis.markers.clearLayers();
  map._jarvis.overlays.forEach((layer) => map.removeLayer(layer));
  map._jarvis.overlays = [];
}

function popup(lines) {
  const box = document.createElement("div");
  lines.forEach((line, index) => {
    if (index) box.append(document.createElement("br"));
    box.append(document.createTextNode(line == null ? "" : String(line)));
  });
  return box;
}

function drawMap(id) {
  const map = ensureMap(id);
  clearOverlays(map);
  if (state.place) {
    const marker = L.circleMarker([state.place.latitude, state.place.longitude], {
      radius: 8, color: "#3ee0ff", fillColor: "#3ee0ff", fillOpacity: 0.8,
    });
    const current = state.weather && state.weather.current;
    marker.bindPopup(popup([
      state.place.name,
      current ? `${current.condition}, ${num(current.temperature_c)}°C` : "Weather loading",
    ]));
    map._jarvis.markers.addLayer(marker);
    map.setView([state.place.latitude, state.place.longitude], Math.max(map.getZoom(), 4));
  }
  if (state.layers.weather) {
    state.cities.forEach((city) => {
      const marker = L.circleMarker([city.latitude, city.longitude], {
        radius: 6, color: "#3d8bff", fillOpacity: 0.7,
      });
      marker.bindPopup(popup([
        city.name,
        `${city.condition}, ${num(city.temperature_c)}°C`,
        `Open-Meteo ${city.time_local || ""}`,
      ]));
      marker.on("click", () => selectPlace(city));
      map._jarvis.markers.addLayer(marker);
    });
  }
  if (state.layers.quakes && state.hazards) {
    (state.hazards.earthquakes.data.items || []).slice(0, 40).forEach((quake) => {
      if (quake.latitude == null) return;
      const marker = L.circleMarker([quake.latitude, quake.longitude], {
        radius: Math.max(4, (quake.magnitude || 2) * 1.6),
        color: "#f0c36a",
        fillOpacity: 0.45,
      });
      marker.bindPopup(popup([`M${quake.magnitude} ${quake.place || ""}`, "USGS"]));
      map._jarvis.markers.addLayer(marker);
    });
  }
  if (state.layers.events && state.hazards) {
    (state.hazards.events.data.items || []).forEach((event) => {
      if (event.latitude == null) return;
      const marker = L.circleMarker([event.latitude, event.longitude], {
        radius: 6, color: "#ff7a8a", fillOpacity: 0.55,
      });
      marker.bindPopup(popup([event.title || "", (event.categories || []).join(", "), "NASA EONET"]));
      map._jarvis.markers.addLayer(marker);
    });
  }
  if (state.layers.radar && state.radar && state.radar.data.tile_template) {
    const layer = L.tileLayer(state.radar.data.tile_template, {
      opacity: 0.55,
      attribution: "RainViewer",
      maxNativeZoom: 7,
      maxZoom: 12,
    });
    layer.addTo(map);
    map._jarvis.overlays.push(layer);
  }
  if (state.layers.satellite && state.satellite && state.satellite.data.available) {
    const layer = L.tileLayer(state.satellite.data.tile_template, {
      opacity: 0.85,
      attribution: "NASA GIBS",
      maxNativeZoom: 9,
      maxZoom: 12,
    });
    layer.addTo(map);
    map._jarvis.overlays.push(layer);
  }
}

function renderKpis() {
  const weather = state.weather;
  const rain = weather && weather.next_rain;
  const cards = [
    ["Location", state.place ? state.place.name : "Unset"],
    ["Temperature", weather ? `${num(weather.current.temperature_c)}°C` : "—"],
    ["Next rain", rain && rain.occurring_now ? "Now" : rain && rain.expected ? rain.time_local.replace("T", " ") : weather ? "None in window" : "—"],
    ["Days to rain", rain && rain.days_until != null ? String(rain.days_until) : "—"],
    ["Alerts", String(state.alertCount)],
    ["Engine", "Grok"],
  ];
  $("kpis").replaceChildren();
  cards.forEach(([label, value]) => {
    const card = el("div", "kpi");
    card.append(el("span", "", label), el("strong", "", value));
    $("kpis").append(card);
  });
}

function metric(label, value) {
  const node = el("div", "metric");
  node.append(el("span", "", label), el("strong", "", value));
  return node;
}

function renderCommandWeather() {
  const box = $("command-weather");
  box.replaceChildren();
  if (!state.weather) {
    box.append(el("p", "empty", "Search a city to load live conditions."));
    return;
  }
  const current = state.weather.current;
  const rain = state.weather.next_rain;
  $("wx-source").textContent = `${state.weather.source.name} · ${state.weather.retrieved_at}`;
  const grid = el("div", "metrics");
  grid.append(
    metric("Condition", current.condition),
    metric("Temp", `${num(current.temperature_c)}°C`),
    metric("Feels", `${num(current.apparent_temperature_c)}°C`),
    metric("Rain now", `${num(current.precipitation_mm)} mm`),
  );
  box.append(grid);
  const rainLine = rain.occurring_now
    ? "Precipitation is indicated now."
    : rain.expected
      ? `Next rainfall ${rain.time_local} ${rain.timezone}, ${num(rain.precipitation_mm)} mm, probability ${rain.probability_percent ?? "—"}%. About ${rain.days_until} days.`
      : rain.rule;
  box.append(el("p", "", rainLine));
  box.append(el("p", "meta", state.weather.source.model_note));
}

function renderWeatherBoard() {
  const box = $("weather-board");
  box.replaceChildren();
  if (!state.weather) {
    box.append(el("p", "empty", "Select a location to retrieve the forecast."));
    return;
  }
  const weather = state.weather;
  const current = weather.current;
  $("weather-updated").textContent = weather.retrieved_at;
  const grid = el("div", "metrics");
  [
    ["Condition", current.condition],
    ["Temperature", `${num(current.temperature_c)} °C`],
    ["Apparent", `${num(current.apparent_temperature_c)} °C`],
    ["Humidity", `${current.humidity_percent ?? "—"}%`],
    ["Pressure", `${num(current.pressure_hpa)} hPa`],
    ["Clouds", `${current.cloud_cover_percent ?? "—"}%`],
    ["Wind", `${num(current.wind_speed_kmh)} km/h`],
    ["Gusts", `${num(current.wind_gusts_kmh)} km/h`],
    ["Direction", `${current.wind_direction_deg ?? "—"}°`],
    ["UV", current.uv_index == null ? "—" : String(current.uv_index)],
    ["Precip", `${num(current.precipitation_mm)} mm`],
    ["Snow", `${num(current.snowfall_cm)} cm`],
  ].forEach(([label, value]) => grid.append(metric(label, value)));
  box.append(grid);

  const rain = weather.next_rain;
  box.append(el("h3", "", "Next rainfall"));
  box.append(el("p", "", rain.occurring_now
    ? `Precipitation is occurring now. ${rain.rule}`
    : rain.expected
      ? `${rain.time_local} ${rain.timezone}. ${num(rain.precipitation_mm)} mm. Probability ${rain.probability_percent ?? "unavailable"}%. ${rain.hours_until} hours, ${rain.days_until} days. ${rain.rule}`
      : rain.rule));

  box.append(el("h3", "", "Next 48 hours"));
  const hours = el("div", "hours");
  weather.hourly.forEach((hour) => {
    const cell = el("div", "hour");
    cell.append(el("b", "", hour.time.slice(11, 16)));
    cell.append(el("div", "", `${num(hour.temperature_c)}°C`));
    cell.append(el("div", "meta", `${hour.precipitation_probability_percent ?? "—"}% · ${num(hour.precipitation_mm)} mm`));
    cell.append(el("div", "meta", hour.condition));
    hours.append(cell);
  });
  box.append(hours);

  box.append(el("h3", "", "Daily forecast"));
  box.append(el("p", "meta", weather.daily_coverage));
  const days = el("div", "days");
  weather.daily.forEach((day) => {
    const cell = el("div", "day");
    cell.append(el("b", "", day.date.slice(5)));
    cell.append(el("div", "", `${num(day.temperature_min_c)} / ${num(day.temperature_max_c)}°C`));
    cell.append(el("div", "meta", `${day.precipitation_probability_percent ?? "—"}% · ${num(day.precipitation_mm)} mm`));
    cell.append(el("div", "meta", day.condition));
    days.append(cell);
  });
  box.append(days);

  box.append(el("h3", "", "Official alerts and model signals"));
  const official = weather.official_alerts;
  if (!official.available) box.append(el("p", "", official.detail));
  else if (!official.items.length) box.append(el("p", "", "NWS returned no active alerts for this point."));
  official.items.forEach((item) => box.append(el("p", "", `${item.event}: ${item.headline || item.area}`)));
  (weather.model_signals || []).forEach((signal) => box.append(el("p", "meta", signal.label)));

  box.append(el("h3", "", "Historical comparison"));
  const history = weather.history;
  if (!history.available) box.append(el("p", "", history.detail || "Archive comparison unavailable."));
  else {
    box.append(el("p", "", `${history.past.date}: high ${num(history.past.temperature_max_c)}°C, precipitation ${num(history.past.precipitation_mm)} mm. Delta versus today's forecast high: ${history.max_temp_delta_c ?? "—"}°C.`));
    box.append(el("p", "meta", history.note));
  }

  box.append(el("h3", "", "Source and limitations"));
  box.append(el("p", "meta", `${weather.source.name} · retrieved ${weather.retrieved_at} · ${weather.timezone}`));
  weather.limitations.forEach((line) => box.append(el("p", "meta", line)));
}

function renderFeed(target, items) {
  target.replaceChildren();
  if (!items.length) {
    target.append(el("p", "empty", "No items collected yet."));
    return;
  }
  items.forEach((item) => {
    const row = el("div", "item");
    row.append(safeLink(item.url, item.title));
    row.append(el("div", "meta", `${item.publisher || item.source} · ${item.desk || ""} · ${item.published_at || item.collected_at || ""}`));
    target.append(row);
  });
}

function renderAlerts(target, alerts) {
  target.replaceChildren();
  if (!alerts.length) {
    target.append(el("p", "empty", "No alerts match the current thresholds."));
    return;
  }
  alerts.forEach((alert) => {
    const row = el("div", "item");
    row.append(el("div", "", alert.title));
    row.append(el("div", "meta", `${alert.kind} · ${alert.source} · ${alert.detail}`));
    target.append(row);
  });
}

async function selectPlace(place, options = {}) {
  const seq = ++state.placeSeq;
  state.place = {
    name: place.name,
    latitude: place.latitude,
    longitude: place.longitude,
  };
  if (!options.quiet) banner("Loading live weather…", "weather");
  try {
    const packed = await api(`/api/weather?lat=${place.latitude}&lon=${place.longitude}&place=${encodeURIComponent(place.name)}`);
    if (seq !== state.placeSeq) return;
    state.weather = packed.data;
    if (packed.stale) banner(packed.error || "Showing cached weather.", "weather");
    else if (!options.quiet || state.bannerKind === "weather") banner("");
    $("link-state").textContent = packed.stale ? "Weather cache" : "Link online";
    renderCommandWeather();
    renderWeatherBoard();
    renderKpis();
    drawMap("map-command");
    if (state.maps["map-full"]) drawMap("map-full");
  } catch (err) {
    if (seq !== state.placeSeq) return;
    banner(err.message, "weather");
    $("link-state").textContent = "Weather unavailable";
    return;
  }
  if (options.persist !== false || !state.locationSaved) {
    try {
      if (seq !== state.placeSeq) return;
      await api("/api/location", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ place: place.name, latitude: place.latitude, longitude: place.longitude }),
      });
      if (seq !== state.placeSeq) return;
      state.locationSaved = true;
      if (state.bannerKind === "location") banner("");
    } catch (err) {
      if (seq !== state.placeSeq) return;
      state.locationSaved = false;
      banner(`Weather loaded. ${err.message}`, "location");
    }
  }
  if (seq !== state.placeSeq) return;
  try {
    await loadAlerts({ fill: false, seq });
  } catch (err) {
    if (seq !== state.placeSeq) return;
    banner(`Weather loaded. ${err.message}`, "weather");
  }
}

async function currentPrefs() {
  const data = await api("/api/preferences");
  return data.preferences;
}

async function loadAlerts(options = {}) {
  const seq = options.seq ?? state.placeSeq;
  const alertSeq = ++state.alertSeq;
  const query = state.place ? `?lat=${state.place.latitude}&lon=${state.place.longitude}` : "";
  const data = await api("/api/alerts" + query);
  if (seq !== state.placeSeq || alertSeq !== state.alertSeq) return;
  state.alertCount = data.alerts.length;
  renderAlerts($("command-alerts"), data.alerts);
  renderAlerts($("alert-list"), data.alerts);
  $("alert-count").textContent = `${data.alerts.length} active`;
  $("alert-updated").textContent = data.generated_at;
  if (options.fill !== false && !state.prefsDirty) fillPrefs(data.preferences);
  if (data.errors && data.errors.length) banner(data.errors.join(" "), "alerts");
  else if (state.bannerKind === "alerts") banner("");
  if (data.preferences.browser_notifications && Notification.permission === "granted") {
    data.alerts.forEach((alert) => {
      if (state.seenAlerts.has(alert.id)) return;
      state.seenAlerts.add(alert.id);
      new Notification(alert.title, { body: alert.detail });
    });
  }
  renderKpis();
}

function fillPrefs(prefs) {
  ["rain_hours", "rain_probability", "temp_change_c", "quake_magnitude"].forEach((key) => {
    if ($(key) && prefs[key] != null) $(key).value = prefs[key];
  });
  ["notify_rain", "notify_weather", "notify_temperature", "notify_quakes", "notify_world", "notify_technology", "browser_notifications"].forEach((key) => {
    if ($(key)) $(key).checked = Boolean(prefs[key]);
  });
}

async function loadCities() {
  const packed = await api("/api/weather/cities");
  state.cities = packed.data || [];
  const grid = $("city-grid");
  grid.replaceChildren();
  state.cities.forEach((city) => {
    const button = el("button", "city");
    button.append(el("div", "", city.name));
    button.append(el("div", "meta", `${city.condition} · ${num(city.temperature_c)}°C · ${city.time_local || ""}`));
    button.addEventListener("click", () => selectPlace(city));
    grid.append(button);
  });
  drawMap("map-full");
  $("map-note").textContent = "Basemap © OpenStreetMap contributors. City weather © Open-Meteo. Earthquakes © USGS. Events © NASA EONET.";
}

async function loadHazards() {
  const [hazards, radar, satellite] = await Promise.allSettled([
    api("/api/hazards"),
    api("/api/radar"),
    api("/api/satellite"),
  ]);
  if (hazards.status === "fulfilled") state.hazards = hazards.value;
  if (radar.status === "fulfilled") {
    state.radar = radar.value;
    state.radarError = null;
  } else if (!state.radar) {
    state.radarError = radar.reason?.message || "Radar retrieval failed.";
  }
  if (satellite.status === "fulfilled") {
    state.satellite = satellite.value;
    state.satelliteError = null;
  } else if (!state.satellite) {
    state.satelliteError = satellite.reason?.message || "Satellite retrieval failed.";
  }
  if (hazards.status === "rejected" && !state.hazards) throw hazards.reason;
}

async function loadMonitor() {
  const overview = await api("/api/overview");
  renderFeed($("monitor-feed"), overview.feed);
  const box = $("hazard-board");
  box.replaceChildren();
  try {
    await loadHazards();
  } catch (err) {
    box.append(el("p", "empty", err.message));
  }
  if (!state.hazards) return;
  const quakes = state.hazards.earthquakes;
  box.append(el("div", "meta", `${quakes.data.source} · ${quakes.data.retrieved_at}${quakes.stale ? " · stale cache" : ""}`));
  (quakes.data.items || []).slice(0, 8).forEach((quake) => {
    const row = el("div", "item");
    row.append(safeLink(quake.url, `M${quake.magnitude} ${quake.place}`));
    row.append(el("div", "meta", `Depth ${num(quake.depth_km)} km`));
    box.append(row);
  });
  const events = state.hazards.events;
  box.append(el("div", "meta", `${events.data.source} · ${events.data.retrieved_at}`));
  (events.data.items || []).slice(0, 8).forEach((event) => {
    const row = el("div", "item");
    row.append(el("div", "", event.title));
    row.append(el("div", "meta", (event.categories || []).join(", ")));
    box.append(row);
  });
  if (state.place) {
    try {
      const air = await api(`/api/air?lat=${state.place.latitude}&lon=${state.place.longitude}`);
      box.append(el("div", "item", `Air quality for ${state.place.name}: US AQI ${air.data.us_aqi ?? "—"}, PM2.5 ${air.data.pm2_5 ?? "—"}`));
      box.append(el("div", "meta", `${air.data.source} · ${air.data.time_local || air.data.retrieved_at}. ${air.data.note}`));
    } catch (err) {
      box.append(el("p", "empty", err.message));
    }
  } else {
    box.append(el("p", "empty", "Select a city to load air quality."));
  }
}

async function loadEngine() {
  const status = await api("/api/engine");
  $("engine-state").textContent = status.configured ? `${status.model} ready` : "Grok key not configured";
  $("briefing-state").textContent = status.configured ? status.model : "Grok offline";
}

async function loadReports() {
  const data = await api("/api/reports");
  const index = $("report-index");
  index.replaceChildren();
  if (!data.reports.length) {
    index.append(el("p", "empty", "No assessments filed."));
    return;
  }
  data.reports.forEach((report) => {
    const row = el("button", "item");
    row.style.cssText = "background:transparent;border:0;text-align:left;width:100%";
    row.append(el("div", "", report.title));
    row.append(el("div", "meta", report.created_at));
    row.addEventListener("click", () => showReport(report.id));
    index.append(row);
  });
}

async function showReport(id) {
  const report = await api(`/api/reports/${id}`);
  const detail = report.body || {};
  $("report-title").textContent = report.title;
  $("report-confidence").textContent = detail.confidence_label || "";
  const body = $("report-body");
  body.replaceChildren();
  const wrap = el("div", "report");
  wrap.append(el("p", "bluf", detail.bluf || ""));
  const section = (title, nodes) => {
    wrap.append(el("h3", "", title));
    if (!nodes.length) wrap.append(el("p", "empty", "None in this assessment."));
    nodes.forEach((node) => wrap.append(node));
  };
  section("Key judgments", (detail.judgments || []).map((item) => el("p", "", `${item.confidence}: ${item.text}`)));
  const findings = (items) => (items || []).map((item) => {
    const row = el("div", "finding");
    row.append(el("div", "status", (item.status || "").replace("_", " ")));
    row.append(el("div", "", item.claim || ""));
    row.append(el("div", "meta", (item.publishers || []).join(", ")));
    return row;
  });
  section("Corroborated findings", findings(detail.corroborated));
  section("Contested figures", findings(detail.contested));
  section("Single-source items", findings(detail.unconfirmed));
  section("Timeline", (detail.timeline || []).map((item) => {
    const row = el("div", "item");
    row.append(safeLink(item.url, item.title || ""));
    row.append(el("div", "meta", `${item.publisher || ""} · ${item.when || ""}`));
    return row;
  }));
  section("Collection gaps", (detail.gaps || []).map((gap) => el("p", "", gap)));
  section("Method", detail.method ? [el("p", "", detail.method)] : []);
  section("Source register", (detail.sources || []).slice(0, 20).map((item) => {
    const row = el("div", "item");
    row.append(safeLink(item.url, item.title || ""));
    row.append(el("div", "meta", `${item.publisher || ""} · ${item.source || ""}`));
    return row;
  }));
  body.append(wrap);
}

async function pollMission(id) {
  const data = await api(`/api/missions/${id}`);
  $("mission-status").textContent = data.mission.status;
  const log = $("mission-log");
  log.replaceChildren();
  data.events.forEach((event) => {
    const item = el("li");
    item.textContent = `${event.stage} — ${event.message}`;
    log.append(item);
  });
  const findings = $("findings");
  findings.replaceChildren();
  (data.findings || []).slice(0, 10).forEach((item) => {
    const row = el("div", "finding");
    row.append(el("div", "status", item.status));
    row.append(el("div", "", item.claim));
    findings.append(row);
  });
  if (data.mission.status === "complete" || data.mission.status === "failed") {
    clearInterval(state.poll);
    state.poll = null;
    $("run-mission").disabled = false;
  }
}

document.querySelectorAll(".nav-btn").forEach((btn) => btn.addEventListener("click", () => setView(btn.dataset.view)));

$("place-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const data = await api(`/api/geocode?q=${encodeURIComponent($("place-query").value)}`);
    if (!data.results.length) {
      banner("No matching place was returned.");
      return;
    }
    const hit = data.results[0];
    await selectPlace({ name: `${hit.name}, ${hit.country || ""}`.replace(/, $/, ""), latitude: hit.latitude, longitude: hit.longitude });
  } catch (err) {
    banner(err.message);
  }
});

document.querySelectorAll("[data-layer]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const layer = btn.dataset.layer;
    state.layers[layer] = !state.layers[layer];
    btn.classList.toggle("active", state.layers[layer]);
    drawMap("map-full");
    updateMapNote();
  });
});

function updateMapNote() {
  const notes = ["Basemap © OpenStreetMap contributors."];
  if (state.layers.radar && state.radar) notes.push(state.radar.data.note);
  else if (state.layers.radar && state.radarError) notes.push(state.radarError);
  if (state.layers.satellite && state.satellite) {
    notes.push(state.satellite.data.available
      ? `Satellite imagery ${state.satellite.data.date} from NASA GIBS. ${state.satellite.data.note}`
      : state.satellite.data.detail);
  } else if (state.layers.satellite && state.satelliteError) {
    notes.push(state.satelliteError);
  }
  $("map-note").textContent = notes.join(" ");
}

$("alert-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const prefs = await currentPrefs();
  const payload = {
    ...prefs,
    rain_hours: Number($("rain_hours").value),
    rain_probability: Number($("rain_probability").value),
    temp_change_c: Number($("temp_change_c").value),
    quake_magnitude: Number($("quake_magnitude").value),
    notify_rain: $("notify_rain").checked,
    notify_weather: $("notify_weather").checked,
    notify_temperature: $("notify_temperature").checked,
    notify_quakes: $("notify_quakes").checked,
    notify_world: $("notify_world").checked,
    notify_technology: $("notify_technology").checked,
    browser_notifications: $("browser_notifications").checked,
  };
  if (payload.browser_notifications && Notification.permission !== "granted") {
    await Notification.requestPermission();
  }
  await api("/api/preferences", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  $("pref-status").textContent = "Thresholds saved.";
  state.prefsDirty = false;
  await loadAlerts({ fill: true });
});

$("alert-form").addEventListener("input", () => {
  state.prefsDirty = true;
});

$("run-briefing").addEventListener("click", async () => {
  $("briefing").textContent = "Requesting briefing…";
  try {
    const result = await api("/api/briefing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: "Daily briefing",
        latitude: state.place && state.place.latitude,
        longitude: state.place && state.place.longitude,
        place: state.place && state.place.name,
      }),
    });
    $("briefing").replaceChildren();
    if (!result.available) {
      $("briefing").append(el("p", "", result.detail));
      $("briefing").append(el("p", "meta", "No Grok briefing was generated."));
      return;
    }
    $("briefing").append(el("p", "", result.text));
    $("briefing").append(el("p", "meta", `${result.engine} · ${result.model}`));
  } catch (err) {
    $("briefing").textContent = err.message;
  }
});

$("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("answer").textContent = "Asking Grok…";
  try {
    const result = await api("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: $("question").value,
        latitude: state.place && state.place.latitude,
        longitude: state.place && state.place.longitude,
        place: state.place && state.place.name,
      }),
    });
    $("answer").replaceChildren();
    $("answer").append(el("p", "", result.available ? result.text : result.detail));
  } catch (err) {
    $("answer").textContent = err.message;
  }
});

$("mission-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("run-mission").disabled = true;
  try {
    const created = await api("/api/missions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: $("query").value, domain: $("domain").value, depth: $("depth").value }),
    });
    await pollMission(created.id);
    state.poll = setInterval(() => pollMission(created.id).catch(() => {}), 1200);
  } catch (err) {
    $("run-mission").disabled = false;
    $("mission-hint").textContent = err.message;
  }
});

function tick() {
  $("clock").textContent = new Date().toISOString().slice(11, 19) + " UTC";
}
tick();
setInterval(tick, 1000);

window.addEventListener("offline", () => {
  $("link-state").textContent = "Browser offline";
  banner("The browser is offline. Displayed values are the last successful retrieval.");
});
window.addEventListener("online", () => {
  $("link-state").textContent = "Link online";
  banner("");
});

async function boot() {
  ensureMap("map-command");
  ensureMap("map-full");
  let prefs = {};
  try {
    prefs = await currentPrefs();
    fillPrefs(prefs);
  } catch (err) {
    banner(err.message);
  }
  try {
    await loadEngine();
  } catch (err) {
    banner(err.message);
  }
  try {
    const overview = await api("/api/overview");
    renderFeed($("command-feed"), overview.feed);
  } catch (err) {
    banner(err.message);
  }
  try {
    await loadHazards();
  } catch (err) {
    banner(err.message);
  }
  try {
    await loadCities();
  } catch (err) {
    banner(err.message);
  }
  drawMap("map-command");
  if (prefs.latitude != null && prefs.longitude != null) {
    await selectPlace({ name: prefs.place || "Saved location", latitude: prefs.latitude, longitude: prefs.longitude });
  } else {
    try {
      await loadAlerts();
    } catch (err) {
      banner(err.message);
    }
    renderKpis();
  }
}
boot();
setInterval(() => {
  if (state.place) selectPlace(state.place, { quiet: true, persist: false }).catch(() => {});
  loadHazards().then(() => {
    drawMap("map-command");
    if (state.maps["map-full"]) drawMap("map-full");
    updateMapNote();
  }).catch(() => {});
}, 10 * 60 * 1000);
