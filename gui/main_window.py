from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QDockWidget,
                               QPushButton, QPlainTextEdit, QFileDialog, QMessageBox, QTabWidget,
                               QSlider, QScrollArea)
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT
from core.dxf_importer import import_dxf, DxfImportError
from core.profile_processing import process_profile
from core.matching import match_profiles, suggest_right_start, MatchError
from gui.plot_canvas import ProfileCanvas
from gui.matching_panel import MatchingPanel
from gui.pairs_table import PairsTable
from core.toolpath import build_toolpath, suggest_centering_offsets, ToolpathError
from core.toolpath_validation import validate_toolpath
from gui.machine_panel import MachinePanel
from gui.toolpath_canvas import ToolpathCanvas
from gui.toolpath_table import ToolpathTable

AXES = {"left": ("X", "Y"), "right": ("U", "V")}      # labels only; real G-code letters come later


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hot-Wire CAM  -  4-Axis (XYUV)")
        self.resize(1600, 900)
        self.left_profile = None          # as imported from DXF (never modified)
        self.right_profile = None
        self.left_proc = None             # ProcessedProfile (direction / start applied)
        self.right_proc = None
        self.match_result = None
        self.toolpath = None             # Milestone 3
        self.validation = None
        self._last_pick = None            # (side, ORIGINAL vertex index)

        central = QWidget(); self.setCentralWidget(central)
        root = QVBoxLayout(central)

        row = QHBoxLayout()
        self.btn_left = QPushButton("Load LEFT DXF (XY)")
        self.btn_right = QPushButton("Load RIGHT DXF (UV)")
        self.btn_left.clicked.connect(lambda: self.load("left"))
        self.btn_right.clicked.connect(lambda: self.load("right"))
        row.addWidget(self.btn_left); row.addWidget(self.btn_right); row.addStretch()
        root.addLayout(row)

        self.tabs = QTabWidget()
        page1 = QWidget(); l1 = QVBoxLayout(page1)
        self.canvas = ProfileCanvas()
        self.toolbar = NavigationToolbar2QT(self.canvas, self)   # zoom / pan / home
        l1.addWidget(self.toolbar)
        l1.addWidget(self.canvas, stretch=4)
        self.info = QLabel("Click near a profile vertex to inspect it.")
        self.info.setStyleSheet("font-family: monospace; padding: 4px; background: #f4f4f4;")
        l1.addWidget(self.info)
        self.tabs.addTab(page1, "Profiles && matching")

        page2 = QWidget(); l2 = QVBoxLayout(page2)
        self.tp_canvas = ToolpathCanvas()
        l2.addWidget(NavigationToolbar2QT(self.tp_canvas, self))
        l2.addWidget(self.tp_canvas, stretch=4)
        srow = QHBoxLayout()
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 0)
        self.slider_label = QLabel("Waypoint: -")
        self.slider_label.setStyleSheet("font-family: monospace;")
        srow.addWidget(QLabel("Scrub:")); srow.addWidget(self.slider, stretch=1); srow.addWidget(self.slider_label)
        l2.addLayout(srow)
        self.tabs.addTab(page2, "Toolpath")
        root.addWidget(self.tabs, stretch=4)

        self.log = QPlainTextEdit(); self.log.setReadOnly(True)
        self.log.setMaximumHeight(130)
        root.addWidget(self.log, stretch=1)

        # --- Milestone 2 docks -------------------------------------------------
        self.panel = MatchingPanel()
        self.dock_match = d1 = QDockWidget("Profile processing & matching", self); d1.setWidget(self.panel)
        self.table = PairsTable()
        self.dock_pairs = d2 = QDockWidget("Coordinate pairs", self); d2.setWidget(self.table)
        self.addDockWidget(Qt.RightDockWidgetArea, d1)
        self.addDockWidget(Qt.RightDockWidgetArea, d2)
        self.resizeDocks([d1, d2], [430, 420], Qt.Vertical)

        # Milestone 3 docks share the same screen area as tabs
        self.machine_panel = MachinePanel()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(self.machine_panel)
        self.dock_machine = d3 = QDockWidget("Machine && toolpath", self); d3.setWidget(scroll)
        self.tp_table = ToolpathTable()
        self.dock_tpdata = d4 = QDockWidget("Toolpath data", self); d4.setWidget(self.tp_table)
        self.addDockWidget(Qt.RightDockWidgetArea, d3)
        self.addDockWidget(Qt.RightDockWidgetArea, d4)
        self.tabifyDockWidget(d1, d3)
        self.tabifyDockWidget(d2, d4)
        d1.raise_(); d2.raise_()

        self.canvas.point_selected.connect(self.on_point_selected)
        self.canvas.cursor_moved.connect(self.on_cursor_moved)
        self.panel.changed.connect(self.update_pipeline)
        self.panel.auto_align.connect(self.on_auto_align)
        self.panel.use_pick.connect(self.on_use_pick)
        self.table.row_selected.connect(self.canvas.highlight_pair)
        self.machine_panel.changed.connect(self.update_toolpath)
        self.machine_panel.center_requested.connect(self.on_center_offsets)
        self.slider.valueChanged.connect(self.on_slider)
        self.tabs.currentChanged.connect(self.on_tab_changed)      # docks follow the visible tab
        self.say("Ready. Load the left and right DXF profiles.")

    def say(self, text: str):
        self.log.appendPlainText(text)

    def on_cursor_moved(self, side, x, y):
        a, b = AXES[side]
        self.statusBar().showMessage(f"{side.upper()}  {a} = {x:8.3f} mm   {b} = {y:8.3f} mm")

    def on_point_selected(self, side, index, x, y, s):
        a, b = AXES[side]
        proc = self.left_proc if side == "left" else self.right_proc
        prof = proc.profile if proc else (self.left_profile if side == "left" else self.right_profile)
        extra = ""
        if proc is not None:                                   # remember the ORIGINAL vertex id
            orig = int(proc.index_map[index])
            self._last_pick = (side, orig)
            extra = f"   (DXF vertex #{orig})"
        self.info.setText(f"{side.upper()} point #{index}/{len(prof.points) - 1}   {a} = {x:.3f}   "
                          f"{b} = {y:.3f}   distance from start = {s:.3f} mm{extra}")

    def load(self, side: str):
        path, _ = QFileDialog.getOpenFileName(self, f"Open {side} DXF", "", "DXF files (*.dxf)")
        if not path:
            return
        try:
            prof = import_dxf(path, name=side.capitalize())
        except DxfImportError as e:
            self.say(f"ERROR ({side}): {e}")
            QMessageBox.critical(self, "Import error", str(e))
            return                                  # keep any previously loaded profile
        except Exception as e:                      # last-resort guard: never crash the GUI
            self.say(f"UNEXPECTED ERROR ({side}): {type(e).__name__}: {e}")
            QMessageBox.critical(self, "Unexpected error", f"{type(e).__name__}: {e}")
            return
        if side == "left":
            self.left_profile = prof
        else:
            self.right_profile = prof
        self.say(prof.summary())
        self.say("  entities: " + ", ".join(f"{n} {t}" for t, n in prof.entity_counts.items()))
        for w in prof.warnings:
            self.say(f"  WARNING: {w}")
        if self._last_pick and self._last_pick[0] == side:
            self._last_pick = None
        self.panel.reset_side(side)
        self.update_pipeline()
        self.info.setText("Click near a profile vertex to inspect it.")

    # ---- Milestone 2: processing + matching -------------------------------------
    def update_pipeline(self):
        """Re-run direction/start processing and matching with the current panel settings."""
        try:
            for side in ("left", "right"):
                raw = getattr(self, f"{side}_profile")
                ctl = getattr(self.panel, side)
                if raw is None:
                    setattr(self, f"{side}_proc", None)
                    continue
                ctl.set_open_mode(not raw.closed)
                setattr(self, f"{side}_proc", process_profile(raw, ctl.options()))

            self.match_result = None
            status = "Load both profiles to compute matching."
            if self.left_proc and self.right_proc:
                try:
                    self.match_result = match_profiles(self.left_proc.profile, self.right_proc.profile,
                                                       self.panel.match_options())
                    status = self.match_result.summary()
                    for w in self.match_result.warnings:
                        self.say(f"MATCH WARNING: {w}")
                except MatchError as e:
                    status = f"MATCH ERROR: {e}"
                    self.say(status)
            notes = [f"{s}: {n}" for s in ("left", "right")
                     for n in (getattr(self, f"{s}_proc").notes if getattr(self, f"{s}_proc") else [])]
            if notes:
                status += "\n" + "\n".join(notes)
            self.panel.set_status(status)

            self.canvas.set_match(self.match_result)
            self.canvas.draw_profile(self.left_proc.profile if self.left_proc else None,
                                     self.right_proc.profile if self.right_proc else None)
            self.table.set_result(self.match_result)
            self.update_toolpath()
        except Exception as e:                      # never let a processing bug kill the GUI
            self.say(f"PROCESSING ERROR: {type(e).__name__}: {e}")
            self.panel.set_status(f"PROCESSING ERROR: {type(e).__name__}: {e}")

    def on_use_pick(self, side: str):
        raw = self.left_profile if side == "left" else self.right_profile
        if raw is None:
            self.say(f"Load the {side} DXF first."); return
        if not raw.closed:
            self.say("Start point selection only applies to closed profiles."); return
        if self._last_pick is None or self._last_pick[0] != side:
            self.say(f"First click a vertex on the {side.upper()} profile, then press the button."); return
        getattr(self.panel, side).set_vertex(self._last_pick[1])

    def on_auto_align(self):
        if not (self.left_proc and self.right_proc):
            self.say("Load both profiles first."); return
        idx, msg = suggest_right_start(self.left_proc.profile, self.right_proc.profile,
                                       self.panel.spin_angle.value())
        self.say("Auto-align: " + msg)
        if idx is not None:
            self.panel.right.set_vertex(int(self.right_proc.index_map[idx]))
        else:
            QMessageBox.information(self, "Auto-align", msg)

    # ---- Milestone 3: synchronized toolpath -----------------------------------------------
    def update_toolpath(self):
        """Rebuild + validate the XYUV toolpath from the current match and machine settings."""
        self.toolpath, self.validation, error = None, None, None
        if self.match_result is not None:
            try:
                self.toolpath = build_toolpath(self.match_result, self.machine_panel.config(),
                                               self.machine_panel.options())
                self.validation = validate_toolpath(self.toolpath)
                for c in self.validation.checks:
                    if c.status in ("WARN", "FAIL"):
                        self.say(f"TOOLPATH {c.status} - {c.name}: {c.message}")
            except ToolpathError as e:
                error = str(e)
                self.say(f"TOOLPATH ERROR: {e}")
            except Exception as e:                  # never let a toolpath bug kill the GUI
                error = f"{type(e).__name__}: {e}"
                self.say(f"TOOLPATH UNEXPECTED ERROR: {error}")
        self.machine_panel.set_report(self.toolpath, self.validation, error)
        self.tp_canvas.draw_toolpath(self.toolpath)
        self.tp_table.set_toolpath(self.toolpath)
        n = self.toolpath.n_points if self.toolpath else 0
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, n - 1))
        self.slider.setValue(min(self.slider.value(), max(0, n - 1)))
        self.slider.blockSignals(False)
        self.on_slider(self.slider.value())

    def on_tab_changed(self, i: int):
        for dock in ((self.dock_machine, self.dock_tpdata) if i == 1 else (self.dock_match, self.dock_pairs)):
            dock.raise_()

    @property
    def toolpath_ready(self) -> bool:
        """True when a toolpath exists and validation found no FAIL (gate for Milestone 4)."""
        return self.toolpath is not None and self.validation is not None and self.validation.can_generate

    def on_slider(self, k: int):
        tp = self.toolpath
        if tp is None:
            self.slider_label.setText("Waypoint: -")
            self.tp_canvas.set_index(0)
            return
        vals = "  ".join(f"{a}={tp.positions[k, i]:8.3f}" for i, a in enumerate(tp.axes))
        self.slider_label.setText(f"#{k}/{tp.n_points - 1}  {vals}")
        self.tp_canvas.set_index(k)
        self.tp_table.select_row(k)

    def on_center_offsets(self):
        if self.match_result is None:
            self.say("Match both profiles first."); return
        off = suggest_centering_offsets(self.match_result,
                                                                    self.machine_panel.config())
        self.machine_panel.set_offsets(off)
        self.say("Offsets set to centre the profiles in the travel: " +
                 ", ".join(f"{k} {v:+.2f}" for k, v in off.items()))
