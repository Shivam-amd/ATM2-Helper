"""Scan prior ATM2 test plans, propose configurations for Excel test cases, build create payloads."""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import atm
import atmtree

CACHE_DIR = Path(__file__).resolve().parent / "cache" / "plans"
FINAL_STATUSES = {"completed", "closed"}
STALE_SECONDS = 6 * 3600


# ----------------------------------------------------------------------------- scanning
def flatten_tree(folder_id) -> list[dict]:
    """Plans under folder_id with their folder path (relative to the superset folder when the structure is cached)."""
    superset = atm.get_settings().get("supersetFolderId")
    if int(folder_id) in atmtree.excluded_ids():   # the folder where generated plans are created is never history
        return []
    if superset and atmtree.available() and atmtree.node(folder_id) is not None:
        return atmtree.plans_under(folder_id, superset)
    plans: list[dict] = []

    def walk(node, path):
        here = f"{path}/{node.get('text')}" if path else str(node.get("text"))
        if node.get("type") == "testPlan" and node.get("EntityId"):
            plans.append({"planId": int(node["EntityId"]), "name": node.get("text"), "path": path})
        for child in node.get("children") or []:
            if child:
                walk(child, here)

    walk(atm.folder_tree(folder_id), "")
    return plans


def _cache_file(plan_id: int) -> Path:
    return CACHE_DIR / f"{plan_id}.json"


def _is_fresh(record: dict) -> bool:
    if (record.get("status") or "").lower() in FINAL_STATUSES and not record.get("error"):
        return True
    return time.time() - record.get("fetched", 0) < STALE_SECONDS and not record.get("error")


def _fetch_plan(plan: dict) -> dict:
    record = {"planId": plan["planId"], "name": plan["name"], "path": plan["path"], "fetched": time.time(), "entries": []}
    try:
        export = atm.export_plan(plan["planId"])
        record["status"] = export.get("Status")
        record["owner"] = export.get("Owner")
        record["release"] = export.get("ReleaseNumber")
        for task in export.get("TestPlanTaskList") or []:
            for group in task.get("UserGroup") or []:
                for cfg in group.get("Config") or []:
                    for tc in cfg.get("TC") or []:
                        record["entries"].append({"tc": int(tc["Id"]), "cfgId": str(cfg.get("Id")), "cfg": cfg.get("Name"),
                                                  "assignedTo": group.get("AssignedTo")})
    except atm.AtmError as err:
        record["error"] = f"{err.status} {err.message}"[:200]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_file(plan["planId"]).write_text(json.dumps(record), encoding="utf-8")
    return record


def scope_info(folder_id) -> dict:
    """How many plans a scan of folder_id covers and how many still have to be read from ATM2."""
    plans = flatten_tree(folder_id)
    uncached = 0
    for plan in plans:
        path = _cache_file(plan["planId"])
        try:
            record = json.loads(path.read_text("utf-8")) if path.exists() else None
        except (OSError, ValueError):
            record = None
        if not record or not _is_fresh(record):
            uncached += 1
    return {"plans": len(plans), "uncached": uncached, "estimateSeconds": int(uncached / 1.5)}


def scan_folder(folder_id, progress) -> dict:
    """Make sure every plan under folder_id is in the local cache. progress(done, total, message)."""
    plans = flatten_tree(folder_id)
    total = len(plans)
    todo = []
    for plan in plans:
        path = _cache_file(plan["planId"])
        try:
            record = json.loads(path.read_text("utf-8")) if path.exists() else None
        except (OSError, ValueError):
            record = None
        if not record or not _is_fresh(record):
            todo.append(plan)
    progress(total - len(todo), total, f"{total} plans in folder, {len(todo)} to fetch")
    done = total - len(todo)
    errors = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for record in pool.map(_fetch_plan, todo):
            done += 1
            errors += 1 if record.get("error") else 0
            progress(done, total, f"Fetched {done}/{total} plans" + (f" ({errors} errors)" if errors else ""))
    return {"plans": total, "fetched": len(todo), "errors": errors}


