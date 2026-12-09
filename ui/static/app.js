"use strict";

const $ = (id) => document.getElementById(id);
const state = { settings: null, workbook: null, fileName: "", selected: new Set(), plans: [], chat: [], llm: null };
const SETTING_FIELDS = ["baseUrl", "spaceId", "supersetFolderId", "sourceFolderId", "targetFolderId", "subFolder", "owner"];

/* ---------- helpers ---------- */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, "");
    else if (value !== false && value != null) el.setAttribute(key, value);
  }
  for (const kid of kids.flat()) el.append(kid instanceof Node ? kid : document.createTextNode(kid ?? ""));
  return el;
}

const SERVER_DOWN = "Cannot reach the ATM2 Helper server. Make sure Start-ATM2-Helper.bat is still running (its window must stay open), then reload this page.";

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (err) {
    throw new Error(SERVER_DOWN);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "ATM2-UI" },
    body: JSON.stringify(body),
  };
  return request(path, options);
}

function say(el, text, kind = "") {
  el.textContent = text;
  el.className = "msg" + (kind ? " " + kind : "");
}

async function pollJob(jobId, progressEl) {
  progressEl.classList.remove("hidden");
  try {
    for (;;) {
      const job = await api(`/api/job/${jobId}`);
      const { done, total, message } = job.progress;
      progressEl.classList.toggle("indeterminate", !total);
      progressEl.querySelector(".bar").style.width = total ? `${Math.round((done / total) * 100)}%` : "";
      progressEl.querySelector(".ptext").textContent = message || "";
      if (job.status === "done") return job.result;
      if (job.status === "error") throw new Error(job.error);
      await new Promise((resolve) => setTimeout(resolve, 1200));
    }
  } finally {
    progressEl.classList.add("hidden");
  }
}

/* ---------- 1. settings ---------- */
function setConn(ok, text) {
  const chip = $("conn");
  chip.className = "chip " + (ok === null ? "chip-unknown" : ok ? "chip-ok" : "chip-bad");
  chip.textContent = "Connection: " + text;
}

async function loadSettings() {
  const s = await api("/api/settings");
  state.settings = s;
  for (const f of SETTING_FIELDS) $(f).value = s[f] ?? "";
  let hint = s.tokenSet ? `(token from ${s.tokenSource}${s.tokenUser ? ", user " + s.tokenUser : ""})` : "(no token found)";
  if (s.tokenExp) {
    const expires = new Date(s.tokenExp * 1000);
    hint += expires < new Date() ? " - EXPIRED " : " - expires ";
    hint += expires.toLocaleDateString();
  }
  $("tokenHint").textContent = hint;
}

function settingsDirty() {
  return SETTING_FIELDS.some((f) => $(f).value.trim() !== String(state.settings?.[f] ?? "")) || $("token").value.trim() !== "";
}

async function saveAndTest() {
  const body = Object.fromEntries(SETTING_FIELDS.map((f) => [f, $(f).value]));
  if ($("token").value.trim()) body.token = $("token").value.trim();
  say($("settingsMsg"), "Saving...");
  try {
    await api("/api/settings", body);
    $("token").value = "";
    await loadSettings();
    const result = await api("/api/test-connection", {});
    if (result.ok) {
      say($("settingsMsg"), "Saved. Connected to ATM2.", "ok");
      setConn(true, "OK");
    } else {
      say($("settingsMsg"), `Saved, but ATM2 is not reachable: ${result.status || ""} ${result.message}`, "bad");
      setConn(false, result.status ? `error ${result.status}` : "unreachable");
    }
  } catch (err) {
    say($("settingsMsg"), err.message, "bad");
  }
}

/* ---------- 2. upload ---------- */
async function uploadFile(file) {
  if (!file) return;
  state.workbook = null;
  $("workbook").classList.add("hidden");
  say($("uploadMsg"), `Uploading ${file.name}...`);
  try {
    const data = await request(`/api/upload?name=${encodeURIComponent(file.name)}`, {
      method: "POST", headers: { "X-Requested-With": "ATM2-UI" }, body: file,
    });
    say($("uploadMsg"), "Reading workbook...");
    const workbook = await pollJob(data.jobId, $("uploadProgress"));
    state.workbook = workbook;
    state.fileName = data.fileName;
    state.selected = new Set();
    state.plans = [];
    $("s4").classList.add("hidden");
    renderWorkbook();
    say($("uploadMsg"), `Read ${workbook.rows.length} test cases from sheet "${workbook.sheet}" (via ${workbook.method}).`, "ok");
    detectProject(data.fileName);
  } catch (err) {
    say($("uploadMsg"), err.message, "bad");
  }
}

