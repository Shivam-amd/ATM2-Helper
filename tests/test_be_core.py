"""Backend unit tests, part 1: ATM2 client + settings, LLM client, Excel reader."""
from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import atm
import excel_reader
import llm
from fixtures import REAL, FAKE_ENV, FAKE_TOKEN, fx, make_jwt, make_workbook, sheet_rows  # noqa: F401
import fixtures as F
from harness import add_case, test


def eq(actual, expected, msg=""):
    assert actual == expected, f"{msg} expected {expected!r}, got {actual!r}".strip()


def raises(exc, fn, *a, contains: str = "", **k):
    try:
        fn(*a, **k)
    except exc as err:
        if contains:
            assert contains.lower() in str(err).lower(), f"message {str(err)!r} lacks {contains!r}"
        return err
    raise AssertionError(f"{exc.__name__} not raised")


class _Resp:
    def __init__(self, body: bytes):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class patched_urlopen:
    """Replace urllib.request.urlopen for the duration of a `with` block. `fn(request, timeout)` returns bytes or raises."""

    def __init__(self, fn):
        self.fn, self.requests = fn, []

    def __enter__(self):
        self.old = urllib.request.urlopen

        def fake(request, timeout=None):
            self.requests.append(request)
            out = self.fn(request, timeout)
            return _Resp(out if isinstance(out, bytes) else json.dumps(out).encode())

        urllib.request.urlopen = fake
        return self

    def __exit__(self, *a):
        urllib.request.urlopen = self.old


def http_error(code: int, body: bytes = b"detail"):
    return urllib.error.HTTPError("https://x", code, "Err", {}, io.BytesIO(body))


# =============================================================================== settings / environment
A = "BE-SET"


@test(A, ".env parser handles comments, quotes, spaces, '=' inside values and bad lines")
def _():
    tmp = fx.tmp / "envtest"
    tmp.mkdir(exist_ok=True)
    (tmp / ".env").write_text('# comment\nATM_API_KEY="abc.def.ghi"\nLLM_MODEL = \'m1\'\nBADLINE\nEMPTY=\nURL=http://x/y?a=b=c\n', encoding="utf-8")
    old = atm.ROOT
    atm.ROOT = tmp
    try:
        env = REAL.load_env()
    finally:
        atm.ROOT = old
    eq(env["ATM_API_KEY"], "abc.def.ghi")
    eq(env["LLM_MODEL"], "m1")
    eq(env["EMPTY"], "")
    eq(env["URL"], "http://x/y?a=b=c")
    assert "BADLINE" not in env and "# comment" not in env


@test(A, ".env missing returns an empty dict")
def _():
    old = atm.ROOT
    atm.ROOT = fx.tmp / "no-such-dir"
    try:
        eq(REAL.load_env(), {})
    finally:
        atm.ROOT = old


@test(A, "jwt_info decodes userId and exp", "io")
def _():
    eq(atm.jwt_info(FAKE_TOKEN), {"user": "tester", "exp": 4102444800})


@test(A, "jwt_info falls back to 'sub'", "io")
def _():
    eq(atm.jwt_info(make_jwt({"sub": "someone"}))["user"], "someone")


def _jwt_bad(token):
    def run():
        eq(atm.jwt_info(token), {"user": None, "exp": None})
    return run


for _tok in ["", "abc", "a.b.c", "a.!!!.c", "a..c", "x.eyJ4Ijox.y"]:
    add_case(A, f"jwt_info tolerates malformed token {_tok!r}", _jwt_bad(_tok))


@test(A, "get_settings combines env, settings file and defaults")
def _():
    fx.write_settings(sourceFolderId="555", subFolder="Sub")
    s = atm.get_settings()
    eq((s["baseUrl"], s["spaceId"], s["sourceFolderId"], s["subFolder"], s["token"]),
       ("https://atm.test/atmserver", "108", "555", "Sub", FAKE_TOKEN))
    fx.write_settings()


@test(A, "owner defaults to the token user when blank", "io")
def _():
    fx.write_settings(owner="")
    eq(atm.get_settings()["owner"], "tester")
    fx.write_settings()


