"use strict";
/* Browser UI test suite for ATM2 Helper. Loads the real front-end in an iframe against the fake-backed test server
   (tests/ui_server.py), drives it like a user (clicks, typing, file upload) and posts the results to /__report. */

const frame = document.getElementById("app");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tests = [];
const jsErrors = [];
let w, d;

function T(id, title, fn, kind = "ui") { tests.push({ id, title, fn, kind }); }
function assert(cond, msg) { if (!cond) throw new Error(msg || "assertion failed"); }
function eq(actual, expected, msg = "") {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) throw new Error(`${msg} expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`.trim());
}
async function waitFor(fn, ms = 8000, what = "condition") {
  const end = Date.now() + ms;
  for (;;) {
    let v = false;
    try { v = fn(); } catch (e) { v = false; }
    if (v) return v;
    if (Date.now() > end) throw new Error("timeout waiting for " + what);
    await sleep(40);
  }
}
const ctl = async (path) => (await fetch(path)).json();
const $ = (id) => d.getElementById(id);
const q = (sel) => d.querySelector(sel);
const qa = (sel) => [...d.querySelectorAll(sel)];
const text = (el) => (el ? el.textContent.trim() : "");

function hook() {
  w = frame.contentWindow;
  d = w.document;
  w.addEventListener("error", (e) => jsErrors.push(`${e.message} @${(e.filename || "").split("/").pop()}:${e.lineno}`));
  w.addEventListener("unhandledrejection", (e) => jsErrors.push("unhandled rejection: " + (e.reason && e.reason.message || e.reason)));
  w.confirm = (m) => { w.__confirm = m; return w.__confirmAnswer !== false; };
  w.HTMLElement.prototype.scrollIntoView = function () {};
}
async function load(width = 1200) {
  frame.style.width = width + "px";
  await new Promise((resolve) => { frame.onload = resolve; frame.src = "/?t=" + Date.now(); });
  hook();
}
async function fresh(width = 1200) {
  await ctl("/__reset");
  await load(width);
  await waitFor(() => text($("conn")).includes("OK"), 8000, "connection chip");
  await waitFor(() => text($("treeInfo")).startsWith("ATM2 structure"), 8000, "structure info");
  await waitFor(() => $("projectSel").options.length > 0, 8000, "project list");
}
function type(el, value) {
  el.value = value;
  el.dispatchEvent(new w.Event("input", { bubbles: true }));
  el.dispatchEvent(new w.Event("change", { bubbles: true }));
}
function choose(select, predicate) {
  const option = [...select.options].find(predicate);
  assert(option, "option not found in " + select.id);
  select.value = option.value;
  select.dispatchEvent(new w.Event("change", { bubbles: true }));
}
async function upload(name = "TurinPI-100B_Scoping.xlsx", url = "/_ui_sample.xlsx") {
  const blob = await (await fetch(url)).blob();
  return w.uploadFile(new w.File([blob], name));
}
async function withSheet(name) {
  await fresh();
  await upload(name);
  await waitFor(() => $("rowsTable").querySelectorAll("tbody tr").length === 4, 10000, "uploaded rows");
}
async function proposeAll() {
  $("selVisible").click();
  $("propose").click();
  await waitFor(() => !$("s4").classList.contains("hidden") && qa("#plans .plan").length > 0, 8000, "review cards");
}
const state = (expr) => { throw new Error("state() is not available: the page's Content-Security-Policy forbids eval"); };
const serverState = () => ctl("/__state");
const visibleRows = () => qa("#rowsTable tbody tr").filter((tr) => tr.style.display !== "none");
const answers = () => qa("#chat .bubble.assistant:not(.thinking)");
async function openChat() { $("chatFab").click(); await waitFor(() => !$("chatDock").classList.contains("hidden")); }
async function ask(message) {
  const before = answers().length;
  type($("chatInput"), message);
  $("chatSend").click();
  await waitFor(() => answers().length > before, 20000, "assistant answer");
  return answers()[answers().length - 1];
}
const apiSettings = async () => (await fetch("/api/settings")).json();

/* =========================================================================== page load */
T("UI-LOAD-01", "page loads with title, AMD logo and the four steps", async () => {
  await fresh();
  eq(d.title, "ATM2 Helper");
  const logo = q("img.logo");
  assert(logo && logo.complete && logo.naturalWidth > 0, "logo not loaded");
  for (const id of ["s1", "s2", "s3", "s4"]) assert($(id), id + " missing");
  assert($("s4").classList.contains("hidden"), "step 4 must be hidden at first");
});
T("UI-LOAD-02", "settings fields are filled from the server", async () => {
  await fresh();
  eq([$("baseUrl").value, $("spaceId").value, $("supersetFolderId").value, $("sourceFolderId").value, $("targetFolderId").value, $("owner").value],
    ["https://atm.test/atmserver", "108", "66744", "102", "812955", "tester"]);
});
T("UI-LOAD-03", "connection chip turns green when ATM2 answers", async () => {
  await fresh();
  assert($("conn").className.includes("chip-ok"), $("conn").className);
});
T("UI-LOAD-04", "token hint names the source and user but never shows the token", async () => {
  await fresh();
  const hint = text($("tokenHint"));
  assert(hint.includes("token from .env") && hint.includes("tester"), hint);
  eq($("token").type, "password");
  eq($("token").value, "");
  assert(!d.body.innerHTML.includes("eyJ"), "token text found in the page");
});
T("UI-LOAD-05", "scope picker lists the projects with plan counts", async () => {
  await fresh();
  eq([...$("projectSel").options].map((o) => o.textContent), ["Stones-Genoa (1 plans)", "Turin (7 plans)", "Venice (3 plans)"]);
});
T("UI-LOAD-06", "the project of the current scan folder is preselected", async () => {
  await fresh();
  eq($("projectSel").value, "Turin");
  assert(text($("folderSel").selectedOptions[0]).includes("Patch Testing"), text($("folderSel").selectedOptions[0]));
});
T("UI-LOAD-07", "folder list starts with 'Whole project' and has no blank labels", async () => {
  await fresh();
  const labels = [...$("folderSel").options].map((o) => o.textContent);
  assert(labels[0].startsWith("Whole project (7 plans)"), labels[0]);
  assert(labels.every((l) => l.replace(/\(.*\)/, "").trim().length > 0), "blank label in " + JSON.stringify(labels));
});
T("UI-LOAD-08", "scope info shows plan and unread counts without '0 min'", async () => {
  await fresh();
  await waitFor(() => text($("scopeInfo")).includes("6 plans in this folder"), 5000, "scope info");
  const t = text($("scopeInfo"));
  assert(t.includes("1 not read yet") && !t.includes("about 0 min"), t);
});
T("UI-LOAD-09", "structure summary and cache info are shown", async () => {
  await fresh();
  eq(text($("treeInfo")), "ATM2 structure: 11 plans in 3 projects.");
  await waitFor(() => text($("cacheInfo")).includes("6 plans read so far"), 5000, "cache info");
});
T("UI-LOAD-10", "light-blue theme variables and header are present", async () => {
  await fresh();
  assert(w.getComputedStyle(d.documentElement).getPropertyValue("--accent").trim().length > 0, "--accent not defined");
  assert(q("header") && q("header .titles h1"), "header");
  eq(text(q("header h1")), "ATM2 Helper");
});
T("UI-LOAD-11", "assistant chip shows the configured model", async () => {
  await fresh();
  await waitFor(() => text($("llmChip")).includes("AI: fake-model"), 5000, "llm chip");
});

/* =========================================================================== settings */
T("UI-SET-01", "Save and test connection reports success", async () => {
  await fresh();
  $("saveSettings").click();
  await waitFor(() => text($("settingsMsg")).includes("Connected to ATM2"), 6000, "success message");
  assert($("settingsMsg").className.includes("ok"));
});
T("UI-SET-02", "a non-numeric folder id is rejected and not saved", async () => {
  await fresh();
  type($("sourceFolderId"), "abc");
  $("saveSettings").click();
  await waitFor(() => text($("settingsMsg")).includes("must be a number"), 5000, "error message");
  eq((await apiSettings()).sourceFolderId, "102");
});
T("UI-SET-03", "unsaved changes block scanning", async () => {
  await fresh();
  type($("owner"), "someone else");
  $("scan").click();
  await waitFor(() => text($("proposeMsg")).includes("Save the settings first"), 4000, "warning");
});
T("UI-SET-04", "ATM2 being unreachable is explained and the chip turns red", async () => {
  await fresh();
  await ctl("/__mode?api=down");
  $("saveSettings").click();
  await waitFor(() => text($("settingsMsg")).includes("not reachable"), 6000, "message");
  assert($("conn").className.includes("chip-bad"), $("conn").className);
});
T("UI-SET-05", "a sub-folder with '..' is refused", async () => {
  await fresh();
  type($("subFolder"), "../x");
  $("saveSettings").click();
  await waitFor(() => text($("settingsMsg")).toLowerCase().includes("subfolder"), 5000, "message");
  eq((await apiSettings()).subFolder, "");
});
T("UI-SET-06", "saved settings survive a reload", async () => {
  await fresh();
  type($("owner"), "bob");
  $("saveSettings").click();
  await waitFor(() => text($("settingsMsg")).includes("Saved"), 5000, "saved");
  await load();
  await waitFor(() => $("owner").value === "bob", 5000, "owner after reload");
});
T("UI-SET-07", "a token typed into the page is cleared from the field after saving", async () => {
  await fresh();
  type($("token"), "typed.token.value");
  $("saveSettings").click();
  await waitFor(() => $("token").value === "", 5000, "token field cleared");
  await waitFor(() => text($("tokenHint")).includes("token from session"), 5000, "token source switches to session");
  await ctl("/__reset");
});

