"""Start the application against the fake ATM2 / fake LLM for browser (UI) tests.

    python tests/ui_server.py            -> http://127.0.0.1:8798/_uitest.html runs the UI suite in the browser and
                                            posts the results back; they are written to tests/results/ui.json.

Extra routes (test only, not part of the product):  /__reset  /__state  /__mode?llm=ok|error|xss|garbage  /__report  /_ui_*.xlsx
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fixtures as F  # noqa: E402
import atm  # noqa: E402
from fixtures import fx, make_workbook  # noqa: E402
import server  # noqa: E402

PORT = 8798
FILES: dict[str, bytes] = {}


class UiHandler(server.Handler):
    def _plain(self, status, data, ctype="application/json; charset=utf-8"):
        self._send(status, data if isinstance(data, bytes) else json.dumps(data).encode(), ctype)

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        if url.path in ("/_uitest.html", "/_uitest.js"):
            return self._plain(200, (HERE / "ui" / url.path[1:]).read_bytes(),
                               "text/html; charset=utf-8" if url.path.endswith("html") else "text/javascript; charset=utf-8")
        if url.path in FILES:
            return self._plain(200, FILES[url.path], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if url.path == "/__reset":
            fx.llm_mode, fx.llm_fail_tc, fx.api_error = "ok", set(), None
            fx.created.clear()
            fx.llm_calls.clear()
            fx.write_settings()
            fx.build()
            return self._plain(200, {"ok": True})
        if url.path == "/__state":
            return self._plain(200, {"created": len(fx.created), "createdNames": [p["Name"] for p in fx.created], "llmCalls": len(fx.llm_calls)})
        if url.path == "/__mode":
            qs = parse_qs(url.query)
            if "llm" in qs:
                fx.llm_mode = qs["llm"][0]
            if "api" in qs:
                fx.api_error = atm.AtmError(0, "offline") if qs["api"][0] == "down" else None
            return self._plain(200, {"llm": fx.llm_mode, "apiDown": fx.api_error is not None})
        return super().do_GET()

    def do_POST(self):  # noqa: N802
        if urlparse(self.path).path == "/__report":
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length))
            (HERE / "results").mkdir(exist_ok=True)
            (HERE / "results" / "ui.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            return self._plain(200, {"saved": len(data.get("results", []))})
        return super().do_POST()


def main():
    fx.setup()
    base = fx.tmp
    FILES["/_ui_sample.xlsx"] = make_workbook(base / "s.xlsx").read_bytes()
    FILES["/_ui_bad.xlsx"] = make_workbook(base / "b.xlsx", header=["Name", "Value"], rows=[["a", 1]]).read_bytes()
    FILES["/_ui_xss.xlsx"] = make_workbook(base / "x.xlsx", rows=[["<b>bold</b>", "<img src=x onerror=\"window.__xss=1\">", F.TC_DDR, "", "", "", ""]]).read_bytes()
    server.PORT = PORT
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), UiHandler)
    print(f"UI test server on http://127.0.0.1:{PORT}/_uitest.html", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        fx.teardown()


if __name__ == "__main__":
    main()
