"use strict";
/* ATM2 assistant: a chat dock that answers from ATM2 history and makes suggestions the user can apply or ignore.
   Relies on globals from app.js: $, h, api, say, pollJob, state, renderPlans, cfgLabel. */

const WELCOME = "Hi! Ask me about your previous ATM2 plans: which configurations a test case used, which platforms or BIOS types a release covered, " +
  "or how one plan differs from another. I answer from the cached ATM2 history and I only suggest - nothing changes until you press Apply.";

/* ---------- status ---------- */
async function loadLlmStatus() {
  try {
    state.llm = await api("/api/llm");
  } catch (err) {
    state.llm = { configured: false };
  }
  const chip = $("llmChip");
  chip.textContent = state.llm.configured ? `AI: ${state.llm.model}` : "AI not configured (.env)";
  chip.className = "chip " + (state.llm.configured ? "chip-ok-soft" : "chip-warn-soft");
  $("chatSend").disabled = !state.llm.configured;
}

async function testLlm() {
  const button = $("llmTest");
  const msg = $("llmTestMsg");
  const started = Date.now();
  button.disabled = true;
  say(msg, "Testing... 0s (the gateway can take a minute)", "working");
  const timer = setInterval(() => say(msg, `Testing... ${Math.round((Date.now() - started) / 1000)}s (the gateway can take a minute)`, "working"), 1000);
  try {
    const r = await api("/api/llm/test", {});
    if (r.ok) {
      say(msg, `Connected: ${r.model} answered in ${r.seconds}s.`, "ok");
      $("llmChip").textContent = `AI: ${r.model} (reachable)`;
      $("llmChip").className = "chip chip-ok-soft";
    } else {
      say(msg, `Not working: ${r.message}`, "bad");
      $("llmChip").className = "chip chip-warn-soft";
    }
  } catch (err) {
    say(msg, `Not working: ${err.message}`, "bad");
  } finally {
    clearInterval(timer);
    button.disabled = false;
  }
}

async function refreshRag(index = true) {
  let info;
  try {
    info = await api("/api/rag");
  } catch (err) {
    return;
  }
  const el = $("ragStatus");
  if (!info.treeReady) {
    el.textContent = "Reading the ATM2 folder structure...";
    return;
  }
  const detail = Object.entries(info.indexedByProject || {}).filter(([name]) => name).map(([name, n]) => `${name} ${n}`).join(", ");
  el.textContent = `ATM2 structure: ${info.plans.toLocaleString()} plans in ${info.projects} projects. ` +
    (info.indexedPlans ? `Configuration details read for ${info.indexedPlans} plans (${detail}).` : "No plan details read yet: scan a folder in step 3.") +
    (info.missingNames ? ` Reading names of ${info.missingNames} test cases...` : "");
  if (index && info.missingNames && !state.indexing) {
    state.indexing = true;
    try {
      const { jobId } = await api("/api/rag/index", {});
      const fake = h("div", { class: "progress hidden" }, h("div", { class: "bar" }), h("span", { class: "ptext" }));
      await pollJob(jobId, fake);
    } catch (err) {
      /* names are optional: retrieval still works with IDs */
    } finally {
      state.indexing = false;
      refreshRag(false);
    }
  }
}

/* ---------- dock ---------- */
function openDock() {
  $("chatDock").classList.remove("hidden");
  $("chatFab").classList.add("hidden");
  if (!$("chat").children.length) addBubble("assistant", WELCOME);
  refreshRag();
  setTimeout(() => $("chatInput").focus(), 50);
}

function closeDock() {
  $("chatDock").classList.add("hidden");
  $("chatFab").classList.remove("hidden");
}

function scrollChat() {
  const box = $("chat");
  box.scrollTop = box.scrollHeight;
}

/* Small safe formatter for answers: **bold**, `code`, "- " bullets (indent = sub-bullet), plain lines. Builds DOM nodes, never HTML. */
function inlineMarkup(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).filter(Boolean).map((part) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? h("strong", {}, part.slice(2, -2))
      : part.startsWith("`") && part.endsWith("`") && part.length > 2 ? h("code", {}, part.slice(1, -1))
        : part);
}

function renderAnswer(text) {
  let source = String(text);
  if (!source.includes("\n") && /^\s*[-*] /.test(source)) source = source.replace(/\s+[-*]\s+(?=\S)/g, "\n- ").replace(/\s+(\u2013|\u2014)\s+configs?:\s*/gi, "\n  - configs: ");
  const out = h("div", { class: "rich" });
  for (const raw of source.split("\n")) {
    if (!raw.trim()) continue;
    const bullet = raw.match(/^(\s*)(?:[-*\u2022]|\d+[.)])\s+(.*)$/);
    if (bullet) {
      const level = Math.min(2, Math.floor(bullet[1].replace(/\t/g, "  ").length / 2));
      out.append(h("div", { class: `li lvl${level}` }, ...inlineMarkup(bullet[2])));
    } else if (/^note:/i.test(raw.trim())) {
      out.append(h("div", { class: "rnote" }, ...inlineMarkup(raw.trim())));
    } else {
      out.append(h("div", { class: "rline" }, ...inlineMarkup(raw.trim())));
    }
  }
  return out;
}

function addBubble(role, text, extras = []) {
  const body = role === "assistant" && text ? renderAnswer(text) : h("div", { class: "btext" }, text);
  const bubble = h("div", { class: `bubble ${role}` }, body, ...extras);
  $("chat").append(bubble);
  scrollChat();
  return bubble;
}

