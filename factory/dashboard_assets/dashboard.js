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
const attention = (event) => event.outcome === "interrupted" || (event.tool && event.outcome !== "success") || ["failed", "stage error", "rejected", "budget_stop", "fix_limit", "kill switch",
  "actor allowance exceeded", "permission denied", "permission revoked", "awaiting approval"].includes(event.event);
const stageNames = {INTAKE: "Intake", BRD: "Requirements", PRD: "Product scope", DESIGN: "Design",
  ARCHITECTURE: "Architecture", SPRINT: "Sprint plan", TEST_PLAN: "Test plan",
  DEVELOPMENT: "Implementation", QA_REPORT: "QA", REVIEW: "Review", PR_READY: "PR preparation",
  RELEASE: "Release", RETRO: "Retrospective"};
let snapshot;
let visibleRows = [];
const reader = createReader();
const network = createNetwork(actor => {
  if (actor) reader.focus(actor);
  document.querySelector('[data-view="events"]').click();
  byId("actor").value = actor;
  network.select(actor);
  drawLog();
});
let mode = "events";
const documents = {diff: "Staged patch", failure: "Repair request", feedback: "Revision request"};

function showExecutions() {
  const history = reader.history();
  const rows = (history || snapshot).executions;
  visibleRows = rows;
  text("result-count", rows.length + " recorded stage attempts" + (history ? " · historical page" : ""));
  byId("executions").replaceChildren(...[...rows].reverse().map(row => {
    const item = node("article");
    const duration = row.ended ? ((Date.parse(row.ended) - Date.parse(row.started)) / 1000).toFixed(2) + "s" : "—";
    const end = row.ended ? row.ended.slice(11, 19) : "—";
    const inputs = [row.inputs + " handoffs"];
    if (row.windows != null) inputs.push(row.windows + " source windows");
    if (row.tokens != null) inputs.push(row.tokens + " estimated input tokens");
    if (snapshot.timeout) inputs.push(snapshot.timeout + "s provider timeout");
    item.append(node("strong", row.actor + " · " + stageNames[row.stage] + " · " + label(row.outcome)),
      node("span", row.started.slice(0, 10) + " " + row.started.slice(11, 19) + " – " + end +
        " UTC · " + duration + " · " + label(row.trigger) + " · " + cents(row.allowance), "meta"),
      node("span", inputs.join(" · "), "meta"));
    return item;
  }));
}


const checkpoints = {
  idea: "Choose the product direction in BRD.md.",
  prd: "Check scope and acceptance criteria in PRD.md.",
  design: "Review the main journey and error states in DESIGN.md.",
  architecture: "Review ARCHITECTURE.md for data boundaries and technical choices.",
  sprint: "Approve the sprint plan and remaining budget before development.",
  test: "Inspect implementation.patch before running project code on your machine.",
  publish: "Review the patch and QA evidence before pushing the branch and opening a draft PR.",
  merge: "Check QA_REPORT.md and REVIEW.md. This records a decision. Merge separately.",
  deploy: "Review RELEASE.md. This records a decision. Deploy separately."
};

async function requestAction(payload) {
  try {
    const response = await fetch("/action", {
      method: "POST", headers: {"Content-Type": "application/json", "X-ShipFactory": "dashboard"},
      body: JSON.stringify(reader.authorize(payload)), signal: AbortSignal.timeout(4000)
    });
    text("request-status", response.ok ? "Confirm in the dashboard terminal within 45 seconds." :
      "Request declined. Check the latest checkpoint.");
  } catch {
    text("request-status", "Connection interrupted. Verify the run before retrying.");
  }
}

function drawRequests(view) {
  const controls = byId("request-buttons");
  controls.replaceChildren();
  document.querySelector(".mode").textContent = view.actions ? "Terminal confirmation" : "Read only";
  byId("requests").hidden = !view.actions?.length && !view.action_status;
  text("request-status", view.action_status || "");
  if (!reader.connected() && !view.manual) {
    byId("requests").hidden = true;
    return;
  }
  if (!view.actions?.length) return;
  function dropdown(caption, values) {
    const select = node("select");
    select.setAttribute("aria-label", caption);
    select.append(...values.map(value => new Option(value, value)));
    controls.append(select);
    return select;
  }
  for (const action of view.actions) {
    if (reader.connected() && ["approve", "reject"].includes(action)) continue;
    const captions = {cancel: "Cancel run", approve: "Approve " + label(view.gate),
      reject: "Request revision", revoke: "Revoke permission", retry: "Run one step · " + stageNames[view.next]};
    const button = node("button", captions[action]);
    button.dataset.action = action;
    const payload = {action, version: view.version};
    if (action === "hold" || action === "restore") continue;
    if (action === "revoke") {
      const role = dropdown("Role to restrict", [...new Set(Object.values(view.stages))]);
      const capability = dropdown("Capability to revoke", view.capabilities);
      for (const operation of ["hold", "restore"]) {
        const toggle = node("button", operation === "hold" ? "Hold permission" : "Restore held permission");
        toggle.onclick = () => requestAction({action:operation, version:view.version, actor:role.value, capability:capability.value});
        controls.append(toggle);
      }
      button.onclick = () => requestAction({...payload, actor: role.value, capability: capability.value});
    } else {
      button.onclick = () => requestAction(payload);
    }
    controls.append(button);
  }
}

