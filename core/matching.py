"""Left/right profile correspondence.

Pipeline:  arc-length parameterisation  ->  corner anchors paired in order
           ->  piecewise-linear parameter map  ->  N corresponding point pairs.
See the module docstrings / README for the maths.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np

from .geometry import Profile
from .profile_processing import detect_corners


class MatchError(Exception):
    pass


@dataclass
class MatchOptions:
    n_points: int = 200
    method: str = "corner"              # "corner" (feature aware) | "arclength"
    corner_angle_deg: float = 35.0
    deviation_warn_mm: float = 0.1


@dataclass
class MatchResult:
    left: np.ndarray                    # (N,2)  X,Y
    right: np.ndarray                   # (N,2)  U,V
    is_anchor: np.ndarray               # (N,) bool: pair sits on a matched corner / end point
    segment: np.ndarray                 # (N,) int: segment between anchors
    closed: bool
    method_used: str
    left_corners: np.ndarray            # corner vertex indices in the processed profiles
    right_corners: np.ndarray
    deviation_left: float               # max distance original vertices -> resampled polyline (mm)
    deviation_right: float
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"Pairs: {len(self.left)}   ({'closed' if self.closed else 'open'} profiles)",
                 f"Method: {self.method_used}",
                 f"Corners found: left {len(self.left_corners)}, right {len(self.right_corners)}",
                 f"Resampling deviation: left {self.deviation_left:.4f} mm, right {self.deviation_right:.4f} mm"]
        lines += [f"WARNING: {w}" for w in self.warnings]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
def _arc_table(pts: np.ndarray, closed: bool):
    """Return (extended point list, cumulative arc length). For closed profiles the
    first point is appended at the end so the closing segment is included."""
    ext = np.vstack([pts, pts[:1]]) if closed else pts
    seg = np.linalg.norm(np.diff(ext, axis=0), axis=1)
    return ext, np.concatenate([[0.0], np.cumsum(seg)])


def _sample(ext: np.ndarray, s: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Point on the polyline at arc length q (linear interpolation)."""
    return np.column_stack([np.interp(q, s, ext[:, 0]), np.interp(q, s, ext[:, 1])])


def _anchor_positions(s: np.ndarray, corners: np.ndarray, closed: bool) -> list[float]:
    """[0, s_corner1, ..., L]. Start (and end for open) are always anchors."""
    L = float(s[-1])
    mid = sorted(float(s[c]) for c in corners if c != 0)
    return [0.0] + mid + [L]


def _apportion(weights: np.ndarray, total: int) -> np.ndarray:
    """Split `total` samples over segments proportionally; every segment gets >= 1."""
    K = len(weights)
    if total < K:
        raise MatchError(f"Need at least {K + 1} points to represent {K} segments; increase the point count.")
    raw = weights / weights.sum() * total
    n = np.maximum(1, np.floor(raw)).astype(int)
    while n.sum() > total:
        cand = np.where(n > 1)[0]
        n[cand[np.argmax((n - raw)[cand])]] -= 1
    while n.sum() < total:
        n[np.argmax(raw - n)] += 1
    return n