@test(A, "unknown keys in settings.json are ignored", "robustness")
def _():
    atm.SETTINGS_FILE.write_text(json.dumps({"owner": "x", "evil": "1", "token": "stolen"}), encoding="utf-8")
    s = atm.get_settings()
    assert "evil" not in s and s["token"] == FAKE_TOKEN
    fx.write_settings()


@test(A, "base URL trailing slash is removed", "io")
def _():
    fx.write_settings(baseUrl="https://atm.test/atmserver///")
    eq(atm.get_settings()["baseUrl"], "https://atm.test/atmserver")
    fx.write_settings()


@test(A, "corrupt settings.json falls back to defaults instead of crashing", "robustness")
def _():
    atm.SETTINGS_FILE.write_text("{not json", encoding="utf-8")
    eq(atm.get_settings()["spaceId"], "108")
    fx.write_settings()


@test(A, "public_settings never contains the token", "security")
def _():
    p = atm.public_settings()
    assert "token" not in p and FAKE_TOKEN not in json.dumps(p)
    eq((p["tokenSet"], p["tokenUser"], p["tokenSource"]), (True, "tester", ".env"))


@test(A, "token typed in the UI is kept in memory only (not written to settings.json)", "security")
def _():
    atm.save_settings({"owner": "tester", "token": "typed.token.value"})
    try:
        eq(atm.public_settings()["tokenSource"], "session")
        assert "typed.token.value" not in atm.SETTINGS_FILE.read_text(encoding="utf-8")
    finally:
        fx.write_settings()


@test(A, "save_settings persists valid values")
def _():
    atm.save_settings({"baseUrl": "https://a.b/c", "spaceId": "7", "supersetFolderId": "1", "sourceFolderId": "2", "targetFolderId": "3",
                       "subFolder": "My Sub/1.0", "owner": " bob "})
    s = atm.get_settings()
    eq((s["spaceId"], s["sourceFolderId"], s["subFolder"], s["owner"]), ("7", "2", "My Sub/1.0", "bob"))
    fx.write_settings()


def _bad_setting(key, value):
    def run():
        raises(ValueError, atm.save_settings, {key: value})
    return run


for _k, _v in [("spaceId", "10a"), ("sourceFolderId", ""), ("targetFolderId", "-5"), ("supersetFolderId", "1 2"), ("sourceFolderId", "12.5"),
               ("baseUrl", "atm/atmserver"), ("baseUrl", "ftp://x"), ("baseUrl", "https://a b"),
               ("subFolder", "a;b"), ("subFolder", "a<b>"), ("subFolder", "x" * 101), ("subFolder", "a\nb")]:
    add_case(A, f"save_settings rejects {_k}={_v[:12]!r}", _bad_setting(_k, _v), "security" if _k == "subFolder" else "io")


def _bad_sub(value):
    def run():
        raises(ValueError, atm.save_settings, {"subFolder": value})
    return run


for _v in ["../escape", "a/../b", "/absolute", "a//b", "trailing/"]:
    add_case(A, f"save_settings rejects unsafe sub-folder path {_v!r}", _bad_sub(_v), "security")


@test(A, "saving only some fields keeps the other saved settings", "robustness")
def _():
    fx.write_settings(sourceFolderId="777", targetFolderId="888")
    atm.save_settings({"owner": "someone"})
    s = atm.get_settings()
    try:
        eq((s["sourceFolderId"], s["targetFolderId"]), ("777", "888"))
    finally:
        fx.write_settings()


# =============================================================================== ATM2 REST client
A = "BE-API"


@test(A, "api() without a token raises a clear 401 error", "robustness")
def _():
    old = atm.load_env
    atm.load_env = lambda: {}
    try:
        err = raises(atm.AtmError, REAL.api, "GET", "/x", contains="No ATM2 token")
        eq(err.status, 401)
    finally:
        atm.load_env = old


