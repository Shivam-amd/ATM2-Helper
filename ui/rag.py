"""Retrieval over ATM2 history for the whole 'Standalone Test Plans' superset, preferring the project being asked about.

Documents
  project   one per project folder (Turin, Venice, ...): size and top-level folders          (from the cached ATM2 tree)
  folder    one per folder: sub-folders and plan counts                                      (from the cached ATM2 tree)
  plan      one per plan: name and folder; for plans that were scanned also status, owner,   (tree + ui/cache/plans)
            release, test cases and configurations
  testcase  per project (scoped) and over all scanned plans (global): configurations used     (ui/cache/plans)
  config    per project (scoped) and over all scanned plans (global)                         (ui/cache/plans)

Search is BM25. When a project is known (named in the question, or the project of the current scope) documents of that project are
boosted and those of other projects are damped; scoped test case/config documents are used instead of the global ones.
Plan, folder, test case and configuration IDs typed in the question are always retrieved.
"""
from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import atm
import atmtree
import planner

CACHE_ROOT = planner.CACHE_DIR.parent
TC_FILE = CACHE_ROOT / "testcases.json"
FINAL = planner.FINAL_STATUSES
MAX_DOC_CHARS = 1100
KIND_WEIGHT = {"testcase": 1.5, "plan": 1.2, "config": 0.8, "folder": 0.9, "project": 1.0}
MIN_PER_KIND = {"plan": 3, "testcase": 2}
NAME_STOP = {"test", "case", "for", "the", "and", "with", "to", "of"}
SAME_PROJECT, OTHER_PROJECT = 3.0, 0.3
STOPWORDS = set("a an the of for to in on at is are was were be been do does did and or with what which who how why when where "
                "show me tell about give list any all that this these those it its i we you my our can could should would please "
                "used use using have has had from by as not no project projects".split())
_lock = threading.Lock()
_cache: dict = {"sig": None, "corpus": None}


# ----------------------------------------------------------------------------- test case metadata
def load_tc_meta() -> dict[int, dict]:
    try:
        return {int(k): v for k, v in json.loads(TC_FILE.read_text("utf-8")).items()}
    except (OSError, ValueError):
        return {}


def cached_tc_ids() -> set[int]:
    ids: set[int] = set()
    for record in _records():
        ids.update(e["tc"] for e in record.get("entries", []))
    return ids


def remember_names(names: dict[int, str]) -> None:
    """Keep test case names learned from the uploaded sheet (only for IDs ATM2 has not described yet)."""
    meta = load_tc_meta()
    added = False
    for tc_id, name in names.items():
        if tc_id not in meta:
            meta[tc_id] = {"name": name[:200], "priority": None, "area": None, "component": None, "source": "sheet"}
            added = True
    if added:
        CACHE_ROOT.mkdir(parents=True, exist_ok=True)
        TC_FILE.write_text(json.dumps({str(k): v for k, v in meta.items()}), encoding="utf-8")


def missing_names() -> int:
    meta = load_tc_meta()
    return len([t for t in cached_tc_ids() if t not in meta or meta[t].get("source") == "sheet"])


def ensure_tc_meta(progress=lambda *a: None, only: set[int] | None = None) -> int:
    """Fetch name/priority/area for test cases that are not known yet. Returns how many were added."""
    meta = load_tc_meta()
    wanted = only if only is not None else cached_tc_ids()
    todo = sorted(t for t in wanted if t not in meta or meta[t].get("source") == "sheet")
    if not todo:
        return 0

    def fetch(tc_id: int):
        try:
            d = atm.api("GET", f"/TestCases/{tc_id}?includeSteps=false&includeTags=false&manualOnly=false&pickReleasedRev=false", timeout=60)
            return tc_id, {"name": d.get("Name"), "priority": d.get("Priority"), "area": d.get("FunctionalArea"),
                           "component": d.get("PrincipalComponent")}
        except atm.AtmError:
            return tc_id, None

    done = 0
    progress(0, len(todo), f"Reading names of {len(todo)} test cases")
    with ThreadPoolExecutor(max_workers=6) as pool:
        for tc_id, info in pool.map(fetch, todo):
            done += 1
            if info:
                meta[tc_id] = info
            if done % 10 == 0 or done == len(todo):
                progress(done, len(todo), f"Read names of {done}/{len(todo)} test cases")
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    TC_FILE.write_text(json.dumps({str(k): v for k, v in meta.items()}), encoding="utf-8")
    return len(todo)


# ----------------------------------------------------------------------------- corpus
def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text).lower())


