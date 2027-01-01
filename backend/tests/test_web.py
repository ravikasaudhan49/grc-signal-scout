"""The web app from upload to download, with the fake clients from `fakes.py`."""

import asyncio
import io
import json
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fakes import ACME_TEXT, ACME_URL, RUN_DATE, call, run_context
from openpyxl import load_workbook

from app.api.activity import describe
from app.api.runs import Runs
from app.api.server import FRONTEND, create_app
from app.config import Settings

CRM = "name,domain,status,notes\nInitech,initech.com,Customer,secret"
UPLOAD = {"companies": "name,country\nAcme,UK", "crm": CRM}
JSON_TEXT = json.dumps(UPLOAD)
SCRIPTS = [
    [[call("record_entity", official_domain="acme.com")]],
    [
        [call("read_page", url=ACME_URL)],
        [
            call(
                "record_evidence",
                events=[
                    {
                        "url": ACME_URL,
                        "quote": ACME_TEXT.strip().split(". ")[0],
                        "event_date": "2026-03-12",
                        "event_kind": "enforcement",
                        "summary": "=Acme was fined",
                    }
                ],
            )
        ],
    ],
]


@pytest.fixture
def open_app(tmp_path):
    """Returns a function that builds a browser-like client for an app whose agent follows a script."""

    def build(*scripts, keys=True, wait_forever=False, crash=False, **headers):
        key = "test-key" if keys else ""
        paths = {"runs_dir": tmp_path / "runs", "_env_file": None}
        settings = Settings(gemini_api_key=key, tavily_api_key=key, run_date=RUN_DATE, **paths)

        @asynccontextmanager
        async def fake_clients(_):
            if wait_forever:
                await asyncio.Event().wait()
            if crash:
                raise RuntimeError("no network")
            yield run_context(tmp_path, *scripts).clients

        runs = Runs(lambda: settings, fake_clients)
        transport = httpx.ASGITransport(create_app(runs))
        return httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000", headers=headers)

    return build


async def updates(client, run_id):
    """Every update the browser gets, until the run is over."""
    text = (await client.get(f"/api/runs/{run_id}/events")).text
    return [json.loads(line.removeprefix("data: ")) for line in text.splitlines() if line]


async def test_a_run_from_upload_to_download(open_app, tmp_path):
    client = open_app(*SCRIPTS)
    check = (await client.post("/api/check", json=UPLOAD)).json()
    assert (check["companies"], check["accounts"], check["customers"]) == (1, 1, 1)

    run_id = (await client.post("/api/runs", json=UPLOAD)).json()["id"]
    seen = await updates(client, run_id)
    steps = [(update["text"], update["detail"]) for update in seen if update["type"] == "activity"]
    assert ("Reading a page", "news.example/acme") in steps
    [result] = [update for update in seen if update["type"] == "result"]
    assert (result["tier"], result["website"], len(result["claims"])) == ("Warm", "acme.com", 1)
    assert seen[-1]["type"] == "finished" and seen[-1]["status"] == "done"

    assert await updates(client, run_id) == seen  # a finished run is shown from the same events
    [past] = (await client.get("/api/runs")).json()["runs"]
    assert (past["id"], past["status"]) == (run_id, "done")

    file = await client.get(f"/api/runs/{run_id}/results.xlsx")
    workbook = load_workbook(io.BytesIO(file.content))
    assert [cell.value for cell in workbook["Leads"][2]][:3] == ["Acme", "UK", "Warm"]
    happened = workbook["Evidence"]["B2"]
    assert (happened.value, happened.data_type) == ("=Acme was fined", "s")  # text, not a formula

    saved = "".join(path.read_text() for path in (tmp_path / "runs").rglob("*") if path.is_file())
    assert "secret" not in saved and "initech" not in saved.lower()  # the CRM is not saved


