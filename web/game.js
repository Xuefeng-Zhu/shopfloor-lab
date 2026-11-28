"use strict";

const byId = id => document.getElementById(id);
const town = byId("town");
const ctx = town.getContext("2d");
const map = document.createElement("canvas");
map.width = town.width;
map.height = town.height;
const ink = "#202c28";
const themes = [
  { name: "Control", css: "control", badge: "#98c5ff", roof: "#527aa6", lawn: "#354f40" },
  { name: "Variant", css: "variant", badge: "#ffb078", roof: "#ab6d4e", lawn: "#43543a" },
];
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 2, minimumFractionDigits: 2,
});
const count = new Intl.NumberFormat("en-US");
const lift = value => value === null ? "Unavailable" : `${value >= 0 ? "+" : ""}${(100 * value).toFixed(2)}%`;
const dayMs = 5000;
const embedded = new URLSearchParams(location.search).get("embed") === "1";
const embedPause = byId("embed-pause");
document.documentElement.classList.toggle("embedded", embedded);
const guide = byId("guide");
const score = byId("score");
const speeds = [...document.querySelectorAll("[data-speed]")];
let replay;
let arms;
let scale;
let elapsed = 0;
let lastFrame;
let speed = embedded ? 4 : 1;
let paused = embedded && matchMedia("(prefers-reduced-motion: reduce)").matches;
let hudDay = -1;
let finished = false;
let pointer;

function block(painter, color, x, y, width, height) {
  painter.fillStyle = color;
  painter.fillRect(Math.round(x), Math.round(y), width, height);
}

function tree(painter, x, y, index) {
  block(painter, "#263d31", x - 7, y + 7, 19, 5);
  block(painter, "#6e6047", x, y + 2, 4, 9);
  block(painter, "#253e32", x - 7, y - 7, 18, 14);
  block(painter, index % 2 ? "#709454" : "#5e8554", x - 5, y - 9, 14, 13);
  block(painter, "#98a866", x - 3, y - 8, 7, 3);
}

function house(painter, x, y, theme) {
  block(painter, "#28392f", x - 13, y - 4, 29, 14);
  block(painter, "#c8ae83", x - 11, y - 9, 22, 16);
  block(painter, ink, x - 14, y - 12, 28, 7);
  block(painter, theme.roof, x - 13, y - 15, 26, 8);
  block(painter, theme.roof, x - 9, y - 18, 18, 4);
  block(painter, "#e0d594", x - 8, y - 4, 5, 5);
  block(painter, ink, x + 2, y - 3, 5, 10);
  block(painter, "#a69976", x + 2, y + 7, 5, 4);
}

function store(painter, x, theme) {
  block(painter, "#26382d", x - 84, 113, 176, 38);
  block(painter, "#988a6c", x - 85, 119, 170, 17);
  block(painter, ink, x - 79, 54, 158, 67);
  block(painter, theme.roof, x - 74, 50, 148, 24);
  block(painter, theme.badge, x - 74, 50, 148, 4);
  block(painter, "#d4c39b", x - 73, 75, 146, 42);
  for (let i = 0; i < 12; i++) {
    block(painter, i % 2 ? "#ece1be" : theme.roof, x - 78 + i * 13, 73, 13, 17);
  }
  for (const offset of [-63, 25]) {
    block(painter, ink, x + offset, 93, 38, 19);
    block(painter, "#739e91", x + offset + 3, 96, 32, 13);
    block(painter, "#c4e2c8", x + offset + 7, 97, 4, 10);
  }
  block(painter, ink, x - 13, 91, 26, 27);
  block(painter, "#94aa91", x - 9, 94, 7, 20);
  block(painter, "#94aa91", x + 2, 94, 7, 20);
  block(painter, theme.badge, x - 13, 118, 26, 3);
}

