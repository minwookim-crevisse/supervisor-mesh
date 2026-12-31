#!/usr/bin/env python3
"""Runs one tier of the unit suite (WO-0053). The tier of a test is decided by the `slow(reason)` marker from
tests/_helpers.py, set on the test method or on its TestCase class (inherited by subclasses); unmarked tests are fast.

    scripts/test_tier.py fast|slow|all              run the tier in this process; exit 0 = all passed
    scripts/test_tier.py fast|slow|all --count      print the tier's test count only
    scripts/test_tier.py fast|slow|all --list       print each test id with its slow reason ('-' when fast)
    scripts/test_tier.py fast|slow|all --files      print each test file of the tier with its test count
    scripts/test_tier.py fast --shards [--workers N]
                                                    run the tier in shard processes (default min(cpu count, 8), or
                                                    MESH_TEST_WORKERS); exit 0 = every shard passed and ran exactly
                                                    the tests it was given, and their sum is the discovered count
    scripts/test_tier.py fast --shard K/N           run shard K of N alone (the command a failing shard prints)

Discovery is the same as `python3 -m unittest discover -s tests`, so fast + slow = all, always. Shards are whole
test files, assigned deterministically (largest measured cost first, to the least loaded shard; scripts/
test_costs.json holds the cost per file, `_default` for a file not in it). Each shard process gets a fresh TMPDIR and
HOME, removed after it; its output is printed in one block when it ends, never interleaved.
"""

from __future__ import annotations

import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / "tests"
COSTS = Path(__file__).resolve().with_name("test_costs.json")
TIERS = ("fast", "slow", "all")
RESULT = "SHARD-RESULT "  # the last stdout line of a shard process: its machine-readable result
WORKERS_VAR = "MESH_TEST_WORKERS"


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def reason(test: unittest.TestCase) -> str | None:
    """The slow marker of a test: its method's, else its class's (a load error test is never slow)."""
    method = getattr(test, getattr(test, "_testMethodName", ""), None)
    return getattr(method, "mesh_slow", None) or getattr(type(test), "mesh_slow", None)


def file_of(test_id: str) -> str:
    """The test module (file stem) of a test id; a module that failed to import is named by the id's last part."""
    parts = test_id.split(".")
    return parts[-1] if parts[0] == "unittest" else parts[0]


def select(tier: str) -> list[unittest.TestCase]:
    tests = list(flatten(unittest.defaultTestLoader.discover(str(TESTS))))
    if tier == "all":
        return tests
    return [t for t in tests if (reason(t) is not None) == (tier == "slow")]


def plan(tests: list[unittest.TestCase], n: int) -> list[list[str]]:
    """Deterministic by file: files by measured cost, largest first (ties by name), each to the least loaded shard
    (ties to the lowest index). Never more shards than files."""
    table = json.loads(COSTS.read_text(encoding="utf-8"))
    default, costs = float(table["_default"]), table["cpu_s"]
    files = sorted({file_of(t.id()) for t in tests}, key=lambda f: (-float(costs.get(f, default)), f))
    shards: list[list[str]] = [[] for _ in range(max(1, min(n, len(files))))]
    load = [0.0] * len(shards)
    for f in files:
        i = min(range(len(shards)), key=lambda k: (load[k], k))
        shards[i].append(f)
        load[i] += float(costs.get(f, default))
    return shards


def cpu_children() -> float:
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def run_here(tests: list[unittest.TestCase], label: str) -> tuple[bool, int, list[str]]:
    started = time.monotonic()
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(tests))
    own = resource.getrusage(resource.RUSAGE_SELF)
    cpu = own.ru_utime + own.ru_stime + cpu_children()
    failed = [t.id() for t, _ in result.failures + result.errors] + [t.id() for t in result.unexpectedSuccesses]
    wall = time.monotonic() - started
    print(f"{label}: {result.testsRun} tests, {wall:.1f} s wall, {cpu:.1f} CPU-s", file=sys.stderr)
    return result.wasSuccessful(), result.testsRun, failed


def run_shard(tier: str, spec: str) -> int:
    """One shard alone (`K/N`): its files from the same plan, run in this process."""
    k, _, n = spec.partition("/")
    if not (k.isdigit() and n.isdigit() and 1 <= int(k) <= int(n)):
        print(f"--shard wants K/N with 1 <= K <= N, got {spec!r}", file=sys.stderr)
        return 2
    tests = select(tier)
    shards = plan(tests, int(n))
    if int(k) > len(shards):
        print(f"shard {spec}: there are only {len(shards)} shards (one file per shard at most)", file=sys.stderr)
        return 2
    mine = set(shards[int(k) - 1])
    given = [t for t in tests if file_of(t.id()) in mine]
    ok, ran, failed = run_here(given, f"shard {spec} ({tier})")
    print(RESULT + json.dumps({"given": len(given), "ran": ran, "ok": ok, "failed": failed}), flush=True)
    return 0 if ok and ran == len(given) else 1


