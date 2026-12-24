const state = {
  view: "operations",
  desk: "all",
  missionId: null,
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
  } catch (err) {
    /* citation stays plain text */
  }
  return el("span", "", title);
}

function when(value) {
  if (!value) return "time unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toISOString().replace(".000Z", "Z");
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

function setView(name) {
  state.view = name;
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === name);
  });
  document.querySelectorAll(".view").forEach((view) => {
    view.classList.toggle("active", view.id === `view-${name}`);
  });
  if (name === "watchfloor") loadWatch();
  if (name === "science") loadScience();
  if (name === "trends") loadTrends();
  if (name === "reports") loadReports();
  if (name === "archive") loadArchive();
  if (name === "companies") loadCompanies();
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
    row.append(el("div", "meta", `${item.publisher || item.source} · ${item.desk || ""} · ${when(item.published_at || item.collected_at)}`));
    if (item.snippet) row.append(el("div", "meta", item.snippet));
    target.append(row);
  });
}

function renderSources(target, sources) {
  target.replaceChildren();
  if (!sources.length) {
    target.append(el("p", "empty", "Source checks begin with the first watchfloor refresh."));
    return;
  }
  sources.forEach((source) => {
    const card = el("div", "source");
    card.append(el("b", "", source.source));
    const status = el("small", source.ok ? "ok" : "down", source.ok ? "online" : "degraded");
    card.append(status);
    card.append(el("small", "", ` ${source.latency_ms || 0} ms`));
    target.append(card);
  });
}

function renderMissions(target, missions) {
  target.replaceChildren();
  if (!missions.length) {
    target.append(el("p", "empty", "No missions filed yet."));
    return;
  }
  missions.forEach((mission) => {
    const row = el("button", "item");
    row.style.background = "transparent";
    row.style.border = "0";
    row.style.textAlign = "left";
    row.style.width = "100%";
    row.append(el("div", "", mission.query));
    row.append(el("div", "meta", `${mission.id} · ${mission.domain} · ${mission.depth} · ${mission.status}`));
    row.addEventListener("click", () => openMission(mission.id));
    target.append(row);
  });
}

async function refreshOperations() {
  const data = await api("/api/overview");
  const counts = data.counts;
  const kpis = [
    ["Sources online", `${counts.sources_online}/${counts.sources_seen || 0}`],
    ["Watch items", counts.feed_items],
    ["Missions", counts.missions],
    ["Active", counts.missions_active],
    ["Reports", counts.reports],
    ["Corroborated", counts.corroborated_findings],
  ];
  $("kpis").replaceChildren();
  kpis.forEach(([label, value]) => {
    const card = el("div", "kpi");
    card.append(el("span", "", label));
    card.append(el("strong", "", String(value)));
    $("kpis").append(card);
  });
  renderFeed($("ops-feed"), data.feed);
  renderSources($("ops-sources"), data.health);
  $("source-count").textContent = `${data.health.length} checked`;
  $("ops-trends").replaceChildren();
  if (!data.trends.length) $("ops-trends").append(el("p", "empty", "Trend signals appear after the watchfloor refresh."));
  data.trends.forEach((trend) => {
    const chip = el("div", "chip");
    chip.append(el("b", "", trend.term));
    chip.append(document.createTextNode(` · ${trend.desk} · ${trend.score}`));
    $("ops-trends").append(chip);
  });
  renderMissions($("ops-missions"), data.missions);
  const online = data.health.filter((item) => item.ok).length;
  $("watch-state").textContent = data.health.length
    ? `Watchfloor ${online}/${data.health.length} sources`
    : "Watchfloor collecting";
}

async function loadWatch() {
  const data = await api(`/api/feed?desk=${encodeURIComponent(state.desk)}`);
  renderFeed($("watch-feed"), data.items);
}

async function loadScience() {
  const [science, space] = await Promise.all([
    api("/api/feed?desk=science"),
    api("/api/feed?desk=aerospace"),
  ]);
  renderFeed($("science-feed"), science.items);
  renderFeed($("space-feed"), space.items);
}

