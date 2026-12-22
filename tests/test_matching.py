"""Run from project root:  python -m tests.test_matching"""
import os
import numpy as np
from core.geometry import Profile
from core.dxf_importer import import_dxf
from core.profile_processing import ProcessOptions, process_profile, detect_corners
from core.matching import (MatchOptions, match_profiles, MatchError, suggest_right_start)
from tests import make_test_dxf  # noqa: F401

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
P = lambda pts, closed=True: Profile("t", np.array(pts, float), closed)
ok = lambda msg: print("  OK ", msg)

# --- direction / start --------------------------------------------------------------------
print("Direction and start point:")
cw = P([(0, 0), (0, 10), (10, 10), (10, 0)])            # clockwise square
assert cw.signed_area < 0
pp = process_profile(cw, ProcessOptions(start_rule="keep"))
assert pp.profile.signed_area > 0; ok("CW square normalised to CCW")
pr = process_profile(cw, ProcessOptions(start_rule="keep", reverse=True))
assert pr.profile.signed_area < 0; ok("reverse option flips it back")
pm = process_profile(P([(5, 5), (10, 0), (0, 0), (0, 5)]), ProcessOptions(start_rule="max_x"))
assert tuple(pm.profile.points[0]) == (10, 0); ok("start rule max_x")
pv = process_profile(cw, ProcessOptions(start_rule="vertex", start_vertex=2))
assert pv.index_map[0] == 2 and tuple(pv.profile.points[0]) == (10, 10); ok("explicit start vertex survives reversal (index_map)")
op = process_profile(P([(10, 0), (0, 0)], closed=False), ProcessOptions())
assert tuple(op.profile.points[0]) == (0, 0); ok("open profile starts at lower-X end")

# --- corner detection --------------------------------------------------------------------
print("Corners:")
assert len(detect_corners(import_dxf(D + "/left_rounded_rect.dxf").points, True)) == 0; ok("rounded rectangle: 0 sharp corners")
assert len(detect_corners(import_dxf(D + "/right_polyline_trapezoid.dxf").points, True)) == 4; ok("trapezoid: 4 corners")
assert len(detect_corners(import_dxf(D + "/left_spline_arch.dxf").points, True)) == 2; ok("spline arch: 2 corners")
assert len(detect_corners(import_dxf(D + "/left_house.dxf").points, True)) == 5; ok("house: 5 corners")
assert len(detect_corners(import_dxf(D + "/right_house_dense.dxf").points, True)) == 5; ok("dense house (collinear extra vertices): still 5 corners")

# --- THE key test: different vertex counts must not matter -------------------------------
print("Correspondence vs naive index matching:")
dense = [(x, 0) for x in np.linspace(0, 100, 200, endpoint=False)] + [(100, 0), (100, 60), (0, 60)]
left = P(dense)                                           # 203 pts, 200 of them on ONE edge
right = P(np.array([(0, 0), (100, 0), (100, 60), (0, 60)]) * 0.5)   # 4 pts, scaled by 0.5
for method in ("corner", "arclength"):
    r = match_profiles(left, right, MatchOptions(n_points=300, method=method))
    err = np.abs(r.right - 0.5 * r.left).max()
    assert err < 1e-9, err
    ok(f"[{method}] every pair satisfies right = 0.5*left, max error {err:.1e} mm")
# naive: pair point i with point i*(m/n)
idxL = np.linspace(0, len(left.points) - 1, 300).round().astype(int)
idxR = np.linspace(0, len(right.points) - 1, 300).round().astype(int)
naive = np.abs(right.points[idxR] - 0.5 * left.points[idxL]).max()
print(f"      (for comparison, naive index matching is off by up to {naive:.1f} mm)")
assert naive > 10

# --- corners paired and sampled exactly --------------------------------------------------------
print("Feature preservation:")
L = process_profile(import_dxf(D + "/left_house.dxf"), ProcessOptions(start_rule="min_x")).profile
R = process_profile(import_dxf(D + "/right_house_dense.dxf"), ProcessOptions(start_rule="min_x")).profile
res = match_profiles(L, R, MatchOptions(n_points=120))
assert "corner-aware" in res.method_used and res.is_anchor.sum() == 5, res.method_used
for pl, pr in zip(res.left[res.is_anchor], res.right[res.is_anchor]):
    assert np.min(np.linalg.norm(L.points - pl, axis=1)) < 1e-9      # anchor on left IS a left corner
    assert np.min(np.linalg.norm(R.points - pr, axis=1)) < 1e-9      # ... and right likewise
assert res.deviation_left < 1e-9 and res.deviation_right < 1e-9
ok(f"house: 5 corners paired, all sampled exactly, deviation {res.deviation_left:.1e}/{res.deviation_right:.1e}")
assert len(res.left) == len(res.right) == 120

# --- fallback, errors, open profiles ---------------------------------------------------------
print("Edge cases:")
circle = P([(10 * np.cos(a), 10 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 90, endpoint=False)])
rect = P([(0, 0), (20, 0), (20, 10), (0, 10)])
r = match_profiles(rect, circle, MatchOptions(n_points=100))
assert "fallback" in r.method_used and r.warnings; ok("corner count mismatch -> arc-length fallback + warning")
try:
    match_profiles(rect, P([(0, 0), (5, 5), (10, 0)], closed=False), MatchOptions()); raise SystemExit("no error")
except MatchError as e:
    ok(f"closed vs open rejected: {str(e)[:60]}...")
a = P([(0, 0), (10, 0), (20, 5), (30, 5)], closed=False)
b = P([(0, 0), (5, 0), (10, 2.5), (15, 2.5)], closed=False)
r = match_profiles(a, b, MatchOptions(n_points=50))
assert len(r.left) == 50 and np.allclose(r.left[0], a.points[0]) and np.allclose(r.left[-1], a.points[-1])
assert np.allclose(r.right[0], b.points[0]) and np.allclose(r.right[-1], b.points[-1])
assert np.abs(r.right - 0.5 * r.left).max() < 1e-9; ok("open profiles: end points map to end points, 50 pairs")

# --- auto-align -----------------------------------------------------------------------------
print("Auto-align start:")
T = np.array([(0, 0), (50, 0), (40, 30), (10, 30)], float)
left = P(T); right = P(np.roll(T * 0.5, -2, axis=0))        # right starts at the wrong corner
bad = match_profiles(left, right, MatchOptions(n_points=100))
assert np.abs(bad.right - 0.5 * bad.left).max() > 5
idx, msg = suggest_right_start(left, right)
assert idx == 2, (idx, msg); print("     ", msg)
fixed = process_profile(right, ProcessOptions(normalize_direction=False, start_rule="vertex", start_vertex=idx)).profile
good = match_profiles(left, fixed, MatchOptions(n_points=100))
assert np.abs(good.right - 0.5 * good.left).max() < 1e-9
ok("wrong start gave big errors; after auto-align right = 0.5*left exactly")
print("MATCHING TESTS PASSED")
