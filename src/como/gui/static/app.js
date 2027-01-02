const state = {
  backends: [],
  jobs: [],
  skills: [],
  tools: [],
  agents: [],
  catalogView: "skills",
  slashIndex: 0,
  providers: [],
  backend: "self_hosted",
  provider: "gemini",
  jobId: null,
  source: null,
  logView: "dialog",
  phoenix: { url: null, running: false, detail: "" },
};

const els = {
  backends: document.getElementById("backends"),
  jobs: document.getElementById("jobs"),
  taskSummary: document.getElementById("task-summary"),
  catalog: document.getElementById("catalog"),
  railResizer: document.getElementById("rail-resizer"),
  task: document.getElementById("task"),
  slashMenu: document.getElementById("slash-menu"),
  model: document.getElementById("model"),
  run: document.getElementById("run"),
  hint: document.getElementById("hint"),
  dialog: document.getElementById("dialog"),
  log: document.getElementById("log"),
  meta: document.getElementById("job-meta"),
  status: document.getElementById("job-status"),
  jobId: document.getElementById("job-id"),
  phoenix: document.getElementById("phoenix-link"),
  refresh: document.getElementById("refresh"),
  composer: document.getElementById("composer"),
  tracingFrame: document.getElementById("tracing-frame"),
  tracingHint: document.getElementById("tracing-hint"),
  paneDialog: document.getElementById("pane-dialog"),
  paneTracing: document.getElementById("pane-tracing"),
};

function selectedBackend() {
  return state.backends.find((backend) => backend.id === state.backend) || null;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

const BACKEND_HINTS = {
  self_hosted: "Runs on this machine with the host shell.",
  docker: "Runs inside the local Docker sandbox on a clone of this project.",
  cloud_run: "Starts the Cloud Run job on its configured repository.",
};

function setHint() {
  const backend = selectedBackend();
  els.hint.textContent = backend ? BACKEND_HINTS[backend.id] : "";
  els.run.disabled = !backend || !backend.available;
}

function renderBackends() {
  els.backends.innerHTML = "";
  for (const backend of state.backends) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "backend" + (backend.id === state.backend ? " active" : "");
    button.innerHTML = `
      <div class="name">
        <span>${escapeHtml(backend.label)}</span>
        <span class="dot ${backend.available ? "ok" : "bad"}"></span>
      </div>
      <div class="detail">${escapeHtml(backend.detail)}</div>
    `;
    button.addEventListener("click", () => {
      state.backend = backend.id;
      renderBackends();
      setHint();
    });
    els.backends.appendChild(button);
  }
  setHint();
}

function renderModelSelect() {
  const providers = state.providers.length
    ? state.providers
    : [{ id: "gemini", label: "Gemini", model: "gemini-3.8-flash", available: true, detail: "Gemini" }];
  els.model.innerHTML = "";
  for (const provider of providers) {
    const option = document.createElement("option");
    option.value = provider.model;
    option.textContent = `${provider.label} · ${provider.model}`;
    option.disabled = !provider.available;
    option.selected = provider.selected || provider.id === state.provider;
    els.model.appendChild(option);
  }
  const selected = providers.find((provider) => provider.model === els.model.value) || providers[0];
  state.provider = selected ? selected.id : "gemini";
}

function catalogRow(item, badge) {
  const card = document.createElement("article");
  card.className = "skill";
  card.innerHTML = `
    <div class="name">
      <span>${escapeHtml(item.name)}</span>
      ${badge ? `<span class="pill">${escapeHtml(badge)}</span>` : ""}
    </div>
    <div class="detail" title="${escapeHtml(item.description)}">${escapeHtml(item.description)}</div>
  `;
  return card;
}

function catalogGroup(title, items, badgeFor = () => "") {
  if (!items.length) {
    return;
  }
  const heading = document.createElement("h3");
  heading.textContent = `${title} · ${items.length}`;
  els.catalog.append(heading, ...items.map((item) => catalogRow(item, badgeFor(item))));
}

