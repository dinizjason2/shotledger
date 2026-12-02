"""Plotly figure builders for the web dashboard (plain JSON-able dicts)."""


def _scatter(x, y, **style):
    point = {
        "type": "scatter", "mode": "markers", "x": list(map(_num, x)),
        "y": list(map(_num, y)),
        "marker": {"size": 9, "opacity": 0.75,
                   "color": style.pop("color", "#1f6fb2")},
    }
    point.update(style)
    return point


def _num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def distance_box(shots) -> dict:
    """Horizontal box plot of carry per club with the raw shots overlaid."""
    clubs = list(shots.groupby("club")["carry_yd"].mean()
                 .sort_values(ascending=False).index)
    traces = [{
        "type": "box", "name": club, "x": list(map(_num, shots.loc[shots["club"] == club, "carry_yd"])),
        "y0": club, "legendgroup": club, "marker": {"color": "#7fb2d9"},
        "fillcolor": "#cfe3f7", "boxpoints": False, "hovertemplate": "%{x:.1f} yd<extra>" + club,
    } for club in clubs]
    traces += [{
        "type": "scatter", "mode": "markers", "x": list(map(_num, g["carry_yd"])),
        "y": [club] * len(g), "name": club, "legendgroup": club, "showlegend": False,
        "marker": {"size": 7, "color": "#1f6fb2", "opacity": 0.8},
        "hovertemplate": "%{x:.1f} yd<extra>",
    } for club, g in shots.groupby("club")]
    return {
        "data": traces,
        "layout": {"height": 60 * len(clubs) + 140, "margin": {"l": 120, "r": 20, "t": 40, "b": 40},
                   "xaxis": {"title": "Carry (yd)"}, "boxmode": "overlay",
                   "legend": {"orientation": "h", "y": 1.1}, "paper_bgcolor": "#fff"},
        "config": {"displaylogo": False},
    }


def dispersion_scatter(shots) -> dict:
    """Landing scatter, one toggleable trace per club; x = side, y = carry."""
    traces = []
    for club, g in shots.groupby("club"):
        mean_x = float(g["carry_side_yd"].mean())
        mean_y = float(g["carry_yd"].mean())
        traces.append({
            "type": "scatter", "mode": "markers", "name": club, "legendgroup": club,
            "x": list(map(_num, g["carry_side_yd"])), "y": list(map(_num, g["carry_yd"])),
            "marker": {"size": 10, "opacity": 0.75},
            "customdata": [[s["club"], _num(s["carry_yd"]), _num(s["carry_side_yd"])]
                           for _, s in g.iterrows()],
            "hovertemplate": "%{customdata[1]} yd, %{customdata[2]} side<extra>%{fullData.name}</extra>",
        })
        traces.append({
            "type": "scatter", "mode": "markers", "name": f"{club} avg", "legendgroup": club,
            "showlegend": False, "x": [round(mean_x, 2)], "y": [round(mean_y, 2)],
            "marker": {"size": 16, "symbol": "x", "color": "#000"},
        })
    layout = {"height": 480, "margin": {"l": 60, "r": 20, "t": 40, "b": 45},
              "xaxis": {"title": "Side (yd)  − left / + right"},
              "yaxis": {"title": "Carry (yd)"},
              "shapes": [{"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1,
                          "yref": "paper", "line": {"color": "#888", "dash": "dash"}}],
              "legend": {"orientation": "h", "y": 1.12}, "paper_bgcolor": "#fff"}
    return {"data": traces, "layout": layout, "config": {"displaylogo": False}}


