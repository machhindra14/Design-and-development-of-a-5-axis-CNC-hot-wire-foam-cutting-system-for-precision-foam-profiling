"""Run from project root:  python -m tests.test_toolpath"""
import dataclasses, os
import numpy as np
from core.geometry import Profile
from core.dxf_importer import import_dxf
from core.profile_processing import ProcessOptions, process_profile
from core.matching import MatchOptions, match_profiles
from core.machine_config import MachineConfig, AxisSpec
from core.toolpath import (ToolpathOptions, ToolpathError, build_toolpath, resample_in_time,
                           suggest_centering_offsets)
from core.toolpath_validation import validate_toolpath
from tests import make_test_dxf  # noqa: F401

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
P = lambda pts, closed=True: Profile("t", np.array(pts, float), closed)
ok = lambda msg: print("  OK ", msg)
status = lambda rep, name: next(c.status for c in rep.checks if c.name == name)

RECT = [(0, 0), (100, 0), (100, 60), (0, 60)]
left, right = P(RECT), P(np.array(RECT) * 0.5)             # right = half-size copy
match = match_profiles(left, right, MatchOptions(n_points=400))
M = MachineConfig()                                         # placeholder limits 0-300

print("Coordinates:")
M.axis("X").offset, M.axis("Y").offset, M.axis("U").offset, M.axis("V").offset = 10, 20, 30, 40
tp = build_toolpath(match, M, ToolpathOptions(feed_mm_min=100))
assert np.allclose(tp.col("X")[:-1], match.left[:, 0] + 10) and np.allclose(tp.col("V")[:-1], match.right[:, 1] + 40)
ok("machine coordinates = profile coordinates + axis offsets")
assert tp.closed_loop and tp.n_points == 401 and np.allclose(tp.positions[0], tp.positions[-1])
ok("closed profile: 400 pairs + return point = 401 waypoints, last == first")
op = build_toolpath(match_profiles(P([(0, 0), (10, 0), (20, 5), (30, 5)], False),
                                   P([(0, 0), (5, 0), (10, 2.5), (15, 2.5)], False), MatchOptions(n_points=50)),
                    M, ToolpathOptions())
assert not op.closed_loop and op.n_points == 50
ok("open profiles: 50 waypoints, no closing move")
M.axis("X").offset = M.axis("Y").offset = M.axis("U").offset = M.axis("V").offset = 0

print("Lengths, timing and feed:")
tp = build_toolpath(match, M, ToolpathOptions(feed_mm_min=100))
assert abs(tp.total_left - 320) < 1e-9 and abs(tp.total_right - 160) < 1e-9
ok(f"left path {tp.total_left:.3f} mm (exact 320), right {tp.total_right:.3f} mm (exact 160)")
assert abs(tp.total_time_s - 192.0) < 1e-9
ok("time = 320 mm / 100 mm/min = 192.000 s")
assert np.allclose(tp.v_left, 100) and np.allclose(tp.v_right, 50)
ok("faster (left) tower at 100 mm/min, right tower at 50 mm/min on every segment")
assert np.allclose(tp.feed_equiv, 100 * np.sqrt(1.25))
ok(f"equivalent 4-axis vector feed = {tp.feed_equiv[0]:.3f} mm/min (= F*sqrt(1+0.5^2))")

print("Simultaneity (time-resampled motion):")
ts, pos = resample_in_time(tp, 0.05)
tc = tp.time_cum
k = np.clip(np.searchsorted(tc, ts, side="right") - 1, 0, len(tp.duration) - 1)
iX, iY, iU, iV = (tp.axes.index(a) for a in "XYUV")
fl = np.linalg.norm(pos[:, [iX, iY]] - tp.positions[k][:, [iX, iY]], axis=1) / tp.left_len[k]
fr = np.linalg.norm(pos[:, [iU, iV]] - tp.positions[k][:, [iU, iV]], axis=1) / tp.right_len[k]
ft = (ts - tc[k]) / tp.duration[k]
assert np.abs(fl - fr).max() < 1e-9 and np.abs(fl - ft).max() < 1e-9
ok(f"{len(ts)} time samples: left & right progress fractions agree to {max(np.abs(fl-fr).max(), 1e-16):.1e}")

print("Foam-plane feed mode:")
tpf = build_toolpath(match, M, ToolpathOptions(feed_mm_min=100, feed_mode="foam_plane", foam_position_mm=200))
assert np.allclose(tpf.foam_len / tpf.duration * 60, 100)
assert np.allclose(tpf.v_left, 100 / 0.75)
ok("midway foam plane: foam-plane speed = 100 mm/min exactly; left tower 133.3 mm/min")
tp0 = build_toolpath(match, M, ToolpathOptions(feed_mm_min=100, feed_mode="foam_plane", foam_position_mm=0))
assert np.allclose(tp0.v_left, 100)
ok("foam plane at the left tower: left tower speed = feed")
try:
    build_toolpath(match, M, ToolpathOptions(feed_mode="foam_plane", foam_position_mm=999)); raise SystemExit("no error")
