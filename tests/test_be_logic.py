"""Backend unit tests, part 2: ATM2 tree, scanning/planning, retrieval, chat/assistant logic."""
from __future__ import annotations

import json
import time

import assistant
import atm
import atmtree
import chat
import llm
import planner
import rag
import fixtures as F
from fixtures import fx, sheet_rows
from harness import add_case, test
from test_be_core import eq, raises


def _noop(*a):
    return None


def _rows(*tc_ids, category="DDR", **extra):
    return [{"IP Domain Category": category, "Test Case": f"TC {t}", "Test Case ID": str(t), "_row": i + 2, **extra} for i, t in enumerate(tc_ids)]


def _plan_by_tc(plans, name, tc):
    plan = next(p for p in plans if p["name"] == name)
    return next(t for t in plan["testCases"] if t["id"] == tc)


def _selected(item):
    return sorted(c["id"] for c in item["configs"] if c["selected"])


# =============================================================================== ATM2 tree
A = "BE-TRE"


@test(A, "refresh() caches the flat tree and reports counts")
def _():
    stats = atmtree.refresh()
    eq(stats, {"nodes": len(F.NODES), "plans": 13})
    assert atmtree.available() and isinstance(atmtree.fetched_at(), float)


@test(A, "projects() lists the sub-folders of the superset with plan and folder counts")
def _():
    projects = {p["name"]: p for p in atmtree.projects(F.SUPERSET)}
    eq(sorted(projects), ["Stones-Genoa", "Turin", "Venice"], "empty project must be hidden;")
    eq((projects["Turin"]["plans"], projects["Turin"]["folders"]), (7, 3))
    eq((projects["Venice"]["plans"], projects["Venice"]["folders"]), (3, 3))
    eq(projects["Turin"]["top"], [{"name": "PI-2026", "plans": 7}])


@test(A, "projects() are sorted case-insensitively", "io")
def _():
    eq([p["name"] for p in atmtree.projects(F.SUPERSET)], ["Stones-Genoa", "Turin", "Venice"])


def _path_case(plan_id, expected):
    def run():
        eq(atmtree.plan_path(plan_id, F.SUPERSET), expected)
    return run


for _pid, _exp in [(F.P_QPATCH3, "Turin/PI-2026/Patch Testing"), (F.P_RC, "Turin/PI-2026/RC"), (F.V_TPL, "Venice/Template"),
                   (F.G_SMOKE, "Stones-Genoa/Release"), (123456, None)]:
    add_case(A, f"plan_path({_pid}) -> {_exp!r}", _path_case(_pid, _exp))


@test(A, "plan_name() returns the plan name or None", "io")
def _():
    eq((atmtree.plan_name(F.P_QUICK), atmtree.plan_name(1)), ("Quicklook", None))


@test(A, "project_of_folder() resolves nested folders", "io")
def _():
    eq((atmtree.project_of_folder(102, F.SUPERSET), atmtree.project_of_folder(202, F.SUPERSET), atmtree.project_of_folder(F.SUPERSET, F.SUPERSET)),
       ("Turin", "Venice", ""))


@test(A, "a folder outside the superset has no project", "robustness")
def _():
    eq(atmtree.project_of_folder(999, F.SUPERSET), "")


@test(A, "plans_under() returns plans with paths relative to the superset")
def _():
    plans = atmtree.plans_under(102, F.SUPERSET)
    eq(sorted(p["planId"] for p in plans), [F.P_QUICK, F.P_QPATCH3, F.P_MEMEYE, F.P_INPROG, F.P_DRAFT, F.P_BROKEN])
    assert all(p["path"] == "Turin/PI-2026/Patch Testing" for p in plans)
    eq(len(atmtree.plans_under(F.SUPERSET, F.SUPERSET)), 11)
    eq(len(atmtree.all_plans(F.SUPERSET)), 11)


@test(A, "plans_under() of an empty or unknown folder is empty", "robustness")
def _():
    eq((atmtree.plans_under(400, F.SUPERSET), atmtree.plans_under(424242, F.SUPERSET)), ([], []))


@test(A, "folders_overview() respects the depth limit")
def _():
    eq(len(atmtree.folders_overview(F.SUPERSET, depth=1)), 4)
    eq(len(atmtree.folders_overview(F.SUPERSET, depth=3)), 11)
    first = atmtree.folders_overview(F.SUPERSET, depth=1)[0]
    assert {"id", "path", "plans", "subfolders", "subfolderCount"} <= set(first)


@test(A, "folder_counts() counts plans and folders below a node", "io")
def _():
    eq(atmtree.folder_counts(100), (7, 3))


_NAMES = ["Stones-Genoa", "Turin", "Venice", "Turin-PI_Auto-trigger"]


def _detect(text, must_include, must_exclude=(), names=_NAMES):
    def run():
        got = atmtree.detect_projects(text, names)
        for m in must_include:
            assert m in got, f"{m} missing from {got}"
        for m in must_exclude:
            assert m not in got, f"{m} should not be in {got}"
        if not must_include:
            eq(got, [])
    return run


