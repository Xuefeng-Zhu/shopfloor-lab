"use strict";

const $ = (id) => document.getElementById(id);
const mode = new URLSearchParams(location.search).get("demo");
let demo = mode === "1";
const regions = ["west", "east", "central"];
const formats = ["supercenter", "neighborhood", "express"];
const tiers = ["none", "gold"];
const storageKey = "retail-console.connection";
const state = { connection: null, snapshot: null, change: null, demoKill: {}, busy: false };

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function apiRoot(input) {
  const url = new URL(input);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
    throw new Error("Enter an HTTP(S) base URL without credentials, query, or fragment.");
  }
  const loopback = ["localhost", "127.0.0.1", "[::1]"];
  if (!window.isSecureContext || (url.protocol === "http:" && !loopback.includes(url.hostname))) {
    throw new Error("Use HTTPS for authenticated connections or open the console and API through loopback.");
  }
  const base = url.href.replace(/\/+$/, "");
  return base.endsWith("/api/v1") ? base : base + "/api/v1";
}

async function request(connection, path, method = "GET", data) {
  const authorization = /^(Token|Api-Key) /i.test(connection.token) ? connection.token : "Token " + connection.token;
  const options = { method, headers: { Authorization: authorization }, redirect: "error", cache: "no-store" };
  if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  const response = await fetch(connection.root + "/" + path, options);
  if (!response.ok) throw new Error(`Flagsmith returned HTTP ${response.status} for ${method} ${path.split("?")[0]}.`);
  return response.json();
}

async function list(connection, path, params = {}) {
  let query = new URLSearchParams({ page_size: 200, ...params });
  const rows = [];
  const seen = new Set();
  while (query) {
    const page = query.toString();
    if (seen.has(page)) throw new Error("Flagsmith returned a repeated pagination link.");
    seen.add(page);
    const data = await request(connection, path + "?" + page);
    if (Array.isArray(data)) return data;
    rows.push(...data.results);
    query = data.next ? new URL(data.next, connection.root).searchParams : null;
  }
  return rows;
}

function readConfig(value) {
  return typeof value === "string" ? JSON.parse(value) : value;
}

function probeId(region, format, tier) {
  return `retail-probe-${region}-${format}-${tier}`;
}

async function liveSnapshot(connection, environment) {
  const path = `environments/${encodeURIComponent(environment.key)}/`;
  const [killStates, calendarStates, probes] = await Promise.all([
    list(connection, path + "featurestates/", { feature: connection.kill }),
    list(connection, path + "featurestates/", { feature: connection.calendar }),
    list(connection, path + "identities/", { q: "retail-probe-" }),
  ]);
  const isBase = (row) => row.identity == null && row.feature_segment == null;
  const kills = killStates.filter(isBase);
  const calendars = calendarStates.filter(isBase);
  if (calendars.length !== 1) throw new Error("Expected one environment state for promo_calendar.");
  if (kills.length !== 1) throw new Error("Expected one environment state for promo_kill_switch.");
  const evaluations = await Promise.all(probes.map(async ({ id, identifier }) => {
    const rows = await request(connection, path + `identities/${id}/featurestates/all/`);
    return [identifier, Object.fromEntries(rows.map((row) => [row.feature.name, row]))];
  }));
  const calendar = calendars[0]?.enabled ? readConfig(calendars[0].feature_state_value) : null;
  return {
    kill: kills[0].enabled,
    killPath: path + `featurestates/${kills[0].id}/`,
    flags: Object.fromEntries(evaluations),
    calendar: calendar?.promos ?? [],
  };
}

function demoSnapshot(environment) {
  const flags = {};
  const variants = ["control", "pantry_10", "basket_5"];
  const kill = state.demoKill[environment.name] ?? false;
  regions.forEach((region, row) => formats.forEach((format, column) => tiers.forEach((tier, index) => {
    flags[probeId(region, format, tier)] = {
      weekly_promo: {
        enabled: true,
        feature_state_value: { id: variants[(row * 2 + column + index) % variants.length] },
      },
      promo_kill_switch: { enabled: kill },
      self_checkout_enabled: { enabled: format !== "express" },
      loyalty_double_points: { enabled: tier === "gold" },
      store_hours_banner: { enabled: true },
    };
  })));
  return { kill, flags, calendar: state.demoCalendar, killPath: `demo/${environment.name}/promo_kill_switch` };
}