function renderWorkbook() {
  const { headers, rows } = state.workbook;
  $("workbook").classList.remove("hidden");
  const select = $("categoryCol");
  select.replaceChildren(...headers.map((name) => h("option", { value: name }, name)));
  const guess = headers.find((x) => /ip domain category/i.test(x)) || headers.find((x) => /category/i.test(x));
  if (guess) select.value = guess;

  const table = $("rowsTable");
  const head = h("tr", {}, h("th", {}, ""), ...headers.map((name) => h("th", {}, name)));
  const body = rows.map((row, index) => {
    const box = h("input", { type: "checkbox", "aria-label": `Select ${row["Test Case"]}` });
    box.checked = state.selected.has(index);
    const tr = h("tr", { "data-i": index }, h("td", {}, box),
      ...headers.map((name) => h("td", { title: row[name] || "" }, row[name] || "")));
    box.addEventListener("change", () => { toggleRow(index, box.checked); });
    return tr;
  });
  table.replaceChildren(h("thead", {}, head), h("tbody", {}, ...body));
  updateSelection();
}

function toggleRow(index, on) {
  if (on) state.selected.add(index); else state.selected.delete(index);
  updateSelection();
}

function updateSelection() {
  document.querySelectorAll("#rowsTable tbody tr").forEach((tr) => {
    const on = state.selected.has(Number(tr.dataset.i));
    tr.classList.toggle("sel", on);
    tr.querySelector("input").checked = on;
  });
  $("selCount").textContent = `${state.selected.size} selected`;
  $("propose").disabled = state.selected.size === 0;
}

function applyFilter() {
  const term = $("search").value.trim().toLowerCase();
  document.querySelectorAll("#rowsTable tbody tr").forEach((tr) => {
    tr.style.display = !term || tr.textContent.toLowerCase().includes(term) ? "" : "none";
  });
}

function selectByNames() {
  const norm = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();
  const lines = $("names").value.split("\n").map(norm).filter(Boolean);
  const missing = [];
  for (const line of lines) {
    let hit = false;
    state.workbook.rows.forEach((row, index) => {
      if (row["Test Case ID"] === line || norm(row["Test Case"] || "") === line) { state.selected.add(index); hit = true; }
    });
    if (!hit) missing.push(line);
  }
  updateSelection();
  say($("namesMsg"), missing.length ? `Not found: ${missing.join("; ")}` : "All matched.", missing.length ? "warn" : "ok");
}

/* ---------- 3. configuration search ---------- */
function silentProgress() {
  return h("div", { class: "progress hidden" }, h("div", { class: "bar" }), h("span", { class: "ptext" }));
}

async function loadTree(refresh = false) {
  const info = $("treeInfo");
  try {
    let tree = await api("/api/tree");
    if (!tree.available || refresh) {
      say(info, "Reading the ATM2 folder structure (about 20 seconds)...", "working");
      const { jobId } = await api("/api/tree/refresh", {});
      await pollJob(jobId, silentProgress());
      tree = await api("/api/tree");
    }
    state.tree = tree;
    say(info, `ATM2 structure: ${tree.projects.reduce((n, p) => n + p.plans, 0).toLocaleString()} plans in ${tree.projects.length} projects.`, "ok");
    renderScope();
    if (typeof refreshRag === "function") refreshRag(false);
  } catch (err) {
    say(info, `Could not read the ATM2 structure: ${err.message}`, "bad");
  }
}

function renderScope() {
  const tree = state.tree;
  if (!tree?.projects.length) return;
  const current = Number($("sourceFolderId").value);
  const projectSel = $("projectSel");
  const currentFolder = tree.folders.find((f) => f.id === current);
  const wanted = state.pendingProject || currentFolder?.project || tree.scopeProject || tree.projects[0].name;
  projectSel.replaceChildren(...tree.projects.map((p) => h("option", { value: p.name }, `${p.name} (${p.plans.toLocaleString()} plans)`)));
  projectSel.value = tree.projects.some((p) => p.name === wanted) ? wanted : tree.projects[0].name;
  renderFolders(current);
}

