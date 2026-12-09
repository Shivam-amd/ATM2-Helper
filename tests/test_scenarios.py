"""Tests for the scenarios of SCENARIOS.md that the tool enforces: S-013 (Sorano from Turin), S-014 (new configurations),
S-017 (LTPC power cycles)."""
from __future__ import annotations

import assistant
import atm
import fixtures as F
import planner
import server
from fixtures import fx
from harness import test
from test_be_core import eq

A = "SCN"


def _noop(*a):
    return None


def _row(tc, name, cat, **extra):
    return {"Test Case ID": str(tc), "Test Case": name, "Cat": cat, **extra}


def _occ(plan_id, status, cfg_id, cfg, tc_plan="Plan"):
    return {"planId": plan_id, "planName": f"{tc_plan} {plan_id}", "path": "Turin/PI/Test", "status": status, "cfgId": cfg_id, "cfg": cfg}


class _Index:
    """Replace planner.load_index with a fixed history for one test."""
    def __init__(self, index):
        self.index = index

    def __enter__(self):
        self.old = planner.load_index
        planner.load_index = lambda folder_id: self.index
        return self

    def __exit__(self, *exc):
        planner.load_index = self.old


TURIN_OPN = {"BIOS Type": "EDKII BIOS", "Platform(s)": "Volcano-2P", "Silicon Version": "Turin C0", "CPU-OPN": "100-000001444", "Memory Configuration": "Fully Populated"}


# ---------------------------------------------------------------------------- S-017 reading the number of power cycles
@test(A, "S-017 the number of power cycles is read from the test case name", "functional")
def _():
    r = planner.cycles_from_rows([_row(1, "Warm Reboot Test Case for Breithorn - 500 cycles", "LTPC")])
    eq((r["n"], r["where"], r["conflict"]), (500, "the test case name", None))
    eq(planner.cycles_from_rows([_row(1, "Run 1,000 power cycles", "LTPC")])["n"], 1000)


@test(A, "S-017 the number of power cycles is read from a nearby column when the name has none", "functional")
def _():
    r = planner.cycles_from_rows([_row(1, "Security Policy - Warm Reset", "LTPC", Comment="repeat for 300 loops, check lockdown")])
    eq((r["n"], r["where"]), (300, "the 'Comment' column"))
    r = planner.cycles_from_rows([_row(1, "Cold Reset", "LTPC", **{"Memory Configuration Requirement": ">=500 cycles each"})])
    eq(r["n"], 500)
    r = planner.cycles_from_rows([_row(1, "Cold Reset", "LTPC", Comment="loops: 25")])
    eq(r["n"], 25)


@test(A, "S-017 the test case name wins over a column that says something else, and the clash is reported", "functional")
def _():
    r = planner.cycles_from_rows([_row(1, "Cold Reset - 500 cycles", "LTPC", Comment="200 cycles")])
    eq(r["n"], 500)
    eq(r["conflict"]["n"], 200)


@test(A, "S-017 no number is invented: ids, priorities and words without a count are ignored", "robustness")
def _():
    eq(planner.cycles_from_rows([_row(3112363, "S5 Powercycle Test Case", "LTPC", Priority="P1", Comment="every cycle re-read registers")]), None)
    eq(planner.cycles_from_rows([]), None)
    assert planner.is_loops_category("LTPC") and planner.is_loops_category(" ltpc ") and planner.is_loops_category("LTPc")
    assert not planner.is_loops_category("MMIO Lockdown - D02 Long-term power cycles") and not planner.is_loops_category("PMM")


# ---------------------------------------------------------------------------- S-017 in the proposal
LOOPS = lambda n: f"{n} Powercycling Loops"  # noqa: E731
SORANO_BASE = {"BIOS Type": "AMI BIOS", "Memory Configuration": "Fully Populated", "Operating System": "RHEL 9.5"}


def _sorano(platform, loops=None):
    return {**SORANO_BASE, "Platform(s)": platform, **({"Powercycling_Loops": loops} if loops else {})}


@test(A, "S-017 LTPC: history that already has the sheet's number of cycles is preferred", "functional")
def _():
    index = {1: [_occ(10, "Completed", "A", _sorano("Shale", LOOPS(300))), _occ(9, "Completed", "B", _sorano("Cinnabar", LOOPS(500)))]}
    with _Index(index):
        plans = planner.propose([_row(1, "Warm Reboot - 500 cycles", "LTPC")], "Cat", "newest", "", False, 102, family="Sorano")
    cfgs = plans[0]["testCases"][0]["configs"]
    eq([c["id"] for c in cfgs], ["B"])
    assert not cfgs[0].get("generated"), cfgs


