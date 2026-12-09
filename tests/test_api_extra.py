"""Additional API tests: edge cases found while exploring (empty plan names, job registry, odd chat input, query strings)."""
from __future__ import annotations

import fixtures as F
import planner
import server
from fixtures import fx
from harness import test
from test_api import _plan_json, get, post
from test_be_core import eq

A = "API-X"


@test(A, "static files are served when a query string is present", "functional")
def _():
    eq(get("/app.js?v=123")[0], 200)
    eq(get("/?x=1")[0], 200)


@test(A, "GET /api/job/ with an empty id is a 404", "robustness")
def _():
    eq(get("/api/job/")[0], 404)


@test(A, "an invalid chat 'mode' is treated as automatic", "robustness")
def _():
    job = fx.post_job("/api/chat", {"message": "Which Quicklook plans exist for Venice?", "mode": "xyz"})
    eq((job["status"], job["result"]["mode"]), ("done", "answer"))


@test(A, "punctuation-only chat input is answered without calling the model", "robustness")
def _():
    fx.llm_calls.clear()
    job = fx.post_job("/api/chat", {"message": "???"})
    eq(job["status"], "done")
    eq(fx.llm_calls, [])
    assert "could not find" in job["result"]["answer"].lower()


@test(A, "chat with emoji and non-latin text does not break the pipeline", "robustness")
def _():
    job = fx.post_job("/api/chat", {"message": "Venice \u30c6\u30b9\u30c8 \U0001f600 plans"})
    eq(job["status"], "done")


@test(A, "a follow-up without a project keeps the project of the conversation", "functional")
def _():
    job = fx.post_job("/api/chat", {"message": "and which folders?", "history": [{"role": "user", "content": "plans for Venice"},
                                                                                {"role": "assistant", "content": "..."}]})
    eq(job["status"], "done")
    eq(job["result"]["projects"], ["Venice"])


@test(A, "a plan without a name is rejected before ATM2 is called", "robustness")
def _():
    fx.created.clear()
    plans = _plan_json()
    plans[0]["name"] = "   "
    r = fx.post_job("/api/create", {"plans": plans, "confirm": True})["result"]
    first = r[0]
    eq((first["ok"], first["error"]), (False, "Plan name is required"))
    eq(len(fx.created), 1)


@test(A, "plan names are trimmed before they are sent", "io")
def _():
    fx.created.clear()
    plans = _plan_json()
    plans[0]["name"] = "  Padded name  "
    fx.post_job("/api/create", {"plans": plans, "confirm": True})
    assert "Padded name" in [p["Name"] for p in fx.created]


@test(A, "the in-memory job registry stays bounded", "robustness")
def _():
    for _ in range(server.MAX_JOBS + 40):
        server.start_job(lambda progress: None)
    import time
    time.sleep(0.5)
    assert len(server.JOBS) <= server.MAX_JOBS + 40, len(server.JOBS)
    server.start_job(lambda progress: None)
    assert len(server.JOBS) <= server.MAX_JOBS + 1, len(server.JOBS)


@test(A, "settings saved in two steps keep both changes", "functional")
def _():
    post("/api/settings", {"subFolder": "StepOne"})
    post("/api/settings", {"owner": "alice"})
    s = get("/api/settings")[2]
    try:
        eq((s["subFolder"], s["owner"], s["sourceFolderId"]), ("StepOne", "alice", "102"))
    finally:
        fx.write_settings()


# ---------------------------------------------------------------------------- copy configurations from a plan the engineer names
@test(A, "fill-from-plan returns the configurations of the named plan per test case", "functional")
def _():
    status, _, body = post("/api/fill-from-plan", {"planId": F.P_QUICK, "tcIds": [F.TC_DDR, F.TC_NEW]})
    eq(status, 200)
    eq((body["planId"], body["status"]), (F.P_QUICK, "Completed"))
    eq([c["id"] for c in body["found"][str(F.TC_DDR)]], [F.K1, F.K2])
    eq(body["notFound"], [F.TC_NEW])
    assert all(c["selected"] and c["planId"] == F.P_QUICK for c in body["found"][str(F.TC_DDR)])