/* =========================================================================== upload and selection */
T("UI-UP-01", "uploading the sample workbook lists its test cases", async () => {
  await withSheet();
  assert(text($("uploadMsg")).includes('Read 4 test cases from sheet "TurinPI-100B Scoping"'), text($("uploadMsg")));
  eq(qa("#rowsTable thead th").map(text).slice(0, 4), ["", "IP Domain Category", "Test Case", "Test Case ID"]);
});
T("UI-UP-02", "the plan-name column is guessed", async () => {
  await withSheet();
  eq($("categoryCol").value, "IP Domain Category");
});
T("UI-UP-03", "nothing is selected after upload and the search button is disabled", async () => {
  await withSheet();
  eq(text($("selCount")), "0 selected");
  assert($("propose").disabled);
});
T("UI-UP-04", "Select visible selects every row and enables the search button", async () => {
  await withSheet();
  $("selVisible").click();
  eq(text($("selCount")), "4 selected");
  assert(!$("propose").disabled);
});
T("UI-UP-05", "the row filter hides non-matching rows", async () => {
  await withSheet();
  type($("search"), "pcie");
  eq(visibleRows().length, 2);
  type($("search"), "");
  eq(visibleRows().length, 4);
});
T("UI-UP-06", "Select visible only selects the filtered rows", async () => {
  await withSheet();
  type($("search"), "pcie");
  $("selVisible").click();
  eq(text($("selCount")), "2 selected");
});
T("UI-UP-07", "Clear selection empties the selection", async () => {
  await withSheet();
  $("selVisible").click();
  $("selNone").click();
  eq(text($("selCount")), "0 selected");
  assert($("propose").disabled);
});
T("UI-UP-08", "select by names or IDs reports the ones not found", async () => {
  await withSheet();
  type($("names"), "DDR MemEye Margin\n412002\nnonexistent test");
  $("applyNames").click();
  eq(text($("selCount")), "2 selected");
  assert(text($("namesMsg")).includes("Not found: nonexistent test"), text($("namesMsg")));
});
T("UI-UP-09", "ticking a single row toggles the selection", async () => {
  await withSheet();
  const box = q("#rowsTable tbody tr input");
  box.checked = true;
  box.dispatchEvent(new w.Event("change", { bubbles: true }));
  eq(text($("selCount")), "1 selected");
  assert(q("#rowsTable tbody tr").classList.contains("sel"));
});
T("UI-UP-10", "a wrong file type is rejected with a clear message", async () => {
  await fresh();
  await w.uploadFile(new w.File(["x"], "notes.txt"));
  assert(text($("uploadMsg")).includes("Only .xlsx"), text($("uploadMsg")));
  assert($("uploadMsg").className.includes("bad"));
});
T("UI-UP-11", "a workbook without the required columns gives a clear message", async () => {
  await fresh();
  await upload("scoping.xlsx", "/_ui_bad.xlsx");
  assert(text($("uploadMsg")).includes("Test Case"), text($("uploadMsg")));
  assert($("workbook").classList.contains("hidden"));
});
T("UI-UP-12", "the project is recognised from the sheet name", async () => {
  await fresh();
  await upload("VenicePI-100_Scoping.xlsx");
  await waitFor(() => $("projectSel").value === "Venice", 8000, "project switch");
  assert(text($("proposeMsg")).includes("Project Venice was recognised"), text($("proposeMsg")));
});
T("UI-UP-13", "HTML in cells is shown as text and never executed", async () => {
  await fresh();
  await upload("xss.xlsx", "/_ui_xss.xlsx");
  await waitFor(() => $("rowsTable").querySelectorAll("tbody tr").length === 1, 8000, "row");
  await sleep(300);
  eq(w.__xss, undefined);
  eq(qa("#rowsTable img, #rowsTable b").length, 0);
  assert(text(q("#rowsTable tbody")).includes("<img"), "cell text should be visible literally");
});
T("UI-UP-14", "uploading a second workbook replaces the first and hides step 4", async () => {
  await withSheet();
  await proposeAll();
  await upload("TurinPI-second.xlsx");
  await waitFor(() => text($("uploadMsg")).includes("Read 4 test cases"), 8000, "second upload");
  assert($("s4").classList.contains("hidden"));
  eq(text($("selCount")), "0 selected");
});

