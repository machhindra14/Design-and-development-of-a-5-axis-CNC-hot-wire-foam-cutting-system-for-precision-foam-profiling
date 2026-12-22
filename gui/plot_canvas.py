"""Matplotlib canvas embedded in Qt: left profile | right profile.

Features: pan/zoom (via toolbar), live cursor coordinates, click-to-select
nearest profile vertex.
"""
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal

PICK_RADIUS_PX = 15


class ProfileCanvas(FigureCanvasQTAgg):
    # side ("left"/"right"), vertex index, x, y, distance along outline from start
    point_selected = Signal(str, int, float, float, float)
    cursor_moved = Signal(str, float, float)        # side, x, y (mm)

    def __init__(self, parent=None):
        self.fig = Figure(figsize=(10, 5), tight_layout=True)
        super().__init__(self.fig)
        self.ax_left = self.fig.add_subplot(1, 2, 1)
        self.ax_right = self.fig.add_subplot(1, 2, 2)
        self.setParent(parent)
        self._profiles = {"left": None, "right": None}
        self._sel_artists = []
        self._match = None
        self._pair_artists = []
        self.draw_profile(None, None)
        self.mpl_connect("button_press_event", self._on_click)
        self.mpl_connect("motion_notify_event", self._on_move)

    # ---- drawing (unchanged logic from Week 1) ----------------------------
    def _draw_one(self, ax, profile, title, color):
        ax.clear()
        ax.set_title(title)
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(True, alpha=0.3)
        ax.set_xlabel("mm"); ax.set_ylabel("mm")
        if profile is None:
            ax.text(0.5, 0.5, "No DXF loaded", ha="center", va="center",
                    transform=ax.transAxes, color="gray")
            return
        pts = profile.points
        if profile.closed:
            pts = np.vstack([pts, pts[:1]])
        ax.plot(pts[:, 0], pts[:, 1], "-", color=color, lw=1.5)
        ax.plot(*profile.points[0], "go", ms=8, label="start")
        if len(profile.points) > 1:
            p0, p1 = profile.points[0], profile.points[min(3, len(profile.points) - 1)]
            ax.annotate("", xy=p1, xytext=p0,
                        arrowprops=dict(arrowstyle="->", color="green", lw=2))
        ax.legend(loc="best", fontsize=7, framealpha=0.5)

    def draw_profile(self, left, right):
        self._profiles = {"left": left, "right": right}
        self._sel_artists = []                      # ax.clear() removes old markers
        self._pair_artists = []
        self._draw_one(self.ax_left, left, "LEFT tower profile (X-Y)", "tab:blue")
        self._draw_one(self.ax_right, right, "RIGHT tower profile (U-V)", "tab:red")
        self._draw_match_overlay()
        self.draw_idle()

    # ---- matched points overlay (Milestone 2) ------------------------------
    def set_match(self, result):
        """Store the match result; it is drawn on the next draw_profile() call."""
        self._match = result

    def _draw_match_overlay(self):
        m = self._match
        if m is None or self._profiles["left"] is None or self._profiles["right"] is None:
            return
        n = len(m.left)
        step = max(1, n // 12)
        for ax, pts in ((self.ax_left, m.left), (self.ax_right, m.right)):
            # same index -> same colour on both profiles
            ax.scatter(pts[:, 0], pts[:, 1], c=np.arange(n), cmap="turbo", s=14, zorder=3)
            a = m.is_anchor
            ax.scatter(pts[a, 0], pts[a, 1], marker="D", s=70, facecolors="none",
                       edgecolors="black", linewidths=1.5, zorder=4, label="matched corner / end")
            for i in range(0, n, step):
                ax.annotate(str(i), pts[i], xytext=(4, 4), textcoords="offset points", fontsize=7)
            ax.legend(loc="best", fontsize=7, framealpha=0.5)

    def highlight_pair(self, i: int):
        """Ring the i-th matched pair on both profiles."""
        for a in self._pair_artists:
            try:
                a.remove()
            except (ValueError, NotImplementedError):
                pass
        self._pair_artists = []
        m = self._match
        if m is None or not (0 <= i < len(m.left)):
            self.draw_idle(); return
        for ax, pts in ((self.ax_left, m.left), (self.ax_right, m.right)):
            ring, = ax.plot(*pts[i], "o", ms=14, mfc="none", mec="magenta", mew=2.5, zorder=6)
            self._pair_artists.append(ring)
        self.draw_idle()

    # ---- interaction ------------------------------------------------------
    def _side_of(self, ax):
        return "left" if ax is self.ax_left else "right" if ax is self.ax_right else None

    def _on_move(self, event):
        side = self._side_of(event.inaxes)
        if side and event.xdata is not None:
            self.cursor_moved.emit(side, float(event.xdata), float(event.ydata))

    def _on_click(self, event):
        if event.button != 1:
            return
        tb = getattr(self, "toolbar", None)
        if tb is not None and tb.mode != "":        # zoom/pan tool active -> don't pick
            return
        side = self._side_of(event.inaxes)
        prof = self._profiles.get(side) if side else None
        if prof is None:
            return
        # Nearest vertex measured in SCREEN pixels, so picking feels the same at any zoom.
        px = event.inaxes.transData.transform(prof.points)
        d = np.hypot(px[:, 0] - event.x, px[:, 1] - event.y)
        i = int(d.argmin())
        if d[i] <= PICK_RADIUS_PX:
            self.select_point(side, i)

    def select_point(self, side: str, index: int):
        prof = self._profiles[side]
        ax = self.ax_left if side == "left" else self.ax_right
        for a in self._sel_artists:
            try:
                a.remove()
            except (ValueError, NotImplementedError):
                pass
        self._sel_artists = []
        x, y = prof.points[index]
        s = float(prof.cumulative_length()[index])
        mk, = ax.plot(x, y, "o", ms=11, mfc="none", mec="black", mew=2)
        tx = ax.annotate(f"#{index}\n({x:.3f}, {y:.3f})", (x, y), xytext=(12, 12),
                         textcoords="offset points",
                         bbox=dict(boxstyle="round", fc="lightyellow", ec="gray"))
        self._sel_artists = [mk, tx]
        self.draw_idle()
        self.point_selected.emit(side, index, float(x), float(y), s)
