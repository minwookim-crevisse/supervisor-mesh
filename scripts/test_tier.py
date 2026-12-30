#!/usr/bin/env python3
"""Runs one tier of the unit suite (WO-0053). The tier of a test is decided by the `slow(reason)` marker from
tests/_helpers.py, set on the test method or on its TestCase class (inherited by subclasses); unmarked tests are fast.

    scripts/test_tier.py fast|slow|all            run the tier, print its count and wall time; exit 0 = all passed
    scripts/test_tier.py fast|slow|all --count    print the tier's test count only
    scripts/test_tier.py slow --list              print each slow test id with its reason

Discovery is the same as `python3 -m unittest discover -s tests`, so fast + slow = all, always.
"""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
TIERS = ("fast", "slow", "all")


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


def select(tier: str) -> list[unittest.TestCase]:
    tests = list(flatten(unittest.defaultTestLoader.discover(str(TESTS))))
    if tier == "all":
        return tests
    return [t for t in tests if (reason(t) is not None) == (tier == "slow")]


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in TIERS or not set(argv[2:]) <= {"--count", "--list"}:
        print(__doc__, file=sys.stderr)
        return 2
    tier = argv[1]
    tests = select(tier)
    if "--count" in argv:
        print(len(tests))
        return 0
    if "--list" in argv:
        for t in tests:
            print(f"{t.id()}\t{reason(t) or '-'}")
        return 0
    started = time.monotonic()
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(tests))
    print(f"tier {tier}: {result.testsRun} tests, {time.monotonic() - started:.1f} s wall", file=sys.stderr)
    return 0 if result.wasSuccessful() and result.testsRun == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
