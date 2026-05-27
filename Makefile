run = uv run

.PHONY: test
test:
	$(run) pytest --cov=posting tests/ -n 24 -m "not serial" $(ARGS)
	$(run) pytest --cov-report term-missing --cov-append --cov=posting tests/ -m serial $(ARGS)

.PHONY: test-snapshot-update
test-snapshot-update:
	$(run) pytest --cov=posting tests/ -n 24 -m "not serial" --snapshot-update $(ARGS)
	$(run) pytest --cov-report term-missing --cov-append --cov=posting tests/ -m serial --snapshot-update $(ARGS)


.PHONY: test-ci
test-ci:
	$(run) pytest --cov=posting tests/ --cov-report term-missing $(ARGS)


.PHONY: check
check:
	$(run) python scripts/devcheck.py --baseline $(ARGS)

.PHONY: check-baseline
check-baseline:
	$(run) python scripts/devcheck.py --baseline $(ARGS)

.PHONY: check-strict
check-strict:
	$(run) python scripts/devcheck.py --strict $(ARGS)

.PHONY: check-update-baseline
check-update-baseline:
	$(run) python scripts/devcheck.py --update-baseline

.PHONY: check-list
check-list:
	$(run) python scripts/devcheck.py --list