for _text, _inc, _exc in [
    ("Which Quicklook plans exist for Venice?", ["Venice"], ["Turin"]),
    ("TurinPI-100B_Scoping_Patch3.xlsx", ["Turin"], ["Venice"]),
    ("genoa configs", ["Stones-Genoa"], ["Turin"]),
    ("stones genoa", ["Stones-Genoa"], []),
    ("TURIN", ["Turin"], []),
    ("compare venice and turin", ["Venice", "Turin"], ["Stones-Genoa"]),
    ("hello world", [], []),
    ("", [], []),
    ("the plan for all tests", [], []),
    ("Venezia", [], []),
]:
    add_case(A, f"detect_projects({_text!r})", _detect(_text, _inc, _exc))


@test(A, "detect_projects with no project names returns nothing", "io")
def _():
    eq(atmtree.detect_projects("turin", []), [])


@test(A, "an empty ATM2 tree is handled (no projects, no crash)", "robustness")
def _():
    old = atm.api
    atm.api = lambda *a, **k: []
    try:
        eq(atmtree.refresh(), {"nodes": 0, "plans": 0})
        eq((atmtree.projects(F.SUPERSET), atmtree.all_plans(F.SUPERSET)), ([], []))
    finally:
        atm.api = old
        fx.build()


@test(A, "a corrupt tree cache is reported as unavailable", "robustness")
def _():
    atmtree.CACHE_FILE.write_text("{broken", encoding="utf-8")
    atmtree._state["mtime"] = None
    try:
        eq(atmtree.available(), False)
    finally:
        fx.build()


@test(A, "a cycle in the parent chain cannot hang path resolution", "robustness")
def _():
    atmtree.CACHE_FILE.write_text(json.dumps({"fetched": 1, "space": "108", "nodes": [
        [1, 2, "A", "Folder", None], [2, 1, "B", "Folder", None], [3, 2, "P", F.PLAN, 777777]]}), encoding="utf-8")
    atmtree._state["mtime"] = None
    started = time.time()
    try:
        atmtree.plan_path(777777, 999)
        assert time.time() - started < 2
    finally:
        fx.build()


@test(A, "refresh() tolerates nodes with missing parent and name fields", "robustness")
def _():
    old = atm.api
    atm.api = lambda *a, **k: [{"id": 5, "text": "Root"}, {"id": 6, "parent": 5, "name": "Named", "type": F.PLAN, "entityId": 424242}]
    try:
        eq(atmtree.refresh()["plans"], 1)
        eq(atmtree.plan_name(424242), "Named")
    finally:
        atm.api = old
        fx.build()


# =============================================================================== scanning / planning
A = "BE-PLN"


@test(A, "flatten_tree() uses the cached tree and returns paths")
def _():
    plans = planner.flatten_tree(102)
    eq(len(plans), 6)
    eq(plans[0]["path"], "Turin/PI-2026/Patch Testing")


@test(A, "flatten_tree() falls back to the folder endpoint when no tree is cached", "robustness")
def _():
    fx.wipe_caches()
    try:
        plans = planner.flatten_tree(555)
        eq(sorted((p["planId"], p["path"]) for p in plans), [(1, "GeneratedTP"), (2, "GeneratedTP/SubA")])
    finally:
        fx.build()


@test(A, "scope_info() counts plans and the ones still to read")
def _():
    eq(planner.scope_info(102), {"plans": 6, "uncached": 1, "estimateSeconds": 0})
    s = planner.scope_info(100)
    eq((s["plans"], s["uncached"]), (7, 2))
    eq(planner.scope_info(F.SUPERSET)["uncached"], 6, "whole superset: 11 plans, 5 cached;")


@test(A, "scan_folder() reads every plan and reports errors")
def _():
    fx.build(scan=False)
    r = planner.scan_folder(102, _noop)
    eq(r, {"plans": 6, "fetched": 6, "errors": 1})
    eq(len(list(planner.CACHE_DIR.glob("*.json"))), 6)


@test(A, "a second scan reads only the failed plan again (finished plans are cached for good)")
def _():
    fx.calls.clear()
    r = planner.scan_folder(102, _noop)
    exports = [c for c in fx.calls if "ExportTestPlan" in c[1]]
    eq((r["fetched"], len(exports)), (1, 1))
    assert str(F.P_BROKEN) in exports[0][1]


@test(A, "unfinished plans are re-read after the staleness window", "robustness")
def _():
    path = planner.CACHE_DIR / f"{F.P_INPROG}.json"
    record = json.loads(path.read_text("utf-8"))
    record["fetched"] = time.time() - 7 * 3600
    path.write_text(json.dumps(record), encoding="utf-8")
    fx.calls.clear()
    planner.scan_folder(102, _noop)
    assert any(str(F.P_INPROG) in c[1] for c in fx.calls), "stale in-progress plan was not re-read"
    assert not any(str(F.P_QUICK) in c[1] for c in fx.calls), "finished plan must not be re-read"