def load_index(folder_id) -> dict[int, list[dict]]:
    """tc id -> occurrences from cached plans that are in folder_id's tree."""
    wanted = {p["planId"]: p for p in flatten_tree(folder_id)}
    index: dict[int, list[dict]] = {}
    for plan_id, plan in wanted.items():
        try:
            record = json.loads(_cache_file(plan_id).read_text("utf-8"))
        except (OSError, ValueError):
            continue
        for entry in record.get("entries", []):
            index.setdefault(entry["tc"], []).append({
                "planId": plan_id, "planName": record.get("name") or plan["name"], "path": plan["path"],
                "status": record.get("status") or "", "cfgId": entry["cfgId"], "cfg": entry["cfg"],
            })
    return index


# ----------------------------------------------------------------------------- Excel filters
def _col(row: dict, *keywords) -> str:
    for key, value in row.items():
        if all(k in key.lower() for k in keywords):
            return str(value or "")
    return ""


def _row_allows(row: dict, cfg) -> bool:
    if not isinstance(cfg, dict):
        return True
    bios_text = _col(row, "bios", "type").lower()
    wanted = set()
    if "ami" in bios_text:
        wanted.add("ami bios")
    if "edk" in bios_text:
        wanted.add("edkii bios")
    have = str(cfg.get("BIOS Type", "")).lower()
    if wanted and have and have not in wanted:
        return False
    if "full" in _col(row, "memory", "config").lower():
        mem = str(cfg.get("Memory Configuration", ""))
        if mem and mem.lower() != "fully populated":
            return False
    platforms = _col(row, "platform").upper()
    plat = str(cfg.get("Platform(s)", "")).upper()
    if platforms and plat.endswith("-1P") and "1P" not in platforms:
        return False
    if platforms and plat.endswith("-2P") and "2P" not in platforms:
        return False
    return True


def _passes(rows: list[dict], cfg, use_filter: bool) -> bool:
    return (not use_filter) or any(_row_allows(r, cfg) for r in rows)


# ----------------------------------------------------------------------------- platform family (SCENARIOS.md S-010)
# A plan made for one product may only use configurations whose platform belongs to that product.
PLATFORM_FAMILIES = {"Turin": ("volcano", "purico", "chalupa", "galena"), "Sorano": ("shale", "cinnabar", "sunstone")}
AMI_ONLY_FAMILIES = {"Sorano"}


def detect_family(*texts) -> str | None:
    """Product named in the given texts (file name, project path, sheet cells ...), by product or platform name:
    'Turin' or 'Sorano'; None if neither or both appear."""
    blob = " ".join(str(t or "") for t in texts).lower()
    found = [name for name, platforms in PLATFORM_FAMILIES.items() if name.lower() in blob or any(p in blob for p in platforms)]
    return found[0] if len(found) == 1 else None


def detect_family_from_rows(rows) -> str | None:
    """Product named anywhere in the sheet rows (platforms, silicon, comments); None if unclear."""
    return detect_family(*(v for row in rows or [] if isinstance(row, dict) for v in row.values() if isinstance(v, str)))


def _platform_text(cfg) -> str:
    if isinstance(cfg, dict):
        return " ".join(str(v) for k, v in cfg.items() if "platform" in str(k).lower()).lower()
    return str(cfg or "").lower()


def cfg_in_family(cfg, family) -> bool:
    """True if the configuration's platform belongs to the family. Without a family every configuration is allowed.
    Sorano has no EDKII BIOS (SCENARIOS.md S-011), so a Sorano plan never takes an EDKII configuration."""
    if family not in PLATFORM_FAMILIES:
        return True
    if family in AMI_ONLY_FAMILIES and isinstance(cfg, dict) and any(
            "bios type" in str(k).lower() and "edk" in str(v).lower() for k, v in cfg.items()):
        return False
    text = _platform_text(cfg)
    mine = any(p in text for p in PLATFORM_FAMILIES[family])
    other = any(p in text for name, names in PLATFORM_FAMILIES.items() if name != family for p in names)
    return mine and not other


# ----------------------------------------------------------------------------- generated configurations
# SCENARIOS.md S-013 (Sorano from Turin), S-014 (configurations that do not exist yet), S-017 (LTPC power cycles).
SORANO_PLATFORMS = tuple(p.title() for p in PLATFORM_FAMILIES["Sorano"])
BASIC_SORANO = {"BIOS Type": "AMI BIOS", "Silicon Version": "Turin C1"}
LOOPS_CATEGORIES = ("ltpc",)
_CYCLES_BEFORE = re.compile(r"(?<![\w.])(\d[\d,]*)\s*(?:power\s*-?\s*cycl\w*|cycles?|loops?|reboots?)\b", re.I)
_CYCLES_AFTER = re.compile(r"\b(?:cycles?|loops?)\s*[:=]\s*(\d[\d,]*)", re.I)


