# Demos (see demos/README.md). Run from tools/gym with the gym venv active.
PY ?= python

.PHONY: demos demo-hull demo-colreg demo-grader test-demos
demos: demo-hull demo-colreg demo-grader
demo-hull:
	$(PY) -m demos.hull_search
demo-colreg:
	$(PY) -m demos.colreg_safety
demo-grader:
	$(PY) -m demos.grader_release
test-demos:
	$(PY) -m pytest -q tests/test_demos.py
