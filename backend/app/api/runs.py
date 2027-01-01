"""Starts, stops and remembers runs. Each run is a folder with `run.json` and `events.jsonl`; the events
are both the live feed and the history, so an old run is shown exactly like a running one.

The uploaded CRM is used in memory and never saved; a run only mentions the accounts that matched.
"""

import asyncio
import json
import traceback
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import ROOT, Settings
from app.context import Clients, RunContext, open_clients
from app.pipeline.normalise import group_companies
from app.pipeline.runner import Pipeline
from app.schemas import Company, CrmAccount, Result
from app.tracing import RunLog

POLL_SECONDS = 0.3
EXAMPLE = ROOT / "examples" / "run"  # a real finished run, to look around without keys or cost


class AlreadyRunning(Exception):
    """One run at a time keeps the cost and the rate limits easy to follow."""


class Runs:
    def __init__(
        self,
        load_settings: Callable[[], Settings] = Settings,
        open_clients: Callable[[Settings], AbstractAsyncContextManager[Clients]] = open_clients,
    ):
        self.load_settings = load_settings  # read again for every run, so a new key needs no restart
        self.open_clients = open_clients
        self.root = load_settings().runs_dir
        self.tasks: dict[str, asyncio.Task] = {}

    def start(self, companies: list[Company], accounts: list[CrmAccount]) -> str:
        if self.tasks:
            raise AlreadyRunning
        started = datetime.now()
        run_id = started.strftime("%Y%m%d-%H%M%S")
        log = RunLog(self.root / run_id / "events.jsonl")
        about = {
            "id": run_id,
            "started": started.isoformat(timespec="seconds"),
            "companies": [company.model_dump() for company in companies],
        }
        (self.root / run_id / "run.json").write_text(json.dumps(about, ensure_ascii=False), encoding="utf-8")

        task = asyncio.create_task(self._research(companies, accounts, log))
        self.tasks[run_id] = task
        task.add_done_callback(lambda _: self.tasks.pop(run_id))
        return run_id

    async def _research(self, companies: list[Company], accounts: list[CrmAccount], log: RunLog) -> None:
        settings, status, error = self.load_settings(), "done", None
        try:
            async with self.open_clients(settings) as clients:
                context = RunContext(settings, clients, accounts, log)
                await Pipeline(context).run(group_companies(companies, accounts))
        except asyncio.CancelledError:
            status = "stopped"
        except Exception as problem:  # the page says why; the terminal shows where
            status, error = "failed", f"{type(problem).__name__}: {problem}"
            traceback.print_exc()
        log.write("", "finished", status=status, error=error)

    def stop(self, run_id: str) -> None:
        if task := self.tasks.get(run_id):
            task.cancel()

    def all(self) -> list[dict[str, Any]]:
        """Every run, newest first."""
        folders = sorted((path.parent for path in self.root.glob("*/run.json")), reverse=True)
        return [self.about(folder.name) for folder in folders]

    def about(self, run_id: str) -> dict[str, Any]:
        """Raises KeyError for a run that does not exist."""
        about = json.loads((self._folder(run_id) / "run.json").read_text(encoding="utf-8"))
        return {**about, "status": self._status(run_id)}

    def companies(self, run_id: str) -> list[Company]:
        return [Company(**company) for company in self.about(run_id)["companies"]]

    def results(self, run_id: str) -> list[Result]:
        return [Result(**event) for event in self._events(run_id) if event["event"] == "result"]

    async def follow(self, run_id: str) -> AsyncIterator[dict[str, Any]]:
        """Every event so far, then new ones as they happen, until the run is over."""
        event = {}
        with (self._folder(run_id) / "events.jsonl").open(encoding="utf-8") as file:
            running = True
            while running:
                running = run_id in self.tasks  # asked before reading, so the last lines are never missed
                for line in file:
                    event = json.loads(line)
                    yield event
                if running:
                    await asyncio.sleep(POLL_SECONDS)
        if event.get("event") != "finished":  # the app was closed in the middle of the run
            yield {"event": "finished", "company": "", "status": "interrupted", "time": event.get("time")}

    def _status(self, run_id: str) -> str:
        if run_id in self.tasks:
            return "running"
        events = self._events(run_id)
        finished = events and events[-1]["event"] == "finished"
        return events[-1]["status"] if finished else "interrupted"

    def _events(self, run_id: str) -> list[dict[str, Any]]:
        text = (self._folder(run_id) / "events.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def _folder(self, run_id: str) -> Path:
        """Only ids that are really in the runs folder: an id never becomes a path to somewhere else."""
        folders = {path.parent.name: path.parent for path in self.root.glob("*/run.json")}
        return (folders | {"example": EXAMPLE})[run_id]
