"""Profile processing: traversal direction, start point, corner detection.

Everything here returns NEW objects; the imported Profile is never modified.
Every processed point remembers which ORIGINAL vertex it came from
(`index_map`), so a start point chosen by clicking stays valid when the
direction or other options change.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np

from .geometry import Profile

START_RULES = {
    "keep": "Keep DXF start vertex",
    "min_x": "Min X (ties: min Y)",
    "max_x": "Max X (ties: min Y)",
    "min_y": "Min Y (ties: min X)",
    "max_y": "Max Y (ties: min X)",
    "vertex": "Selected vertex",
}


@dataclass
class ProcessOptions:
    normalize_direction: bool = True   # closed -> CCW ; open -> lower-X end first
    reverse: bool = False              # flips the result of the normalisation
    start_rule: str = "min_x"          # closed profiles only
    start_vertex: int | None = None    # ORIGINAL vertex index, used when start_rule == "vertex"


@dataclass
class ProcessedProfile:
    profile: Profile
    index_map: np.ndarray              # original vertex index for every processed point
    notes: list[str] = field(default_factory=list)


def _extreme_index(pts: np.ndarray, primary: int, find_max: bool, secondary: int) -> int:
    v = pts[:, primary]
    best = v.max() if find_max else v.min()
    cand = np.where(np.abs(v - best) <= 1e-6)[0]
    return int(cand[np.argmin(pts[cand, secondary])])


def process_profile(original: Profile, opts: ProcessOptions) -> ProcessedProfile:
    pts = original.points
    idx = np.arange(len(pts))
    notes: list[str] = []

    # --- 1. direction ------------------------------------------------------
    flip = False
    if opts.normalize_direction:
        if original.closed:
            if original.signed_area < 0:
                flip = True
                notes.append("was clockwise -> made counter-clockwise")
        else:
            a, b = pts[0], pts[-1]
            if a[0] > b[0] + 1e-9 or (abs(a[0] - b[0]) <= 1e-9 and a[1] > b[1]):
                flip = True
                notes.append("open profile reversed so it starts at the lower-X end")
    if opts.reverse:
        flip = not flip
        notes.append("direction reversed by user")
    if flip:
        pts, idx = pts[::-1], idx[::-1]

    # --- 2. start vertex (closed profiles only) ----------------------------
    if original.closed:
        rule = opts.start_rule
        k = 0
        if rule == "keep":
            k = int(np.where(idx == 0)[0][0])
        elif rule == "vertex":
            if opts.start_vertex is not None and 0 <= opts.start_vertex < len(idx):
                k = int(np.where(idx == opts.start_vertex)[0][0])
            else:
                notes.append("no start vertex selected; kept DXF start")
                k = int(np.where(idx == 0)[0][0])
        elif rule == "min_x":
            k = _extreme_index(pts, 0, False, 1)
        elif rule == "max_x":
            k = _extreme_index(pts, 0, True, 1)
        elif rule == "min_y":
            k = _extreme_index(pts, 1, False, 0)
        elif rule == "max_y":
            k = _extreme_index(pts, 1, True, 0)
        pts, idx = np.roll(pts, -k, axis=0), np.roll(idx, -k)

    prof = Profile(name=original.name, points=pts.copy(), closed=original.closed,
                   source_file=original.source_file, warnings=list(original.warnings),
                   entity_counts=dict(original.entity_counts))
    return ProcessedProfile(profile=prof, index_map=idx.copy(), notes=notes)


def detect_corners(points: np.ndarray, closed: bool, angle_deg: float = 35.0,
                   merge_mm: float = 0.5) -> np.ndarray:
    """Indices of vertices where the outline turns by more than `angle_deg`.

    turning angle  theta = atan2(|v_in x v_out|, v_in . v_out)
    Curves that were flattened into many tiny segments turn only a few degrees per
    vertex, so they are NOT reported - only genuine sharp corners are.
    Neighbouring hits closer than `merge_mm` are merged (the sharpest wins) - they come from
    a tiny curve, not from two separate corners. Open profiles never
    report their two end points (they are anchors anyway).
    """
    n = len(points)
    if n < 3:
        return np.array([], dtype=int)
    if closed:
        prev, nxt = np.roll(points, 1, axis=0), np.roll(points, -1, axis=0)
    else:
        prev = np.vstack([points[:1], points[:-1]])
        nxt = np.vstack([points[1:], points[-1:]])
    vin, vout = points - prev, nxt - points
    cross = vin[:, 0] * vout[:, 1] - vin[:, 1] * vout[:, 0]
    dot = np.sum(vin * vout, axis=1)
    ang = np.degrees(np.abs(np.arctan2(cross, dot)))
    if not closed:
        ang[0] = ang[-1] = 0.0
    cand = np.where(ang > angle_deg)[0]
    if len(cand) == 0:
        return cand.astype(int)
    def seg_len(i, j):            # distance between consecutive vertices i -> j
        return float(np.linalg.norm(points[j % n] - points[i % n]))

    groups = [[int(cand[0])]]
    for c in cand[1:]:
        if c == groups[-1][-1] + 1 and seg_len(groups[-1][-1], c) <= merge_mm:
            groups[-1].append(int(c))
        else:
            groups.append([int(c)])
    if (closed and len(groups) > 1 and groups[0][0] == 0 and groups[-1][-1] == n - 1
            and seg_len(n - 1, 0) <= merge_mm):
        groups[0] = groups.pop() + groups[0]          # cluster wraps around the start
    picks = [g[int(np.argmax(ang[g]))] for g in groups]
    return np.array(sorted(picks), dtype=int)