def polyline_deviation(vertices: np.ndarray, poly: np.ndarray, closed: bool) -> float:
    """Largest distance from any `vertices` point to the polyline `poly` (mm)."""
    P = np.vstack([poly, poly[:1]]) if closed else poly
    A, B = P[:-1], P[1:]
    AB = B - A
    L2 = np.maximum(np.sum(AB * AB, axis=1), 1e-30)
    worst = 0.0
    for chunk in np.array_split(vertices, max(1, len(vertices) // 400 + 1)):
        AP = chunk[:, None, :] - A[None, :, :]
        t = np.clip(np.sum(AP * AB[None], axis=2) / L2[None], 0.0, 1.0)
        proj = A[None] + t[..., None] * AB[None]
        worst = max(worst, float(np.linalg.norm(chunk[:, None, :] - proj, axis=2).min(axis=1).max()))
    return worst


# ---------------------------------------------------------------------------
def match_profiles(left: Profile, right: Profile, opts: MatchOptions) -> MatchResult:
    if left.closed != right.closed:
        raise MatchError("One profile is closed and the other is open - they cannot be matched. "
                         "Close the open outline in your CAD drawing (or fix the gap).")
    closed = left.closed
    n = int(opts.n_points)
    if n < 8:
        raise MatchError("Use at least 8 points.")
    if len(left.points) < 2 or len(right.points) < 2:
        raise MatchError("Profile has too few points.")

    extL, sL = _arc_table(left.points, closed)
    extR, sR = _arc_table(right.points, closed)
    LL, LR = float(sL[-1]), float(sR[-1])
    if LL <= 0 or LR <= 0:
        raise MatchError("A profile has zero length.")

    cornersL = detect_corners(left.points, closed, opts.corner_angle_deg)
    cornersR = detect_corners(right.points, closed, opts.corner_angle_deg)
    warnings: list[str] = []

    aL, aR = [0.0, LL], [0.0, LR]                       # default: one segment = pure arc length
    method_used = "normalized arc length"
    if opts.method == "corner":
        pl = _anchor_positions(sL, cornersL, closed)
        pr = _anchor_positions(sR, cornersR, closed)
        if len(pl) == len(pr):
            aL, aR = pl, pr
            method_used = f"corner-aware ({len(pl) - 1} segments)"
        else:
            warnings.append(
                f"Corner counts differ (left {len(cornersL)}, right {len(cornersR)}), so corners cannot be "
                f"paired. Fell back to plain arc length - corners may be cut diagonally. "
                f"Try changing the corner angle, or edit the drawings so both have the same corners.")
            method_used = "normalized arc length (fallback)"

    K = len(aL) - 1
    wL = np.diff(aL) / LL
    wR = np.diff(aR) / LR
    w = 0.5 * (wL + wR)                                # shared segment width
    total = n if closed else n - 1
    counts = _apportion(w, total)

    qL, qR, seg, anc = [], [], [], []
    for k in range(K):
        tau = np.arange(counts[k]) / counts[k]         # [0,1): includes the anchor itself
        qL.append(aL[k] + tau * (aL[k + 1] - aL[k]))
        qR.append(aR[k] + tau * (aR[k + 1] - aR[k]))
        seg.append(np.full(counts[k], k))
        a = np.zeros(counts[k], dtype=bool); a[0] = True
        anc.append(a)
    if not closed:                                     # include the final end point
        qL.append(np.array([LL])); qR.append(np.array([LR]))
        seg.append(np.array([K - 1])); anc.append(np.array([True]))
    qL, qR = np.concatenate(qL), np.concatenate(qR)

    Lp, Rp = _sample(extL, sL, qL), _sample(extR, sR, qR)
    if not (np.all(np.isfinite(Lp)) and np.all(np.isfinite(Rp))):
        raise MatchError("Matching produced invalid coordinates.")

    devL = polyline_deviation(left.points, Lp, closed)
    devR = polyline_deviation(right.points, Rp, closed)
    for side, dev in (("left", devL), ("right", devR)):
        if dev > opts.deviation_warn_mm:
            warnings.append(f"{side} profile deviates up to {dev:.3f} mm from the original after resampling "
                            f"- increase the number of points.")

    return MatchResult(left=Lp, right=Rp, is_anchor=np.concatenate(anc), segment=np.concatenate(seg),
                       closed=closed, method_used=method_used, left_corners=cornersL,
                       right_corners=cornersR, deviation_left=devL, deviation_right=devR,
                       warnings=warnings)


def suggest_right_start(left: Profile, right: Profile, angle_deg: float = 35.0):
    """Pick the right-profile start CORNER whose segment-length pattern best fits the left.

    Needs closed profiles, the LEFT start sitting on a corner, and equal corner counts.
    Cost for a cyclic shift j  =  sum_k ( a_k - b_(k+j) )^2   (segment length fractions).
    Returns (vertex index in the processed right profile or None, explanation text).
    """
    if not (left.closed and right.closed):
        return None, "Auto-align only applies to closed profiles."
    cL = detect_corners(left.points, True, angle_deg)
    cR = detect_corners(right.points, True, angle_deg)
    if len(cL) == 0 or 0 not in cL:
        return None, ("The LEFT start point is not on a corner. Choose a left start that is a corner "
                      "(e.g. a Min X rule that lands on a corner, or click one) first.")
    if len(cL) != len(cR):
        return None, f"Corner counts differ (left {len(cL)}, right {len(cR)}); cannot auto-align."
    _, sL = _arc_table(left.points, True)
    _, sR = _arc_table(right.points, True)
    LL, LR = sL[-1], sR[-1]
    a = np.diff(np.append(sL[cL], LL)) / LL
    best_j, best_cost = 0, np.inf
    for j in range(len(cR)):
        order = np.roll(cR, -j)
        pos = (sR[order] - sR[order[0]]) % LR
        b = np.diff(np.append(pos, LR)) / LR
        cost = float(np.sum((a - b) ** 2))
        if cost < best_cost - 1e-15:
            best_j, best_cost = j, cost
    ambiguous = sum(1 for j in range(len(cR))
                    if abs(float(np.sum((a - np.diff(np.append((sR[np.roll(cR, -j)] - sR[np.roll(cR, -j)][0]) % LR, LR)) / LR) ** 2)) - best_cost) < 1e-9) > 1
    msg = f"Right start set to corner vertex {int(cR[best_j])} (fit cost {best_cost:.2e})."
    if ambiguous:
        msg += " WARNING: shape is symmetric - several starts fit equally; check the preview."
    return int(cR[best_j]), msg
