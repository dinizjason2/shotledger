"""Server-rendered dashboard pages (Jinja2) for the TrackMan app."""

from pathlib import Path

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .. import figures
from ..stats import club_history, club_stats

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _scope_params(request: Request):
    """Parse/validate scope, since, club query params for pages."""
    scope = request.query_params.get("scope", "all")
    if scope not in ("all", "latest"):
        scope = "all"
    return scope, request.query_params.get("since") or None, request.query_params.get("club") or None


def register_pages(app: FastAPI, store_fn, load_shots_fn):
    """Attach page routes to the app (created in api.create_app)."""

    @app.get("/", response_class=HTMLResponse)
    def overview(request: Request):
        shots = load_shots_fn(request)
        reports = store_fn().list_reports()
        if shots.empty and reports.empty:
            return templates.TemplateResponse(request, "empty.html.jinja", {"active": ""})
        stats = club_stats(shots)
        headline = {
            "shots": int(shots["carry_yd"].size),
            "sessions": int(reports["report_id"].nunique()) if not reports.empty else 0,
            "clubs": int(shots["club"].nunique()),
            "date_range": _date_range(shots),
        }
        return templates.TemplateResponse(request, "overview.html.jinja", {
            "headline": headline,
            "stats": stats.to_dict(orient="records"),
            "distance_fig": figures.distance_box(shots),
            "dispersion_fig": figures.dispersion_scatter(shots),
            "scope": _scope_params(request)[0],
            "since": _scope_params(request)[1] or "",
            "active": "overview",
        })

    @app.get("/club/{club_name}", response_class=HTMLResponse)
    def club_page(request: Request, club_name: str):
        shots = store_fn().load_shots(club=club_name)
        if shots.empty:
            from ..api import _error_page
            return _error_page(f"No shots stored for club “{club_name}”.")
        stats = club_stats(shots)
        history = club_history(shots).sort_values("session_date", ascending=False)
        param_cols = ["spin_rate_rpm", "launch_angle", "club_speed_mph",
                      "dynamic_loft", "face_to_path", "attack_angle",
                      "curve", "max_height_yd", "landing_angle", "hang_time_s"]
        params = (shots.groupby("session_date")[param_cols].mean().round(1)
                  .reset_index().sort_values("session_date", ascending=False))
        return templates.TemplateResponse(request, "club.html.jinja", {
            "club": club_name,
            "stat": stats.to_dict(orient="records")[0],
            "history": history.to_dict(orient="records"),
            "params": params.to_dict(orient="records"),
            "scatters": figures.club_session_scatters(shots),
            "active": "overview",
        })

    @app.get("/trends", response_class=HTMLResponse)
    def trends(request: Request):
        shots = load_shots_fn(request)
        history = club_history(shots)
        clubs = sorted(shots["club"].unique()) if not shots.empty else []
        carry_fig = figures.trend_lines(history, "avg_carry", "Avg carry (yd)") if not history.empty else None
        bias_fig = figures.trend_lines(history, "avg_side", "Avg side (yd)") if not history.empty else None
        spread_fig = figures.trend_lines(history, "side_stdev", "Side stdev (yd)") if not history.empty else None
        return templates.TemplateResponse(request, "trends.html.jinja", {
            "carry_fig": carry_fig, "bias_fig": bias_fig, "spread_fig": spread_fig,
            "clubs": clubs, "sessions": int(history["session_date"].nunique()) if not history.empty else 0,
            "scope": _scope_params(request)[0], "since": _scope_params(request)[1] or "",
            "active": "trends",
        })

    @app.get("/shots", response_class=HTMLResponse)
    def shots_page(request: Request):
        df = load_shots_fn(request)
        clubs = sorted(store_fn().load_shots()["club"].unique())
        return templates.TemplateResponse(request, "shots.html.jinja", {
            "shots": _display_shots(df),
            "clubs": clubs,
            "club_filter": _scope_params(request)[2] or "",
            "scope": _scope_params(request)[0], "since": _scope_params(request)[1] or "",
            "active": "shots",
        })

    @app.get("/shots.csv")
    def shots_csv(request: Request):
        from ..api import _csv_response
        return _csv_response(load_shots_fn(request), "shots.csv")

    @app.get("/scrape", response_class=HTMLResponse)
    def scrape_page(request: Request):
        return templates.TemplateResponse(request, "scrape.html.jinja", {"active": "scrape"})

    @app.get("/report/{report_id}", response_class=HTMLResponse)
    def report_page(request: Request, report_id: str):
        shots = store_fn().load_shots(club=None).query("report_id == @report_id")
        if shots.empty:
            from ..api import _error_page
            return _error_page(f"No stored shots for report {report_id}.")
        stats = club_stats(shots)
        return templates.TemplateResponse(request, "report.html.jinja", {
            "report_id": report_id,
            "shots_n": len(shots),
            "session_date": shots["session_date"].max(),
            "stats": stats.to_dict(orient="records"),
            "dispersion_fig": figures.dispersion_scatter(shots),
            "distance_fig": figures.distance_box(shots),
            "active": "overview",
        })


def _display_shots(df: pd.DataFrame):
    cols = ["session_date", "club", "carry_yd", "total_yd", "carry_side_yd",
            "club_speed_mph", "spin_rate_rpm", "launch_angle", "curve",
            "face_to_path", "attack_angle", "smash_factor"]
    out = df[cols].round(1)
    return out.to_dict(orient="records")


def _date_range(shots: pd.DataFrame) -> str:
    dates = sorted(d for d in shots["session_date"].unique() if d)
    if not dates:
        return ""
    return dates[0] if len(dates) == 1 else f"{dates[0]} → {dates[-1]}"
