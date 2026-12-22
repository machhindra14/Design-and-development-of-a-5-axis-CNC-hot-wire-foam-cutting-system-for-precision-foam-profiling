"""Headless GUI check:  QT_QPA_PLATFORM=offscreen python -m tests.test_gui_smoke"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from matplotlib.backend_bases import MouseEvent
from core.dxf_importer import import_dxf
from gui.main_window import MainWindow

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
app = QApplication([])
w = MainWindow()
w.left_profile = import_dxf(os.path.join(D, "left_rounded_rect.dxf"), "Left")
w.right_profile = import_dxf(os.path.join(D, "right_polyline_trapezoid.dxf"), "Right")
w.canvas.draw_profile(w.left_profile, w.right_profile)
w.canvas.draw()

got = []
w.canvas.point_selected.connect(lambda *a: got.append(a))

# click 4 px away from RIGHT vertex #2 -> should select #2
vx, vy = w.right_profile.points[2]
px, py = w.canvas.ax_right.transData.transform((vx, vy))
w.canvas._on_click(MouseEvent("button_press_event", w.canvas, px + 4, py + 3, button=1))
assert got and got[-1][0] == "right" and got[-1][1] == 2, got
print("picked:", got[-1]); print("info label:", w.info.text())

# click far from any vertex -> no new selection
n = len(got)
cx, cy = w.canvas.ax_left.transData.transform((50, 30))     # middle of the rectangle
w.canvas._on_click(MouseEvent("button_press_event", w.canvas, cx, cy, button=1))
assert len(got) == n, "click in empty space must not select"
print("GUI SMOKE TEST PASSED")