@dataclass(eq=False)
class Doc:
    kind: str
    key: str
    title: str
    text: str
    project: str = ""
    tokens: Counter = field(default_factory=Counter)
    length: int = 0
    name_tokens: frozenset = frozenset()


class Corpus:
    def __init__(self, docs: list[Doc]):
        self.docs = docs
        self.by_key = {(d.kind, d.key): d for d in docs}
        self.post: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.post_by_project: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(lambda: defaultdict(list))
        self.count_by_project: Counter = Counter()
        total = 0
        for i, d in enumerate(docs):
            d.tokens = Counter(_tokens(d.title + " " + d.text))
            d.length = sum(d.tokens.values())
            total += d.length
            if d.project:
                self.count_by_project[d.project] += 1
            for tok, f in d.tokens.items():
                self.post[tok].append((i, f))
                if d.project:
                    self.post_by_project[d.project][tok].append((i, f))
            if d.kind == "testcase":
                name = d.title.split('"')[1] if d.title.count('"') >= 2 else ""
                d.name_tokens = frozenset(t for t in _tokens(name) if t not in NAME_STOP)
        self.avgdl = (total / len(docs)) if docs else 1.0
        self.projects = sorted({d.project for d in docs if d.kind == "project"})

    def _rank(self, q: list[str], index: dict, n_docs: int, multiplier: float, skip=None, scoped_rule: str = "global") -> list[tuple[float, Doc]]:
        """BM25 over one postings index. In large indexes (500+ documents) tokens present in more than 20% of them carry no signal and are skipped."""
        scores: dict[int, float] = defaultdict(float)
        for t in q:
            postings = index.get(t)
            if not postings or (n_docs >= 500 and len(postings) > 0.2 * n_docs):
                continue
            idf = math.log(1 + (n_docs - len(postings) + 0.5) / (len(postings) + 0.5))
            for i, f in postings:
                d = self.docs[i]
                scores[i] += idf * f * 2.5 / (f + 1.5 * (0.25 + 0.75 * d.length / self.avgdl))
        out: list[tuple[float, Doc]] = []
        for i, s in scores.items():
            d = self.docs[i]
            if skip and d.project in skip:
                continue
            if scoped_rule in ("global", "any") and d.kind in ("testcase", "config") and d.project:   # other projects' scoped docs
                continue
            out.append((s * multiplier * KIND_WEIGHT.get(d.kind, 1.0) * (1.0 if "details not indexed" in d.text else 1.4 if d.kind == "plan" else 1.0), d))
        return out

    def search(self, query: str, k: int = 8, projects: list[str] | None = None) -> list[Doc]:
        q = [t for t in dict.fromkeys(_tokens(query)) if t not in STOPWORDS]
        wanted = {p for p in (projects or []) if p in self.count_by_project}
        if wanted:                                           # the project name is in every one of its documents: no signal
            own = {t for p in wanted for t in _tokens(p)}
            q = [t for t in q if t not in own] or q
            scored: list[tuple[float, Doc]] = []
            for p in wanted:
                scored += self._rank(q, self.post_by_project[p], self.count_by_project[p], SAME_PROJECT, scoped_rule="project")
            if len(scored) < k:                              # not enough in the project: add damped results from everywhere else
                scored += self._rank(q, self.post, len(self.docs), OTHER_PROJECT, skip=wanted, scoped_rule="any")
        else:
            scored = self._rank(q, self.post, len(self.docs), 1.0, scoped_rule="global")
        scored.sort(key=lambda x: -x[0])

        out: list[Doc] = []
        taken: set[int] = set()

        def add(doc: Doc) -> None:
            if id(doc) not in taken:
                taken.add(id(doc))
                out.append(doc)

        for number in dict.fromkeys(re.findall(r"\b\d{5,9}\b", query)):      # exact IDs first
            for kind in ("testcase", "plan", "folder", "config"):
                for key in ([f"{number}@{p}" for p in wanted] if wanted and kind in ("testcase", "config") else []) + [number]:
                    doc = self.by_key.get((kind, key))
                    if doc:
                        add(doc)
        qset = set(q)
        named = [(len(d.name_tokens & qset) / len(d.name_tokens), d) for _, d in scored
                 if d.kind == "testcase" and len(d.name_tokens) >= 2 and len(d.name_tokens & qset) >= 2]
        for ratio, d in sorted(named, key=lambda x: -x[0]):   # test cases whose name is (mostly) in the question
            if ratio >= 0.7:
                add(d)
        for d in self.projects_named(wanted):
            add(d)
        ranked = [d for _, d in scored if id(d) not in taken]
        for kind, minimum in MIN_PER_KIND.items():           # keep a mix of plans and test cases, not only configurations
            have = len([d for d in out if d.kind == kind])
            for d in ranked:
                if have >= minimum:
                    break
                if d.kind == kind and id(d) not in taken:
                    add(d)
                    have += 1
        for d in ranked:
            if len(out) >= k:
                break
            add(d)
        return out[:k]

    def projects_named(self, wanted: set[str]) -> list[Doc]:
        return [self.by_key[("project", p)] for p in sorted(wanted) if ("project", p) in self.by_key]

    def get(self, kind: str, key) -> Doc | None:
        return self.by_key.get((kind, str(key)))


