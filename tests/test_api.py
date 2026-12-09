"""HTTP/API tests against the real request handler (in-process server on port 8799) with fake ATM2 and fake LLM."""
from __future__ import annotations

import concurrent.futures
import json
import time

import atm
import fixtures as F
import planner
from fixtures import fx, make_workbook, sheet_rows
from harness import add_case, test
from test_be_core import eq

A = "API"


def get(path, **kw):
    return fx.http("GET", path, **kw)


def post(path, body=None, **kw):
    return fx.http("POST", path, body, **kw)


def settings_reset():
    fx.write_settings()


# ---------------------------------------------------------------------------- static files and routing
@test(A, "GET / serves the page with security headers")
def _():
    status, headers, body = get("/")
    eq(status, 200)
    assert "<title>ATM2 Helper</title>" in body
    eq(headers["x-content-type-options"], "nosniff")
    assert "default-src 'self'" in headers["content-security-policy"]
    eq(headers["cache-control"], "no-store")
    assert headers["content-type"].startswith("text/html")


def _static(path, ctype):
    def run():
        status, headers, _ = get(path)
        eq(status, 200)
        assert headers["content-type"].startswith(ctype), headers["content-type"]
    return run


for _p, _c in [("/app.js", "text/javascript"), ("/chat.js", "text/javascript"), ("/theme.css", "text/css"), ("/amd-logo.png", "image/png"),
               ("/index.html", "text/html")]:
    add_case(A, f"static file {_p} served as {_c}", _static(_p, _c), "functional")


def _traversal(path):
    def run():
        status, _, body = get(path)
        assert status in (403, 404), f"{status} for {path}"
        assert "FAKE" not in str(body) and "ATM_API_KEY" not in str(body)
    return run