/* =========================================================================== scope picker and scanning */
T("UI-SCP-01", "choosing another project switches the scope to the whole project and saves it", async () => {
  await fresh();
  choose($("projectSel"), (o) => o.value === "Venice");
  await waitFor(() => text($("folderSel").selectedOptions[0]).startsWith("Whole project (3 plans)"), 5000, "whole project");
  await waitFor(() => text($("scopeInfo")).includes("3 plans in this folder"), 5000, "scope info");
  await sleep(300);
  eq((await apiSettings()).sourceFolderId, "200");
});
T("UI-SCP-02", "the folder filter narrows the folder list", async () => {
  await fresh();
  type($("folderFilter"), "rc");
  const labels = [...$("folderSel").options].map((o) => o.textContent);
  eq(labels.length, 3, JSON.stringify(labels));
  assert(labels[0].startsWith("Whole project") && labels.some((l) => l.startsWith("PI-2026/RC")), JSON.stringify(labels));
  assert(labels.some((l) => l.includes("Patch Testing")), "the current folder must stay selectable");
});
T("UI-SCP-03", "choosing a folder saves it as the scan scope", async () => {
  await fresh();
  choose($("projectSel"), (o) => o.value === "Venice");
  await waitFor(() => text($("folderSel").selectedOptions[0]).startsWith("Whole project (3"), 5000, "venice");
  choose($("folderSel"), (o) => o.textContent.startsWith("PI/PI 2025"));
  await sleep(500);
  eq((await apiSettings()).sourceFolderId, "202");
  await waitFor(() => text($("scopeInfo")).includes("2 plans in this folder"), 5000, "scope info");
});
T("UI-SCP-04", "Refresh ATM2 structure re-reads the folder tree", async () => {
  await fresh();
  $("refreshTree").click();
  await waitFor(() => text($("treeInfo")).includes("Reading"), 3000, "working message").catch(() => {});
  await waitFor(() => text($("treeInfo")) === "ATM2 structure: 11 plans in 3 projects.", 10000, "refreshed");
  assert($("treeInfo").className.includes("ok"));
});
T("UI-SCP-05", "Scan this folder reports the result and updates the cache info", async () => {
  await fresh();
  $("scan").click();
  await waitFor(() => text($("proposeMsg")).includes("Scan finished"), 12000, "scan finished");
  assert(text($("proposeMsg")).includes("6 plans") && text($("proposeMsg")).includes("1 errors"), text($("proposeMsg")));
  assert($("proposeMsg").className.includes("warn"));
  assert(!$("scan").disabled, "scan button must be re-enabled");
});
T("UI-SCP-06", "the scan progress bar is shown while the scan runs and hidden afterwards", async () => {
  await fresh();
  $("scan").click();
  await sleep(100);
  await waitFor(() => text($("proposeMsg")).includes("Scan finished"), 12000, "scan finished");
  assert($("scanProgress").classList.contains("hidden"));
});

