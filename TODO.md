# TODO

Things to fix later. Add entries with `- [ ]`, check off when done.

Items are listed **in planned execution order** (structural dependencies first).
Execution order with reasoning at the bottom.

## Bugs

## Tech debt

- [ ] **1. Global club ordering: wedges (highest loft) → irons → hybrids → woods → driver**
  Every place clubs are listed should use one canonical bag order: highest-loft
  wedge first (60°, 56°, 50°, …), then irons (PW, 9, 8, …), then hybrids, then
  woods, driver last. Currently there is no shared ordering — three different
  conventions are in play:
  - Sorted by avg carry descending: `stats.py:28` (club_stats),
    `dispersion.py:133,170,215` (dispersion_stats, aim_zone, aim_window),
    `charts.py:121-123` (`_clubs_by_avg`), `figures.py:24-25,352-353`
    (distance chart + fairway tabs/palette). Distance order mostly matches loft
    order but breaks on mislabeled clubs, blocks/putters, or small samples.
  - Alphabetical: `web/pages.py:101,115` (shots-page club dropdown),
    `ingest.py:73` (ingest report `clubs` list), `dispersion.py:225` and
    `stats.py:57` (history frames sorted by club name), `parser.py:21` splits
    names like "Pitching Wedge" / "7 Iron" so alpha order ≠ bag order.
  - groupby default (alphabetical): chart series/legend in `charts.py:68,86`,
    `figures.py:36,428,447`, `dispersion.py:240`.

  Fix: add a single sort-key helper (e.g. `clubs.py::club_sort_key(club_name)`)
  parsing loft from the name — angle wedges (`60`, `56`, `GW`/`Gap`), `PW`,
  numbered irons, `H`/hybrids (e.g. "4 Hybrid"), numbered woods, driver — with
  a stable fallback bucket + name for unknowns (putters, blocks). Sort every
  club listing above through it, and reuse it for per-club colors
  (`figures.py:216-221` `_club_hue`) so palette follows bag order too.
  Consider using the existing `club_category` column (parser.py:91, TrackMan
  `DetectedClubCategory`) as a secondary key, but the name is more reliable
  than the detector for loft order.

  Touch points: new helper + `stats.py`, `dispersion.py`, `charts.py`,
  `figures.py`, `ingest.py`, `web/pages.py`, plus tests (`tests/test_stats.py`
  and any chart/web tests asserting order).

  Structural position: **foundation** — nearly every visual item below consumes
  `club_sort_key` (palette, tabs, lanes, small multiples); doing it later means
  redoing each redesigned view twice.

- [ ] **2. Consolidate "Middle 60%" vs "68%" on a single convention**
  Two similar-sounding percentages are used for different statistics, which reads
  like an inconsistency to users:
  - `stats.py:25` (`club_stats`) computes `middle_60` = trimmed mean of the middle
    60% of carries (drop top/bottom 20% each — TrackMan's "Middle 60" distance
    stat). Shown as "Middle 60%" in `overview.html.jinja`, `club.html.jinja`,
    `report.html.jinja`, README:132.
  - `dispersion.py` uses the Gaussian 68% convention (±1σ) for dispersion
    ellipses/circles (`semi_x_68`, `radius_68`, GLOSSARY "68% / 95% circle").

  Research conclusion: these are *not interchangeable* — industry practice uses a
  robust trimmed mean for **central distance** (outlier-resistant "what the club
  really flies") and σ/68% for **spread** (needs all shots; a σ estimated after
  removing tails understates dispersion). The fix is to keep both math concepts
  but make the naming/intent globally unambiguous:
  - Rename the distance stat and its label to make its role explicit
    (e.g. keep TrackMan's "Middle 60%" name everywhere, with the explanatory line
    from overview.html.jinja:34 in every view), OR rename to something like
    "Typical carry" — pick one convention globally.
  - Do NOT switch club stats to 68%-of-σ or dispersion to a middle-60 band
    (small samples make σ-based bands unstable, and trimmed σ underestimates spread).
  - Related inconsistency in the same area: dispersion's "robust" excludes the
    worst 10% (`dispersion.py:89`) while club_stats trims 20% per tail
    (`_trimmed_mean(s, 0.2)`); align the trim fraction or document why they differ.

  Touch points: `src/shotledger/stats.py`, `src/shotledger/dispersion.py`
  (module docstring + GLOSSARY), the three templates under
  `src/shotledger/web/templates/`, `README.md`, `tests/test_stats.py`.

  Structural position: **vocabulary before visuals** — item 4 annotates the
  distance chart with this stat's final name, and item 7's chat system prompt
  needs the settled data dictionary; cheap now, expensive to rename later.

