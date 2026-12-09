"""Direct answers to simple lookups, straight from the local ATM2 cache (no LLM call, no ATM2 call).

Handled
  * history of one test case   "last 5 runs of test case 3139949", "history of DDR Training Retry Count for Breithorn"
  * details of one plan        "configurations of plan 305001", "what test cases are in plan 305001"

Everything else (comparisons, counts, filters such as a BIOS type or platform, several IDs, unknown IDs, follow-ups) returns None and
is answered by the retrieval + LLM path in chat.py. The answers use the same light markup as the LLM answers.
"""
from __future__ import annotations

import re
import threading
from collections import defaultdict

import atm
import atmtree
import rag

DEFAULT_N, MAX_N = 5, 15
MAX_CONFIG_BULLETS, MAX_TC_SUB, MAX_TC_BULLETS = 8, 5, 15

BLOCK_RE = re.compile(
    r"\b(compare|comparison|versus|vs|differ\w*|diff|why|explain|recommend\w*|suggest\w*|best|better|worse|summar\w*|trends?|common|"
    r"most|least|average|how\s+many|how\s+much|count|total|number\s+of|similar|except|only|not|without|between|both|which\s+one)\b", re.I)
HISTORY_RE = re.compile(r"\b(histor\w*|last|latest|recent|previous|past|runs?|ran|used|uses?|configs?|configurations?|newest|oldest)\b", re.I)
CONFIG_WORDS = re.compile(r"\bconfig\w*\b", re.I)
TC_WORDS = re.compile(r"\b(test\s*cases?|tests|tcs?)\b", re.I)
PLAN_WORD = re.compile(r"\bplans?\b", re.I)
COUNT_RE = re.compile(r"\b(?:last|latest|recent|previous|past|top|newest)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:runs|plans|times|results|histories|entries)\b", re.I)
GENERIC = set(rag.STOPWORDS) | {
    "test", "case", "cases", "tc", "tcs", "tests", "plan", "plans", "config", "configs", "configuration", "configurations", "history",
    "histories", "last", "latest", "recent", "previous", "past", "run", "runs", "ran", "status", "owner", "release", "folder", "details",
    "detail", "info", "newest", "oldest", "please", "give", "share", "get", "find", "just", "also", "ids", "id", "name", "names", "inside",
    "contains", "contain", "included", "include", "includes", "there", "here", "then", "so", "up", "out", "one", "runs", "times", "results",
    "entries", "top"}

_lock = threading.Lock()
_state: dict = {"sig": None, "idx": None}


# ----------------------------------------------------------------------------- index over the scanned plans
def _build() -> dict:
    superset = int(atm.get_settings().get("supersetFolderId") or 0)
    plans: dict[int, dict] = {}
    by_tc: dict[int, list[dict]] = defaultdict(list)
    vocab: set[str] = set()
    for r in rag._records():
        pid = int(r["planId"])
        path = atmtree.plan_path(pid, superset) if superset else None
        path = path if path is not None else (r.get("path") or "")
        plan = {"id": pid, "name": r.get("name") or "", "status": r.get("status") or "unknown", "owner": r.get("owner") or "",
                "release": r.get("release") or "", "path": path, "project": atmtree.project_of_path(path), "cfgs": {}, "tcs": {}}
        for e in r.get("entries", []):
            cid, tc = str(e["cfgId"]), int(e["tc"])
            cfg = plan["cfgs"].setdefault(cid, {"cfg": e["cfg"], "tcs": []})
            if tc not in cfg["tcs"]:
                cfg["tcs"].append(tc)
            used = plan["tcs"].setdefault(tc, [])
            if cid not in used:
                used.append(cid)
            if isinstance(e["cfg"], dict):
                for v in e["cfg"].values():
                    vocab.update(t for t in rag._tokens(v) if len(t) >= 3 and not t.isdigit())
        plans[pid] = plan
        for tc in plan["tcs"]:
            by_tc[tc].append(plan)
    return {"plans": plans, "by_tc": by_tc, "vocab": vocab}


def _index() -> dict:
    with _lock:
        sig = rag._signature()
        if _state["sig"] != sig:
            _state.update(sig=sig, idx=_build())
        return _state["idx"]