function renderFolders(current) {
  const tree = state.tree;
  const name = $("projectSel").value;
  const project = tree.projects.find((p) => p.name === name);
  const options = [h("option", { value: project.id }, `Whole project (${project.plans.toLocaleString()} plans)`)];
  const term = $("folderFilter").value.trim().toLowerCase();
  tree.folders.filter((f) => f.project === name && f.path !== name && (!term || f.path.toLowerCase().includes(term) || f.id === current)).forEach((f) => {
    options.push(h("option", { value: f.id }, `${f.path.slice(name.length + 1)} (${f.plans.toLocaleString()} plans)`));
  });
  $("folderSel").replaceChildren(...options);
  const inProject = options.some((o) => Number(o.value) === current);
  $("folderSel").value = inProject ? current : project.id;
  showScopeInfo();
}

async function setScope(folderId) {
  $("sourceFolderId").value = folderId;
  try {
    await api("/api/settings", Object.fromEntries(SETTING_FIELDS.map((f) => [f, $(f).value])));
    await loadSettings();
  } catch (err) {
    say($("proposeMsg"), err.message, "bad");
  }
  showScopeInfo();
}

async function showScopeInfo() {
  const id = Number($("folderSel").value);
  if (!id) return;
  try {
    const s = await api("/api/scope", { folderId: id });
    const minutes = Math.ceil(s.estimateSeconds / 60);
    const text = `${s.plans.toLocaleString()} plans in this folder, ${s.uncached.toLocaleString()} not read yet` +
      (s.uncached ? (minutes <= 1 ? " (scanning takes less than a minute)" : ` (scanning takes about ${minutes} min)`) : " (ready, no scan needed)");
    $("scopeInfo").textContent = text;
    $("scopeInfo").className = "hint" + (minutes > 15 ? " warnline" : "");
  } catch (err) {
    $("scopeInfo").textContent = "";
  }
}

async function detectProject(text) {
  try {
    const { projects } = await api("/api/tree/detect", { text });
    if (projects.length && state.tree && projects[0] !== $("projectSel").value) {
      state.pendingProject = projects[0];
      renderScope();
      say($("proposeMsg"), `Project ${projects[0]} was recognised from the sheet name. Pick the release folder to learn from.`, "ok");
    }
  } catch (err) {
    /* optional hint */
  }
}

async function refreshCache() {
  const info = await api("/api/cache");
  $("cacheInfo").textContent = info.plans
    ? `${info.plans} plans read so far (last update ${new Date(info.newest * 1000).toLocaleString()}). Finished plans are not read again.`
    : "No plans read yet. Run the scan first.";
}

async function scan() {
  if (settingsDirty()) { say($("proposeMsg"), "Save the settings first.", "warn"); return; }
  try {
    const s = await api("/api/scope", { folderId: Number($("sourceFolderId").value) });
    if (s.estimateSeconds > 900 && !window.confirm(`This folder has ${s.plans.toLocaleString()} plans and ${s.uncached.toLocaleString()} still have to be read from ATM2, ` +
        `about ${Math.ceil(s.estimateSeconds / 60)} minutes. Continue? (Choosing a narrower release folder is much faster.)`)) return;
  } catch (err) {
    /* scanning will report real problems */
  }
  $("scan").disabled = true;
  try {
    const { jobId } = await api("/api/scan", {});
    const result = await pollJob(jobId, $("scanProgress"));
    say($("proposeMsg"), `Scan finished: ${result.plans} plans, ${result.fetched} read, ${result.errors} errors.`, result.errors ? "warn" : "ok");
  } catch (err) {
    say($("proposeMsg"), err.message, "bad");
  } finally {
    $("scan").disabled = false;
    refreshCache();
    showScopeInfo();
    if (typeof refreshRag === "function") refreshRag();
  }
}