function showControls(view) {
  const id = view.run_id;
  const actions = [];
  if (/^[a-f0-9]{12}$/.test(id) && ["running", "paused", "waiting"].includes(view.status)) {
    if (view.guided && view.status !== "running") {
      actions.push("resume " + id + " --interactive");
    } else if (view.status === "waiting" && Object.hasOwn(checkpoints, view.gate)) {
      actions.push("approve " + id + " " + view.gate);
      if (view.brainstorm && ["idea", "prd", "design", "architecture", "sprint"].includes(view.gate)) {
        actions.push("revise " + id + " " + view.gate + " < edited.md",
          "reject " + id + " " + view.gate + " < feedback.md");
      }
    } else if (view.status === "paused") {
      actions.push("resume " + id);
    }
    actions.push("cancel " + id);
  }
  byId("controls").hidden = !actions.length;
  const instruction = view.status === "waiting" ? checkpoints[view.gate] : "";
  text("instruction", (instruction || "") + " Run one command in the original working directory.");
  byId("commands").replaceChildren(...actions.map(action => node("code", "./shipfactory " + action)));
}

function eventLabel(event) {
  if (event.skill) {
    const estimate = event.outcome === "sent" ? " · ~" + event.tokens + " input tokens" : "";
    return event.skill + " v" + event.version + " · " + event.outcome + " · " + event.reason + estimate;
  }
  if (event.tool) return event.tool + " · " + event.outcome + " · " + event.duration_ms + " ms";
  if (event.event === "handoff") {
    const title = documents[event.document] || stageNames[event.document];
    return event.sender + " → " + event.actor + " · " + title + " (" + event.document + ") · " +
      event.characters + " chars delivered";
  }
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
    byId("executions").replaceChildren();
    text("result-count", "No run events are available.");
    return;
  }
  if (mode === "runs") return showExecutions();
  const query = byId("search").value.trim().toLowerCase();
  const actor = byId("actor").value;
  const kind = byId("event-type").value;
  const severity = byId("severity").value;
  const history = reader.history();
  const sourceRows = history ? history.events : snapshot.events;
  const rows = sourceRows.filter(event =>
    (mode !== "skills" || event.skill)
    && (mode !== "tools" || event.tool)
    && (mode !== "handoffs" || event.event === "handoff")
    && (mode !== "permissions" || event.event.startsWith("permission "))
    && (!actor || event.actor === actor || event.sender === actor)
    && (!kind || event.event === kind)
    && (!severity || (severity === "attention") === attention(event))
    && [event.actor, event.stage, stageNames[event.stage], eventLabel(event)].join(" ").toLowerCase().includes(query));
  visibleRows = rows;
  const suffix = history ? " · historical page · " + history.before + " earlier" : snapshot.events_omitted ? ` · ${snapshot.events_omitted} outside this view` : "";
  if (mode === "skills") {
    const sent = rows.filter(row => row.outcome === "sent");
    const overhead = sent.filter(row => row.reason !== "role").reduce((n, row) => n + row.tokens, 0);
    text("result-count", `${sent.length} sent · ~${overhead} extra input tokens${suffix}`);
  } else {
    text("result-count", `${rows.length} of ${sourceRows.length} events${suffix}`);
  }
  byId("events").replaceChildren(...[...rows].reverse().map(event => {
    const tr = node("tr");
    const actorCell = node("td", event.actor || "—");
    const success = event.outcome === "success" || event.outcome === "sent" || ["passed", "approved", "permission allowed"].includes(event.event);
    tr.append(node("td", new Date(event.timestamp).toISOString().slice(11, 23)), actorCell,
      node("td", stageNames[event.stage] || label(event.stage)),
      node("td", eventLabel(event), attention(event) ? "attention" : success ? "success" : ""),
      node("td", cents(event.allowance_cents)));
    return tr;
  }));
}

