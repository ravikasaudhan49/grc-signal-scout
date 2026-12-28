VENV := .venv
BIN := $(VENV)/bin
SUBMISSION := ravi_kasaudhan

.PHONY: install run test eval zip

$(BIN)/lead-agent: pyproject.toml
	python3 -m venv $(VENV)
	$(BIN)/pip install -q -e ".[dev]"

install: $(BIN)/lead-agent

run: install
	$(BIN)/lead-agent --run v2

test: install
	$(BIN)/pytest -q

eval: install
	$(BIN)/python -m lead_agent.evaluate

# The submission zip, built next to the submission folder. Secrets, the virtualenv and caches stay out.
zip:
	@test -f ../video.mp4 || echo "warning: ../video.mp4 is missing"
	cd ../.. && rm -f $(SUBMISSION).zip && zip -rq $(SUBMISSION).zip $(SUBMISSION) \
		-x '*/.env' '*/.venv/*' '*/cache/*' '*/__pycache__/*' '*/.pytest_cache/*' '*/.ruff_cache/*' \
		'*.egg-info/*' '*.DS_Store'
	@echo "Built ../../$(SUBMISSION).zip"