async function propose() {
  const rows = [...state.selected].sort((a, b) => a - b).map((i) => state.workbook.rows[i]);
  say($("proposeMsg"), "Searching...");
  try {
    const { plans, family } = await api("/api/propose", {
      rows,
      categoryColumn: $("categoryCol").value,
      strategy: document.querySelector("input[name=strategy]:checked").value,
      pathFilter: $("pathFilter").value.trim(),
      excelFilter: $("excelFilter").checked,
      family: $("family").value,
      allCombinations: $("allCombos").checked,
      sourceFile: state.fileName,
    });
    state.plans = plans;
    state.family = family || null;
    missingOff.clear();
    missingMsg = { text: "", kind: "" };
    const missing = plans.flatMap((p) => p.testCases).filter((t) => !t.configs.length).length;
    const generated = new Set(plans.flatMap((p) => p.testCases).flatMap((t) => t.configs).filter((c) => c.generated).map((c) => JSON.stringify(c.cfg))).size;
    renderPlans();
    $("s4").classList.remove("hidden");
    $("s4").scrollIntoView({ behavior: "smooth" });
    say($("proposeMsg"), (family ? `Only ${family} platforms were used. ` : $("family").value === "none" ? "Any platform was allowed. " :
      "Platform family not detected, so configurations from any platform may appear: choose Turin or Sorano in step 3 and search again. ") +
      (missing ? `${missing} test case(s) have no configuration. Run the scan if you have not.` : "Configurations found.") +
      (generated ? ` ${generated} configuration(s) are new and will be created in ATM2 when you create the plans (see the grey line under each).` : ""),
      (missing || (!family && $("family").value !== "none")) ? "warn" : "ok");
    if ($("autoAssist").checked && state.llm?.configured) autoSuggest();
  } catch (err) {
    say($("proposeMsg"), err.message, "bad");
  }
}

/* ---------- 4. review / create ---------- */
function cfgLabel(cfg) {
  return cfg && typeof cfg === "object" ? Object.entries(cfg).map(([k, v]) => `${k}: ${v}`).join("  |  ") : String(cfg);
}

function planCounts(plan) {
  const seen = new Set();
  let tasks = 0;
  for (const tc of plan.testCases) for (const c of tc.configs) if (c.selected) { seen.add(c.id ?? `new:${JSON.stringify(c.cfg)}`); tasks++; }
  return { configs: seen.size, tasks };
}

function renderPlans() {
  const container = $("plans");
  container.replaceChildren(...state.plans.map((plan) => {
    const counts = h("span", { class: "chip" });
    const refresh = () => { const c = planCounts(plan); counts.textContent = `${c.configs} configs, ${c.tasks} tasks`; };
    const name = h("input", { type: "text", value: plan.name, "aria-label": "Plan name" });
    name.addEventListener("input", () => { plan.name = name.value; });
    const tcs = plan.testCases.map((tc) => h("div", { class: "tc" },
      h("div", { class: "tc-title" }, `${tc.name} `, h("span", { class: "hint" }, `(ID ${tc.id})`)),
      tc.rationale ? h("div", { class: "why" }, h("span", { class: "spark", "aria-hidden": "true" }, "\u2726"), tc.rationale) : "",
      ...(tc.inferred || []).map((text) => h("div", { class: "inferred" }, "AI inference (please check): ", text)),
      tc.note ? h("div", { class: "note" }, tc.note) : "",
      ...tc.configs.map((cfg) => {
        const box = h("input", { type: "checkbox" });
        box.checked = cfg.selected;
        box.addEventListener("change", () => { cfg.selected = box.checked; refresh(); });
        const src = cfg.generated
          ? `new configuration (ATM2 reuses an existing one with the same name): ${cfg.changes || ""}${cfg.planId ? ` - copied from plan ${cfg.planId} (${cfg.planName})` : ""}`
          : `config ${cfg.id} from plan ${cfg.planId} (${cfg.planName}) - ${cfg.path}`;
        return h("label", { class: "cfg" }, box, h("span", {}, cfgLabel(cfg.cfg), h("div", { class: "src" }, src)));
      })));
    refresh();
    const empty = plan.testCases.length > 0 && plan.testCases.every((tc) => !tc.configs.length);
    return h("div", { class: "plan" }, h("div", { class: "plan-head" }, name, counts,
      empty ? h("span", { class: "chip", style: "background:#fdeaec;color:#a3142a" }, "no plan will be created: no configurations") : ""), ...tcs);
  }));
  renderMissing();
}

/* Test cases that got no configuration: listed here so nothing is dropped silently; the engineer names a plan to copy from. */
const missingOff = new Set();   // "planIndex:tcIndex" the engineer unticked
let missingMsg = { text: "", kind: "" };