def _cycles_in(text) -> int | None:
    for rx in (_CYCLES_BEFORE, _CYCLES_AFTER):
        m = rx.search(str(text or ""))
        if m and int(m.group(1).replace(",", "")) > 0:
            return int(m.group(1).replace(",", ""))
    return None


def is_loops_category(category) -> bool:
    return " ".join(str(category or "").lower().split()) in LOOPS_CATEGORIES


def cycles_from_rows(rows) -> dict | None:
    """Number of power cycles the sheet states for a test case: in the test case name first, then in the other cells of the row.
    Returns {n, where, conflict} or None. If a column gives a different number than the name, the name wins and 'conflict' says so."""
    found = None
    for row in rows or []:
        n = _cycles_in(row.get("Test Case"))
        if n:
            found = {"n": n, "where": "the test case name"}
            break
    others = []
    for row in rows or []:
        for key, value in row.items():
            if key in ("Test Case", "Test Case ID", "_row", "Priority"):
                continue
            n = _cycles_in(value)
            if n:
                others.append({"n": n, "where": f"the '{key}' column"})
    if found:
        clash = [o for o in others if o["n"] != found["n"]]
        return {**found, "conflict": clash[0] if clash else None}
    return {**others[0], "conflict": None} if others else None


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True)


def _changes(old, new) -> str:
    old = old if isinstance(old, dict) else {}
    parts = []
    for key in sorted(set(old) | set(new)):
        if old.get(key) == new.get(key):
            continue
        if key not in old:
            parts.append(f"{key} added: {new[key]}")
        elif key not in new:
            parts.append(f"{key} removed")
        else:
            parts.append(f"{key}: {old[key]} -> {new[key]}")
    return "; ".join(parts)


def sorano_base(cfg) -> dict:
    """A configuration without its platform, made fit for Sorano: no OPN, AMI BIOS only, Silicon Version Turin C1."""
    base = {k: v for k, v in (cfg if isinstance(cfg, dict) else {}).items() if k not in ("OPN", "CPU-OPN", "Platform(s)")}
    if "edk" in str(base.get("BIOS Type", "")).lower():
        base["BIOS Type"] = "AMI BIOS"
    base["Silicon Version"] = "Turin C1"
    return base


def _sorano_entries(sources: list[dict], rr: list[int], plan_id, plan_name, path) -> list[dict]:
    """Sorano versions of the source configurations; platforms are handed out in turn so their use stays even."""
    entries, seen = [], set()
    for src in sources:
        base = sorano_base(src)
        if _canon(base) in seen:
            continue
        seen.add(_canon(base))
        cfg = {**base, "Platform(s)": SORANO_PLATFORMS[rr[0] % len(SORANO_PLATFORMS)]}
        rr[0] += 1
        entries.append({"id": None, "cfg": cfg, "planId": plan_id, "planName": plan_name, "path": path, "selected": True,
                        "generated": True, "changes": _changes(src, cfg)})
    return entries


def _sorano_fallback(occ_all: list[dict], rr: list[int]) -> tuple[list[dict], str]:
    """S-013: a Sorano test case with no Sorano configuration in history. Take the configuration of the newest finished plan
    (Turin platforms first), else of the newest In Progress plan, and make it a Sorano one; with no history at all use the
    basic Sorano configuration."""
    finished = [o for o in occ_all if o["status"].lower() in FINAL_STATUSES]
    turin = [o for o in finished if cfg_in_family(o["cfg"], "Turin")]
    in_progress = [o for o in occ_all if o["status"].lower() == "in progress"]
    pool, label = (turin, "the newest finished Turin plan") if turin else (
        (finished, "the newest finished plan") if finished else (in_progress, "the newest In Progress plan"))
    if not pool:
        cfg = {**BASIC_SORANO, "Platform(s)": SORANO_PLATFORMS[rr[0] % len(SORANO_PLATFORMS)]}
        rr[0] += 1
        return ([{"id": None, "cfg": cfg, "planId": None, "planName": "", "path": "", "selected": True, "generated": True,
                  "changes": "basic Sorano configuration (no history)"}],
                "No history for this test case: the basic Sorano configuration (AMI BIOS, Turin C1) is used")
    newest = max(o["planId"] for o in pool)
    top = [o for o in pool if o["planId"] == newest]
    entries = _sorano_entries([o["cfg"] for o in {o["cfgId"]: o for o in top}.values()], rr, newest, top[0]["planName"], top[0]["path"])
    return entries, f"No Sorano configuration in history: copied from {label} ({newest}) and changed for Sorano"