function prepareMap() {
  const painter = map.getContext("2d");
  for (const arm of arms) {
    const { offset, theme } = arm;
    const center = offset + 240;
    painter.save();
    painter.beginPath();
    painter.rect(offset, 0, 480, map.height);
    painter.clip();
    block(painter, theme.lawn, offset, 0, 480, map.height);
    for (let i = 0; i < 620; i++) {
      const x = offset + (i * 103 + i * i * 17) % 480;
      const y = (i * 79 + i * i * 3) % 361;
      block(painter, i % 3 ? "#53684a" : "#637a52", x, y, 2, 2);
    }
    for (const y of [143, 218, 286, 350]) {
      block(painter, "#2b3830", offset, y - 2, 480, 15);
      block(painter, "#676d57", offset, y, 480, 10);
      for (let x = 10; x < 480; x += 25) {
        block(painter, "#929176", offset + x, y + 4, 9, 1);
      }
    }
    for (const x of [25, 240, 455]) {
      block(painter, "#676d57", offset + x - 4, 143, 9, 217);
    }
    for (let i = 0; i < 18; i++) {
      const x = offset + 22 + i * 83 % 438;
      const y = i % 2 ? 102 + i * 31 % 238 : 51 + i * 41 % 286;
      if (Math.abs(x - center) > 92 || y > 156) tree(painter, x, y, i);
    }
    const lots = new Set();
    arm.shoppers.forEach((shopper, i) => {
      const { x, y } = shopper.home;
      const lane = Math.min(2, Math.floor(Math.abs(y) * 3.2 + Math.abs(x) * 1.1));
      const column = Math.max(0, Math.min(11, Math.round(5.5 + x * 5.5 + (y < 0 ? -0.4 : 0.4))));
      const homeX = offset + 40 + 36 * column;
      const homeY = 199 + 68 * lane;
      const lot = `${lane}/${column}`;
      if (!lots.has(lot)) {
        house(painter, homeX, homeY, theme);
        lots.add(lot);
      }
      shopper.walk = {
        x: homeX + (i % 5) - 2,
        y: homeY + 12,
        start: (i * 67 % 101) / 101 * .53,
        duration: .24 + shopper.distance_km / 8 * .15,
        wiggle: i % 7 - 3,
      };
    });
    store(painter, center, theme);
    painter.restore();
  }
  block(painter, "#242f2b", 477, 0, 6, map.height);
  for (let y = 4; y < map.height; y += 14) block(painter, "#b0b194", 479, y, 2, 6);
}

function sprite(x, y, theme, cycle, event, label) {
  const stride = Math.floor(cycle * 27) % 2;
  block(ctx, "#2a3b30", x - 6, y + 1, 14, 3);
  block(ctx, ink, x - 4, y - 4, 3, 5 + stride);
  block(ctx, ink, x + 1, y - 4, 3, 6 - stride);
  block(ctx, theme.roof, x - 5, y - 11, 10, 8);
  block(ctx, theme.badge, x + 1, y - 9, 4, 3);
  block(ctx, "#e6b88b", x - 3, y - 17, 7, 6);
  block(ctx, ink, x - 4, y - 18, 8, 3);
  block(ctx, "#d6a25c", x + 5, y - 7, 6, 4);
  block(ctx, "#eed191", x + 6, y - 9, 4, 2);
  const sticker = event.padded_to_threshold ? "$50!" : event.took_second_unit ? "+1" : "";
  if (sticker) {
    ctx.font = "bold 10px monospace";
    const width = ctx.measureText(sticker).width + 6;
    block(ctx, "#202c28", x + 5, y - 31, width + 2, 14);
    block(ctx, event.padded_to_threshold ? "#e9e28a" : theme.badge, x + 6, y - 30, width, 12);
    ctx.fillStyle = ink;
    ctx.fillText(sticker, x + 9, y - 21);
  }
  if (label) {
    ctx.font = "bold 10px monospace";
    const rightEdge = x < 480 ? 477 : 960;
    const width = ctx.measureText(label).width + 8;
    const left = Math.min(x - 4, rightEdge - width);
    block(ctx, theme.badge, left, y + 5, width, 12);
    ctx.fillStyle = ink;
    ctx.fillText(label, left + 4, y + 14);
  }
}