function renderCatalog() {
  els.catalog.innerHTML = "";
  if (state.catalogView === "tools") {
    catalogGroup("Tools", state.tools);
  } else if (state.catalogView === "personas") {
    catalogGroup("Personas", state.agents, (agent) => (agent.subagent ? "subagent" : ""));
  } else {
    // Demo skills are named ``demo-*``; they get their own tab.
    const demo = state.catalogView === "demo";
    const skills = state.skills.filter((skill) => skill.name.startsWith("demo-") === demo);
    catalogGroup(demo ? "Demo" : "Skills", skills);
  }
  if (!els.catalog.children.length) {
    els.catalog.innerHTML = `<p class="hint">Nothing loaded.</p>`;
  }
}

function setCatalogView(view) {
  state.catalogView = view;
  for (const tab of document.querySelectorAll("[data-catalog]")) {
    tab.classList.toggle("active", tab.dataset.catalog === view);
  }
  renderCatalog();
  els.catalog.scrollTop = 0;
}

// Skills matching a lone "/word" in the task box, demos first.
function slashMatches() {
  const typed = els.task.value.match(/^\/(\S*)$/);
  if (!typed) {
    return [];
  }
  const query = typed[1].toLowerCase();
  const isDemo = (skill) => skill.name.startsWith("demo-");
  return state.skills
    .filter((skill) => skill.name.toLowerCase().includes(query))
    .sort((a, b) => isDemo(b) - isDemo(a));
}

function renderSlashMenu() {
  const matches = slashMatches();
  state.slashIndex = Math.min(Math.max(state.slashIndex, 0), Math.max(matches.length - 1, 0));
  els.slashMenu.hidden = !matches.length;
  els.slashMenu.innerHTML = "";
  matches.forEach((skill, index) => {
    const item = document.createElement("li");
    item.setAttribute("role", "option");
    item.setAttribute("aria-selected", String(index === state.slashIndex));
    item.innerHTML = `<strong>/${escapeHtml(skill.name)}</strong><span>${escapeHtml(skill.description)}</span>`;
    // pointerdown, not click: keep focus in the task box.
    item.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      chooseSkill(skill);
    });
    els.slashMenu.appendChild(item);
  });
  els.slashMenu.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}

function chooseSkill(skill) {
  els.task.value = `/${skill.name} `;
  els.slashMenu.hidden = true;
  els.task.focus();
}

function onSlashKey(event) {
  if (els.slashMenu.hidden) {
    return;
  }
  const matches = slashMatches();
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    const step = event.key === "ArrowDown" ? 1 : -1;
    state.slashIndex = (state.slashIndex + step + matches.length) % matches.length;
    renderSlashMenu();
  } else if (event.key === "Enter" || event.key === "Tab") {
    chooseSkill(matches[state.slashIndex]);
  } else if (event.key === "Escape") {
    els.slashMenu.hidden = true;
  } else {
    return;
  }
  event.preventDefault();
}

function restoreRailWidth() {
  const saved = window.localStorage.getItem("como.railWidth");
  if (saved) {
    document.documentElement.style.setProperty("--rail-width", saved);
  }
}

function bindRailResizer() {
  const min = 200;
  const max = 480;
  let startX = 0;
  let startWidth = 280;

  function setWidth(width) {
    const next = Math.min(max, Math.max(min, width));
    document.documentElement.style.setProperty("--rail-width", `${next}px`);
  }

  els.railResizer.addEventListener("pointerdown", (event) => {
    startX = event.clientX;
    startWidth = document.querySelector(".rail").getBoundingClientRect().width;
    els.railResizer.classList.add("dragging");
    els.railResizer.setPointerCapture(event.pointerId);
  });
  els.railResizer.addEventListener("pointermove", (event) => {
    if (!els.railResizer.classList.contains("dragging")) {
      return;
    }
    setWidth(startWidth + event.clientX - startX);
  });
  function stopDrag() {
    if (!els.railResizer.classList.contains("dragging")) {
      return;
    }
    els.railResizer.classList.remove("dragging");
    const width = getComputedStyle(document.documentElement).getPropertyValue("--rail-width").trim();
    window.localStorage.setItem("como.railWidth", width || "280px");
  }
  els.railResizer.addEventListener("pointerup", stopDrag);
  els.railResizer.addEventListener("pointercancel", stopDrag);
  els.railResizer.addEventListener("keydown", (event) => {
    const current = document.querySelector(".rail").getBoundingClientRect().width;
    if (event.key === "ArrowLeft") {
      setWidth(current - 16);
    } else if (event.key === "ArrowRight") {
      setWidth(current + 16);
    } else {
      return;
    }
    event.preventDefault();
    const width = getComputedStyle(document.documentElement).getPropertyValue("--rail-width").trim();
    window.localStorage.setItem("como.railWidth", width || "280px");
  });
}