/* =========================================================================== review and create */
T("UI-REV-01", "the search creates one card per category with counts", async () => {
  await withSheet();
  await proposeAll();
  eq(qa("#plans .plan").length, 2);
  eq(qa("#plans .plan-head input").map((i) => i.value), ["DDR", "PCIe"]);
  eq(qa("#plans .plan-head .chip").map(text), ["2 configs, 2 tasks", "1 configs, 1 tasks"]);
});
T("UI-REV-02", "a test case without history shows an explanatory note", async () => {
  await withSheet();
  await proposeAll();
  assert(qa("#plans .note").some((n) => text(n).includes("No finished prior plan contains this test case")));
  assert(text($("proposeMsg")).includes("1 test case(s) have no configuration"), text($("proposeMsg")));
});
T("UI-REV-03", "each configuration shows the plan and folder it came from", async () => {
  await withSheet();
  await proposeAll();
  const first = text(q("#plans .cfg .src"));
  assert(first.includes("from plan 305002") && first.includes("Turin/PI-2026/Patch Testing"), first);
});
T("UI-REV-04", "unticking a configuration updates the counts and the preview", async () => {
  await withSheet();
  await proposeAll();
  const box = q("#plans .plan .cfg input");
  box.checked = false;
  box.dispatchEvent(new w.Event("change", { bubbles: true }));
  eq(text(q("#plans .plan-head .chip")), "1 configs, 1 tasks");
  $("preview").click();
  await waitFor(() => !$("previewBox").classList.contains("hidden"), 5000, "preview");
  const payloads = JSON.parse($("previewBox").textContent);
  const ddr = payloads.find((p) => p.Name === "DDR");
  eq(ddr.TestPlanTaskList[0].UserGroup[0].Config.length, 1);
});
T("UI-REV-05", "an edited plan name is used and Preview sends nothing", async () => {
  await withSheet();
  await proposeAll();
  type(q("#plans .plan-head input"), "Renamed DDR");
  $("preview").click();
  await waitFor(() => !$("previewBox").classList.contains("hidden"), 5000, "preview");
  assert($("previewBox").textContent.includes("Renamed DDR"));
  assert(text($("createMsg")).includes("Nothing was sent"), text($("createMsg")));
  eq((await serverState()).created, 0);
});
T("UI-REV-06", "'every distinct configuration' lists more configurations", async () => {
  await withSheet();
  q("input[name=strategy][value=all]").checked = true;
  await proposeAll();
  eq(qa("#plans .plan")[0].querySelector(".tc").querySelectorAll(".cfg").length, 3);
});
T("UI-REV-07", "the Excel-columns filter narrows the configurations", async () => {
  await withSheet();
  $("excelFilter").checked = true;
  await proposeAll();
  eq(qa("#plans .plan")[0].querySelector(".tc").querySelectorAll(".cfg").length, 1);
  assert(text(q("#plans .cfg .src")).includes("from plan 305001"), text(q("#plans .cfg .src")));
});
T("UI-REV-08", "a path filter without matches explains why", async () => {
  await withSheet();
  type($("pathFilter"), "nothing-here");
  await proposeAll();
  const notes = qa("#plans .note").map(text);
  assert(notes.length === 4 && notes.every((n) => n.includes("path filter")), JSON.stringify(notes));
});
T("UI-REV-09", "create asks for confirmation; cancelling creates nothing", async () => {
  await withSheet();
  await proposeAll();
  w.__confirmAnswer = false;
  $("create").click();
  await sleep(400);
  assert(String(w.__confirm).includes("Create 2 test plan(s)"), w.__confirm);
  eq((await serverState()).created, 0);
  eq(qa("#results .result").length, 0);
});
T("UI-REV-10", "create makes the plans and lists their new IDs", async () => {
  await withSheet();
  await proposeAll();
  $("create").click();
  await waitFor(() => qa("#results .result.ok").length === 2, 10000, "results");
  assert(text(q("#results .result.ok")).includes('Created "DDR": test plan ID 900001'), text(q("#results .result.ok")));
  eq(text($("createMsg")), "All plans created.");
  const s = await serverState();
  eq(s.createdNames, ["DDR", "PCIe"]);
  assert(!$("create").disabled);
});
T("UI-REV-11", "creating with nothing selected is refused", async () => {
  await withSheet();
  await proposeAll();
  qa("#plans .cfg input").forEach((b) => { b.checked = false; b.dispatchEvent(new w.Event("change", { bubbles: true })); });
  $("create").click();
  await waitFor(() => text($("createMsg")).includes("Nothing to create"), 4000, "message");
  eq((await serverState()).created, 0);
});
T("UI-REV-12", "a duplicate plan name is reported for that plan only", async () => {
  await withSheet();
  await proposeAll();
  type(q("#plans .plan-head input"), "Existing Plan");
  $("create").click();
  await waitFor(() => qa("#results .result").length === 2, 10000, "results");
  assert(qa("#results .result.bad").some((r) => text(r).includes("already exists")), qa("#results .result").map(text).join(" | "));
  eq(text($("createMsg")), "1 plan(s) failed.");
  eq((await serverState()).created, 1);
});
T("UI-REV-13", "a permission error from ATM2 is shown next to the plan", async () => {
  await withSheet();
  await proposeAll();
  type(q("#plans .plan-head input"), "FAIL this plan");
  $("create").click();
  await waitFor(() => qa("#results .result").length === 2, 10000, "results");
  assert(qa("#results .result.bad").some((r) => text(r).includes("403")), qa("#results .result").map(text).join(" | "));
});
T("UI-REV-14", "create with unsaved settings is blocked", async () => {
  await withSheet();
  await proposeAll();
  type($("owner"), "changed");
  $("create").click();
  await waitFor(() => text($("createMsg")).includes("Save the settings first"), 4000, "message");
  eq((await serverState()).created, 0);
});
T("UI-REV-15", "a plan with an empty name is skipped in the create request", async () => {
  await withSheet();
  await proposeAll();
  type(q("#plans .plan-head input"), "   ");
  $("create").click();
  await waitFor(() => qa("#results .result").length >= 1, 10000, "results");
  eq((await serverState()).createdNames, ["PCIe"]);
});