@test(A, "api() sends Bearer token, JSON body and parses the JSON reply")
def _():
    with patched_urlopen(lambda r, t: {"ok": 1}) as p:
        out = REAL.api("POST", "/things", {"a": "ü"})
    eq(out, {"ok": 1})
    req = p.requests[0]
    eq(req.get_header("Authorization"), f"Bearer {FAKE_TOKEN}")
    eq(req.full_url, "https://atm.test/atmserver/things")
    eq(json.loads(req.data.decode("utf-8")), {"a": "ü"})
    eq(req.get_method(), "POST")


@test(A, "api() returns None for an empty body", "io")
def _():
    with patched_urlopen(lambda r, t: b""):
        eq(REAL.api("GET", "/empty"), None)


def _http_case(code, body):
    def run():
        def boom(r, t):
            raise http_error(code, body)
        with patched_urlopen(boom):
            err = raises(atm.AtmError, REAL.api, "GET", "/x")
        eq(err.status, code)
        assert len(err.message) <= 500
    return run


for _c, _b in [(401, b"expired"), (403, b"forbidden"), (404, b""), (500, b"x" * 2000)]:
    add_case(A, f"api() maps HTTP {_c} to AtmError (message capped)", _http_case(_c, _b), "robustness")


@test(A, "api() maps network failures to AtmError(0) with a VPN hint", "robustness")
def _():
    def boom(r, t):
        raise urllib.error.URLError("no route")
    with patched_urlopen(boom):
        err = raises(atm.AtmError, REAL.api, "GET", "/x", contains="VPN")
    eq(err.status, 0)


@test(A, "api() maps a timeout to AtmError(0)", "robustness")
def _():
    def boom(r, t):
        raise TimeoutError("slow")
    with patched_urlopen(boom):
        eq(raises(atm.AtmError, REAL.api, "GET", "/x").status, 0)


def _int_guard(fn_name, value):
    def run():
        raises(ValueError, getattr(atm, fn_name), value)
    return run


for _fn in ("folder_tree", "export_plan"):
    for _v in ["abc", "1/../2", "1;drop", ""]:
        add_case(A, f"{_fn}() refuses non-numeric id {_v!r} (path injection)", _int_guard(_fn, _v), "security")


# =============================================================================== LLM client
A = "BE-LLM"


def _json_case(text, expected):
    def run():
        eq(llm.extract_json(text), expected)
    return run


for _title, _text, _exp in [
    ("plain object", '{"a": 1}', {"a": 1}),
    ("```json fenced```", '```json\n{"a": 1}\n```', {"a": 1}),
    ("fenced without language", '```\n{"a": [1, 2]}\n```', {"a": [1, 2]}),
    ("prose around the JSON", 'Sure! Here you go: {"a": "b"} Hope it helps.', {"a": "b"}),
    ("nested objects", '{"a": {"b": {"c": 3}}, "d": []}', {"a": {"b": {"c": 3}}, "d": []}),
    ("braces in prose before the JSON", 'Use {braces} carefully: {"a": 1}', {"a": 1}),
    ("unicode and escaped newlines", '{"answer": "line1\\nline2 \u2013 ok"}', {"answer": "line1\nline2 \u2013 ok"}),
]:
    add_case(A, f"extract_json: {_title}", _json_case(_text, _exp))


def _json_bad(text):
    def run():
        raises(llm.LlmError, llm.extract_json, text)
    return run


for _text in ["no json here", "", "{broken: json}", '{"a": 1'] + ["]["]:
    add_case(A, f"extract_json rejects {_text[:20]!r}", _json_bad(_text), "robustness")


@test(A, "status() reports configured/model/host but never the key", "security")
def _():
    s = llm.status()
    eq((s["configured"], s["model"], s["host"]), (True, "fake-model", "llm.test"))
    assert "fake-llm-key" not in json.dumps(s)


@test(A, "status() reports not configured when .env lacks LLM settings", "robustness")
def _():
    old = atm.load_env
    atm.load_env = lambda: {"ATM_API_KEY": FAKE_TOKEN}
    try:
        eq(llm.status()["configured"], False)
        raises(llm.LlmError, REAL.llm_chat, [{"role": "user", "content": "hi"}], contains="not configured")
    finally:
        atm.load_env = old


