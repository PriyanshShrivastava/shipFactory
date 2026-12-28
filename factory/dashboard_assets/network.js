"use strict";

// Paths and labels are bundled constants. No checkpoint data enters SVG markup.
const roleIcons = {
  "Business Analyst": "M3 3v18h18 M8 16v-4 M13 16V5 M18 16V9",
  "Product Manager": "M5 3h10l4 4v14H5Z M14 3v5h5 M9 12h6 M9 16h4",
  Designer: "M4 20l1-5L17 3l4 4L9 19Z M14 6l4 4 M5 15l4 4",
  Architect: "M3 8l9-5 9 5-9 5Z M3 12l9 5 9-5 M3 16l9 5 9-5",
  "Scrum Master": "M3 5h18v14H3Z M9 5v14 M15 5v14",
  Developer: "M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16",
  QA: "M12 2l8 3v7q0 6-8 10-8-4-8-10V5Z M8 12l3 3 5-6",
  Reviewer: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6 M7 10l2 2 4-4",
  "Release Manager": "M12 16V3 M6 9l6-6 6 6 M4 15v6h16v-6",
  Human: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21c0-10 16-10 16 0"
};

function createNetwork(selectActor) {
  const buttons = new Map([["Coordinator", byId("core")]]);
  const drawing = createDrawing(byId("map"));
  let view;
  let selected = "";
  let index = -1;
  let timer;
  let focusStart;
  let focusText;

  for (const [actor, path] of Object.entries(roleIcons)) {
    const button = node("button", "", "agent");
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const shape = document.createElementNS(icon.namespaceURI, "path");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    shape.setAttribute("d", path);
    icon.append(shape);
    button.append(icon, node("strong", actor), node("span"));
    byId(buttons.size <= 5 ? "planning" : "delivery").append(button);
    buttons.set(actor, button);
  }

  function elapsed() {
    if (!focusStart) return;
    const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(focusStart)) / 1000));
    text("detail", focusText + " · " + seconds + "s");
  }
  setInterval(elapsed, 1000);

  function paint(deliveries = []) {
    const replay = index >= 0;
    const history = view?.executions || [];
    const attempts = replay ? history.slice(0, index + 1) : history;
    const current = attempts.at(-1);
    const running = replay || (view?.status === "running" && current?.outcome === "running"
      && current.stage === view.next && current.actor === view.stages[view.next]);
    const waiting = !replay && view?.status === "waiting";
    const states = new Map();
    const roles = new Map();
    const names = {passed: "Done", failed: "Failed", "stage error": "Failed", cancelled: "Cancelled",
      running: "Running", complete: "Done", waiting: "Waiting", paused: "Paused"};
    for (const attempt of attempts) {
      const state = attempt.outcome === "running" ? "Blocked" : names[attempt.outcome] || "Blocked";
      states.set(attempt.stage, state);
      roles.set(attempt.actor, state);
    }
    const status = !view ? "Offline" : names[view.status] || "Blocked";
    if (running) {
      roles.set(current.actor, "Running");
      states.set(current.stage, "Running");
    } else if (view?.next && ["Paused", "Blocked", "Cancelled"].includes(status)) {
      const stopped = current?.stage === view.next && ["Failed", "Blocked"].includes(states.get(view.next));
      const state = stopped && status === "Paused" ? states.get(view.next) : status;
      roles.set(view.stages[view.next], state);
      states.set(view.next, state);
    }
    roles.set("Human", !view ? "Offline" : waiting ? "Waiting" : "Idle");
    const active = waiting ? "Human" : running ? current.actor :
      ["Paused", "Blocked", "Cancelled"].includes(status) ? view.stages[view.next] : current?.actor;
    const focus = selected || active || "Coordinator";
    const attempt = attempts.findLast(row => row.actor === focus);
    const overall = replay ? "Running" : status;
    for (const [actor, button] of buttons) {
      const state = actor === "Coordinator" ? overall : roles.get(actor) || (view ? "Queued" : "Offline");
      button.dataset.state = state;
      button.setAttribute("aria-pressed", String(actor === selected));
      button.querySelector("span").textContent = state;
    }
    text("focus-mode", replay ? "Replay · recorded attempt" : selected ? "Selected agent" :
      waiting ? "Approval required" : running ? "Active agent" : "Agent focus");
    text("focus", focus === "Coordinator" ? "Orchestrator" : focus);
    const stage = running && active === focus ? current.stage :
      active === focus && ["Paused", "Blocked", "Cancelled"].includes(status) ? view.next : attempt?.stage;
    const activity = focus === "Coordinator" && selected && attempt ? states.get(attempt.stage) :
      buttons.get(focus)?.dataset.state || "—";
    const reviewHere = view?.actions && ["idea", "prd", "design", "architecture", "sprint"].includes(view.gate);
    focusText = focus === "Human" && waiting && view.gate ?
      (reviewHere ? "Open Stage review to decide" : "Review " + view.gate.toUpperCase() + " in your terminal") :
      [stageNames[stage], activity].filter(Boolean).join(" · ");
    focusStart = running && !replay && focus === active ? current.started : null;
    if (attempt?.ended && attempt.stage === stage && !focusStart) {
      focusText += " · " + Math.max(0, Date.parse(attempt.ended) - Date.parse(attempt.started)) + " ms";
    }
    if (replay) focusText += " · " + label(current.outcome);
    text("detail", focusText);
    elapsed();
    byId("reset").hidden = !selected;
    byId("replay").disabled = !history.length;
    text("replay", replay ? "Stop" : "Replay");
    text("playback", replay ? "Replay " + (index + 1) + " / " + history.length : "");
    // Summary and controls always refer to the current checkpoint, even during replay.
    if (!replay) {
      byId("status").dataset.state = status;
      byId("checkpoint").dataset.state = status;
      const stages = Object.keys(view?.stages || {});
      text("total", view ? [...states.values()].filter(value => value === "Done").length + " / " + stages.length : "");
      byId("segments").replaceChildren(...stages.map(stage => {
        const segment = node("span");
        segment.dataset.state = states.get(stage) || "Queued";
        segment.title = stageNames[stage] + " · " + segment.dataset.state;
        return segment;
      }));
    }
    drawing.update(deliveries);
  }

  function stop() {
    clearTimeout(timer);
    index = -1;
  }
  function select(actor) {
    stop();
    selected = actor;
    paint();
  }
  for (const [actor, button] of buttons) {
    button.onclick = () => selectActor(actor === selected ? "" : actor);
  }
  byId("reset").onclick = () => selectActor("");
  byId("replay").onclick = () => {
    if (index >= 0) return select("");
    selectActor("");
    function next() {
      index++;
      if (index >= view.executions.length) return select("");
      const row = view.executions[index];
      paint(view.events.filter(e => e.event === "handoff" && e.stage === row.stage &&
        e.timestamp >= row.started && (!row.ended || e.timestamp <= row.ended)));
      timer = setTimeout(next, 1400);
    }
    next();
  };
  return {
    select,
    render(next) {
      stop();
      const previous = view?.events.at(-1);
      const boundary = previous ? next?.events.findLastIndex(e => e.timestamp === previous.timestamp &&
        e.event === previous.event && e.stage === previous.stage) : -1;
      const fresh = boundary >= 0 ? next.events.slice(boundary + 1).filter(e => e.event === "handoff") : [];
      view = next;
      if (!view) selected = "";
      paint(fresh);
    }
  };
}

