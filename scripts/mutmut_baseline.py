"""Baseline ratchet for `make test-mutations`.

`mutmut run` exits 0 even with survivors, so this gate gives the target its
teeth: it reads mutants/mutmut-cicd-stats.json (written by
`mutmut export-cicd-stats`) and fails on any regression against the committed
baseline in verify/mutmut-baseline.json — more survivors, a lower kill ratio,
or an empty run. Refresh the floor deliberately via
`make regen-mutmut-baseline`, only after inspecting the survivor list: a new
survivor is either a test-suite gap to fix or a documented equivalent
(verify/mutmut-equivalents.md).
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATS_PATH = REPO_ROOT / "mutants" / "mutmut-cicd-stats.json"
BASELINE_PATH = REPO_ROOT / "verify" / "mutmut-baseline.json"


def kill_ratio(stats: dict) -> float:
    total = stats.get("total", 0)
    if not total:
        return 0.0
    return stats.get("killed", 0) / total


def load_stats() -> dict:
    if not STATS_PATH.is_file():
        print(f"mutmut_baseline: {STATS_PATH} missing; run `mutmut export-cicd-stats` first")
        raise SystemExit(2)
    return json.loads(STATS_PATH.read_text())


def load_baseline() -> dict:
    if not BASELINE_PATH.is_file():
        print(f"mutmut_baseline: {BASELINE_PATH} missing; run `make regen-mutmut-baseline` first")
        raise SystemExit(2)
    return json.loads(BASELINE_PATH.read_text())


def cmd_gate() -> int:
    stats = load_stats()
    baseline = load_baseline()
    total = stats.get("total", 0)
    if total <= 0:
        print("mutmut_baseline: gate FAIL: empty run (total == 0); refusing a vacuous pass")
        return 1
    ratio = kill_ratio(stats)
    base_ratio = baseline.get("kill_ratio", 0.0)
    survived = stats.get("survived", 0)
    base_survived = baseline.get("survived", 0)
    print(
        f"mutants: total={total} killed={stats.get('killed', 0)} survived={survived} "
        f"no_tests={stats.get('no_tests', 0)} timeout={stats.get('timeout', 0)} "
        f"kill_ratio={ratio:.3f} (baseline survivors={base_survived} ratio={base_ratio:.3f})"
    )
    failures = []
    if survived > base_survived:
        failures.append(f"survivors grew {base_survived} -> {survived}")
    if ratio < base_ratio:
        failures.append(f"kill ratio dropped {base_ratio:.3f} -> {ratio:.3f}")
    if failures:
        print("mutmut_baseline: gate FAIL: " + "; ".join(failures))
        print("Inspect survivors via `mutmut results`, then fix the tests or refresh")
        print("the floor deliberately with `make regen-mutmut-baseline`.")
        return 1
    print("mutmut_baseline: gate PASS")
    return 0


def cmd_write(path: Path) -> int:
    stats = load_stats()
    baseline = {
        "survived": stats.get("survived", 0),
        "killed": stats.get("killed", 0),
        "total": stats.get("total", 0),
        "kill_ratio": kill_ratio(stats),
        "no_tests": stats.get("no_tests", 0),
        "timeout": stats.get("timeout", 0),
    }
    path.write_text(json.dumps(baseline, indent=2) + "\n")
    print(f"mutmut_baseline: wrote {path}: {baseline}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="mutmut baseline ratchet gate")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--gate", action="store_true", help="fail on regression vs the baseline")
    group.add_argument("--write", metavar="PATH", help="record current stats as the new baseline")
    args = parser.parse_args(argv)
    if args.gate:
        return cmd_gate()
    return cmd_write(Path(args.write))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
