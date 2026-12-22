"""Run with:  python -m tests.test_dxf_importer   (from project root)"""
import math, os
from core.dxf_importer import import_dxf
from tests import make_test_dxf  # noqa: F401  (generates files)

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")

left = import_dxf(os.path.join(D, "left_rounded_rect.dxf"), "Left")
print(left.summary()); print(left.warnings)
exp_perim = 2 * (80 + 40) + 2 * math.pi * 10          # straight edges + 4 quarter arcs
assert left.closed, "left should be closed"
assert abs(left.perimeter - exp_perim) < 0.3, (left.perimeter, exp_perim)
x0, y0, x1, y1 = left.bounds
assert abs((x1 - x0) - 100) < 1e-6 and abs((y1 - y0) - 60) < 1e-6

right = import_dxf(os.path.join(D, "right_stadium.dxf"), "Right")
print(right.summary()); print(right.warnings)
assert right.closed
exp_perim = 2 * 40 + math.pi * 40                      # two 40 mm lines + two semicircles r=20
assert abs(right.perimeter - exp_perim) < 0.3, (right.perimeter, exp_perim)
print("ALL DXF IMPORT TESTS PASSED")