def _dims(cfg) -> str:
    if isinstance(cfg, dict):
        return "; ".join(f"{k}={v}" for k, v in cfg.items() if v not in (None, ""))
    return str(cfg)


def _records() -> list[dict]:
    out = []
    generated = atmtree.excluded_plan_ids()   # plans created by this tool for testing are not history
    if planner.CACHE_DIR.exists():
        for path in planner.CACHE_DIR.glob("*.json"):
            try:
                record = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            if not record.get("error") and int(record.get("planId") or 0) not in generated:
                out.append(record)
    return out


def _signature() -> tuple:
    files = list(planner.CACHE_DIR.glob("*.json")) if planner.CACHE_DIR.exists() else []
    tc_mtime = TC_FILE.stat().st_mtime if TC_FILE.exists() else 0
    tree_mtime = atmtree.CACHE_FILE.stat().st_mtime if atmtree.CACHE_FILE.exists() else 0
    return (len(files), max((f.stat().st_mtime for f in files), default=0), tc_mtime, tree_mtime, tuple(sorted(atmtree.excluded_ids())))


def corpus() -> Corpus:
    with _lock:
        sig = _signature()
        if _cache["sig"] != sig:
            _cache.update(sig=sig, corpus=_build())
        return _cache["corpus"]


def tc_label(meta: dict, tc_id: int) -> str:
    name = (meta.get(tc_id) or {}).get("name")
    return f'{tc_id} "{name}"' if name else str(tc_id)


