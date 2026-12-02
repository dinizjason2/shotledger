import pandas as pd

from shotledger import figures


def make_shots(club, carries, sides):
    return pd.DataFrame({
        "club": [club] * len(carries),
        "carry_yd": carries,
        "carry_side_yd": sides,
    })


def two_club_shots():
    """Clubs ~15 yd apart in carry: their 95% circles should leave a gap."""
    return pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)


def find_shapes(fig, **props):
    return [s for s in fig["layout"]["shapes"]
            if all(s.get(k) == v for k, v in props.items())]


def gap_bands(fig):
    return [a for a in fig["layout"].get("annotations", []) if "gap" in a.get("text", "")]


def gap_shapes(fig):
    return [s for s in fig["layout"]["shapes"] if s.get("name") == "gap"]


def test_tabs_list_has_all_first_then_clubs_by_carry_desc():
    result = figures.fairway_dispersion(two_club_shots())
    assert result["tabs"] == ["all", "7 Iron", "50 Wedge"]
    assert set(result["figures"]) == {"all", "7 Iron", "50 Wedge"}


def test_single_club_view_has_25_yd_fairway_centered_on_centerline():
    result = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))
    fig = result["figures"]["7 Iron"]
    fairways = find_shapes(fig, type="rect")
    assert fairways, "expected a fairway rectangle"
    fairway = fairways[0]
    assert fairway["x0"] == -12.5
    assert fairway["x1"] == 12.5
    lines = find_shapes(fig, type="line")
    centerlines = [ln for ln in lines if ln["x0"] == 0 and ln["x1"] == 0]
    assert centerlines, "expected a centerline at x=0"


def test_single_club_view_shots_and_average_marker():
    result = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))
    fig = result["figures"]["7 Iron"]
    marker_traces = [t for t in fig["data"] if t.get("mode") == "markers"]
    assert sum(len(t["x"]) for t in marker_traces) >= 11  # 10 shots + avg
    assert any(t["marker"].get("symbol") == "x" for t in marker_traces)


def circles_of(fig):
    return [t for t in fig["data"] if t.get("name", "").endswith(("68%", "95%"))]


def test_95_and_68_overlays_match_pattern_shape_not_wider_axis_circles():
    """A circle at max(LR,FB)·k is wildly wider than the shot pattern when
    front/back σ dominates; the overlays must follow the per-axis shape."""
    shots = make_shots("6 Iron", list(range(100, 140, 2)) * 2, [0.0] * 40)  # σ≈11.7 yd carry, 0 side
    fig = figures.fairway_dispersion(shots)["figures"]["6 Iron"]
    e95 = next(t for t in circles_of(fig) if t["name"].endswith("95%"))
    e68 = next(t for t in circles_of(fig) if t["name"].endswith("68%"))
    for e, lo, hi in ((e95, 44, 48), (e68, 21, 25)):
        assert max(e["x"]) - min(e["x"]) <= 1.0  # no side width to show
        assert lo <= max(e["y"]) - min(e["y"]) <= hi  # matches the carry spread's σ scale


def test_circles_are_real_scatter_geometry_not_dropped_path_traces():
    """Regression: circle traces carried geometry only in a `path` attribute
    with x/y empty — Plotly silently renders nothing for that on scatter
    traces, so no circles appeared on the page despite the JSON looking right."""
    result = figures.fairway_dispersion(two_club_shots())
    for key in ("7 Iron", "all"):
        circles = circles_of(result["figures"][key])
        assert circles
        for t in circles:
            assert t["type"] == "scatter"
            assert len(t["x"]) >= 32 and len(t["y"]) == len(t["x"])


def test_single_club_tab_shows_own_68_and_95_circles():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["7 Iron"]
    circles = circles_of(fig)
    assert sorted(t["name"] for t in circles) == ["7 Iron 68%", "7 Iron 95%"]
    assert all(t["legendgroup"] and t["showlegend"] for t in circles)


def test_all_clubs_overlay_has_two_toggleable_circles_per_club():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["all"]
    circles = circles_of(fig)
    assert len(circles) == 4, "expected a 68% and a 95% circle per club"
    for club in ("7 Iron 95%", "7 Iron 68%", "50 Wedge 95%", "50 Wedge 68%"):
        matches = [t for t in circles if t["name"] == club]
        assert matches, f"missing circle trace: {club}"
        assert matches[0].get("legendgroup"), f"{club} must be toggleable via legendgroup"