@test(A, "scan_folder() reports progress up to the total", "io")
def _():
    seen = []
    planner.scan_folder(103, lambda d, t, m="": seen.append((d, t)))
    assert seen and seen[-1][0] == seen[-1][1], seen
    fx.build()


@test(A, "scan of a folder with no plans is harmless", "robustness")
def _():
    eq(planner.scan_folder(400, _noop), {"plans": 0, "fetched": 0, "errors": 0})


@test(A, "an ATM2 outage during a scan is recorded per plan, not raised", "robustness")
def _():
    fx.build(scan=False)
    fx.api_error = atm.AtmError(0, "offline")
    try:
        r = planner.scan_folder(102, _noop)
        eq(r["errors"], 6)
    finally:
        fx.build()


@test(A, "load_index() maps test case -> occurrences from cached plans")
def _():
    index = planner.load_index(102)
    occ = index[F.TC_DDR]
    eq(sorted((o["planId"], o["cfgId"]) for o in occ), [(F.P_QUICK, F.K1), (F.P_QUICK, F.K2), (F.P_QPATCH3, F.K3), (F.P_INPROG, F.K4)])


def _row_case(row, cfg, expected):
    def run():
        eq(planner._row_allows(row, cfg), expected)
    return run


for _label, _row, _cfg, _exp in [
    ("AMI row vs EDKII config", {"BIOS Type": "AMI BIOS"}, F.C3, False),
    ("AMI row vs AMI config", {"BIOS Type": "AMI BIOS"}, F.C1, True),
    ("AMI/EDKII row vs EDKII config", {"BIOS Type": "AMI BIOS / EDKII BIOS"}, F.C3, True),
    ("AMI/EDKII row vs AMI config", {"BIOS Type": "AMI BIOS / EDKII BIOS"}, F.C1, True),
    ("blank BIOS", {"BIOS Type": ""}, F.C3, True),
    ("unknown BIOS vendor", {"BIOS Type": "Insyde"}, F.C3, True),
    ("full-pop row vs 2 DPC", {"Memory Configuration": "Full-pop"}, F.C2, False),
    ("full-pop row vs Fully Populated", {"Memory Configuration": "Full-pop"}, F.C1, True),
    ("1P row vs 2P platform", {"Platforms": "1P"}, F.C1, False),
    ("2P row vs 1P platform", {"Platforms": "2P"}, F.C2, False),
    ("1P,2P row vs either", {"Platforms": "1P, 2P"}, F.C2, True),
    ("named platform containing 1P", {"Platforms": "Purico-1P"}, F.C2, True),
    ("config is not a dict", {"BIOS Type": "AMI BIOS"}, "free text", True),
    ("config lacks the keys", {"BIOS Type": "AMI BIOS", "Platforms": "1P"}, {"Other": "x"}, True),
    ("no filters at all", {}, F.C2, True),
]:
    add_case(A, f"Excel filter: {_label}", _row_case(_row, _cfg, _exp))


def _propose(rows, category="IP Domain Category", strategy="newest", path="", excel=False, folder=102):
    return planner.propose(rows, category, strategy, path, excel, folder)


@test(A, "propose(newest) picks the configs of the newest finished plan (in-progress plans are ignored)")
def _():
    item = _plan_by_tc(_propose(sheet_rows()), "DDR", F.TC_DDR)
    eq(_selected(item), [F.K3])
    eq(item["configs"][0]["planId"], F.P_QPATCH3)


@test(A, "propose(all) returns every distinct finished configuration, newest first")
def _():
    item = _plan_by_tc(_propose(sheet_rows(), strategy="all"), "DDR", F.TC_DDR)
    eq([c["id"] for c in item["configs"]], [F.K3, F.K1, F.K2])


@test(A, "a Closed plan counts as finished")
def _():
    eq(_selected(_plan_by_tc(_propose(sheet_rows()), "DDR", F.TC_MEMEYE)), [F.K1])


@test(A, "a Drafted plan does not count: test case seen only there gets a note", "io")
def _():
    rows = [r for r in sheet_rows() if r["Test Case ID"] == str(F.TC_PCIE)]
    item = _plan_by_tc(_propose(rows), "PCIe", F.TC_PCIE)
    eq(_selected(item), [F.K1], "drafted plan 305005 must be ignored;")


@test(A, "test case with no prior plan gets an explanatory note")
def _():
    item = _plan_by_tc(_propose(sheet_rows()), "PCIe", F.TC_NEW)
    eq(item["configs"], [])
    assert "No finished prior plan" in item["note"]


@test(A, "a wider scope (whole Turin) finds more plans", "io")
def _():
    rows = [r for r in sheet_rows() if r["Test Case ID"] == str(F.TC_PCIE)]
    fx.build()
    planner.scan_folder(100, _noop)
    try:
        eq(_selected(_plan_by_tc(_propose(rows, folder=100), "PCIe", F.TC_PCIE)), [F.K5])
    finally:
        fx.build()


