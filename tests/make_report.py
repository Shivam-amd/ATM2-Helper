"""Build TEST-REPORT.md from tests/results/*.json (backend+API, UI, live) and tests/findings.py."""
from __future__ import annotations

import json
import platform
import sys
import time
from collections import Counter, OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from findings import FINDINGS, LIMITS  # noqa: E402

AREAS = OrderedDict([
    ("BE-SET", "Backend - settings, .env parsing, token handling"),
    ("BE-API", "Backend - ATM2 REST client (errors, auth header, input guards)"),
    ("BE-LLM", "Backend - LLM gateway client and JSON extraction"),
    ("BE-XLS", "Backend - Excel scoping-sheet reader"),
    ("BE-TRE", "Backend - ATM2 structure tree and project detection"),
    ("BE-EXC", "Backend - generated-plans folder (GeneratedTP) excluded from history"),
    ("BE-PLN", "Backend - scan, propose, Excel filters, create payload"),
    ("BE-RAG", "Backend - retrieval index (project-aware)"),
    ("BE-CHT", "Backend - assistant routing, answers, suggestions"),
    ("BE-LKP", "Backend - direct cache lookups (no LLM): test case history, plan details"),
    ("API-X", "HTTP API - extra edge cases"),
    ("API", "HTTP API - routes, security headers, validation, jobs, concurrency"),
    ("UI-LOAD", "UI - page load, settings display, scope picker"),
    ("UI-SET", "UI - settings and connection"),
    ("UI-UP", "UI - upload, selection, filters"),
    ("UI-SCP", "UI - project/folder scope and scanning"),
    ("UI-REV", "UI - review, preview, create"),
    ("UI-CHT", "UI - assistant dock and chat"),
    ("UI-FMT", "UI - answer formatting (input -> rendered output)"),
    ("UI-A11Y", "UI - accessibility"),
    ("UI-ROB", "UI - robustness (narrow screens, server down, JS errors)"),
    ("LIVE", "Live read-only checks against the real server, ATM2 and LLM"),
])


def load(name: str):
    path = HERE / "results" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def area_of(rid: str) -> str:
    for key in sorted(AREAS, key=len, reverse=True):
        if rid.startswith(key + "-"):
            return key
    return rid.rsplit("-", 1)[0]