function draw(view) {
  snapshot = view;
  showControls(view);
  drawRequests(view);
  reader.render(view);
  byId("export").disabled = byId("ndjson").disabled = Boolean(view.error);
  byId("live").classList.toggle("offline", Boolean(view.error));
  text("run-id", view.run_id ? " / " + view.run_id : "");
  byId("policy").hidden = mode !== "permissions" || !view.permissions?.length;
  byId("roles").replaceChildren(...(view.permissions || []).map(role => {
    const item = node("p");
    const cap = role.cap == null ? "run budget" : cents(role.cap) + " role cap";
    item.append(node("strong", role.actor + " · " + cap),
      node("span", "Allowed · " + (role.grants.join(", ") || "none"), "meta"),
      node("span", "Denied · " + (role.denied.join(", ") || "none"), "meta"));
    if (role.conditional.length) item.append(node("span", "Check path · " + role.conditional.join(", "), "meta"));
    if (role.held?.length) item.append(node("span", "On hold · " + role.held.join(", "), "meta"));
    if (role.scopes?.length) {
      const rules = node("details");
      rules.append(node("summary","Policy scopes and expiration"));
      for (const row of role.scopes) rules.append(node("span",
        [row.layer, row.effect, row.capability, ...row.fields, row.expires].filter(Boolean).join(" · "), "meta"));
      if (role.omitted) rules.append(node("span",role.omitted + " more rules in the policy file"));
      item.append(rules);
    }
    return item;
  }));
  if (view.error) {
    text("live", "Offline");
    byId("live").title = view.error;
    for (const id of ["status", "checkpoint", "budget", "fixes"]) text(id, "—");
    text("provider", "");
    text("tokens", "");
    byId("actor").value = "";
    network.render(null);
    text("detail", view.error);
    drawLog();
    return;
  }

  text("status", label(view.status));
  text("checkpoint", view.gate ? `Approve ${label(view.gate)}` : stageNames[view.next] || "—");
  const qualifier = view.provider === "mock" ? "simulated" : "reserved";
  text("budget", `${cents(view.spent)} / ${cents(view.budget)} ${qualifier}`);
  text("fixes", view.fixes ?? "—");
  text("provider", view.provider === "mock" ? "Offline fixture · 0¢ actual" : view.provider || "Provider unavailable");
  text("tokens", view.estimated_input_tokens == null ? "—" :
    view.estimated_input_tokens.toLocaleString());
  network.render(view);
  for (const [id, field, caption] of [["actor", "actor", "All actors"], ["event-type", "event", "All events"]]) {
    const values = [...new Set(field === "actor" ? [...Object.values(view.stages), "Human"] :
      view.events.map(e => e.event))].sort();
    const select = byId(id);
    const before = select.value;
    select.replaceChildren(new Option(caption, ""), ...values.map(value => new Option(value, value)));
    if (values.includes(before)) select.value = before;
  }
  drawLog();
}

let source;
let refreshTimer;
let heartbeatTimer;
let generation = 0;

function display(current, streaming) {
  if (JSON.stringify(current) !== JSON.stringify(snapshot)) draw(current);
  if (!current.error) {
    text("live", streaming ? "Local · Live" : "Local · 3s");
    byId("live").title = streaming ? "Server-Sent Events over loopback" : "Checking the local checkpoint every 3 seconds";
  }
}

function disconnect() {
  generation++;
  source?.close();
  source = null;
  clearTimeout(refreshTimer);
  clearTimeout(heartbeatTimer);
}

async function poll(remaining) {
  const version = generation;
  try {
    const result = await fetch("/snapshot.json", {cache: "no-store", signal: AbortSignal.timeout(2000)});
    if (!result.ok) throw new Error();
    const current = await result.json();
    if (version === generation) display(current, false);
  } catch {
    if (version === generation) display({error: "Disconnected"}, false);
  }
  if (version === generation) {
    refreshTimer = setTimeout(() => remaining === 1 ? connect() : poll(remaining - 1), 3000);
  }
}

function connect() {
  disconnect();
  if (!window.EventSource) return poll(Infinity);
  const stream = new EventSource("/events");
  source = stream;
  function fallback() {
    if (source !== stream) return;
    disconnect();
    display({error: "Disconnected"}, false);
    poll(5);
  }
  function heartbeat() {
    if (source !== stream) return;
    clearTimeout(heartbeatTimer);
    heartbeatTimer = setTimeout(fallback, 25000);
  }
  stream.onmessage = event => {
    if (source !== stream) return;
    heartbeat();
    try {
      display(JSON.parse(event.data), true);
    } catch {
      fallback();
    }
  };
  stream.addEventListener("heartbeat", heartbeat);
  stream.onerror = fallback;
  heartbeat();
}

for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => {
    mode = button.dataset.view;
    network.select("");
    for (const other of document.querySelectorAll("[data-view]")) other.setAttribute("aria-pressed", String(other === button));
    for (const id of ["search", "actor", "event-type", "severity"]) byId(id).value = "";
    document.querySelector(".filters").hidden = mode === "runs";
    byId("log").hidden = mode === "runs";
    byId("policy").hidden = mode !== "permissions" || !snapshot?.permissions?.length;
    byId("executions").hidden = mode !== "runs";
    drawLog();
  });
}
for (const id of ["search", "actor", "event-type", "severity"]) byId(id).addEventListener("input", drawLog);
const root = document.documentElement;
root.dataset.theme = "dark";
byId("theme").addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
});
byId("actor").addEventListener("change", event => network.select(event.target.value));
function download(filtered) {
  if (!snapshot || snapshot.error) return;
  const payload = filtered ? visibleRows.map(row => JSON.stringify(row) + "\n") : [JSON.stringify(snapshot, null, 2)];
  const type = filtered ? "application/x-ndjson" : "application/json";
  const url = URL.createObjectURL(new Blob(payload, {type}));
  const anchor = node("a");
  anchor.href = url;
  anchor.download = filtered ? "shipfactory-filtered.ndjson" : "shipfactory-audit.json";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
byId("export").onclick = () => download(false);
byId("ndjson").onclick = () => download(true);
window.addEventListener("pagehide", disconnect);
window.addEventListener("pageshow", connect);
