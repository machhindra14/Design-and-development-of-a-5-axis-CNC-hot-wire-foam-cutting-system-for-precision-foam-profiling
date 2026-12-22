"""Creates two sample DXFs: a rounded-rectangle (left) and a smaller ellipse-like (right)."""
import os
import ezdxf

OUT = os.path.join(os.path.dirname(__file__), "..", "sample_dxf")
os.makedirs(OUT, exist_ok=True)

# LEFT: 100x60 rectangle built from LINES + ARCS (r=10 corners), deliberately
# drawn in scrambled order with some lines reversed to test chaining.
d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace(); r = 10
m.add_line((100 - r, 0), (r, 0))                       # reversed
m.add_arc((r, r), r, 180, 270)
m.add_line((0, r), (0, 60 - r))
m.add_arc((r, 60 - r), r, 90, 180)
m.add_line((r, 60), (100 - r, 60))
m.add_arc((100 - r, 60 - r), r, 0, 90)
m.add_line((100, 60 - r), (100, r))
m.add_arc((100 - r, r), r, 270, 360)
d.saveas(os.path.join(OUT, "left_rounded_rect.dxf"))

# RIGHT: closed LWPOLYLINE with bulges (stadium shape) 80x40
d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace()
m.add_lwpolyline([(20, 0, 0, 0, 0), (60, 0, 0, 0, 1), (60, 40, 0, 0, 0), (20, 40, 0, 0, 1)],
                 format="xyseb", close=True)
d.saveas(os.path.join(OUT, "right_stadium.dxf"))
print("Sample DXFs written to", os.path.abspath(OUT))

# EXTRA SAMPLES (entity-type coverage): SPLINE + LINE, and old-style POLYLINE
d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace()
m.add_spline(fit_points=[(0, 0), (15, 25), (45, 25), (60, 0)])
m.add_line((60, 0), (0, 0))
d.saveas(os.path.join(OUT, "left_spline_arch.dxf"))

d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace()
m.add_polyline2d([(0, 0), (50, 0), (40, 30), (10, 30)], close=True)
d.saveas(os.path.join(OUT, "right_polyline_trapezoid.dxf"))

# MATCHING DEMO PAIR: "house" outlines (5 sharp corners each) with different sizes, point
# counts, directions and drawing start points - a good test of correspondence.
d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace()                                   # LEFT: 5 LINEs, clockwise, scrambled
m.add_line((100, 50), (100, 0))
m.add_line((0, 0), (0, 50))
m.add_line((100, 0), (0, 0))
m.add_line((50, 80), (100, 50))
m.add_line((0, 50), (50, 80))
d.saveas(os.path.join(OUT, "left_house.dxf"))

d = ezdxf.new("R2010"); d.header["$INSUNITS"] = 4
m = d.modelspace()                                   # RIGHT: smaller, CCW, starts at the roof, extra collinear vertices
pts = [(30, 55), (0, 30), (0, 15), (0, 0), (20, 0), (40, 0), (60, 0), (60, 30), (30, 55)]
m.add_lwpolyline(pts[:-1], close=True)
d.saveas(os.path.join(OUT, "right_house_dense.dxf"))
