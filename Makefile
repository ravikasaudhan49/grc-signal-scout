.PHONY: run test

# Installs what is needed the first time, then starts the app and opens it in the browser.
run: .venv
	.venv/bin/signal-scout

test: .venv
	.venv/bin/ruff check src tests
	.venv/bin/pytest -q

.venv: pyproject.toml
	python3 -m venv .venv
	.venv/bin/pip install -q -e ".[dev]"
	touch .venv