def _chat_ok(request, timeout):
    return {"choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]}


@test(A, "chat() sends model, key header and returns the content")
def _():
    with patched_urlopen(_chat_ok) as p:
        out = REAL.llm_chat([{"role": "user", "content": "hi"}], max_tokens=50)
    eq(out, "hello")
    req = p.requests[0]
    eq(req.get_header("Ocp-apim-subscription-key"), "fake-llm-key")
    body = json.loads(req.data)
    eq((body["model"], body["max_tokens"]), ("fake-model", 50))
    eq(req.full_url, "https://llm.test/v1/chat/completions")


@test(A, "chat() reports an out-of-tokens reply clearly", "robustness")
def _():
    with patched_urlopen(lambda r, t: {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}):
        raises(llm.LlmError, REAL.llm_chat, [], retries=0, contains="ran out of tokens")


@test(A, "chat() reports an empty reply", "robustness")
def _():
    with patched_urlopen(lambda r, t: {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]}):
        raises(llm.LlmError, REAL.llm_chat, [], retries=0, contains="empty")


@test(A, "chat() retries 429 then succeeds", "robustness")
def _():
    state = {"n": 0}

    def flaky(r, t):
        state["n"] += 1
        if state["n"] == 1:
            raise http_error(429)
        return _chat_ok(r, t)
    old = time.sleep
    time.sleep = lambda s: None
    try:
        with patched_urlopen(flaky):
            eq(REAL.llm_chat([], retries=2), "hello")
    finally:
        time.sleep = old
    eq(state["n"], 2)


@test(A, "chat() does not retry a 400 error", "robustness")
def _():
    state = {"n": 0}

    def bad(r, t):
        state["n"] += 1
        raise http_error(400, b"bad request")
    with patched_urlopen(bad):
        raises(llm.LlmError, REAL.llm_chat, [], retries=2, contains="400")
    eq(state["n"], 1)


@test(A, "chat() gives up after the retries on a 503", "robustness")
def _():
    state = {"n": 0}

    def down(r, t):
        state["n"] += 1
        raise http_error(503)
    old = time.sleep
    time.sleep = lambda s: None
    try:
        with patched_urlopen(down):
            raises(llm.LlmError, REAL.llm_chat, [], retries=1, contains="503")
    finally:
        time.sleep = old
    eq(state["n"], 2)


@test(A, "chat() maps a network error to a VPN hint", "robustness")
def _():
    def boom(r, t):
        raise urllib.error.URLError("dns")
    with patched_urlopen(boom):
        raises(llm.LlmError, REAL.llm_chat, [], retries=0, contains="VPN")


# =============================================================================== Excel reader
A = "BE-XLS"


def _book(name, **kw):
    return make_workbook(fx.tmp / name, **kw)


@test(A, "reads test cases from a normal workbook")
def _():
    out = excel_reader.read_workbook(_book("n.xlsx"))
    eq((out["sheet"], out["method"], len(out["rows"])), ("TurinPI-100B Scoping", "openpyxl", 4))
    eq(out["rows"][0]["Test Case ID"], str(F.TC_DDR))
    eq(out["rows"][0]["IP Domain Category"], "DDR")


@test(A, "finds the header row below a preamble", "io")
def _():
    out = excel_reader.read_workbook(_book("p.xlsx", preamble=7))
    eq(len(out["rows"]), 4)
    eq(out["rows"][0]["_row"], 9)


@test(A, "a header beyond row 15 is not found", "io")
def _():
    raises(ValueError, excel_reader.read_workbook, _book("far.xlsx", preamble=20), contains="Test Case")


@test(A, "header matching ignores case and extra spaces", "io")
def _():
    out = excel_reader.read_workbook(_book("h.xlsx", header=["category", "  TEST   case ", "test CASE id"]))
    eq(len(out["rows"]), 4)