async function loadTrends() {
  const data = await api("/api/trends");
  const box = $("trend-table");
  box.replaceChildren();
  if (!data.trends.length) {
    box.append(el("p", "empty", "No trend signals yet."));
    return;
  }
  const table = el("table");
  const head = el("tr");
  ["Term", "Desk", "Signal", "Example"].forEach((label) => head.append(el("th", "", label)));
  table.append(head);
  data.trends.forEach((trend) => {
    const row = el("tr");
    row.append(el("td", "", trend.term));
    row.append(el("td", "", trend.desk));
    row.append(el("td", "", String(trend.score)));
    row.append(el("td", "", trend.example || ""));
    table.append(row);
  });
  box.append(table);
}

async function loadCompanies() {
  const data = await api("/api/companies");
  const grid = $("company-grid");
  grid.replaceChildren();
  data.companies.forEach((company) => {
    const button = el("button", "company", company.name);
    button.append(el("small", "", "Open dossier"));
    button.addEventListener("click", () => startDossier(company.name));
    grid.append(button);
  });
}

async function loadReports(selectId) {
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
    row.append(el("div", "meta", `${when(report.created_at)} · confidence ${report.confidence}`));
    row.addEventListener("click", () => showReport(report.id));
    index.append(row);
  });
  if (selectId) showReport(selectId);
  else if (data.reports[0]) showReport(data.reports[0].id);
}

function renderReport(target, report) {
  const body = report.body;
  target.replaceChildren();
  const wrap = el("div", "report");
  wrap.append(el("p", "meta", `${body.classification} · ${body.domain} · ${body.depth} · ${when(body.prepared_at)}`));
  const bluf = el("p", "bluf", body.bluf);
  wrap.append(bluf);
  wrap.append(el("p", "meta", `Assessment confidence: ${body.confidence_label} (${body.confidence}) · ${body.document_count} records · ${body.publisher_count} publishers`));

  const section = (title, nodes) => {
    wrap.append(el("h3", "", title));
    nodes.forEach((node) => wrap.append(node));
  };

  section("Key judgments", (body.judgments || []).map((item) => {
    const p = el("p", "", `${item.confidence}: ${item.text}`);
    const basis = el("div", "meta", item.basis);
    const box = el("div");
    box.append(p, basis);
    return box;
  }));

  const findingNodes = (items, empty) => {
    if (!items || !items.length) return [el("p", "empty", empty)];
    return items.map((item) => {
      const box = el("div", "finding");
      box.append(el("div", `status ${item.status}`, item.status.replace("_", " ")));
      box.append(el("div", "", item.claim));
      box.append(el("div", "meta", `${(item.publishers || []).join(", ")} · ${item.notes || ""}`));
      return box;
    });
  };

  section("Corroborated findings", findingNodes(body.corroborated, "None in this collection."));
  section("Contested figures", findingNodes(body.contested, "No numeric disagreement detected."));
  section("Single-source items", findingNodes(body.unconfirmed, "None retained."));

  section("Timeline", (body.timeline || []).length ? body.timeline.map((item) => {
    const row = el("div", "item");
    row.append(safeLink(item.url, item.title));
    row.append(el("div", "meta", `${item.publisher} · ${when(item.when)}`));
    return row;
  }) : [el("p", "empty", "No dated records.")]);

  section("Collection gaps", (body.gaps || []).map((gap) => el("p", "", gap)));
  section("Method", [el("p", "", body.method)]);

  section("Source register", (body.sources || []).slice(0, 20).map((item) => {
    const row = el("div", "item");
    row.append(safeLink(item.url, item.title));
    row.append(el("div", "meta", `${item.publisher} · ${item.source}`));
    return row;
  }));
  target.append(wrap);
}

async function showReport(id) {
  const report = await api(`/api/reports/${id}`);
  $("report-title").textContent = report.title;
  $("report-confidence").textContent = report.body.confidence_label;
  renderReport($("report-body"), report);
}

async function loadArchive() {
  const data = await api("/api/missions");
  renderMissions($("archive"), data.missions);
}

function renderFindings(findings) {
  const box = $("findings");
  box.replaceChildren();
  $("finding-count").textContent = findings.length ? `${findings.length} clusters` : "";
  if (!findings.length) {
    box.append(el("p", "empty", "Findings appear when collection finishes."));
    return;
  }
  findings.slice(0, 12).forEach((item) => {
    const row = el("div", "finding");
    row.append(el("div", `status ${item.status}`, item.status.replace("_", " ")));
    row.append(el("div", "", item.claim));
    row.append(el("div", "meta", (item.publishers || []).join(", ")));
    box.append(row);
  });
}

async function pollMission(id) {
  const data = await api(`/api/missions/${id}`);
  $("mission-status").textContent = data.mission.status;
  const log = $("mission-log");
  log.replaceChildren();
  data.events.forEach((event) => {
    const item = el("li");
    item.append(el("strong", "", event.stage));
    item.append(document.createTextNode(` — ${event.message}`));
    log.append(item);
  });
  renderFindings(data.findings || []);
  if (data.report) {
    $("inline-report").hidden = false;
    $("inline-confidence").textContent = data.report.body.confidence_label;
    renderReport($("inline-report-body"), data.report);
  }
  if (data.mission.status === "complete" || data.mission.status === "failed") {
    clearInterval(state.poll);
    state.poll = null;
    $("run-mission").disabled = false;
    if (data.mission.status === "failed") {
      $("mission-hint").textContent = "Mission failed during collection or filing. The log below has the stage that stopped.";
    } else if (data.mission.status === "complete") {
      $("mission-hint").textContent = "Assessment filed. Open Reports to compare it with earlier missions.";
    }
    refreshOperations().catch(() => {});
  }
}

async function openMission(id) {
  state.missionId = id;
  setView("research");
  $("inline-report").hidden = true;
  await pollMission(id);
  const mission = await api(`/api/missions/${id}`);
  if (mission.mission.status === "queued" || mission.mission.status === "running") {
    $("run-mission").disabled = true;
    state.poll = setInterval(() => pollMission(id).catch(() => {}), 1200);
  }
}

async function startMission(query, domain, depth) {
  $("mission-hint").textContent = "Mission accepted. Collectors are running.";
  $("run-mission").disabled = true;
  $("inline-report").hidden = true;
  const created = await api("/api/missions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, domain, depth }),
  });
  state.missionId = created.id;
  setView("research");
  await pollMission(created.id);
  state.poll = setInterval(() => pollMission(created.id).catch((err) => {
    $("mission-hint").textContent = err.message;
  }), 1200);
}

async function startDossier(name) {
  $("query").value = `${name} artificial intelligence`;
  $("domain").value = "ai";
  await startMission(`${name} artificial intelligence`, "ai", "standard");
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});

document.querySelectorAll(".filter").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.desk = btn.dataset.desk;
    document.querySelectorAll(".filter").forEach((item) => item.classList.toggle("active", item === btn));
    loadWatch().catch(() => {});
  });
});

$("mission-form").addEventListener("submit", (event) => {
  event.preventDefault();
  startMission($("query").value, $("domain").value, $("depth").value).catch((err) => {
    $("run-mission").disabled = false;
    $("mission-hint").textContent = err.message;
  });
});

$("refresh-watch").addEventListener("click", () => {
  api("/api/monitor/refresh", { method: "POST" })
    .then(() => loadWatch())
    .catch((err) => { $("watch-state").textContent = err.message; });
});

function tick() {
  $("clock").textContent = new Date().toISOString().slice(11, 19) + " UTC";
}
tick();
setInterval(tick, 1000);

refreshOperations().catch(() => {
  $("watch-state").textContent = "Operations link unavailable";
});
setInterval(() => {
  if (state.view === "operations") refreshOperations().catch(() => {});
}, 8000);