def club_session_scatters(shots) -> dict:
    """One annotation panel per session: landing spots of a single club.

    Uses facets via yoffset-free simple approach: sessions become separate
    traces and the caller renders one div per session; here we return a dict
    keyed by session date.
    """
    figures = {}
    for date, g in shots.groupby("session_date"):
        traces = [{
            "type": "scatter", "mode": "markers", "name": "shots",
            "x": list(map(_num, g["carry_side_yd"])), "y": list(map(_num, g["carry_yd"])),
            "marker": {"size": 10, "opacity": 0.75, "color": "#c0392b"},
            "hovertemplate": "%{y} yd, %{x} side<extra></extra>",
        }, {
            "type": "scatter", "mode": "markers", "name": "avg", "showlegend": False,
            "x": [round(float(g["carry_side_yd"].mean()), 2)],
            "y": [round(float(g["carry_yd"].mean()), 2)],
            "marker": {"size": 16, "symbol": "x", "color": "#000"},
        }]
        layout = {"height": 300, "margin": {"l": 55, "r": 15, "t": 30, "b": 40},
                  "title": {"text": f"Session {date}", "font": {"size": 14}},
                  "xaxis": {"title": "Side (yd)"}, "yaxis": {"title": "Carry (yd)"},
                  "shapes": [{"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1,
                              "yref": "paper", "line": {"color": "#888", "dash": "dash"}}],
                  "showlegend": False, "paper_bgcolor": "#fff"}
        figures[str(date)] = {"data": traces, "layout": layout,
                              "config": {"displaylogo": False, "staticPlot": False}}
    return figures


def dispersion_pattern(shots, club_name="") -> dict:
    """Scatter with target line, aim point, your aim window, and the sigma shapes.

    x = side (yd, − left / + right), y = carry. Two ways of reading the same
    pattern are drawn together so they can be compared directly: the
    **aim window** (solid green box = the rectangle your real shots cover) and
    the **sigma ellipses** (1σ solid, 2σ dashed) plus the headline 95% circle —
    the "lay this over the green" tool.
    """
    import math

    from .dispersion import _club_stats, aim_window, aim_zone
    s = _club_stats(shots)
    zone = aim_zone(shots)
    box = aim_window(shots)
    sides = [float(v) for v in shots["carry_side_yd"]]
    carries = [float(v) for v in shots["carry_yd"]]

    # One centre for every overlay. Previously the ellipses used the raw mean and
    # the circle used the robust mean, so the shapes disagreed about where to aim.
    # The table and the x marker report the robust centre, so the plot does too.
    mid_s, avg_c = s["middle_side_robust"], s["avg_carry_yd"]
    row = zone.iloc[0]
    win = box.iloc[0]
    data = [{
        "type": "scatter", "mode": "markers", "name": "shots", "showlegend": False,
        "x": sides, "y": carries,
        "marker": {"size": 11, "opacity": 0.6, "color": "#c0392b"},
        "hovertemplate": "%{y:.0f} yd carry, %{x:.1f} side<extra></extra>",
    }, {
        "type": "scatter", "mode": "markers", "name": "middle", "showlegend": False,
        "x": [mid_s], "y": [avg_c],
        "marker": {"size": 20, "symbol": "x", "color": "#000"},
        "hovertemplate": "center of pattern (aim here)<extra></extra>",
    }]

    def ellipse(semi_x, semi_y, color, width, dash=None, opacity=1.0):
        # Full 0..2π sweep: stopping at π drew only the top half of the loop.
        t = [i * 2 * math.pi / 72 for i in range(73)]
        return {"type": "path",
                "path": " ".join((("M" if i == 0 else "L")
                                  + f"{mid_s + semi_x * math.cos(a)},{avg_c + semi_y * math.sin(a)}")
                                 for i, a in enumerate(t)),
                "line": {"color": color, "width": width, **({"dash": dash} if dash else {})},
                "opacity": opacity}

    circle_95 = {"type": "circle",
                 "x0": mid_s - row["radius_95"], "x1": mid_s + row["radius_95"],
                 "y0": avg_c - row["radius_95"], "y1": avg_c + row["radius_95"],
                 "xref": "x", "yref": "y",
                 "line": {"color": "#8e44ad", "width": 2},
                 "fillcolor": "rgba(142,68,173,0.06)"}

    window_box = {"type": "rect",
                  "x0": win["side_left_yd"], "x1": win["side_right_yd"],
                  "y0": win["carry_short_yd"], "y1": win["carry_long_yd"],
                  "xref": "x", "yref": "y",
                  "line": {"color": "#16a085", "width": 2.5},
                  "fillcolor": "rgba(22,160,133,0.10)"}

    # legend entries for the overlay shapes (shapes themselves have no legend)
    legend = {"type": "scatter", "mode": "markers", "x": [None], "y": [None],
              "showlegend": True, "hoverinfo": "skip"}
    for name, color, sym in (("aim window (what you hit)", "#16a085", "square-open"),
                             ("68% zone", "#2980b9", "line-ns-open"),
                             ("95% zone", "#e67e22", "line-ns-open"),
                             ("95% circle", "#8e44ad", "circle-open"),
                             ("target line", "#333", "line-ns")):
        data.append({**legend, "name": name,
                     "marker": {"size": 12, "color": color, "symbol": sym}})

    layout = {
        "height": 420, "margin": {"l": 55, "r": 15, "t": 45, "b": 70},
        "title": {"text": (f"{club_name}: window {win['width_yd']} × {win['depth_yd']} yd"
                           f"  ·  95% circle r={row['radius_95']} yd"),
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        # equal yards-per-pixel on both axes so the circle really looks round
        "xaxis": {"title": "Side (yd)  − left / + right", "scaleanchor": "y",
                  "scaleratio": 1},
        "yaxis": {"title": "Carry (yd)"},
        "showlegend": True, "legend": {"orientation": "h", "yanchor": "top",
                                       "y": -0.22, "font": {"size": 11}},
        "paper_bgcolor": "#fff",
        "shapes": [
            window_box,
            {"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1, "yref": "paper",
             "line": {"color": "#333", "width": 1.5, "dash": "dot"}},
            ellipse(row["semi_x_95"], row["semi_y_95"], "#e67e22", 1.5, "dash"),
            ellipse(row["semi_x_68"], row["semi_y_68"], "#2980b9", 1.5),
            circle_95,
        ],
    }
    return {"data": data, "layout": layout, "config": {"displaylogo": False}}


FAIRWAY_HALF = 12.5  # sample fairway is 25 yd wide
X_HALF = 30  # x window is a 60 yd square: the fairway plus rough on each side
_FAIRWAY_FILL = "rgba(76, 154, 87, 0.35)"
_ROUGH_FILL = "rgba(44, 92, 54, 0.18)"
_GAP_FILL = "rgba(230, 126, 34, 0.15)"
_RING_COLOR = "rgba(255, 255, 255, 0.55)"


def _club_palette(n):
    """Visually distinct hex colors, starting at the app's accent blue."""
    import colorsys

    return ["#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(
        (0.567 + 0.83 * i / max(1, n - 1)) % 1.0, 0.47, 0.62)) for i in range(n)]


