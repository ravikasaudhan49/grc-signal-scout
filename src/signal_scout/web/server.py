"""The local web app: a few JSON routes, a live event stream, and the static page that uses them."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from signal_scout.pipeline.inputs import InputError, parse_companies, parse_crm
from signal_scout.report import build_workbook
from signal_scout.schemas import Company, CrmAccount, CrmStatus
from signal_scout.web.activity import for_browser
from signal_scout.web.runs import AlreadyRunning, Runs

STATIC = Path(__file__).parent / "static"
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Upload(BaseModel):
    """The text of the two CSV files."""

    companies: str
    crm: str = ""


def create_app(runs: Runs) -> FastAPI:
    app = FastAPI(title="Signal Scout")
    # Only this computer may use the app, even if another website points its own name at it.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(InputError)
    async def input_error(request: Request, error: InputError) -> JSONResponse:
        return JSONResponse({"error": str(error)}, status_code=400)

    @app.exception_handler(AlreadyRunning)
    async def already_running(request: Request, error: AlreadyRunning) -> JSONResponse:
        return JSONResponse({"error": "A run is already in progress."}, status_code=409)

    @app.exception_handler(KeyError)
    async def no_such_run(request: Request, error: KeyError) -> JSONResponse:
        return JSONResponse({"error": "That run does not exist."}, status_code=404)

    def read(upload: Upload) -> tuple[list[Company], list[CrmAccount]]:
        companies, accounts = parse_companies(upload.companies), parse_crm(upload.crm)
        limit = runs.load_settings().max_companies_per_run
        if len(companies) > limit:
            raise InputError(f"This file has {len(companies)} companies. One run takes at most {limit}.")
        return companies, accounts

    @app.post("/api/check")
    async def check(upload: Upload) -> dict:
        """What the files contain and what a run would cost, before anything is spent."""
        companies, accounts = read(upload)
        return {
            "companies": len(companies),
            "accounts": len(accounts),
            "customers": sum(account.status == CrmStatus.CUSTOMER for account in accounts),
            "estimated_usd": len(companies) * runs.load_settings().estimated_usd_per_company,
        }

    @app.get("/api/runs")
    async def list_runs() -> dict:
        return {"runs": runs.all(), "missing_keys": runs.load_settings().missing_keys}

    @app.post("/api/runs")
    async def start_run(upload: Upload) -> dict:
        if missing := runs.load_settings().missing_keys:
            raise InputError(f"Add {' and '.join(missing)} to the .env file first.")
        return {"id": runs.start(*read(upload))}

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict:
        return runs.about(run_id)

    @app.post("/api/runs/{run_id}/stop")
    async def stop_run(run_id: str) -> dict:
        runs.stop(run_id)
        return {}

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str) -> StreamingResponse:
        runs.about(run_id)  # a 404 now, not an error in the middle of the stream
        return StreamingResponse(stream(run_id), media_type="text/event-stream")

    async def stream(run_id: str) -> AsyncIterator[str]:
        async for event in runs.follow(run_id):
            if update := for_browser(event):
                yield f"data: {json.dumps(update, ensure_ascii=False)}\n\n"

    @app.get("/api/runs/{run_id}/results.xlsx")
    async def download(run_id: str) -> Response:
        workbook = build_workbook(runs.companies(run_id), runs.results(run_id))
        name = f'attachment; filename="signal-scout-{run_id}.xlsx"'
        return Response(workbook, media_type=EXCEL, headers={"Content-Disposition": name})

    @app.get("/")
    async def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC))
    return app