- [ ] **3. Scope filter: add an end date (bounded from/to range), not just "since"**
  The date scope is a single open-ended start: one `<input type="date"
  name="since">` on every scoped page (`overview.html.jinja:10`,
  `trends.html.jinja:7`, `dispersion.html.jinja:10`, `shots.html.jinja:16`),
  through `_scope_params` (`pages.py:41`), `api.py:45-53` `load_shots`, down to
  `store.load_shots(scope="all|latest|since", since=...)` (`store.py:138`),
  `apply_filters` (`store.py:179`) and `_parse_since` (`store.py:163`, accepts
  `YYYY-MM-DD` or a `90d/6m/2y` window, all future-open).
  With sessions of 2–4 clubs each, users will commonly want a *bounded* window
  — "the range camp in March", "between two fittings" — to compare e.g. last
  month vs a specific past stretch; an end date is also a prerequisite for
  the period-comparison improvement views in item 5.

  Fix: add `until` (inclusive) alongside `since` across the stack:
  - `store.py`: `load_shots(scope, since, until, club)` + `apply_filters`
    (`session_date <= until`); `_parse_since`-style parsing reused for `until`.
  - Accept a window like `90d` as *ending* at today when used with `until`, or
    reject windows for `until` — decide and document.
  - `api.py:45-53` `load_shots`: read `until` query param; keep old `since`
    semantics unchanged for API back-compat.
  - `pages.py:_scope_params` + the four templates: second date input in the
    toolbar, echo value, include in CSV link (`shots.html.jinja:21`) and scope
    label ("since X → until Y").
  - CLI `--until` on `analyze`/`trends`/`dispersion` (`cli.py:77,112,...`) to
    match; same either-or checks as `--latest`.
  - Validation: reject `until < since` with a clear message; empty until =
    today's open-ended behavior.

  Touch points: `src/shotledger/store.py`, `api.py`, `web/pages.py`, the four
  toolbar templates, `cli.py`, plus `tests/` for `apply_filters`/`load_shots`.

  Structural position: **data-layer plumbing before analytics** — the Trends
  redesign's period comparisons and the chat assistant's date-scoped tools
  (item 7) both take `until`; changing the filter API after they ship means
  touching every consumer.

- [ ] **4. Redesign "Carry distance by club" so the spread and key values read at a glance**
  Current viz: `figures.distance_box()` (figures.py:22-43) — a horizontal
  Plotly box (quartiles/median, outlier dots beyond the whiskers) with raw
  shots overlaid as identical blue dots on the same y line. On the overview
  page (`overview.html.jinja:36`, `pages.py:68`) and report page
  (`report.html.jinja:21`). Problems for the actual goal — seeing the spread
  plus the "good average" and short/longest:
  - Quartile box + individual shots mix two encodings in one lane; with 10–20
    shots per club the box is mostly hidden behind dots and the quartiles
    overinterpret small samples.
  - The numbers the overview table already computes — `middle_60` (typical
    carry), shortest, longest (`stats.py:25`) — are not drawn at all; the box
    median/whiskers don't correspond to them, so chart and table don't reinforce
    each other.
  - Mean is invisible (box shows median); no visual anchor for "typical";
    everything is one color so clubs blur together; order is avg-descending
    (reuses `club_sort_key` from item 1).
  - Matplotlib CLI twin `charts.py:plot_distances` (and `plot_dispersion`)
    will drift further from the web view unless updated too.

  Fix direction (value-annotated range plot per club, Trackman distance-control
  style):
  - Per club lane: **thin line min→max (total spread), thick band for the middle
    60% interval (20th–80th percentile), bold tick/line for the "typical carry"
    stat (name from item 2)**, faint shot dots jittered on the lane.
  - Direct annotation of values at the band ends (shortest / middle-60 /
    longest) instead of hover-only; one accent color per club (reuse the
    dispersion palette) so lanes separate visually.
  - Either drop the quartile box or keep it togglable; with per-session samples
    of a few clubs, percentiles of the pooled scope are the more honest spread
    summary. Compute the p20/p80 interval server-side (extend `club_stats` or a
    small helper in `stats.py`) rather than relying on Plotly box internals.
  - Keep x-axis in yd, shared across clubs; sort via the global club order.

  Touch points: `figures.py:distance_box`, `stats.py` (percentile helpers),
  `overview.html.jinja` / `report.html.jinja` captions, `charts.py` CLI parity,
  any web/figure tests.

  Structural position: **depends on 1 + 2** (order + stat naming); self-contained
  otherwise, so it can land in any spare slot after those.