async def test_stop_and_only_one_run_at_a_time(open_app):
    client = open_app(wait_forever=True)
    run_id = (await client.post("/api/runs", json=UPLOAD)).json()["id"]
    assert (await client.post("/api/runs", json=UPLOAD)).status_code == 409
    await asyncio.sleep(0)  # let the run begin
    await client.post(f"/api/runs/{run_id}/stop")
    assert (await updates(client, run_id))[-1]["status"] == "stopped"


async def test_a_crashed_run_says_why(open_app):
    client = open_app(crash=True)
    run_id = (await client.post("/api/runs", json=UPLOAD)).json()["id"]
    last = (await updates(client, run_id))[-1]
    assert (last["status"], last["error"]) == ("failed", "RuntimeError: no network")


async def test_a_run_cut_off_by_closing_the_app_is_interrupted(open_app, tmp_path):
    client = open_app(*SCRIPTS)
    run_id = (await client.post("/api/runs", json=UPLOAD)).json()["id"]
    await updates(client, run_id)
    log = tmp_path / "runs" / run_id / "events.jsonl"
    log.write_text("\n".join(log.read_text().splitlines()[:3]) + "\n")
    assert (await updates(client, run_id))[-1]["status"] == "interrupted"
    assert (await client.get(f"/api/runs/{run_id}")).json()["status"] == "interrupted"


async def test_the_example_run_opens_without_keys(open_app):
    client = open_app(keys=False)
    seen = await updates(client, "example")
    assert sum(len(update["company_ids"]) for update in seen if update["type"] == "result") == 10
    assert (seen[-1]["type"], seen[-1]["status"]) == ("finished", "done")
    assert (await client.get("/api/runs/example/results.xlsx")).status_code == 200
    assert (await client.get("/api/runs")).json()["runs"] == []  # it is not one of your own runs


async def test_problems_are_shown_in_words(open_app):
    wrong = await open_app().post("/api/check", json={"companies": "city\nParis"})
    assert wrong.status_code == 400 and "'company name' column" in wrong.json()["error"]
    many = await open_app().post("/api/check", json={"companies": "name\n" + "Acme\n" * 51})
    assert "at most 50" in many.json()["error"]
    no_keys = open_app(keys=False)
    assert (await no_keys.get("/api/runs")).json()["missing_keys"] == ["GEMINI_API_KEY", "TAVILY_API_KEY"]
    assert ".env" in (await no_keys.post("/api/runs", json=UPLOAD)).json()["error"]


async def test_only_this_computer_and_this_page_can_use_the_app(open_app):
    assert (await open_app(host="evil.example").get("/api/runs")).status_code == 400
    # A form on another website can only post text or form data, never JSON.
    for content_type in ("text/plain", "application/x-www-form-urlencoded"):
        headers = {"Content-Type": content_type}
        assert (await open_app().post("/api/runs", content=JSON_TEXT, headers=headers)).status_code == 422
    assert (await open_app().post("/api/runs", content=JSON_TEXT)).status_code == 422
    for run_id in ("nope", "..", "%2e%2e%2fcache"):
        assert (await open_app().get(f"/api/runs/{run_id}/events")).status_code == 404


async def test_the_page_and_its_files_are_served(open_app):
    assert "Signal Scout" in (await open_app().get("/")).text
    files = [path.relative_to(FRONTEND) for path in FRONTEND.rglob("*") if path.is_file()]
    assert Path("js/app.js") in files
    for file in files:
        assert (await open_app().get(f"/static/{file}")).status_code == 200


def test_activity_is_described_in_plain_words():
    search = {"event": "tool_call", "tool": "web_search", "args": {"query": "Acme fine"}}
    assert describe(search) == ("Searching the web", "Acme fine")
    blocked = {
        "event": "tool_result",
        "tool": "read_page",
        "output": "error: could not read the page (timeout)",
    }
    assert describe(blocked) == ("Could not open that page", "timeout")
    assert describe({**blocked, "output": "Acme was fined"}) is None
    assert describe({**search, "args": {}}) is None  # the model left the query out