function draw(day, progress) {
  ctx.drawImage(map, 0, 0);
  for (const arm of arms) {
    const walkers = [];
    for (const shopper of arm.shoppers) {
      const event = shopper.events[day];
      if (!event.visited) continue;
      const walk = shopper.walk;
      const phase = (progress - walk.start) / walk.duration;
      if (phase < 0 || phase > 1.16) continue;
      const path = Math.min(1, phase);
      const endX = arm.offset + 240 + walk.wiggle * 8;
      const x = walk.x + (endX - walk.x) * path;
      const y = walk.y + (133 + walk.wiggle - walk.y) * path;
      walkers.push({ x, y, phase, event });
    }
    walkers.sort((a, b) => a.y - b.y);
    // Repeat the full badge key on a representative walker so it stays legible.
    const hovered = pointer && walkers.findLast(walker =>
      Math.abs(walker.x - pointer.x) < 13 && Math.abs(walker.y - 8 - pointer.y) < 14);
    const featured = hovered || walkers.find(walker => walker.x < arm.offset + 335 && walker.y > 162);
    for (const walker of walkers) {
      if (walker !== featured) sprite(walker.x, walker.y, arm.theme, walker.phase, walker.event, "");
    }
    if (featured) sprite(featured.x, featured.y, arm.theme, featured.phase, featured.event, arm.key);
  }
}

function trend(arm, settled) {
  const canvas = arm.card.querySelector("canvas");
  const painter = canvas.getContext("2d");
  painter.clearRect(0, 0, canvas.width, canvas.height);
  for (const [key, color] of [["revenue", "#b7d98a"], ["margin", "#ffd187"]]) {
    painter.strokeStyle = color;
    painter.lineWidth = 2;
    painter.beginPath();
    painter.moveTo(2, canvas.height - 3);
    for (let i = 0; i < settled; i++) {
      const x = 2 + (i + 1) / replay.days * (canvas.width - 4);
      const y = canvas.height - 3 - arm.daily[i].cumulative[key] / scale * (canvas.height - 6);
      painter.lineTo(x, y);
    }
    painter.stroke();
  }
}

function updateHud(day, settled) {
  byId("day").textContent = `Day ${day + 1}/${replay.days}`;
  [...byId("ticks").children].forEach((tick, i) => tick.classList.toggle("elapsed", i <= day));
  for (const arm of arms) {
    const totals = settled ? arm.daily[settled - 1].cumulative : { visits: 0, revenue: 0, margin: 0 };
    const exposed = arm.daily[0].exposed;
    const shoppers = arm.daily[0].shoppers ?? exposed;
    const values = [count.format(exposed), count.format(totals.visits),
      dollars.format(totals.revenue / (shoppers || 1)), dollars.format(totals.margin / (shoppers || 1))];
    arm.card.querySelectorAll("dd").forEach((element, i) => { element.textContent = values[i]; });
    trend(arm, settled);
  }
}

const reportInput = byId("rehearsal-file");
const reportPanel = byId("rehearsal-report");
const reportStatus = byId("rehearsal-status");
let reportSelection = 0;

function renderReport(report, title) {
  const plan = report?.power_plan;
  const passingVerdicts = ["Run it live", "Run it live (sized)"];
  if (typeof report?.flag_key !== "string" || typeof report.reason !== "string" ||
      ![...passingVerdicts, "Redesign", "Don't bother"].includes(report.verdict) ||
      !plan || (plan.required_shoppers !== null &&
        (!Number.isFinite(plan.required_shoppers) || !Number.isFinite(plan.required_days)))) {
    throw new Error("Invalid report");
  }

  byId("rehearsal-title").textContent = title ?? `Rehearsal · ${report.flag_key}`;
  byId("rehearsal-decision").textContent = report.verdict;
  byId("rehearsal-decision").className = passingVerdicts.includes(report.verdict) ? "pass" : "fail";
  byId("rehearsal-reason").textContent = report.reason;
  byId("rehearsal-power").textContent = plan.required_shoppers === null
    ? "Power plan unavailable"
    : `Power plan · ${count.format(plan.required_shoppers)} exposed shoppers · ${count.format(plan.required_days)} days`;
  reportPanel.hidden = false;
}

reportInput.addEventListener("change", async () => {
  const selection = ++reportSelection;
  const file = reportInput.files[0];
  reportPanel.hidden = true;
  reportStatus.textContent = "";
  if (!file) return;
  try {
    const report = JSON.parse(await file.text());
    if (selection !== reportSelection) return;
    renderReport(report);
    reportStatus.textContent = `Loaded ${report.flag_key}. The rehearsal appears on the end card.`;
  } catch {
    if (selection === reportSelection) reportStatus.textContent = "Choose a Shopfloor rehearsal report JSON file.";
  }
});

