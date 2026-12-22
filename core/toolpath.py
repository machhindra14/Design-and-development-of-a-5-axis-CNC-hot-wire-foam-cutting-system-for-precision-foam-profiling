"""Synchronized XYUV toolpath generation (no G-code here).

Input : MatchResult (N corresponding left/right points, Milestone 2)
Output: Toolpath = machine-coordinate waypoints + per-segment lengths, durations and speeds.

Maths summary
  1. machine coords      X = x + oX,  Y = y + oY,  U = u + oU,  V = v + oV
  2. closed profile      append the first point -> the wire returns to its start
  3. segment i           P(t) = P_i + t (P_{i+1} - P_i),  t in [0,1]  - the SAME t on all axes,
                         so all four axes start and stop together (simultaneous, linear motion)
  4. lengths             l_i = |(dX,dY)|,  r_i = |(dU,dV)|,  d_i = sqrt(l_i^2 + r_i^2)
  5. duration            dt_i = s_i / F * 60            s_i = reference length (see feed modes)
     "faster_tower":     s_i = max(l_i, r_i)             -> the faster tower runs at F
     "foam_plane"  :     s_i = |(1-L)(dX,dY) + L(dU,dV)|, L = foam_position / tower_spacing
                         -> the wire moves through the foam plane at speed F
     speed limit:        dt_i >= max(l_i, r_i) / Fmax * 60
  6. speeds              vL = l/dt*60, vR = r/dt*60, F4 = d/dt*60   [mm/min]
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

from .machine_config import MachineConfig
from .matching import MatchResult

FEED_MODES = {
    "faster_tower": "Faster tower moves at the feed rate",
    "foam_plane": "Wire moves at the feed rate in the foam plane",
}


class ToolpathError(Exception):
    pass


@dataclass
class ToolpathOptions:
    feed_mm_min: float = 100.0
    feed_mode: str = "faster_tower"
    foam_position_mm: float = 200.0      # distance of the foam cutting plane from the LEFT tower
    close_loop: bool = True


@dataclass
class Toolpath:
    axes: tuple                          # column names of `positions`, e.g. ("X","Y","U","V")
    positions: np.ndarray                # (M, n_axes) machine coordinates [mm]
    source_index: np.ndarray             # (M,) index of the matched pair each point came from
    closed_loop: bool                    # path returns to its first point
    profile_closed: bool                 # the underlying profiles are closed
    left_len: np.ndarray                 # per segment (M-1): left tower travel [mm]
    right_len: np.ndarray
    len4d: np.ndarray                    # sqrt(l^2 + r^2)
    duration: np.ndarray                 # [s]
    v_left: np.ndarray                   # [mm/min]
    v_right: np.ndarray
    feed_equiv: np.ndarray               # 4-axis vector feed d/dt  [mm/min]
    clamped: np.ndarray                  # bool: segment slowed by the machine speed limit
    foam_len: np.ndarray | None          # per-segment path length in the foam plane (if defined)
    removed_duplicates: int
    machine: MachineConfig
    options: ToolpathOptions

    def col(self, name: str) -> np.ndarray:
        return self.positions[:, self.axes.index(name)]

    @property
    def n_points(self) -> int:
        return len(self.positions)

    @property
    def time_cum(self) -> np.ndarray:
        return np.concatenate([[0.0], np.cumsum(self.duration)])

    @property
    def total_left(self) -> float:
        return float(self.left_len.sum())

    @property
    def total_right(self) -> float:
        return float(self.right_len.sum())

    @property
    def total_4d(self) -> float:
        return float(self.len4d.sum())

    @property
    def total_foam(self) -> float | None:
        return None if self.foam_len is None else float(self.foam_len.sum())

    @property
    def total_time_s(self) -> float:
        return float(self.duration.sum())

    def summary(self) -> str:
        lines = [f"Waypoints: {self.n_points}   ({'closed loop' if self.closed_loop else 'open path'})",
                 f"Left tower path : {self.total_left:10.2f} mm",
                 f"Right tower path: {self.total_right:10.2f} mm",
                 f"4-axis path     : {self.total_4d:10.2f} mm"]
        if self.total_foam is not None:
            lines.append(f"Foam-plane path : {self.total_foam:10.2f} mm")
        t = self.total_time_s
        lines.append(f"Estimated time  : {t:10.1f} s  ({t / 60:.2f} min)")
        if self.removed_duplicates:
            lines.append(f"({self.removed_duplicates} zero-length segment(s) removed)")
        return "\n".join(lines)


# ---------------------------------------------------------------------------------------
def build_toolpath(match: MatchResult, machine: MachineConfig, opts: ToolpathOptions,
                   extra_axes: dict | None = None) -> Toolpath:
    """Build the synchronized toolpath.

    extra_axes: optional {axis name: array of N values} for additional axes (future rotary axis).
    Such an axis needs an AxisSpec in `machine.axes`; it is carried along and limit-checked,
    but does not contribute to tower lengths or timing (not implemented yet).
    """
    if not np.isfinite(opts.feed_mm_min) or opts.feed_mm_min <= 0:
        raise ToolpathError("Feed rate must be a positive number (mm/min).")
    if opts.feed_mode not in FEED_MODES:
        raise ToolpathError(f"Unknown feed mode '{opts.feed_mode}'.")
    if machine.max_feed_mm_min <= 0:
        raise ToolpathError("Machine maximum feed must be positive.")
    N = len(match.left)
    if N != len(match.right) or N < 2:
        raise ToolpathError("Need at least 2 matched pairs, equal on both sides.")

    hl, hr = machine.tower_axes("left"), machine.tower_axes("right")
    cols = {hl[0].name: match.left[:, 0] + hl[0].offset,          # Eq. 1
            hl[1].name: match.left[:, 1] + hl[1].offset,
            hr[0].name: match.right[:, 0] + hr[0].offset,
            hr[1].name: match.right[:, 1] + hr[1].offset}
    for name, arr in (extra_axes or {}).items():
        spec = machine.axis(name)
        arr = np.asarray(arr, dtype=float)
        if arr.shape != (N,):
            raise ToolpathError(f"Extra axis '{name}' needs {N} values (one per matched pair).")
        cols[name] = arr + spec.offset

    src = np.arange(N)
    closed_loop = bool(match.closed and opts.close_loop)          # Eq. 2
    if closed_loop:
        cols = {k: np.append(v, v[0]) for k, v in cols.items()}
        src = np.append(src, 0)

    names = tuple(a.name for a in machine.axes if a.name in cols)
    P = np.column_stack([cols[n] for n in names])
    idx = {n: i for i, n in enumerate(names)}
    iL = [idx[hl[0].name], idx[hl[1].name]]
    iR = [idx[hr[0].name], idx[hr[1].name]]

    # drop zero-length segments (identical consecutive waypoints)
    step = np.linalg.norm(np.diff(P[:, iL + iR], axis=0), axis=1)
    keep = np.concatenate([[True], step > 1e-9])
    removed = int((~keep).sum())
    P, src = P[keep], src[keep]
    if len(P) < 2:
        raise ToolpathError("The toolpath contains no motion.")

    dL = P[1:, iL] - P[:-1, iL]
    dR = P[1:, iR] - P[:-1, iR]
    l = np.linalg.norm(dL, axis=1)                                 # Eq. 4
    r = np.linalg.norm(dR, axis=1)
    d4 = np.hypot(l, r)

    D = machine.tower_spacing_mm
    lam = opts.foam_position_mm / D if D > 0 else np.nan
    foam_ok = bool(np.isfinite(lam) and 0.0 <= lam <= 1.0)
    foam_len = np.linalg.norm((1 - lam) * dL + lam * dR, axis=1) if foam_ok else None

    F = opts.feed_mm_min
    if opts.feed_mode == "faster_tower":
        ref = np.maximum(l, r)
    else:
        if not foam_ok:
            raise ToolpathError("Foam position must lie between the towers "
                                "(0 <= foam position <= tower spacing).")
        ref = foam_len
    dur_req = ref / F * 60.0                                       # Eq. 5
    dur_min = np.maximum(l, r) / machine.max_feed_mm_min * 60.0    # machine speed limit
    duration = np.maximum(dur_req, dur_min)
    clamped = duration > dur_req * (1 + 1e-9) + 1e-15
    if np.any(duration <= 0):
        raise ToolpathError("A segment has zero duration (no linear motion).")

    return Toolpath(axes=names, positions=P, source_index=src, closed_loop=closed_loop,
                    profile_closed=bool(match.closed), left_len=l, right_len=r, len4d=d4,
                    duration=duration, v_left=l / duration * 60.0, v_right=r / duration * 60.0,
                    feed_equiv=d4 / duration * 60.0, clamped=clamped, foam_len=foam_len,
                    removed_duplicates=removed, machine=machine, options=opts)


def resample_in_time(tp: Toolpath, dt_s: float):
    """Positions of all axes at fixed time steps (linear interpolation in TIME).
    Used for testing simultaneity and, later, for simulation. Returns (t, positions)."""
    t = tp.time_cum
    ts = np.append(np.arange(0.0, t[-1], dt_s), t[-1])
    pos = np.column_stack([np.interp(ts, t, tp.positions[:, j]) for j in range(tp.positions.shape[1])])
    return ts, pos


def suggest_centering_offsets(match: MatchResult, machine: MachineConfig) -> dict:
    """Offsets that put the centre of each profile coordinate range at the centre of that
    axis' travel:  offset = (min + max)/2 of travel  -  (min + max)/2 of the data."""
    hl, hr = machine.tower_axes("left"), machine.tower_axes("right")
    out = {}
    for spec, data in ((hl[0], match.left[:, 0]), (hl[1], match.left[:, 1]),
                       (hr[0], match.right[:, 0]), (hr[1], match.right[:, 1])):
        out[spec.name] = float(0.5 * (spec.min_pos + spec.max_pos) - 0.5 * (data.min() + data.max()))
    return out