@test(A, "rows without a test case id are skipped", "io")
def _():
    rows = [["A", "x", 412001], ["A", "no id", None], ["A", "blank", ""]]
    eq(len(excel_reader.read_workbook(_book("b.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))["rows"]), 1)


@test(A, "non-numeric ids are dropped", "io")
def _():
    rows = [["A", "ok", 412001], ["A", "text id", "ABC-12"], ["A", "mixed", "12ab"]]
    eq([r["Test Case"] for r in excel_reader.read_workbook(_book("c.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))["rows"]], ["ok"])


@test(A, "float-looking ids such as 412001.0 are normalised", "io")
def _():
    rows = [["A", "f", 412001.0], ["A", "s", "412002.0"]]
    out = excel_reader.read_workbook(_book("d.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))
    eq([r["Test Case ID"] for r in out["rows"]], ["412001", "412002"])


@test(A, "cell text is trimmed", "io")
def _():
    rows = [["  DDR  ", " padded name\t", 412001]]
    r = excel_reader.read_workbook(_book("e.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))["rows"][0]
    eq((r["Cat"], r["Test Case"]), ("DDR", "padded name"))


@test(A, "blank header cells get generated column names", "io")
def _():
    out = excel_reader.read_workbook(_book("f.xlsx", header=["Cat", "Test Case", "Test Case ID", None], rows=[["A", "x", 412001, "extra"]]))
    assert "Column 4" in out["headers"], out["headers"]


@test(A, "uses the first sheet that has the right header", "io")
def _():
    out = excel_reader.read_workbook(_book("g.xlsx", extra_sheet=True))
    eq(out["sheet"], "TurinPI-100B Scoping")


@test(A, "workbook without the required columns is rejected with a clear message", "robustness")
def _():
    raises(ValueError, excel_reader.read_workbook, _book("h2.xlsx", header=["Name", "Value"], rows=[["a", 1]]), contains="Test Case")


@test(A, "unicode and long text survive", "robustness")
def _():
    rows = [["Ünïcode \u2013 \u00e9", "N" * 500, 412001]]
    r = excel_reader.read_workbook(_book("u.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))["rows"][0]
    eq((r["Cat"], len(r["Test Case"])), ("Ünïcode \u2013 \u00e9", 500))


@test(A, "a label-protected (OLE) workbook is routed through Excel", "integration")
def _():
    path = fx.tmp / "ole.xlsx"
    path.write_bytes(excel_reader.OLE_MAGIC + b"\x00" * 64)
    old = excel_reader._sheets_excel_com
    excel_reader._sheets_excel_com = lambda p: iter([("Sheet", [["Test Case", "Test Case ID"], ["x", "412001"]])])
    try:
        out = excel_reader.read_workbook(path)
    finally:
        excel_reader._sheets_excel_com = old
    eq((out["method"], len(out["rows"])), ("excel", 1))


@test(A, "a corrupt .xlsx falls back to Excel and the failure is reported", "robustness")
def _():
    path = fx.tmp / "corrupt.xlsx"
    path.write_bytes(b"this is not a workbook at all")
    old = excel_reader._sheets_excel_com

    def fail(p):
        raise RuntimeError("Could not open the workbook with Excel: boom")
        yield  # pragma: no cover
    excel_reader._sheets_excel_com = fail
    try:
        raises(RuntimeError, excel_reader.read_workbook, path, contains="Could not open")
    finally:
        excel_reader._sheets_excel_com = old


@test(A, "an empty file is reported, not crashed on", "robustness")
def _():
    path = fx.tmp / "empty.xlsx"
    path.write_bytes(b"")
    old = excel_reader._sheets_excel_com

    def fail(p):
        raise RuntimeError("Could not open the workbook with Excel: empty")
        yield  # pragma: no cover
    excel_reader._sheets_excel_com = fail
    try:
        raises(RuntimeError, excel_reader.read_workbook, path)
    finally:
        excel_reader._sheets_excel_com = old


@test(A, "a 3000-row workbook is read quickly", "robustness")
def _():
    rows = [["DDR", f"Test {i}", 500000 + i] for i in range(3000)]
    started = time.time()
    out = excel_reader.read_workbook(_book("big.xlsx", rows=rows, header=["Cat", "Test Case", "Test Case ID"]))
    eq(len(out["rows"]), 3000)
    assert time.time() - started < 10, "too slow"