def _shard_process(tier: str, k: int, n: int) -> dict:
    """Shard k of n in its own process with a fresh TMPDIR and HOME (removed after); its output is kept whole."""
    scratch = Path(tempfile.mkdtemp(prefix=f"mesh-shard-{k}-"))
    for sub in ("tmp", "home"):
        (scratch / sub).mkdir()
    env = {**os.environ, "TMPDIR": str(scratch / "tmp"), "HOME": str(scratch / "home")}
    t0 = time.monotonic()
    try:
        p = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), tier, "--shard", f"{k}/{n}"],
            cwd=REPO, env=env, capture_output=True, text=True,
        )  # fmt: skip
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    lines = p.stdout.splitlines()
    res = json.loads(lines[-1][len(RESULT) :]) if lines and lines[-1].startswith(RESULT) else None
    return {"k": k, "rc": p.returncode, "res": res, "log": p.stderr, "wall": time.monotonic() - t0}


def run_sharded(tier: str, workers: int) -> int:
    tests = select(tier)
    shards = plan(tests, workers)
    n = len(shards)
    given = [sum(1 for t in tests if file_of(t.id()) in set(files)) for files in shards]
    print(f"tier {tier}: {len(tests)} tests discovered, {n} shards by file", file=sys.stderr)
    started, cpu0 = time.monotonic(), cpu_children()
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = [pool.submit(_shard_process, tier, k, n) for k in range(1, n + 1)]
        outcomes = []
        for fut in futures:  # printed in shard order, each shard's output as one block
            o = fut.result()
            outcomes.append(o)
            print(f"\n----- shard {o['k']}/{n}: {', '.join(shards[o['k'] - 1])}", file=sys.stderr)
            print(o["log"].rstrip(), file=sys.stderr)
    problems, ran = [], 0
    for o, want in zip(outcomes, given):
        tag, res, again = f"shard {o['k']}/{n}", o["res"], f"re-run: scripts/test_tier.py {tier} --shard {o['k']}/{n}"
        if res is None or o["rc"] not in (0, 1):
            problems.append(f"{tag}: CRASHED (exit {o['rc']}, no result line); {again}")
            continue
        ran += res["ran"]
        if res["ran"] == 0:
            problems.append(f"{tag}: ran ZERO tests; {again}")
        elif res["ran"] != want or res["given"] != want:
            problems.append(f"{tag}: ran {res['ran']} of the {want} tests it was given; {again}")
        for tid in res["failed"]:
            problems.append(f"{tag}: FAILED {file_of(tid)}.py {tid}; {again}")
    if ran != len(tests):
        problems.append(f"discovered {len(tests)} tests but the shards ran {ran}")
    walls = ", ".join(f"{o['wall']:.0f}" for o in outcomes)
    print(
        f"\ntier {tier}: discovered {len(tests)}, ran {ran} across {n} shards, {time.monotonic() - started:.1f} s wall,"
        f" {cpu_children() - cpu0:.1f} CPU-s (shard walls: {walls} s)",
        file=sys.stderr,
    )
    for line in problems:
        print(line, file=sys.stderr)
    return 1 if problems else 0


def workers_default() -> int:
    raw = os.environ.get(WORKERS_VAR, "")
    return int(raw) if raw.isdigit() and int(raw) > 0 else min(os.cpu_count() or 1, 8)


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args or args[0] not in TIERS:
        print(__doc__, file=sys.stderr)
        return 2
    tier, opts = args[0], args[1:]
    if len(opts) == 2 and opts[0] == "--shard":
        return run_shard(tier, opts[1])
    if opts == ["--shards"]:
        return run_sharded(tier, workers_default())
    if len(opts) == 3 and opts[:2] == ["--shards", "--workers"] and opts[2].isdigit() and int(opts[2]) > 0:
        return run_sharded(tier, int(opts[2]))
    if opts not in ([], ["--count"], ["--list"], ["--files"]):
        print(__doc__, file=sys.stderr)
        return 2
    tests = select(tier)
    if opts == ["--count"]:
        print(len(tests))
    elif opts == ["--list"]:
        for t in tests:
            print(f"{t.id()}\t{reason(t) or '-'}")
    elif opts == ["--files"]:
        per: dict[str, int] = {}
        for t in tests:
            per[file_of(t.id())] = per.get(file_of(t.id()), 0) + 1
        for f, c in sorted(per.items()):
            print(f"{f}.py\t{c}")
    else:
        ok, ran, _ = run_here(tests, f"tier {tier}")
        return 0 if ok and ran == len(tests) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