@test(A, "path filter limits the plans considered", "io")
def _():
    fx.build()
    planner.scan_folder(100, _noop)
    try:
        plans = _propose(sheet_rows(), path="rc", folder=100)
        eq(_selected(_plan_by_tc(plans, "PCIe", F.TC_PCIE)), [F.K5])
        item = _plan_by_tc(plans, "DDR", F.TC_DDR)
        eq(item["configs"], [])
        assert "path filter" in item["note"]
    finally:
        fx.build()


@test(A, "Excel filter (BIOS + memory + platform) picks the best acceptable plan")
def _():
    item = _plan_by_tc(_propose(sheet_rows(), excel=True), "DDR", F.TC_DDR)
    eq(_selected(item), [F.K1], "AMI + Full-pop + Volcano-2P must skip the newer EDKII plan;")
    eq(item["configs"][0]["planId"], F.P_QUICK)


@test(A, "Excel filter 'AMI / EDKII' with 2P platform keeps the 2P config")
def _():
    eq(_selected(_plan_by_tc(_propose(sheet_rows(), excel=True), "DDR", F.TC_MEMEYE)), [F.K1])


@test(A, "when the Excel filter rejects everything the note says so")
def _():
    item = _plan_by_tc(_propose(sheet_rows(), excel=True), "PCIe", F.TC_PCIE)
    eq(item["configs"], [])
    assert "none match the Excel" in item["note"]


@test(A, "plans are grouped by the chosen category column", "io")
def _():
    plans = _propose(sheet_rows())
    eq(sorted((p["name"], len(p["testCases"])) for p in plans), [("DDR", 2), ("PCIe", 2)])


@test(A, "an empty category becomes 'Unnamed'", "io")
def _():
    rows = sheet_rows()
    rows[0]["IP Domain Category"] = "   "
    assert "Unnamed" in [p["name"] for p in _propose(rows)]


@test(A, "the same test case twice in one category is one item with two Excel rows", "io")
def _():
    rows = _rows(F.TC_DDR, F.TC_DDR)
    plans = _propose(rows)
    eq(len(plans[0]["testCases"]), 1)
    eq(len(plans[0]["testCases"][0]["excelRows"]), 2)


@test(A, "propose() with no rows gives no plans", "robustness")
def _():
    eq(_propose([]), [])


@test(A, "propose() fails clearly when a row has no numeric test case id", "robustness")
def _():
    raises(ValueError, _propose, [{"IP Domain Category": "x", "Test Case ID": "abc"}])


def _plan(sel_a=True, sel_b=False):
    return {"name": "P1", "testCases": [
        {"id": F.TC_DDR, "configs": [{"id": F.K1, "cfg": F.C1, "selected": sel_a}, {"id": F.K2, "cfg": F.C2, "selected": sel_b}]},
        {"id": F.TC_MEMEYE, "configs": [{"id": F.K1, "cfg": F.C1, "selected": True}]}]}


@test(A, "build_payload() has the ATM2 create-plan shape")
def _():
    p = planner.build_payload(_plan(), "tester", 812955, "", "sheet.xlsx", 102)
    eq((p["Name"], p["Owner"], p["Status"], p["TestPlanType"], p["TestPlanSubType"], p["FolderId"], p["SpaceId"]),
       ("P1", "tester", "Drafted", "Manual", "StandAloneTestPlan", 812955, 108))
    assert "SubFolderPath" not in p
    group = p["TestPlanTaskList"][0]["UserGroup"][0]
    eq(group["AssignedTo"], "tester")
    eq(len(group["Config"]), 1, "one shared config;")
    eq([t["Id"] for t in group["Config"][0]["TC"]], [F.TC_DDR, F.TC_MEMEYE])
    assert "sheet.xlsx" in p["Description"] and "102" in p["Description"]


@test(A, "build_payload() keeps unselected configs out and counts tasks", "io")
def _():
    p = planner.build_payload(_plan(sel_a=False, sel_b=True), "o", 1, "Sub/Dir", "f", 2)
    eq(planner.task_count(p), 2)
    eq(p["SubFolderPath"], "Sub/Dir")
    eq([c["Id"] for c in p["TestPlanTaskList"][0]["UserGroup"][0]["Config"]], [F.K2, F.K1])


@test(A, "build_payload() with nothing selected has zero tasks", "io")
def _():
    plan = {"name": "E", "testCases": [{"id": 1, "configs": [{"id": "x", "cfg": {}, "selected": False}]}]}
    p = planner.build_payload(plan, "o", 1, "", "f", 2)
    eq((planner.task_count(p), p["TestPlanTaskList"][0]["UserGroup"][0]["Config"]), (0, []))


@test(A, "build_payload() lists a test case once per configuration", "robustness")
def _():
    plan = {"name": "D", "testCases": [{"id": 7, "configs": [{"id": "c", "cfg": {}, "selected": True}]},
                                       {"id": 7, "configs": [{"id": "c", "cfg": {}, "selected": True}]}]}
    eq(planner.task_count(planner.build_payload(plan, "o", 1, "", "f", 2)), 1)


