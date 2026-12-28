"use strict";

function createReader() {
  const gates = {idea:"BRD", prd:"PRD", design:"DESIGN", architecture:"ARCHITECTURE",
    sprint:"SPRINT", test:"DEVELOPMENT", publish:"PR_READY", merge:"PR_READY", deploy:"RELEASE"};
  const titles = {INTAKE:"Initial brief", BRD:"Business requirements", PRD:"Product requirements",
    DESIGN:"Design direction", ARCHITECTURE:"Architecture", SPRINT:"Sprint plan",
    TEST_PLAN:"Test plan", DEVELOPMENT:"Implementation", QA_REPORT:"QA results",
    REVIEW:"Independent review", PR_READY:"Delivery summary", RELEASE:"Release plan", RETRO:"Retrospective"};
  const descriptions = {INTAKE:"Recorded the project brief and prepared the workspace.",
    BRD:"Defined the problem, intended users and project direction.",
    PRD:"Outlined the product scope and acceptance criteria.", DESIGN:"Proposed the interface and user journey.",
    ARCHITECTURE:"Outlined technical choices and data boundaries.",
    SPRINT:"Prepared the work sequence for your approval.", TEST_PLAN:"Planned verification against the requirements.",
    DEVELOPMENT:"Prepared a staged change for inspection.", QA_REPORT:"Evaluated the configured test results.",
    REVIEW:"Checked the change and QA evidence.", PR_READY:"Prepared a delivery summary for human review.",
    RELEASE:"Prepared a release plan.", RETRO:"Recorded lessons from the run."};
  const dialog = byId("decision"), field = byId("revision");
  const message = value => text("pair-status", value);
  const status = value => text("decision-status", value);
  let view, active, selected, session, connected = false, sequence = 0, pairing = false;
  let latest = new Map();
  let saved = [], pinned = null;
  const launch = document.querySelector('meta[name="local-review"]');
  if (launch) {
    session = launch.content;
    launch.remove();
    history.replaceState(null, "", "/");
    connected = true;
  }

  async function request(data) {
    const res = await fetch("/review", {method:"POST", cache:"no-store",
      headers:{"Content-Type":"application/json", "X-ShipFactory":"dashboard"},
      body:JSON.stringify({...data, session}), signal:AbortSignal.timeout(5000)});
    if (!res.ok) throw new Error("Unavailable");
    return res.json();
  }
  function clearPrivate() {
    sequence++;
    for (const id of ["artifact","document-options","document-pages","agent-files"]) byId(id).replaceChildren();
    byId("decision-bar").replaceChildren();
    if (dialog.open) dialog.close();
    field.value = "";
  }
  let historyPage = null;
  function historyButtons() {
    byId("earlier").hidden = !connected || !(historyPage ? historyPage.before : view.version > 1000);
    byId("latest").hidden = !historyPage;
  }
  byId("earlier").onclick = async () => {
    const version = view.version;
    const before = historyPage ? historyPage.before : version - 1000;
    try {
      const page = await request({action:"earlier", version, before});
      if (!connected || version !== view.version) return;
      historyPage = page;
      historyButtons();
      drawLog();
    } catch { status("History changed. Reconnect or try again."); }
  };
  byId("latest").onclick = () => { historyPage = null; historyButtons(); drawLog(); };
  byId("interrupt").onclick = async () => {
    const stage = view.executions.at(-1).stage, version = view.version;
    if (!window.confirm("Pause " + titles[stage] + "? The current allowance remains reserved. External work may finish.")) return;
    try {
      await request({action:"interrupt", stage, version, confirmed:true});
      status("Pause requested. Verify the stage status before retrying.");
    } catch { status("The step changed or pairing expired. Check the current stage."); }
  };
  function lock() {
    clearPrivate();
    connected = pairing = false;
    saved = [];
    historyPage = null;
    byId("interrupt").hidden = true;
    historyButtons();
    session = null;
    status("");
    message("");
  }
  byId("pair").onclick = async () => {
    if (connected) {
      request({action:"lock"}).catch(() => {});
      lock();
      drawRequests(view);
      render(view);
      drawLog();
      return;
    }
    pairing = true;
    byId("pair").disabled = true;
    session = Array.from(crypto.getRandomValues(new Uint8Array(32)), b => b.toString(16).padStart(2,"0")).join("");
    try {
      const {code} = await request({action:"pair"});
      message("Type " + code + " in the dashboard terminal within 45 seconds. Pair only your own tab.");
      for (let i = 0; i < 47 && pairing; i++) {
        await new Promise(resolve => setTimeout(resolve, 1000));
        if (!pairing || view.busy) continue;
        try {
          const result = await request({action:"paired"});
          if (result.paired) {
            connected = true;
            pairing = false;
            message("");
            drawRequests(view);
            render(view);
            return;
          }
        } catch {
          if (i > 2) break;
        }
      }
    } catch { /* Use one generic failure for private operations. */ }
    lock();
    message("Pairing declined or expired. Connect again to retry.");
    byId("pair").disabled = false;
  };

  function displayMarkdown(parent, body) {
    // Never treat agent output as HTML, links, images or interactive controls.
    let list, code;
    for (const line of body.split("\n")) {
      if (line.trim().startsWith("```")) {
        if (code) code = null;
        else { code = node("pre"); parent.append(code); }
        list = null;
        continue;
      }
      if (code) { code.append(document.createTextNode(line + "\n")); continue; }
      if (!line.trim()) { list = null; continue; }
      const heading = line.match(/^#{1,6}\s+(.+)/);
      const bullet = line.match(/^\s*([-*+]|\d+\.)\s+(.+)/);
      const row = node(heading ? "h4" : bullet ? "li" : "p");
      const content = heading ? heading[1] : bullet ? bullet[2] : line;
      for (const piece of content.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
        if (piece.startsWith("**") && piece.endsWith("**") && piece.length > 4)
          row.append(node("strong", piece.slice(2,-2)));
        else if (piece.startsWith("`") && piece.endsWith("`") && piece.length > 2)
          row.append(node("code", piece.slice(1,-1)));
        else row.append(document.createTextNode(piece));
      }
      if (bullet) {
        const type = bullet[1].endsWith(".") ? "ol" : "ul";
        if (!list || list.localName !== type) {
          list = node(type);
          parent.append(list);
        }
        list.append(row);
      } else { list = null; parent.append(row); }
    }
  }

  function decide(action, doc) {
    const revision = action !== "approve";
    const sprint = !revision && view.gate === "sprint" && view.guided;
    const gate = view.gate, version = view.version, stage = selected;
    const names = {approve:"Approve", answer:"Answer", revise:"Revise", reject:"Reject"};
    const copy = {
      approve: sprint ? "This starts test planning and development under your existing allowance. Running tests requires separate permission. Use the terminal for a custom test command." :
        "This advances the checkpoint and can start the next stage under your existing allowance.",
      revise:"Replace this document and keep the previous version. Review it again before approving. No provider call.",
      answer:"Set or replace your direction above the original document. Review it again before approving. No provider call.",
      reject:"Send feedback to the author and regenerate this step using one stage allowance. Earlier approvals stay in place."};
    text("decision-title", names[action] + " · " + titles[stage]);
    const budget = ["approve", "reject"].includes(action) && view.budget != null && view.spent != null ?
      " Remaining allowance " + cents(Math.max(0, view.budget - view.spent)) +
      (view.step_cost != null ? " · " + cents(view.step_cost) + " reserved per stage." : ".") : "";
    text("consequence", copy[action] + budget + (doc.limited ? " Some content is hidden. Check the local original." : ""));
    byId("revision-label").hidden = byId("length").hidden = !revision;
    byId("revision-label").querySelector("span").textContent =
      {answer:"Answers or direction", revise:"Replacement document", reject:"Requested changes"}[action] || "";
    const limit = action === "answer" ? 1100 : 1800;
    field.value = action === "revise" && !doc.limited ? doc.text : "";
    field.oninput = () => text("length", Array.from(field.value).length + " / " + limit + " characters · Omit credentials");
    field.oninput();
    byId("suite-label").hidden = !sprint;
    byId("suite").value = "";
    text("decision-error", "");
    const submit = byId("confirm");
    submit.disabled = false;
    submit.textContent = {approve:"Confirm approval", answer:"Save answer", revise:"Save revision", reject:"Reject and regenerate"}[action];
    submit.onclick = async () => {
      const data = {action, stage, gate, version, confirmed:true};
      if (revision) {
        if (!field.value.trim() || Array.from(field.value).length > limit)
          return text("decision-error", "Enter 1–" + limit + " characters.");
        data.revision = field.value;
      }
      if (sprint) {
        data.suite = byId("suite").value;
        if (!data.suite) return text("decision-error", "Select a test suite.");
      }
      submit.disabled = true;
      try {
        await request(data);
        if (!connected || view.version !== version || !dialog.open) return;
        dialog.close();
        byId("decision-bar").replaceChildren();
        status("Decision submitted. Waiting for the updated checkpoint…");
      } catch {
        submit.disabled = false;
        text("decision-error", "Check the current gate, text limits and credentials. Reconnect if the session changed.");
      }
    };
    dialog.showModal();
    if (revision) field.focus();
  }
  byId("back").onclick = () => dialog.close();
  dialog.onclose = () => { field.value = ""; byId("confirm").onclick = null; };

  function filesFor(stage) {
    const actor = view.stages[stage];
    const group = byId("agent-files");
    group.replaceChildren();
    const related = Object.keys(titles).filter(key =>
      view.stages[key] === actor && (saved.includes(key) || latest.has(key)));
    if (related.length < 2) return;
    for (const key of related) {
      const file = node("button", titles[key]);
      file.setAttribute("aria-pressed", String(stage === key));
      file.onclick = () => { pinned = key; choose(key); };
      group.append(file);
    }
  }

  async function showDocument(stage, edition = 0, page = 0) {
    clearPrivate();
    filesFor(stage);
    text("artifact", "Loading document…");
    const requestId = ++sequence;
    const output = byId("artifact");
    try {
      const {document:doc, pull, previewPort, editions, stages, requiredVariable} =
        await request({action:"read", stage, version:view.version, edition, page});
      if (requestId !== sequence) return;
      saved = stages;
      filesFor(stage);
      const retry = byId("request-buttons").querySelector("[data-action=retry]");
      if (retry) retry.disabled = Boolean(requiredVariable);
      if (requiredVariable) message("This dashboard needs " + requiredVariable +
        " for provider calls. Restart it from the terminal where you exported the key. You can still read saved documents.");
      const options = byId("document-options");
      if (editions.length > 1) {
        const selector = node("select");
        selector.setAttribute("aria-label", "Document version");
        editions.forEach((name, i) => selector.append(new Option(name, i)));
        selector.value = String(edition);
        selector.onchange = () => showDocument(stage, Number(selector.value));
        options.append(node("span", "Version"), selector);
      }
      if (!doc) {
        const failed = latest.get(stage)?.outcome === "stage error";
        return text("artifact", failed ? "This step stopped before saving a document. Earlier work is still available." :
          "No document has been saved for this step yet.");
      }
      output.replaceChildren();
      output.scrollTop = 0;
      if (doc.pages > 1) {
        const prev = node("button", "Previous"), next = node("button", "Next");
        prev.disabled = page === 0;
        next.disabled = page + 1 === doc.pages;
        prev.onclick = () => showDocument(stage, edition, page - 1);
        next.onclick = () => showDocument(stage, edition, page + 1);
        byId("document-pages").append(prev, node("span", "Page " + (page + 1) + " of " + doc.pages), next);
      }
      if (doc.masked) output.append(node("p","Sensitive content hidden. Check the local original.","warning"));
      displayMarkdown(output, doc.text);
      if (Number.isInteger(previewPort) && previewPort > 0 && previewPort <= 65535) {
        const preview = node("a", "Open local preview ↗");
        preview.href = "http://127.0.0.1:" + previewPort + "/";
        preview.rel = "noopener noreferrer";
        preview.target = "_blank";
        output.append(preview, document.createTextNode("  "));
      }
      if (pull) {
        const link = node("a", "Open draft on GitHub ↗");
        link.href = pull;
        link.rel = "noopener noreferrer";
        link.target = "_blank";
        output.append(link);
      }
      if (doc.excerpt) {
        const details = node("details");
        details.append(node("summary","Preview the shorter excerpt sent to downstream roles"),node("pre",doc.excerpt));
        output.append(details);
      }
      if (edition || stage !== gates[view.gate] || view.busy || !view.actions?.includes("approve")) return;
      for (const action of view.brainstorm ? ["approve","revise","answer","reject"] : ["approve"]) {
        const button = node("button", {approve:"Approve", revise:"Revise", answer:"Answer", reject:"Reject"}[action],action);
        button.disabled = Boolean(requiredVariable && ["approve", "reject"].includes(action));
        button.onclick = () => { pinned = null; decide(action, doc); };
        byId("decision-bar").append(button);
      }
    } catch {
      if (requestId !== sequence) return;
      text("artifact", "Document unavailable. Refresh the selection or reconnect this browser.");
    }
  }

  function choose(stage, jump = false) {
    clearPrivate();
    selected = stage;
    const attempt = latest.get(stage) || (saved.includes(stage) && {actor:view.stages[stage], outcome:"saved", inputs:0});
    byId("artifact").scrollTop = 0;
    for (const item of byId("stage-list").children) item.setAttribute("aria-pressed", String(item.dataset.stage === stage));
    if (!attempt) return;
    const list = byId("stage-list");
    const current = list.querySelector('[aria-pressed="true"]');
    if (current && list.scrollWidth > list.clientWidth)
      list.scrollLeft += current.getBoundingClientRect().left - list.getBoundingClientRect().left - 10;
    text("stage-title", titles[stage]);
    text("stage-meta", [attempt.actor, stage === active && view.status === "waiting" ? "Awaiting decision" : label(attempt.outcome),
      attempt.tokens != null ? "~" + attempt.tokens + " input tokens" : "", attempt.inputs + " handoffs"].filter(Boolean).join(" · "));
    text("stage-summary", attempt.outcome === "passed" ? descriptions[stage] : "Latest attempt · " + label(attempt.outcome));
    if (connected) showDocument(stage);
    else text("artifact", view.manual ? "Use the forwarded browser connection to read documents." :
      "Summary only. Run the dashboard command in a desktop terminal to open a private document tab.");
    if (jump) {
      byId("stage-title").focus({preventScroll:true});
      byId("review").scrollIntoView({block:"start"});
    }
  }

  function render(next) {
    const changed = view?.version !== next.version || view?.run_id !== next.run_id;
    view = next;
    if (changed) historyPage = null;
    historyButtons();
    const last = view.executions?.at(-1);
    byId("interrupt").hidden = !(connected && view.actions && view.status === "running" && view.provider !== "mock"
      && last?.outcome === "running" && !["INTAKE","PR_READY"].includes(last.stage));
    byId("review").hidden = byId("jump-review").hidden = !view.executions?.length;
    if (!view.executions?.length) {
      latest.clear();
      clearPrivate();
      return;
    }
    const stale = changed && dialog.open;
    if (!pairing) message("");
    if (connected) {
      document.querySelector(".mode").textContent = view.actions ? "Local controls" : "Read only";
      status(stale ? "Checkpoint changed. Review the latest version." :
        view.busy ? "Updating checkpoint…" : view.action_status || "");
    }
    const pair = byId("pair");
    pair.hidden = !connected && !view.manual;
    pair.disabled = pairing || (!connected && view.busy);
    pair.textContent = connected ? "Lock documents" : "Pair forwarded tab";
    latest = new Map(view.executions.map(item => [item.stage,item]));
    active = gates[view.gate] || view.executions.at(-1).stage;
    if (!latest.has(active)) active = view.executions.at(-1).stage;
    text("stage-count", latest.size + " stages recorded");
    const list = byId("stage-list");
    list.replaceChildren();
    for (const [stage, item] of latest) {
      const button = node("button");
      button.dataset.stage = stage;
      if (stage === active) button.setAttribute("aria-current","step");
      button.append(node("span",titles[stage]),node("small", stage === active && view.status === "waiting" ? "Waiting" : label(item.outcome)));
      button.onclick = () => { pinned = stage; choose(stage); };
      list.append(button);
    }
    choose(pinned && latest.has(pinned) ? pinned : changed || !latest.has(selected) ? active : selected);
  }
  byId("current").onclick = byId("jump-review").onclick = () => { pinned = null; choose(active,true); };
  window.addEventListener("pagehide",lock);
  return {render, authorize:payload => connected && !view.manual ? {...payload, session} : payload, history:() => historyPage, connected:() => connected, focus(actor) {
    if (!view?.executions?.length) return;
    const step = [...latest.values()].reverse().find(item => item.actor === actor);
    pinned = step?.stage || saved.find(key => view.stages[key] === actor);
    if (pinned) choose(pinned, connected);
    else if (!actor || actor === "Human") choose(active, Boolean(actor && connected));
    else if (connected) {
      clearPrivate();
      text("stage-meta", actor);
      text("stage-title", "No documents yet");
      text("stage-summary", "This agent has no recorded output in this run.");
      byId("review").scrollIntoView({block:"start"});
    }
  }};
}