function renderTaskSummary() {
  const total = state.jobs.length;
  if (!total) {
    els.taskSummary.textContent = "No tasks given yet.";
    return;
  }
  const counts = {};
  for (const job of state.jobs) {
    counts[job.status] = (counts[job.status] || 0) + 1;
  }
  const byStatus = Object.entries(counts)
    .map(([status, count]) => `${count} ${status}`)
    .join(", ");
  const latest = state.jobs[0].task.replace(/\s+/g, " ");
  els.taskSummary.textContent = `${total} ${total === 1 ? "task" : "tasks"} given (${byStatus}). Latest: ${latest}`;
  els.taskSummary.title = latest;
}

function renderJobs() {
  els.jobs.innerHTML = "";
  if (!state.jobs.length) {
    const empty = document.createElement("li");
    empty.className = "detail";
    empty.textContent = "No jobs yet.";
    els.jobs.appendChild(empty);
    return;
  }
  for (const job of state.jobs) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "job" + (job.id === state.jobId ? " active" : "");
    button.innerHTML = `
      <div class="name">
        <span>${escapeHtml(job.backend.replace("_", " "))}</span>
        <span>${escapeHtml(job.status)}</span>
      </div>
      <div class="detail">${escapeHtml(job.task)}</div>
    `;
    button.addEventListener("click", () => watchJob(job.id));
    item.appendChild(button);
    els.jobs.appendChild(item);
  }
}

function renderDialog(job) {
  if (!job) {
    els.dialog.innerHTML = `<p class="hint">Pick a backend, write a task, and run. The conversation lands here.</p>`;
    return;
  }
  const answer = job.answer || (job.status === "running" ? "Working…" : job.error || "");
  els.dialog.innerHTML = `
    <article class="bubble user">
      <div class="who">You</div>
      <div class="body">${escapeHtml(job.task)}</div>
    </article>
    <article class="bubble como">
      <div class="who">como</div>
      <div class="body">${escapeHtml(answer)}</div>
    </article>
  `;
}

function renderTracing() {
  const url = state.phoenix.url;
  if (state.phoenix.running && url) {
    els.tracingHint.textContent = "Live Phoenix traces for this console.";
    els.tracingFrame.hidden = false;
    if (els.tracingFrame.src !== url && els.tracingFrame.src !== url + "/") {
      els.tracingFrame.src = url;
    }
    els.phoenix.hidden = false;
    els.phoenix.href = url;
    return;
  }
  els.tracingFrame.hidden = true;
  els.tracingFrame.removeAttribute("src");
  els.tracingHint.textContent = state.phoenix.detail || "Phoenix tracing is off.";
}

function showJob(job, log) {
  state.jobId = job.id;
  renderDialog(job);
  els.log.textContent = log || "";
  els.log.scrollTop = els.log.scrollHeight;
  els.jobId.hidden = !job.id;
  els.jobId.textContent = job.id || "";
  const extra = [job.execution, job.handback].filter(Boolean).join(" · ");
  els.meta.hidden = !extra;
  els.meta.textContent = extra;
  els.status.textContent = job.status;
  els.status.className = "pill " + job.status;
  renderJobs();
}