@test(A, "build_payload() uses a custom description and keeps odd characters in names", "io")
def _():
    plan = {"name": "Ünï <b>&\"'", "description": "custom", "testCases": [{"id": 1, "configs": [{"id": "c", "cfg": {}, "selected": True}]}]}
    p = planner.build_payload(plan, "o", 1, "", "f", 2)
    eq((p["Name"], p["Description"]), ("Ünï <b>&\"'", "custom"))
    json.dumps(p)


def _names_case(sub, expected):
    def run():
        eq(planner.existing_names(812955, sub), expected)
    return run


for _sub, _exp in [("", {"Existing Plan"}), ("SubA", {"Dup In Sub"}), ("SubA/", {"Dup In Sub"}), ("Nope", set()), ("SubA/Deeper", set())]:
    add_case(A, f"existing_names(sub-folder {_sub!r}) -> {sorted(_exp)}", _names_case(_sub, _exp))


# =============================================================================== retrieval
A = "BE-RAG"


@test(A, "corpus contains projects, folders, plans, test cases and configs")
def _():
    fx.build()
    kinds = {}
    for d in rag.corpus().docs:
        kinds[d.kind] = kinds.get(d.kind, 0) + 1
    eq(kinds, {"project": 3, "folder": 11, "plan": 11, "testcase": 6, "config": 6})


@test(A, "unscanned plans are present by name and folder and marked 'details not indexed'")
def _():
    doc = rag.corpus().get("plan", F.V_QL)
    assert "details not indexed" in doc.text and "Venice/PI/PI 2025" in doc.text, doc.text


@test(A, "scanned plans carry status, owner, release and configurations")
def _():
    text = rag.corpus().get("plan", F.P_QPATCH3).text
    for token in ("Completed", "bob", "Patch-3", "EDKII BIOS", "412001"):
        assert token in text, f"{token} missing in {text}"


@test(A, "a plan that failed to scan stays 'not indexed'", "io")
def _():
    assert "details not indexed" in rag.corpus().get("plan", F.P_BROKEN).text


@test(A, "unfinished plans do not feed test case/config summaries", "io")
def _():
    c = rag.corpus()
    eq((c.get("config", F.K4), c.get("config", F.K4 + "@Turin")), (None, None))
    tc = c.get("testcase", f"{F.TC_DDR}@Turin")
    assert "2 finished plans" in tc.text and "3 distinct configurations" in tc.text, tc.text


@test(A, "exact plan id typed in the question is retrieved first")
def _():
    docs = rag.corpus().search(f"Tell me about plan {F.P_QPATCH3}", 8)
    eq((docs[0].kind, docs[0].key), ("plan", str(F.P_QPATCH3)))


@test(A, "exact test case id is retrieved (scoped to the preferred project)")
def _():
    docs = rag.corpus().search(f"configs for {F.TC_DDR}", 8, ["Turin"])
    eq(docs[0].key, f"{F.TC_DDR}@Turin")


@test(A, "test case named in the question is found")
def _():
    docs = rag.corpus().search("What configurations were used for DDR Training Retry Count?", 5, ["Turin"])
    assert any(d.kind == "testcase" and d.key.startswith(str(F.TC_DDR)) for d in docs[:3]), [(d.kind, d.key) for d in docs]


@test(A, "project preference: Venice question returns Venice plans first")
def _():
    docs = rag.corpus().search("Quicklook plans", 6, ["Venice"])
    plans = [d for d in docs if d.kind == "plan"]
    assert plans and all(d.project == "Venice" for d in plans[:2]), [(d.key, d.project) for d in plans]


@test(A, "project preference: Turin question returns Turin plans first")
def _():
    plans = [d for d in rag.corpus().search("Quicklook plans", 6, ["Turin"]) if d.kind == "plan"]
    assert plans and plans[0].project == "Turin", [(d.key, d.project) for d in plans]


@test(A, "project docs of other projects' scoped test cases do not leak into a Venice answer", "io")
def _():
    docs = rag.corpus().search("DDR Training Retry Count configurations", 8, ["Venice"])
    assert not [d for d in docs if d.kind in ("testcase", "config") and d.project == "Turin"], [(d.kind, d.key) for d in docs]


@test(A, "unknown project preference is ignored", "robustness")
def _():
    assert rag.corpus().search("Quicklook", 5, ["NoSuchProject"])


@test(A, "result size follows k", "io")
def _():
    for k in (1, 3, 8):
        assert len(rag.corpus().search("Quicklook plans configurations", k, ["Turin"])) <= k


def _search_no_crash(query):
    def run():
        started = time.time()
        rag.corpus().search(query, 8, ["Turin"])
        rag.corpus().search(query, 8)
        assert time.time() - started < 2, "search too slow"
    return run


for _q in ["", "   ", "the of and", "(*[ \\ ] ^$ ?+", "a" * 5000, "\u0000\u200b\ud83d\ude00 emoji and \u00fc\u00f1\u00ee", "12345678901234567890", "'; DROP TABLE plans; --",
           "<script>alert(1)</script>"]:
    add_case(A, f"search tolerates odd query {_q[:18]!r}", _search_no_crash(_q), "robustness")


