"""Live, read-only checks against the REAL running application (port 8765), real ATM2 and the real LLM gateway.

Nothing here creates, changes or deletes anything in ATM2. Skipped automatically when the server or VPN is unavailable.
"""
from __future__ import annotations

import http.client
import json
import time
from pathlib import Path

from harness import Skip, test

A = "LIVE"
HOST, PORT = "127.0.0.1", 8765
ROOT = Path(__file__).resolve().parent.parent


def call(method, path, body=None, timeout=120):
    try:
        conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
        h = {"X-Requested-With": "ATM2-UI"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        raw = r.read().decode("utf-8", "replace")
        conn.close()
    except OSError as err:
        raise Skip(f"server on {PORT} not reachable: {err}")
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw


def job(path, body, timeout=600):
    status, data = call("POST", path, body)
    assert status == 200, data
    end = time.time() + timeout
    while time.time() < end:
        _, j = call("GET", f"/api/job/{data['jobId']}")
        if j["status"] != "running":
            return j
        time.sleep(2)
    raise AssertionError("job timed out")


@test(A, "real server serves the page", "integration")
def _():
    status, body = call("GET", "/")
    assert status == 200 and "ATM2 Helper" in body


@test(A, "real settings: token present but never returned", "integration")
def _():
    status, s = call("GET", "/api/settings")
    assert status == 200 and s["tokenSet"] is True and "token" not in s, s
    env = (ROOT / ".env").read_text(encoding="utf-8", errors="replace")
    secrets = [l.split("=", 1)[1].strip().strip('"') for l in env.splitlines() if l.startswith(("ATM_API_KEY=", "LLM_API_KEY="))]
    text = json.dumps(s)
    assert all(sec and sec not in text for sec in secrets)


@test(A, "real ATM2 connection test succeeds (VPN)", "integration")
def _():
    status, r = call("POST", "/api/test-connection", {})
    if not r.get("ok"):
        raise Skip(f"ATM2 not reachable: {r}")


@test(A, "real ATM2 structure is cached: 16 projects, ~30K plans", "integration")
def _():
    t = call("GET", "/api/tree")[1]
    plans = sum(p["plans"] for p in t["projects"])
    assert t["available"] and len(t["projects"]) >= 10 and plans > 20000, (len(t["projects"]), plans)
    names = {p["name"] for p in t["projects"]}
    assert {"Turin", "Venice"} <= names, names


@test(A, "real scope info for the configured folder is consistent", "integration")
def _():
    sid = call("GET", "/api/settings")[1]["sourceFolderId"]
    s = call("POST", "/api/scope", {"folderId": int(sid)})[1]
    assert s["plans"] >= s["uncached"] >= 0, s


@test(A, "real RAG index covers the whole superset by name", "integration")
def _():
    s = call("GET", "/api/rag")[1]
    assert s["plans"] > 20000 and s["treeReady"] and s["projects"] >= 10, s


@test(A, "real LLM is configured (key hidden)", "integration")
def _():
    s = call("GET", "/api/llm")[1]
    assert s["configured"] and s["model"], s


@test(A, "real propose + preview for a cached test case (nothing is sent)", "integration")
def _():
    cache = sorted((ROOT / "ui" / "cache" / "plans").glob("*.json"))
    tc = None
    for f in cache:
        rec = json.loads(f.read_text(encoding="utf-8"))
        if (rec.get("status") or "").lower() in ("completed", "closed") and rec.get("entries"):
            tc = rec["entries"][0]["tc"]
            break
    if tc is None:
        raise Skip("no finished plan cached")
    rows = [{"IP Domain Category": "LiveCheck", "Test Case": "live", "Test Case ID": str(tc)}]
    plans = call("POST", "/api/propose", {"rows": rows, "categoryColumn": "IP Domain Category"})[1]["plans"]
    assert plans and plans[0]["testCases"][0]["configs"], "no configuration found for a cached test case"
    prev = call("POST", "/api/preview", {"plans": plans, "sourceFile": "live-test"})[1]
    assert prev["plans"][0]["tasks"] >= 1 and prev["plans"][0]["payload"]["Status"] == "Drafted"


@test(A, "real create without confirmation is refused", "security")
def _():
    status, body = call("POST", "/api/create", {"plans": []})
    assert status == 400, (status, body)


@test(A, "real LLM answers the Breithorn history question in the new layout", "integration")
def _():
    if not call("GET", "/api/llm")[1]["configured"]:
        raise Skip("LLM not configured")
    j = job("/api/chat", {"message": "Can you share me the last 5 history of the test DDR Training Retry Count Test case for Breithorn",
                          "history": [], "plans": [], "known": [], "mode": "ask", "context": {"fileName": ""}}, timeout=420)
    if j["status"] != "done":
        raise Skip(f"LLM gateway did not answer: {j['error']}")
    r = j["result"]
    answer = r["answer"]
    assert "\n" in answer and answer.lstrip().startswith("**"), answer[:200]
    assert answer.count("\n- ") >= 2, "bullets expected"
    assert r["sources"], "sources expected"
