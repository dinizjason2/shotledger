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
    """Scatter with target line, center of pattern, and ±1σ / ±2σ boxes.

    x = side (yd, − left / + right), y = carry. Reads the club's dispersion
    stats to draw the analytics overlay on top of the raw landing spots.
    """
    from .dispersion import _club_stats
    s = _club_stats(shots)
    sides = [float(v) for v in shots["carry_side_yd"]]
    carries = [float(v) for v in shots["carry_yd"]]
    data = [{
        "type": "scatter", "mode": "markers", "name": "shots",
        "x": sides, "y": carries,
        "marker": {"size": 11, "opacity": 0.75, "color": "#c0392b"},
        "hovertemplate": "%{y:.0f} yd carry, %{x:.1f} side<extra></extra>",
    }, {
        "type": "scatter", "mode": "markers", "name": "middle",
        "x": [s["middle_side_robust"]], "y": [s["avg_carry_yd"]],
        "marker": {"size": 20, "symbol": "x", "color": "#000"},
        "hovertemplate": "center of pattern<extra></extra>",
    }]
    mid_s, lr, fb = s["middle_side_robust"], s["lr_sigma_robust"] or 0, s["fb_sigma_robust"] or 0
    avg_c = s["avg_carry_yd"]

    def box(sigma_mult, color, width, dash=None):
        line = {"color": color, "width": width}
        if dash:
            line["dash"] = dash
        return {"type": "rect", "x0": mid_s - lr * sigma_mult, "x1": mid_s + lr * sigma_mult,
                "y0": avg_c - fb * sigma_mult, "y1": avg_c + fb * sigma_mult,
                "line": line, "fillcolor": color if sigma_mult == 1 else "rgba(0,0,0,0)",
                "opacity": 0.12 if sigma_mult == 1 else 1.0, "layer": "below"}

    layout = {
        "height": 380, "margin": {"l": 55, "r": 15, "t": 45, "b": 45},
        "title": {"text": f"{club_name}: typical miss {s['window_lo']} to {s['window_hi']} yd side",
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        "xaxis": {"title": "Side (yd)  − left / + right"},
        "yaxis": {"title": "Carry (yd)"},
        "showlegend": False, "paper_bgcolor": "#fff",
        "shapes": [
            {"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1, "yref": "paper",
             "line": {"color": "#333", "width": 1.5, "dash": "dot"}},
            box(2, "#e67e22", 1.5, "dash"), box(1, "#2980b9", 1.5),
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