@test(A, "status() summarises the index")
def _():
    s = rag.status()
    eq((s["projects"], s["plans"], s["indexedPlans"], s["treeReady"], s["missingNames"]), (3, 11, 5, True, 0))
    eq(s["indexedByProject"], {"Turin": 5})
    eq(s["named"], 3)


@test(A, "render() caps a document's length", "io")
def _():
    doc = rag.Doc("plan", "1", "t", "x" * 5000)
    assert len(rag.render(doc)) <= rag.MAX_DOC_CHARS + 3


@test(A, "remember_names() stores sheet names only for unknown ids", "io")
def _():
    rag.remember_names({777777: "Sheet name", F.TC_DDR: "Wrong override"})
    meta = rag.load_tc_meta()
    eq(meta[777777]["name"], "Sheet name")
    eq(meta[F.TC_DDR]["name"], "DDR Training Retry Count")
    fx.build()


@test(A, "ensure_tc_meta() reads names from ATM2 for cached test cases and replaces sheet names")
def _():
    fx.build(names=False)
    rag.remember_names({F.TC_DDR: "Sheet name"})
    added = rag.ensure_tc_meta()
    eq(added, 3)
    eq(rag.load_tc_meta()[F.TC_DDR]["name"], "DDR Training Retry Count")


@test(A, "ensure_tc_meta() copes with ATM2 errors", "robustness")
def _():
    fx.build(names=False)
    fx.api_error = atm.AtmError(0, "offline")
    try:
        rag.ensure_tc_meta()
        eq(rag.load_tc_meta(), {})
    finally:
        fx.build()


@test(A, "a corrupt cached plan file is skipped by the index", "robustness")
def _():
    (planner.CACHE_DIR / "999999.json").write_text("{oops", encoding="utf-8")
    try:
        rag._cache.update(sig=None, corpus=None)
        eq(len([d for d in rag.corpus().docs if d.kind == "plan"]), 11)
    finally:
        (planner.CACHE_DIR / "999999.json").unlink()


@test(A, "the index is rebuilt after a new plan is scanned", "io")
def _():
    before = rag.indexed_by_project().get("Venice", 0)
    planner.scan_folder(202, _noop)
    try:
        eq(rag.indexed_by_project().get("Venice", 0), before + 2)
        assert "details not indexed" not in rag.corpus().get("plan", F.V_QL).text
    finally:
        fx.build()


# =============================================================================== chat + assistant
A = "BE-CHT"


def _mode(message, requested, expected):
    def run():
        eq(chat.detect_mode(message, requested), expected)
    return run


for _m, _req, _exp in [
    ("What configurations were used for DDR?", "auto", "ask"),
    ("Suggest the best configurations for my selected test cases.", "auto", "suggest"),
    ("recommend EDKII only", "auto", "suggest"),
    ("List all plans for Turin", "auto", "ask"),
    ("show me the newest plan", "auto", "ask"),
    ("add Windows to my tests", "auto", "suggest"),
    ("Which test cases ran on Purico-1P with EDKII?", "auto", "ask"),
    ("What should I use for MemEye?", "auto", "suggest"),
    ("exclude Sorano", "auto", "suggest"),
    ("hello", "auto", "ask"),
    ("Configure these", "auto", "suggest"),
    ("fewer configs please", "auto", "suggest"),
    ("Did you drop plan 305001?", "auto", "ask"),
    ("select the newest", "auto", "suggest"),
    ("anything", "suggest", "suggest"),
    ("suggest something", "ask", "ask"),
]:
    add_case(A, f"detect_mode({_m!r}, {_req}) -> {_exp}", _mode(_m, _req, _exp))


def _pref(message, history, context, expected_projects, why_part):
    def run():
        projects, why = chat._preferred_projects(message, history, context)
        for p in expected_projects:
            assert p in projects, f"{p} not in {projects}"
        if not expected_projects:
            eq(projects, [])
        assert why_part in why, why
    return run


for _label, _args in {
    "named in the question": ("Venice plans", [], {}, ["Venice"], "named in the question"),
    "named earlier in the conversation": ("plans?", [{"role": "user", "content": "about Genoa"}], {}, ["Stones-Genoa"], "earlier"),
    "taken from the sheet name": ("plans?", [], {"fileName": "TurinPI-100B.xlsx"}, ["Turin"], "sheet"),
    "falls back to the scan folder's project": ("plans?", [], {}, ["Turin"], "scan folder"),
}.items():
    add_case(A, f"project preference {_label}", _pref(*_args))


@test(A, "no tree cached: no project preference and no crash", "robustness")
def _():
    fx.build(tree=False, scan=False, names=False)
    try:
        projects, _why = chat._preferred_projects("hello", [], {})
        eq(projects, [])
    finally:
        fx.build()


def _ask(message="Which Quicklook plans exist for Venice?", history=None, plans=None, mode="ask", context=None, known=None):
    return chat.handle(_noop, message, history or [], plans or [], known or [], mode, 102, context or {})


