"""Machine configuration + toolpath options + validation report (dock panel)."""
import copy
import html
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QFormLayout, QGridLayout,
                               QLabel, QDoubleSpinBox, QComboBox, QCheckBox, QPushButton, QTextEdit,
                               QFileDialog, QMessageBox)
from core.machine_config import MachineConfig
from core.toolpath import ToolpathOptions, FEED_MODES
from core.toolpath_validation import PASS, INFO, WARN, FAIL

COLORS = {PASS: "#1a7f37", INFO: "#555555", WARN: "#b36b00", FAIL: "#c62828"}


def _spin(lo, hi, val, dec=3, step=1.0, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(val)
    s.setKeyboardTracking(False)                    # update on Enter / focus-out
    if suffix:
        s.setSuffix(suffix)
    return s


class MachinePanel(QWidget):
    changed = Signal()
    center_requested = Signal()

    def __init__(self):
        super().__init__()
        self._base = MachineConfig()                # keeps non-GUI settings and extra axes
        b = self._base
        lay = QVBoxLayout(self)

        g = QGroupBox("Machine  (PLACEHOLDER defaults - edit!)"); f = QFormLayout(g)
        self.spin_spacing = _spin(10, 5000, b.tower_spacing_mm, 1, 10, " mm")
        self.spin_spacing.setToolTip("Distance between the left and right tower planes.")
        self.spin_maxfeed = _spin(1, 50000, b.max_feed_mm_min, 0, 50, " mm/min")
        self.spin_maxfeed.setToolTip("Speed limit of each tower.")
        self.spin_res = _spin(0.0001, 5, b.resolution_mm, 4, 0.001, " mm")
        self.spin_angle = _spin(1, 89, b.max_wire_angle_deg, 1, 1, " deg")
        f.addRow("Tower spacing:", self.spin_spacing)
        f.addRow("Max tower feed:", self.spin_maxfeed)
        f.addRow("Resolution:", self.spin_res)
        f.addRow("Max wire angle:", self.spin_angle)
        lay.addWidget(g)

        ga = QGroupBox("Axes: coordinate offset and travel limits (mm)"); grid = QGridLayout(ga)
        for c, h in enumerate(("Axis", "Offset", "Min", "Max")):
            grid.addWidget(QLabel(f"<b>{h}</b>"), 0, c)
        self.axis_spins = {}
        rows = [a for a in b.axes if a.tower and a.kind == "linear"]
        for r, a in enumerate(rows, start=1):
            grid.addWidget(QLabel(f"{a.name}  ({a.tower} {a.role})"), r, 0)
            sp = (_spin(-5000, 5000, a.offset, 3, 1), _spin(-5000, 5000, a.min_pos, 1, 10),
                  _spin(-5000, 5000, a.max_pos, 1, 10))
            self.axis_spins[a.name] = sp
            for c, w in enumerate(sp, start=1):
                grid.addWidget(w, r, c)
        lay.addWidget(ga)

        gt = QGroupBox("Toolpath"); ft = QFormLayout(gt)
        self.spin_feed = _spin(0.1, 50000, 100.0, 1, 10, " mm/min")
        self.cmb_mode = QComboBox()
        for k, v in FEED_MODES.items():
            self.cmb_mode.addItem(v, k)
        self.spin_foam = _spin(0, 5000, 200.0, 1, 10, " mm")
        self.spin_foam.setToolTip("Distance of the foam cutting plane from the LEFT tower.")
        self.chk_close = QCheckBox("Return to start for closed profiles"); self.chk_close.setChecked(True)
        ft.addRow("Feed rate:", self.spin_feed)
        ft.addRow("Feed mode:", self.cmb_mode)
        ft.addRow("Foam position:", self.spin_foam)
        ft.addRow(self.chk_close)
        lay.addWidget(gt)

        row = QHBoxLayout()
        self.btn_center = QPushButton("Center profiles in travel")
        self.btn_gen = QPushButton("Regenerate")
        row.addWidget(self.btn_center); row.addWidget(self.btn_gen)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        self.btn_save = QPushButton("Save config..."); self.btn_load = QPushButton("Load config...")
        row2.addWidget(self.btn_save); row2.addWidget(self.btn_load)
        lay.addLayout(row2)

        self.banner = QLabel("Match both profiles to generate a toolpath.")
        self.banner.setWordWrap(True)
        self.summary = QLabel(""); self.summary.setStyleSheet("font-family: monospace;")
        self.report = QTextEdit(); self.report.setReadOnly(True); self.report.setMinimumHeight(190)
        lay.addWidget(self.banner); lay.addWidget(self.summary); lay.addWidget(self.report)

        spins = [self.spin_spacing, self.spin_maxfeed, self.spin_res, self.spin_angle, self.spin_feed,
                 self.spin_foam] + [w for t in self.axis_spins.values() for w in t]
        for s in spins:
            s.valueChanged.connect(lambda _: self.changed.emit())
        self.cmb_mode.currentIndexChanged.connect(self._mode_changed)
        self.chk_close.toggled.connect(lambda _: self.changed.emit())
        self.btn_gen.clicked.connect(self.changed)
        self.btn_center.clicked.connect(self.center_requested)
        self.btn_save.clicked.connect(self._save)
        self.btn_load.clicked.connect(self._load)
        self._mode_changed()

    # ---- values --------------------------------------------------------------------
    def _mode_changed(self, *_):
        self.spin_foam.setEnabled(self.cmb_mode.currentData() == "foam_plane")
        self.changed.emit()

    def config(self) -> MachineConfig:
        cfg = copy.deepcopy(self._base)
        cfg.tower_spacing_mm = self.spin_spacing.value()
        cfg.max_feed_mm_min = self.spin_maxfeed.value()
        cfg.resolution_mm = self.spin_res.value()
        cfg.max_wire_angle_deg = self.spin_angle.value()
        for name, (off, mn, mx) in self.axis_spins.items():
            a = cfg.axis(name)
            a.offset, a.min_pos, a.max_pos = off.value(), mn.value(), mx.value()
        return cfg

    def options(self) -> ToolpathOptions:
        return ToolpathOptions(feed_mm_min=self.spin_feed.value(), feed_mode=self.cmb_mode.currentData(),
                               foam_position_mm=self.spin_foam.value(), close_loop=self.chk_close.isChecked())

    def _widgets(self):
        return [self.spin_spacing, self.spin_maxfeed, self.spin_res, self.spin_angle] + \
               [w for t in self.axis_spins.values() for w in t]

    def set_config(self, cfg: MachineConfig):
        self._base = copy.deepcopy(cfg)
        for w in self._widgets():
            w.blockSignals(True)
        self.spin_spacing.setValue(cfg.tower_spacing_mm); self.spin_maxfeed.setValue(cfg.max_feed_mm_min)
        self.spin_res.setValue(cfg.resolution_mm); self.spin_angle.setValue(cfg.max_wire_angle_deg)
        for name, (off, mn, mx) in self.axis_spins.items():
            a = cfg.axis(name)
            off.setValue(a.offset); mn.setValue(a.min_pos); mx.setValue(a.max_pos)
        for w in self._widgets():
            w.blockSignals(False)
        self.changed.emit()

    def set_offsets(self, offsets: dict):
        for name, v in offsets.items():
            sp = self.axis_spins[name][0]
            sp.blockSignals(True); sp.setValue(v); sp.blockSignals(False)
        self.changed.emit()

    # ---- display ---------------------------------------------------------------------
    def set_report(self, tp, report, error=None):
        def banner(text, color):
            self.banner.setText(text)
            self.banner.setStyleSheet(f"background:{color}; color:white; padding:6px; font-weight:bold;")
        if error:
            banner("Toolpath not generated: " + error, COLORS[FAIL])
            self.summary.setText(""); self.report.setHtml("")
            return
        if tp is None or report is None:
            self.banner.setStyleSheet("background:#f4f4f4; padding:6px;")
            self.banner.setText("Match both profiles to generate a toolpath.")
            self.summary.setText(""); self.report.setHtml("")
            return
        nf, nw = report.count(FAIL), report.count(WARN)
        if nf:
            banner(f"NOT VALID - {nf} failure(s). G-code generation blocked.", COLORS[FAIL])
        elif nw:
            banner(f"Valid with {nw} warning(s) - review before G-code.", COLORS[WARN])
        else:
            banner("Toolpath valid - ready for G-code (Milestone 4).", COLORS[PASS])
        self.summary.setText(tp.summary())
        self.report.setHtml("<br>".join(
            f"<span style='color:{COLORS[c.status]}'><b>[{c.status}]</b></span> "
            f"<b>{html.escape(c.name)}</b>: {html.escape(c.message)}" for c in report.checks))

    # ---- persistence --------------------------------------------------------------------
    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save machine config", "machine.json", "JSON (*.json)")
        if path:
            self.config().save(path)

    def _load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load machine config", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.set_config(MachineConfig.load(path))
        except Exception as e:
            QMessageBox.critical(self, "Load error", f"{type(e).__name__}: {e}")