async function loadDefaultReport() {
  try {
    const response = await fetch("report-956.json");
    if (!response.ok) throw new Error(`Report request returned ${response.status}`);
    const report = await response.json();
    if (reportSelection) return;
    renderReport(report, "Experiment #956 · saved rehearsal");
    reportStatus.textContent = "Showing experiment #956 report on the end card. Playback uses a separate offline cohort.";
  } catch {
    if (!reportSelection) reportStatus.textContent = "The saved #956 report could not be loaded.";
  }
}

loadDefaultReport();

function showScore() {
  const result = replay.analysis;
  byId("score-source").textContent = replay.backend === "local"
    ? "Offline replay · local assignment" : "Assigned by Flagsmith Experimentation";
  if (replay.kill_switch) {
    byId("decision").textContent = "Promotions off";
    byId("verdict").textContent = result.text;
    byId("results").replaceChildren();
    score.showModal();
    return;
  }
  const { passed, tolerance, lower_bound: lower } = result.margin_guardrail;
  const [low, high] = result.revenue_ci;
  byId("decision").textContent = result.decision;
  byId("decision").className = result.decision === "Ship" ? "pass" : "fail";
  byId("verdict").textContent = passed
    ? result.text.split("\n").at(-1).replace(/^Decision /, "").replace(/^./, letter => letter.toUpperCase())
    : "The variant failed the gross margin guardrail.";
  const rows = [
    ["Revenue / shopper", lift(result.lifts.revenue),
      `95% CI ${dollars.format(low)} to ${dollars.format(high)} per shopper`,
      result.lifts.revenue >= 0 ? "pass" : "fail"],
    ["Margin / shopper", `${lift(result.lifts.margin)} · ${passed ? "PASS" : "FAIL"}`,
      `Guardrail ${(tolerance * 100).toFixed(0)}% tolerance · lower bound ${dollars.format(lower)}`,
      passed ? "pass" : "fail"],
    ["Sample ratio (SRM)", result.srm_pass ? "PASS" : "FAIL",
      `50 / 50 allocation check · p = ${result.srm_p.toPrecision(3)}`, result.srm_pass ? "pass" : "fail"],
  ];
  for (const [name, segment] of Object.entries(result.segments ?? {})) {
    const revenue = segment.metrics.revenue;
    const margin = segment.metrics.margin;
    rows.push([
      name === "multibuy_lovers" ? "Multibuy lovers" : "Large households",
      revenue ? lift(revenue.lift) : "—",
      revenue ? `Revenue 95% CI ${lift(revenue.ci[0])} to ${lift(revenue.ci[1])} · Margin ${margin ? lift(margin.lift) : "—"}` :
        "Revenue lift unavailable",
      "",
    ]);
  }
  byId("results").replaceChildren(...rows.map(([label, value, detail, css]) => {
    const row = document.createElement("article");
    row.className = "result";
    row.innerHTML = `<div><span>${label}</span><strong class="${css}">${value}</strong></div><small>${detail}</small>`;
    return row;
  }));
  score.showModal();
}

function frame(now) {
  if (lastFrame !== undefined && !paused && !guide.open && !finished) {
    elapsed += (now - lastFrame) * speed;
  }
  lastFrame = now;
  if (embedded && paused) {
    requestAnimationFrame(frame);
    return;
  }
  if (embedded) elapsed %= replay.days * dayMs;
  const day = Math.min(replay.days - 1, Math.floor(elapsed / dayMs));
  const progress = Math.min(1, elapsed / dayMs - day);
  const settled = day + Number(progress >= .93);
  const marker = day * 2 + settled - day;
  if (marker !== hudDay) {
    if (!embedded) updateHud(day, settled);
    hudDay = marker;
  }
  draw(day, progress);
  if (!embedded && progress === 1 && !finished && !guide.open) {
    finished = true;
    byId("pause").disabled = true;
    showScore();
  }
  requestAnimationFrame(frame);
}

