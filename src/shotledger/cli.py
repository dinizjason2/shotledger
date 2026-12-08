"""CLI: scrape TrackMan share URLs into a growing local database and analyze."""

import os
from datetime import datetime
from pathlib import Path

import click

from .charts import plot_carry_trend, plot_distances, plot_dispersion, plot_dispersion_trend
from .stats import club_history, club_stats
from .store import Store


def _default_data_dir() -> Path:
    return Path(os.environ.get("SHOTLEDGER_DATA_DIR", Path.cwd() / "data"))


def _default_output_dir() -> Path:
    return Path.cwd() / "output"


@click.group()
@click.option("--data-dir", type=click.Path(path_type=Path), default=None,
              help="Where the database and raw reports live (default ./data).")
@click.option("--output-dir", type=click.Path(path_type=Path), default=None,
              help="Where charts and CSVs are written (default ./output).")
@click.pass_context
def main(ctx, data_dir, output_dir):
    """ShotLedger: scrape TrackMan share reports into a growing shot database and analyze it."""
    ctx.obj = {
        "data_dir": data_dir or _default_data_dir(),
        "output_dir": output_dir or _default_output_dir(),
    }


@main.command()
@click.argument("share_url")
@click.option("--api-url", default=None, hidden=True)
@click.option("--archive-dir", type=click.Path(path_type=Path), default=None,
              help="Also write the raw report JSON here, for long-term storage "
                   "outside the data dir (default $SHOTLEDGER_ARCHIVE_DIR).")
@click.pass_context
def scrape(ctx, share_url, api_url, archive_dir):
    """Fetch a TrackMan share report and append its shots to the database."""
    from .ingest import ingest, IngestError
    from .config import resolve_archive_dir
    archive = resolve_archive_dir(archive_dir)
    click.echo("Fetching report ...")
    try:
        result = ingest(share_url, data_dir=ctx.obj["data_dir"], api_url=api_url,
                        archive_dir=archive)
    except IngestError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"Stored {result.shot_count} shots from {result.session_date or 'unknown date'} "
               f"across {len(result.clubs)} club groups: {', '.join(result.clubs)}")
    click.echo(f"Report {result.report_id}")
    click.echo(f"Database: {ctx.obj['data_dir'] / 'shotledger.db'}")


@main.command("list")
@click.pass_context
def list_reports(ctx):
    """Show stored reports, newest session first."""
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    reports = store.list_reports()
    if reports.empty:
        click.echo("No reports stored yet. Run: shotledger scrape <share-url>")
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
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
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
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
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
    store = Store(data_dir / "shotledger.db")
    count = store.rebuild_from_raw(raw_dir)
    click.echo(f"Rebuilt database from {raw_dir}: {count} shots.")


@main.command()
@click.option("--host", default=None,
              help="Bind address. Default $SHOTLEDGER_HOST, else 127.0.0.1. "
                   "Keep it local: the app has no auth.")
@click.option("--port", default=None, type=int,
              help="Port. Default $SHOTLEDGER_PORT, else 8321.")
@click.option("--reload", is_flag=True, help="Auto-reload on code changes (dev).")
@click.pass_context
def serve(ctx, host, port, reload):
    """Run the local web dashboard (overview, trends, shots, scrape)."""
    import os
    import uvicorn
    host = host or os.environ.get("SHOTLEDGER_HOST") or "127.0.0.1"
    port = port or int(os.environ.get("SHOTLEDGER_PORT") or 8321)
    if reload:
        # uvicorn's reloader needs an import string, not an app instance
        uvicorn.run("shotledger.web_app:app", host=host, port=port, reload=True)
        return
    from .api import create_app
    click.echo(f"ShotLedger dashboard on http://{host}:{port} (data: {ctx.obj['data_dir']})")
    uvicorn.run(create_app(ctx.obj["data_dir"]), host=host, port=port, log_level="warning")


@main.command()
@click.option("--scope", type=click.Choice(["all", "latest"]), default="all")
@click.option("--since", default=None, help="Restrict to shots since YYYY-MM-DD or e.g. 90d.")
@click.option("--club", default=None, help="Only this club (e.g. '7 Iron').")
@click.pass_context
def dispersion(ctx, scope, since, club):
    """Left/right, front/back and center-of-pattern dispersion + improvement."""
    from .dispersion import (GLOSSARY, aim_window, aim_zone, dispersion_history,
                             dispersion_stats, improvement)
    store = Store(ctx.obj["data_dir"] / "shotledger.db")
    try:
        shots = store.load_shots(scope="since" if since else scope, since=since, club=club)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if shots.empty:
        raise click.ClickException("No shots match that filter. Scrape a report first.")

    stats = dispersion_stats(shots)
    click.echo(f"\nDispersion ({len(shots)} shots)\n")
    click.echo(stats.to_string(index=False))

    win = aim_window(shots)
    cols = ["club", "shots", "side_left_yd", "side_right_yd", "width_yd",
            "carry_short_yd", "carry_long_yd", "depth_yd",
            "aim_side_yd", "aim_carry_yd"]
    click.echo("\nAim window (the yard box your club actually covers; aim at its centre)\n")
    click.echo(win[cols].to_string(index=False))
    click.echo("\nRobust box, worst shots excluded (width × depth, aim side):\n")
    click.echo(win[["club", "shots_used_robust", "robust_width_yd",
                    "robust_depth_yd", "robust_aim_side_yd"]].to_string(index=False))

    aim = aim_zone(shots)
    click.echo("\nAim zone (lay the 95% circle over the green; aim at your pattern center)\n")
    click.echo(aim[["club", "aim_side_yd", "radius_68", "radius_95",
                    "worst_case_from_aim_yd", "worst_case_from_target_yd"]].to_string(index=False))

    hist = dispersion_history(shots)
    summary = improvement(hist)
    if shots["session_date"].nunique() >= 2:
        click.echo("\nImprovement (first half vs second half of sessions)\n")
        click.echo(summary.to_string(index=False))
    else:
        click.echo("\nImprovement needs 2+ stored sessions — scrape another range report.")

    out_dir = _run_output_dir(ctx, None)
    stats.to_csv(out_dir / "dispersion_stats.csv", index=False)
    win.to_csv(out_dir / "aim_window.csv", index=False)
    aim.to_csv(out_dir / "aim_zone.csv", index=False)
    hist.to_csv(out_dir / "dispersion_history.csv", index=False)
    click.echo(f"\nWrote {out_dir / 'dispersion_stats.csv'}, aim_window.csv, aim_zone.csv "
               f"and dispersion_history.csv")

    click.echo("\nTerms:")
    for term, definition in GLOSSARY:
        click.echo(f"  {term}: {definition}")


