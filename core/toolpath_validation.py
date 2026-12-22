"""Pre-G-code validation of a Toolpath. G-code may only be generated if there is no FAIL."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np

from .toolpath import Toolpath

PASS, INFO, WARN, FAIL = "PASS", "INFO", "WARN", "FAIL"


@dataclass
class Check:
    name: str
    status: str
    message: str


@dataclass
class ValidationReport:
    checks: list = field(default_factory=list)

    def add(self, name, status, message):
        self.checks.append(Check(name, status, message))

    def count(self, status) -> int:
        return sum(1 for c in self.checks if c.status == status)

    @property
    def can_generate(self) -> bool:
        return self.count(FAIL) == 0

    def text(self) -> str:
        return "\n".join(f"[{c.status}] {c.name}: {c.message}" for c in self.checks)


def _first(idx, n=5):
    return ", ".join(f"#{int(i)}" for i in idx[:n]) + (" ..." if len(idx) > n else "")


def validate_toolpath(tp: Toolpath) -> ValidationReport:
    rep = ValidationReport()
    m, P, opt = tp.machine, tp.positions, tp.options

    # 1 integrity ----------------------------------------------------------------------
    if P.ndim != 2 or len(P) < 2 or not np.all(np.isfinite(P)):
        rep.add("Data integrity", FAIL, "Toolpath is empty or contains NaN/inf values.")
        return rep
    rep.add("Data integrity", PASS,
            f"{len(P)} waypoints, {len(P) - 1} segments, axes {'/'.join(tp.axes)}.")

    # 2 feed ----------------------------------------------------------------------------
    if opt.feed_mm_min <= 0:
        rep.add("Feed rate", FAIL, "Feed rate must be positive.")
    elif opt.feed_mm_min > m.max_feed_mm_min:
        rep.add("Feed rate", WARN, f"Requested {opt.feed_mm_min:.1f} mm/min exceeds the machine limit "
                f"{m.max_feed_mm_min:.1f}; tower speeds are limited.")
    else:
        rep.add("Feed rate", PASS, f"{opt.feed_mm_min:.1f} mm/min ({opt.feed_mode}).")
    nc = int(tp.clamped.sum())
    if nc:
        rep.add("Speed limiting", WARN, f"{nc} of {len(tp.duration)} segments were slowed because a tower "
                f"would exceed {m.max_feed_mm_min:.0f} mm/min.")

    # 3 travel limits ---------------------------------------------------------------------
    bad, margin = [], (np.inf, "")
    for j, name in enumerate(tp.axes):
        spec, col = m.axis(name), P[:, j]
        over = np.maximum(spec.min_pos - col, col - spec.max_pos)
        n_bad = int((over > 1e-9).sum())
        if n_bad:
            first = int(np.argmax(over > 1e-9))
            bad.append(f"{name}: {n_bad} point(s) outside [{spec.min_pos:g}, {spec.max_pos:g}], "
                       f"worst {over.max():.3f} mm, first at #{first}")
        else:
            mg = float(min(col.min() - spec.min_pos, spec.max_pos - col.max()))
            if mg < margin[0]:
                margin = (mg, name)
    if bad:
        rep.add("Travel limits", FAIL, "; ".join(bad) + ".")
    else:
        rep.add("Travel limits", PASS, f"All axes inside limits (smallest margin {margin[0]:.3f} mm on {margin[1]}).")

    # 4 loop closure ----------------------------------------------------------------------
    if tp.closed_loop:
        lin = [tp.axes.index(a.name) for a in m.tower_axes("left") + m.tower_axes("right")]
        gap = float(np.linalg.norm(P[-1, lin] - P[0, lin]))
        if gap < 1e-9:
            rep.add("Loop closure", PASS, "Path returns exactly to its start point.")
        else:
            rep.add("Loop closure", FAIL, f"Closed profile but path ends {gap:.4f} mm from the start.")
    elif tp.profile_closed:
        rep.add("Loop closure", WARN, "Profiles are closed but the path does not return to the start "
                "(closing disabled) - the contour will not be completed.")
    else:
        rep.add("Loop closure", INFO, "Open profiles: path ends at the last point.")

    # 5 jumps -----------------------------------------------------------------------------
    med = float(np.median(tp.len4d))
    jumps = np.where(tp.len4d > m.jump_factor * med)[0]
    if len(jumps):
        rep.add("Segment jumps", WARN, f"{len(jumps)} segment(s) longer than {m.jump_factor:g} x the median "
                f"({med:.3f} mm), e.g. segment {_first(jumps)} - check the point correspondence.")
    else:
        rep.add("Segment jumps", PASS, f"No segment exceeds {m.jump_factor:g} x the median length ({med:.3f} mm).")

    # 6 common time base ---------------------------------------------------------------------
    with np.errstate(divide="ignore", invalid="ignore"):
        eL = np.where(tp.v_left > 0, tp.left_len * 60 / tp.v_left - tp.duration, 0.0)
        eR = np.where(tp.v_right > 0, tp.right_len * 60 / tp.v_right - tp.duration, 0.0)
    err = float(max(np.abs(eL).max(), np.abs(eR).max()))
    if err < 1e-9:
        rep.add("Synchronisation", PASS, "Both towers use the same segment duration (arrive simultaneously).")
    else:
        rep.add("Synchronisation", FAIL, f"Tower timing mismatch of {err:.2e} s.")

    # 7 tower speed ratio -------------------------------------------------------------------
    hi, lo = np.maximum(tp.left_len, tp.right_len), np.minimum(tp.left_len, tp.right_len)
    moving = hi > m.resolution_mm
    ratio = np.where(moving, hi / np.maximum(lo, 1e-12), 1.0)
    odd = np.where(ratio > m.max_speed_ratio)[0]
    if len(odd):
        rep.add("Tower speed ratio", WARN, f"{len(odd)} segment(s) where one tower moves > {m.max_speed_ratio:g}x "
                f"farther than the other (worst {ratio.max():.3g}x), e.g. {_first(odd)} - check correspondence.")
    else:
        rep.add("Tower speed ratio", PASS, f"Worst tower travel ratio {ratio.max():.2f}x.")

    # 8 resolution -------------------------------------------------------------------------
    lin = [tp.axes.index(a.name) for a in m.tower_axes("left") + m.tower_axes("right")]
    step = np.abs(np.diff(P[:, lin], axis=0)).max(axis=1)
    tiny = int((step < m.resolution_mm).sum())
    if tiny:
        rep.add("Machine resolution", WARN, f"{tiny} segment(s) smaller than the resolution "
                f"{m.resolution_mm:g} mm - use fewer points.")
    else:
        rep.add("Machine resolution", PASS, f"All segments >= {m.resolution_mm:g} mm.")

    # 9 wire geometry ---------------------------------------------------------------------
    D = m.tower_spacing_mm
    if D <= 0:
        rep.add("Wire geometry", FAIL, "Tower spacing must be positive.")
    else:
        hl, hr = m.tower_axes("left"), m.tower_axes("right")
        dh = tp.col(hr[0].name) - tp.col(hl[0].name)
        dv = tp.col(hr[1].name) - tp.col(hl[1].name)
        lateral = np.hypot(dh, dv)
        ang = np.degrees(np.arctan2(lateral, D))                    # wire angle from the tower normal
        wl = np.hypot(lateral, D)                                   # wire length between towers
        msg = f"wire angle max {ang.max():.1f} deg, wire length {wl.min():.1f}-{wl.max():.1f} mm"
        if ang.max() > m.max_wire_angle_deg:
            rep.add("Wire geometry", WARN, f"{msg} (limit {m.max_wire_angle_deg:g} deg, first at "
                    f"#{int(np.argmax(ang > m.max_wire_angle_deg))}) - check tower offsets/spacing.")
        else:
            rep.add("Wire geometry", PASS, msg + ".")

    # 10 speed limit ----------------------------------------------------------------------
    vmax = float(max(tp.v_left.max(), tp.v_right.max()))
    if vmax > m.max_feed_mm_min * (1 + 1e-9):
        rep.add("Tower speeds", FAIL, f"Tower speed {vmax:.1f} mm/min exceeds {m.max_feed_mm_min:.1f}.")
    else:
        rep.add("Tower speeds", PASS, f"Max tower speed {vmax:.1f} mm/min (limit {m.max_feed_mm_min:.1f}).")

    rep.add("Totals", INFO, f"left {tp.total_left:.1f} mm, right {tp.total_right:.1f} mm, "
            f"4-axis {tp.total_4d:.1f} mm, time {tp.total_time_s / 60:.2f} min.")
    return rep
