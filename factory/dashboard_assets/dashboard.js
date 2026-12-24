"use strict";

const byId = (id) => document.getElementById(id);
const text = (id, value) => { byId(id).textContent = value; };
const node = (tag, value = "", cls = "") => {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = cls;
  return el;
};
const label = (value) => value ? value.toLowerCase().replaceAll("_", " ") : "—";
const cents = (value) => value === null ? "—" : `${value}¢`;
const attention = (event) => ["failed", "budget_stop", "fix_limit", "kill switch",
  "actor allowance exceeded", "permission denied", "permission revoked", "awaiting approval"].includes(event.event);
const stageNames = {INTAKE: "Intake", BRD: "Requirements", PRD: "Product scope", DESIGN: "Design",
  ARCHITECTURE: "Architecture", SPRINT: "Sprint plan", TEST_PLAN: "Test plan",
  DEVELOPMENT: "Implementation", QA_REPORT: "QA", REVIEW: "Review", PR_READY: "PR preparation",
  RELEASE: "Release", RETRO: "Retrospective"};
let snapshot;

function eventLabel(event) {
  if (!event.capability) return label(event.event);
  const parts = [label(event.event), label(event.capability)];
  if (event.reason) parts.push(event.reason);
  if (event.target) parts.push(event.target === "*" ? "All roles" : event.target);
  if (event.occurrences > 1) parts.push("×" + event.occurrences);
  return parts.join(" · ");
}

function drawLog() {
  if (!snapshot || snapshot.error) {
    byId("events").replaceChildren();
    text("result-count", "No run events are available.");
    return;
  }
  const query = byId("search").value.trim().toLowerCase();
  const actor = byId("actor").value;
  const kind = byId("event-type").value;
  const severity = byId("severity").value;
  const rows = snapshot.events.filter(event => (!actor || event.actor === actor)
    && (!kind || event.event === kind)
    && (!severity || (severity === "attention") === attention(event))
    && [event.actor, event.stage, stageNames[event.stage], eventLabel(event)].join(" ").toLowerCase().includes(query));
  const suffix = snapshot.events_omitted ? ` · ${snapshot.events_omitted} outside this view` : "";
  text("result-count", `${rows.length} of ${snapshot.events.length} events${suffix}`);
  byId("events").replaceChildren(...rows.reverse().map(event => {
    const tr = node("tr");
    const actorCell = node("td", event.actor || "—");
    actorCell.append(node("span", stageNames[event.stage] || label(event.stage), "meta"));
    tr.append(node("td", event.timestamp.slice(11, 19)), actorCell,
      node("td", eventLabel(event), attention(event) ? "attention" : ""),
      node("td", cents(event.allowance_cents)));
    return tr;
  }));
}

function draw(view) {
  snapshot = view;
  byId("export").disabled = Boolean(view.error);
  if (view.error) {
    text("live", view.error);
    for (const id of ["status", "checkpoint", "budget", "fixes"]) text(id, "—");
    text("provider", "");
    text("tokens", "");
    byId("stages").replaceChildren();
    drawLog();
    return;
  }
  text("live", "Updates every 3 seconds");
  text("status", label(view.status));
  text("checkpoint", view.gate ? `Approve ${label(view.gate)}` : stageNames[view.next] || "—");
  const qualifier = view.provider === "mock" ? "simulated" : "reserved";
  text("budget", `${cents(view.spent)} / ${cents(view.budget)} ${qualifier}`);
  text("fixes", view.fixes ?? "—");
  text("provider", view.provider === "mock" ? "Offline fixture · 0¢ actual" : view.provider || "Provider unavailable");
  text("tokens", view.estimated_input_tokens == null ? "" :
    view.estimated_input_tokens.toLocaleString() + " estimated input tokens");
  const latest = new Map();
  const tracked = {reserved: "Running", passed: "Done", failed: "Failed", "awaiting approval": "Waiting"};
  for (const event of view.events) {
    if (Object.hasOwn(tracked, event.event)) latest.set(event.stage, tracked[event.event]);
    if (event.event === "approved") {
      const waiting = [...latest].filter(([, status]) => status === "Waiting").at(-1);
      if (waiting) latest.set(waiting[0], "Done");
    }
  }
  byId("stages").replaceChildren(...Object.entries(view.stages).map(([stage, actor]) => {
    const item = node("li");
    let state = latest.get(stage) || "Queued";
    if (stage === view.next && ["paused", "cancelled", "budget_stop", "fix_limit"].includes(view.status)) {
      state = {paused: "Paused", cancelled: "Cancelled", budget_stop: "Blocked", fix_limit: "Failed"}[view.status];
    }
    item.dataset.state = state;
    const dot = node("span", "", "dot");
    dot.setAttribute("aria-hidden", "true");
    const name = node("span", stageNames[stage] || label(stage));
    name.append(node("span", actor, "meta"));
    item.append(dot, name, node("span", state, "stage-state"));
    return item;
  }));
  for (const [id, field, caption] of [["actor", "actor", "All actors"], ["event-type", "event", "All events"]]) {
    const values = [...new Set(view.events.map(e => e[field]).filter(Boolean))].sort();
    const select = byId(id);
    const before = select.value;
    select.replaceChildren(new Option(caption, ""), ...values.map(value => new Option(value, value)));
    if (values.includes(before)) select.value = before;
  }
  drawLog();
}

async function refresh() {
  try {
    const result = await fetch("/snapshot.json", {cache: "no-store", signal: AbortSignal.timeout(2000)});
    const current = await result.json();
    if (JSON.stringify(current) !== JSON.stringify(snapshot)) draw(current);
    else text("live", current.error || "Updates every 3 seconds");
  } catch {
    text("live", "Dashboard disconnected");
  } finally {
    setTimeout(refresh, 3000);
  }
}

for (const id of ["search", "actor", "event-type", "severity"]) byId(id).addEventListener("input", drawLog);
const root = document.documentElement;
root.dataset.theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
byId("theme").addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
});
byId("export").addEventListener("click", () => {
  if (!snapshot || snapshot.error) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot, null, 2)], {type: "application/json"}));
  const anchor = node("a");
  anchor.href = url;
  anchor.download = "shipfactory-audit.json";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
refresh();
