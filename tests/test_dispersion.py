import numpy as np
import pandas as pd
import pytest

from shotledger.dispersion import (GLOSSARY, aim_zone, dispersion_history,
                                   dispersion_stats, rolling)


def club_frame(club="7 Iron", dates=None, sides=None, carries=None, n=None):
    n = n or len(sides)
    dates = dates or ["2026-12-01"] * n
    carries = carries if carries is not None else [150.0] * n
    return pd.DataFrame({"club": [club] * n, "session_date": list(dates),
                         "carry_side_yd": list(sides), "carry_yd": list(carries)})


def test_stats_middle_is_center_of_pattern():
    # 10 shots around +2 left bias; one big shank right
    sides = [-2, 1, 3, 0, 2, 4, -1, 2, 3, 25]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    # robust middle excludes the 25 shank -> mean of remaining ~ +1.4
    assert row["middle_side_robust"] == pytest.approx(1.4, abs=0.15)
    assert row["middle_side"] == pytest.approx(np.mean(sides), abs=0.01)


def test_stats_sigmas_raw_and_robust():
    sides = [-2, 1, 3, 0, 2, 4, -1, 2, 3, 25]
    carries = [150] * 9 + [90]  # the shank is also short
    stats = dispersion_stats(club_frame(sides=sides, carries=carries))
    row = stats.iloc[0]
    assert row["lr_sigma"] == pytest.approx(pd.Series(sides).std(), abs=0.01)
    assert row["fb_sigma"] == pytest.approx(pd.Series(carries).std(), abs=0.01)
    # robust sigmas ignore the single worst miss -> much tighter
    assert row["lr_sigma_robust"] < 2.5
    assert row["fb_sigma_robust"] < 2.0


def test_robust_keeps_at_least_eight_shots():
    sides = [0, 1, -1, 2, -2, 3, -3, 4, 40, 45]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    # 10 shots: trim 10% -> 1 excluded by |side|; but with two huge misses the
    # floor of 8 retained shots applies -> excludes only the worst 2? floor keeps >= 8
    assert row["shots_used_robust"] >= 8


def test_normalized_sigma_pct_of_carry():
    sides = [3, -3, 3, -3, 3, -3, 3, -3, 3, -3]
    carries = [100.0] * 10
    stats = dispersion_stats(club_frame(club="PW", sides=sides, carries=carries))
    row = stats.iloc[0]
    expected = pd.Series(sides).std() / 100.0 * 100
    assert row["lr_sigma_pct"] == pytest.approx(expected, abs=0.05)


def test_typical_window_is_middle_plus_minus_sigma():
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    stats = dispersion_stats(club_frame(sides=sides))
    row = stats.iloc[0]
    assert row["window_lo"] == pytest.approx(row["middle_side"] - row["lr_sigma"], abs=0.01)
    assert row["window_hi"] == pytest.approx(row["middle_side"] + row["lr_sigma"], abs=0.01)


def test_history_one_row_per_club_session_with_robust_and_pct():
    f1 = club_frame(sides=[2, -2, 1, -1, 0, 0, 3, -3, 1, -1], dates=["2026-11-01"] * 10)
    f2 = club_frame(sides=[6, -6, 4, -4, 5, -5, 7, -7, 5, -5], dates=["2026-12-01"] * 10)
    hist = dispersion_history(pd.concat([f1, f2]))
    assert len(hist) == 2
    early = hist[hist["session_date"] == "2026-11-01"].iloc[0]
    late = hist[hist["session_date"] == "2026-12-01"].iloc[0]
    assert early["lr_sigma"] < late["lr_sigma"]  # got worse in this synthetic data


def test_rolling_center_distance_and_pct():
    rng = np.random.default_rng(1)
    sides = rng.normal(0, 5, 50)
    carries = [150.0] * 50
    df = club_frame(sides=sides, carries=carries,
                    dates=["2026-12-01"] * 50)
    r = rolling(df, window=10)
    assert len(r) == 50
    # rolling spread in yards and as % of carry (first rows warm up to NaN)
    warm = r.dropna(subset=["spread_yd"])
    assert len(warm) > 40
    check = warm.assign(diff=(warm["spread_pct"] - warm["spread_yd"] / 150.0 * 100).abs())
    assert check["diff"].max() < 0.01


def test_worst_case_measures_from_the_aim_point_not_the_pin():
    """The docstring promises "how far a miss can finish from where you aimed".
    With a bias, that is radius_95 alone — adding |bias| measures from the pin."""
    sides = [8, 9, 7, 10, 6, 8, 9, 7, 8, 9]        # pattern sits 8 yd right
    carries = [150, 155, 145, 152, 148, 151, 149, 153, 147, 150]
    row = aim_zone(club_frame(sides=sides, carries=carries)).iloc[0]
    assert row["aim_side_yd"] == pytest.approx(8.2, abs=0.1)
    assert row["worst_case_from_aim_yd"] == pytest.approx(row["radius_95"], abs=0.05)
    # Kept as a separate number: worst finish measured from the TARGET LINE.
    assert row["worst_case_from_target_yd"] == pytest.approx(
        abs(row["aim_side_yd"]) + row["radius_95"], abs=0.05)


