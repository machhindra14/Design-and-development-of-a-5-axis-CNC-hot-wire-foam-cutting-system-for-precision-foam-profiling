"""Table of toolpath waypoints (machine coordinates) with per-segment data."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QLabel,
                               QAbstractItemView, QPushButton, QFileDialog)
import numpy as np


class ToolpathTable(QWidget):
    def __init__(self):
        super().__init__()
        self.tp = None
        lay = QVBoxLayout(self)
        self.caption = QLabel("No toolpath yet.")
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.btn_csv = QPushButton("Export waypoints to CSV...")
        self.btn_csv.clicked.connect(self.export_csv)
        lay.addWidget(self.caption); lay.addWidget(self.table); lay.addWidget(self.btn_csv)

    def set_toolpath(self, tp):
        self.tp = tp
        t = self.table
        t.setUpdatesEnabled(False)
        t.setRowCount(0)
        if tp is None:
            t.setColumnCount(0)
            self.caption.setText("No toolpath yet.")
            t.setUpdatesEnabled(True)
            return
        heads = ["#"] + list(tp.axes) + ["Left seg mm", "Right seg mm", "Left v", "Right v", "Time s"]
        t.setColumnCount(len(heads)); t.setHorizontalHeaderLabels(heads)
        n = tp.n_points
        self.caption.setText(f"{n} waypoints  |  left {tp.total_left:.1f} mm  right {tp.total_right:.1f} mm  "
                             f"time {tp.total_time_s / 60:.2f} min   (segment columns: move arriving at the row)")
        t.setRowCount(n)
        for i in range(n):
            seg = ["-"] * 5 if i == 0 else [f"{tp.left_len[i-1]:.4f}", f"{tp.right_len[i-1]:.4f}",
                                            f"{tp.v_left[i-1]:.1f}", f"{tp.v_right[i-1]:.1f}",
                                            f"{tp.duration[i-1]:.4f}"]
            vals = [str(i)] + [f"{v:.4f}" for v in tp.positions[i]] + seg
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(i, c, it)
        t.resizeColumnsToContents()
        t.setUpdatesEnabled(True)

    def select_row(self, k):
        if self.tp is not None and 0 <= k < self.table.rowCount():
            self.table.selectRow(k)

    def export_csv(self):
        tp = self.tp
        if tp is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export waypoints", "toolpath.csv", "CSV (*.csv)")
        if path:
            z = np.zeros(1)
            seg = np.column_stack([np.concatenate([z, tp.left_len]), np.concatenate([z, tp.right_len]),
                                   np.concatenate([z, tp.v_left]), np.concatenate([z, tp.v_right]),
                                   np.concatenate([z, tp.duration])])
            data = np.column_stack([np.arange(tp.n_points), tp.positions, seg])
            np.savetxt(path, data, delimiter=",", comments="", fmt="%.6f",
                       header="idx," + ",".join(tp.axes) + ",left_seg_mm,right_seg_mm,left_v_mm_min,right_v_mm_min,dt_s")