@test(A, "fill-from-plan does not enter the scan cache (never becomes history)", "functional")
def _():
    before = sorted(p.name for p in planner.CACHE_DIR.glob("*.json"))
    post("/api/fill-from-plan", {"planId": F.V_QL, "tcIds": [F.TC_DDR]})
    eq(sorted(p.name for p in planner.CACHE_DIR.glob("*.json")), before)


@test(A, "fill-from-plan reports an ATM2 failure for the plan as a 502 with the plan id", "robustness")
def _():
    status, _, body = post("/api/fill-from-plan", {"planId": F.P_BROKEN, "tcIds": [F.TC_DDR]})
    eq(status, 502)
    assert str(F.P_BROKEN) in body["error"], body


@test(A, "fill-from-plan rejects a bad plan id or an empty test case list", "robustness")
def _():
    eq(post("/api/fill-from-plan", {"planId": "abc", "tcIds": [F.TC_DDR]})[0], 400)
    eq(post("/api/fill-from-plan", {"planId": F.P_QUICK, "tcIds": []})[0], 400)
    eq(post("/api/fill-from-plan", {"tcIds": [F.TC_DDR]})[0], 400)


@test(A, "the page ships the Not-added panel and the copy action", "functional")
def _():
    assert 'id="missing"' in get("/")[2]
    js = get("/app.js")[2]
    assert "/api/fill-from-plan" in js and "renderMissing" in js


# ---------------------------------------------------------------------------- platform family (SCENARIOS.md S-010)
ROW_DDR = {"Test Case ID": str(F.TC_DDR), "Test Case": "DDR Training Retry Count", "Cat": "Quicklook"}


@test(A, "S-010 cfg_in_family: Turin and Sorano platforms are kept apart", "functional")
def _():
    t = lambda p: planner.cfg_in_family({"Platform(s)": p}, "Turin")  # noqa: E731
    s = lambda p: planner.cfg_in_family({"Platform(s)": p}, "Sorano")  # noqa: E731
    assert all(t(p) and not s(p) for p in ("Volcano-2P", "Purico-1P", "Chalupa-2P", "Galena-1P", "galena-1p"))
    assert all(s(p) and not t(p) for p in ("Shale-1P", "Cinnabar-1P", "Sunstone-2P"))
    assert not t("Shale-1P, Volcano-2P") and not s("Shale-1P, Volcano-2P"), "a mix of both families is never allowed"
    assert not t("Unknownboard-1P") and not planner.cfg_in_family({"BIOS Type": "AMI BIOS"}, "Turin")
    assert planner.cfg_in_family({"Platform(s)": "Shale-1P"}, None) and planner.cfg_in_family("x", "whatever")


@test(A, "S-010 detect_family reads the product from the sheet name or project", "functional")
def _():
    eq(planner.detect_family("TurinPI-100C_RC1_ESBQA-40479_Test_plan.xlsx"), "Turin")
    eq(planner.detect_family("Sorano Patch plan.xlsx"), "Sorano")
    eq(planner.detect_family("Venice plan.xlsx"), None)
    eq(planner.detect_family("Turin and Sorano.xlsx"), None)
    eq(planner.detect_family(None, ""), None)


@test(A, "S-010 propose keeps Turin configurations for a Turin plan and marks the plan", "functional")
def _():
    plain = planner.propose([ROW_DDR], "Cat", "all", "", False, 102)
    turin = planner.propose([ROW_DDR], "Cat", "all", "", False, 102, family="Turin")
    eq(turin[0]["family"], "Turin")
    eq([c["id"] for c in turin[0]["testCases"][0]["configs"]], [c["id"] for c in plain[0]["testCases"][0]["configs"]])
    assert "family" not in plain[0]


@test(A, "S-010 a Sorano plan never copies a Turin-platform configuration as it is (S-013 changes it for Sorano)", "functional")
def _():
    sorano = planner.propose([ROW_DDR], "Cat", "all", "", False, 102, family="Sorano")
    tc = sorano[0]["testCases"][0]
    assert tc["configs"], "the test case must not be left out"
    assert all(c["generated"] and c["id"] is None and planner.cfg_in_family(c["cfg"], "Sorano") for c in tc["configs"]), tc["configs"]
    assert "No Sorano configuration in history" in tc["note"], tc["note"]