@test(A, "ask: returns a formatted answer with validated sources, project and follow-ups")
def _():
    fx.llm_mode = "ok"
    r = _ask()
    eq(r["mode"], "answer")
    assert "\n" in r["answer"] and r["answer"].startswith("**"), r["answer"]
    assert r["sources"] and all((s["kind"], s["key"]) in {(d["kind"], d["key"]) for d in r["retrieved"]} for s in r["sources"]), r["sources"]
    assert all(s["key"] != "999999999" for s in r["sources"]), "invented source must be dropped"
    eq((r["projects"], r["projectWhy"]), (["Venice"], "named in the question"))
    eq(len(r["followUps"]), 3)


@test(A, "ask: the prompt contains the project preference and Venice context", "io")
def _():
    fx.llm_calls.clear()
    _ask()
    user = fx.llm_calls[-1][-1]["content"]
    assert "PROJECT PREFERENCE: Venice" in user and "Venice/PI/PI 2025" in user, user[:500]
    assert "QUESTION: Which Quicklook" in user


@test(A, "ask: conversation history is passed to the model", "io")
def _():
    fx.llm_calls.clear()
    _ask("and the second one?", history=[{"role": "user", "content": "about Venice"}, {"role": "assistant", "content": "answer"}])
    user = fx.llm_calls[-1][-1]["content"]
    assert "CONVERSATION SO FAR" in user and "about Venice" in user


@test(A, "ask: non-JSON model output is shown as plain text, without sources", "robustness")
def _():
    fx.llm_mode = "garbage"
    try:
        r = _ask()
        assert "cannot produce JSON" in r["answer"] and r["sources"] == []
    finally:
        fx.llm_mode = "ok"


@test(A, "ask: a gateway failure raises LlmError (reported to the user)", "robustness")
def _():
    fx.llm_mode = "error"
    try:
        raises(llm.LlmError, _ask, contains="gateway")
    finally:
        fx.llm_mode = "ok"


@test(A, "ask: an empty question is refused without calling the model", "robustness")
def _():
    fx.llm_calls.clear()
    raises(llm.LlmError, _ask, "   ", contains="Type a question")
    eq(fx.llm_calls, [])


@test(A, "ask: without any ATM2 history the user is told what to do", "io")
def _():
    fx.build(tree=False, scan=False, names=False)
    try:
        r = _ask()
        assert "do not have any ATM2 history" in r["answer"], r["answer"]
    finally:
        fx.build()


@test(A, "ask: a question with nothing relevant does not waste an LLM call", "robustness")
def _():
    fx.llm_calls.clear()
    r = _ask("zzzzqqq xxyyzz")
    eq(fx.llm_calls, [], "no model call expected;")
    assert "could not find" in r["answer"].lower(), r["answer"]


@test(A, "ask: the uploaded sheet's test cases are named in the context when the question says 'my'", "io")
def _():
    plans = _propose(sheet_rows())
    fx.llm_calls.clear()
    _ask("What did my selected test cases use?", plans=plans, context={"fileName": "TurinPI.xlsx"})
    user = fx.llm_calls[-1][-1]["content"]
    assert str(F.TC_MEMEYE) in user


@test(A, "known sheet names are remembered for test cases ATM2 has not described", "io")
def _():
    _ask(known=[{"id": "888888", "name": "From the sheet"}, {"id": "bad", "name": "x"}, {"id": "999999"}])
    meta = rag.load_tc_meta()
    assert meta.get(888888, {}).get("name") == "From the sheet" and 999999 not in meta
    fx.build()


def _tidy(raw, check):
    def run():
        check(chat._tidy(raw))
    return run


add_case(A, "_tidy keeps single line breaks", _tidy("a\nb\r\nc", lambda o: eq(o, "a\nb\nc")))
add_case(A, "_tidy collapses 3+ blank lines to one blank line", _tidy("a\n\n\n\n\nb", lambda o: eq(o, "a\n\nb")))
add_case(A, "_tidy trims trailing spaces and outer whitespace", _tidy("  \n a   \n b \n\n", lambda o: eq(o, "a\n b")))
add_case(A, "_tidy of None is empty", _tidy(None, lambda o: eq(o, "")))
add_case(A, "_tidy clips very long text with an ellipsis", _tidy("x" * 9000, lambda o: eq((len(o), o[-3:]), (4003, "..."))))


def _suggest_plans(rows=None):
    return _propose(rows or sheet_rows())


@test(A, "suggest: returns a suggestion, never touches the plans, drops invented ids")
def _():
    plans = _suggest_plans()
    before = json.dumps(plans, sort_keys=True)
    fx.llm_mode = "ok"
    r = _ask("Suggest configurations", plans=plans, mode="suggest")
    eq(r["mode"], "suggestion")
    eq(json.dumps(plans, sort_keys=True), before, "input plans must not be modified;")
    s = r["suggestion"]
    assert s["rejectedIds"] == 3, s["rejectedIds"]   # one invented id per test case that has history
    tc = _plan_by_tc(s["plans"], "DDR", F.TC_DDR)
    assert tc["rationale"] and tc["inferred"], tc
    assert all(c["id"] != "99999" for c in tc["configs"])