# ----------------------------------------------------------------------------- every combination for Turin (S-018)
TURIN_CLASS = {"galena": "1P", "purico": "1P", "volcano": "2P", "chalupa": "2P"}
TURIN_PLATFORMS = {"1P": ("Purico-1P", "Galena-1P"), "2P": ("Volcano-2P", "Chalupa-2P")}
COMBINATIONS = [("1P", "AMI"), ("1P", "EDKII"), ("2P", "AMI"), ("2P", "EDKII")]
BIOS_VALUE = {"AMI": "AMI BIOS", "EDKII": "EDKII BIOS"}


def platform_class(cfg) -> str | None:
    text = _platform_text(cfg)
    return next((cls for name, cls in TURIN_CLASS.items() if name in text), None)


def bios_class(cfg) -> str | None:
    value = str((cfg if isinstance(cfg, dict) else {}).get("BIOS Type", "")).lower()
    return "AMI" if "ami" in value else "EDKII" if "edk" in value else None


def _turin_combinations(occ: list[dict], rotation: dict[str, int]) -> tuple[list[dict], str]:
    """S-018: one configuration (or the newest plan's configurations) for each of 1P/2P x AMI/EDKII. A missing combination is made
    from the nearest configuration of the test case (same platform class first, then same BIOS, then any), and from the basic
    Turin configuration when the test case has no Turin history."""
    by_combo: dict[tuple, list[dict]] = {}
    for o in occ:
        by_combo.setdefault((platform_class(o["cfg"]), bios_class(o["cfg"])), []).append(o)
    entries, seen, made, found = [], set(), 0, 0
    for combo in COMBINATIONS:
        label = f"{combo[0]}/{combo[1]}"
        group = by_combo.get(combo)
        if group:
            newest = max(o["planId"] for o in group)
            for o in {o["cfgId"]: o for o in group if o["planId"] == newest}.values():
                if _canon(o["cfg"]) not in seen:
                    seen.add(_canon(o["cfg"]))
                    entries.append({"id": o["cfgId"], "cfg": o["cfg"], "planId": o["planId"], "planName": o["planName"], "path": o["path"],
                                    "selected": True, "combo": label})
                    found += 1
            continue
        cls, bios = combo
        pool = ([o for o in occ if platform_class(o["cfg"]) == cls] or [o for o in occ if bios_class(o["cfg"]) == bios] or occ)
        base = max(pool, key=lambda o: o["planId"]) if pool else None
        cfg = dict(base["cfg"]) if base and isinstance(base["cfg"], dict) else {"Silicon Version": "Turin C1"}
        cfg["BIOS Type"] = BIOS_VALUE[bios]
        if platform_class(cfg) != cls:
            names = TURIN_PLATFORMS[cls]
            cfg["Platform(s)"] = names[rotation[label] % len(names)]
            rotation[label] += 1
        if _canon(cfg) in seen:
            continue
        seen.add(_canon(cfg))
        entries.append({"id": None, "cfg": cfg, "planId": base["planId"] if base else None, "planName": base["planName"] if base else "",
                        "path": base["path"] if base else "", "selected": True, "generated": True, "combo": label,
                        "changes": _changes(base["cfg"], cfg) if base else "basic Turin configuration (no history)"})
        made += 1
    return entries, f"Every combination of 1P/2P and AMI/EDKII: {found} configuration(s) from history, {made} made by the tool"


def _apply_loops(entries: list[dict], n: int) -> None:
    """S-017: give every configuration the sheet's number of power cycles; a changed configuration needs a new id."""
    target = f"{n} Powercycling Loops"
    for entry in entries:
        cfg = entry["cfg"] if isinstance(entry["cfg"], dict) else {}
        if cfg.get("Powercycling_Loops") == target:
            continue
        entry["cfg"] = {**cfg, "Powercycling_Loops": target}
        entry["id"] = None
        entry["generated"] = True
        change = f"Powercycling_Loops: {cfg.get('Powercycling_Loops', 'none')} -> {target}"
        entry["changes"] = f"{entry['changes']}; {change}" if entry.get("changes") else change