def _build() -> Corpus:
    meta = load_tc_meta()
    records = _records()
    superset = int(atm.get_settings().get("supersetFolderId") or 0)
    docs: list[Doc] = []
    detail: dict[int, Doc] = {}

    # ---- scanned plans: rich documents + aggregates per project
    tc_cfg: dict[tuple[str, int], dict[str, dict]] = defaultdict(dict)
    cfg_agg: dict[tuple[str, str], dict] = {}
    indexed_per_project: Counter = Counter()
    for r in records:
        pid = int(r["planId"])
        path = atmtree.plan_path(pid, superset) if superset else None
        path = path if path is not None else (r.get("path") or "")
        project = atmtree.project_of_path(path)
        finished = (r.get("status") or "").lower() in FINAL
        indexed_per_project[project] += 1
        plan_cfgs: dict[str, object] = {}
        plan_tcs: set[int] = set()
        for e in r.get("entries", []):
            plan_cfgs[e["cfgId"]] = e["cfg"]
            plan_tcs.add(int(e["tc"]))
            if not finished:
                continue
            for scope in (project, ""):
                a = tc_cfg[(scope, int(e["tc"]))].setdefault(e["cfgId"], {"cfg": e["cfg"], "plans": set(), "newest": 0, "path": ""})
                c = cfg_agg.setdefault((scope, e["cfgId"]), {"cfg": e["cfg"], "plans": set(), "tcs": set(), "newest": 0, "newestName": "", "path": ""})
                for agg in (a, c):
                    agg["plans"].add(pid)
                    if pid > agg["newest"]:
                        agg.update(newest=pid, path=path)
                        if agg is c:
                            c["newestName"] = r.get("name")
                c["tcs"].add(int(e["tc"]))
        tc_names = ", ".join(tc_label(meta, t) for t in sorted(plan_tcs)[:10]) + (f" (+{len(plan_tcs) - 10} more)" if len(plan_tcs) > 10 else "")
        cfg_lines = " | ".join(f"{cid}: {_dims(cfg)}" for cid, cfg in list(plan_cfgs.items())[:8])
        extra = "".join([f"; owner {r['owner']}" if r.get("owner") else "", f"; release {r['release']}" if r.get("release") else ""])
        detail[pid] = Doc("plan", str(pid), f'Plan {pid} "{r.get("name")}"',
                          f'project {project}; status {r.get("status")}{extra}; folder {path}; {len(plan_tcs)} test cases: {tc_names}; '
                          f'{len(plan_cfgs)} configurations' + (f" (first 8): {cfg_lines}" if cfg_lines else ""), project)

    # ---- every plan in the superset (names and folders only unless it was scanned)
    tree_plans = atmtree.all_plans(superset) if superset and atmtree.available() else []
    seen: set[int] = set()
    for p in tree_plans:
        seen.add(p["planId"])
        docs.append(detail.get(p["planId"]) or Doc("plan", str(p["planId"]), f'Plan {p["planId"]} "{p["name"]}"',
                                                   f'project {atmtree.project_of_path(p["path"])}; folder {p["path"]}; details not indexed',
                                                   atmtree.project_of_path(p["path"])))
    docs.extend(d for pid, d in detail.items() if pid not in seen)

    # ---- test cases and configurations (per project and global)
    for (scope, tc_id), cfgs in tc_cfg.items():
        info = meta.get(tc_id) or {}
        used = set().union(*(a["plans"] for a in cfgs.values()))
        ranked = sorted(cfgs.items(), key=lambda kv: (-kv[1]["newest"], -len(kv[1]["plans"])))
        lines = " | ".join(f'{cid}: {_dims(a["cfg"])} (used by {len(a["plans"])} plans, newest plan {a["newest"]} in {a["path"]})' for cid, a in ranked[:14])
        extra = f"; priority {info.get('priority')}; area {info.get('area')}; component {info.get('component')}" if info else ""
        where = f"in project {scope}" if scope else "across scanned projects"
        docs.append(Doc("testcase", f"{tc_id}@{scope}" if scope else str(tc_id), f'Test case {tc_id} "{info.get("name", "")}"',
                        f'{where}: used in {len(used)} finished plans with {len(cfgs)} distinct configurations{extra}. Configurations, newest first: {lines}',
                        scope))
    for (scope, cid), a in cfg_agg.items():
        names = ", ".join(tc_label(meta, t) for t in sorted(a["tcs"])[:8])
        where = f"project {scope}: " if scope else ""
        docs.append(Doc("config", f"{cid}@{scope}" if scope else cid, f"Configuration {cid}",
                        f'{where}{_dims(a["cfg"])}; used for {len(a["tcs"])} test cases in {len(a["plans"])} finished plans '
                        f'(newest plan {a["newest"]} "{a["newestName"]}" in {a["path"]}); test cases: {names}', scope))

    # ---- folders and projects from the tree
    if superset and atmtree.available():
        for f in atmtree.folders_overview(superset, depth=8):
            project = atmtree.project_of_path(f["path"])
            subs = ", ".join(f["subfolders"]) + (f" (+{f['subfolderCount'] - len(f['subfolders'])} more)" if f["subfolderCount"] > len(f["subfolders"]) else "")
            docs.append(Doc("folder", str(f["id"]), f'Folder {f["path"]}',
                            f'project {project}; {f["plans"]} plans in total' + (f"; subfolders: {subs}" if subs else ""), project))
        for p in atmtree.projects(superset):
            tops = ", ".join(f'{t["name"]} ({t["plans"]} plans)' for t in p["top"])
            docs.append(Doc("project", p["name"], f'Project {p["name"]}',
                            f'{p["plans"]} plans in {p["folders"]} folders; {indexed_per_project.get(p["name"], 0)} plans have indexed configuration details; '
                            f'top-level folders: {tops}', p["name"]))
    return Corpus(docs)


def render(doc: Doc) -> str:
    text = f"[{doc.kind} {doc.key}] {doc.title}: {doc.text}"
    return text if len(text) <= MAX_DOC_CHARS else text[:MAX_DOC_CHARS] + "..."


def indexed_by_project() -> dict[str, int]:
    superset = int(atm.get_settings().get("supersetFolderId") or 0)
    out: Counter = Counter()
    for r in _records():
        path = atmtree.plan_path(int(r["planId"]), superset) if superset else None
        out[atmtree.project_of_path(path if path is not None else (r.get("path") or ""))] += 1
    return dict(out)


def status() -> dict:
    c = corpus()
    kinds = Counter(d.kind for d in c.docs)
    detail = len(_records())
    return {"projects": kinds.get("project", 0), "plans": kinds.get("plan", 0), "indexedPlans": detail,
            "folders": kinds.get("folder", 0), "testCases": len({d.key.split("@")[0] for d in c.docs if d.kind == "testcase"}),
            "configs": len({d.key.split("@")[0] for d in c.docs if d.kind == "config"}),
            "named": len(load_tc_meta()), "missingNames": missing_names(), "treeReady": atmtree.available(),
            "treeFetched": atmtree.fetched_at(), "indexedByProject": indexed_by_project()}