function restart() {
  if (score.open) score.close();
  elapsed = 0;
  finished = false;
  paused = false;
  byId("pause").disabled = false;
  byId("pause").textContent = "Pause";
}

function togglePause() {
  if (!replay || finished) return;
  paused = !paused;
  byId("pause").textContent = paused ? "Resume" : "Pause";
  embedPause.textContent = paused ? "Play preview" : "Pause 4×";
}

function toggleHelp() {
  if (guide.open) guide.close();
  else if (!score.open) guide.showModal();
}

town.addEventListener("pointermove", event => {
  const bounds = town.getBoundingClientRect();
  pointer = {
    x: (event.clientX - bounds.left) * town.width / bounds.width,
    y: (event.clientY - bounds.top) * town.height / bounds.height,
  };
});
town.addEventListener("pointerleave", () => { pointer = undefined; });

byId("pause").addEventListener("click", togglePause);
embedPause.addEventListener("click", togglePause);
byId("restart").addEventListener("click", restart);
byId("replay").addEventListener("click", restart);
byId("help").addEventListener("click", toggleHelp);
byId("close-guide").addEventListener("click", () => guide.close());
byId("close-score").addEventListener("click", () => score.close());
speeds.forEach(button => button.addEventListener("click", () => {
  speed = Number(button.dataset.speed);
  speeds.forEach(option => option.setAttribute("aria-pressed", String(option === button)));
}));
document.addEventListener("keydown", event => {
  if (!embedded && event.key.toLowerCase() === "h" && !event.repeat) toggleHelp();
});

async function load() {
  const response = await fetch("replay.json");
  if (!response.ok) throw new Error(`Replay request returned ${response.status}`);
  replay = await response.json();
  byId("feature").textContent = replay.feature;
  byId("ticks").replaceChildren(...Array.from({ length: replay.days }, () => document.createElement("i")));
  arms = Object.entries(replay.arms).map(([key, arm], i) => {
    const theme = replay.kill_switch ? { ...themes[i], name: "No promotion" } : themes[i];
    const sign = document.createElement("div");
    sign.className = `sign ${theme.css}`;
    const label = document.createElement("span");
    label.textContent = replay.kill_switch ? "STORE" : `${theme.name.toUpperCase()} STORE · ${key}`;
    const offer = document.createElement("strong");
    offer.textContent = arm.promo;
    sign.append(label, offer);
    byId("signs").append(sign);
    const card = document.createElement("article");
    card.className = `arm ${theme.css}`;
    card.innerHTML = `<h2>${theme.name.toUpperCase()} · FULL COHORT</h2>
      <dl><div><dt>Exposed</dt><dd></dd></div><div><dt>Visits</dt><dd></dd></div>
      <div><dt>Revenue/<wbr>shopper</dt><dd></dd></div><div><dt>Margin/<wbr>shopper</dt><dd></dd></div></dl>
      <div class="trend"><small><span class="revenue">Revenue</span><br><span class="margin">Margin</span></small>
      <canvas width="300" height="30" role="img" aria-label="Cumulative revenue and gross margin in dollars"></canvas></div>`;
    byId("metrics").append(card);
    return { ...arm, key, theme, offset: replay.kill_switch ? 240 : i * 480, card };
  });
  scale = Math.max(1, ...arms.flatMap(arm => arm.daily.map(day => day.cumulative.revenue)));
  const sampled = arms.map(arm => arm.shoppers.length);
  const sampleLabel = sampled[0] === sampled[1] ? `${sampled[0]} shoppers per arm` : `${sampled.join(" / ")} shoppers`;
  byId("kill-switch").textContent = `Kill switch ${replay.kill_switch ? "on" : "off"}`;
  byId("source").textContent = `${replay.backend === "local" ? "OFFLINE REPLAY" : "FLAGSMITH REPLAY"} · ${sampleLabel} shown`;
  prepareMap();
  if (embedded) {
    draw(0, 0);
    embedPause.textContent = paused ? "Play preview" : "Pause 4×";
    document.documentElement.classList.add("replay-ready");
  }
  requestAnimationFrame(frame);
}

load().catch(error => {
  byId("status").textContent = "Could not load the replay. Run scripts/serve_ui.sh to regenerate and serve it.";
  console.error(error);
});
