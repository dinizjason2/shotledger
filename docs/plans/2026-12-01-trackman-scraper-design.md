# TrackMan Golf Scraper & Analyzer — Design

Date: 2026-12-01

## Goal

Build a local tool that ingests TrackMan web share reports and accumulates them into a
growing database so we can (a) analyze the latest session — per-club distance
(longest/middle/shortest) and left/right dispersion — and (b) see how the game changes
over time.

## Key discovery

`web-dynamic-reports.trackmangolf.com` is a Create React App. Its JS bundle reveals the
data API:

```
POST https://golf-player-activities.trackmangolf.com/api/reports/getreport
{"ReportId": "<r param from share URL>", "Altitude": n, "Temperature": n, "BallType": "Premium"}
```

No authentication. Response: full per-shot measurements (carry, total, side values,
club/ball speed, spin, launch params, impact location, 3D trajectory), grouped into
StrokeGroups by club. Distances arrive in metres (newer TrackMan builds use
millimetres — handled by magnitude heuristic), speeds in m/s.

## Architecture

Python 3.11+, uv-managed, CLI (`shotledger`) built with click.

- `urlutil.py` — parse share URL → report id + normalization params
- `scraper.py` — POST to reports API (post function injectable for tests)
- `parser.py` — report JSON → flat shot rows in yards/mph; skips hidden/malformed shots
- `store.py` — SQLite (`reports`, `shots` tables); idempotent upsert by
  (report_id, shot_id); scopes: all / latest / since; rebuild-from-raw
- `stats.py` — club_stats (longest/avg/median/middle-60/shortest, trimmed avg_side,
  side_stdev, left/right counts) and club_history (club × session)
- `charts.py` — matplotlib PNGs: distances (box+strip), dispersion scatter,
  carry trend, dispersion trend
- `cli.py` — scrape / list / analyze / trends / rebuild

## Storage

- `data/raw/<report-id>.json` verbatim API payloads — append-only source of truth
- `data/shotledger.db` — derived; always rebuildable via `shotledger rebuild`
- `output/<run>/` — charts + CSVs (gitignored)

Growing-database model: each scrape appends; shot rows carry `report_id` and
`session_date`, so "latest", "since", and pooled all-time queries run over the same
table without duplicates.

## Error handling

- Bad URL / missing `r` param → clear ClickException before any network call
- HTTP failure or empty StrokeGroups → ReportFetchError with expiry hint
- Shots missing measurements are skipped, not fatal
- `--latest` + `--since` combination rejected explicitly

## Testing

pytest, 36 tests: unit (units, url parsing, parser against a real captured report,
stats incl. trimmed-mean robustness to shanks, store scopes/idempotency/rebuild) and
end-to-end (full CLI through a local HTTP mock serving the real fixture payload).
