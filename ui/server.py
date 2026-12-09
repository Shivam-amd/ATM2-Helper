"""ATM2 Helper - local web UI server (Python standard library only).

Run:  python ui/server.py [--port 8765] [--no-browser]
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import atm
import assistant
import atmtree
import chat
import excel_reader
import llm
import planner
import rag

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
UPLOADS = BASE / "uploads"
MAX_UPLOAD = 30 * 1024 * 1024
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
MAX_JOBS = 200
PORT = 8765


def start_job(target, *args) -> str:
    job_id = uuid.uuid4().hex[:12]
    job = {"status": "running", "progress": {"done": 0, "total": 0, "message": "Starting"}, "result": None, "error": None}
    with JOBS_LOCK:
        JOBS[job_id] = job
        if len(JOBS) > MAX_JOBS:   # forget the oldest finished jobs so a long session does not grow without limit
            for old_id in [k for k, v in JOBS.items() if v["status"] != "running"][:len(JOBS) - MAX_JOBS]:
                del JOBS[old_id]

    def progress(done, total, message=""):
        job["progress"] = {"done": done, "total": total, "message": message}

    def run():
        try:
            job["result"] = target(progress, *args)
            job["status"] = "done"
        except atm.AtmError as err:
            job["status"], job["error"] = "error", f"ATM2 {err.status}: {err.message}"
        except llm.LlmError as err:
            job["status"], job["error"] = "error", str(err)
        except Exception as err:  # noqa: BLE001
            job["status"], job["error"] = "error", f"{type(err).__name__}: {err}"

    threading.Thread(target=run, daemon=True).start()
    return job_id


# ----------------------------------------------------------------------------- job bodies
def job_parse_excel(progress, path: Path):
    progress(0, 1, "Reading workbook (protected workbooks open through Excel and can take a few minutes)")
    try:
        return excel_reader.read_workbook(path)
    finally:
        path.unlink(missing_ok=True)


def job_scan(progress, folder_id):
    result = planner.scan_folder(folder_id, progress)
    try:
        result["namesAdded"] = rag.ensure_tc_meta(progress)
    except atm.AtmError:
        result["namesAdded"] = 0
    return result


def job_index_names(progress):
    return {"namesAdded": rag.ensure_tc_meta(progress)}


def job_refresh_tree(progress):
    return atmtree.refresh(progress)


def _family(body: dict) -> str | None:
    """Platform family for the plans (SCENARIOS.md S-010): the engineer's choice, else the product named in the sheet's
    file name, else the project of the source folder, else the product named in the sheet rows. None means no restriction."""
    choice = str(body.get("family") or "auto")
    if choice in planner.PLATFORM_FAMILIES:
        return choice
    if choice.lower() in ("none", "any"):
        return None
    s = atm.get_settings()
    project = ""
    if atmtree.available():
        try:
            project = atmtree.project_of_folder(s["sourceFolderId"], s["supersetFolderId"])
        except (KeyError, ValueError, TypeError):
            project = ""
    return (planner.detect_family(body.get("sourceFile")) or planner.detect_family(project)
            or planner.detect_family_from_rows(body.get("rows")))


def job_create(progress, plans, options):
    s = atm.get_settings()
    target, sub, owner = options["targetFolderId"], options["subFolder"], options["owner"]
    existing = planner.existing_names(target, sub)
    known_configs: dict[str, str] = {}         # configuration name -> id, shared by all plans of this run (S-014)
    results = []
    for number, plan in enumerate(plans, start=1):
        progress(number - 1, len(plans), f"Creating {plan['name']}")
        if not str(plan.get("name") or "").strip():
            results.append({"name": "", "ok": False, "error": "Plan name is required"})
            continue
        plan["name"] = plan["name"].strip()
        try:
            lookup = planner.resolve_configs([plan], known_configs)
        except atm.AtmError as err:
            results.append({"name": plan["name"], "ok": False, "error": f"Could not look up existing configurations: {err.status}: {err.message}"})
            continue
        payload = planner.build_payload(plan, owner, target, sub, options.get("sourceFile", "uploaded workbook"), options["sourceFolderId"])
        if planner.task_count(payload) == 0:
            results.append({"name": plan["name"], "ok": False, "error": "No configurations selected"})
        elif plan["name"] in existing:
            results.append({"name": plan["name"], "ok": False, "error": "A plan with this name already exists in the target folder"})
        else:
            try:
                response = atm.create_plan(payload)
                existing.add(plan["name"])   # a second plan with the same name in this request must not be created
                results.append({"name": plan["name"], "ok": True, "planId": response.get("TestPlanId"),
                                "tasks": planner.task_count(payload), "space": s["spaceId"], "newConfigs": lookup["new"]})
                if lookup["new"] and response.get("TestPlanId"):
                    try:
                        planner.remember_created_configs(response["TestPlanId"], known_configs)
                    except atm.AtmError:
                        pass         # only costs a possible duplicate configuration in a later plan
            except atm.AtmError as err:
                results.append({"name": plan["name"], "ok": False, "error": f"{err.status}: {err.message}"})
    progress(len(plans), len(plans), "Done")
    return results


# ----------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "ATM2Helper/1.0"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, status, body: bytes, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError, OSError):
            pass   # the browser went away (page reload, closed tab): nothing to report

    def _json(self, data, status=200):
        self._send(status, json.dumps(data).encode("utf-8"))

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 5 * 1024 * 1024:
            self._drain(length)   # read the body so the browser receives our error instead of a connection reset
            raise ValueError("Request too large")
        body = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(body, dict):
            raise ValueError("a JSON object is required")
        return body

    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return self._json({"error": "Forbidden host"}, 403)
        url = urlparse(self.path)
        if url.path == "/api/settings":
            return self._json(atm.public_settings())
        if url.path == "/api/llm":
            return self._json(llm.status())
        if url.path == "/api/rag":
            return self._json(rag.status())
        if url.path == "/api/tree":
            s = atm.get_settings()
            return self._json({"available": atmtree.available(), "fetched": atmtree.fetched_at(), "supersetId": s["supersetFolderId"],
                               "projects": atmtree.projects(s["supersetFolderId"]) if atmtree.available() else [],
                               "folders": [{"id": f["id"], "path": f["path"], "plans": f["plans"], "project": atmtree.project_of_path(f["path"])}
                                           for f in (atmtree.folders_overview(s["supersetFolderId"], depth=3) if atmtree.available() else []) if f["plans"]],
                               "scopeProject": atmtree.project_of_folder(s["sourceFolderId"], s["supersetFolderId"]) if atmtree.available() else ""})
        if url.path.startswith("/api/job/"):
            job = JOBS.get(url.path.rsplit("/", 1)[-1])
            return self._json(job, 200) if job else self._json({"error": "Unknown job"}, 404)
        if url.path == "/api/cache":
            files = list(planner.CACHE_DIR.glob("*.json")) if planner.CACHE_DIR.exists() else []
            newest = max((f.stat().st_mtime for f in files), default=None)
            return self._json({"plans": len(files), "newest": newest})
        name = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        file = (STATIC / name).resolve()
        if STATIC.resolve() in file.parents and file.is_file():
            return self._send(200, file.read_bytes(), MIME.get(file.suffix, "application/octet-stream"))
        return self._json({"error": "Not found"}, 404)

    def do_POST(self):  # noqa: N802
        if not self._host_ok() or self.headers.get("X-Requested-With") != "ATM2-UI":
            return self._json({"error": "Forbidden"}, 403)
        url = urlparse(self.path)
        try:
            if url.path == "/api/upload":
                return self._upload(url)
            body = self._read_json()
            if url.path == "/api/settings":
                atm.save_settings(body)
                return self._json(atm.public_settings())
            if url.path == "/api/test-connection":
                try:
                    atm.test_connection()
                    return self._json({"ok": True})
                except atm.AtmError as err:
                    return self._json({"ok": False, "status": err.status, "message": err.message})
            if url.path == "/api/tree/refresh":
                return self._json({"jobId": start_job(job_refresh_tree)})
            if url.path == "/api/tree/detect":
                s = atm.get_settings()
                names = [p["name"] for p in atmtree.projects(s["supersetFolderId"])] if atmtree.available() else []
                return self._json({"projects": atmtree.detect_projects(str(body.get("text") or ""), names)})
            if url.path == "/api/scope":
                return self._json(planner.scope_info(int(body["folderId"])))
            if url.path == "/api/rag/index":
                return self._json({"jobId": start_job(job_index_names)})
            if url.path == "/api/chat":
                plans = body.get("plans") or []
                if not isinstance(plans, list):
                    raise ValueError("plans must be a list")
                raw_history = body.get("history") or []
                if not isinstance(raw_history, list) or not all(isinstance(h, dict) for h in raw_history):
                    raise ValueError("history must be a list of {role, content} objects")
                history = [{"role": str(h.get("role", "user")), "content": str(h.get("content", ""))[:2000]} for h in raw_history[-8:]]
                known = [k for k in (body.get("known") or [])[:500] if isinstance(k, dict)]
                context = {"fileName": str((body.get("context") or {}).get("fileName") or "")[:200]}
                return self._json({"jobId": start_job(chat.handle, str(body.get("message") or "")[:2000], history, plans, known,
                                                      str(body.get("mode") or "auto"), int(atm.get_settings()["sourceFolderId"]), context)})
            if url.path == "/api/llm/test":
                started = time.time()
                try:
                    llm.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=400, retries=0)
                    return self._json({"ok": True, "seconds": round(time.time() - started, 1), **llm.status()})
                except llm.LlmError as err:
                    return self._json({"ok": False, "message": str(err)})
            if url.path == "/api/llm/configure":
                plans = body["plans"]
                if not isinstance(plans, list) or not plans:
                    raise ValueError("plans must be a non-empty list")
                history = [{"role": str(h.get("role", "user")), "content": str(h.get("content", ""))}
                           for h in (body.get("history") or [])[-6:] if isinstance(h, dict)]
                request_text = str(body.get("request") or "")[:2000]
                return self._json({"jobId": start_job(assistant.configure, plans, request_text, history,
                                                      int(atm.get_settings()["sourceFolderId"]))})
            if url.path == "/api/scan":
                return self._json({"jobId": start_job(job_scan, int(atm.get_settings()["sourceFolderId"]))})
            if url.path == "/api/propose":
                if not isinstance(body["rows"], list) or not all(isinstance(r, dict) for r in body["rows"]):
                    raise ValueError("rows must be a list of objects")
                plans = planner.propose(body["rows"], body["categoryColumn"], body.get("strategy", "newest"),
                                        body.get("pathFilter", ""), bool(body.get("excelFilter")),
                                        int(atm.get_settings()["sourceFolderId"]), family=_family(body),
                                        all_combinations=bool(body.get("allCombinations")))
                return self._json({"plans": plans, "family": plans[0].get("family") if plans else _family(body)})
            if url.path == "/api/fill-from-plan":
                tc_ids = body["tcIds"]
                if not isinstance(tc_ids, list) or not tc_ids or len(tc_ids) > 500:
                    raise ValueError("tcIds must be a non-empty list")
                try:
                    return self._json(planner.configs_from_plan(int(body["planId"]), [int(t) for t in tc_ids], _family(body),
                                                                int(body.get("rotationStart") or 0)))
                except atm.AtmError as err:
                    return self._json({"error": f"ATM2 could not read plan {int(body['planId'])}: {err.message}"}, 502)
            if url.path == "/api/preview":
                s = atm.get_settings()
                out = []
                known: dict[str, str] = {}
                for plan in body["plans"]:
                    try:
                        lookup = planner.resolve_configs([plan], known)
                    except atm.AtmError as err:
                        return self._json({"error": f"ATM2 could not look up existing configurations: {err.message}"}, 502)
                    payload = planner.build_payload(plan, s["owner"], s["targetFolderId"], s["subFolder"],
                                                    body.get("sourceFile", "uploaded workbook"), s["sourceFolderId"])
                    out.append({"name": plan["name"], "tasks": planner.task_count(payload), "payload": payload,
                                "newConfigs": lookup["new"]})
                return self._json({"plans": out})
            if url.path == "/api/create":
                if body.get("confirm") is not True:
                    return self._json({"error": "Confirmation required"}, 400)
                s = atm.get_settings()
                if not s["owner"]:
                    return self._json({"error": "Owner is required"}, 400)
                options = {"targetFolderId": s["targetFolderId"], "subFolder": s["subFolder"], "owner": s["owner"],
                           "sourceFolderId": s["sourceFolderId"], "sourceFile": body.get("sourceFile", "uploaded workbook")}
                return self._json({"jobId": start_job(job_create, body["plans"], options)})
        except (KeyError, ValueError, TypeError) as err:
            return self._json({"error": f"Bad request: {err}"}, 400)
        except Exception as err:  # noqa: BLE001 - always answer, never drop the connection
            return self._json({"error": f"Server error: {type(err).__name__}: {err}"}, 500)
        return self._json({"error": "Not found"}, 404)

    def _drain(self, length: int):
        """Read and discard the request body so the browser receives our error reply instead of a reset."""
        remaining = min(length, 200 * 1024 * 1024)
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)

    def _upload(self, url):
        length = int(self.headers.get("Content-Length") or 0)
        name = parse_qs(url.query).get("name", ["workbook.xlsx"])[0]
        name = re.sub(r"[^\w.\- ]", "_", Path(name).name)[:120]
        if Path(name).suffix.lower() not in {".xlsx", ".xlsm", ".xls"}:
            self._drain(length)
            return self._json({"error": "Only .xlsx, .xlsm or .xls files are accepted"}, 400)
        if length <= 0 or length > MAX_UPLOAD:
            self._drain(length)
            return self._json({"error": "File is empty or larger than 30 MB"}, 400)
        UPLOADS.mkdir(exist_ok=True)
        path = UPLOADS / f"{int(time.time())}_{uuid.uuid4().hex[:6]}_{name}"
        path.write_bytes(self.rfile.read(length))
        return self._json({"jobId": start_job(job_parse_excel, path), "fileName": name})


def main():
    global PORT
    parser = argparse.ArgumentParser(description="ATM2 Helper UI")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    PORT = args.port
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"ATM2 Helper UI running at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
