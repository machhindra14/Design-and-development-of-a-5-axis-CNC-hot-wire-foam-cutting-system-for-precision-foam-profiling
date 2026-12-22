"""Automated checks for bad input + all entity types.
Run from project root:  python -m tests.test_import_robustness"""
import os, tempfile
import ezdxf
from core.dxf_importer import import_dxf, DxfImportError
from tests import make_test_dxf  # noqa: F401  (regenerates sample DXFs)

D = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
tmp = tempfile.mkdtemp()

def expect_error(label, path):
    try:
        import_dxf(path)
    except DxfImportError as e:
        print(f"  OK  {label:28s} -> {e}")
        return
    raise AssertionError(f"{label}: expected DxfImportError")

# --- bad inputs -----------------------------------------------------------
print("Invalid inputs:")
expect_error("missing file", os.path.join(tmp, "nope.dxf"))
p = os.path.join(tmp, "empty.dxf"); open(p, "w").close()
expect_error("0-byte file", p)
p = os.path.join(tmp, "garbage.dxf"); open(p, "wb").write(os.urandom(2048))
expect_error("binary garbage", p)
p = os.path.join(tmp, "text.dxf"); open(p, "w").write("hello, I am not a DXF\n")
expect_error("plain text", p)
p = os.path.join(tmp, "blank_drawing.dxf"); ezdxf.new("R2010").saveas(p)
expect_error("valid DXF, no entities", p)
d = ezdxf.new("R2010"); d.modelspace().add_text("only text"); p = os.path.join(tmp, "text_only.dxf"); d.saveas(p)
expect_error("only unsupported (TEXT)", p)
d = ezdxf.new("R2010"); d.modelspace().add_line((5, 5), (5, 5)); p = os.path.join(tmp, "zero.dxf"); d.saveas(p)
expect_error("zero-length line", p)

# --- entity coverage --------------------------------------------------------
print("Entity types:")
sp = import_dxf(os.path.join(D, "left_spline_arch.dxf"), "L")
assert sp.closed and "SPLINE" in sp.entity_counts, sp.summary()
x0, y0, x1, y1 = sp.bounds
assert abs(x1 - x0 - 60) < 1e-3 and y1 > 15, sp.bounds
print("  OK ", sp.summary(), sp.entity_counts)
pl = import_dxf(os.path.join(D, "right_polyline_trapezoid.dxf"), "R")
assert pl.closed and "POLYLINE" in pl.entity_counts and len(pl.points) == 4
print("  OK ", pl.summary(), pl.entity_counts)

# --- open profile gets flagged ---------------------------------------------
d = ezdxf.new("R2010"); m = d.modelspace(); m.add_line((0, 0), (10, 0)); m.add_line((10, 0), (10, 10))
p = os.path.join(tmp, "open.dxf"); d.saveas(p)
o = import_dxf(p); assert not o.closed and any("OPEN" in w for w in o.warnings)
print("  OK  open profile flagged:", o.warnings)
print("ROBUSTNESS TESTS PASSED")