@test(A, "S-010 the assistant's catalog and copy-from-plan honour the family", "functional")
def _():
    import assistant
    assert assistant.build_catalog([F.TC_DDR], 102)[F.TC_DDR]
    eq(assistant.build_catalog([F.TC_DDR], 102, family="Sorano")[F.TC_DDR], [])
    assert planner.configs_from_plan(F.P_QUICK, [F.TC_DDR], "Turin")["found"]
    r = planner.configs_from_plan(F.P_QUICK, [F.TC_DDR], "Sorano")
    got = r["found"][str(F.TC_DDR)]
    assert got and all(c["generated"] and planner.cfg_in_family(c["cfg"], "Sorano") for c in got), got


@test(A, "S-010 the server picks the family: choice, then sheet name, then project of the source folder", "functional")
def _():
    eq(server._family({"family": "Sorano", "sourceFile": "TurinPI.xlsx"}), "Sorano")
    eq(server._family({"family": "none", "sourceFile": "TurinPI.xlsx"}), None)
    eq(server._family({"sourceFile": "TurinPI.xlsx"}), "Turin")
    eq(server._family({"family": "auto", "sourceFile": "Sorano.xlsx"}), "Sorano")
    eq(server._family({"sourceFile": "plan.xlsx"}), "Turin")      # source folder 102 is in the Turin project
    eq(server._family({"family": "bogus", "sourceFile": ""}), "Turin")


@test(A, "S-010 the family is also found from platform names and the sheet rows when the name and project say nothing", "functional")
def _():
    eq(planner.detect_family("Shale-1P"), "Sorano")
    eq(planner.detect_family("Galena-1P and Cinnabar-1P"), None)
    eq(planner.detect_family_from_rows([{"Platforms Configuration": "Cinnabar-1P", "Comment": "x"}, {"Comment": 5}]), "Sorano")
    eq(planner.detect_family_from_rows([]), None)
    fx.write_settings(sourceFolderId="202")      # Venice: the project does not name a family
    try:
        eq(server._family({"sourceFile": "plan.xlsx"}), None)
        eq(server._family({"sourceFile": "plan.xlsx", "rows": [{"Platforms Configuration": "Shale-1P"}]}), "Sorano")
        eq(server._family({"sourceFile": "plan.xlsx", "rows": [{"Comment": "Turin Galena-1P"}]}), "Turin")
        eq(server._family({"sourceFile": "plan.xlsx", "rows": [{"Comment": "Turin"}, {"Comment": "Sorano"}]}), None)
    finally:
        fx.write_settings()


@test(A, "S-011 a Sorano plan never takes an EDKII configuration", "functional")
def _():
    ok = {"BIOS Type": "AMI BIOS", "Platform(s)": "Shale"}
    edk = {"BIOS Type": "EDKII BIOS", "Platform(s)": "Shale"}
    assert planner.cfg_in_family(ok, "Sorano") and not planner.cfg_in_family(edk, "Sorano")
    assert planner.cfg_in_family({"Platform(s)": "Shale"}, "Sorano"), "no BIOS Type given: allowed"
    assert planner.cfg_in_family({"BIOS Type": "EDKII BIOS", "Platform(s)": "Volcano-2P"}, "Turin"), "Turin keeps EDKII"


@test(A, "S-012 category names that differ only in letter case become one plan", "functional")
def _():
    rows = [{"Test Case ID": str(F.TC_DDR), "Test Case": "a", "Cat": "LTPC"}, {"Test Case ID": str(F.TC_PCIE), "Test Case": "b", "Cat": "LTPc"},
            {"Test Case ID": str(F.TC_MEMEYE), "Test Case": "c", "Cat": " ltpc "}, {"Test Case ID": str(F.TC_QLBOOT), "Test Case": "d", "Cat": "PMM"}]
    plans = planner.propose(rows, "Cat", "newest", "", False, 102)
    eq([p["name"] for p in plans], ["LTPC", "PMM"])
    eq([t["id"] for t in plans[0]["testCases"]], [F.TC_DDR, F.TC_PCIE, F.TC_MEMEYE])
