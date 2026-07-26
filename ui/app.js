/* Prahari dashboard — Leaflet CRS.Simple floorplan + WebSocket replay feed. */
"use strict";

const SPEED = 0.25;               // real seconds per simulated minute
let map, zoneLayers = {}, ws = null, mode = null, alertCount = 0;

const $ = (id) => document.getElementById(id);
const feed = $("feed");

/* ------------------------------------------------------------- map ---- */
async function initMap() {
  const gj = await (await fetch("/api/zones")).json();
  const [W, H] = gj.canvas;
  map = L.map("map", { crs: L.CRS.Simple, zoomControl: false, attributionControl: false,
                       dragging: false, scrollWheelZoom: false, doubleClickZoom: false });
  const bounds = [[0, 0], [H, W]];
  L.imageOverlay("/ui/floorplan.svg?v=2", bounds).addTo(map);
  map.fitBounds(bounds);

  for (const f of gj.features) {
    const ring = f.geometry.coordinates[0].map(([x, y]) => [y, x]);
    const layer = L.polygon(ring, zoneStyle("ok")).addTo(map);
    layer.bindTooltip(f.properties.id,
      { permanent: true, direction: "center", className: "zlabel" });
    zoneLayers[f.properties.id] = layer;
  }
  refreshRuleStats();
  refreshDecisionCount();
}

/* Normal zones are neutral; color appears only when something is wrong. */
function zoneStyle(level) {
  const c = { ok: "#3a424a", warning: "#cfa93f", danger: "#d98a43", critical: "#d95757" };
  return { color: c[level] || c.ok, weight: level === "ok" ? 1 : 2,
           fillColor: c[level] || c.ok, fillOpacity: level === "ok" ? 0.03 : 0.18 };
}
const ZRANK = { ok: 0, warning: 1, danger: 2, critical: 3 };
const zoneLevel = {};                  // zone -> current rank

function setZone(zone, level) {
  const l = zoneLayers[zone];
  if (l) { zoneLevel[zone] = ZRANK[level]; l.setStyle(zoneStyle(level)); }
}
/* Alerts may only escalate a zone; only a human decision de-escalates it. */
function raiseZone(zone, level) {
  if (ZRANK[level] >= (zoneLevel[zone] || 0)) setZone(zone, level);
}
function resetZones() { Object.keys(zoneLayers).forEach((z) => setZone(z, "ok")); }

async function refreshRuleStats() {
  const r = await (await fetch("/api/rules")).json();
  $("statRules").textContent = r.count;
  $("ruleSplit").textContent = `${r.gold} verified · ${r.compiled} compiled`;
}
async function refreshDecisionCount() {
  const a = await (await fetch("/api/audit")).json();
  $("statDecisions").textContent = a.count;
}

/* ---------------------------------------------------------- replay ---- */
function startReplay(newMode) {
  mode = newMode;
  if (ws) { ws.close(); ws = null; }
  resetZones();
  feed.innerHTML = "";
  alertCount = 0;
  $("alertCount").textContent = "";
  $("permits").innerHTML = '<div class="none">none active</div>';
  $("permitCount").textContent = "";
  $("btnBase").classList.toggle("on", mode === "baseline");
  $("btnComp").classList.toggle("on", mode === "compiler");
  log(`t+0  replay started — ${mode === "baseline" ? "threshold only" : "compiled rules"}`);

  ws = new WebSocket(`ws://${location.host}/ws?mode=${mode}&speed=${SPEED}`);
  const permits = {};
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type === "sensor" && msg.item.zone === "V-101") {
      const v = msg.item.values;
      $("statClock").textContent = `t+${msg.item.t_min}`;
      setRO("ro-h2s", v.h2s_ppm.toFixed(2), v.h2s_ppm >= 10 ? "bad" : v.h2s_ppm >= 6 ? "warn" : "");
      setRO("ro-o2", v.o2_pct.toFixed(1), v.o2_pct < 19.5 || v.o2_pct > 23.5 ? "bad" : "");
      setRO("ro-lel", v.lel_pct.toFixed(0), v.lel_pct >= 5 ? "bad" : "");
      setRO("ro-co", v.co_ppm.toFixed(0), v.co_ppm >= 50 ? "bad" : "");
    } else if (msg.type === "event") {
      const it = msg.item;
      if (it.event === "permit_issued") {
        permits[it.permit_id] = it;
        $("permits").innerHTML = Object.values(permits).map(p =>
          `<div class="permit"><span class="dot"></span><span class="id">${p.permit_id}</span>` +
          `<span>${p.permit_type.replace(/_/g, " ")}</span>` +
          `<span class="zone">${p.zone}</span></div>`).join("");
        $("permitCount").textContent = Object.keys(permits).length;
        log(`t+${it.t_min}  permit issued — ${it.permit_id} (${it.permit_type.replace(/_/g, " ")}) · ${it.zone}`);
      } else {
        log(`t+${it.t_min}  ${it.event} — ${it.zone}: ${it.note}`);
      }
    } else if (msg.type === "alert") {
      addAlert(msg.alert);
    } else if (msg.type === "done") {
      log(`t+45  replay complete`);
    }
  };
}

