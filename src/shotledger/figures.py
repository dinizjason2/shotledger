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
