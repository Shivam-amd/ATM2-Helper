"""Test fixtures: an isolated copy of the application state, a fake ATM2 server API, a fake LLM and helpers.

Nothing here touches the real ATM2 server, the real LLM gateway, the real settings file or the real caches:
  * atm.api / llm.chat are replaced by deterministic fakes (calls are recorded in `fx.calls` / `fx.llm_calls`)
  * every cache/settings/upload path is redirected to a temporary directory
"""
from __future__ import annotations

import base64
import http.client
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import types
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ui"))

import assistant  # noqa: E402
import atm  # noqa: E402
import atmtree  # noqa: E402
import chat  # noqa: E402
import excel_reader  # noqa: E402
import llm  # noqa: E402
import planner  # noqa: E402
import rag  # noqa: E402
import server  # noqa: E402

REAL = types.SimpleNamespace(api=atm.api, load_env=atm.load_env, llm_chat=llm.chat, atm_root=atm.ROOT)

FOLDER, PLAN = "Folder", "StandAloneTestPlan"
SUPERSET = 66744


def make_jwt(payload: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
    return f"{enc({'alg': 'none'})}.{enc(payload)}.sig"


FAKE_TOKEN = make_jwt({"userId": "tester", "exp": 4102444800})
FAKE_ENV = {"ATM_API_KEY": FAKE_TOKEN, "ATM_API_URL": "https://atm.test/atmserver", "ATM_SPACE_ID": "108",
            "LLM_BASE_URL": "https://llm.test/v1", "LLM_API_KEY": "fake-llm-key", "LLM_MODEL": "fake-model"}

# ----------------------------------------------------------------------------- synthetic ATM2 content
# plan ids
P_QUICK, P_QPATCH3, P_MEMEYE, P_INPROG, P_DRAFT, P_BROKEN, P_RC = 305001, 305002, 305003, 305004, 305005, 305006, 305007
V_QL, V_RC2, V_TPL, G_SMOKE = 306001, 306002, 306003, 307001
P_GEN1, P_GEN2 = 314770, 314771   # plans generated into GeneratedTP (812955); newer than every real plan
# test case ids
TC_DDR, TC_PCIE, TC_MEMEYE, TC_QLBOOT, TC_GENOA, TC_NEW = 412001, 412002, 412003, 412004, 412005, 412999
# configuration ids
K1, K2, K3, K4, K5 = "159001", "159002", "159003", "159004", "159005"

NODES = [  # (node id, parent, text, type, entity id)
    (SUPERSET, None, "Standalone Test Plans", FOLDER, None),
    (100, SUPERSET, "Turin", FOLDER, None),
    (101, 100, "PI-2026", FOLDER, None),
    (102, 101, "Patch Testing", FOLDER, None),
    (103, 101, "RC", FOLDER, None),
    (10001, 102, "Quicklook", PLAN, P_QUICK),
    (10002, 102, "Quicklook Patch-3", PLAN, P_QPATCH3),
    (10003, 102, "DDR MemEye Margin", PLAN, P_MEMEYE),
    (10004, 102, "Inprogress Plan", PLAN, P_INPROG),
    (10005, 102, "Drafted Plan", PLAN, P_DRAFT),
    (10006, 102, "Broken Plan", PLAN, P_BROKEN),
    (10007, 103, "RC Smoke", PLAN, P_RC),
    (200, SUPERSET, "Venice", FOLDER, None),
    (201, 200, "PI", FOLDER, None),
    (202, 201, "PI 2025", FOLDER, None),
    (203, 200, "Template", FOLDER, None),
    (20001, 202, "Quicklook", PLAN, V_QL),
    (20002, 202, "Quicklook RC2", PLAN, V_RC2),
    (20003, 203, "Template Plan", PLAN, V_TPL),
    (300, SUPERSET, "Stones-Genoa", FOLDER, None),
    (301, 300, "Release", FOLDER, None),
    (30001, 301, "Genoa Smoke", PLAN, G_SMOKE),
    (400, SUPERSET, "Empty Project", FOLDER, None),
    (812955, SUPERSET, "GeneratedTP", FOLDER, None),            # destination of generated plans: never history
    (812960, 812955, "TurinPI_Test1", FOLDER, None),
    (81001, 812955, "Generated Quicklook", PLAN, P_GEN1),
    (81002, 812960, "Generated AGESA", PLAN, P_GEN2),
    (999, None, "Some other root", FOLDER, None),
]
C1 = {"BIOS Type": "AMI BIOS", "Memory Configuration": "Fully Populated", "Platform(s)": "Volcano-2P", "Silicon": "Turin C1"}
C2 = {"BIOS Type": "EDKII BIOS", "Memory Configuration": "2 DPC", "Platform(s)": "Purico-1P", "Silicon": "Turin B0 Dense"}
C3 = {"BIOS Type": "EDKII BIOS", "Memory Configuration": "Fully Populated", "Platform(s)": "Volcano-2P", "Silicon": "Turin C1"}
C4 = {"BIOS Type": "AMI BIOS", "Memory Configuration": "Fully Populated", "Platform(s)": "Chalupa-2P"}
C5 = {"BIOS Type": "EDKII BIOS", "Memory Configuration": "Fully Populated", "Platform(s)": "Purico-1P"}
CFG = {K1: C1, K2: C2, K3: C3, K4: C4, K5: C5}


def _export(status, owner, release, items: dict[str, list[int]]) -> dict:
    return {"Status": status, "Owner": owner, "ReleaseNumber": release,
            "TestPlanTaskList": [{"UserGroup": [{"AssignedTo": owner, "Config": [
                {"Id": cid, "Name": CFG[cid], "TC": [{"Id": t} for t in tcs]} for cid, tcs in items.items()]}]}]}


EXPORTS = {
    P_QUICK: _export("Completed", "alice", "Patch-1", {K1: [TC_DDR, TC_PCIE], K2: [TC_DDR]}),
    P_QPATCH3: _export("Completed", "bob", "Patch-3", {K3: [TC_DDR]}),
    P_MEMEYE: _export("Closed", "bob", "Patch-3", {K1: [TC_MEMEYE]}),
    P_INPROG: _export("In Progress", "carol", "Patch-3", {K4: [TC_DDR]}),
    P_DRAFT: _export("Drafted", "carol", "Patch-3", {K4: [TC_PCIE]}),
    P_RC: _export("Completed", "bob", "RC", {K5: [TC_PCIE]}),
    V_QL: _export("Completed", "dave", "PI2025", {K5: [TC_DDR]}),
    V_RC2: _export("Completed", "dave", "PI2025", {K3: [TC_QLBOOT]}),
    V_TPL: _export("Completed", "dave", "Tpl", {K1: [TC_DDR]}),
    G_SMOKE: _export("Completed", "erin", "G1", {K2: [TC_GENOA]}),
    P_GEN1: _export("Completed", "tester", "Gen", {K5: [TC_DDR, TC_PCIE]}),
    P_GEN2: _export("Completed", "tester", "Gen", {K2: [TC_DDR]}),
}
TC_META = {TC_DDR: ("DDR Training Retry Count", "P1", "DDR", "Memory"), TC_PCIE: ("PCIe Link Speed", "P2", "PCIe", "IO"),
           TC_MEMEYE: ("DDR MemEye Margin", "P1", "DDR", "Memory"), TC_QLBOOT: ("Quicklook Boot Test", "P3", "Boot", "BIOS"),
           TC_GENOA: ("Genoa Smoke Check", "P2", "Boot", "BIOS")}
TARGET_TREE = {"text": "GeneratedTP", "type": "folder", "children": [
    {"text": "Existing Plan", "type": "testPlan", "EntityId": 1},
    {"text": "SubA", "type": "folder", "children": [{"text": "Dup In Sub", "type": "testPlan", "EntityId": 2}]}]}


class Fixture:
    def __init__(self):
        self.tmp: Path | None = None
        self.calls: list[tuple[str, str]] = []
        self.created: list[dict] = []
        self.llm_calls: list[list[dict]] = []
        self.llm_mode = "ok"
        self.llm_fail_tc: set[int] = set()
        self.api_error: Exception | None = None
        self.export_delay = 0.0
        self.space_configs: dict[str, dict] = {}     # configuration id -> name, returned by the fake configuration search
        self.made_configs: dict[str, str] = {}       # canonical name -> id of configurations the fake ATM2 created from a name
        self.created_exports: dict[int, dict] = {}
        self.srv: ThreadingHTTPServer | None = None
        self.port = 0

    # ---- lifecycle
    def setup(self) -> "Fixture":
        self.tmp = Path(tempfile.mkdtemp(prefix="atm2test_"))
        atm.SETTINGS_FILE = self.tmp / "settings.json"
        atm.load_env = lambda: dict(FAKE_ENV)
        atm._session["token"] = None
        atm.api = self._fake_api
        llm.chat = self._fake_llm
        planner.CACHE_DIR = self.tmp / "cache" / "plans"
        rag.CACHE_ROOT = self.tmp / "cache"
        rag.TC_FILE = rag.CACHE_ROOT / "testcases.json"
        atmtree.CACHE_FILE = self.tmp / "cache" / "tree.json"
        assistant.LOG_FILE = self.tmp / "logs" / "llm.log"
        server.UPLOADS = self.tmp / "uploads"
        self.write_settings()
        self.build()
        return self

    def teardown(self) -> None:
        if self.srv:
            self.srv.shutdown()
        atm.api, atm.load_env, llm.chat = REAL.api, REAL.load_env, REAL.llm_chat
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def write_settings(self, **over) -> None:
        data = {"baseUrl": "https://atm.test/atmserver", "spaceId": "108", "supersetFolderId": str(SUPERSET), "sourceFolderId": "102",
                "targetFolderId": "812955", "subFolder": "", "owner": "tester"}
        data.update(over)
        atm.SETTINGS_FILE.write_text(json.dumps(data), encoding="utf-8")
        atm._session["token"] = None

    def wipe_caches(self) -> None:
        shutil.rmtree(self.tmp / "cache", ignore_errors=True)
        atmtree._state.update(mtime=None, nodes={}, children={}, entity={}, paths={}, fetched=None, space=None)
        rag._cache.update(sig=None, corpus=None)

    def build(self, tree: bool = True, scan: bool = True, names: bool = True) -> None:
        """(Re)create the caches the way the application does: tree refresh, scan of Turin/Patch Testing, test case names."""
        self.wipe_caches()
        self.api_error = None
        if tree:
            atmtree.refresh()
        if scan:
            planner.scan_folder(102, lambda *a: None)
        if names:
            rag.ensure_tc_meta()
        rag._cache.update(sig=None, corpus=None)

    # ---- fake ATM2
    def _fake_api(self, method, path, body=None, timeout=120):
        self.calls.append((method, path))
        if self.api_error:
            raise self.api_error
        if path.endswith("/Settings/FunctionalArea"):
            return []
        if path.endswith("/Configurations/filter"):
            platform = ((body or {}).get("Request") or {}).get("Name", "")
            rows = [{"Id": int(i), "Name": json.dumps(n)} for i, n in self.space_configs.items() if platform in json.dumps(n)]
            return {"Entities": rows, "Count": len(rows), "BaseCount": None}
        if "CoverageMapTestPlanTreeFlat" in path:
            return [{"id": i, "parent": p, "text": t, "type": ty, "entityId": e} for i, p, t, ty, e in NODES]
        m = re.search(r"/TestPlans/ExportTestPlanDetailsInJSONFormat/(\d+)", path)
        if m:
            if self.export_delay:
                time.sleep(self.export_delay)
            pid = int(m.group(1))
            if pid in self.created_exports:
                return self.created_exports[pid]
            if pid == P_BROKEN or pid not in EXPORTS:
                raise atm.AtmError(500, "boom" if pid == P_BROKEN else "not found")
            return EXPORTS[pid]
        m = re.search(r"/SpaceComponentTree/FolderTP/(\d+)", path)
        if m:
            if int(m.group(1)) in (812955, 555):
                return TARGET_TREE
            return {"text": "Folder", "type": "folder", "children": []}
        m = re.search(r"/TestCases/(\d+)", path)
        if m:
            meta = TC_META.get(int(m.group(1)))
            if not meta:
                raise atm.AtmError(404, "no such test case")
            return {"Name": meta[0], "Priority": meta[1], "FunctionalArea": meta[2], "PrincipalComponent": meta[3]}
        if path.endswith("/TestPlans/CreateTestPlanUsingJSON"):
            if body["Name"].upper().startswith("FAIL"):
                raise atm.AtmError(403, "TestPlanAdmin role required")
            self.created.append(body)
            pid = 900000 + len(self.created)
            exported = []
            for task in body["TestPlanTaskList"]:
                for group in task["UserGroup"]:
                    for c in group["Config"]:
                        cid = c.get("Id")
                        if not cid:   # ATM2 makes a new configuration from the name (it does not look for an existing one)
                            cid = str(180000 + len(self.made_configs) + len(self.created))
                            self.made_configs[f"{cid}:{json.dumps(c['Name'], sort_keys=True)}"] = cid
                        exported.append({"Id": cid, "Name": c["Name"], "TC": c["TC"]})
            self.created_exports[pid] = {"Status": "Drafted", "Name": body["Name"],
                                         "TestPlanTaskList": [{"UserGroup": [{"Config": exported}]}]}
            return {"TestPlanId": pid}
        raise atm.AtmError(404, f"unknown fake route {path}")

    # ---- fake LLM
    def _fake_llm(self, messages, max_tokens=12000, temperature=0.1, retries=2):
        self.llm_calls.append(messages)
        if self.llm_mode == "error":
            raise llm.LlmError("fake gateway failure")
        if self.llm_mode == "empty":
            raise llm.LlmError("The LLM returned an empty answer.")
        system, user = messages[0]["content"], messages[-1]["content"]
        if "single word OK" in user:
            return "OK"
        if self.llm_mode == "garbage":
            return "I am sorry, I cannot produce JSON."
        if self.llm_mode == "xss" and not system.startswith("You configure ONE test case"):
            return json.dumps({"answer": "<img src=x onerror=\"window.__xss2=1\"> **bold** <script>window.__xss3=1</script>",
                               "sources": [], "followUps": ["<b>follow</b>"]})
        if system.startswith("You configure ONE test case"):
            if any(f"TEST CASE {t}:" in user for t in self.llm_fail_tc):
                raise llm.LlmError("fake failure for this test case")
            rows = re.findall(r"^\s+(\d+) \| (.*?) \| (yes|no) \| (\d+) \| (\d+)$", user, re.M)
            pick = next((r[0] for r in rows if r[2] == "yes"), rows[0][0] if rows else "")
            body = {"configIds": [pick, "99999"], "rationale": "Newest plan that fits the sheet.",
                    "inferred": ["Operating System = Linux (newest plans use it)"]}
            if self.llm_mode == "question":
                body["question"] = "Do you need 1P platforms too?"
            if self.llm_mode == "invalid_only":
                body["configIds"] = ["99999"]
            return ("```json\n" + json.dumps(body) + "\n```") if self.llm_mode == "fenced" else json.dumps(body)
        head = re.findall(r"^\d+\. \[(\w+) ([^\]]+)\]", user, re.M)
        sources = [{"kind": k, "key": v} for k, v in head[:2]] + [{"kind": "plan", "key": "999999999"}]
        answer = "**Found " + str(len(head)) + " matches**\n- **" + (f"{head[0][0]} {head[0][1]}" if head else "none") + "** - best match\n  - Config 9001: Volcano-2P | AMI BIOS"
        return json.dumps({"answer": answer, "sources": sources, "followUps": ["one", "two", "three", "four"]})

    # ---- HTTP server
    def start_server(self, port: int = 8799) -> None:
        server.PORT = port
        self.port = port
        self.srv = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def http(self, method, path, body=None, headers=None, raw: bytes | None = None, host: str | None = None, ajax: bool = True,
             timeout: float = 60):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        h = dict(headers or {})
        if ajax and method == "POST":
            h.setdefault("X-Requested-With", "ATM2-UI")
        if host:
            h["Host"] = host
        data = raw
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=data, headers=h)
            resp = conn.getresponse()
            payload = resp.read()
        finally:
            conn.close()
        text = payload.decode("utf-8", "replace")
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = text
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, parsed

    def job(self, job_id: str, timeout: float = 60) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            status, _, data = self.http("GET", f"/api/job/{job_id}")
            assert status == 200, f"job poll returned {status}"
            if data["status"] != "running":
                return data
            time.sleep(0.05)
        raise AssertionError("job did not finish in time")

    def post_job(self, path: str, body: dict, timeout: float = 60) -> dict:
        status, _, data = self.http("POST", path, body)
        assert status == 200 and "jobId" in data, f"{path} -> {status} {data}"
        return self.job(data["jobId"], timeout)