function setRO(id, val, cls) {
  const el = $(id);
  el.querySelector(".v").textContent = val;
  el.className = "ro " + cls;
}

function log(text) {
  const d = document.createElement("div");
  d.className = "log";
  d.textContent = text;
  feed.prepend(d);
}

/* ----------------------------------------------------------- alerts ---- */
const unacked = {};                    // zone -> undecided critical alerts

function addAlert(a) {
  alertCount += 1;
  $("alertCount").textContent = alertCount;

  const d = document.createElement("div");
  d.className = `alert ${a.severity}`;

  const head = document.createElement("div");
  head.className = "a-head";
  head.innerHTML = `<span class="sev">${a.severity.toUpperCase()}</span>` +
                   `<span class="a-title"></span>`;
  head.querySelector(".a-title").textContent = a.title;
  d.append(head);

  const meta = document.createElement("div");
  meta.className = "a-meta";
  meta.textContent = `${a.zone} · t+${a.t_min} · ${a.rule_id}`;
  d.append(meta);

  if (a.lead_time_min) {
    const lead = document.createElement("div");
    lead.className = "a-lead";
    lead.textContent = `${Math.round(a.lead_time_min)} min before threshold`;
    d.append(lead);
  }

  const cite = document.createElement("div");
  cite.className = "a-cite";
  cite.innerHTML = `<b></b>`;
  cite.querySelector("b").textContent = a.citation;
  d.append(cite);

  const why = document.createElement("div");
  why.className = "a-why";
  why.textContent = a.why;
  d.append(why);

  const act = document.createElement("div");
  act.className = "a-act";
  act.innerHTML = `<span class="k">action</span><span></span>`;
  act.querySelector("span:last-child").textContent = a.action;
  d.append(act);

  const bar = document.createElement("div");
  bar.className = "a-btns";
  const ack = document.createElement("button");
  ack.textContent = "Acknowledge";
  const ovr = document.createElement("button");
  ovr.textContent = "Override…";
  bar.append(ack, ovr);
  d.append(bar);

  if (a.severity === "critical") unacked[a.zone] = (unacked[a.zone] || 0) + 1;

  const decide = async (decision, reason) => {
    const res = await fetch("/api/ack", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rule_id: a.rule_id, zone: a.zone, t_min: a.t_min,
                             decision, reason: reason || "" }),
    });
    if (!res.ok) return;
    const { entry } = await res.json();
    bar.remove();
    const done = document.createElement("div");
    done.className = "a-decided";
    const at = entry.at.slice(11, 19);
    done.innerHTML = decision === "acknowledged"
      ? `Acknowledged <span class="mono">${at}</span>`
      : `Overridden <span class="mono">${at}</span> — `;
    if (decision === "overridden") done.append(reason);
    d.append(done);
    if (a.severity === "critical" && --unacked[a.zone] <= 0)
      setZone(a.zone, "warning");      // attended: escalation cleared by a human
    refreshDecisionCount();
  };

  ack.onclick = () => decide("acknowledged");
  ovr.onclick = () => {
    const reason = prompt("Override reason (required):");
    if (reason && reason.trim()) decide("overridden", reason.trim());
  };

  feed.prepend(d);
  raiseZone(a.zone, a.severity === "critical" ? "critical" : a.severity);
}

/* ---------------------------------------------------------- compile ---- */
$("compileBtn").onclick = async () => {
  const out = $("compileOut");
  const btn = $("compileBtn");
  btn.disabled = true;
  out.textContent = "Compiling…";
  try {
    const res = await fetch("/api/compile", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: $("clause").value }),
    });
    const data = await res.json();
    if (data.error) { out.innerHTML = `<div class="err"></div>`;
                      out.firstChild.textContent = data.error; return; }
    out.innerHTML = "";
    for (const r of data.compiled) {
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = `<span class="rid"></span><span class="rcite"></span><span class="rconf"></span>`;
      row.querySelector(".rid").textContent = r.id;
      row.querySelector(".rcite").textContent = r.clause_ref;
      row.querySelector(".rconf").textContent = r.confidence.toFixed(2);
      out.append(row);
    }
    if (data.flagged.length) {
      const held = document.createElement("div");
      held.className = "held";
      held.textContent = `${data.flagged.length} low-confidence rule(s) held for review`;
      out.append(held);
    }
    refreshRuleStats();
  } catch (e) {
    out.innerHTML = `<div class="err">compile failed</div>`;
  } finally {
    btn.disabled = false;
  }
};

$("btnBase").onclick = () => startReplay("baseline");
$("btnComp").onclick = () => startReplay("compiler");
initMap();