for _p in ["/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "/....//server.py", "/..\\server.py", "/static/../../.env", "/%2e%2e%2f.env", "/index.html%00.png"]:
    add_case(A, f"path traversal attempt {_p!r} is refused", _traversal(_p), "security")


@test(A, "unknown path returns a JSON 404", "functional")
def _():
    status, _, body = get("/nope")
    eq((status, body), (404, {"error": "Not found"}))


@test(A, "unknown POST path returns 404", "functional")
def _():
    eq(post("/api/nope", {})[0], 404)


@test(A, "a foreign Host header is refused (DNS-rebinding protection)", "security")
def _():
    eq(get("/api/settings", host="evil.example.com")[0], 403)
    eq(get("/", host="127.0.0.1:1")[0], 403)


@test(A, "localhost host header is accepted", "functional")
def _():
    eq(get("/api/settings", host=f"localhost:{fx.port}")[0], 200)


@test(A, "POST without the X-Requested-With header is refused (CSRF)", "security")
def _():
    eq(post("/api/settings", {}, ajax=False)[0], 403)
    eq(post("/api/scan", {}, ajax=False)[0], 403)


@test(A, "POST with a foreign Host is refused", "security")
def _():
    eq(post("/api/settings", {}, host="evil.example.com")[0], 403)


@test(A, "unsupported methods do not crash the server", "robustness")
def _():
    for method in ("PUT", "DELETE", "PATCH"):
        status, _, _ = fx.http(method, "/api/settings", raw=b"{}")
        assert status in (501, 405, 404), status
    eq(get("/api/settings")[0], 200)


# ---------------------------------------------------------------------------- settings / connection
@test(A, "GET /api/settings returns public settings without the token", "security")
def _():
    status, _, body = get("/api/settings")
    eq(status, 200)
    assert "token" not in body and F.FAKE_TOKEN not in json.dumps(body)
    eq((body["sourceFolderId"], body["tokenSet"], body["tokenUser"]), ("102", True, "tester"))


@test(A, "POST /api/settings saves and echoes the settings")
def _():
    status, _, body = post("/api/settings", {"sourceFolderId": "103", "targetFolderId": "812955", "owner": "tester"})
    eq((status, body["sourceFolderId"]), (200, "103"))
    settings_reset()


def _bad_settings(body):
    def run():
        status, _, out = post("/api/settings", body)
        eq(status, 400)
        assert "error" in out
        eq(get("/api/settings")[2]["sourceFolderId"], "102", "invalid input must not be saved;")
    return run


for _b in [{"sourceFolderId": "abc"}, {"spaceId": "1; DROP"}, {"baseUrl": "javascript:alert(1)"}, {"subFolder": "../../etc"},
           {"targetFolderId": "-1"}, {"owner": "x", "supersetFolderId": "1.5"}]:
    add_case(A, f"POST /api/settings rejects {json.dumps(_b)[:50]}", _bad_settings(_b), "security")


@test(A, "POST /api/test-connection reports success", "functional")
def _():
    eq(post("/api/test-connection", {})[2], {"ok": True})


@test(A, "POST /api/test-connection reports ATM2 failures without raising", "robustness")
def _():
    fx.api_error = atm.AtmError(401, "token expired")
    try:
        status, _, body = post("/api/test-connection", {})
        eq((status, body["ok"], body["status"]), (200, False, 401))
        assert "expired" in body["message"]
    finally:
        fx.api_error = None


@test(A, "invalid JSON body returns 400 (not a dropped connection)", "robustness")
def _():
    status, _, body = fx.http("POST", "/api/settings", raw=b"{not json", headers={"Content-Type": "application/json"})
    eq(status, 400)


@test(A, "a JSON array instead of an object is a 400, not a 500", "robustness")
def _():
    status, _, body = fx.http("POST", "/api/propose", raw=b"[1,2,3]", headers={"Content-Type": "application/json"})
    eq(status, 400, f"body={body};")


@test(A, "an oversized JSON body is refused", "robustness")
def _():
    status, _, _ = fx.http("POST", "/api/settings", raw=b'{"owner":"' + b"x" * (5 * 1024 * 1024 + 10) + b'"}')
    eq(status, 400)


@test(A, "a non-numeric Content-Length is refused", "robustness")
def _():
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", fx.port, timeout=10)
    conn.putrequest("POST", "/api/settings")
    conn.putheader("X-Requested-With", "ATM2-UI")
    conn.putheader("Content-Length", "abc")
    conn.endheaders()
    status = conn.getresponse().status
    conn.close()
    assert status in (400, 411), status


# ---------------------------------------------------------------------------- status endpoints
@test(A, "GET /api/llm reports configuration without the key", "security")
def _():
    status, _, body = get("/api/llm")
    eq((status, body["configured"], body["model"]), (200, True, "fake-model"))
    assert "fake-llm-key" not in json.dumps(body)


@test(A, "GET /api/rag summarises the index")
def _():
    body = get("/api/rag")[2]
    eq((body["plans"], body["projects"], body["indexedPlans"]), (11, 3, 5))


@test(A, "GET /api/tree lists projects, folders and the current scope's project")
def _():
    body = get("/api/tree")[2]
    eq((body["available"], body["supersetId"], body["scopeProject"]), (True, "66744", "Turin"))
    eq([p["name"] for p in body["projects"]], ["Stones-Genoa", "Turin", "Venice"])
    assert any(f["id"] == 102 and f["project"] == "Turin" and f["plans"] == 6 for f in body["folders"]), body["folders"]
    assert all(f["plans"] > 0 for f in body["folders"]), "folders without plans must be hidden"


@test(A, "GET /api/cache counts the cached plans")
def _():
    body = get("/api/cache")[2]
    assert body["plans"] == 6 and body["newest"], body


@test(A, "POST /api/tree/detect recognises a project in free text", "io")
def _():
    eq(post("/api/tree/detect", {"text": "Genoa regression"})[2], {"projects": ["Stones-Genoa"]})
    eq(post("/api/tree/detect", {"text": "nothing"})[2], {"projects": []})
    eq(post("/api/tree/detect", {})[2], {"projects": []})


@test(A, "POST /api/scope returns plan counts and the scan estimate")
def _():
    eq(post("/api/scope", {"folderId": 102})[2], {"plans": 6, "uncached": 1, "estimateSeconds": 0})
    eq(post("/api/scope", {"folderId": "100"})[2]["plans"], 7)


def _bad_scope(body):
    def run():
        eq(post("/api/scope", body)[0], 400)
    return run


for _b in [{}, {"folderId": "abc"}, {"folderId": None}, {"folderId": [1]}]:
    add_case(A, f"POST /api/scope rejects {json.dumps(_b)}", _bad_scope(_b), "robustness")


@test(A, "POST /api/tree/refresh runs as a job and reports counts")
def _():
    job = fx.post_job("/api/tree/refresh", {})
    eq((job["status"], job["result"]), ("done", {"nodes": len(F.NODES), "plans": 13}))


# ---------------------------------------------------------------------------- upload
def _upload(name, data, ctype="application/octet-stream"):
    return fx.http("POST", f"/api/upload?name={name}", raw=data, headers={"Content-Type": ctype})


@test(A, "upload of a valid workbook is parsed in a job")
def _():
    data = make_workbook(fx.tmp / "up.xlsx").read_bytes()
    status, _, body = _upload("scoping.xlsx", data)
    eq((status, body["fileName"]), (200, "scoping.xlsx"))
    job = fx.job(body["jobId"])
    eq(job["status"], "done")
    eq((job["result"]["sheet"], len(job["result"]["rows"])), ("TurinPI-100B Scoping", 4))
    assert not list(fx.tmp.joinpath("uploads").glob("*")), "uploaded file must be deleted after parsing"


def _bad_ext(name):
    def run():
        status, _, body = _upload(name, b"data")
        eq(status, 400)
        assert "xlsx" in body["error"].lower()
    return run


for _n in ["evil.exe", "notes.txt", "script.js", "archive.xlsx.zip", "noextension", "x.html"]:
    add_case(A, f"upload of {_n!r} is refused", _bad_ext(_n), "security")


@test(A, "upload with an empty body is refused", "robustness")
def _():
    status, _, body = _upload("empty.xlsx", b"")
    eq(status, 400)


@test(A, "upload larger than 30 MB is refused with a readable error", "robustness")
def _():
    status, _, body = _upload("huge.xlsx", b"0" * (31 * 1024 * 1024))
    eq(status, 400)
    assert "30 MB" in body["error"]


@test(A, "upload file name is sanitised (no path traversal)", "security")
def _():
    data = make_workbook(fx.tmp / "up2.xlsx").read_bytes()
    status, _, body = _upload("..%2F..%2Fevil%20name%3B.xlsx", data)
    eq(status, 200)
    assert "/" not in body["fileName"] and "\\" not in body["fileName"] and ";" not in body["fileName"], body["fileName"]
    fx.job(body["jobId"])


@test(A, "upload of a workbook without the required columns yields a job error", "robustness")
def _():
    data = make_workbook(fx.tmp / "up3.xlsx", header=["a", "b"], rows=[[1, 2]]).read_bytes()
    job = fx.job(_upload("bad.xlsx", data)[2]["jobId"])
    eq(job["status"], "error")
    assert "Test Case" in job["error"]


@test(A, "upload of a corrupt file yields a job error (not a hung job)", "robustness")
def _():
    import excel_reader
    old = excel_reader._sheets_excel_com

    def fail(p):
        raise RuntimeError("Could not open the workbook with Excel: corrupt")
        yield  # pragma: no cover
    excel_reader._sheets_excel_com = fail
    try:
        job = fx.job(_upload("corrupt.xlsx", b"garbage bytes")[2]["jobId"])
    finally:
        excel_reader._sheets_excel_com = old
    eq(job["status"], "error")


# ---------------------------------------------------------------------------- scan / propose / preview
@test(A, "POST /api/scan reads the configured source folder")
def _():
    fx.build(scan=False)
    job = fx.post_job("/api/scan", {})
    eq((job["status"], job["result"]["plans"], job["result"]["errors"]), ("done", 6, 1))
    assert job["result"]["namesAdded"] >= 1


@test(A, "POST /api/propose returns plans for selected rows")
def _():
    status, _, body = post("/api/propose", {"rows": sheet_rows(), "categoryColumn": "IP Domain Category", "strategy": "newest"})
    eq(status, 200)
    eq(sorted(p["name"] for p in body["plans"]), ["DDR", "PCIe"])


def _bad_propose(body):
    def run():
        status, _, out = post("/api/propose", body)
        eq(status, 400, f"{out};")
    return run


for _b in [{}, {"rows": []}, {"rows": "x", "categoryColumn": "A"}, {"rows": [{"Test Case ID": "abc"}], "categoryColumn": "A"}]:
    add_case(A, f"POST /api/propose rejects {json.dumps(_b)[:60]}", _bad_propose(_b), "robustness")


@test(A, "POST /api/propose honours strategy=all and excelFilter", "functional")
def _():
    body = post("/api/propose", {"rows": sheet_rows(), "categoryColumn": "IP Domain Category", "strategy": "all", "excelFilter": True})[2]
    ddr = next(p for p in body["plans"] if p["name"] == "DDR")
    first = next(t for t in ddr["testCases"] if t["id"] == F.TC_DDR)
    eq([c["id"] for c in first["configs"]], [F.K1])


def _plan_json():
    plans = post("/api/propose", {"rows": sheet_rows(), "categoryColumn": "IP Domain Category"})[2]["plans"]
    return plans


@test(A, "POST /api/preview builds payloads and sends nothing to ATM2")
def _():
    fx.created.clear()
    status, _, body = post("/api/preview", {"plans": _plan_json(), "sourceFile": "sheet.xlsx"})
    eq(status, 200)
    eq(sorted(p["name"] for p in body["plans"]), ["DDR", "PCIe"])
    assert all(p["tasks"] > 0 for p in body["plans"] if p["name"] == "DDR")
    eq(fx.created, [], "preview must never create a plan;")


@test(A, "POST /api/preview with a malformed plan is a 400", "robustness")
def _():
    eq(post("/api/preview", {"plans": [{"nope": 1}]})[0], 400)


# ---------------------------------------------------------------------------- create
@test(A, "POST /api/create requires confirm=true", "security")
def _():
    fx.created.clear()
    status, _, body = post("/api/create", {"plans": _plan_json()})
    eq(status, 400)
    eq(post("/api/create", {"plans": _plan_json(), "confirm": "true"})[0], 400, "string 'true' is not confirmation;")
    eq(fx.created, [])


@test(A, "POST /api/create requires an owner", "robustness")
def _():
    fx.write_settings(owner="")
    old = atm.load_env
    atm.load_env = lambda: {"ATM_API_KEY": F.make_jwt({"x": 1}), "LLM_BASE_URL": "https://llm.test/v1", "LLM_API_KEY": "k", "LLM_MODEL": "m"}
    try:
        status, _, body = post("/api/create", {"plans": _plan_json(), "confirm": True})
        eq(status, 400)
        assert "Owner" in body["error"]
    finally:
        atm.load_env = old
        settings_reset()


@test(A, "POST /api/create creates the plans in the target folder with the right payload")
def _():
    fx.created.clear()
    job = fx.post_job("/api/create", {"plans": _plan_json(), "confirm": True, "sourceFile": "sheet.xlsx"})
    eq(job["status"], "done")
    results = job["result"]
    assert all(r["ok"] for r in results), results
    eq(sorted(p["Name"] for p in fx.created), ["DDR", "PCIe"])
    p = fx.created[0]
    eq((p["FolderId"], p["Owner"], p["Status"], p["TestPlanType"]), (812955, "tester", "Drafted", "Manual"))
    assert results[0]["planId"] >= 900001


@test(A, "create skips a plan whose name already exists in the target folder")
def _():
    fx.created.clear()
    plans = _plan_json()
    plans[0]["name"] = "Existing Plan"
    job = fx.post_job("/api/create", {"plans": plans, "confirm": True})
    r = {x["name"]: x for x in job["result"]}
    eq(r["Existing Plan"]["ok"], False)
    assert "already exists" in r["Existing Plan"]["error"]
    eq(len(fx.created), 1, "only the other plan is created;")


@test(A, "create checks duplicates inside the chosen sub-folder", "functional")
def _():
    fx.write_settings(subFolder="SubA")
    fx.created.clear()
    try:
        plans = _plan_json()
        plans[0]["name"] = "Dup In Sub"
        r = {x["name"]: x for x in fx.post_job("/api/create", {"plans": plans, "confirm": True})["result"]}
        eq(r["Dup In Sub"]["ok"], False)
        eq(fx.created[0]["SubFolderPath"], "SubA")
    finally:
        settings_reset()


@test(A, "two plans with the same name in one request are not both created", "robustness")
def _():
    fx.created.clear()
    plans = _plan_json()
    plans[1]["name"] = plans[0]["name"]
    r = fx.post_job("/api/create", {"plans": plans, "confirm": True})["result"]
    eq(len(fx.created), 1, f"results={r};")


@test(A, "create reports ATM2 permission errors per plan and continues", "robustness")
def _():
    fx.created.clear()
    plans = _plan_json()
    plans[0]["name"] = "FAIL this one"
    r = {x["name"]: x for x in fx.post_job("/api/create", {"plans": plans, "confirm": True})["result"]}
    eq(r["FAIL this one"]["ok"], False)
    assert "403" in r["FAIL this one"]["error"]
    eq(len(fx.created), 1)


@test(A, "create refuses a plan with no selected configuration", "io")
def _():
    fx.created.clear()
    plans = _plan_json()
    for t in plans[0]["testCases"]:
        for c in t["configs"]:
            c["selected"] = False
    r = fx.post_job("/api/create", {"plans": plans, "confirm": True})["result"]
    first = next(x for x in r if x["name"] == plans[0]["name"])
    eq((first["ok"], first["error"]), (False, "No configurations selected"))


@test(A, "create survives an ATM2 outage (every plan reported as failed)", "robustness")
def _():
    fx.created.clear()
    old = fx.api_error
    fx.api_error = atm.AtmError(0, "offline")
    try:
        job = fx.post_job("/api/create", {"plans": _plan_json(), "confirm": True})
        eq(job["status"], "error")
    finally:
        fx.api_error = old


# ---------------------------------------------------------------------------- chat and LLM endpoints
@test(A, "POST /api/chat (question) runs as a job and returns a formatted answer")
def _():
    fx.llm_mode = "ok"
    job = fx.post_job("/api/chat", {"message": "Which Quicklook plans exist for Venice?", "history": [], "plans": [], "known": [], "mode": "auto",
                                    "context": {"fileName": ""}})
    eq(job["status"], "done")
    r = job["result"]
    eq((r["mode"], r["projects"]), ("answer", ["Venice"]))
    assert "\n" in r["answer"]


@test(A, "POST /api/chat (suggestion) returns a suggestion card payload")
def _():
    job = fx.post_job("/api/chat", {"message": "Suggest configurations for my tests", "history": [], "plans": _plan_json(), "known": [], "mode": "auto"})
    eq((job["status"], job["result"]["mode"]), ("done", "suggestion"))


@test(A, "chat with an empty message ends in a readable job error", "robustness")
def _():
    job = fx.post_job("/api/chat", {"message": "   "})
    eq(job["status"], "error")
    assert "Type a question" in job["error"]


@test(A, "chat message is truncated to 2000 characters", "robustness")
def _():
    fx.llm_calls.clear()
    fx.post_job("/api/chat", {"message": "Venice " + "x" * 5000})
    user = fx.llm_calls[-1][-1]["content"]
    assert len(user.split("QUESTION: ")[-1]) <= 1300, len(user)


@test(A, "chat history entries that are not objects return 400, not 500", "robustness")
def _():
    status, _, body = post("/api/chat", {"message": "hi", "history": ["plain string", 5]})
    eq(status, 400, f"{body};")


@test(A, "chat 'plans' must be a list", "robustness")
def _():
    eq(post("/api/chat", {"message": "hi", "plans": "x"})[0], 400)


@test(A, "chat with a model failure ends in a job error mentioning the gateway", "robustness")
def _():
    fx.llm_mode = "error"
    try:
        job = fx.post_job("/api/chat", {"message": "Which Quicklook plans exist for Venice?"})
        eq(job["status"], "error")
        assert "gateway" in job["error"]
    finally:
        fx.llm_mode = "ok"


@test(A, "POST /api/llm/test reports success and seconds")
def _():
    body = post("/api/llm/test", {})[2]
    eq((body["ok"], body["model"]), (True, "fake-model"))
    assert "seconds" in body


@test(A, "POST /api/llm/test reports gateway errors without raising", "robustness")
def _():
    fx.llm_mode = "error"
    try:
        body = post("/api/llm/test", {})[2]
        eq(body["ok"], False)
    finally:
        fx.llm_mode = "ok"


@test(A, "POST /api/llm/configure runs the suggestion pipeline", "functional")
def _():
    job = fx.post_job("/api/llm/configure", {"plans": _plan_json(), "request": "AMI only", "history": []})
    eq(job["status"], "done")
    assert job["result"]["plans"]


@test(A, "POST /api/llm/configure rejects an empty plan list", "robustness")
def _():
    eq(post("/api/llm/configure", {"plans": []})[0], 400)


@test(A, "POST /api/rag/index runs a job", "functional")
def _():
    job = fx.post_job("/api/rag/index", {})
    eq(job["status"], "done")


# ---------------------------------------------------------------------------- jobs and concurrency
@test(A, "unknown job id returns 404", "functional")
def _():
    eq(get("/api/job/doesnotexist")[0], 404)


@test(A, "job errors never contain the ATM2 token or LLM key", "security")
def _():
    fx.api_error = atm.AtmError(401, "denied")
    try:
        job = fx.post_job("/api/scan", {})
    finally:
        fx.api_error = None
    text = json.dumps(job)
    assert F.FAKE_TOKEN not in text and "fake-llm-key" not in text


@test(A, "30 parallel GET requests all succeed", "robustness")
def _():
    with concurrent.futures.ThreadPoolExecutor(10) as pool:
        codes = list(pool.map(lambda _: get("/api/settings")[0], range(30)))
    eq(set(codes), {200})


@test(A, "several chat jobs in parallel do not mix up results", "robustness")
def _():
    questions = ["Venice plans", "Genoa plans", "Turin plans", "Venice Quicklook"]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        jobs = list(pool.map(lambda q: fx.post_job("/api/chat", {"message": q}), questions))
    got = [j["result"]["projects"] for j in jobs]
    eq(got, [["Venice"], ["Stones-Genoa"], ["Turin"], ["Venice"]])


@test(A, "the server still answers while a slow scan runs", "robustness")
def _():
    fx.build(scan=False)
    fx.export_delay = 0.15
    try:
        status, _, body = post("/api/scan", {})
        started = time.time()
        eq(get("/api/settings")[0], 200)
        assert time.time() - started < 1.5, "server blocked during scan"
        fx.job(body["jobId"])
    finally:
        fx.export_delay = 0
        fx.build()


@test(A, "job progress is exposed while running", "functional")
def _():
    fx.build(scan=False)
    fx.export_delay = 0.2
    try:
        _, _, body = post("/api/scan", {})
        seen = []
        end = time.time() + 20
        while time.time() < end:
            job = get(f"/api/job/{body['jobId']}")[2]
            seen.append(job["progress"]["done"])
            if job["status"] != "running":
                break
            time.sleep(0.1)
        assert len(set(seen)) >= 2, f"progress never changed: {seen}"
    finally:
        fx.export_delay = 0
        fx.build()
