"""Table of matched coordinate pairs."""
import numpy as np
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QPushButton,
                               QFileDialog, QMessageBox, QAbstractItemView, QLabel)

HEADERS = ["#", "Left X", "Left Y", "Right U", "Right V", "Corner", "Seg"]


class PairsTable(QWidget):
    row_selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.result = None
        lay = QVBoxLayout(self)
        self.caption = QLabel("No matched pairs yet.")
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._on_select)
        self.btn_csv = QPushButton("Export pairs to CSV...")
        self.btn_csv.clicked.connect(self.export_csv)
        lay.addWidget(self.caption); lay.addWidget(self.table); lay.addWidget(self.btn_csv)

    def set_result(self, result):
        self.result = result
        t = self.table
        t.blockSignals(True)
        t.setUpdatesEnabled(False)
        t.setRowCount(0)
        if result is None:
            self.caption.setText("No matched pairs yet.")
        else:
            n = len(result.left)
            self.caption.setText(f"{n} matched pairs  (diamond = matched corner / end point)")
            t.setRowCount(n)
            for i in range(n):
                vals = [str(i), *(f"{v:.4f}" for v in (*result.left[i], *result.right[i])),
                        "\u25C6" if result.is_anchor[i] else "", str(int(result.segment[i]))]
                for c, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter if c < 5 else Qt.AlignCenter)
                    t.setItem(i, c, it)
            t.resizeColumnsToContents()
        t.setUpdatesEnabled(True)
        t.blockSignals(False)

    def _on_select(self):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.row_selected.emit(rows[0].row())

    def export_csv(self):
        if self.result is None:
            QMessageBox.information(self, "Export", "Nothing to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export pairs", "pairs.csv", "CSV (*.csv)")
        if path:
            r = self.result
            data = np.column_stack([np.arange(len(r.left)), r.left, r.right,
                                    r.is_anchor.astype(int), r.segment])
            np.savetxt(path, data, delimiter=",", header="idx,X,Y,U,V,corner,segment",
                       comments="", fmt=["%d", "%.6f", "%.6f", "%.6f", "%.6f", "%d", "%d"])