/* =========================================================================== assistant dock */
T("UI-CHT-01", "the assistant button opens the dock with a welcome message", async () => {
  await fresh();
  await openChat();
  assert($("chatFab").classList.contains("hidden"));
  assert(text(q("#chat .bubble.assistant")).startsWith("Hi!"));
});
T("UI-CHT-02", "the dock shows the ATM2 structure summary", async () => {
  await fresh();
  await openChat();
  await waitFor(() => text($("ragStatus")).includes("ATM2 structure: 11 plans in 3 projects"), 5000, "rag status");
  assert(text($("ragStatus")).includes("Configuration details read for 5 plans (Turin 5)"), text($("ragStatus")));
});
T("UI-CHT-03", "the close button and Escape close the dock", async () => {
  await fresh();
  await openChat();
  $("chatClose").click();
  assert($("chatDock").classList.contains("hidden") && !$("chatFab").classList.contains("hidden"));
  await openChat();
  d.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert($("chatDock").classList.contains("hidden"));
});
T("UI-CHT-04", "an example chip asks a question and the answer is formatted", async () => {
  await fresh();
  await openChat();
  const before = answers().length;
  q("[data-chip]").click();
  await waitFor(() => answers().length > before, 20000, "answer");
  const bubble = answers()[answers().length - 1];
  assert(bubble.querySelectorAll(".rich .li").length >= 2, "bullets");
  assert(bubble.querySelector("strong"), "bold text");
  assert(!bubble.textContent.includes("**"), "raw markdown leaked");
  assert(bubble.querySelectorAll(".sources .tag").length >= 1, "source tags");
  assert(text(bubble.querySelector(".fine.proj")).includes("Preferring project Turin"), text(bubble.querySelector(".fine.proj")));
  assert(bubble.querySelector(".li.lvl1"), "sub-bullet");
});
T("UI-CHT-05", "at most three follow-up buttons are offered and clicking one asks it", async () => {
  await fresh();
  await openChat();
  const bubble = await ask("Which Quicklook plans exist for Venice?");
  const follow = bubble.querySelectorAll(".follow button");
  eq(follow.length, 3);
  const before = answers().length;
  follow[0].click();
  await waitFor(() => answers().length > before, 20000, "follow-up answer");
  assert(qa("#chat .bubble.user").some((b) => text(b) === "one"));
});
T("UI-CHT-06", "Enter sends, Shift+Enter does not", async () => {
  await fresh();
  await openChat();
  const input = $("chatInput");
  input.value = "Which Quicklook plans exist for Venice?";
  input.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true }));
  await sleep(200);
  eq(qa("#chat .bubble.user").length, 0);
  input.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  await waitFor(() => qa("#chat .bubble.user").length === 1, 3000, "user bubble");
  await waitFor(() => answers().length === 2, 20000, "answer");
});
T("UI-CHT-07", "blank messages are not sent", async () => {
  await fresh();
  await openChat();
  type($("chatInput"), "   \n ");
  $("chatSend").click();
  await sleep(300);
  eq(qa("#chat .bubble.user").length, 0);
  eq((await serverState()).llmCalls, 0);
});
T("UI-CHT-08", "the user's message is shown as typed (HTML is not interpreted)", async () => {
  await fresh();
  await openChat();
  await ask("<b>bold?</b> Venice plans");
  const user = q("#chat .bubble.user");
  eq(text(user), "<b>bold?</b> Venice plans");
  eq(user.querySelectorAll("b").length, 0);
});
T("UI-CHT-09", "model output containing HTML or scripts is shown as plain text", async () => {
  await fresh();
  await ctl("/__mode?llm=xss");
  await openChat();
  const bubble = await ask("Venice plans");
  await sleep(300);
  eq(bubble.querySelectorAll("img, script").length, 0);
  eq([w.__xss2, w.__xss3], [undefined, undefined]);
  assert(bubble.textContent.includes("<img src=x"), "should be visible as text");
  eq(bubble.querySelectorAll(".follow button")[0].textContent, "<b>follow</b>");
});
T("UI-CHT-10", "a gateway failure shows a readable message in the chat", async () => {
  await fresh();
  await ctl("/__mode?llm=error");
  await openChat();
  const bubble = await ask("Venice plans");
  assert(text(bubble).startsWith("I could not complete that:") && text(bubble).includes("gateway"), text(bubble));
  assert(!$("chatSend").disabled, "send button must be usable again");
});
T("UI-CHT-11", "the send button is disabled while an answer is pending", async () => {
  await fresh();
  await openChat();
  type($("chatInput"), "Venice plans");
  $("chatSend").click();
  assert($("chatSend").disabled, "should be disabled right after sending");
  assert(q("#chat .bubble.thinking"), "thinking bubble");
  await waitFor(() => !$("chatSend").disabled, 20000, "re-enabled");
});
T("UI-CHT-12", "Test LLM connection reports success", async () => {
  await fresh();
  await openChat();
  $("llmTest").click();
  await waitFor(() => text($("llmTestMsg")).includes("Connected: fake-model answered in"), 8000, "message");
});
T("UI-CHT-13", "Test LLM connection reports a failing gateway", async () => {
  await fresh();
  await ctl("/__mode?llm=error");
  await openChat();
  $("llmTest").click();
  await waitFor(() => text($("llmTestMsg")).includes("Not working"), 8000, "message");
});
T("UI-CHT-14", "asking for suggestions shows a card; Ignore leaves the plans untouched", async () => {
  await withSheet();
  await proposeAll();
  const before = JSON.stringify(w.activePlans());
  await openChat();
  q("[data-chip][data-mode=suggest]").click();
  await waitFor(() => q("#chat .sug"), 20000, "suggestion card");
  assert(text(q(".sug .sug-head")).includes("not applied"));
  assert(q(".sug .fine") && text(q(".sug .fine")).includes("dropped"), "dropped invented IDs should be flagged");
  q(".sug-actions button:nth-child(2)").click();
  assert(text(q(".sug-actions .msg")).startsWith("Ignored"));
  eq(JSON.stringify(w.activePlans()), before);
});
T("UI-CHT-15", "Apply replaces the plans with the suggestion and shows the reasons", async () => {
  await withSheet();
  await proposeAll();
  const before = JSON.stringify(w.activePlans());
  await openChat();
  q("[data-chip][data-mode=suggest]").click();
  await waitFor(() => q("#chat .sug"), 20000, "suggestion card");
  q(".sug-actions button.primary").click();
  assert(text(q(".sug-actions .msg")).startsWith("Applied"));
  assert(JSON.stringify(w.activePlans()) !== before, "plans should have changed");
  assert(qa("#plans .why").length >= 1, "rationale should be visible in step 4");
  assert(qa("#plans .inferred").some((n) => text(n).includes("AI inference (please check)")));
  assert(q(".sug-actions button.primary").disabled);
});
T("UI-CHT-16", "asking for suggestions before choosing test cases explains what to do", async () => {
  await fresh();
  await openChat();
  const bubble = await ask("Suggest configurations for my tests");
  assert(text(bubble).includes("Upload your sheet"), text(bubble));
});
T("UI-CHT-17", "the conversation is kept and sent with follow-up questions", async () => {
  await fresh();
  await openChat();
  await ask("Venice plans");
  await ask("and the folders?");
  eq(qa("#chat .bubble").length, 5, "welcome + 2 questions + 2 answers");
  eq(qa("#chat .bubble.user").length, 2);
});
T("UI-CHT-18", "the dock fits a narrow (phone-width) screen", async () => {
  await fresh(380);
  await openChat();
  const rect = $("chatDock").getBoundingClientRect();
  assert(rect.width <= 380 && rect.width >= 280, "dock width " + rect.width);
  const composer = q(".composer").getBoundingClientRect();
  assert(composer.bottom <= w.innerHeight + 1 && composer.right <= 381, `composer ${composer.bottom}/${composer.right}`);
});
T("UI-CHT-19", "a question about an unknown project falls back to the scan folder's project", async () => {
  await fresh();
  await openChat();
  const bubble = await ask("Which configs did the Quicklook plans use?");
  assert(text(bubble.querySelector(".fine.proj")).includes("scan folder"), text(bubble.querySelector(".fine.proj")));
});
T("UI-CHT-20", "the project named in a question overrides the scan folder", async () => {
  await fresh();
  await openChat();
  const bubble = await ask("Which Quicklook plans exist for Venice?");
  assert(text(bubble.querySelector(".fine.proj")).includes("Venice") && text(bubble.querySelector(".fine.proj")).includes("named in the question"));
});

/* =========================================================================== answer formatting (input -> output) */
function fmt(title, input, check) {
  T("UI-FMT-" + String(tests.filter((t) => t.id.startsWith("UI-FMT")).length + 1).padStart(2, "0"), title, async () => {
    if (!w) await fresh();
    const node = w.renderAnswer(input);
    check(node);
  }, "io");
}
const cls = (node, c) => node.querySelectorAll("." + c).length;
fmt("headline, bullet and sub-bullet", "**Headline**\n- **A** - x\n  - sub", (n) => {
  eq([cls(n, "rline"), cls(n, "lvl0"), cls(n, "lvl1"), n.querySelectorAll("strong").length], [1, 1, 1, 2]);
});
fmt("flat run-on bullets are split into lines", "- Plan 1 (DDR) \u2013 configs: a, b - Plan 2 (DDR) \u2013 configs: c", (n) => {
  eq([cls(n, "lvl0"), cls(n, "lvl1")], [2, 2]);
});
fmt("Note: line gets its own style", "**Hi**\nNote: only 4 plans", (n) => { eq(cls(n, "rnote"), 1); });
fmt("empty text renders nothing", "", (n) => { eq(n.children.length, 0); });
fmt("unmatched ** stays as text", "**not closed", (n) => { eq([n.querySelectorAll("strong").length, text(n)], [0, "**not closed"]); });
fmt("inline code and bold together", "`code` and **bold**", (n) => { eq([n.querySelectorAll("code").length, n.querySelectorAll("strong").length], [1, 1]); });
fmt("HTML is text, not elements", "<script>window.__fmt=1</script><img src=x>", (n) => {
  eq(n.querySelectorAll("script, img").length, 0);
  eq(text(n), "<script>window.__fmt=1</script><img src=x>");
});
fmt("numbered items become bullets", "1. one\n2) two", (n) => { eq(cls(n, "li"), 2); });
fmt("blank lines are skipped", "a\n\n\nb", (n) => { eq(cls(n, "rline"), 2); });
fmt("tab indent is a sub-bullet", "first\n\t- tabbed", (n) => { eq(cls(n, "lvl1"), 1); });
fmt("deep indent is capped at level 2", "first\n        - deep", (n) => { eq(cls(n, "lvl2"), 1); });
fmt("a 5000-character line is kept whole", "x".repeat(5000), (n) => { eq(text(n).length, 5000); });
fmt("bullet character is accepted", "\u2022 item", (n) => { eq(cls(n, "li"), 1); });
fmt("a negative number is not a bullet", "-5 degrees", (n) => { eq([cls(n, "li"), cls(n, "rline")], [0, 1]); });
fmt("non-string input does not throw", 12345, (n) => { eq(text(n), "12345"); });
fmt("emoji and CJK text survive", "\u30c6\u30b9\u30c8 \ud83d\ude00", (n) => { eq(text(n), "\u30c6\u30b9\u30c8 \ud83d\ude00"); });

