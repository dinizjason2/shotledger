# Dispersion Views — Design

Date: 2026-12-02

## Goal

Know per club: left/right dispersion, front/back dispersion (carry-based), and the
middle (center of pattern) — and see whether those are improving over time.

## Research basis

TrackMan/Flightscope convention: report stdev per axis separately; avg ± 1σ covers
~68% of shots, ± 2σ ~95%. The "middle" is the center of the pattern — used for aim
strategy. Averaging raw signed values cancels offsetting misses, so robust
statistics (trimmed) are shown alongside raw. Cross-club/cross-time comparison
normalizes σ by average carry (σ as % of carry) and uses rolling windows.

## Metrics (per club, per scope)

| metric | definition |
|---|---|
| middle_side_yd | trimmed mean (trim 10%, drop ≥1) of carry_side_yd — center of pattern |
| lr_sigma_yd | full stdev of carry_side_yd |
| lr_sigma_robust | stdev excluding worst |round(10%)| shots by |side − middle| (keep ≥ 8) |
| fb_sigma_yd | stdev of carry_yd (front/back) |
| fb_sigma_robust | same exclusion rule by |carry − median carry| |
| avg_carry_yd | mean carry |
| lr_pct / fb_pct | σ / avg_carry × 100 (normalized, cross-club comparable) |
| typical L/R window | middle ± lr_sigma (1σ band) |

Both raw and robust columns displayed everywhere side by side.

## Components

- `dispersion.py` — `dispersion_stats(shots)` table; `dispersion_history(shots)`
  per-club per-session rows incl. robust sigma + normalized pct; `rolling(shots, w=20)`
  per-shot distance-from-center with rolling mean and pct-of-carry; `GLOSSARY`:
  list of (term, plain-English definition) rendered on the web page and printed by
  the CLI so stats like σ / robust / % of carry are always explained near use.
- API: `GET /api/dispersion`, `GET /api/dispersion/history`
- Web: new **Dispersion** page (`/dispersion`): scope switch; per-club card =
  interactive scatter (target line, middle line, shaded ±1σ box, dashed ±2σ box,
  center X) + raw-vs-robust stats table; trend section: per-club σ(L/R), σ(F/B),
  |bias| over sessions; rolling normalized chart (all clubs, σ% of carry, rolling
  window) as the single "am I improving" view; first-half vs second-half summary
  with ▲/▼ verdicts.
- CLI: `shotledger dispersion [--scope/--since/--club]` prints the stats table
  (+ writes dispersion_stats.csv).

## Testing

Unit: middle/bias on known sets, exclusion rule (excludes exactly the worst misses,
keeps ≥8), normalized pct, rolling window behavior, history per-session values.
API + page tests: endpoints shape; page renders clubs, target-line chart JSON,
improvement arrows. Live: headless Chrome screenshot + real data.
