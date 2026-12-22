"""Headless GUI check:  QT_QPA_PLATFORM=offscreen python -m tests.test_matching_gui"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
from matplotlib.backend_bases import MouseEvent
from core.dxf_importer import import_dxf
from gui.main_window import MainWindow
from tests import make_test_dxf  # noqa: F401

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
app = QApplication([])
w = MainWindow()
w.left_profile = import_dxf(D + "/left_house.dxf", "Left")
w.right_profile = import_dxf(D + "/right_house_dense.dxf", "Right")
w.update_pipeline()
r = w.match_result
assert r is not None and len(r.left) == 200 and w.table.table.rowCount() == 200
assert "corner-aware" in r.method_used and r.is_anchor.sum() == 5
print("initial match:", r.method_used, "| rows:", w.table.table.rowCount())

w.panel.spin_n.setValue(64); app.processEvents()           # user changes number of points
assert w.table.table.rowCount() == 64 and len(w.match_result.left) == 64
print("point count -> 64: table rows", w.table.table.rowCount())

w.panel.right.chk_rev.setChecked(True)                      # reversed right: still valid, pairs change
assert w.match_result is not None
w.panel.right.chk_rev.setChecked(False)

# click a LEFT vertex, use it as start, check the left profile now starts there
w.canvas.draw()
vx, vy = w.left_proc.profile.points[3]
px, py = w.canvas.ax_left.transData.transform((vx, vy))
w.canvas._on_click(MouseEvent("button_press_event", w.canvas, px, py, button=1))
orig = w._last_pick[1]
w.on_use_pick("left")
assert np.allclose(w.left_proc.profile.points[0], (vx, vy)), "left start should be the clicked vertex"
print(f"clicked vertex (DXF #{orig}) is now the left start:", w.left_proc.profile.points[0])

# deliberately put the RIGHT start on the wrong corner (roof), then auto-align must repair it
from core.profile_processing import START_RULES
rules = list(START_RULES)
w.panel.left.cmb_start.setCurrentIndex(rules.index("min_x"))     # left start = (0,0) corner
w.panel.right.cmb_start.setCurrentIndex(rules.index("max_y"))    # right start = roof corner (wrong)
assert np.allclose(w.right_proc.profile.points[0], (30, 55))
w.on_auto_align()
Lc, Rc = w.left_proc.profile.points[0], w.right_proc.profile.points[0]
assert np.allclose(Lc, (0, 0)) and np.allclose(Rc, (0, 0)), (Lc, Rc)
assert np.allclose(w.match_result.left[0], Lc) and np.allclose(w.match_result.right[0], Rc)
print("auto-align moved right start from the roof (30,55) to", Rc, "= counterpart of left", Lc)

w.table.table.selectRow(5); app.processEvents()
assert len(w.canvas._pair_artists) == 2; print("row selection highlights pair on both plots")

# error path: closed + open
from core.geometry import Profile
w.right_profile = Profile("open", np.array([[0, 0], [10, 5], [20, 0.0]]), False)
w.update_pipeline()
assert w.match_result is None and "MATCH ERROR" in w.panel.status.text(); print("closed vs open ->", w.panel.status.text()[:60])
print("MATCHING GUI TEST PASSED")
