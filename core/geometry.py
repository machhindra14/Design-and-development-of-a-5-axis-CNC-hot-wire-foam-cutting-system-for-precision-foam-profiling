"""Basic geometry containers shared by every module.

A Profile is ONE 2D cutting outline (left tower OR right tower).
Points are stored as an (N, 2) NumPy array in millimetres.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np


@dataclass
class Profile:
    name: str
    points: np.ndarray            # shape (N, 2), millimetres, ordered along the outline
    closed: bool                  # True if last point connects back to first point
    source_file: str = ""
    warnings: list[str] = field(default_factory=list)
    entity_counts: dict = field(default_factory=dict)   # e.g. {'LINE': 4, 'ARC': 4}

    # ---- simple measurements -------------------------------------------
    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """(xmin, ymin, xmax, ymax)"""
        mn = self.points.min(axis=0)
        mx = self.points.max(axis=0)
        return float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1])

    @property
    def perimeter(self) -> float:
        pts = self.points
        if self.closed:
            pts = np.vstack([pts, pts[:1]])
        return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))

    def cumulative_length(self) -> np.ndarray:
        """Distance along the outline from the first point to each point (mm)."""
        seg = np.linalg.norm(np.diff(self.points, axis=0), axis=1)
        return np.concatenate([[0.0], np.cumsum(seg)])

    @property
    def signed_area(self) -> float:
        """Shoelace formula. > 0 = counter-clockwise, < 0 = clockwise."""
        if not self.closed:
            return 0.0
        x, y = self.points[:, 0], self.points[:, 1]
        return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    @property
    def is_ccw(self) -> bool:
        return self.signed_area > 0

    def summary(self) -> str:
        x0, y0, x1, y1 = self.bounds
        return (f"{self.name}: {len(self.points)} pts, "
                f"{'closed' if self.closed else 'OPEN'}, "
                f"size {x1 - x0:.2f} x {y1 - y0:.2f} mm, "
                f"perimeter {self.perimeter:.2f} mm, "
                f"{'CCW' if self.is_ccw else 'CW'}")