// A moving instrument ring indicates the viewer is animating. Only the active
// path carries a travelling signal. A waiting gate stays amber and stationary.
function createDrawing(map) {
  const canvas = map.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const core = byId("core");
  const preference = matchMedia("(prefers-reduced-motion: reduce)");
  let motion = !preference.matches;
  let frame, last = 0, phase = 0, x, y, height, radius, links, light;
  let transfers = new Map();
  let deliveredAt = 0;
  const circle = Math.PI * 2;
  const colors = ["#36eaff", "#35baff", "#5781ff", "#9274ff"];

  function arc(r, angle, span, width, color) {
    ctx.beginPath();
    ctx.arc(0, 0, r, angle, angle + span);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }

  function orb(t) {
    const r = radius;
    ctx.save();
    ctx.translate(x, y);
    const halo = ctx.createRadialGradient(0, 0, 0, 0, 0, r * 1.55);
    halo.addColorStop(0, light ? "#f5fbff" : "#060e20");
    halo.addColorStop(.34, light ? "#e9f7ff" : "#081730");
    halo.addColorStop(.53, "#216eff44");
    halo.addColorStop(1, "#1c8aff00");
    ctx.fillStyle = halo;
    ctx.fillRect(-2*r, -2*r, 4*r, 4*r);
    arc(r, 0, circle, 1, "#4394ce66");
    arc(r*.86, 0, circle, 1, "#5489ff55");
    for (let n = 0; n < 120; n++) {
      arc(r*.94, n*circle/120, .009, n%5 ? 3 : 8, n%5 ? "#508db677" : "#58b9ed");
    }
    for (let n = 0; n < 3; n++) {
      arc(r, n*circle/3 + t*.27, .52, 2, colors[n]);
      arc(r*.86, n*circle/3 - t*.34, .24, 2, colors[3-n]);
    }
    // Polar waves travel in opposite directions through a field of luminous points.
    ctx.globalCompositeOperation = light ? "source-over" : "lighter";
    for (let band = 0; band < 32; band++) {
      const v = band / 32;
      ctx.fillStyle = colors[Math.floor(v*4)];
      ctx.globalAlpha = .45 + .4 * Math.sin(v * Math.PI);
      for (let i = 0; i < 180; i++) {
        const a = i*circle/180 + v*.58 + t*.18;
        const wave = Math.sin(3*a + v*5 + t)*.065 + Math.sin(5*a - v*4 - t*.7)*.045;
        const d = r * (.54 + .18*v + wave);
        ctx.fillRect(Math.cos(a)*d, Math.sin(a)*d, 1.35, 1.35);
      }
    }
    ctx.restore();
  }

  function draw() {
    ctx.clearRect(0, 0, x*2, height);
    for (const {edge, top, sign, color, state, actor} of links) {
      const end = x + sign * radius * Math.sqrt(1 - top*top);
      const start = y + top * radius;
      const bend = (end + edge.x) / 2;
      ctx.beginPath();
      ctx.moveTo(end, start);
      ctx.bezierCurveTo(bend, start, bend, edge.y, edge.x, edge.y);
      ctx.strokeStyle = color;
      ctx.globalAlpha = state === "Queued" || state === "Idle" ? .31 : .74;
      ctx.lineWidth = state === "Running" ? 2 : 1;
      ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(end, start, 2.6, 0, circle);
      ctx.fill();
      const transfer = motion && phase - deliveredAt < 1.3 && transfers.get(actor);
      if (state === "Running" || transfer) {
        ctx.setLineDash([12, 76]);
        ctx.lineDashOffset = (transfer === "sender" ? 1 : -1) * phase * 88;
        ctx.strokeStyle = transfer ? "#ae92ff" : light ? "#0c6987" : "#fff";
        ctx.beginPath();
        ctx.moveTo(end, start);
        ctx.bezierCurveTo(bend, start, bend, edge.y, edge.x, edge.y);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
    orb(phase);
  }
  function animate(now) {
    if (now - last >= 33) {
      phase += Math.min(now - last, 70) / 1000;
      last = now;
      draw();
    }
    frame = requestAnimationFrame(animate);
  }
  function update() {
    cancelAnimationFrame(frame);
    const bounds = map.getBoundingClientRect();
    const scale = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(bounds.width * scale);
    canvas.height = Math.round(bounds.height * scale);
    ctx.scale(scale, scale);
    light = document.documentElement.dataset.theme === "light";
    height = bounds.height;
    x = bounds.width / 2;
    y = core.offsetTop;
    const mobile = matchMedia("(max-width:700px)").matches;
    radius = mobile ? 98 : Math.min(158, bounds.height * .42, x - byId("planning").offsetWidth - bounds.width*.05);
    links = mobile ? [] : [...map.querySelectorAll(".agent")].map((button, i) => {
      const rect = button.getBoundingClientRect();
      const sign = i < 5 ? -1 : 1;
      const edge = {x:(sign < 0 ? rect.right : rect.left) - bounds.left, y:rect.top + rect.height/2 - bounds.top};
      return {edge, sign, actor:button.querySelector("strong").textContent, top:(i%5 - 2)*.365, color:getComputedStyle(button).getPropertyValue("--tone"),
        state:button.dataset.state};
    });
    const title = motion ? "Pause motion" : "Enable motion";
    byId("motion").title = title;
    byId("motion").setAttribute("aria-label", title);
    text("motion", motion ? "Ⅱ" : "▷");
    draw();
    if (motion && !document.hidden) frame = requestAnimationFrame(animate);
  }
  byId("motion").onclick = () => { motion = !motion; update(); };
  preference.onchange = () => { motion = !preference.matches; update(); };
  new ResizeObserver(update).observe(map);
  new MutationObserver(update).observe(document.documentElement, {attributes:true, attributeFilter:["data-theme"]});
  document.addEventListener("visibilitychange", update);
  return {
    update(deliveries) {
      transfers = new Map();
      deliveredAt = phase;
      for (const event of deliveries) {
        transfers.set(event.sender, "sender");
        transfers.set(event.actor, "recipient");
      }
      update();
    }
  };
}