# ----------------------------------------------------------------------------- understanding the question
def _cfg_text(cfg) -> str:
    if isinstance(cfg, dict):
        return " | ".join(str(v) for v in cfg.values() if v not in (None, "")) or "(no values)"
    return str(cfg)


def _resolve_tc_by_name(qtokens: set[str]) -> int | None:
    """The one test case whose name (two or more words) is (almost) completely in the question; None when unclear."""
    best: list[tuple[float, frozenset, int]] = []
    for d in rag.corpus().docs:
        if d.kind != "testcase" or d.project or len(d.name_tokens) < 2:
            continue
        ratio = len(d.name_tokens & qtokens) / len(d.name_tokens)
        if ratio >= 0.8:
            best.append((ratio, d.name_tokens, int(d.key)))
    if not best:
        return None
    top = max(r for r, _, _ in best)
    tied = [(names, tc) for r, names, tc in best if r == top]
    if len(tied) == 1:
        return tied[0][1]
    longest = max(tied, key=lambda x: len(x[0]))   # "X" and "X for Breithorn" both fit: the more specific name wins if it contains the other
    return longest[1] if all(names <= longest[0] for names, _ in tied) else None


def _classify(message: str, idx: dict):
    """-> ("tc", id) | ("plan", id) | None"""
    ids = [int(n) for n in dict.fromkeys(re.findall(r"\b\d{5,9}\b", message))]
    tcs = [i for i in ids if i in idx["by_tc"]]
    plans = [i for i in ids if i in idx["plans"]]
    if any(i not in tcs and i not in plans for i in ids):
        return None                                           # a folder, an unscanned plan, ...: let the retrieval path handle it
    both = [i for i in ids if i in tcs and i in plans]
    for i in both:                                            # the same number is a plan and a test case: the wording decides
        (plans if (TC_WORDS.search(message) or not PLAN_WORD.search(message)) else tcs).remove(i)
    if len(tcs) + len(plans) > 1:
        return None
    if tcs:
        return "tc", tcs[0]
    if plans:
        return "plan", plans[0]
    if ids or not HISTORY_RE.search(message):
        return None                                           # names are only trusted when the question asks for history
    tc = _resolve_tc_by_name({t for t in rag._tokens(message)})
    return ("tc", tc) if tc is not None else None


def _leftover_filters(message: str, kind: str, key: int, projects: list[str], idx: dict) -> bool:
    """True when the question carries a filter (BIOS type, platform, ...) that this module does not apply."""
    skip = set(GENERIC)
    for p in projects:
        skip.update(rag._tokens(p))
    doc = rag.corpus().get("testcase", str(key)) if kind == "tc" else None
    if doc:
        skip.update(doc.name_tokens)
    left = {t for t in rag._tokens(message) if t not in skip and not t.isdigit()}
    return bool(left & idx["vocab"])


# ----------------------------------------------------------------------------- answers
def _tc_history(tc: int, n: int, projects: list[str], idx: dict) -> dict:
    meta = rag.load_tc_meta()
    label = rag.tc_label(meta, tc)
    every = sorted(idx["by_tc"][tc], key=lambda p: -p["id"])
    scoped = [p for p in every if p["project"] in projects] if projects else []
    use = scoped or every
    shown = use[:n]
    scope = f" in {', '.join(projects)}" if scoped else ""
    plural = "plan" if len(use) == 1 else "plans"
    head = (f"**Last {len(shown)} of {len(use)} scanned plans with test case {label}{scope}**" if len(use) > len(shown)
            else f"**{len(use)} scanned {plural} with test case {label}{scope}**")
    lines = [head]
    mixed = len({p["project"] for p in shown}) > 1 or not scoped
    for p in shown:
        lines.append(f"- **Plan {p['id']}** - {p['name']} - {p['status']}" + (f" ({p['project']})" if mixed and p["project"] else ""))
        lines.append(f"  - Folder: {p['path']}")
        for cid in p["tcs"][tc]:
            lines.append(f"  - Config {cid}: {_cfg_text(p['cfgs'][cid]['cfg'])}")
    notes = []
    if projects and not scoped:
        notes.append(f"no scanned plan in {', '.join(projects)} has this test case, so other projects are shown")
    if len(use) > len(shown):
        notes.append(f"{len(use) - len(shown)} older plans not shown (ask for 'last {min(MAX_N, len(use))}' to see more)")
    notes.append("only scanned plans are included; scan the release folder to add more")
    lines.append("Note: " + "; ".join(notes) + ".")
    return _reply("\n".join(lines), [(p["id"], p) for p in shown])


