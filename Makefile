RUN := uv run python
SKILL := $(RUN) .claude/skills/data-profiler/run.py

.PHONY: test profile-customers profile-events profile-clean ui clean

test:               ## unit tests for the profiler, detectors, and the browser view
	uv run pytest -q

profile-customers:  ## model-free profile of the sample customer CSV (flags the PII columns)
	$(SKILL) samples/customers.csv --markdown

profile-events:     ## model-free profile of the sample events JSON
	$(SKILL) samples/events.json --markdown

profile-clean:      ## model-free profile of the tidy CSV (nothing sensitive found)
	$(SKILL) samples/clean.csv --markdown

ui:                 ## browser view -> http://127.0.0.1:8773
	$(RUN) ui/server.py

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
