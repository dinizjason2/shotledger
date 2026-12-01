# TrackMan Web Dashboard — Design

Date: 2026-12-01
Companion to: 2026-12-01-shotledger-scraper-design.md

## Goal

A local web app over the existing shot database: browse stats, charts, trends, and the
shot table in a browser, and scrape new share reports from the browser too — no terminal
required for daily use. Single user, private, no auth; the CLI keeps working unchanged.

## Architecture

FastAPI server-rendered pages (Jinja2) + JSON API; charts as plotly figures built
server-side and rendered by plotly.js (CDN). All existing modules (store, stats,
parser, scraper) are reused untouched; aggregation logic is NOT duplicated — web
numbers come from the same functions the CLI prints.

```
src/shotledger/
  ingest.py     ingest(url, ...) -> IngestResult: parse URL -> fetch -> archive raw ->
                parse shots -> one-transaction store (upsert report + shots)
                (extracted from cli.scrape; CLI becomes a thin caller)
  api.py        FastAPI app factory create_app(store, data_dir, ingest_fn) — injectable
  figures.py    plotly figure builders (distance box+strip, dispersion scatter/small
                multiples, trend lines); matplotlib CLI charts unchanged
  web/pages.py  Jinja2 page routes; templates/
  cli.py        + `serve` command (uvicorn, default 127.0.0.1:8321)
```

## Routes

```
GET  /                    Overview: headline numbers, club stats table, distance box+strip,
                          dispersion scatter (club traces toggleable); scope: all|latest|since
GET  /club/<name>         Session history table, per-session landing scatters, avg launch
                          parameters per session
GET  /trends              Carry-over-time + dispersion-over-time with club toggles, since
GET  /shots               Shot table; filters: club, session date, since; sortable; CSV export
GET  /scrape              Paste one or many share URLs -> scrape form
POST /api/reports         Scrape a share URL; 201 {report_id, shot_count, clubs} or 400 {error}
GET  /api/shots|stats|history|reports   JSON reads mirroring CLI scopes
GET  /healthz
```

Query params behave exactly like CLI flags (`scope`, `since`, `club`) and share
`Store.load_shots` / `club_stats` / `club_history`.

## Scraping UX & safety

- Scrape page: textarea (one URL per line), per-URL results with shot counts or the
  error message, link into the fresh session. Idempotent on re-paste.
- The POST mutating endpoint: server binds 127.0.0.1 by default; Origin header must
  match the Host header (CSRF guard). No auth — documented as local-only.
- Atomicity: raw JSON archived and DB rows written only after a successful fetch+parse;
  a failed scrape changes nothing.

## Error handling

- Malformed share URL -> 400 before any network call (same parse_share_url errors).
- Expired/unfetchable report -> 400 with ReportFetchError message surfaced.
- Unknown club route -> friendly 404 page. Empty DB -> guidance page with the scrape link.
- API param errors -> 400 JSON with clear message.

## Testing

- `ingest.py` refactor keeps all existing tests green (CLI E2E now covers the service).
- API tests (fastapi TestClient + temp DB + local mock reports server on the existing
  fixture): scrape happy path, expired-link 400, bad-URL 400, idempotent re-scrape,
  origin-guard 403, each JSON endpoint's shape/scopes.
- Page tests: every route 200 with expected content; /club/<unknown> 404.
