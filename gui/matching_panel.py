"""Controls for profile processing + matching (right-hand dock)."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QGroupBox, QFormLayout, QCheckBox, QComboBox,
                               QLabel, QPushButton, QSpinBox, QDoubleSpinBox)
from core.profile_processing import ProcessOptions, START_RULES
from core.matching import MatchOptions


class SideControls(QGroupBox):
    changed = Signal()
    use_pick = Signal()

    def __init__(self, title: str):
        super().__init__(title)
        self.vertex = None
        form = QFormLayout(self)
        self.chk_norm = QCheckBox("Normalize direction"); self.chk_norm.setChecked(True)
        self.chk_norm.setToolTip("Closed profile: counter-clockwise. Open profile: lower-X end first.")
        self.chk_rev = QCheckBox("Reverse direction")
        self.cmb_start = QComboBox()
        for key, label in START_RULES.items():
            self.cmb_start.addItem(label, key)
        self.cmb_start.setCurrentIndex(list(START_RULES).index("min_x"))
        self.lbl_vertex = QLabel("selected vertex: none")
        self.btn_pick = QPushButton("Use clicked point as start")
        self.btn_pick.setToolTip("First click a vertex on this profile in the plot, then press this.")
        form.addRow(self.chk_norm); form.addRow(self.chk_rev)
        form.addRow("Start point:", self.cmb_start)
        form.addRow(self.lbl_vertex); form.addRow(self.btn_pick)
        self.chk_norm.toggled.connect(self.changed); self.chk_rev.toggled.connect(self.changed)
        self.cmb_start.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.btn_pick.clicked.connect(self.use_pick)

    def options(self) -> ProcessOptions:
        return ProcessOptions(normalize_direction=self.chk_norm.isChecked(),
                              reverse=self.chk_rev.isChecked(),
                              start_rule=self.cmb_start.currentData(),
                              start_vertex=self.vertex)

    def set_vertex(self, original_index: int):
        self.vertex = original_index
        self.lbl_vertex.setText(f"selected vertex: #{original_index} (original DXF index)")
        self.cmb_start.blockSignals(True)
        self.cmb_start.setCurrentIndex(list(START_RULES).index("vertex"))
        self.cmb_start.blockSignals(False)
        self.changed.emit()

    def reset(self):
        for w in (self.chk_norm, self.chk_rev, self.cmb_start):
            w.blockSignals(True)
        self.chk_norm.setChecked(True); self.chk_rev.setChecked(False)
        self.cmb_start.setCurrentIndex(list(START_RULES).index("min_x"))
        for w in (self.chk_norm, self.chk_rev, self.cmb_start):
            w.blockSignals(False)
        self.vertex = None
        self.lbl_vertex.setText("selected vertex: none")

    def set_open_mode(self, is_open: bool):
        for w in (self.cmb_start, self.btn_pick):
            w.setEnabled(not is_open)
        if is_open:
            self.lbl_vertex.setText("open profile: starts at an end point")


class MatchingPanel(QWidget):
    changed = Signal()
    auto_align = Signal()
    use_pick = Signal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        self.left = SideControls("LEFT profile (X-Y)")
        self.right = SideControls("RIGHT profile (U-V)")
        lay.addWidget(self.left); lay.addWidget(self.right)

        g = QGroupBox("Matching"); f = QFormLayout(g)
        self.spin_n = QSpinBox(); self.spin_n.setRange(10, 5000); self.spin_n.setValue(200)
        self.spin_n.setKeyboardTracking(False)          # update on Enter / focus-out, not each digit
        self.cmb_method = QComboBox()
        self.cmb_method.addItem("Corner-aware (recommended)", "corner")
        self.cmb_method.addItem("Plain arc length", "arclength")
        self.spin_angle = QDoubleSpinBox(); self.spin_angle.setRange(5, 120); self.spin_angle.setValue(35)
        self.spin_angle.setSuffix(" deg"); self.spin_angle.setKeyboardTracking(False)
        self.spin_angle.setToolTip("Turning angle above which a vertex counts as a sharp corner.")
        self.btn_auto = QPushButton("Auto-align RIGHT start to LEFT")
        f.addRow("Number of points:", self.spin_n)
        f.addRow("Method:", self.cmb_method)
        f.addRow("Corner angle:", self.spin_angle)
        f.addRow(self.btn_auto)
        lay.addWidget(g)

        self.status = QLabel("Load both profiles to compute matching.")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("background:#f4f4f4; padding:6px; font-family:monospace;")
        lay.addWidget(self.status); lay.addStretch()

        for sig in (self.left.changed, self.right.changed):
            sig.connect(self.changed)
        self.spin_n.valueChanged.connect(lambda _: self.changed.emit())
        self.spin_angle.valueChanged.connect(lambda _: self.changed.emit())
        self.cmb_method.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.btn_auto.clicked.connect(self.auto_align)
        self.left.use_pick.connect(lambda: self.use_pick.emit("left"))
        self.right.use_pick.connect(lambda: self.use_pick.emit("right"))

    def match_options(self) -> MatchOptions:
        return MatchOptions(n_points=self.spin_n.value(), method=self.cmb_method.currentData(),
                            corner_angle_deg=self.spin_angle.value())

    def reset_side(self, side: str):
        getattr(self, side).reset()

    def set_status(self, text: str):
        self.status.setText(text)