# ----------------------------------------------------------------------------- proposal
def propose(rows: list[dict], category_col: str, strategy: str, path_filter: str, use_excel_filter: bool, folder_id,
            family: str | None = None, all_combinations: bool = False) -> list[dict]:
    family = family if family in PLATFORM_FAMILIES else None
    turin_rotation = {f"{c}/{b}": 0 for c, b in COMBINATIONS}
    index = load_index(folder_id)
    by_category: dict[str, dict[int, list[dict]]] = {}
    spellings: dict[str, dict[str, int]] = {}
    for row in rows:
        raw = (row.get(category_col) or "Unnamed").strip() or "Unnamed"
        key = " ".join(raw.lower().split())          # "LTPC" and "LTPc" are one plan (SCENARIOS.md S-012)
        spellings.setdefault(key, {}).setdefault(raw, 0)
        spellings[key][raw] += 1
        by_category.setdefault(key, {}).setdefault(int(row["Test Case ID"]), []).append(row)

    plans = []
    rotation = [0]                                   # hands out the Sorano platforms in turn (S-013)
    for key, tcs in by_category.items():
        category = max(spellings[key], key=spellings[key].get)
        loops_rule = is_loops_category(category)
        items = []
        for tc_id, excel_rows in tcs.items():
            all_occ = [o for o in index.get(tc_id, []) if o["status"].lower() in FINAL_STATUSES or o["status"].lower() == "in progress"]
            if path_filter:
                all_occ = [o for o in all_occ if path_filter.lower() in o["path"].lower()]
            occ = [o for o in all_occ if o["status"].lower() in FINAL_STATUSES]
            other_platforms = False
            if family:
                in_family = [o for o in occ if cfg_in_family(o["cfg"], family)]
                other_platforms = bool(occ) and not in_family
                occ = in_family
            cycles = cycles_from_rows(excel_rows) if loops_rule else None
            if cycles:      # S-017: prefer history that already has the sheet's number of power cycles
                target = f"{cycles['n']} Powercycling Loops"
                exact = [o for o in occ if isinstance(o["cfg"], dict) and o["cfg"].get("Powercycling_Loops") == target]
                occ = exact or occ
            note = ""
            chosen: list[dict] = []
            if other_platforms:
                note = (f"Prior plans used this test case only on platforms outside {family} "
                        f"({', '.join(p.title() for p in PLATFORM_FAMILIES[family])})"
                        + (" or on EDKII BIOS, which this product does not have" if family in AMI_ONLY_FAMILIES else ""))
            elif not occ:
                note = "No finished prior plan contains this test case" + (" (with the path filter)" if path_filter else "")
            elif strategy == "all":
                seen = {}
                for o in sorted(occ, key=lambda x: -x["planId"]):
                    if o["cfgId"] not in seen and _passes(excel_rows, o["cfg"], use_excel_filter):
                        seen[o["cfgId"]] = o
                chosen = list(seen.values())
            else:  # newest finished plan that has at least one acceptable config
                for plan_id in sorted({o["planId"] for o in occ}, reverse=True):
                    group = [o for o in occ if o["planId"] == plan_id and _passes(excel_rows, o["cfg"], use_excel_filter)]
                    if group:
                        chosen = list({o["cfgId"]: o for o in group}.values())
                        break
            if occ and not chosen:
                note = "Prior configurations exist but none match the Excel BIOS/memory/platform columns"
            entries = [{"id": o["cfgId"], "cfg": o["cfg"], "planId": o["planId"], "planName": o["planName"],
                        "path": o["path"], "selected": True} for o in chosen]
            if all_combinations and family == "Turin":   # S-018: every combination of 1P/2P and AMI/EDKII
                entries, note = _turin_combinations(occ, turin_rotation)
            if family == "Sorano" and not occ:          # S-013: never leave a Sorano test case out
                entries, note = _sorano_fallback(all_occ, rotation)
            if loops_rule:
                if cycles:
                    _apply_loops(entries, cycles["n"])
                    if cycles["conflict"]:
                        note = (note + "; " if note else "") + (f"The sheet also says {cycles['conflict']['n']} cycles in "
                                                               f"{cycles['conflict']['where']}; the test case name wins")
                elif any(isinstance(e["cfg"], dict) and "Powercycling_Loops" in e["cfg"] for e in entries):
                    note = (note + "; " if note else "") + "The sheet gives no number of power cycles: Powercycling_Loops taken from history"
            status = _col(excel_rows[0], "status").strip()
            if status and status.lower() != "released":      # S-019: ATM2 silently leaves Draft test cases out of a created plan
                note = (note + "; " if note else "") + f"Test case status is {status}: ATM2 leaves it out of the plan until it is Released"
            items.append({"id": tc_id, "name": excel_rows[0].get("Test Case", ""), "excelRows": excel_rows, "note": note,
                          "configs": entries})
        plans.append({"name": category, "testCases": items, **({"family": family} if family else {})})
    return plans


