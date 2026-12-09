"""ATM2 folder structure for the whole 'Standalone Test Plans' superset (projects -> folders -> plans).

One call to the flat tree endpoint returns every folder and plan of the space (about 35,000 nodes, ~16 s), which is cached locally.
That gives the assistant the project list, folder paths and plan names for all projects without opening each plan; plan details
(test cases and configurations) are indexed per project on demand by planner.scan_folder.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import atm

CACHE_FILE = Path(__file__).resolve().parent / "cache" / "tree.json"
_lock = threading.Lock()
_state: dict = {"mtime": None, "nodes": {}, "children": {}, "entity": {}, "paths": {}, "fetched": None, "space": None}

GENERIC_TOKENS = {"pi", "test", "tests", "plan", "plans", "testplan", "testplans", "standalone", "combo", "dense", "auto", "trigger",
                  "deployment", "testing", "the", "and", "for", "of", "all", "lc"}


def _is_plan(node: list) -> bool:
    return str(node[3]).endswith("TestPlan") and node[4] is not None


def refresh(progress=lambda *a: None) -> dict:
    """Download the flat tree of the current space and cache it."""
    progress(0, 1, "Reading the ATM2 folder structure (about 20 seconds)")
    data = atm.api("GET", f"/spaces/{atm.space()}/SpaceComponentTree/CoverageMapTestPlanTreeFlat?hideClosedCMTP=false", timeout=900)
    nodes = [[int(n["id"]), int(n["parent"]) if n.get("parent") is not None else None, str(n.get("text") or n.get("name") or ""),
              n.get("type"), n.get("entityId")] for n in data]
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps({"fetched": time.time(), "space": atm.space(), "nodes": nodes}), encoding="utf-8")
    with _lock:
        _state["mtime"] = None
    stats = {"nodes": len(nodes), "plans": sum(1 for n in nodes if _is_plan(n))}
    progress(1, 1, f"ATM2 structure ready: {stats['plans']} plans")
    return stats


def _load() -> bool:
    with _lock:
        if not CACHE_FILE.exists():
            return False
        mtime = CACHE_FILE.stat().st_mtime
        if _state["mtime"] != mtime:
            try:
                raw = json.loads(CACHE_FILE.read_text("utf-8"))
            except (OSError, ValueError):
                return False
            nodes = {n[0]: n for n in raw["nodes"]}
            children: dict[int, list[list]] = {}
            entity: dict[int, int] = {}
            for n in raw["nodes"]:
                children.setdefault(n[1], []).append(n)
                if _is_plan(n):
                    entity[int(n[4])] = n[0]
            _state.update(mtime=mtime, nodes=nodes, children=children, entity=entity, paths={}, fetched=raw.get("fetched"),
                          space=raw.get("space"))
        return True


def available() -> bool:
    return _load()


def fetched_at() -> float | None:
    return _state["fetched"] if _load() else None


def node(node_id) -> list | None:
    return _state["nodes"].get(int(node_id)) if _load() else None


def _names_below(node_id: int, stop_id: int) -> list[str]:
    """Folder names from just below stop_id down to node_id (inclusive)."""
    names: list[str] = []
    cur = _state["nodes"].get(int(node_id))
    guard = 0
    while cur is not None and cur[0] != int(stop_id) and guard < 60:
        names.append(cur[2])
        cur = _state["nodes"].get(cur[1])
        guard += 1
    return list(reversed(names))


def folder_path(node_id, superset_id) -> str:
    """'Project/Folder/Subfolder' for a folder node, relative to the superset folder."""
    return "/".join(_names_below(node_id, superset_id)) if _load() else ""


def plan_path(plan_id, superset_id) -> str | None:
    """Folder path of a plan (by plan/entity id) relative to the superset folder, or None if the plan is not in the tree."""
    if not _load():
        return None
    key = (int(plan_id), int(superset_id))
    cache = _state["paths"]
    if key not in cache:
        node_id = _state["entity"].get(int(plan_id))
        cache[key] = None if node_id is None else folder_path(_state["nodes"][node_id][1], superset_id)
    return cache[key]


def plan_name(plan_id) -> str | None:
    if not _load():
        return None
    node_id = _state["entity"].get(int(plan_id))
    return None if node_id is None else _state["nodes"][node_id][2]


def project_of_path(path: str) -> str:
    return (path or "").split("/")[0]


def project_of_folder(folder_id, superset_id) -> str:
    if not _load():
        return ""
    cur, guard = _state["nodes"].get(int(folder_id)), 0
    while cur is not None and cur[0] != int(superset_id) and guard < 60:   # the folder must really be below the superset
        cur, guard = _state["nodes"].get(cur[1]), guard + 1
    return project_of_path(folder_path(folder_id, superset_id)) if cur is not None and cur[0] == int(superset_id) else ""


def all_plans(superset_id) -> list[dict]:
    """Every plan below the superset folder (used to build the lightweight search index)."""
    return plans_under(superset_id, superset_id) if _load() else []


def excluded_ids() -> frozenset:
    """Folders that never count as history: the destination of generated plans (the target folder, e.g. GeneratedTP)."""
    try:
        target = str(atm.get_settings().get("targetFolderId") or "")
    except Exception:  # noqa: BLE001
        return frozenset()
    return frozenset({int(target)}) if target.isdigit() else frozenset()


def excluded_plan_ids() -> set[int]:
    """Plan ids (entity ids) of every plan inside an excluded folder."""
    if not _load():
        return set()
    out: set[int] = set()
    stack = list(excluded_ids())
    while stack:
        for child in _state["children"].get(stack.pop(), []):
            if _is_plan(child):
                out.add(int(child[4]))
            else:
                stack.append(child[0])
    return out


def plans_under(folder_id, superset_id) -> list[dict]:
    """All plans below folder_id: {planId, name, path (folders below the superset, joined by '/')}. Excluded folders are skipped."""
    if not _load():
        return []
    skip = excluded_ids()
    if int(folder_id) in skip:
        return []
    out: list[dict] = []
    stack = [int(folder_id)]
    path_cache: dict[int, str] = {}
    while stack:
        cur = stack.pop()
        for child in _state["children"].get(cur, []):
            if _is_plan(child):
                parent = child[1]
                if parent not in path_cache:
                    path_cache[parent] = "/".join(_names_below(parent, superset_id))
                out.append({"planId": int(child[4]), "name": child[2], "path": path_cache[parent], "nodeId": child[0]})
            elif child[0] not in skip:
                stack.append(child[0])
    return out


def folder_counts(folder_id, skip=None) -> tuple[int, int]:
    skip = excluded_ids() if skip is None else skip
    plans = folders = 0
    stack = [int(folder_id)]
    while stack:
        for child in _state["children"].get(stack.pop(), []):
            if _is_plan(child):
                plans += 1
            elif child[0] not in skip:
                folders += 1
                stack.append(child[0])
    return plans, folders


def projects(superset_id, exclude_ids=()) -> list[dict]:
    """The sub-folders of the superset folder, one per project, with their size."""
    if not _load():
        return []
    skip = excluded_ids() | {int(x) for x in exclude_ids}
    out = []
    for child in sorted(_state["children"].get(int(superset_id), []), key=lambda n: n[2].lower()):
        if _is_plan(child) or child[0] in skip:
            continue
        plans, folders = folder_counts(child[0], skip)
        if plans:
            subfolders = [c for c in _state["children"].get(child[0], []) if not _is_plan(c) and c[0] not in skip]
            out.append({"id": child[0], "name": child[2], "plans": plans, "folders": folders,
                        "top": [{"name": c[2], "plans": folder_counts(c[0], skip)[0]} for c in sorted(subfolders, key=lambda n: n[2].lower())][:25]})
    return out


def folders_overview(superset_id, depth: int = 3) -> list[dict]:
    """Folders up to `depth` levels below each project: {path, plans, subfolders}."""
    if not _load():
        return []
    out: list[dict] = []
    skip = excluded_ids()

    def walk(node_id: int, path: str, level: int):
        for child in sorted(_state["children"].get(node_id, []), key=lambda n: n[2].lower()):
            if _is_plan(child) or child[0] in skip:
                continue
            sub = f"{path}/{child[2]}" if path else child[2]
            plans, folders = folder_counts(child[0], skip)
            subs = [c[2] for c in _state["children"].get(child[0], []) if not _is_plan(c) and c[0] not in skip]
            out.append({"id": child[0], "path": sub, "plans": plans, "subfolders": subs[:12], "subfolderCount": len(subs)})
            if level < depth:
                walk(child[0], sub, level + 1)

    walk(int(superset_id), "", 1)
    return out


# ----------------------------------------------------------------------------- project detection
def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text).lower())


def detect_projects(text: str, project_names: list[str]) -> list[str]:
    """Projects named in the text (question, file name, plan name). Handles forms like 'TurinPI-100B' for project 'Turin'."""
    words = _tokens(text)
    if not words or not project_names:
        return []
    scored: list[tuple[float, str]] = []
    for name in project_names:
        ptoks = [t for t in _tokens(name) if t not in GENERIC_TOKENS] or _tokens(name)
        if not ptoks:
            continue
        hits = 0
        for pt in ptoks:
            if any(w == pt or (len(pt) >= 4 and w.startswith(pt) and len(w) <= len(pt) + 4) for w in words):
                hits += 1
        if hits:
            scored.append((hits / len(ptoks) + 0.01 * hits, name))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    return [name for s, name in scored if s >= best - 1e-9]