def _club_hue(club, clubs):
    """(light, dark) hex pair per club: light = 95% circle, dark = 68% circle."""
    import colorsys

    i = clubs.index(club)
    h = (0.567 + 0.83 * i / max(1, len(clubs) - 1)) % 1.0
    light = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, 0.60, 0.62))
    dark = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, 0.38, 0.62))
    return light, dark


def _ellipse_trace(cx, cy, semi_x, semi_y, *, name, color, width, dash=None, fill=""):
    """Per-axis σ ellipse as a closed line trace so legend clicks can toggle
    it. A circle at max(semi_x, semi_y) would be far wider than the pattern
    when front/back σ dominates. Geometry must live in x/y: a scatter trace
    with empty x/y renders as nothing (verified in the browser)."""
    import math

    t = [i * 2 * math.pi / 72 for i in range(73)]
    return {"type": "scatter", "mode": "lines", "name": name,
            "legendgroup": name, "showlegend": True, "hoverinfo": "skip",
            "x": [round(cx + semi_x * math.cos(a), 2) for a in t],
            "y": [round(cy + semi_y * math.sin(a), 2) for a in t],
            "fill": fill, "fillcolor": f"{color}14",
            "line": {"color": color, "width": width, **({"dash": dash} if dash else {})}}


def _fairway_layout_shapes(y_bottom, y_top):
    import math

    shapes = [
        {"type": "rect", "x0": -FAIRWAY_HALF, "x1": FAIRWAY_HALF,
         "y0": y_bottom, "y1": y_top,
         "line": {"width": 0}, "fillcolor": _FAIRWAY_FILL, "layer": "below"},
        {"type": "rect", "x0": -1, "x1": 0, "y0": 0, "y1": 1,
         "xref": "paper", "yref": "paper",
         "line": {"width": 0}, "fillcolor": _ROUGH_FILL, "layer": "below"},
        {"type": "rect", "x0": 0, "x1": 1, "y0": 0, "y1": 1,
         "xref": "paper", "yref": "paper",
         "line": {"width": 0}, "fillcolor": _ROUGH_FILL, "layer": "below"},
        {"type": "line", "x0": 0, "x1": 0, "y0": y_bottom, "y1": y_top,
         "line": {"color": "#ffffff", "width": 2, "dash": "dash"}},
    ]
    first = math.ceil(y_bottom / 25.0) * 25
    for y in range(first, int(math.ceil(y_top / 25.0)) * 25 + 1, 25):
        if y < y_bottom:
            continue
        shapes.append({"type": "line", "x0": -1, "x1": 1, "xref": "paper",
                       "y0": y, "y1": y,
                       "line": {"color": _RING_COLOR, "width": 1}})
    return shapes