def test_all_clubs_shows_gap_band_between_disjoint_clubs():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["all"]
    bands = gap_bands(fig)
    assert len(bands) == 1
    assert "gap" in bands[0]["text"]
    assert len(gap_shapes(fig)) == 1


def test_all_view_covers_every_club_circle_and_stays_square():
    """The coverage view must frame each club's 95% circle (its whole point)
    while keeping y span == x span so circles read round. Two clubs 50 yd
    apart: circle extent 93…157 (64 yd) exceeds the 60 yd window, which must
    expand rather than clip the circles or lose squareness."""
    result = figures.fairway_dispersion(two_club_shots())
    layout = result["figures"]["all"]["layout"]
    y0, y1 = layout["yaxis"]["range"]
    x0, x1 = layout["xaxis"]["range"]
    from shotledger.dispersion import aim_zone

    lo = min(r["avg_carry_yd"] - r["radius_95"]
             for r in aim_zone(two_club_shots()).to_dict("records"))
    hi = max(r["avg_carry_yd"] + r["radius_95"]
             for r in aim_zone(two_club_shots()).to_dict("records"))
    assert y0 <= lo and y1 >= hi
    assert y1 - y0 == x1 - x0  # still square (expanded window, wider panels)


def test_y_axis_zoomed_to_cluster_so_circles_stay_round():
    """Equal yd/unit on both axes (y span == x span) keeps circles circular;
    a tee-to-top y range squashed the pattern into a flat line."""
    shots = pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    result = figures.fairway_dispersion(shots)
    layout = result["figures"]["7 Iron"]["layout"]
    club = shots[shots["club"] == "7 Iron"]
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    assert y1 - y0 == x1 - x0
    assert y0 <= club["carry_yd"].min() and y1 >= club["carry_yd"].max()  # club fully in view
    all_layout = result["figures"]["all"]["layout"]
    ax0, ax1 = all_layout["xaxis"]["range"]
    ay0, ay1 = all_layout["yaxis"]["range"]
    assert ay1 - ay0 == ax1 - ax0


def test_all_view_stays_square_for_extreme_carry_spread():
    """Even if clusters are farther apart than the window, the square (round
    circles) must survive: y range may clip extremes but never rescale."""
    shots = pd.concat([
        make_shots("Driver", [250, 252, 248, 251, 249, 253, 247, 250, 250, 249],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    layout = figures.fairway_dispersion(shots)["figures"]["all"]["layout"]
    assert (layout["yaxis"]["range"][1] - layout["yaxis"]["range"][0]
            == layout["xaxis"]["range"][1] - layout["xaxis"]["range"][0])


def test_gap_band_label_states_bounds():
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).set_index("club")
    lo = zone.loc["50 Wedge", "avg_carry_yd"] + zone.loc["50 Wedge", "semi_y_95"]
    hi = zone.loc["7 Iron", "avg_carry_yd"] - zone.loc["7 Iron", "semi_y_95"]
    result = figures.fairway_dispersion(two_club_shots())
    text = [a["text"] for a in result["figures"]["all"]["layout"]["annotations"]
            if "gap" in a.get("text", "")][0]
    assert f"{lo:.0f}–{hi:.0f} yd" in text


def test_68_circles_are_darker_than_95_circles():
    import colorsys

    def lightness(hex_color):
        r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return colorsys.rgb_to_hls(r, g, b)[1]

    result = figures.fairway_dispersion(two_club_shots())
    traces = {t["name"]: t["line"]["color"] for t in circles_of(result["figures"]["all"])}
    assert lightness(traces["7 Iron 68%"]) < lightness(traces["7 Iron 95%"])


def test_all_clubs_no_gap_band_when_circles_overlap():
    shots = pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("8 Iron", [151, 153, 149, 152, 150, 154, 148, 151, 151, 150],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    result = figures.fairway_dispersion(shots)
    fig = result["figures"]["all"]
    assert gap_bands(fig) == []
    assert gap_shapes(fig) == []
