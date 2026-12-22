"""DXF import: DXF file -> one ordered, cleaned Profile.

Pipeline
  1. Read every supported entity (LINE, ARC, CIRCLE, ELLIPSE, SPLINE,
     LWPOLYLINE, POLYLINE) and convert it to a short list of XY points
     ("flattening": curves become many tiny straight segments).
  2. Chain loose segments together end-to-end into continuous outlines.
  3. Keep the longest outline as the cutting profile (warn about the rest).
  4. Convert drawing units to millimetres.
"""
from __future__ import annotations
import os
import numpy as np
import ezdxf
from ezdxf import path as ezpath

from .geometry import Profile

SUPPORTED = {"LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "LWPOLYLINE", "POLYLINE"}

# $INSUNITS code -> millimetres per drawing unit
UNIT_TO_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}
UNIT_NAMES = {0: "unspecified", 1: "inch", 2: "foot", 4: "mm", 5: "cm", 6: "m"}


class DxfImportError(Exception):
    pass


def _entity_to_points(entity, flatten_tol: float) -> np.ndarray | None:
    """Convert one DXF entity into an (N,2) array of points."""
    try:
        p = ezpath.make_path(entity)
        verts = list(p.flattening(distance=flatten_tol, segments=8))
    except Exception:
        return None
    if len(verts) < 2:
        return None
    return np.array([[v.x, v.y] for v in verts], dtype=float)


def _chain_segments(segs: list[np.ndarray], tol: float) -> list[np.ndarray]:
    """Join polylines whose end points touch (within `tol`) into long chains."""
    remaining = [s.copy() for s in segs]
    chains: list[np.ndarray] = []
    while remaining:
        chain = remaining.pop(0)
        grew = True
        while grew:
            grew = False
            for i, s in enumerate(remaining):
                d_end_start = np.linalg.norm(chain[-1] - s[0])
                d_end_end = np.linalg.norm(chain[-1] - s[-1])
                d_start_end = np.linalg.norm(chain[0] - s[-1])
                d_start_start = np.linalg.norm(chain[0] - s[0])
                if d_end_start <= tol:
                    chain = np.vstack([chain, s[1:]])
                elif d_end_end <= tol:
                    chain = np.vstack([chain, s[::-1][1:]])
                elif d_start_end <= tol:
                    chain = np.vstack([s[:-1], chain])
                elif d_start_start <= tol:
                    chain = np.vstack([s[::-1][:-1], chain])
                else:
                    continue
                remaining.pop(i)
                grew = True
                break
        chains.append(chain)
    return chains


def _length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def _remove_duplicates(pts: np.ndarray, tol: float) -> np.ndarray:
    keep = [0]
    for i in range(1, len(pts)):
        if np.linalg.norm(pts[i] - pts[keep[-1]]) > tol:
            keep.append(i)
    return pts[keep]


def import_dxf(filepath: str, name: str = "profile",
               flatten_tol: float = 0.05, join_tol: float = 1e-3,
               layer: str | None = None) -> Profile:
    """Read a DXF and return a Profile in millimetres.

    flatten_tol : max distance (drawing units->mm after scaling is applied
                  to result) between a true curve and its straight-line
                  approximation. 0.05 mm is very accurate for foam.
    join_tol    : gaps smaller than this between entities are treated as touching.
    layer       : only import this layer (None = all layers).
    """
    if not os.path.isfile(filepath):
        raise DxfImportError(f"File not found: {filepath}")
    if os.path.getsize(filepath) == 0:
        raise DxfImportError("The file is empty (0 bytes).")
    try:
        doc = ezdxf.readfile(filepath)
    except (IOError, ezdxf.DXFError) as e:
        raise DxfImportError(f"Not a valid DXF file: {e}")
    except Exception as e:                      # e.g. UnicodeDecodeError on binary garbage
        raise DxfImportError(f"Cannot read file as DXF ({type(e).__name__}): {e}")

    warnings: list[str] = []
    units = doc.header.get("$INSUNITS", 0)
    if units not in UNIT_TO_MM:
        warnings.append(f"DXF units are '{UNIT_NAMES.get(units, units)}'; assuming millimetres.")
        scale = 1.0
    else:
        scale = UNIT_TO_MM[units]
        if scale != 1.0:
            warnings.append(f"Converted from {UNIT_NAMES[units]} to mm (x{scale}).")

    msp = doc.modelspace()
    segs, skipped, counts = [], {}, {}
    for e in msp:
        t = e.dxftype()
        if layer is not None and e.dxf.layer != layer:
            continue
        if t not in SUPPORTED:
            skipped[t] = skipped.get(t, 0) + 1
            continue
        pts = _entity_to_points(e, flatten_tol / scale)
        if pts is not None:
            segs.append(pts * scale)
            counts[t] = counts.get(t, 0) + 1
    for t, n in skipped.items():
        warnings.append(f"Ignored {n} unsupported '{t}' entities.")

    if not segs:
        found = ", ".join(f"{n} {t}" for t, n in skipped.items())
        raise DxfImportError("No usable geometry found in DXF."
                             + (f" Only unsupported entities present ({found})." if found else
                                " The drawing is empty (or the chosen layer has no entities)."))

    chains = _chain_segments(segs, join_tol)
    chains.sort(key=_length, reverse=True)
    main = chains[0]
    if len(chains) > 1:
        warnings.append(
            f"{len(chains)} separate outlines found; using the longest "
            f"({_length(main):.1f} mm). Others ignored. Check for gaps or stray lines.")

    closed = bool(np.linalg.norm(main[0] - main[-1]) <= max(join_tol, 1e-6) and len(main) > 3)
    if closed:
        main = main[:-1]                      # drop duplicate end point
    main = _remove_duplicates(main, 1e-6)
    if not closed:
        warnings.append("Profile is OPEN (start and end do not touch).")

    if len(main) < 2 or _length(main) < 1e-6:
        raise DxfImportError("Geometry is degenerate (zero length).")
    if not np.all(np.isfinite(main)):
        raise DxfImportError("Geometry contains invalid (NaN/inf) coordinates.")
    return Profile(name=name, points=main, closed=closed, source_file=filepath,
                   warnings=warnings, entity_counts=counts)
