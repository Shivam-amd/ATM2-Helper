"""ATM2 REST client and settings (Python standard library only)."""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = Path(__file__).resolve().parent / "settings.json"

DEFAULTS = {
    "baseUrl": "https://atm/atmserver",
    "spaceId": "108",
    "supersetFolderId": "66744",
    "sourceFolderId": "657835",
    "targetFolderId": "812955",
    "subFolder": "",
    "owner": "",
}
_session = {"token": None}


class AtmError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def load_env() -> dict:
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def jwt_info(token: str) -> dict:
    """Decode (without verifying) the JWT payload to show user and expiry."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return {"user": data.get("userId") or data.get("sub"), "exp": data.get("exp")}
    except Exception:  # noqa: BLE001
        return {"user": None, "exp": None}


def get_settings() -> dict:
    env = load_env()
    settings = dict(DEFAULTS)
    settings["baseUrl"] = env.get("ATM_API_URL") or env.get("ATM2_BASE_URL") or settings["baseUrl"]
    settings["spaceId"] = env.get("ATM_SPACE_ID") or env.get("ATM2_SPACE_ID") or settings["spaceId"]
    if SETTINGS_FILE.exists():
        try:
            settings.update({k: v for k, v in json.loads(SETTINGS_FILE.read_text("utf-8")).items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass
    token = _session["token"] or env.get("ATM_API_KEY") or env.get("ATM_TOKEN") or env.get("ATM2_API_KEY") or ""
    settings["token"] = token
    settings["baseUrl"] = str(settings["baseUrl"]).rstrip("/")
    if not settings.get("owner"):
        settings["owner"] = jwt_info(token).get("user") or ""
    return settings


def public_settings() -> dict:
    s = get_settings()
    token = s.pop("token")
    info = jwt_info(token) if token else {"user": None, "exp": None}
    return {**s, "tokenSet": bool(token), "tokenUser": info["user"], "tokenExp": info["exp"],
            "tokenSource": "session" if _session["token"] else (".env" if token else "none")}


def save_settings(data: dict) -> None:
    clean = {k: str(data[k]).strip() for k in DEFAULTS if k in data}
    for key in ("spaceId", "supersetFolderId", "sourceFolderId", "targetFolderId"):
        if key in clean and not re.fullmatch(r"\d+", clean[key]):
            raise ValueError(f"{key} must be a number")
    if "baseUrl" in clean and not re.fullmatch(r"https?://[^\s]+", clean["baseUrl"]):
        raise ValueError("baseUrl must start with http:// or https://")
    if clean.get("subFolder"):
        parts = clean["subFolder"].split("/")
        if (len(clean["subFolder"]) > 100 or not all(re.fullmatch(r"[\w .\-]+", p) for p in parts)
                or any(p.strip() in (".", "..") for p in parts)):
            raise ValueError("subFolder may only contain letters, digits, space, _ - . and single '/' between folder names (no '..')")
    saved: dict = {}
    if SETTINGS_FILE.exists():  # keep what was saved before when only some fields are sent
        try:
            saved = {k: v for k, v in json.loads(SETTINGS_FILE.read_text("utf-8")).items() if k in DEFAULTS}
        except (OSError, ValueError):
            saved = {}
    SETTINGS_FILE.write_text(json.dumps({**saved, **clean}, indent=2), encoding="utf-8")
    token = str(data.get("token") or "").strip()
    if token:
        _session["token"] = token


def api(method: str, path: str, body=None, timeout: int = 120):
    s = get_settings()
    if not s["token"]:
        raise AtmError(401, "No ATM2 token configured. Set ATM_API_KEY in .env or enter a token in the UI.")
    headers = {"Authorization": f"Bearer {s['token']}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(f"{s['baseUrl']}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as err:
        raise AtmError(err.code, err.read().decode("utf-8", "replace")[:500] or err.reason) from None
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise AtmError(0, f"Cannot reach ATM2 ({getattr(err, 'reason', err)}). Check VPN/network.") from None
    return json.loads(raw) if raw else None


def space() -> str:
    return get_settings()["spaceId"]


def test_connection():
    return api("GET", "/Settings/FunctionalArea", timeout=30)


def folder_tree(folder_id):
    return api("GET", f"/spaces/{space()}/SpaceComponentTree/FolderTP/{int(folder_id)}")


def export_plan(plan_id):
    return api("GET", f"/spaces/{space()}/TestPlans/ExportTestPlanDetailsInJSONFormat/{int(plan_id)}")


def create_plan(payload):
    return api("POST", f"/spaces/{space()}/TestPlans/CreateTestPlanUsingJSON", body=payload, timeout=180)