# ----------------------------------------------------------------------------- payload / create
def _cfg_key(cfg: dict) -> str:
    return str(cfg["id"]) if cfg.get("id") else "new:" + _canon(cfg["cfg"])


def build_payload(plan: dict, owner: str, target_folder, sub_folder: str, source_file: str, source_folder) -> dict:
    cfg_order: list[str] = []
    cfg_names: dict[str, object] = {}
    cfg_tcs: dict[str, list[int]] = {}
    for tc in plan["testCases"]:
        for cfg in tc["configs"]:
            if not cfg.get("selected"):
                continue
            cid = _cfg_key(cfg)
            if cid not in cfg_names:
                cfg_order.append(cid)
                cfg_names[cid] = cfg["cfg"]
                cfg_tcs[cid] = []
            if int(tc["id"]) not in cfg_tcs[cid]:
                cfg_tcs[cid].append(int(tc["id"]))
    configs = [{"Id": None if cid.startswith("new:") else cid, "Name": cfg_names[cid], "Order": 0,
                "TC": [{"Id": t, "Order": 0, "TestVersionNumber": 0, "TaskGroup": None, "Comment": None, "Notes": None}
                       for t in cfg_tcs[cid]]} for cid in cfg_order]
    payload = {
        "Name": plan["name"],
        "Owner": owner,
        "Description": plan.get("description") or
                       f"Generated from {source_file}. Configurations copied from prior plans under folder {source_folder}.",
        "TestPlanSubType": "StandAloneTestPlan",
        "TestPlanType": "Manual",
        "SpaceId": int(atm.space()),
        "Status": "Drafted",
        "FolderId": int(target_folder),
        "TestPlanTaskList": [{"TestStationConfigurationConstraint": None,
                              "UserGroup": [{"AssignedTo": owner, "Config": configs}]}],
    }
    if sub_folder:
        payload["SubFolderPath"] = sub_folder
    return payload


def task_count(payload: dict) -> int:
    return sum(len(c["TC"]) for t in payload["TestPlanTaskList"] for g in t["UserGroup"] for c in g["Config"])


_CFG_CACHE: dict = {}       # (space, platform) -> (time, {canonical name: lowest id})
CFG_CACHE_SECONDS = 600


def lookup_config_ids(names: list[dict]) -> dict[str, str]:
    """Ids of the ATM2 test configurations (the ones plans use) whose name is exactly one of `names` (S-014).
    Reads ATM2's configuration search per platform (a few requests, cached for ten minutes)."""
    wanted = {_canon(n) for n in names if isinstance(n, dict)}
    result: dict[str, str] = {}
    space = atm.space()
    for platform in sorted({str(n.get("Platform(s)")) for n in names if isinstance(n, dict) and n.get("Platform(s)")}):
        cached = _CFG_CACHE.get((space, platform))
        if not cached or time.time() - cached[0] > CFG_CACHE_SECONDS:
            found: dict[str, str] = {}
            for page in range(1, 31):
                size = 200
                body = {"PageNumber": page, "PageSize": size, "StartRow": (page - 1) * size, "EndRow": page * size, "GroupItems": "",
                        "Timezone": "UTC", "GroupColumns": [], "GroupKeys": [], "SortModel": [],
                        "Request": {"Name": platform, "Type": 1}}       # Type 1 = the test configurations that plans use
                reply = atm.api("POST", f"/spaces/{space}/Configurations/filter", body, timeout=120) or {}
                entities = reply.get("Entities") or []
                for entity in entities:
                    try:
                        name = json.loads(entity["Name"]) if isinstance(entity["Name"], str) else entity["Name"]
                    except ValueError:
                        continue
                    key = _canon(name)
                    if key not in found or int(entity["Id"]) < int(found[key]):
                        found[key] = str(entity["Id"])
                if len(entities) < size:
                    break
            cached = (time.time(), found)
            _CFG_CACHE[(space, platform)] = cached
        result.update({k: v for k, v in cached[1].items() if k in wanted})
    return result


