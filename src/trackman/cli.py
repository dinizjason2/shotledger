"""CLI: scrape TrackMan share URLs into a growing local database and analyze."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import click

from .charts import plot_carry_trend, plot_distances, plot_dispersion, plot_dispersion_trend
from .parser import parse_report
from .scraper import fetch_report, ReportFetchError
from .stats import club_history, club_stats
from .store import Store
from .urlutil import parse_share_url


def _default_data_dir() -> Path:
    return Path(os.environ.get("TRACKMAN_DATA_DIR", Path.cwd() / "data"))


def _default_output_dir() -> Path:
    return Path.cwd() / "output"


@click.group()
@click.option("--data-dir", type=click.Path(path_type=Path), default=None,
              help="Where the database and raw reports live (default ./data).")
@click.option("--output-dir", type=click.Path(path_type=Path), default=None,
              help="Where charts and CSVs are written (default ./output).")
@click.pass_context
def main(ctx, data_dir, output_dir):
    """TrackMan range-report scraper and golf-shot analyzer."""
    ctx.obj = {
        "data_dir": data_dir or _default_data_dir(),
        "output_dir": output_dir or _default_output_dir(),
    }


@main.command()
@click.argument("share_url")
@click.option("--api-url", default=None, hidden=True)
@click.pass_context
def scrape(ctx, share_url, api_url):
    """Fetch a TrackMan share report and append its shots to the database."""
    try:
        ref = parse_share_url(share_url)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"Fetching report {ref.report_id} ...")
    try:
        payload = fetch_report(ref, api_url=api_url)
    except ReportFetchError as exc:
        raise click.ClickException(str(exc))

    data_dir: Path = ctx.obj["data_dir"]
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{ref.report_id}.json").write_text(json.dumps(payload))

    shots = parse_report(payload, ball_type=ref.ball_type,
                         altitude=ref.altitude, temperature=ref.temperature)
    if not shots:
        raise click.ClickException(f"Report {ref.report_id} contained no usable shots.")
    session_date = max((s["session_date"] for s in shots if s["session_date"]), default="")

    store = Store(data_dir / "trackman.db")
    store.upsert_report(
        ref.report_id, url=share_url,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        session_date=session_date, ball_type=ref.ball_type,
        altitude=ref.altitude, temperature=ref.temperature, shot_count=len(shots))
    store.append_shots(shots)

    clubs = sorted({s["club"] for s in shots})
    click.echo(f"Stored {len(shots)} shots from {session_date or 'unknown date'} "
               f"across {len(clubs)} club groups: {', '.join(clubs)}")
    click.echo(f"Database: {data_dir / 'trackman.db'}")


@main.command("list")
@click.pass_context
def list_reports(ctx):
    """Show stored reports, newest session first."""
    store = Store(ctx.obj["data_dir"] / "trackman.db")
    reports = store.list_reports()
    if reports.empty:
        click.echo("No reports stored yet. Run: trackman scrape <share-url>")
        return
    reports = reports.sort_values("session_date", ascending=False)
    click.echo(reports[["session_date", "report_id", "shot_count", "ball_type"]]
               .to_string(index=False))


@main.command()
@click.option("--scope", type=click.Choice(["all", "latest"]), default="all",
              help="All stored shots, or only the newest session.")
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 90d.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.option("--csv-only", is_flag=True, help="Write CSVs only, skip charts.")
@click.option("--out", "out_subdir", default=None,
              help="Subfolder name inside the output dir (default: today's date).")
@click.pass_context
def analyze(ctx, scope, since, club, csv_only, out_subdir):
    """Per-club distance and dispersion stats, charts, and CSVs."""
    store = Store(ctx.obj["data_dir"] / "trackman.db")
    if since and scope == "latest":
        raise click.ClickException("Use either --latest or --since, not both.")
    try:
        shots = store.load_shots(
            scope="since" if since else scope, since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    stats = club_stats(shots)
    scope_label = f"since {since}" if since else scope
    click.echo(f"\n{len(shots)} shots ({scope_label})\n")
    click.echo(stats.to_string(index=False))

    out_dir = _run_output_dir(ctx, out_subdir)
    shots.to_csv(out_dir / "shots.csv", index=False)
    stats.to_csv(out_dir / "club_stats.csv", index=False)
    click.echo(f"\nWrote {out_dir / 'shots.csv'} and club_stats.csv")
    if not csv_only:
        plot_distances(shots, out_dir / "distances.png")
        plot_dispersion(shots, out_dir / "dispersion.png")
        click.echo(f"Wrote {out_dir / 'distances.png'} and dispersion.png")


@main.command()
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 6m.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.option("--out", "out_subdir", default=None)
@click.pass_context
def trends(ctx, since, club, out_subdir):
    """How distance and dispersion are changing across sessions."""
    store = Store(ctx.obj["data_dir"] / "trackman.db")
    try:
        shots = store.load_shots(scope="since" if since else "all", since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    hist = club_history(shots)
    click.echo(f"\nClub history ({shots['session_date'].nunique()} sessions)\n")
    click.echo(hist.to_string(index=False))

    out_dir = _run_output_dir(ctx, out_subdir)
    hist.to_csv(out_dir / "club_history.csv", index=False)
    plot_carry_trend(shots, out_dir / "carry_trend.png")
    plot_dispersion_trend(shots, out_dir / "dispersion_trend.png")
    if shots["session_date"].nunique() < 2:
        click.echo("\nNote: trends need 2+ sessions; charts are placeholders for now.")
    click.echo(f"Wrote {out_dir / 'club_history.csv'}, carry_trend.png, "
               "dispersion_trend.png")


@main.command()
@click.pass_context
def rebuild(ctx):
    """Rebuild the database from archived raw report JSON (data/raw/*.json)."""
    data_dir: Path = ctx.obj["data_dir"]
    raw_dir = data_dir / "raw"
    if not raw_dir.exists():
        raise click.ClickException(f"No raw reports found in {raw_dir}")
    store = Store(data_dir / "trackman.db")
    count = store.rebuild_from_raw(raw_dir)
    click.echo(f"Rebuilt database from {raw_dir}: {count} shots.")


def _run_output_dir(ctx, out_subdir):
    base: Path = ctx.obj["output_dir"]
    name = out_subdir or datetime.now().strftime("%Y-%m-%d")
    out_dir = base / name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir
