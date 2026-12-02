# Overview Fairway Dispersion Map — Design

Date: 2026-12-02

## Goal

Replace the Overview page's plain dispersion scatter with a Trackman-style
view: shots landing on a **sample fairway 25 yd wide** with a dashed
**centerline**, selectable **per club**, plus an **All clubs coverage view**
that overlays every club's 68%/95% dispersion circles so distance-gapping
(coverage gaps between clubs) is visible at a glance.

## Research basis

TrackMan's dispersion report renders shots on a fairway corridor with a
centerline so misses visibly fall outside the mowing line; the corridor is a
fixed sample width, not scaled to the data. Reference:
`web-dynamic-reports.trackmangolf.com` dispersion view.

Existing app math reused: `dispersion.aim_zone()` already provides per club
`(aim_side_yd, avg_carry_yd)` center, `radius_68`/`radius_95` (wider-axis
circles, "never understates risk") and 95% ellipse semi-axes — same radii the
Dispersion page draws.

## Scope

- Overview (`/`) "Dispersion map" panel: **replace** `figures.dispersion_scatter`
  with the new fairway figure.
- Report page (`/report/{id}`) shares the same panel → same swap.
- Dispersion page, trends, scatter charts elsewhere: unchanged.

## Architecture

`figures.fairway_dispersion(shots) -> {"tabs": [...], "figures": {...}}`

- `tabs`: `["all", "<club>", ...]` — "all" first, then clubs sorted by avg
  carry descending (longest first).
- `figures`: one Plotly JSON dict per tab key.
- Templates render pill buttons over one `div`; click re-renders via existing
  `renderFig()`. No new endpoints; no client-side state beyond the current tab.

## Figure visuals (all tabs)

| element | spec |
|---|---|
| fairway | rect x −12.5…+12.5 yd (exactly 25 yd, `FAIRWAY_HALF = 12.5`), y 0→top, green fill |
| rough | darker rects outside ±12.5 to the plot edges |
| centerline | white dashed line x = 0, tee marker at origin |
| distance rings | horizontal lines + yard labels every 25 yd |
| axes | y starts at 0; no equal-aspect (a 25 yd × 100+ yd corridor is intentionally compressed horizontally, as Trackman does); subtitle states "sample fairway: 25 yd wide" |

## Single-club tab

That club's shots (per-club color, hover = carry/side like today) + black X at
the club's mean, on the fairway backdrop.

## All-clubs coverage tab

- All shots colored by club, legend on.
- Per club: **95% circle** (solid, club hue, light stroke + ~6% fill) and
  **68% circle** (darker stroke + denser fill, same hue), centered on
  `(aim_side_yd, avg_carry_yd)` from `aim_zone()`.
- Legend entries `<club> 95%` / `<club> 68%`, independently toggleable via
  Plotly `legendgroup`.
- **Gap bands**: sort clubs by avg carry; between consecutive clubs whose 95%
  circles don't overlap vertically, draw a shaded horizontal band labeled
  `148–156 yd · 8 yd gap (95%)`; when the 68%-basis read differs, note it in
  the label (`68% overlaps`).

## Edge cases

- Club with few shots (σ→0): circles degenerate to dots; still drawn.
- Single club in scope: tabs hidden, fairway view only.
- No shots: existing empty-page path (unchanged).

## Testing

- `fairway_dispersion` figure structure: tabs order, 25 yd fairway shape,
  rough/centerline/rings present.
- All-clubs: two circle paths per club from `aim_zone` radii; legend groups
  toggleable.
- Gap detection units: overlapping circles → no band; disjoint → band with
  correct bounds and label; 68%-basis annotation when it differs.
- Page smoke tests: `/` and `/report/{id}` render tabs markup + fairway JSON.
