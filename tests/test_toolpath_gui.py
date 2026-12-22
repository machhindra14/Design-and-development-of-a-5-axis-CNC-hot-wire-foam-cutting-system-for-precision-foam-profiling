"""Headless GUI check:  QT_QPA_PLATFORM=offscreen python -m tests.test_toolpath_gui"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication
from core.dxf_importer import import_dxf
from gui.main_window import MainWindow
from tests import make_test_dxf  # noqa: F401

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
app = QApplication([])
w = MainWindow()
assert w.toolpath is None and not w.toolpath_ready
w.left_profile = import_dxf(D + "/left_house.dxf", "Left")
w.right_profile = import_dxf(D + "/right_house_dense.dxf", "Right")
w.update_pipeline()

tp = w.toolpath
assert tp is not None and tp.n_points == 201 and w.tp_table.table.rowCount() == 201
assert w.toolpath_ready, w.validation.text()
print("1) toolpath built automatically after matching:", tp.n_points, "waypoints, ready =", w.toolpath_ready)
print("   banner:", w.machine_panel.banner.text())

# --- error path: push X out of travel -> FAIL, G-code gate closes
w.machine_panel.axis_spins["X"][0].setValue(250.0); app.processEvents()
assert not w.toolpath_ready and "NOT VALID" in w.machine_panel.banner.text()
print("2) X offset 250 -> banner:", w.machine_panel.banner.text())

# --- convenience: centre in travel -> valid again
w.machine_panel.btn_center.click(); app.processEvents()
assert w.toolpath_ready
print("3) 'Center profiles' repairs it:", {k: round(v[0].value(), 1) for k, v in w.machine_panel.axis_spins.items()})

# --- feed rate changes the time exactly (inverse proportion)
t1 = w.toolpath.total_time_s
w.machine_panel.spin_feed.setValue(200.0); app.processEvents()
assert abs(w.toolpath.total_time_s - t1 / 2) < 1e-9
print(f"4) feed 100 -> 200 mm/min halves the time: {t1:.1f} s -> {w.toolpath.total_time_s:.1f} s")

# --- foam plane mode enables the foam position field
idx = w.machine_panel.cmb_mode.findData("foam_plane")
w.machine_panel.cmb_mode.setCurrentIndex(idx); app.processEvents()
assert w.machine_panel.spin_foam.isEnabled() and w.toolpath.options.feed_mode == "foam_plane"
print("5) foam-plane mode:", w.toolpath.summary().splitlines()[-2])
w.machine_panel.cmb_mode.setCurrentIndex(0)

# --- changing the match (number of points) rebuilds the toolpath
w.panel.spin_n.setValue(80); app.processEvents()
assert w.toolpath.n_points == 81 and w.tp_table.table.rowCount() == 81 and w.slider.maximum() == 80
print("6) 80 matched pairs -> 81 waypoints, table rows", w.tp_table.table.rowCount())

# --- slider scrub
w.slider.setValue(17); app.processEvents()
assert len(w.tp_canvas._hl) == 4 and "#17/80" in w.slider_label.text()
print("7) scrub:", w.slider_label.text())

# --- unmatched state clears everything gracefully
from core.geometry import Profile
w.right_profile = Profile("open", np.array([[0, 0], [10, 5], [20, 0.0]]), False)
w.update_pipeline()
assert w.toolpath is None and w.tp_table.table.rowCount() == 0 and not w.toolpath_ready
print("8) closed-vs-open mismatch -> no toolpath, banner:", w.machine_panel.banner.text())
print("TOOLPATH GUI TEST PASSED")
