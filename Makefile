.PHONY: run test evaluate

VENV = backend/.venv

# Installs what is needed the first time, then starts the app and opens it in the browser.
run: $(VENV)
	PYTHONWARNINGS=ignore $(VENV)/bin/signal-scout

# No keys and no network needed.
test: $(VENV)
	cd backend && .venv/bin/ruff check . && .venv/bin/pytest -q

# Compares a run of the example companies with their hand labels.
evaluate: $(VENV)
	$(VENV)/bin/python -m app.evaluate $(RUN)

$(VENV): backend/pyproject.toml
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -e "./backend[dev]"
	touch $(VENV)
