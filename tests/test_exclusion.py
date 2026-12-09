"""The folder where generated plans are created (target folder, GeneratedTP 812955) must never count as history."""
from __future__ import annotations

import atmtree
import fixtures as F
import planner
import rag
from fixtures import fx, sheet_rows
from harness import test
from test_be_core import eq

A = "BE-EXC"
GEN = {F.P_GEN1, F.P_GEN2}


def _noop(*a):
    return None


def _cache_generated():
    """Simulate plans of the generated folder that ended up in the plan cache (for example from an older scan)."""
    for pid, name in ((F.P_GEN1, "Generated Quicklook"), (F.P_GEN2, "Generated AGESA")):
        planner._fetch_plan({"planId": pid, "name": name, "path": "GeneratedTP"})
    rag._cache.update(sig=None, corpus=None)


@test(A, "all_plans() and plans_under(superset) leave out the generated-plans folder")
def _():
    fx.build()
    ids = {p["planId"] for p in atmtree.plans_under(F.SUPERSET, F.SUPERSET)}
    assert not ids & GEN, ids & GEN
    eq(len(ids), 11)
    eq(len(atmtree.all_plans(F.SUPERSET)), 11)


@test(A, "the generated-plans folder is not offered as a project")
def _():
    names = [p["name"] for p in atmtree.projects(F.SUPERSET)]
    assert "GeneratedTP" not in names, names


@test(A, "folders_overview() hides the generated folder and its sub-folders")
def _():
    paths = [f["path"] for f in atmtree.folders_overview(F.SUPERSET, depth=8)]
    assert not [p for p in paths if p.startswith("GeneratedTP")], paths


@test(A, "scanning the generated-plans folder itself finds no plans")
def _():
    eq(planner.flatten_tree(812955), [])
    eq(planner.scope_info(812955)["plans"], 0)


@test(A, "excluded_ids() follows the configured target folder", "io")
def _():
    eq(atmtree.excluded_ids(), frozenset({812955}))
    fx.write_settings(targetFolderId="103")
    try:
        eq(atmtree.excluded_ids(), frozenset({103}))
        eq(atmtree.plans_under(103, F.SUPERSET), [])
        assert F.P_RC not in {p["planId"] for p in atmtree.all_plans(F.SUPERSET)}
    finally:
        fx.write_settings()


@test(A, "scanning the whole superset never reads generated plans")
def _():
    fx.build()
    fx.calls.clear()
    planner.scan_folder(F.SUPERSET, _noop)
    read = [c[1] for c in fx.calls if "ExportTestPlan" in c[1]]
    assert read and not any(str(p) in path for path in read for p in GEN), read


@test(A, "the plan list excludes generated plans even when they were cached earlier")
def _():
    fx.build()
    _cache_generated()
    assert (planner.CACHE_DIR / f"{F.P_GEN1}.json").exists()
    eq(rag.status()["indexedPlans"], 5, "indexedPlans must not count generated plans;")
    eq(rag.indexed_by_project(), {"Turin": 5})


@test(A, "generated plans do not become documents or feed configuration summaries")
def _():
    c = rag.corpus()
    for pid in GEN:
        eq(c.get("plan", pid), None)
    eq(c.get("config", F.K5), None, "K5 was only used by generated plans in the scanned scope;")
    assert not [d for d in c.docs if d.project == "GeneratedTP"]


@test(A, "retrieval does not return generated plans", "io")
def _():
    keys = {(d.kind, d.key) for d in rag.corpus().search("Generated Quicklook AGESA", 8)}
    assert ("plan", str(F.P_GEN1)) not in keys and ("plan", str(F.P_GEN2)) not in keys, keys
    keys = {(d.kind, d.key) for d in rag.corpus().search(f"plan {F.P_GEN1}", 8)}
    assert ("plan", str(F.P_GEN1)) not in keys


@test(A, "the newest-plan choice ignores generated plans (they are newer than every real plan)")
def _():
    plans = planner.propose(sheet_rows(), "IP Domain Category", "newest", "", False, F.SUPERSET)
    ddr = next(t for p in plans for t in p["testCases"] if t["id"] == F.TC_DDR)
    eq([c["id"] for c in ddr["configs"]], [F.K3], "the generated plan 314770 must not win;")
    plans = planner.propose(sheet_rows(), "IP Domain Category", "all", "", False, F.SUPERSET)
    ddr = next(t for p in plans for t in p["testCases"] if t["id"] == F.TC_DDR)
    assert F.K5 not in [c["id"] for c in ddr["configs"]]


@test(A, "the assistant's suggestion catalog ignores generated plans", "io")
def _():
    import assistant
    catalog = assistant.build_catalog([F.TC_DDR], F.SUPERSET)
    assert all(c["planId"] not in GEN for c in catalog[F.TC_DDR]), catalog


@test(A, "HTTP: /api/tree and /api/scope leave the generated folder out")
def _():
    fx.build()
    _cache_generated()
    tree = fx.http("GET", "/api/tree")[2]
    assert "GeneratedTP" not in [p["name"] for p in tree["projects"]]
    assert not [f for f in tree["folders"] if f["path"].startswith("GeneratedTP")]
    eq(fx.http("POST", "/api/scope", {"folderId": 812955})[2]["plans"], 0)
    eq(fx.http("POST", "/api/scope", {"folderId": F.SUPERSET})[2]["plans"], 11)
    eq(fx.http("GET", "/api/rag")[2]["plans"], 11)
    fx.build()
