"""FastAPI application: JSON API + server-rendered dashboard pages."""

import json as _json
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .ingest import IngestError, IngestResult
from .stats import club_history, club_stats
from .store import Store

SCOPES = ("all", "latest")


class ScrapeRequest(BaseModel):
    url: str = Field(min_length=1)


class CaddyQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500)


def create_app(data_dir: Path, ingest_fn=None) -> FastAPI:
    """Build the app. `ingest_fn(url) -> IngestResult` is injectable for tests;
    defaults to the shared ingest flow against `data_dir`.

    SHOTLEDGER_ARCHIVE_DIR, if set, additionally archives every scraped report's
    raw JSON to that directory. A CLI `scrape --archive-dir` overrides it there.
    """
    data_dir = Path(data_dir)
    if ingest_fn is None:
        from .ingest import ingest

        def ingest_fn(url, **kwargs):
            return ingest(url, data_dir=data_dir, **kwargs)

    app = FastAPI(title="ShotLedger", docs_url="/api/docs")
    app.state.data_dir = data_dir
    # None unless SHOTLEDGER_ARCHIVE_DIR is set; scrape routes pass it to ingest.
    from .config import archive_dir_from_env
    app.state.archive_dir = archive_dir_from_env()

    def store() -> Store:
        return Store(data_dir / "shotledger.db")

    def load_shots(request: Request) -> pd.DataFrame:
        scope = request.query_params.get("scope", "all")
        since = request.query_params.get("since") or None
        club = request.query_params.get("club") or None
        if scope not in SCOPES:
            raise HTTPException(400, f"scope must be one of {SCOPES}")
        try:
            return store().load_shots(
                scope="since" if since else scope, since=since, club=club)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    # ------------------------------------------------------------------
    # JSON API
    # ------------------------------------------------------------------

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/api/shots")
    def api_shots(request: Request):
        return _records(load_shots(request))

    @app.get("/api/stats")
    def api_stats(request: Request):
        return _records(club_stats(load_shots(request)))

    @app.get("/api/dispersion")
    def api_dispersion(request: Request):
        from .dispersion import dispersion_stats
        return _records(dispersion_stats(load_shots(request)))

    @app.get("/api/dispersion/history")
    def api_dispersion_history(request: Request):
        from .dispersion import dispersion_history
        return _records(dispersion_history(load_shots(request)))

    @app.get("/api/dispersion/aim")
    def api_dispersion_aim(request: Request):
        from .dispersion import aim_zone
        return _records(aim_zone(load_shots(request)))

    @app.get("/api/dispersion/window")
    def api_dispersion_window(request: Request):
        """The yard box each club actually covers, from the real shot extremes."""
        from .dispersion import aim_window
        return _records(aim_window(load_shots(request)))

    @app.get("/api/history")
    def api_history(request: Request):
        return _records(club_history(load_shots(request)))

    @app.get("/api/reports")
    def api_reports():
        return _records(store().list_reports())

    @app.post("/api/reports", status_code=201)
    def api_scrape(req: ScrapeRequest, request: Request):
        _check_origin(request)
        url = req.url.strip()
        if not url:
            raise HTTPException(400, "No URL provided.")
        try:
            result: IngestResult = ingest_fn(url, archive_dir=app.state.archive_dir)
        except IngestError as exc:
            raise HTTPException(400, str(exc))
        return {"report_id": result.report_id, "shot_count": result.shot_count,
                "session_date": result.session_date, "clubs": result.clubs}

    @app.get("/api/caddy")
    def api_caddy_greeting():
        from .caddy import SAMPLE_QUESTIONS, AgentCaddy
        agent = AgentCaddy.from_data_dir(data_dir, width=None)
        greeting = agent.greeting(with_questions=False)
        if agent.log.session_dates():
            agent.remember()
        return {"greeting": greeting, "questions": SAMPLE_QUESTIONS}

    @app.post("/api/caddy/ask")
    def api_caddy_ask(req: CaddyQuestion, request: Request):
        _check_origin(request)
        from .caddy import AgentCaddy
        agent = AgentCaddy.from_data_dir(data_dir, width=None)
        answer = agent.ask(req.question.strip())
        if agent.log.session_dates():
            agent.remember()
        return {"answer": answer}

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------

    from .web.pages import register_pages
    register_pages(app, store, load_shots)

    return app


def _records(df: pd.DataFrame):
    if df.empty:
        return []
    return jsonable(df.to_dict(orient="records"))


def jsonable(records):
    """Coerce numpy/timestamp values into JSON-safe types."""
    return _json.loads(pd.DataFrame(records).to_json(orient="records", date_format="iso"))


def _check_origin(request: Request):
    """CSRF guard: a browser POST must come from this app's own origin."""
    origin = request.headers.get("origin")
    if origin is None:
        return  # non-browser clients (curl, tests) send no Origin
    if origin.rstrip("/") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Cross-origin requests are not allowed.")


def _csv_response(df: pd.DataFrame, filename: str):
    return PlainTextResponse(
        df.to_csv(index=False),
        media_type="text/csv",
        headers={"content-disposition": f'attachment; filename="{filename}"'},
    )


def _error_page(message: str, status_code: int = 404) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><html><body style='font-family:sans-serif;padding:3rem'>"
        f"<h1>{status_code}</h1><p>{message}</p><p><a href='/'>Back to dashboard</a></p>"
        f"</body></html>", status_code=status_code)