function missingItems() {
  const items = [];
  state.plans.forEach((plan, pi) => plan.testCases.forEach((tc, ti) => { if (!tc.configs.length) items.push({ pi, ti, plan, tc }); }));
  return items;
}

async function fillFromPlan(items, planIdText, msgEl) {
  const planId = Number(planIdText);
  const picked = items.filter((i) => !missingOff.has(`${i.pi}:${i.ti}`));
  if (!Number.isInteger(planId) || planId <= 0) { say(msgEl, "Enter the numeric test plan ID.", "warn"); return; }
  if (!picked.length) { say(msgEl, "Tick at least one test case.", "warn"); return; }
  say(msgEl, `Reading plan ${planId} from ATM2...`);
  try {
    const res = await api("/api/fill-from-plan", { planId, tcIds: [...new Set(picked.map((i) => Number(i.tc.id)))], family: state.family || "none",
      rotationStart: state.plans.flatMap((p) => p.testCases).flatMap((t) => t.configs).filter((c) => c.generated).length });
    let copied = 0;
    const none = [];
    for (const { tc } of picked) {
      const found = res.found[String(tc.id)];
      if (!found) { none.push(`${tc.name} (${tc.id})`); continue; }
      tc.configs = found.map((c) => ({ ...c }));
      const final = ["completed", "closed"].includes(String(res.status).toLowerCase());
      tc.note = `Configurations copied from plan ${res.planId} "${res.planName}" (${res.status || "unknown status"})` +
        (final ? "" : " - that plan is not Completed/Closed, please check them");
      copied++;
    }
    missingMsg = none.length
      ? { text: `Copied ${copied} test case(s) from plan ${res.planId}. Not in that plan${state.family ? ` (or only on non-${state.family} platforms)` : ""}: ${none.join("; ")}.`, kind: "warn" }
      : { text: `Copied ${copied} test case(s) from plan ${res.planId} "${res.planName}".`, kind: "ok" };
    renderPlans();
  } catch (err) {
    say(msgEl, err.message, "bad");
  }
}

function renderMissing() {
  const box = $("missing");
  const items = missingItems();
  if (!items.length) {
    if (missingMsg.text) { box.classList.remove("hidden"); box.replaceChildren(h("div", { class: "msg " + missingMsg.kind }, missingMsg.text)); }
    else box.classList.add("hidden");
    missingMsg = { text: "", kind: "" };
    return;
  }
  const planCount = new Set(items.map((i) => i.pi)).size;
  const byPlan = new Map();
  for (const i of items) byPlan.set(i.pi, [...(byPlan.get(i.pi) || []), i]);
  const groups = [...byPlan.entries()].map(([pi, list]) => {
    const plan = state.plans[pi];
    const whole = list.length === plan.testCases.length;
    return [h("div", { class: "m-plan" }, plan.name, whole ? h("span", { class: "hint" }, " - no plan will be created until a configuration is added") : ""),
      ...list.map((i) => {
        const box1 = h("input", { type: "checkbox" });
        box1.checked = !missingOff.has(`${i.pi}:${i.ti}`);
        box1.addEventListener("change", () => { if (box1.checked) missingOff.delete(`${i.pi}:${i.ti}`); else missingOff.add(`${i.pi}:${i.ti}`); });
        return h("label", { class: "m-tc" }, box1, h("span", {}, `${i.tc.name} `, h("span", { class: "hint" }, `(ID ${i.tc.id}) ${i.tc.note || ""}`)));
      })];
  });
  const idInput = h("input", { type: "number", min: "1", placeholder: "Test plan ID", "aria-label": "Source test plan ID" });
  const msg = h("span", { class: "msg " + missingMsg.kind }, missingMsg.text);
  const button = h("button", {}, "Copy configurations from this plan");
  button.addEventListener("click", () => fillFromPlan(items, idInput.value, msg));
  box.classList.remove("hidden");
  box.replaceChildren(
    h("h3", {}, `Not added: ${items.length} test case(s) in ${planCount} plan(s) have no configuration`),
    h("p", { class: "hint" }, "No finished prior plan in the scanned folder contains these test cases, so they would be left out. " +
      "Give the ID of an ATM2 test plan that contains them and their configurations are copied from it. " +
      "Untick the ones that should stay out."),
    ...groups.flat(),
    h("div", { class: "m-fill" }, idInput, button, msg));
}