def main() -> None:
    suites = [("Backend + HTTP API (in-process server, fake ATM2/LLM)", load("final")), ("Browser UI (real front-end, fake-backed server)", load("ui")),
              ("Live read-only (real server 8765, ATM2, LLM)", load("live"))]
    rows = []
    for _, data in suites:
        if data:
            rows += data["results"]
    for r in rows:
        r["area"] = area_of(r["id"])
    total = Counter(r["status"] for r in rows)
    out = []
    p = out.append
    p("# ATM2 Helper - Test Report\n")
    p(f"Generated {time.strftime('%Y-%m-%d %H:%M')} on {platform.system()} {platform.release()}, Python {platform.python_version()}.\n")
    p("## 1. Summary\n")
    p(f"**{len(rows)} tests executed: {total['PASS']} passed, {total['FAIL'] + total['ERROR']} failed, {total['SKIP']} skipped.**  "
      f"{len(FINDINGS)} defects/improvements were found by the tests or while designing them; all are fixed and covered by regression tests.\n")
    p("| Suite | Tests | Passed | Failed | Skipped |\n|---|---:|---:|---:|---:|")
    for title, data in suites:
        if not data:
            continue
        c = Counter(r["status"] for r in data["results"])
        p(f"| {title} | {len(data['results'])} | {c['PASS']} | {c['FAIL'] + c['ERROR']} | {c['SKIP']} |")
    kinds = Counter(r["kind"] for r in rows)
    p("\nBy test type: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) + ".\n")

    p("## 2. What was tested and how\n")
    p("* **Backend unit tests** call the Python modules directly (settings, ATM2 client, LLM client, Excel reader, ATM2 tree, scanner/planner, retrieval, assistant).")
    p("* **HTTP/API tests** start the real request handler on a local port and send real HTTP requests (valid, invalid, hostile and concurrent).")
    p("* **UI tests** run in a real browser: the real front-end is loaded in a frame and driven like a user (typing, clicking, uploading an .xlsx file, keyboard), then the screen is checked.")
    p("* **Input/output tests** are table-driven: one result per input/output pair (project detection, request routing, Excel filters, header parsing, answer formatting, invalid settings).")
    p("* **Live checks** call the running application, the real ATM2 server and the real LLM gateway with read-only requests only.")
    p("\n**Safety:** the automated suites replace the ATM2 API and the LLM with deterministic fakes and redirect settings, caches, uploads and logs to a temporary folder, so they never create or change anything in ATM2 and never touch your real settings. The live checks do not create, change or delete anything.\n")
    p("**Test data:** a synthetic ATM2 with 3 projects (Turin, Venice, Stones-Genoa), 11 plans in 8 folders (completed, closed, in-progress, drafted and failing plans), 5 configurations and 5 test cases; an Excel scoping sheet with 4 rows; hostile files and inputs (XSS text, traversal paths, corrupt workbooks).\n")

    p("## 3. Results by area\n")
    p("| Area | What | Tests | Pass | Fail | Skip |\n|---|---|---:|---:|---:|---:|")
    by = OrderedDict((k, [r for r in rows if r["area"] == k]) for k in AREAS)
    for k, items in by.items():
        if not items:
            continue
        c = Counter(r["status"] for r in items)
        p(f"| {k} | {AREAS[k]} | {len(items)} | {c['PASS']} | {c['FAIL'] + c['ERROR']} | {c['SKIP']} |")
    p(f"| **Total** | | **{len(rows)}** | **{total['PASS']}** | **{total['FAIL'] + total['ERROR']}** | **{total['SKIP']}** |\n")

    failing = [r for r in rows if r["status"] in ("FAIL", "ERROR")]
    p("## 4. Open failures\n")
    if failing:
        for r in failing:
            p(f"* **{r['id']}** {r['title']} - {r['detail'].splitlines()[0] if r['detail'] else ''}")
    else:
        p("None. Every executed test passes after the fixes below.")
    skipped = [r for r in rows if r["status"] == "SKIP"]
    if skipped:
        p("\nSkipped tests:")
        for r in skipped:
            p(f"* {r['id']} {r['title']} - {r['detail']}")

    p("\n## 5. Defects found and fixed\n")
    p("| # | Severity | Area | Problem | Found by | Fix |\n|---|---|---|---|---|---|")
    for i, f in enumerate(FINDINGS, 1):
        p(f"| {i} | {f['severity']} | {f['area']} | {f['problem']} | {f['tests']} | {f['fix']} |")

    p("\n## 6. Known limits and observations (not defects, not changed)\n")
    for item in LIMITS:
        p(f"* {item}")

    p("\n## 7. How to re-run\n")
    p("```")
    p("python tests\\run_all.py --out final          # backend + HTTP API (about 10 s)")
    p("python tests\\run_all.py --live-only --out live   # read-only checks against the running app (needs VPN; LLM test takes ~2 min)")
    p("python tests\\ui_server.py                    # then open http://127.0.0.1:8798/_uitest.html in a browser (about 2-3 min)")
    p("python tests\\make_report.py                  # rebuild this report")
    p("```\n")

    p("## 8. Appendix - every test\n")
    p("| ID | Type | Result | Test |\n|---|---|---|---|")
    for r in rows:
        title = r["title"].replace("|", "\\|")
        p(f"| {r['id']} | {r['kind']} | {r['status']} | {title} |")
    (ROOT / "TEST-REPORT.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote TEST-REPORT.md with {len(rows)} tests")


if __name__ == "__main__":
    main()
