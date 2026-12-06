# One-command execution:   make run
# Everything else is optional.

IMAGE ?= yubi-apms

.PHONY: run test bench bench-quick run-local test-local clean

# Build the image and run the 50-client / 2-year simulation + independent verification.
run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

# Full automated suite (unit, edge, invariant, adversarial, integration) inside the image.
test:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m pytest -q -p no:cacheprovider

# Full benchmark suite (~7 min). Results are written into benchmarks/results/ on the host.
bench:
	docker build -t $(IMAGE) .
	docker run --rm -v "$(CURDIR)/benchmarks/results:/app/benchmarks/results" $(IMAGE) python -m apms benchmark

bench-quick:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m apms benchmark --quick --out /tmp/bench

# Without Docker (needs Python >= 3.11 and: pip install --no-deps -r requirements.lock)
run-local:
	PYTHONPATH=src python -m apms run --clients-file data/sample/clients.json --verify

test-local:
	PYTHONPATH=src python -m pytest -q -p no:cacheprovider

clean:
	rm -rf .pytest_cache .hypothesis reports dist
	find . -name __pycache__ -prune -exec rm -rf {} +