/* ---------- rendering of answers ---------- */
function sourceTags(sources) {
  if (!sources?.length) return [];
  return [h("div", { class: "sources" }, h("span", { class: "hint" }, "Sources: "),
    ...sources.map((s) => h("span", { class: `tag tag-${s.kind}`, title: s.title }, `${s.kind} ${s.key}`)))];
}

function followUps(items) {
  if (!items?.length) return [];
  return [h("div", { class: "follow" }, ...items.map((text) => {
    const b = h("button", { type: "button" }, text);
    b.addEventListener("click", () => sendChat(text, "auto"));
    return b;
  }))];
}

function suggestionCard(suggestion) {
  const rows = [];
  for (const plan of suggestion.plans) {
    rows.push(h("div", { class: "sug-plan" }, plan.name));
    for (const tc of plan.testCases) {
      const chosen = tc.configs.filter((c) => c.selected);
      rows.push(h("div", { class: "sug-tc" }, h("strong", {}, tc.name || `Test case ${tc.id}`), h("span", { class: "hint" }, ` (ID ${tc.id}) - ${chosen.length} configuration(s)`)));
      chosen.forEach((c) => rows.push(h("div", { class: "sug-cfg" }, `${c.id}: ${cfgLabel(c.cfg)}`)));
      if (tc.rationale) rows.push(h("div", { class: "why" }, tc.rationale));
      (tc.inferred || []).forEach((t) => rows.push(h("div", { class: "inferred" }, "AI inference (please check): ", t)));
    }
  }
  const status = h("span", { class: "msg" });
  const apply = h("button", { class: "primary", type: "button" }, "Apply to my plans");
  const ignore = h("button", { type: "button" }, "Ignore");
  apply.addEventListener("click", () => {
    state.plans = suggestion.plans;
    renderPlans();
    $("s4").classList.remove("hidden");
    apply.disabled = ignore.disabled = true;
    say(status, "Applied. Review the plans in step 4 and adjust if needed.", "ok");
  });
  ignore.addEventListener("click", () => {
    apply.disabled = ignore.disabled = true;
    say(status, "Ignored. Your plans were not changed.", "warn");
  });
  const notes = [];
  if (suggestion.rejectedIds) notes.push(h("div", { class: "fine" }, `${suggestion.rejectedIds} suggested configuration ID(s) were not found in ATM2 history and were dropped.`));
  suggestion.questions.forEach((q) => notes.push(h("div", { class: "ask" }, "Question: " + q)));
  return h("div", { class: "sug" }, h("div", { class: "sug-head" }, "Suggestion (not applied)"), ...rows, ...notes,
    h("div", { class: "sug-actions" }, apply, ignore, status));
}

/* ---------- sending ---------- */
async function sendChat(text, mode = "auto") {
  const message = (text ?? $("chatInput").value).trim();
  if (!message || state.chatBusy) return;
  if (!state.llm?.configured) { addBubble("assistant", "The AI model is not configured. Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env."); return; }
  state.chatBusy = true;
  $("chatSend").disabled = true;
  $("chatInput").value = "";
  const history = state.chat.slice(-8);
  addBubble("user", message);
  const bar = h("div", { class: "progress" }, h("div", { class: "bar" }), h("span", { class: "ptext" }));
  const thinking = addBubble("assistant thinking", "", [bar]);
  const known = state.workbook ? [...new Map(state.workbook.rows.map((r) => [r["Test Case ID"], { id: r["Test Case ID"], name: r["Test Case"] }])).values()] : [];
  try {
    const { jobId } = await api("/api/chat", { message, history, plans: state.plans, known, mode, context: { fileName: state.fileName || "" } });
    const result = await pollJob(jobId, bar);
    thinking.remove();
    const extras = [...sourceTags(result.sources)];
    if (result.projects?.length) extras.unshift(h("div", { class: "fine proj" }, `Preferring project ${result.projects.join(", ")} (${result.projectWhy}).`));
    if (result.fromCache) extras.unshift(h("div", { class: "fine proj" }, "Answered directly from the cached ATM2 data (no AI call)."));
    if (result.mode === "suggestion") extras.push(suggestionCard(result.suggestion));
    extras.push(...followUps(result.followUps));
    addBubble("assistant", result.answer, extras);
    state.chat.push({ role: "user", content: message }, { role: "assistant", content: result.answer });
  } catch (err) {
    thinking.remove();
    addBubble("assistant", "I could not complete that: " + err.message);
  } finally {
    state.chatBusy = false;
    $("chatSend").disabled = !state.llm?.configured;
    $("chatInput").focus();
  }
}

/* called by app.js after the configuration search when the user ticked the option */
function autoSuggest() {
  openDock();
  sendChat("Suggest the best configurations for the selected test cases.", "suggest");
}

/* ---------- wiring ---------- */
function initChat() {
  $("chatFab").addEventListener("click", openDock);
  $("chatClose").addEventListener("click", closeDock);
  $("llmTest").addEventListener("click", testLlm);
  $("chatSend").addEventListener("click", () => sendChat());
  $("chatInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("chatDock").classList.contains("hidden")) closeDock(); });
  document.querySelectorAll("[data-chip]").forEach((b) => b.addEventListener("click", () => sendChat(b.dataset.chip, b.dataset.mode || "auto")));
  loadLlmStatus();
}

initChat();