function activePlans() {
  return state.plans.filter((p) => p.name.trim() && planCounts(p).tasks > 0);
}

/* The ATM2 assistant (chat dock) lives in chat.js. */

async function preview() {
  try {
    const { plans } = await api("/api/preview", { plans: activePlans(), sourceFile: state.fileName });
    $("previewBox").textContent = JSON.stringify(plans.map((p) => p.payload), null, 2);
    $("previewBox").classList.remove("hidden");
    say($("createMsg"), `Preview only: ${plans.length} plan(s), ${plans.reduce((n, p) => n + p.tasks, 0)} task(s). Nothing was sent.`, "ok");
  } catch (err) {
    say($("createMsg"), err.message, "bad");
  }
}

async function create() {
  if (settingsDirty()) { say($("createMsg"), "Save the settings first so the folder and owner are applied.", "warn"); return; }
  const plans = activePlans();
  if (!plans.length) { say($("createMsg"), "Nothing to create: select at least one configuration.", "warn"); return; }
  const tasks = plans.reduce((n, p) => n + planCounts(p).tasks, 0);
  const s = state.settings;
  const where = `space ${s.spaceId}, folder ${s.targetFolderId}${s.subFolder ? " / " + s.subFolder : ""}`;
  if (!window.confirm(`Create ${plans.length} test plan(s) with ${tasks} task(s) in ATM2 (${where}) owned by ${s.owner}?\n\n` +
      plans.map((p) => "- " + p.name).join("\n"))) return;
  $("create").disabled = true;
  $("results").replaceChildren();
  say($("createMsg"), "Creating...");
  try {
    const { jobId } = await api("/api/create", { plans, confirm: true, sourceFile: state.fileName });
    const results = await pollJob(jobId, $("createProgress"));
    $("results").replaceChildren(...results.map((r) => h("div", { class: "result " + (r.ok ? "ok" : "bad") },
      r.ok ? `Created "${r.name}": test plan ID ${r.planId} (${r.tasks} tasks, space ${r.space}).` : `"${r.name}" was not created: ${r.error}`)));
    const failed = results.filter((r) => !r.ok).length;
    say($("createMsg"), failed ? `${failed} plan(s) failed.` : "All plans created.", failed ? "bad" : "ok");
  } catch (err) {
    say($("createMsg"), err.message, "bad");
  } finally {
    $("create").disabled = false;
  }
}

/* ---------- wiring ---------- */
function init() {
  $("saveSettings").addEventListener("click", saveAndTest);
  $("pick").addEventListener("click", () => $("file").click());
  $("file").addEventListener("change", (e) => { uploadFile(e.target.files[0]); e.target.value = ""; });
  const drop = $("drop");
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); uploadFile(e.dataTransfer.files[0]); });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });
  $("search").addEventListener("input", applyFilter);
  $("selVisible").addEventListener("click", () => {
    document.querySelectorAll("#rowsTable tbody tr").forEach((tr) => { if (tr.style.display !== "none") state.selected.add(Number(tr.dataset.i)); });
    updateSelection();
  });
  $("selNone").addEventListener("click", () => { state.selected.clear(); updateSelection(); });
  $("applyNames").addEventListener("click", selectByNames);
  $("scan").addEventListener("click", scan);
  $("propose").addEventListener("click", propose);
  $("preview").addEventListener("click", preview);
  $("create").addEventListener("click", create);
  $("projectSel").addEventListener("change", () => { state.pendingProject = null; renderFolders(0); setScope($("folderSel").value); });
  $("folderSel").addEventListener("change", () => setScope($("folderSel").value));
  $("folderFilter").addEventListener("input", () => renderFolders(Number($("sourceFolderId").value)));
  $("refreshTree").addEventListener("click", () => loadTree(true));

  loadSettings()
    .then(async () => {
      if (!state.settings.tokenSet) return setConn(false, "no token");
      const result = await api("/api/test-connection", {});
      setConn(result.ok, result.ok ? "OK" : result.status ? `error ${result.status}` : "unreachable");
    })
    .catch((err) => say($("settingsMsg"), err.message, "bad"))
    .then(() => loadTree());
  refreshCache();
}

init();