- [ ] **5. Dispersion map: global 68% / 95% circle toggles to cut noise**
  The dispersion map (`_fairway_panel.html.jinja`, rendered via
  `renderFairway()` in `base.html.jinja:60-77`, built by `fairway_dispersion()`
  in `figures.py:342-422`) overlays every club's 68% and 95% ellipse in the
  "all" tab — with a full bag that's 2N ellipses and hard to read. Current
  controls are insufficient:
  - The only toggle is Plotly's legend click, which is **per club** ("7 Iron
    95%"), not per percentage class, and there's no "hide all 95%" option.
  - The per-club (non-all) tabs are worse: the 68% circle in
    `dispersion_pattern()` (`figures.py:188-195`) is drawn as layout `shapes`,
    which Plotly legends cannot toggle — the fake legend entries
    (`figures.py:166-174`) are decorative.

  Fix: add a "Show: ☑ 68% ☑ 95%" checkbox control in `_fairway_panel.html.jinja`
  and implement it in `renderFairway()` in `base.html.jinja`:
  - In `fairway_dispersion()`, tag each `_ellipse_trace` so the client can find
    it — e.g. put `visibility` state in `legendgroup`/trace `name` (already
    "<club> 68%"/"<club> 95%") or a custom field, and set `legendgroup="68%"` /
    `"95%"` for class-wide grouping (keep club color identity via trace color).
  - On checkbox change, call `Plotly.restyle(divId, {visible: ...}, tracesMatching)`
    against the current tab's figure; state must persist across tab switches
    (re-apply after `show()` re-renders, since `renderFairway` rebuilds the plot
    per tab via `renderFig`).
  - Convert the `dispersion_pattern()` per-club σ ellipses + 95% circle from
    layout `shapes` to line traces (like `_ellipse_trace` already does — see its
    comment at figures.py:228-231) so they're toggleable there too, or scope
    this item to the fairway map only and note the shapes limitation.
  - Default both on; consider defaulting 95% off when >4 clubs are shown.
  - Also gate the gap-band shading (`_gap_bands`, figures.py:406-413) — it's
    95%-derived, so tie it to the 95% toggle or keep it always visible.

  Touch points: `src/shotledger/figures.py`, `src/shotledger/web/templates/`
  `base.html.jinja`, `_fairway_panel.html.jinja`; smoke-test both embedding
  pages (`overview.html.jinja:42`, `report.html.jinja:27`).

  Structural position: **isolated UI polish** — only shares `fairway_dispersion`
  with item 1 (tabs/palette), so it slots anywhere after item 1; lowest risk of
  conflict with the Trends work.