def make_workbook(path: Path, header=None, rows=None, preamble=0, sheet="TurinPI-100B Scoping", extra_sheet=False) -> Path:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    if extra_sheet:
        other = wb.create_sheet("Notes")
        other.append(["nothing", "useful"])
        wb.move_sheet("Notes", offset=-1)
    for i in range(preamble):
        ws.append([f"preamble line {i + 1}"])
    header = header or ["IP Domain Category", "Test Case", "Test Case ID", "BIOS Type", "Memory Configuration", "Platforms", "Comments"]
    ws.append(header)
    for r in rows if rows is not None else DEFAULT_ROWS:
        ws.append(r)
    wb.save(path)
    return path


DEFAULT_ROWS = [
    ["DDR", "DDR Training Retry Count", TC_DDR, "AMI BIOS", "Full-pop", "Volcano-2P", "check"],
    ["DDR", "DDR MemEye Margin", TC_MEMEYE, "AMI BIOS / EDKII BIOS", "", "2P", ""],
    ["PCIe", "PCIe Link Speed", TC_PCIE, "EDKII BIOS", "", "1P", ""],
    ["PCIe", "Brand new test", TC_NEW, "", "", "", ""],
]
HEADER = ["IP Domain Category", "Test Case", "Test Case ID", "BIOS Type", "Memory Configuration", "Platforms", "Comments"]


def sheet_rows(rows=None) -> list[dict]:
    """The rows as excel_reader returns them (all values strings, ids digits)."""
    return [{**{h: str(v) for h, v in zip(HEADER, r)}, "_row": i + 2} for i, r in enumerate(rows if rows is not None else DEFAULT_ROWS)]

fx = Fixture()
