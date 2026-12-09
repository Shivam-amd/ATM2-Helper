"""Backend tests: simple lookups answered from the local cache without the LLM (ui/lookup.py)."""
from __future__ import annotations

import chat
import fixtures as F
from fixtures import fx
from harness import test
from test_be_core import eq

A = "BE-LKP"


def _noop(*a):
    pass


def _ask(message, history=None, context=None):
    fx.llm_calls.clear()
    return chat.handle(_noop, message, history or [], [], [], "ask", 102, context or {})


def _direct(message, **kw):
    r = _ask(message, **kw)
    assert r.get("fromCache") is True, f"expected a cache answer for {message!r}, got: {r['answer'][:200]}"
    eq(fx.llm_calls, [], "no LLM call expected;")
    return r


def _llm(message, **kw):
    fx.llm_mode = "ok"
    r = _ask(message, **kw)
    assert not r.get("fromCache"), f"{message!r} must go to the LLM path"
    assert fx.llm_calls, f"{message!r} should have called the LLM"
    return r


@test(A, "history of a test case by id: newest first, limited to N, no LLM call")
def _():
    r = _direct(f"Show the last 2 runs of test case {F.TC_DDR}")
    a = r["answer"]
    assert a.startswith(f"**Last 2 of 3 scanned plans with test case {F.TC_DDR} \"DDR Training Retry Count\""), a
    assert a.index(f"Plan {F.P_INPROG}") < a.index(f"Plan {F.P_QPATCH3}"), a
    assert f"Plan {F.P_QUICK}" not in a, a
    assert "1 older plans not shown" in a, a
    eq([s["key"] for s in r["sources"]], [str(F.P_INPROG), str(F.P_QPATCH3)])


@test(A, "history of a test case: statuses, folders and configurations are shown")
def _():
    a = _direct(f"history of test case {F.TC_DDR}")["answer"]
    assert a.startswith(f"**3 scanned plans with test case {F.TC_DDR}"), a
    assert "Completed" in a and "In Progress" in a and "Folder: Turin/PI-2026/Patch Testing" in a, a
    assert f"Config {F.K1}: AMI BIOS | Fully Populated | Volcano-2P | Turin C1" in a, a
    assert f"Config {F.K4}:" in a and "Chalupa-2P" in a, a


@test(A, "history of a test case by name")
def _():
    a = _direct("history of DDR Training Retry Count")["answer"]
    assert f"test case {F.TC_DDR}" in a and f"Plan {F.P_QUICK}" in a, a


@test(A, "history by name needs a history word: a plain sentence goes to the LLM")
def _():
    _llm("DDR Training Retry Count")


@test(A, "history: generated plans (GeneratedTP) are never listed", "security")
def _():
    a = _direct(f"all history of test case {F.TC_DDR}")["answer"]
    assert str(F.P_GEN1) not in a and str(F.P_GEN2) not in a, a


@test(A, "history: a project named in the question narrows the list and is reported")
def _():
    r = _direct(f"last 3 runs of test case {F.TC_DDR} in Turin")
    assert "in Turin" in r["answer"].splitlines()[0], r["answer"]
    eq((r["projects"], r["projectWhy"]), (["Turin"], "named in the question"))


@test(A, "history: a named project with no scanned plans for the test case falls back to everything, with a note")
def _():
    a = _direct(f"history of test case {F.TC_DDR} in Venice")["answer"]
    assert "no scanned plan in Venice has this test case" in a and f"Plan {F.P_QUICK}" in a, a


@test(A, "details of a plan: configurations with their test cases")
def _():
    r = _direct(f"What configurations are in plan {F.P_QUICK}?")
    a = r["answer"]
    assert a.startswith(f"**Plan {F.P_QUICK} \"Quicklook\" - Completed (Turin)**"), a
    assert "owner alice; release Patch-1" in a and "2 test cases, 2 configurations" in a, a
    assert f"**Config {F.K1}** - AMI BIOS | Fully Populated | Volcano-2P | Turin C1 - 2 test cases" in a, a
    assert f"{F.TC_PCIE} \"PCIe Link Speed\"" in a, a
    eq([s["key"] for s in r["sources"]], [str(F.P_QUICK)])


@test(A, "details of a plan: asking for its test cases lists the test cases")
def _():
    a = _direct(f"which test cases are in plan {F.P_QUICK}")["answer"]
    assert f"**{F.TC_DDR} \"DDR Training Retry Count\"** - configs {F.K1}, {F.K2}" in a, a


@test(A, "the cache answer needs neither the LLM nor ATM2", "robustness")
def _():
    fx.llm_mode = "error"
    fx.calls.clear()
    try:
        r = chat.handle(_noop, f"configurations of plan {F.P_QUICK}", [], [], [], "ask", 102, {})
        assert r.get("fromCache") is True
        eq(fx.calls, [], "no ATM2 call expected;")
    finally:
        fx.llm_mode = "ok"


@test(A, "complex questions go to the LLM: comparison, count, why, recommendation")
def _():
    for q in (f"compare plan {F.P_QUICK} and plan {F.P_QPATCH3}", f"how many plans ran test case {F.TC_DDR}",
              f"why did test case {F.TC_DDR} use two configurations", f"which config is best for test case {F.TC_DDR}"):
        _llm(q)


@test(A, "a filter the cache answer cannot apply (BIOS, platform) goes to the LLM", "robustness")
def _():
    _llm(f"last 5 runs of test case {F.TC_DDR} on EDKII")
    _llm(f"history of test case {F.TC_DDR} with Volcano")


@test(A, "unknown ids, several ids, plans that were not scanned and follow-ups go to the LLM path", "robustness")
def _():
    for q in ("history of test case 999999", f"history of test case {F.TC_DDR} and {F.TC_PCIE}", f"details of plan {F.V_QL}",
              "and the second one?"):
        r = _ask(q)
        assert not r.get("fromCache"), q


@test(A, "a plan id that is also a test case id is resolved by the wording", "robustness")
def _():
    import lookup
    idx = lookup._index()
    clash = 777777
    plan = dict(idx["plans"][F.P_QUICK])
    try:
        idx["plans"][clash] = plan
        idx["by_tc"][clash] = [plan]
        eq(lookup._classify(f"plan {clash}", idx), ("plan", clash))
        eq(lookup._classify(f"test case {clash}", idx), ("tc", clash))
    finally:
        idx["plans"].pop(clash, None)
        idx["by_tc"].pop(clash, None)
        lookup._state["sig"] = None


@test(A, "the index is built once per cache state", "io")
def _():
    import lookup
    first = lookup._index()
    assert lookup._index() is first