@test(A, "S-017 LTPC: without history for that number the configuration is copied and only the loops change", "functional")
def _():
    index = {2: [_occ(10, "Completed", "A", _sorano("Shale", LOOPS(300)))]}
    with _Index(index):
        plans = planner.propose([_row(2, "Cold Reset - 500 cycles", "LTPC")], "Cat", "newest", "", False, 102, family="Sorano")
    c = plans[0]["testCases"][0]["configs"][0]
    eq(c["cfg"], _sorano("Shale", LOOPS(500)))
    assert c["id"] is None and c["generated"] and "Powercycling_Loops: 300 Powercycling Loops -> 500 Powercycling Loops" in c["changes"], c


@test(A, "S-017 LTPC: a history configuration without any loops value gets the number", "functional")
def _():
    index = {2: [_occ(10, "Completed", "A", _sorano("Shale"))]}
    with _Index(index):
        c = planner.propose([_row(2, "S5 Powercycle - 500 cycles", "LTPC")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]["configs"][0]
    eq(c["cfg"]["Powercycling_Loops"], LOOPS(500))
    assert "none -> 500" in c["changes"], c["changes"]


@test(A, "S-017 LTPC: with no number in the sheet the value comes from history and the note says so", "functional")
def _():
    index = {3: [_occ(10, "Completed", "A", _sorano("Shale", LOOPS(300)))]}
    with _Index(index):
        tc = planner.propose([_row(3, "Security Policy - Warm Reset", "LTPC")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]
    eq([c["id"] for c in tc["configs"]], ["A"])
    eq(tc["configs"][0]["cfg"]["Powercycling_Loops"], LOOPS(300))
    assert "taken from history" in tc["note"], tc["note"]


@test(A, "S-017 only LTPC test cases are changed: another category keeps its configuration", "functional")
def _():
    index = {4: [_occ(10, "Completed", "A", _sorano("Shale", LOOPS(300)))]}
    with _Index(index):
        tc = planner.propose([_row(4, "Something - 500 cycles", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]
    eq([c["id"] for c in tc["configs"]], ["A"])


@test(A, "S-017 the loops number also applies to a configuration made for Sorano from Turin history", "functional")
def _():
    index = {5: [_occ(10, "Completed", "T1", dict(TURIN_OPN))]}
    with _Index(index):
        tc = planner.propose([_row(5, "Warm Reboot - 500 cycles", "LTPC")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]
    c = tc["configs"][0]
    eq(c["cfg"]["Powercycling_Loops"], LOOPS(500))
    assert c["cfg"]["Platform(s)"] == "Shale" and c["id"] is None, c


# ---------------------------------------------------------------------------- S-013 Sorano from Turin
@test(A, "S-013 Turin configuration becomes a Sorano one: platform, no OPN, Turin C1, AMI BIOS, rest kept", "functional")
def _():
    index = {6: [_occ(10, "Completed", "T1", dict(TURIN_OPN))]}
    with _Index(index):
        c = planner.propose([_row(6, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]["configs"][0]
    eq(c["cfg"], {"BIOS Type": "AMI BIOS", "Platform(s)": "Shale", "Silicon Version": "Turin C1", "Memory Configuration": "Fully Populated"})
    assert c["id"] is None and c["generated"] and c["planId"] == 10, c
    for part in ("BIOS Type: EDKII BIOS -> AMI BIOS", "CPU-OPN removed", "Silicon Version: Turin C0 -> Turin C1"):
        assert part in c["changes"], c["changes"]


@test(A, "S-013 a configuration without a platform gets a Sorano platform", "functional")
def _():
    index = {7: [_occ(10, "Completed", "N1", {"BIOS Type": "AMI BIOS", "Memory Configuration": "Fully Populated"})]}
    with _Index(index):
        c = planner.propose([_row(7, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]["configs"][0]
    eq(c["cfg"]["Platform(s)"], "Shale")
    eq(c["cfg"]["Silicon Version"], "Turin C1")


@test(A, "S-013 the Sorano platforms are handed out in turn so their use stays even", "functional")
def _():
    index = {i: [_occ(10, "Completed", f"T{i}", dict(TURIN_OPN))] for i in range(20, 30)}
    with _Index(index):
        plans = planner.propose([_row(i, "X", "Quicklook") for i in range(20, 30)], "Cat", "newest", "", False, 102, family="Sorano")
    used = [c["cfg"]["Platform(s)"] for t in plans[0]["testCases"] for c in t["configs"]]
    eq(len(used), 10)
    counts = sorted(used.count(p) for p in planner.SORANO_PLATFORMS)
    eq(counts, [3, 3, 4])
    eq(used[:3], list(planner.SORANO_PLATFORMS))


@test(A, "S-013 several Turin configurations that become the same Sorano configuration are merged", "functional")
def _():
    a, b = dict(TURIN_OPN), {**TURIN_OPN, "Platform(s)": "Chalupa-2P", "CPU-OPN": "other"}
    index = {8: [_occ(10, "Completed", "T1", a), _occ(10, "Completed", "T2", b)]}
    with _Index(index):
        cfgs = planner.propose([_row(8, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]["configs"]
    eq(len(cfgs), 1)


@test(A, "S-013 the newest finished plan is used; an In Progress plan only when nothing finished exists", "functional")
def _():
    old, new = {**TURIN_OPN, "Memory Configuration": "OLD"}, {**TURIN_OPN, "Memory Configuration": "NEW"}
    index = {9: [_occ(10, "Completed", "T1", old), _occ(12, "Completed", "T2", new), _occ(15, "In Progress", "T3", {**TURIN_OPN, "Memory Configuration": "PROG"})],
             10: [_occ(15, "In Progress", "T3", {**TURIN_OPN, "Memory Configuration": "PROG"})]}
    with _Index(index):
        plans = planner.propose([_row(9, "X", "Quicklook"), _row(10, "Y", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")
    a, b = plans[0]["testCases"]
    eq((a["configs"][0]["cfg"]["Memory Configuration"], a["configs"][0]["planId"]), ("NEW", 12))
    eq((b["configs"][0]["cfg"]["Memory Configuration"], b["configs"][0]["planId"]), ("PROG", 15))
    assert "In Progress" in b["note"], b["note"]


@test(A, "S-013 a test case with no history at all gets the basic Sorano configuration", "functional")
def _():
    with _Index({}):
        tc = planner.propose([_row(11, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]
    eq(len(tc["configs"]), 1)
    eq(tc["configs"][0]["cfg"], {"BIOS Type": "AMI BIOS", "Silicon Version": "Turin C1", "Platform(s)": "Shale"})
    assert tc["configs"][0]["id"] is None and tc["configs"][0]["selected"], tc


@test(A, "S-013 a test case that already has Sorano history keeps those configurations unchanged", "functional")
def _():
    index = {12: [_occ(10, "Completed", "S1", _sorano("Cinnabar")), _occ(11, "Completed", "T1", dict(TURIN_OPN))]}
    with _Index(index):
        cfgs = planner.propose([_row(12, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")[0]["testCases"][0]["configs"]
    eq([c["id"] for c in cfgs], ["S1"])
    assert not cfgs[0].get("generated")


@test(A, "S-013 a Turin plan is not changed: no translation without the Sorano family", "functional")
def _():
    index = {13: [_occ(10, "Completed", "T1", dict(TURIN_OPN))]}
    with _Index(index):
        tc = planner.propose([_row(13, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin")[0]["testCases"][0]
    eq([c["id"] for c in tc["configs"]], ["T1"])
    with _Index({}):
        tc = planner.propose([_row(14, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin")[0]["testCases"][0]
    eq(tc["configs"], [])


@test(A, "S-013 copy from a plan the engineer names also makes the configurations Sorano, rotation continues", "functional")
def _():
    r = planner.configs_from_plan(F.P_QUICK, [F.TC_DDR], "Sorano", 2)
    got = r["found"][str(F.TC_DDR)]
    eq([c["cfg"]["Platform(s)"] for c in got], ["Sunstone", "Shale"])
    assert all(c["id"] is None and c["generated"] and c["cfg"]["Silicon Version"] == "Turin C1" for c in got), got
    eq([c["cfg"]["BIOS Type"] for c in got], ["AMI BIOS", "AMI BIOS"])


# ---------------------------------------------------------------------------- S-014 configurations that do not exist yet
def _plan_with(*cfgs):
    return {"name": "P", "testCases": [{"id": tc, "name": str(tc), "configs": [{"id": cid, "cfg": cfg, "selected": True} for cid, cfg in cs]}
                                       for tc, cs in cfgs]}


@test(A, "S-014 build_payload sends Id null for a new configuration and groups test cases that share it", "functional")
def _():
    new = _sorano("Shale")
    plan = _plan_with((1, [(None, new)]), (2, [(None, dict(new)), ("777", _sorano("Sunstone"))]))
    cfgs = planner.build_payload(plan, "o", 812955, "", "f", 102)["TestPlanTaskList"][0]["UserGroup"][0]["Config"]
    eq(len(cfgs), 2)
    eq((cfgs[0]["Id"], [t["Id"] for t in cfgs[0]["TC"]]), (None, [1, 2]))
    eq((cfgs[1]["Id"], [t["Id"] for t in cfgs[1]["TC"]]), ("777", [2]))


@test(A, "S-014 an existing ATM2 configuration with exactly the same name is reused", "functional")
def _():
    planner._CFG_CACHE.clear()
    fx.space_configs = {"150001": _sorano("Shale"), "150002": {**_sorano("Shale"), "Operating System": "Other"}}
    try:
        plan = _plan_with((1, [(None, _sorano("Shale"))]), (2, [(None, _sorano("Cinnabar"))]))
        r = planner.resolve_configs([plan], {})
        eq(r, {"resolved": 1, "new": 1})
        eq([c["id"] for t in plan["testCases"] for c in t["configs"]], ["150001", None])
        eq(planner.count_new_configs([plan]), 1)
    finally:
        fx.space_configs = {}
        planner._CFG_CACHE.clear()


@test(A, "S-014 when the same name exists twice the lowest id is used", "functional")
def _():
    planner._CFG_CACHE.clear()
    fx.space_configs = {"150009": _sorano("Shale"), "150003": _sorano("Shale")}
    try:
        plan = _plan_with((1, [(None, _sorano("Shale"))]))
        planner.resolve_configs([plan], {})
        eq(plan["testCases"][0]["configs"][0]["id"], "150003")
    finally:
        fx.space_configs = {}
        planner._CFG_CACHE.clear()


@test(A, "S-014 a failed configuration search is reported and nothing is created for that plan", "robustness")
def _():
    planner._CFG_CACHE.clear()
    fx.created.clear()
    old = planner.lookup_config_ids

    def boom(names):
        raise atm.AtmError(500, "search down")

    planner.lookup_config_ids = boom
    try:
        plans = [_plan_with((1, [(None, _sorano("Shale"))]))]
        res = server.job_create(_noop, plans, {"targetFolderId": 812955, "subFolder": "", "owner": "tester", "sourceFolderId": 102})
    finally:
        planner.lookup_config_ids = old
    assert not res[0]["ok"] and "look up" in res[0]["error"], res
    eq(fx.created, [])


@test(A, "S-014 creating plans: existing configurations are reused, new ones made once and reused by later plans", "io")
def _():
    planner._CFG_CACHE.clear()
    fx.created.clear()
    fx.created_exports.clear()
    fx.space_configs = {"150001": _sorano("Shale")}
    try:
        new = _sorano("Cinnabar")
        plans = [{**_plan_with((1, [(None, _sorano("Shale")), (None, new)])), "name": "Sorano plan A"},
                 {**_plan_with((2, [(None, dict(new))])), "name": "Sorano plan B"}]
        res = server.job_create(_noop, plans, {"targetFolderId": 812955, "subFolder": "", "owner": "tester", "sourceFolderId": 102})
    finally:
        fx.space_configs = {}
        planner._CFG_CACHE.clear()
    assert all(r["ok"] for r in res), res
    a = fx.created[0]["TestPlanTaskList"][0]["UserGroup"][0]["Config"]
    b = fx.created[1]["TestPlanTaskList"][0]["UserGroup"][0]["Config"]
    eq(a[0]["Id"], "150001")                  # existing configuration reused
    eq(a[1]["Id"], None)                      # new: ATM2 makes it
    made = fx.created_exports[900001]["TestPlanTaskList"][0]["UserGroup"][0]["Config"][1]["Id"]
    eq(b[0]["Id"], made)                      # the second plan reuses the one ATM2 just made
    eq((res[0]["newConfigs"], res[1]["newConfigs"]), (1, 0))


@test(A, "S-014 the preview resolves configurations without sending anything", "functional")
def _():
    planner._CFG_CACHE.clear()
    fx.created.clear()
    fx.space_configs = {"150001": _sorano("Shale")}
    try:
        plan = _plan_with((1, [(None, _sorano("Shale")), (None, _sorano("Sunstone"))]))
        status, _, body = fx.http("POST", "/api/preview", {"plans": [plan]})
    finally:
        fx.space_configs = {}
        planner._CFG_CACHE.clear()
    eq(status, 200)
    cfgs = body["plans"][0]["payload"]["TestPlanTaskList"][0]["UserGroup"][0]["Config"]
    eq([c["Id"] for c in cfgs], ["150001", None])
    eq(body["plans"][0]["newConfigs"], 1)
    eq(fx.created, [])


# ---------------------------------------------------------------------------- the assistant must not undo these rules
@test(A, "the AI assistant keeps configurations the tool generated and does not ask the model about them", "functional")
def _():
    index = {6: [_occ(10, "Completed", "T1", dict(TURIN_OPN))]}
    with _Index(index):
        plans = planner.propose([_row(6, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano")
    before = plans[0]["testCases"][0]["configs"]
    fx.llm_calls.clear()
    result = assistant.configure(_noop, plans, "choose the best", [], 102)
    eq(fx.llm_calls, [])
    tc = result["plans"][0]["testCases"][0]
    eq(tc["configs"], before)
    eq(result["plans"][0]["family"], "Sorano")
    assert "SCENARIOS.md" in tc["rationale"], tc["rationale"]


# ---------------------------------------------------------------------------- S-018 every combination for Turin
def _turin(platform, bios, plan=10, cid=None, extra=None):
    cfg = {"BIOS Type": bios, "Platform(s)": platform, "Silicon Version": "Turin C1", **(extra or {})}
    return _occ(plan, "Completed", cid or f"{platform}-{bios}-{plan}", cfg)


def _combos(entries):
    return sorted(e["combo"] for e in entries)


@test(A, "S-018 platform and BIOS classes of Turin configurations", "functional")
def _():
    eq([planner.platform_class({"Platform(s)": p}) for p in ("Galena-1P", "Purico-1P", "Volcano-2P", "Chalupa-2P", "Galena", "Volcano", "Shale")],
       ["1P", "1P", "2P", "2P", "1P", "2P", None])
    eq([planner.bios_class({"BIOS Type": b}) for b in ("AMI BIOS", "EDKII BIOS", "edkii", "")], ["AMI", "EDKII", "EDKII", None])


@test(A, "S-018 a test case with all four combinations in history gets exactly those configurations", "functional")
def _():
    index = {1: [_turin("Galena-1P", "AMI BIOS"), _turin("Purico-1P", "EDKII BIOS"), _turin("Volcano-2P", "AMI BIOS"), _turin("Chalupa-2P", "EDKII BIOS")]}
    with _Index(index):
        tc = planner.propose([_row(1, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)[0]["testCases"][0]
    eq(_combos(tc["configs"]), ["1P/AMI", "1P/EDKII", "2P/AMI", "2P/EDKII"])
    assert not any(c.get("generated") for c in tc["configs"]), tc["configs"]
    assert "4 configuration(s) from history, 0 made" in tc["note"], tc["note"]


@test(A, "S-018 a missing combination is made from the nearest configuration with a Turin platform", "functional")
def _():
    index = {2: [_turin("Galena-1P", "AMI BIOS", extra={"Memory Configuration": "Fully Populated"})]}
    with _Index(index):
        cfgs = planner.propose([_row(2, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)[0]["testCases"][0]["configs"]
    eq(_combos(cfgs), ["1P/AMI", "1P/EDKII", "2P/AMI", "2P/EDKII"])
    by = {c["combo"]: c for c in cfgs}
    assert not by["1P/AMI"].get("generated") and by["1P/AMI"]["id"] == "Galena-1P-AMI BIOS-10"
    eq(by["1P/EDKII"]["cfg"], {"BIOS Type": "EDKII BIOS", "Platform(s)": "Galena-1P", "Silicon Version": "Turin C1", "Memory Configuration": "Fully Populated"})
    for combo in ("2P/AMI", "2P/EDKII"):
        c = by[combo]
        assert c["generated"] and c["id"] is None and c["cfg"]["Platform(s)"] in ("Volcano-2P", "Chalupa-2P"), c
        eq(c["cfg"]["Memory Configuration"], "Fully Populated")
    eq(by["2P/EDKII"]["cfg"]["BIOS Type"], "EDKII BIOS")
    assert all(planner.cfg_in_family(c["cfg"], "Turin") for c in cfgs)


@test(A, "S-018 made 2P / 1P platforms are handed out in turn", "functional")
def _():
    index = {i: [_turin("Galena-1P", "AMI BIOS", plan=10 + i, cid=f"G{i}")] for i in range(3, 7)}
    with _Index(index):
        plans = planner.propose([_row(i, "X", "Quicklook") for i in range(3, 7)], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)
    made_2p = [c["cfg"]["Platform(s)"] for t in plans[0]["testCases"] for c in t["configs"] if c["combo"] == "2P/AMI"]
    eq(made_2p, ["Volcano-2P", "Chalupa-2P", "Volcano-2P", "Chalupa-2P"])


@test(A, "S-018 a test case with no Turin history gets the basic configuration for every combination", "functional")
def _():
    with _Index({}):
        cfgs = planner.propose([_row(7, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)[0]["testCases"][0]["configs"]
    eq(_combos(cfgs), ["1P/AMI", "1P/EDKII", "2P/AMI", "2P/EDKII"])
    assert all(c["id"] is None and c["generated"] and c["cfg"]["Silicon Version"] == "Turin C1" for c in cfgs), cfgs
    eq({c["cfg"]["BIOS Type"] for c in cfgs}, {"AMI BIOS", "EDKII BIOS"})


@test(A, "S-018 the newest plan that has a combination is the one used for it", "functional")
def _():
    index = {8: [_turin("Galena-1P", "AMI BIOS", plan=10, cid="OLD"), _turin("Purico-1P", "AMI BIOS", plan=20, cid="NEW"),
                 _turin("Volcano-2P", "AMI BIOS", plan=5, cid="V")]}
    with _Index(index):
        cfgs = planner.propose([_row(8, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)[0]["testCases"][0]["configs"]
    eq([c["id"] for c in cfgs if c["combo"] == "1P/AMI"], ["NEW"])


@test(A, "S-018 without the option nothing changes, and a Sorano plan ignores it", "functional")
def _():
    index = {9: [_turin("Galena-1P", "AMI BIOS", cid="G")]}
    with _Index(index):
        plain = planner.propose([_row(9, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Turin")[0]["testCases"][0]["configs"]
        sor = planner.propose([_row(9, "X", "Quicklook")], "Cat", "newest", "", False, 102, family="Sorano", all_combinations=True)[0]["testCases"][0]["configs"]
    eq([c["id"] for c in plain], ["G"])
    assert all("combo" not in c for c in plain + sor)


@test(A, "S-018 LTPC: the power cycles are applied to every combination too", "functional")
def _():
    index = {10: [_turin("Galena-1P", "AMI BIOS", cid="G", extra={"Powercycling_Loops": "300 Powercycling Loops"})]}
    with _Index(index):
        cfgs = planner.propose([_row(10, "Warm Reboot - 500 cycles", "LTPC")], "Cat", "newest", "", False, 102, family="Turin", all_combinations=True)[0]["testCases"][0]["configs"]
    eq(len(cfgs), 4)
    assert all(c["cfg"]["Powercycling_Loops"] == "500 Powercycling Loops" for c in cfgs), cfgs


@test(A, "S-019 a test case that is not Released gets a warning note", "functional")
def _():
    index = {11: [_turin("Galena-1P", "AMI BIOS", cid="G")]}
    with _Index(index):
        draft = planner.propose([_row(11, "X", "Quicklook", **{"Test Case Status": "Draft"})], "Cat", "newest", "", False, 102, family="Turin")[0]["testCases"][0]
        rel = planner.propose([_row(11, "X", "Quicklook", **{"Test Case Status": "Released"})], "Cat", "newest", "", False, 102, family="Turin")[0]["testCases"][0]
    assert "status is Draft" in draft["note"] and "Released" in draft["note"], draft["note"]
    eq(rel["note"], "")