def _ring_labels(y_bottom, y_top):
    import math

    first = math.ceil(y_bottom / 25.0) * 25
    return [{"xref": "paper", "yref": "y", "x": 1, "xanchor": "right",
             "y": y, "text": f"{y} yd", "showarrow": False,
             "font": {"size": 10, "color": "#5d7285"}}
            for y in range(first, int(math.ceil(y_top / 25.0)) * 25 + 1, 25)
            if y >= y_bottom]


def _fairway_layout(club_name, shots_n, x_lo, y_bottom, top):
    return {
        "height": 520, "margin": {"l": 55, "r": 20, "t": 50, "b": 50},
        "title": {"text": f"{club_name} — {shots_n} shots on a sample fairway, 25 yd wide",
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        "xaxis": {"title": "Side (yd)  − left / + right",
                  "range": [x_lo, x_lo + (top - y_bottom)], "zeroline": False},
        "yaxis": {"title": "Carry (yd)", "range": [y_bottom, top], "zeroline": False},
        "shapes": _fairway_layout_shapes(y_bottom, top),
        "paper_bgcolor": "#fff",
        "plot_bgcolor": "#eef3ee",
        "showlegend": False,
        "annotations": _ring_labels(y_bottom, top),
    }


def _square_view(x_lo, x_hi, y_lo, y_hi, min_side=2 * X_HALF):
    """Tightest square yd/unit view containing the box (with 10% margin and at
    least `min_side` across), the fairway kept centered; y never dips below 0."""
    half = max(1.1 * max((x_hi - x_lo) / 2, (y_hi - y_lo) / 2), min_side / 2)
    bottom = max(0.0, (y_lo + y_hi) / 2 - half)
    x_mid = max((x_lo + x_hi) / 2, 0)  # keep the centerline inside the view
    return x_mid - half, bottom, bottom + 2 * half


def _club_scatter(g, color):
    mean_x = round(float(g["carry_side_yd"].mean()), 2)
    mean_y = round(float(g["carry_yd"].mean()), 2)
    return [{
        "type": "scatter", "mode": "markers", "name": "shots", "showlegend": False,
        "x": list(map(_num, g["carry_side_yd"])), "y": list(map(_num, g["carry_yd"])),
        "marker": {"size": 10, "opacity": 0.75, "color": color},
        "customdata": [[_num(s["carry_yd"]), _num(s["carry_side_yd"])]
                       for _, s in g.iterrows()],
        "hovertemplate": "%{customdata[0]} yd, %{customdata[1]} side<extra></extra>",
    }, {
        "type": "scatter", "mode": "markers", "name": "avg", "showlegend": False,
        "x": [mean_x], "y": [mean_y],
        "marker": {"size": 16, "symbol": "x", "color": "#000"},
        "hovertemplate": "center of pattern<extra></extra>",
    }]


def _gap_bands(zone):
    """(band, label) for each consecutive club pair whose 95% circles don't
    overlap; the label notes when the 68% circles do overlap."""
    bands = []
    z = zone.sort_values("avg_carry_yd", ascending=False)
    for a, b in zip(z.to_dict("records"), z.to_dict("records")[1:]):
        long_lo = a["avg_carry_yd"] - a["semi_y_95"]
        short_hi = b["avg_carry_yd"] + b["semi_y_95"]
        if long_lo <= short_hi:
            continue
        band = round(long_lo - short_hi, 1)
        label = f"{short_hi:.0f}–{long_lo:.0f} yd · {band:g} yd gap (95%)"
        lo68, hi68 = b["avg_carry_yd"] + b["semi_y_68"], a["avg_carry_yd"] - a["semi_y_68"]
        if lo68 >= hi68:
            label += ", 68% overlaps"
        bands.append((short_hi, long_lo, label))
    return bands


def fairway_dispersion(shots) -> dict:
    """Trackman-style dispersion on a 25 yd sample fairway, one view per club
    plus an 'all' coverage view overlaying every club's 68%/95% circles.

    Views are square yd/unit so circles read round: each view is the tightest
    square containing everything drawn (shots; in the all view also the
    circles), with the minimum side span of 2·X_HALF yards.
    """
    from .dispersion import aim_zone

    clubs = list(shots.groupby("club")["carry_yd"].mean()
                 .sort_values(ascending=False).index)
    palette = _club_palette(len(clubs))
    zone = aim_zone(shots)
    figures = {}

    for club, color in zip(clubs, palette):
        g = shots[shots["club"] == club]
        crow = next(r for r in zone.to_dict("records") if r["club"] == club)
        x_lo, y_bottom, top = _square_view(
            min(float(g["carry_side_yd"].min()), crow["aim_side_yd"] - crow["semi_x_95"]),
            max(float(g["carry_side_yd"].max()), crow["aim_side_yd"] + crow["semi_x_95"]),
            min(float(g["carry_yd"].min()), crow["avg_carry_yd"] - crow["semi_y_95"]),
            max(float(g["carry_yd"].max()), crow["avg_carry_yd"] + crow["semi_y_95"]))
        light, dark = _club_hue(club, clubs)
        fig = {"data": _club_scatter(g, color) + [
            _ellipse_trace(crow["aim_side_yd"], crow["avg_carry_yd"],
                           crow["semi_x_95"], crow["semi_y_95"],
                           name=f"{club} 95%", color=light, width=2),
            _ellipse_trace(crow["aim_side_yd"], crow["avg_carry_yd"],
                           crow["semi_x_68"], crow["semi_y_68"],
                           name=f"{club} 68%", color=dark, width=1.5, fill="fill"),
        ], "layout": _fairway_layout(club, len(g), x_lo, y_bottom, top),
            "config": {"displaylogo": False}}
        fig["layout"]["showlegend"] = True
        fig["layout"]["legend"] = {"orientation": "h", "yanchor": "top", "y": -0.18,
                                   "font": {"size": 11}}
        figures[club] = fig

    data = []
    for club, color in zip(clubs, palette):
        data += _club_scatter(shots[shots["club"] == club], color)[0:1]
    circles = []
    gap_annotations = []
    for row in zone.to_dict("records"):
        light, dark = _club_hue(row["club"], clubs)
        circles.append(_ellipse_trace(row["aim_side_yd"], row["avg_carry_yd"],
                                      row["semi_x_95"], row["semi_y_95"],
                                      name=f"{row['club']} 95%", color=light, width=2))
        circles.append(_ellipse_trace(row["aim_side_yd"], row["avg_carry_yd"],
                                      row["semi_x_68"], row["semi_y_68"],
                                      name=f"{row['club']} 68%", color=dark,
                                      width=1.5, fill="fill"))
    rows = zone.to_dict("records")
    x_lo, y_bottom, top = _square_view(
        min(float(shots["carry_side_yd"].min()),
            min(r["aim_side_yd"] - r["semi_x_95"] for r in rows)),
        max(float(shots["carry_side_yd"].max()),
            max(r["aim_side_yd"] + r["semi_x_95"] for r in rows)),
        min(float(shots["carry_yd"].min()),
            min(r["avg_carry_yd"] - r["semi_y_95"] for r in rows)),
        max(float(shots["carry_yd"].max()),
            max(r["avg_carry_yd"] + r["semi_y_95"] for r in rows)))
    shapes = _fairway_layout_shapes(y_bottom, top)
    for lo, hi, label in _gap_bands(zone):
        shapes.append({"type": "rect", "x0": -1, "x1": 1, "xref": "paper",
                       "y0": lo, "y1": hi, "name": "gap",
                       "line": {"width": 0}, "fillcolor": _GAP_FILL, "layer": "below"})
        gap_annotations.append(
            {"xref": "paper", "yref": "y", "x": 0.5, "xanchor": "center",
             "y": (lo + hi) / 2, "text": label, "showarrow": False,
             "font": {"size": 11, "color": "#b35c00"}})
    all_layout = _fairway_layout("All clubs", len(shots), x_lo, y_bottom, top)
    all_layout["shapes"] = shapes
    all_layout["showlegend"] = True
    all_layout["legend"] = {"orientation": "h", "yanchor": "top", "y": -0.18,
                            "font": {"size": 11}}
    all_layout["annotations"] = all_layout["annotations"] + gap_annotations
    figures["all"] = {"data": data + circles, "layout": all_layout,
                      "config": {"displaylogo": False}}
    return {"tabs": ["all"] + clubs, "figures": figures}


def rolling_spread(rolling_df) -> dict:
    """One line per club: rolling spread as % of carry — the 'am I improving' chart."""
    traces = []
    for club, g in rolling_df.groupby("club"):
        g = g.dropna(subset=["spread_pct"]).sort_values(["session_date", "shot_time"])
        if g.empty:
            continue
        traces.append({
            "type": "scatter", "mode": "lines", "name": club,
            "x": list(range(len(g))), "y": list(g["spread_pct"]),
            "hovertemplate": f"%{{y:.2f}}% of carry<extra>{club}</extra>",
        })
    layout = {"height": 380, "margin": {"l": 55, "r": 20, "t": 40, "b": 50},
              "xaxis": {"title": "Shots (chronological)"},
              "yaxis": {"title": "Rolling spread (% of carry)"},
              "legend": {"orientation": "h", "y": 1.15}, "paper_bgcolor": "#fff"}
    return {"data": traces, "layout": layout, "config": {"displaylogo": False}}


def trend_lines(history, value: str = "avg_carry", ylabel: str = "yd") -> dict:
    """One line per club over sessions. `value` is a club_history column."""
    traces = []
    for club, g in history.groupby("club"):
        g = g.sort_values("session_date")
        traces.append({
            "type": "scatter", "mode": "lines+markers", "name": club,
            "x": [str(d) for d in g["session_date"]],
            "y": list(map(_num, g[value])),
            "hovertemplate": "%{y} <extra>" + club + "</extra>",
        })
    zero_line = value == "avg_side"
    layout = {"height": 380, "margin": {"l": 60, "r": 20, "t": 40, "b": 60},
              "xaxis": {"title": "Session"}, "yaxis": {"title": ylabel},
              "legend": {"orientation": "h", "y": 1.15}, "paper_bgcolor": "#fff"}
    if zero_line:
        layout["shapes"] = [{"type": "line", "x0": 0, "x1": 1, "xref": "paper",
                             "y0": 0, "y1": 0, "line": {"color": "#888", "dash": "dash"}}]
    return {"data": traces, "layout": layout, "config": {"displaylogo": False}}
