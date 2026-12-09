"""Tiny test harness: register tests with @test(area, title), run them, collect results as JSON.

Not a replacement for pytest - it exists so the whole suite runs with the Python standard library only and produces a
machine-readable result list that make_report.py turns into TEST-REPORT.md.
"""
from __future__ import annotations

import time
import traceback
from dataclasses import asdict, dataclass, field

REGISTRY: list[tuple[str, str, str, object]] = []
_counters: dict[str, int] = {}


class Skip(Exception):
    """Raise to mark a test as skipped (for example: ATM2 not reachable)."""


@dataclass
class Result:
    id: str
    area: str
    title: str
    kind: str
    status: str = "PASS"
    detail: str = ""
    seconds: float = 0.0
    tags: list = field(default_factory=list)


def test(area: str, title: str, kind: str = "functional"):
    """Decorator. `area` is a short code like BE-ATM (becomes the id prefix); `kind` is functional|io|security|robustness|integration|ui."""
    def deco(fn):
        _counters[area] = _counters.get(area, 0) + 1
        REGISTRY.append((f"{area}-{_counters[area]:02d}", area, title, kind, fn))
        return fn
    return deco


def add_case(area: str, title: str, fn, kind: str = "io"):
    """Register a table-driven case (one result per input/output pair)."""
    test(area, title, kind)(fn)


def run(selected_areas: list[str] | None = None, verbose: bool = True) -> list[Result]:
    results: list[Result] = []
    for tid, area, title, kind, fn in REGISTRY:
        if selected_areas and not any(area.startswith(a) for a in selected_areas):
            continue
        started = time.time()
        res = Result(tid, area, title, kind)
        try:
            fn()
        except Skip as err:
            res.status, res.detail = "SKIP", str(err)
        except AssertionError as err:
            res.status, res.detail = "FAIL", (str(err) or traceback.format_exc(limit=2))[:600]
        except Exception as err:  # noqa: BLE001
            res.status = "ERROR"
            res.detail = f"{type(err).__name__}: {err}\n{traceback.format_exc(limit=3)}"[:900]
        res.seconds = round(time.time() - started, 3)
        results.append(res)
        if verbose:
            mark = {"PASS": ".", "FAIL": "F", "ERROR": "E", "SKIP": "s"}[res.status]
            print(f"{mark} {tid} {title}" + ("" if res.status in ("PASS", "SKIP") else f"\n    -> {res.detail.splitlines()[0] if res.detail else ''}"), flush=True)
    return results


def to_dicts(results: list[Result]) -> list[dict]:
    return [asdict(r) for r in results]
