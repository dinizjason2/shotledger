# ShotLedger

Personal golf shot database: scrape TrackMan **share-report** URLs (the
`web-dynamic-reports.trackmangolf.com/?r=...` links) into a growing local SQLite
database of your shots, with a web dashboard plus CLI for distance / dispersion
stats, charts, and CSVs — including trends across all your range sessions.

No login and no browser scraping: the report page is a React app that pulls full shot
JSON from `https://golf-player-activities.trackmangolf.com/api/reports/getreport`, and
this tool calls that API directly with the report id from your share link.

## Setup

```bash
uv sync
```

## Usage

### Web dashboard (everything from the browser)

```bash
uv run shotledger serve        # → http://127.0.0.1:8321
```

- **Overview** — club stats (longest/middle/shortest, left/right bias, dispersion),
  distance box plots, dispersion landing map; scope switch: all / latest / since
- **Trends** — carry and dispersion across sessions (fills in as you add reports)
- **Shots** — filterable, sortable shot table + CSV export
- **Scrape** — paste one or many TrackMan share URLs and hit Scrape; results appear
  per URL with a link into the fresh session. Re-pasting an old URL is safe (idempotent).

Local-only by design: binds 127.0.0.1 and has no auth — don't expose it on your network.

### CLI (unchanged, works alongside the web app)

```bash
# 1. Scrape a report (paste the share URL TrackMan gave you). Idempotent.
uv run shotledger scrape "https://web-dynamic-reports.trackmangolf.com/?r=XXXX&nd_ballType=Premium&nd_altitude=0&nd_temperature=25..."

# 2. See what's stored
uv run shotledger list

# 3. Analyze — stats table + charts + CSVs into output/<date>/
uv run shotledger analyze                 # all stored shots
uv run shotledger analyze --scope latest  # just your newest session
uv run shotledger analyze --since 90d     # window (or --since 2026-10-01)
uv run shotledger analyze --club "7 Iron"

# 4. Trends across sessions (fills in as you scrape more reports)
uv run shotledger trends

# 5. Rebuild the database from archived raw JSON if it ever gets corrupted
uv run shotledger rebuild
```

## What you get

Per club: shots, longest / avg / middle (median) / middle-60% / shortest carry, left/right
bias (`avg_side`, trimmed mean so a shank can't skew it), dispersion size (`side_stdev`),
and push/pull counts. Charts: `distances.png` (box + strip per club), `dispersion.png`
(landing scatter, − left / + right of target), `carry_trend.png` and
`dispersion_trend.png` (session-over-session). CSVs: `shots.csv` (every shot, every
metric), `club_stats.csv`, `club_history.csv`.

## Data layout

- `data/raw/<report-id>.json` — verbatim API responses (source of truth)
- `data/shotledger.db` — SQLite: `reports` + `shots` tables, append per scrape
- `output/<run>/` — charts and CSVs (gitignored)

All values are converted to **yards / mph** (TrackMan's API serves metric). Side
signs follow TrackMan: negative = left, positive = right (for a right-handed player).
The shot table captures ~38 columns — distances, speeds, spin (rate, axis, loft,
index), launch/direction/landing angles, curve, peak height, low point, impact,
smash, club category, handedness, and tee position. Everything else in the report
(ball + club 3D trajectory point arrays, video references, player, device, settings)
lives in the raw JSON archive; add any of it to the queryable table later by
extending `parser.SHOT_COLUMNS` and running `shotledger rebuild`.

## Tests

```bash
uv run pytest
```

The suite includes an end-to-end test that runs the real CLI against a local mock of
the reports API using a captured real report (`tests/fixtures/sample_report.json`).

## Notes

- Share links can expire; raw JSON is archived on scrape, so already-collected data is safe.
- Normalization params (`nd_ballType`, `nd_altitude`, `nd_temperature`) are read from
  the URL and sent to the API, and stored per report for apples-to-apples comparisons.
- Distances are auto-detected as metres or millimetres (TrackMan changed units between
  releases) via magnitude heuristics in `src/shotledger/units.py`.

## License

MIT — see [LICENSE](LICENSE).