function enabled(flags, name, yes, no) {
  return flags[name] ? (flags[name].enabled ? yes : no) : "Unknown";
}

function renderProbe(flags, tier) {
  const row = element("div", undefined, "probe");
  row.append(element("small", tier === "none" ? "None" : "Gold"));
  const info = element("div");
  if (!flags) {
    info.append(element("small", "Probe missing"));
  } else {
    const promo = flags.weekly_promo;
    const paused = flags.promo_kill_switch?.enabled;
    let variant = promo?.enabled ? "Unknown variant" : "Promo off";
    if (promo?.enabled) {
      try {
        variant = readConfig(promo.feature_state_value)?.id ?? variant;
      } catch {
        variant = "Invalid promo JSON";
      }
    }
    const tone = paused ? "paused" : variant === "control" ? "" : "offer";
    info.append(element("strong", paused ? `Paused · ${variant}` : variant, tone));
    info.append(element("small", [
      enabled(flags, "self_checkout_enabled", "Checkout on", "Checkout off"),
      enabled(flags, "loyalty_double_points", "2× points", "1× points"),
      enabled(flags, "store_hours_banner", "Hours on", "Hours off"),
    ].join(" · "), "flags"));
  }
  row.append(info);
  return row;
}

function renderMap(flags) {
  const table = element("table", undefined, "map-table");
  table.setAttribute("aria-label", "Evaluated store flags by region and format");
  const header = table.createTHead().insertRow();
  for (const name of ["Region", ...formats]) {
    const th = element("th", name);
    th.scope = "col";
    header.append(th);
  }
  const body = table.createTBody();
  for (const region of regions) {
    const row = body.insertRow();
    const th = element("th", region);
    th.scope = "row";
    row.append(th);
    for (const format of formats) {
      const cell = row.insertCell();
      for (const tier of tiers) cell.append(renderProbe(flags[probeId(region, format, tier)], tier));
    }
  }
  $("map").replaceChildren(table);
}

function renderCalendar(promos) {
  const items = Array.isArray(promos) ? promos.filter((promo) =>
    promo && typeof promo.name === "string" &&
    Number.isFinite(Date.parse(promo.start)) && Date.parse(promo.end) > Date.parse(promo.start)
  ) : [];
  const stamp = (date) => new Date(date).toISOString().slice(0, 16).replace("T", " ");
  $("timeline").replaceChildren(...items.sort((a, b) => Date.parse(a.start) - Date.parse(b.start)).map((promo) => {
    const item = element("li");
    item.append(element("strong", promo.name), element("small", `${promo.variant ?? ""}`),
      element("small", `${stamp(promo.start)} →`), element("small", stamp(promo.end)));
    return item;
  }));
  if (!items.length) $("timeline").append(element("li", "No scheduled promos"));
}

function renderSnapshot(snapshot) {
  state.snapshot = snapshot;
  $("kill-status").textContent = snapshot ? (snapshot.kill ? "Engaged · promos paused" : "Disengaged · promos available") : "Awaiting connection";
  $("kill").textContent = snapshot?.kill ? "Disengage kill switch" : "Engage kill switch";
  updateControls();
  if (snapshot) {
    renderMap(snapshot.flags);
    renderCalendar(snapshot.calendar);
  } else {
    $("map").replaceChildren(element("p", "Store evaluations appear after connecting.", "empty"));
    $("timeline").replaceChildren();
  }
}

function renderReport(report, source) {
  if (!report?.segments || typeof report.segments !== "object" || Array.isArray(report.segments)) {
    throw new Error("Expected a Shopfloor report with a segments object.");
  }
  const table = element("table", undefined, "risk-table");
  table.setAttribute("aria-label", "Gross margin risk by rehearsal segment");
  const head = table.createTHead().insertRow();
  for (const label of ["Shopper segment", "Margin lift", "95% CI", "Guardrail risk"]) {
    const th = element("th", label);
    th.scope = "col";
    head.append(th);
  }
  const percent = (value) => (value * 100).toFixed(2) + "%";
  const body = table.createTBody();
  const guardrail = report.guardrails?.find((metric) => metric.event === "gross_margin");
  const entries = Object.entries(report.segments);
  if (!entries.length) throw new Error("This report has no shopper segments.");
  for (const [name, segment] of entries) {
    const metric = segment?.effects?.find((effect) =>
      effect.event === "gross_margin" && (!guardrail || effect.aggregation === guardrail.aggregation));
    const estimate = metric?.estimate;
    const row = body.insertRow();
    const th = element("th", name.replaceAll("_", " "));
    th.scope = "row";
    row.append(th);
    const available = Number.isFinite(estimate?.lift) && estimate.ci?.length === 2 && estimate.ci.every(Number.isFinite);
    const tolerance = guardrail?.tolerance;
    const eligible = available && Number.isFinite(tolerance) && ["increase", "decrease"].includes(guardrail.direction);
    const bound = eligible ? (guardrail.direction === "decrease" ? -estimate.ci[1] : estimate.ci[0]) : null;
    const risk = eligible && bound < -tolerance;
    row.insertCell().textContent = available ? percent(estimate.lift) : "—";
    row.insertCell().textContent = available ? estimate.ci.map(percent).join(" to ") : "—";
    const cell = row.insertCell();
    cell.textContent = eligible ? (risk ? "At risk" : "Clear") : "Unavailable";
    if (eligible) cell.className = risk ? "breach" : "clear";
  }
  const threshold = Number.isFinite(guardrail?.tolerance) ? ` · ${percent(guardrail.tolerance)} tolerance` : "";
  $("report-source").textContent = source + threshold;
  $("risk").replaceChildren(table);
}

function status(message, error = false) {
  $("status").textContent = message;
  $("status").classList.toggle("error", error);
}

function updateControls() {
  $("environment").disabled = state.busy || !state.environments?.length;
  $("connect").disabled = state.busy;
  $("disconnect").disabled = state.busy;
  $("kill").disabled = state.busy || !state.snapshot;
}

async function run(action) {
  if (state.busy) return;
  state.busy = true;
  updateControls();
  try {
    await action();
  } catch (error) {
    status(error.message, true);
  } finally {
    state.busy = false;
    updateControls();
  }
}

function selectedEnvironment() {
  return state.environments.find(({ name }) => name === $("environment").value);
}

function setEnvironments(environments) {
  state.environments = environments;
  $("environment").replaceChildren(...environments.map(({ name }) => new Option(name, name)));
  if (environments.some(({ name }) => name === "store-prod")) $("environment").value = "store-prod";
}

async function refresh() {
  renderSnapshot(null);
  status("Loading retail flags…");
  const environment = selectedEnvironment();
  const snapshot = demo ? demoSnapshot(environment) : await liveSnapshot(state.connection, environment);
  renderSnapshot(snapshot);
  const count = Object.keys(snapshot.flags).length;
  status(`${demo ? "Demo mode" : "Connected"} · ${count}/18 store probes`);
}

async function connect(base, token) {
  renderSnapshot(null);
  setEnvironments([]);
  state.connection = null;
  sessionStorage.removeItem(storageKey);
  $("disconnect").hidden = true;
  const connection = { root: apiRoot(base), token: token.trim() };
  status("Connecting to Flagsmith…");
  const org = (await list(connection, "organisations/")).find(({ name }) => name === "Retail Store");
  if (!org) throw new Error("Retail Store organisation missing. Run the bootstrap first.");
  const projects = await list(connection, "projects/", { organisation: org.id });
  const project = projects.find(({ name }) => name === "Retail Store");
  if (!project) throw new Error("Retail Store project missing. Run the bootstrap first.");
  const [envs, features] = await Promise.all([
    list(connection, "environments/", { project: project.id }),
    list(connection, `projects/${project.id}/features/`),
  ]);
  connection.kill = features.find(({ name }) => name === "promo_kill_switch")?.id;
  connection.calendar = features.find(({ name }) => name === "promo_calendar")?.id;
  const environments = envs.filter(({ name }) => ["store-prod", "store-staging"].includes(name))
    .map(({ name, api_key }) => ({ name, key: api_key }));
  if (!connection.kill || !connection.calendar || !environments.length) {
    throw new Error("Retail flags or environments are missing. Run the bootstrap first.");
  }
  state.connection = connection;
  setEnvironments(environments);
  sessionStorage.setItem(storageKey, JSON.stringify({ base, token: connection.token }));
  $("token").value = "";
  $("disconnect").hidden = false;
  await refresh();
}

$("connection").addEventListener("submit", (event) => {
  event.preventDefault();
  run(() => connect($("base").value, $("token").value));
});
$("disconnect").addEventListener("click", () => {
  sessionStorage.removeItem(storageKey);
  $("token").value = "";
  state.connection = null;
  $("disconnect").hidden = true;
  setEnvironments([]);
  updateControls();
  renderSnapshot(null);
  status("Disconnected");
});
$("environment").addEventListener("change", () => run(refresh));
$("report").addEventListener("change", async () => {
  const [file] = $("report").files;
  if (!file) return;
  try {
    renderReport(JSON.parse(await file.text()), file.name);
  } catch (error) {
    $("report-source").textContent = `Could not load ${file.name}: ${error.message}`;
    $("risk").replaceChildren();
  }
});

$("kill").addEventListener("click", () => {
  const { kill, killPath } = state.snapshot;
  const environment = selectedEnvironment().name;
  state.change = { environment, from: kill, enabled: !kill, path: killPath };
  $("change").textContent = `${environment} · promo_kill_switch.enabled: ${kill} → ${!kill}`;
  $("request").textContent = (demo ? "Demo simulation " : "PUT /api/v1/") +
    killPath + "\n" + JSON.stringify({ enabled: !kill });
  $("confirmation").showModal();
  $("cancel").focus();
});
$("cancel").addEventListener("click", () => $("confirmation").close());
$("confirm").addEventListener("click", () => {
  const { environment, from, enabled, path } = state.change;
  $("confirmation").close();
  run(async () => {
    if (demo) {
      state.demoKill[environment] = enabled;
    } else {
      const current = await request(state.connection, path);
      if (current.enabled !== from) {
        await refresh();
        throw new Error("The kill switch changed since it was loaded. Review the updated state.");
      }
      renderSnapshot(null);
      await request(state.connection, path, "PUT", { enabled });
      const saved = await request(state.connection, path);
      if (saved.enabled !== enabled) throw new Error("Flagsmith did not confirm the requested kill-switch value.");
    }
    await refresh();
  });
});

async function bundledReport() {
  const response = await fetch("sample-report.json");
  if (!response.ok) throw new Error("Could not load the bundled rehearsal report.");
  renderReport(await response.json(), "Bundled Shopfloor rehearsal · Experiment #956");
}

run(async () => {
  if (mode === null) {
    const response = await fetch("demo-config.json", { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load the console configuration.");
    const { defaultDemo } = await response.json();
    demo = defaultDemo === true;
  }

  if (demo) {
    $("connection").hidden = true;
    $("mode-link").textContent = "Connect to Flagsmith";
    $("mode-link").href = "?demo=0";
    const calendar = await fetch("sample-calendar.json");
    if (!calendar.ok) throw new Error("Could not load the demo calendar.");
    state.demoCalendar = (await calendar.json()).promos;
    setEnvironments(["store-prod", "store-staging"].map((name) => ({ name })));
    await bundledReport();
    await refresh();
    return;
  }

  const saved = sessionStorage.getItem(storageKey);
  if (saved) {
    const { base, token } = JSON.parse(saved);
    $("base").value = base;
    $("token").value = token;
    await connect(base, token);
  }
});