def test_pattern_plot_ellipse_is_a_closed_loop():
    """The 68%/95% outlines must go all the way round, not just the top half."""
    from shotledger.figures import dispersion_pattern
    fig = dispersion_pattern(club_frame(sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                                        carries=[150, 155, 145, 152, 148, 151,
                                                 149, 153, 147, 150]),
                            "7 Iron")
    paths = [s for s in fig["layout"]["shapes"] if s.get("type") == "path"]
    assert paths, "expected ellipse outlines"
    for shape in paths:
        pts = [tuple(float(v) for v in p.lstrip("ML").split(",")) for p in shape["path"].split()]
        assert pts[0] == pytest.approx(pts[-1], abs=1e-6), "ellipse path not closed"
        # A full loop is symmetric about its centre: same reach left as right,
        # up as down. A half-drawn arc (the old 0..π sweep) is not.
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        assert max(xs) - cx == pytest.approx(cx - min(xs), abs=0.01)
        assert max(ys) - cy == pytest.approx(cy - min(ys), abs=0.01)


def test_pattern_plot_centres_every_shape_on_one_point():
    """Ellipses, the 95% circle and the X marker must agree on where the pattern
    centre is. They previously split between the raw mean and the robust mean."""
    from shotledger.figures import dispersion_pattern
    from shotledger.dispersion import _club_stats
    frame = club_frame(sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                       carries=[150, 155, 145, 152, 148, 151, 149, 153, 147, 150])
    fig = dispersion_pattern(frame, "7 Iron")
    robust = _club_stats(frame)["middle_side_robust"]
    raw = _club_stats(frame)["middle_side"]
    assert raw != robust, "fixture needs raw and robust centres to differ"

    def path_xs(shape):
        return [float(p.lstrip("ML").split(",")[0]) for p in shape["path"].split()]

    centres = []
    for s in fig["layout"]["shapes"]:
        if s.get("type") == "circle":
            centres.append((s["x0"] + s["x1"]) / 2)
        elif s.get("type") == "path":
            xs = path_xs(s)
            centres.append((max(xs) + min(xs)) / 2)   # only valid for a closed loop
    assert centres, "expected ellipse + circle overlays"
    for c in centres:
        assert c == pytest.approx(robust, abs=0.01)


def test_pattern_plot_draws_the_aim_window_box():
    from shotledger.figures import dispersion_pattern
    fig = dispersion_pattern(club_frame(sides=[3, -3, 2, -2, 1, -1, 4, -4, 0, 0],
                                        carries=[150, 155, 145, 152, 148, 151,
                                                 149, 153, 147, 150]),
                            "7 Iron")
    rects = [s for s in fig["layout"]["shapes"] if s.get("type") == "rect"]
    assert rects, "expected the aim window rectangle"
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    carries = [150, 155, 145, 152, 148, 151, 149, 153, 147, 150]
    box = rects[0]
    assert box["x0"] == pytest.approx(min(sides))
    assert box["x1"] == pytest.approx(max(sides))
    assert box["y0"] == pytest.approx(min(carries))
    assert box["y1"] == pytest.approx(max(carries))


def test_glossary_covers_key_terms():
    terms = " ".join(t.lower() for t, _ in GLOSSARY)
    for key in ("sigma", "robust", "middle", "carry", "1σ".lower()):
        assert key in terms
    assert all(len(d.split()) > 5 for _, d in GLOSSARY)  # real definitions


def test_aim_zone_circle_radius_uses_wider_axis():
    sides = [3, -3, 2, -2, 1, -1, 4, -4, 0, 0]
    carries = [150, 155, 145, 152, 148, 151, 149, 153, 147, 150]
    zone = aim_zone(club_frame(sides=sides, carries=carries))
    row = zone.iloc[0]
    lr = pd.Series(sides).std()
    fb = pd.Series(carries).std()
    assert row["radius_95"] == pytest.approx(2 * max(lr, fb), abs=0.05)
    assert row["radius_68"] == pytest.approx(max(lr, fb), abs=0.05)
    assert row["aim_side_yd"] == pytest.approx(np.mean(sides), abs=0.01)


def test_aim_zone_one_row_per_club_sorted_longest_first():
    f7 = club_frame(club="7 Iron", sides=[1] * 10, carries=[150.0] * 10)
    fw = club_frame(club="PW", sides=[-1] * 10, carries=[110.0] * 10)
    zone = aim_zone(pd.concat([fw, f7]))
    assert list(zone["club"]) == ["7 Iron", "PW"]


def test_aim_zone_robust_center_and_worst_case():
    # one huge shank should not move the robust aim point much
    sides = [2, 1, 3, 0, 2, 4, -1, 2, 3, 30]
    zone = aim_zone(club_frame(sides=sides))
    row = zone.iloc[0]
    assert row["aim_side_robust_yd"] == pytest.approx(16 / 9, abs=0.05)
    assert row["aim_side_yd"] == pytest.approx(np.mean(sides), abs=0.01)
    # worst case measured from the AIM POINT is the 2σ radius; the extra
    # |bias| belongs to worst_case_from_target_yd, not this one
    assert row["worst_case_from_aim_yd"] == pytest.approx(row["radius_95"], abs=0.05)
    assert row["worst_case_from_target_yd"] == pytest.approx(
        abs(row["aim_side_yd"]) + row["radius_95"], abs=0.05)