- [ ] **6. Trends redesign: improvement-focused, pooled chronological views**
  (MERGES the former "Refactor the Trends page" and "Replace per-session-per-club
  charts with pooled chronological views" items — one redesign, per that note.)

  The page is weak because a session typically contains only 2–4 clubs, so the
  per-session line charts get 2–4 sparse, statistically jumpy lines each.
  Current state (`pages.py:97-110` → `trends.html.jinja`, all via
  `figures.trend_lines()` figures.py:444):
  - "Average carry per session", "Directional bias", "Dispersion size (side σ)"
    — one line per club per session off `club_history` (`stats.py:44`); clubs
    missing from a session leave holes; no normalization; no trend line or
    confidence anything moved.
  - Same flaw on the Dispersion page: per-session `lr_fig`/`fb_fig`/`bias_fig`
    (also `trend_lines`, `pages.py:148-150`, dispersion.html.jinja:148-151),
    fed by `dispersion_history()` (dispersion.py:218).
  - Meanwhile the real improvement machinery lives on the **Dispersion** page:
    "Am I improving? (summary)" (dispersion.html.jinja:107, via
    `dispersion.improvement()` dispersion.py:260 — first-half vs second-half
    robust σ + ▼/→/▲ verdicts) and the rolling-spread chart
    (`figures.rolling_spread()` figures.py:425 on `dispersion.rolling()`
    dispersion.py:228).

  What already works: rolling_spread pools shots chronologically with a rolling
  window — coverage gaps never make holes, % of carry normalizes across clubs.
  Make Trends about improvement in that pooled style and move
  "Am I improving?" into it; dispersion keeps its static-analysis tables.

  Research/design needed before building:
  - Method for calling a trend real with small samples: rolling robust σ
    (existing `rolling()`), per-club Theil–Sen regression with significance, or
    first-vs-second half with bootstrap CI (upgrade of `improvement()`) —
    using bounded periods once item 3's `until` exists. Minimum session count
    before any honest verdict.
  - Normalization across clubs: % of carry (`spread_pct`) vs z-score vs
    club-relative.
  - Layout for sparse coverage: small multiples per club (ordered via item 1)
    vs one normalized pooled chart (+ split by club *family* —
    wedges/irons/woods); improvement table with sparklines.
  - Other pooled candidates to evaluate: rolling bias/center-movement;
    calendar heat strip per session (dots, no lines between missing clubs);
    shot-level |deviation| scatter with smoothed fit; oldest-N vs newest-N
    pooled distributions.
  - What to do with carry/bias trends: secondary metric in the same small
    multiples, or drop.
  - De-duplication: Trends panels and Dispersion's per-session σ charts and
    "Am I improving?" summary converge here; dispersion page sheds both.

  Touch points: `pages.py` trends/dispersion routes, `trends.html.jinja`,
  `dispersion.html.jinja`, `figures.py` (`trend_lines` retired/replaced,
  `rolling_spread` extended, new figure funcs), `dispersion.py`
  (`improvement`, `rolling`, `dispersion_history`), `charts.py` CLI parity,
  tests.

  Structural position: **biggest rebuild, depends on 1 (ordering/palette) and
  3 (`until` for period comparisons)**; do its design research early, but
  schedule the build after the plumbing items.

- [ ] **7. Data-aware chat assistant ("ask my shot data") backed by the local LLM**
  Goal: a chat panel in the web app where the user asks natural-language
  questions about their shots ("has my 7-iron tightened since August?",
  "which club gaps under 150yd?"), and the assistant queries the store and
  does the math to answer — not vibes from the model.

  Model config — mirror how ai-study-guide (Flashcard Studio) is wired in the
  corsair-ansible-setup repo (researched):
  - The app is a container that talks to the local model via a plain
    **OpenAI-compatible chat-completions endpoint**, configured only by env
    vars (roles/study_guide/templates/study-guide.container.j2:28-34):
    `LLM_BASE_URL` = `http://<host>.tail7452e.ts.net:8189/v1`
    (group_vars/all.yml:36,54 — `models_port: 8189`), `LLM_MODEL` =
    `qwen3.8-flash-next` (roles/study_guide/defaults/main.yml:37),
    `LLM_API_KEY` empty (local gufo server needs no key).
  - The endpoint is served by the `gufo` runtime container (digest-pinned
    `gufo-runtime` image, group_vars/all.yml:33), reachable over the tailnet
    via MagicDNS; note "only ONE LLM holds 8189 at a time" (all.yml:52-54) —
    shotledger shares the same port/model as study_guide, openclaw,
    family_chat, so no new serving infra is needed.
  - shotledger currently has ZERO LLM config/deps (checked pyproject.toml) —
    add a settings module reading `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`
    with the same names, so the corsair role for shotledger can inject them
    exactly like study_guide's container template does.
  - Shotledger is already deployed on the same host (README.md /
    corsair README:242 lists `shotledger` alongside `study-guide`), so the
    tailnet URL pattern applies as-is.

  Implementation sketch (FastAPI app in `web/`):
  - `POST /chat` (or `/ask`) with question + short history; render a chat
    panel template like the other pages; stream tokens if easy, batch is fine.
  - **Grounded answers via tool-calling**: expose shotledger's existing
    functions as tools the model can call — `club_stats`, `dispersion_stats`,
    `aim_zone`, `club_history`, `dispersion_history`, `load_shots` with
    scope/since/until/club filters (store.py already does all the math).
    Loop: model picks tool(s) → run pandas locally → feed results back → final
    answer, so every number traces to computed data.
  - System prompt with a compact data dictionary (columns from columns.py,
    club list, session date range) so the model uses real column/club names —
    frozen only after items 1–3 settle names, order, and filter params.
  - Guardrails: read-only tools only, cap result rows sent back to the model,
    show which tools ran under the answer, degrade gracefully with a clear
    error when 8189 is down or another LLM holds the port.
  - Decide client: hand-rolled `requests` against `/chat/completions` (matches
    study_guide's minimal-dependency style) vs `openai` SDK (new dep).
  - Note: the big Qwen on 8189 is a chat model; family_chat uses a separate
    small tool-calling "chat brain" (`Qwen3.5-4B`, all.yml:42-43) — if tool
    calling misbehaves on the big model, that pattern (dedicated small
    tool-brain) is the fallback.

  Touch points: new `chat.py` (+ settings), `api.py`/`web/pages.py` routes,
  new template + base.html nav, `pyproject.toml` deps, tests with a mocked
  LLM endpoint; later a corsair role env block mirroring study_guide's.

  Structural position: **last — a consumer of everything**: tools should be
  built on final stat names (item 2), bag-ordered clubs (item 1), and the
  since/until filter API (item 3); improvement questions also get better
  answers once the item 6 trend machinery exists.

- [ ] **8. Dispersion map: taller corridor + dynamic side window (it reads cramped)**
  The fairway dispersion map (`fairway_dispersion()` figures.py:342, framed by
  `_square_view()` figures.py:296 and `_fairway_layout()` figures.py:280) forces a
  **square yd/unit view** (`min_side = 2 * X_HALF = 60` yd, x range derived as
  `[x_lo, x_lo + (top - y_bottom)]` to keep y span == x span so the 68%/95%
  overlays read round). Two symptoms, one root cause:
  - **Cramped top-to-bottom**: with the square lock the map can never be taller
    than it is wide, so the 100→200 yd bag (and tee→driver beyond it) is squashed
    into a short panel — the vertical distance gapping is what the all-clubs
    coverage view is *for*, and it's the part that looks most cramped.
  - **~50 yd of dead rough on each side**: the same square inflates the side (x)
    window toward the full 60 yd minimum even though real shots only reach a
    handful of yards left/right — width the user never needs, at the cost of height.

  Fix (corridor, not square — the design doc `2026-12-02-overview-fairway-dispersion-design.md:50`
  actually specified "no equal-aspect … corridor intentionally compressed"; the
  implementation drifted to square to keep circles round):
  - **Dynamic side window**: replace the fixed `X_HALF`/`min_side` framing with a
    side range = furthest-left/right drawn shot (or 95% circle edge, whichever is
    wider) **plus ~5 yd padding** on each side, still keeping the centerline
    (x=0) inside the view. Drop `X_HALF`/`min_side` entirely.
  - **Longer map**: decouple y span from x span. Give the view a taller plot
    (height driven off the carry span, e.g. a px-per-yard scale with a floor and
    a cap so it grows with the bag's carry range) instead of `height: 520` fixed.
  - Trade-off to note: dropping equal-aspect means the 68%/95% overlays stop
    reading as perfect circles (they become ellipses matching real per-axis σ,
    which is arguably more honest). If circles-must-stay-round is desired,
    instead keep `scaleanchor` but cap the square at the side data (so it can't
    reach 60 yd) — pick one and document it.

  Touch points: `figures.py` (`X_HALF`, `_square_view`, `_fairway_layout`,
  `fairway_dispersion` both the per-club and all-club bound math); rewrite the
  three squareness assertions in `tests/test_fairway.py`
  (`test_all_view_covers_every_club_circle_and_stays_square`,
  `test_y_axis_zoomed_to_cluster_so_circles_stay_round`,
  `test_all_view_stays_square_for_extreme_carry_spread`) to assert a data-derived
  side window (extent + padding) and a taller-than-wide corridor instead.

  Structural position: **isolated UI polish, same surface as item 5** — both edit
  `fairway_dispersion`/`_fairway_layout`, so do them together or back-to-back to
  avoid churn; only shares the club-ordering/palette dependency with item 1.

## Nice to have

---

## Planned execution order

1. **Club ordering** — foundation: helper + palette/tabs/lanes used by almost
   every later item.
2. **Middle 60% vs 68% convention** — settles the vocabulary that item 4
   annotates and item 7's system prompt documents.
3. **Scope end-date (`until`)** — data-layer plumbing; item 6's period
   comparisons and item 7's tools take it as a parameter.
4. **Carry distance redesign** — first visual payoff; needs 1+2, self-contained
   (good filler for any spare slot after those).
5. **Dispersion map toggles** — isolated UI work; only needs 1; lowest risk of
   conflicting with the Trends rebuild.
8. **Dispersion map corridor (taller + dynamic side window)** — same
   `fairway_dispersion`/`_fairway_layout` surface as 5; do together or back-to-back.
6. **Trends redesign** (merged with pooled-chronicals item) — big rebuild;
   start its design research early, but build after 1 and 3.
7. **Chat assistant** — consumes final names, order, filters, and trend math;
   last.

Parallelization notes: 4 and 5 can run in parallel with each other; 8 shares the
`fairway_dispersion` code with 5 so pair them (not in parallel); 6's design
research can run in parallel with 3–5 while its build waits; 7 waits for
everything.