function setLogView(view) {
  state.logView = view;
  els.paneDialog.hidden = view !== "dialog";
  els.paneTracing.hidden = view !== "tracing";
  document.getElementById("log-dialog").classList.toggle("active", view === "dialog");
  document.getElementById("log-tracing").classList.toggle("active", view === "tracing");
  if (view === "tracing") {
    renderTracing();
  }
}

async function loadStatus() {
  const response = await fetch("/api/status");
  const payload = await response.json();
  state.backends = payload.backends;
  state.providers = payload.providers || [];
  state.phoenix = payload.phoenix || { url: payload.phoenix_url, running: Boolean(payload.phoenix_url), detail: "" };
  const current = selectedBackend() || state.backends.find((backend) => backend.available) || state.backends[0];
  if (current) {
    state.backend = current.id;
  }
  renderBackends();
  renderModelSelect();
  renderTracing();
}

async function loadJobs() {
  const response = await fetch("/api/jobs");
  state.jobs = await response.json();
  renderJobs();
  renderTaskSummary();
}

async function fetchList(url) {
  const response = await fetch(url);
  return response.ok ? response.json() : [];
}

async function loadCatalog() {
  [state.skills, state.agents, state.tools] = await Promise.all([
    fetchList("/api/skills"),
    fetchList("/api/agents"),
    fetchList("/api/tools"),
  ]);
  renderCatalog();
}

function closeStream() {
  if (state.source) {
    state.source.close();
    state.source = null;
  }
}

async function watchJob(jobId) {
  closeStream();
  state.jobId = jobId;
  const [jobResponse, logResponse] = await Promise.all([
    fetch(`/api/jobs/${jobId}`),
    fetch(`/api/jobs/${jobId}/log`),
  ]);
  const job = await jobResponse.json();
  const logPayload = await logResponse.json();
  showJob(job, logPayload.log);
  if (job.status === "completed" || job.status === "failed") {
    await loadJobs();
    return;
  }
  const source = new EventSource(`/api/jobs/${jobId}/events`);
  state.source = source;
  source.addEventListener("job", (event) => {
    const next = JSON.parse(event.data);
    showJob(next, els.log.textContent);
  });
  source.addEventListener("log", (event) => {
    els.log.textContent = event.data;
    els.log.scrollTop = els.log.scrollHeight;
  });
  source.addEventListener("done", async () => {
    closeStream();
    await loadJobs();
    const latest = await fetch(`/api/jobs/${jobId}`);
    const finished = await latest.json();
    const log = await fetch(`/api/jobs/${jobId}/log`);
    const logPayload = await log.json();
    showJob(finished, logPayload.log);
    els.run.disabled = !(selectedBackend() && selectedBackend().available);
    await loadStatus();
  });
}

els.composer.addEventListener("submit", async (event) => {
  event.preventDefault();
  const backend = selectedBackend();
  if (!backend || !backend.available) {
    els.hint.textContent = backend ? backend.detail : "Pick an available backend.";
    return;
  }
  els.run.disabled = true;
  const body = {
    backend: state.backend,
    task: els.task.value,
    model: els.model.value || null,
    provider: "gemini",
  };
  const response = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok) {
    els.hint.textContent = payload.detail || "Could not start the job.";
    els.run.disabled = false;
    return;
  }
  els.task.value = "";
  setLogView("dialog");
  await loadJobs();
  await watchJob(payload.id);
});

els.refresh.addEventListener("click", async () => {
  await Promise.all([loadStatus(), loadJobs(), loadCatalog()]);
});

els.task.addEventListener("input", () => {
  state.slashIndex = 0;
  renderSlashMenu();
});
els.task.addEventListener("keydown", onSlashKey);
els.task.addEventListener("blur", () => {
  els.slashMenu.hidden = true;
});

for (const tab of document.querySelectorAll("[data-catalog]")) {
  tab.addEventListener("click", () => setCatalogView(tab.dataset.catalog));
}
document.getElementById("log-dialog").addEventListener("click", () => setLogView("dialog"));
document.getElementById("log-tracing").addEventListener("click", () => setLogView("tracing"));

restoreRailWidth();
bindRailResizer();
await Promise.all([loadStatus(), loadJobs(), loadCatalog()]);
