"""Toolpath visualisation: left tower | right tower | 3-D wire view | tower speeds."""
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401  (registers the 3-D projection)


class ToolpathCanvas(FigureCanvasQTAgg):
    def __init__(self, parent=None):
        self.fig = Figure(figsize=(11, 7), constrained_layout=True)
        super().__init__(self.fig)
        gs = self.fig.add_gridspec(2, 2, height_ratios=[1.6, 1])
        self.ax_l = self.fig.add_subplot(gs[0, 0])
        self.ax_r = self.fig.add_subplot(gs[0, 1])
        self.ax3 = self.fig.add_subplot(gs[1, 0], projection="3d")
        self.ax_s = self.fig.add_subplot(gs[1, 1])
        self.setParent(parent)
        self.tp = None
        self._hl = []
        self.draw_toolpath(None)

    # ---- helpers -------------------------------------------------------------------
    def _tower(self, ax, xs, ys, xs_spec, ys_spec, color, title):
        ax.clear()
        ax.set_title(title, fontsize=9)
        ax.add_patch(Rectangle((xs_spec.min_pos, ys_spec.min_pos),
                               xs_spec.max_pos - xs_spec.min_pos, ys_spec.max_pos - ys_spec.min_pos,
                               fill=False, ls="--", ec="gray", lw=1.2, label="travel limits"))
        ax.plot(xs, ys, "-", color=color, lw=1.5)
        ax.plot(xs[0], ys[0], "go", ms=7, label="start")
        if len(xs) > 3:
            ax.annotate("", xy=(xs[3], ys[3]), xytext=(xs[0], ys[0]),
                        arrowprops=dict(arrowstyle="->", color="green", lw=2))
        out = ((xs < xs_spec.min_pos - 1e-9) | (xs > xs_spec.max_pos + 1e-9) |
               (ys < ys_spec.min_pos - 1e-9) | (ys > ys_spec.max_pos + 1e-9))
        if out.any():
            ax.plot(xs[out], ys[out], "rx", ms=6, label="outside limits")
        ax.set_aspect("equal", adjustable="datalim")
        ax.autoscale_view()
        ax.grid(True, alpha=0.3)
        ax.set_xlabel(f"{xs_spec.name} (mm)", fontsize=8); ax.set_ylabel(f"{ys_spec.name} (mm)", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.legend(loc="upper right", fontsize=6, framealpha=0.5)

    def draw_toolpath(self, tp):
        self.tp = tp
        self._hl = []
        if tp is None:
            for ax, t in ((self.ax_l, "LEFT tower  X-Y"), (self.ax_r, "RIGHT tower  U-V"),
                          (self.ax_s, "Tower speeds")):
                ax.clear(); ax.set_title(t, fontsize=9)
                ax.text(0.5, 0.5, "No toolpath", ha="center", va="center", transform=ax.transAxes, color="gray")
            self.ax3.clear(); self.ax3.set_title("Wire view", fontsize=9)
            self.draw_idle()
            return
        m = tp.machine
        hl, hr = m.tower_axes("left"), m.tower_axes("right")
        X, Y, U, V = (tp.col(a.name) for a in hl + hr)
        self._tower(self.ax_l, X, Y, hl[0], hl[1], "tab:blue", "LEFT tower  X-Y")
        self._tower(self.ax_r, U, V, hr[0], hr[1], "tab:red", "RIGHT tower  U-V")

        # 3-D ruled-surface view: Z = tower axis (0 at left tower, D at right tower)
        ax = self.ax3; ax.clear()
        D, M = m.tower_spacing_mm, len(X)
        for k in range(0, M, max(1, M // 60)):
            ax.plot([0, D], [X[k], U[k]], [Y[k], V[k]], color="0.6", lw=0.4)
        ax.plot(np.zeros(M), X, Y, color="tab:blue", lw=1.6)
        ax.plot(np.full(M, D), U, V, color="tab:red", lw=1.6)
        rh = max(np.ptp(np.r_[X, U]), 1.0); rv = max(np.ptp(np.r_[Y, V]), 1.0)
        zdim = min(D, 2.5 * max(rh, rv))
        ax.set_box_aspect((zdim, rh, rv))
        ax.set_title("Wire view" + ("  (Z compressed)" if zdim < D else ""), fontsize=9)
        ax.set_xlabel("Z", fontsize=7); ax.set_ylabel("X / U", fontsize=7); ax.set_zlabel("Y / V", fontsize=7)
        ax.tick_params(labelsize=6)

        # speeds
        s = self.ax_s; s.clear()
        seg = np.arange(1, M)
        s.plot(seg, tp.v_left, color="tab:blue", label="left tower")
        s.plot(seg, tp.v_right, color="tab:red", label="right tower")
        s.axhline(tp.options.feed_mm_min, color="gray", ls="--", label="feed rate")
        s.axhline(m.max_feed_mm_min, color="k", ls=":", label="machine max")
        if tp.clamped.any():
            s.plot(seg[tp.clamped], np.maximum(tp.v_left, tp.v_right)[tp.clamped], "rx", ms=4, label="limited")
        s.set_title("Tower speeds", fontsize=9)
        s.set_xlabel("segment (arriving at waypoint #)", fontsize=8); s.set_ylabel("mm/min", fontsize=8)
        s.tick_params(labelsize=7)
        s.grid(True, alpha=0.3); s.legend(fontsize=6, framealpha=0.5, loc="center right")
        self.set_index(0)

    def set_index(self, k: int):
        """Highlight waypoint k on all views (towers, wire, speed plot)."""
        for a in self._hl:
            try:
                a.remove()
            except (ValueError, NotImplementedError):
                pass
        self._hl = []
        tp = self.tp
        if tp is None:
            self.draw_idle(); return
        k = int(np.clip(k, 0, tp.n_points - 1))
        hl, hr = tp.machine.tower_axes("left"), tp.machine.tower_axes("right")
        x, y, u, v = (float(tp.col(a.name)[k]) for a in hl + hr)
        self._hl.append(self.ax_l.plot(x, y, "o", ms=11, mfc="none", mec="magenta", mew=2.5, zorder=6)[0])
        self._hl.append(self.ax_r.plot(u, v, "o", ms=11, mfc="none", mec="magenta", mew=2.5, zorder=6)[0])
        D = tp.machine.tower_spacing_mm
        self._hl.append(self.ax3.plot([0, D], [x, u], [y, v], color="magenta", lw=2.5)[0])
        self._hl.append(self.ax_s.axvline(max(k, 1), color="magenta", lw=1.5))
        self.draw_idle()
