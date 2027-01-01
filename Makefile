.PHONY: check check-fast test test-fast test-slow test-tiers gc scrub formal
check:  # the full gate: every test (fast tier in shards, slow tier serial)
	scripts/audit.sh
check-fast:  # the fast gate: the fast test tier, every other gate the same (WO-0053)
	scripts/audit.sh --fast
test:
	python3 -m unittest discover -s tests -v
test-fast:  # the fast tier in shard processes (MESH_TEST_WORKERS overrides the worker count)
	python3 scripts/test_tier.py fast --shards
test-slow:  # tests that need a real process or a real timeout (marked with tests/_helpers.py slow)
	python3 scripts/test_tier.py slow
test-tiers:  # the test count of each tier; fast + slow = all
	@for t in fast slow all; do printf '%s %s\n' $$t "$$(python3 scripts/test_tier.py $$t --count)"; done
gc:
	python3 scripts/gc/check_docs_drift.py --exclude templates --exclude docs/core
	python3 scripts/gc/check_structure.py --exclude templates --exclude docs/core
scrub:
	scripts/scrub.sh
formal:  # TLA+ model check of the work-item state model; needs a JRE + TLC, so not part of check
	scripts/formal-check.sh
