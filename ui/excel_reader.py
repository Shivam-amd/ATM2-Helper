"""Read test cases (and their configuration columns) from an uploaded Excel workbook."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

PS_SCRIPT = Path(__file__).resolve().parent / "read_excel_com.ps1"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # label-protected / encrypted OOXML packages use this container


def _sheets_openpyxl(path: Path):
    import openpyxl  # optional dependency

    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        for ws in wb.worksheets:
            rows, strikes = [], []
            for row in ws.iter_rows():
                rows.append(["" if c.value is None else str(c.value) for c in row])
                strikes.append({i for i, c in enumerate(row) if c.value is not None and c.font and c.font.strike})
            yield ws.title, rows, strikes
    finally:
        wb.close()


def _sheets_excel_com(path: Path):
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS_SCRIPT), "-Path", str(path)],
            capture_output=True, text=True, encoding="utf-8", timeout=900,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("Excel did not open the workbook within 15 minutes.") from None
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError("Could not open the workbook with Excel: " + (result.stderr.strip()[:300] or "no output"))
    data = json.loads(result.stdout)
    for sheet in data["sheets"]:
        strikes = [{int(i) - 1 for i in str(s).split(",") if i} for s in sheet.get("strike") or []]
        yield sheet["name"], sheet["rows"], strikes


def _norm(text: str) -> str:
    return " ".join(str(text).lower().split())


CANONICAL = {"test case id": "Test Case ID", "test case": "Test Case"}   # header spelling is matched loosely, stored exactly


def _extract(sheets):
    """Pick the first sheet that has a header row with 'Test Case' and 'Test Case ID'."""
    for item in sheets:
        name, rows = item[0], item[1]
        strikes = item[2] if len(item) > 2 else []
        for index, row in enumerate(rows[:15]):
            headers = [_norm(c) for c in row]
            if "test case id" in headers and "test case" in headers:
                names = [CANONICAL.get(_norm(c)) or str(c).strip() or f"Column {i + 1}" for i, c in enumerate(row)]
                id_col, tc_col = names.index("Test Case ID"), names.index("Test Case")
                out, skipped = [], []
                for number, values in enumerate(rows[index + 1:], start=index + 2):
                    record = {names[i]: str(values[i]).strip() if i < len(values) else "" for i in range(len(names))}
                    if not (record.get("Test Case ID") or "").strip():
                        continue
                    record["_row"] = number
                    struck = strikes[number - 1] if number - 1 < len(strikes) else set()
                    filled = {i for i, v in enumerate(values) if str(v).strip()}
                    if id_col in struck or tc_col in struck or (filled and filled <= struck):
                        skipped.append(record)   # struck-through test cases are dropped from the plans
                        continue
                    out.append(record)
                return {"sheet": name, "headers": names, "rows": out, "strikethroughSkipped": skipped}
    return None


def read_workbook(path: Path) -> dict:
    with open(path, "rb") as fh:
        head = fh.read(8)
    method = "excel" if head == OLE_MAGIC else "openpyxl"
    result = None
    if method == "openpyxl":
        try:
            result = _extract(_sheets_openpyxl(path))
        except Exception:  # noqa: BLE001 - not installed, corrupt or protected: let Excel try
            method = "excel"
    if method == "excel":
        result = _extract(_sheets_excel_com(path))
    if not result:
        raise ValueError("No sheet has a header row with both 'Test Case' and 'Test Case ID' columns.")
    # normalise the id column to digits (Excel may return 2777188.0)
    for row in result["rows"]:
        raw = row["Test Case ID"]
        row["Test Case ID"] = raw[:-2] if raw.endswith(".0") else raw
    for row in result["strikethroughSkipped"]:
        raw = row["Test Case ID"]
        row["Test Case ID"] = raw[:-2] if raw.endswith(".0") else raw
    result["rows"] = [r for r in result["rows"] if r["Test Case ID"].isdigit()]
    result["method"] = method
    return result