def resolve_configs(plans: list[dict], known: dict[str, str] | None = None) -> dict:
    """Give the selected configurations that have no id the id of an existing ATM2 configuration with exactly the same name.
    What is left without an id is created by ATM2 when the plan is created. `known` maps canonical names to ids and is
    shared by all plans of one run, so a configuration is created once."""
    known = known if known is not None else {}
    pending = [c for p in plans for t in p["testCases"] for c in t["configs"]
               if c.get("selected") and not c.get("id") and isinstance(c.get("cfg"), dict)]
    unknown = [c["cfg"] for c in pending if _canon(c["cfg"]) not in known]
    if unknown:
        known.update(lookup_config_ids(unknown))
    resolved = 0
    for c in pending:
        cid = known.get(_canon(c["cfg"]))
        if cid:
            c["id"] = cid
            resolved += 1
    return {"resolved": resolved, "new": len(pending) - resolved}


def remember_created_configs(plan_id, known: dict[str, str]) -> None:
    """After a plan was created read it back so configurations ATM2 just made are reused by the next plans."""
    export = atm.export_plan(int(plan_id))
    for task in export.get("TestPlanTaskList") or []:
        for group in task.get("UserGroup") or []:
            for cfg in group.get("Config") or []:
                if isinstance(cfg.get("Name"), dict) and cfg.get("Id"):
                    known.setdefault(_canon(cfg["Name"]), str(cfg["Id"]))


def count_new_configs(plans: list[dict]) -> int:
    return len({_canon(c["cfg"]) for p in plans for t in p["testCases"] for c in t["configs"] if c.get("selected") and not c.get("id")})


def configs_from_plan(plan_id, tc_ids, family: str | None = None, rotation_start: int = 0) -> dict:
    """Read one ATM2 plan chosen by the engineer and return, per requested test case, the configurations that plan used.

    Used to fill test cases that no finished plan in the scanned folder contained. The plan is read live (not cached, so it
    never enters the scan history). For a Sorano plan the Turin (or platform-less) configurations of that plan are changed
    for Sorano (S-013). Raises atm.AtmError if ATM2 refuses; ValueError for a bad plan id.
    """
    plan_id = int(plan_id)
    wanted = {int(t) for t in tc_ids}
    export = atm.export_plan(plan_id)
    plan_name = export.get("Name") or str(plan_id)
    found: dict[int, list[dict]] = {t: [] for t in wanted}
    rotation = [int(rotation_start)]
    for task in export.get("TestPlanTaskList") or []:
        for group in task.get("UserGroup") or []:
            for cfg in group.get("Config") or []:
                name = cfg.get("Name")
                for tc in cfg.get("TC") or []:
                    tc_id = int(tc["Id"])
                    if tc_id not in wanted:
                        continue
                    if cfg_in_family(name, family):
                        if not any(c["id"] == str(cfg.get("Id")) for c in found[tc_id]):
                            found[tc_id].append({"id": str(cfg.get("Id")), "cfg": name, "planId": plan_id, "planName": plan_name,
                                                 "path": "chosen by the engineer", "selected": True})
                    elif family == "Sorano" and (cfg_in_family(name, "Turin") or not _platform_text(name).strip()):
                        have = {_canon(sorano_base(c["cfg"])) for c in found[tc_id]}
                        if _canon(sorano_base(name)) not in {h for h in have}:
                            found[tc_id] += _sorano_entries([name], rotation, plan_id, plan_name, "chosen by the engineer")
    return {"planId": plan_id, "planName": export.get("Name") or "", "status": export.get("Status") or "",
            "found": {str(t): c for t, c in found.items() if c}, "notFound": sorted(t for t, c in found.items() if not c)}


def existing_names(target_folder, sub_folder: str) -> set[str]:
    """Names of plans already in target_folder/sub_folder (used to prevent duplicates)."""
    tree = atm.folder_tree(target_folder)
    node = tree
    for part in [p for p in (sub_folder or "").split("/") if p]:
        node = next((c for c in node.get("children") or [] if c and c.get("type") != "testPlan" and c.get("text") == part), None)
        if node is None:
            return set()
    return {c["text"] for c in node.get("children") or [] if c and c.get("type") == "testPlan"}