@test(A, "suggest: the Excel requirement (AMI + Volcano 2P) is respected in what the model is shown", "io")
def _():
    fx.llm_calls.clear()
    _ask("Suggest configurations", plans=_suggest_plans(), mode="suggest")
    prompt = next(m[-1]["content"] for m in fx.llm_calls if f"TEST CASE {F.TC_DDR}:" in m[-1]["content"])
    assert "Excel row:" in prompt and "BIOS Type=AMI BIOS" in prompt and "CATALOG" in prompt
    first_fit = next(l for l in prompt.splitlines() if l.strip().startswith(F.K1))
    assert "| yes |" in first_fit, first_fit


@test(A, "suggest: one request per test case", "io")
def _():
    fx.llm_calls.clear()
    plans = _suggest_plans()
    _ask("Suggest configurations", plans=plans, mode="suggest")
    n_tcs = sum(len(p["testCases"]) for p in plans)
    with_history = sum(1 for p in plans for t in p["testCases"] if t["configs"])
    eq(len(fx.llm_calls), with_history, f"{n_tcs} test cases, {with_history} with history;")


@test(A, "suggest: when the model picks nothing valid the newest fitting configs are used and the user is told", "robustness")
def _():
    fx.llm_mode = "invalid_only"
    try:
        r = _ask("Suggest configurations", plans=_suggest_plans(), mode="suggest")
        tc = _plan_by_tc(r["suggestion"]["plans"], "DDR", F.TC_DDR)
        assert _selected(tc), "fallback selection expected"
        assert "did not pick" in tc["rationale"], tc["rationale"]
    finally:
        fx.llm_mode = "ok"


@test(A, "suggest: 'skip' requests may legitimately select nothing", "io")
def _():
    fx.llm_mode = "invalid_only"
    try:
        r = _ask("skip these test cases", plans=_suggest_plans(), mode="suggest")
        tc = _plan_by_tc(r["suggestion"]["plans"], "DDR", F.TC_DDR)
        eq(_selected(tc), [])
        assert "No configuration is selected" in tc["note"]
    finally:
        fx.llm_mode = "ok"


@test(A, "suggest: a question from the model is passed on", "io")
def _():
    fx.llm_mode = "question"
    try:
        r = _ask("Suggest configurations", plans=_suggest_plans(), mode="suggest")
        assert r["suggestion"]["questions"] and "1P" in r["suggestion"]["questions"][0]
    finally:
        fx.llm_mode = "ok"


@test(A, "suggest: ```json fenced``` model replies are accepted", "robustness")
def _():
    fx.llm_mode = "fenced"
    try:
        r = _ask("Suggest configurations", plans=_suggest_plans(), mode="suggest")
        assert _selected(_plan_by_tc(r["suggestion"]["plans"], "DDR", F.TC_DDR))
    finally:
        fx.llm_mode = "ok"


@test(A, "suggest: one failed test case keeps its previous selection, others are still configured", "robustness")
def _():
    plans = _suggest_plans()
    fx.llm_fail_tc = {F.TC_DDR}
    try:
        r = _ask("Suggest configurations", plans=plans, mode="suggest")
        s = r["suggestion"]
        failed = _plan_by_tc(s["plans"], "DDR", F.TC_DDR)
        eq(_selected(failed), [F.K3], "previous (newest-plan) selection kept;")
        assert "could not decide" in failed["rationale"]
        assert "kept their previous selection" in s["summary"]
        assert _selected(_plan_by_tc(s["plans"], "DDR", F.TC_MEMEYE)), "other test cases must still be configured"
    finally:
        fx.llm_fail_tc = set()


@test(A, "suggest: if every request fails the error is raised", "robustness")
def _():
    fx.llm_mode = "error"
    try:
        raises(llm.LlmError, _ask, "Suggest configurations", plans=_suggest_plans(sheet_rows()[:3]), mode="suggest")
    finally:
        fx.llm_mode = "ok"


@test(A, "suggest: test cases without history are reported, not sent to the model", "io")
def _():
    plans = _propose(sheet_rows()[3:])
    raises(llm.LlmError, _ask, "Suggest configurations", plans=plans, mode="suggest", contains="No finished previous plans")


@test(A, "suggest without any plans explains what to do first", "io")
def _():
    r = _ask("Suggest configurations", plans=[], mode="suggest")
    eq(r["mode"], "answer")
    assert "Upload your sheet" in r["answer"]


@test(A, "suggest: every suggested configuration id exists in ATM2 history", "io")
def _():
    r = _ask("Suggest configurations", plans=_suggest_plans(), mode="suggest")
    known = {F.K1, F.K2, F.K3, F.K5}
    for p in r["suggestion"]["plans"]:
        for t in p["testCases"]:
            for c in t["configs"]:
                assert c["id"] in known, c["id"]


@test(A, "suggest: an audit line is written without secrets", "security")
def _():
    log = assistant.LOG_FILE.read_text(encoding="utf-8")
    assert '"selection"' in log and "fake-llm-key" not in log and "Bearer" not in log