def _plan_details(pid: int, message: str, idx: dict) -> dict:
    meta = rag.load_tc_meta()
    p = idx["plans"][pid]
    n_tcs, n_cfgs = len(p["tcs"]), len(p["cfgs"])
    list_tcs = bool(TC_WORDS.search(message)) and not CONFIG_WORDS.search(message)
    extra = "; ".join(x for x in (f"owner {p['owner']}" if p["owner"] else "", f"release {p['release']}" if p["release"] else "") if x)
    lines = [f"**Plan {pid} \"{p['name']}\" - {p['status']} ({p['project'] or 'unknown project'})**",
             f"- Folder: {p['path']}" + (f"; {extra}" if extra else ""),
             f"- {n_tcs} test case{'s' if n_tcs != 1 else ''}, {n_cfgs} configuration{'s' if n_cfgs != 1 else ''}"]
    if not n_tcs:
        lines.append("Note: this plan has no test cases in the cached details.")
    elif list_tcs:
        for tc in sorted(p["tcs"])[:MAX_TC_BULLETS]:
            lines.append(f"- **{rag.tc_label(meta, tc)}** - configs {', '.join(p['tcs'][tc])}")
        if n_tcs > MAX_TC_BULLETS:
            lines.append(f"Note: {n_tcs - MAX_TC_BULLETS} more test cases not shown.")
    else:
        ranked = sorted(p["cfgs"].items(), key=lambda kv: -len(kv[1]["tcs"]))
        for cid, c in ranked[:MAX_CONFIG_BULLETS]:
            lines.append(f"- **Config {cid}** - {_cfg_text(c['cfg'])} - {len(c['tcs'])} test case{'s' if len(c['tcs']) != 1 else ''}")
            for tc in c["tcs"][:MAX_TC_SUB]:
                lines.append(f"  - {rag.tc_label(meta, tc)}")
            if len(c["tcs"]) > MAX_TC_SUB:
                lines.append(f"  - (+{len(c['tcs']) - MAX_TC_SUB} more)")
        if n_cfgs > MAX_CONFIG_BULLETS:
            lines.append(f"Note: {n_cfgs - MAX_CONFIG_BULLETS} more configurations not shown.")
    return _reply("\n".join(lines), [(pid, p)])


def _reply(text: str, plans: list[tuple[int, dict]]) -> dict:
    sources = [{"kind": "plan", "key": str(pid), "title": f"Plan {pid} \"{p['name']}\""} for pid, p in plans]
    return {"mode": "answer", "answer": text, "sources": sources, "followUps": [], "retrieved": sources, "fromCache": True}


def answer(message: str, projects: list[str] | None = None, why: str = "") -> dict | None:
    """A complete chat reply built from the cache, or None when the question needs the retrieval + LLM path."""
    idx = _index()
    found = _classify(message, idx)
    if not found:
        return None
    kind, key = found
    doc = rag.corpus().get("testcase", str(key)) if kind == "tc" else None
    wording = message
    for word in (doc.name_tokens if doc else ()):      # words of the test case's own name ("Retry Count", "Best Effort") are not intent
        wording = re.sub(rf"\b{re.escape(word)}\b", " ", wording, flags=re.I)
    if BLOCK_RE.search(wording):
        return None
    projects = projects or []
    if _leftover_filters(message, kind, key, projects, idx):
        return None
    named = projects if why.startswith("named") else []   # only a project the user actually mentioned narrows the history
    reply = _plan_details(key, message, idx) if kind == "plan" else _tc_history(key, _count(message), named, idx)
    if projects:
        reply["projects"], reply["projectWhy"] = projects, why
    return reply


def _count(message: str) -> int:
    m = COUNT_RE.search(message)
    if m:
        return max(1, min(MAX_N, int(m.group(1) or m.group(2))))
    return MAX_N if re.search(r"\ball\b", message, re.I) else DEFAULT_N