except ToolpathError as e:
    ok(f"foam plane outside the towers rejected: {str(e)[:50]}...")

print("Speed limit:")
slow = dataclasses.replace(M, max_feed_mm_min=60)
tpc = build_toolpath(match, slow, ToolpathOptions(feed_mm_min=100))
assert tpc.v_left.max() <= 60 + 1e-9 and tpc.clamped.all()
rep = validate_toolpath(tpc)
assert status(rep, "Speed limiting") == "WARN" and status(rep, "Feed rate") == "WARN"
ok("feed above machine limit: tower speeds capped at 60 mm/min and reported as WARN")

print("Validation:")
rep = validate_toolpath(tp)
assert rep.can_generate, rep.text()
ok(f"clean toolpath passes: {rep.count('PASS')} PASS, {rep.count('WARN')} WARN, {rep.count('FAIL')} FAIL")
bad = dataclasses.replace(M, axes=[dataclasses.replace(a) for a in M.axes])
bad.axis("X").offset = 250                                  # X would reach 350 > 300
rep = validate_toolpath(build_toolpath(match, bad, ToolpathOptions()))
assert status(rep, "Travel limits") == "FAIL" and not rep.can_generate
print("      ", next(c.message for c in rep.checks if c.name == "Travel limits"))
ok("travel-limit violation is a FAIL and blocks G-code")
off = suggest_centering_offsets(match, M)
for n, v in off.items():
    M.axis(n).offset = v
assert validate_toolpath(build_toolpath(match, M, ToolpathOptions())).can_generate
ok(f"centering offsets {({k: round(v, 1) for k, v in off.items()})} give a valid path")
for n in off: M.axis(n).offset = 0

# jump: swap two right points -> wire crosses the foam wrongly
j = dataclasses.replace(match, right=match.right.copy())
j.right[[100, 300]] = j.right[[300, 100]]
rep = validate_toolpath(build_toolpath(j, M, ToolpathOptions()))
assert status(rep, "Segment jumps") == "WARN" and status(rep, "Tower speed ratio") in ("WARN", "PASS")
ok("two swapped right points -> 'Segment jumps' WARN: " + next(c.message for c in rep.checks if c.name == "Segment jumps")[:70])

wide = dataclasses.replace(M, axes=[dataclasses.replace(a) for a in M.axes]); wide.axis("U").offset = 250
rep = validate_toolpath(build_toolpath(match, wide, ToolpathOptions()))
assert status(rep, "Wire geometry") == "WARN"
ok("large lateral wire offset -> wire angle WARN: " + next(c.message for c in rep.checks if c.name == "Wire geometry")[:60])

tp_nan = dataclasses.replace(tp, positions=tp.positions.copy()); tp_nan.positions[5, 0] = np.nan
assert not validate_toolpath(tp_nan).can_generate
ok("NaN coordinate -> FAIL")
try:
    build_toolpath(match, M, ToolpathOptions(feed_mm_min=0)); raise SystemExit("no error")
except ToolpathError:
    ok("zero feed rate rejected")
nocl = validate_toolpath(build_toolpath(match, M, ToolpathOptions(close_loop=False)))
assert status(nocl, "Loop closure") == "WARN"
ok("closed profile without return move -> WARN")

print("Fifth-axis hook (data model only):")
M5 = MachineConfig(); M5.axes.append(AxisSpec("A", None, "rotary", "rotary", -180, 180))
a = np.linspace(0, 90, len(match.left))
tp5 = build_toolpath(match, M5, ToolpathOptions(), extra_axes={"A": a})
assert tp5.axes == ("X", "Y", "U", "V", "A") and abs(tp5.total_left - 320) < 1e-9 and abs(tp5.col("A")[-1] - 0) < 1e-12
ok("extra rotary column carried along; tower lengths/timing unchanged")
tp5b = build_toolpath(match, M5, ToolpathOptions(), extra_axes={"A": a * 3})      # up to 270 deg
assert status(validate_toolpath(tp5b), "Travel limits") == "FAIL"
ok("rotary axis limits are checked by the same validation")

print("Config persistence:")
assert MachineConfig.from_json(M5.to_json()) == M5
ok("JSON round trip identical (incl. extra axis)")

print("End to end (house demo):")
L = process_profile(import_dxf(D + "/left_house.dxf"), ProcessOptions()).profile
R = process_profile(import_dxf(D + "/right_house_dense.dxf"), ProcessOptions()).profile
mh = match_profiles(L, R, MatchOptions(n_points=200))
Mh = MachineConfig()
for n, v in suggest_centering_offsets(mh, Mh).items(): Mh.axis(n).offset = v
tph = build_toolpath(mh, Mh, ToolpathOptions(feed_mm_min=120)); rep = validate_toolpath(tph)
assert rep.can_generate, rep.text()
print(tph.summary()); print(rep.text())
print("TOOLPATH TESTS PASSED")
