"""Run the backend, API (and optionally live) tests and write tests/results/<name>.json.

Usage:  python tests/run_all.py [--live] [--area BE-PLN] [--out results-name]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness  # noqa: E402
from fixtures import fx  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="also run read-only checks against the real server (port 8765)")
    parser.add_argument("--live-only", action="store_true")
    parser.add_argument("--area", action="append")
    parser.add_argument("--out", default="results")
    args = parser.parse_args()
    (HERE / "results").mkdir(exist_ok=True)
    log = open(HERE / "results" / f"{args.out}.log", "w", encoding="utf-8")

    class Tee:
        def write(self, s):
            log.write(s)
            sys.__stdout__.write(s.encode("ascii", "replace").decode())

        def flush(self):
            log.flush()
            sys.__stdout__.flush()
    sys.stdout = Tee()

    import test_be_core  # noqa: F401
    import test_be_logic  # noqa: F401
    import test_lookup  # noqa: F401
    import test_api  # noqa: F401
    import test_api_extra  # noqa: F401
    import test_exclusion  # noqa: F401
    import test_scenarios  # noqa: F401
    if args.live or args.live_only:
        import test_live  # noqa: F401

    areas = args.area
    if args.live_only:
        areas = ["LIVE"]
    elif not args.live and not areas:
        areas = None

    fx.setup()
    fx.start_server(8799)
    started = time.time()
    try:
        results = harness.run(areas)
    finally:
        fx.teardown()
    if not args.live and not args.live_only:
        results = [r for r in results if not r.area.startswith("LIVE")]
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{args.out}.json").write_text(json.dumps({"seconds": round(time.time() - started, 1), "results": harness.to_dicts(results)}, indent=1), encoding="utf-8")
    counts = {s: sum(1 for r in results if r.status == s) for s in ("PASS", "FAIL", "ERROR", "SKIP")}
    print(f"\n{len(results)} tests: {counts}  ({time.time() - started:.1f}s)")
    return 0 if not counts["FAIL"] and not counts["ERROR"] else 1


if __name__ == "__main__":
    sys.exit(main())
