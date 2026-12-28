"use strict";
const get = id => document.getElementById(id);
const el = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};
const nameOf = repo => [repo.id, repo.label].filter(Boolean).join(" ");
let view, selected;
function evidence() {
  const items = [];
  for (const repo of view.repositories) {
    if (get("project").value && get("project").value !== repo.id) continue;
    for (const row of repo.checks) {
      if (get("status").value && get("status").value !== row.status) continue;
      const item = el("details");
      const heading = el("summary", row.title);
      heading.append(el("span", repo.id), el("span",
        row.status === "Review" ? row.severity + " · Review" : row.status, row.status));
      item.append(heading, el("p", row.skill + " v" + row.version + " · Local check · 0 model tokens", "skill"),
        el("p", row.reference + " · " + row.confidence), el("p", row.evidence));
      if (row.status === "Review") item.append(el("p", row.impact), el("p", row.guidance));
      const rank = view.ranking.indexOf(row.code);
      items.push({item, key:repo.id + row.code, rank:rank < 0 ? 99 : rank});
    }
  }
  items.sort((a,b) => a.rank - b.rank);
  const focused = items.find(x => x.key === selected) || items[0];
  if (focused) focused.item.open = true;
  get("evidence").replaceChildren(...items.map(x => x.item));
  if (!items.length) get("evidence").textContent = "No matching results.";
}
function select(key, id, status) {
  selected = key;
  get("project").value = id;
  get("status").value = status;
  get("matrix").querySelectorAll("button").forEach(b => b.classList.toggle("selected", b.id === key));
  evidence();
  if (key) {
    const summary = get("evidence").querySelector("details[open] summary");
    summary.focus({preventScroll:true});
    summary.scrollIntoView({block:"nearest"});
  }
}
for (const id of ["project", "status"]) get(id).onchange = () => select("", get("project").value, get("status").value);
function matrix(repos) {
  if (!repos.length) return;
  const table = el("table"), header = table.createTHead().insertRow();
  header.append(el("th","Control"));
  const project = get("project"), current = project.value;
  project.replaceChildren(new Option("All",""));
  get("packages").replaceChildren();
  for (const repo of repos) {
    header.append(el("th",nameOf(repo)));
    project.add(new Option(nameOf(repo),repo.id));
    for (const pkg of repo.dependencies)
      get("packages").append(el("div", [repo.id,pkg.ecosystem,pkg.manifest,pkg.lock || "No lock observed"].join(" · ")));
  }
  if (!get("packages").childElementCount) get("packages").textContent = "No supported manifests observed.";
  project.value = current;
  const body = table.createTBody();
  repos[0].checks.forEach((check, index) => {
    const tr = body.insertRow();
    tr.append(el("th",check.title));
    for (const repo of repos) {
      const {status,code,title} = repo.checks[index], key = repo.id + code;
      const button = el("button", status, status);
      button.id = key;
      button.classList.toggle("selected", key === selected);
      button.setAttribute("aria-label", [nameOf(repo), title, status].join(", "));
      button.onclick = () => select(key,repo.id,status);
      tr.insertCell().append(button);
    }
  });
  get("matrix").replaceChildren(table);
}
function pairs(id, fields) {
  get(id).replaceChildren(...Object.entries(fields).map(([key,value]) => {
    const line = el("div", key);
    line.append(el("span",value));
    return line;
  }));
}
function render(data) {
  view = data;
  const repos = data.repositories;
  get("phase").textContent = data.phase;
  get("phase").classList.toggle("busy", /^(Checking|Discovering|Reviewing)/.test(data.phase));
  const rows = repos.flatMap(repo => repo.checks);
  const total = status => rows.filter(row => row.status === status).length;
  get("summary").textContent = [repos.length + " of " + data.total + " repositories",
    total("Review") + " to review", total("Observed") + " observed",
    (total("Skipped")+total("Unknown")) + " unverified"].join("   ·   ");
  get("skips").textContent = Object.entries(data.skipped).map(([k,v]) => v + " " + k + " excluded").join(" · ");
  matrix(repos);
  evidence();
  get("activity").replaceChildren(...data.events.slice().reverse().map(event => {
    const li = el("li");
    li.append(el("time",event.at.slice(11,19)),el("b",event.actor),el("div",event.action));
    return li;
  }));
  pairs("permissions",data.permissions);
  pairs("usage",{"Provider":data.provider,"Status":data.advisory,"Reserved":data.reserved+"¢ of "+data.budget+"¢",
    "Tokens in / out":[data.usage.input ?? "—",data.usage.output ?? "—"].join(" / ")});
}
const stream = new EventSource("/events");
stream.onmessage = event => {
  get("connection").textContent = "Local · Live";
  get("connection").className = "";
  render(JSON.parse(event.data));
};
stream.onerror = () => {
  get("connection").textContent = "Disconnected · results may be stale";
  get("connection").className = "off";
};