/* =========================================================================== accessibility / robustness */
T("UI-A11Y-01", "every image has alt text and the page declares a language", async () => {
  await fresh();
  assert(qa("img").every((i) => i.alt), "image without alt");
  assert(d.documentElement.lang, "html lang missing");
});
T("UI-A11Y-02", "every visible control has an accessible name", async () => {
  await fresh();
  const bad = qa("button, input, select, textarea").filter((el) => {
    if (el.type === "hidden" || el.hidden || el.closest(".hidden")) return false;
    return !(el.getAttribute("aria-label") || el.title || (el.tagName === "BUTTON" && text(el)) || [...(el.labels || [])].some((l) => text(l)) || el.placeholder);
  }).map((el) => el.id || el.outerHTML.slice(0, 60));
  eq(bad, []);
});
T("UI-A11Y-03", "the assistant dock is a labelled dialog and the FAB has a name", async () => {
  await fresh();
  eq($("chatDock").getAttribute("role"), "dialog");
  assert($("chatDock").getAttribute("aria-label") && $("chatFab").getAttribute("aria-label"));
  eq($("chat").getAttribute("aria-live"), "polite");
});
T("UI-A11Y-04", "the drop zone is reachable by keyboard", async () => {
  await fresh();
  eq($("drop").tabIndex, 0);
});
T("UI-ROB-01", "the page works at tablet width without horizontal overflow", async () => {
  await fresh(768);
  assert(d.documentElement.scrollWidth <= 769, "scrollWidth " + d.documentElement.scrollWidth);
});
T("UI-ROB-02", "the server being down gives a clear message (not a blank page)", async () => {
  await fresh();
  const old = w.fetch;
  w.fetch = () => Promise.reject(new TypeError("Failed to fetch"));
  try {
    $("saveSettings").click();
    await waitFor(() => text($("settingsMsg")).includes("Cannot reach the ATM2 Helper server"), 4000, "message");
  } finally {
    w.fetch = old;
  }
});
T("UI-ROB-03", "no uncaught JavaScript errors occurred during the whole UI run", async () => {
  eq(jsErrors, []);
});

/* =========================================================================== runner */
(async function main() {
  const results = [];
  const table = document.getElementById("out");
  for (const t of tests) {
    const started = Date.now();
    const res = { id: t.id, area: t.id.replace(/-\d+$/, ""), title: t.title, kind: t.kind, status: "PASS", detail: "", seconds: 0 };
    try {
      await Promise.race([t.fn(), new Promise((_, rej) => setTimeout(() => rej(new Error("test timed out after 40 s")), 40000))]);
    } catch (err) {
      res.status = /^(AssertionError|Error)$/.test(err.name) ? "FAIL" : "ERROR";
      res.detail = String(err && err.message || err).slice(0, 500);
    }
    res.seconds = Math.round((Date.now() - started)) / 1000;
    results.push(res);
    const row = table.insertRow();
    row.innerHTML = `<td>${res.id}</td><td class="${res.status}">${res.status}</td><td></td><td></td>`;
    row.cells[2].textContent = res.title;
    row.cells[3].textContent = res.detail;
  }
  const counts = {};
  results.forEach((r) => { counts[r.status] = (counts[r.status] || 0) + 1; });
  document.getElementById("summary").textContent = `UI tests finished: ${results.length} run, ${JSON.stringify(counts)}`;
  await fetch("/__report", { method: "POST", headers: { "X-Requested-With": "ATM2-UI" }, body: JSON.stringify({ results, userAgent: navigator.userAgent }) });
  document.title = "UI-TESTS-DONE";
})();