@main.command("seed-demo")
@click.pass_context
def seed_demo_cmd(ctx):
    """Load sample Denver simulator sessions and rounds (driver included, sadly)."""
    from .demo_data import seed_demo
    result = seed_demo(ctx.obj["data_dir"])
    click.echo(f"Loaded {result.sessions} simulator sessions ({result.shots} shots, "
               f"{result.first_date} to {result.last_date}) and {result.rounds} sim rounds "
               f"into {ctx.obj['data_dir']}")
    if result.other_reports:
        click.echo(f"Note: {result.other_reports} other report(s) are in this data dir too, "
                   "so Agent Caddy will count them. Use a fresh --data-dir for a clean demo.")
    click.echo('Now try: shotledger caddy')


@main.command("log-round")
@click.option("--course", required=True, help='Course name, e.g. "Pebble Beach (sim)".')
@click.option("--score", required=True, type=int, help="Total strokes.")
@click.option("--par", default=72, show_default=True, type=int)
@click.option("--fairways", default=None, help="Fairways hit, e.g. 6/14.")
@click.option("--date", "played_on", default=None, help="YYYY-MM-DD (default today).")
@click.option("--notes", default=None)
@click.pass_context
def log_round(ctx, course, score, par, fairways, played_on, notes):
    """Log a simulator round: date, course, score and fairways."""
    from datetime import date
    from .sessions import SessionLog
    hit = total = None
    if fairways:
        try:
            hit, total = (int(x) for x in fairways.split("/"))
        except ValueError:
            raise click.ClickException("--fairways must look like 6/14")
    played_on = played_on or date.today().isoformat()
    try:
        SessionLog(ctx.obj["data_dir"]).log_round(
            played_on, course, score, par=par, fairways_hit=hit,
            fairways_total=total, notes=notes)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"Logged {course} on {played_on}: {score} ({score - par:+d})")


@main.command()
@click.pass_context
def rounds(ctx):
    """Show logged simulator rounds."""
    from .sessions import SessionLog
    df = SessionLog(ctx.obj["data_dir"]).rounds()
    if df.empty:
        click.echo("No rounds logged yet. Run: shotledger log-round --course ... --score ...")
        return
    click.echo(df[["played_on", "course", "score", "par", "to_par", "fairways_hit",
                   "fairways_total"]].to_string(index=False))


@main.command()
@click.argument("question", nargs=-1)
@click.option("--call-me", default=None,
              help="One nickname for Agent Caddy to use, or 'mix' to rotate (remembered).")
@click.option("--questions", "show_questions", is_flag=True, help="List sample questions.")
@click.pass_context
def caddy(ctx, question, call_me, show_questions):
    """Chat with Agent Caddy, your personal golf caddy.

    With a QUESTION, he answers once. Without one, you get a conversation.
    """
    from .caddy import EXIT_WORDS, NICKNAMES, SAMPLE_QUESTIONS, AgentCaddy, save_profile
    data_dir = ctx.obj["data_dir"]
    if show_questions:
        for i, q in enumerate(SAMPLE_QUESTIONS, 1):
            click.echo(f"{i}. {q}")
        return
    agent = AgentCaddy.from_data_dir(data_dir)
    if call_me:
        agent.profile.nicknames = (list(NICKNAMES) if call_me.strip().lower() == "mix"
                                   else [call_me.strip()])
        save_profile(data_dir, agent.profile)
    if question:
        click.echo(agent.ask(" ".join(question)))
        agent.remember()
        return

    click.echo(f"\nAgent Caddy: {agent.greeting()}")
    agent.remember()
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            click.echo(f"\n\nAgent Caddy: {agent.farewell()}")
            break
        if not text:
            continue
        if text.lower().strip(" .!?") in EXIT_WORDS:
            click.echo(f"\nAgent Caddy: {agent.farewell()}")
            break
        click.echo(f"\nAgent Caddy: {agent.ask(text)}")


def _run_output_dir(ctx, out_subdir):
    base: Path = ctx.obj["output_dir"]
    name = out_subdir or datetime.now().strftime("%Y-%m-%d")
    out_dir = base / name
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir
