"""
render_full.py — final-layout renderer for the v7 two-stage pipeline.

draw(cand, dxf_path, png=None, title=...):
  * Always writes a LAYERED DXF: lot boundary, cutouts, setback envelope, protected tree,
    exterior shell, room fills (color-coded by type), door swing arcs, window glazing,
    room labels (name + area), and dimension lines (overall + per room).
  * If `png` is given, also writes a matplotlib site plan with a COMPLIANCE PANEL
    (lot area, 35% cap, footprint, utilization %, PASS badge) and a color LEGEND.

`cand` is a Stage-B candidate: {"house":[...], "entry":(x,y), "rooms":[...]}.
For a footprint-only (Stage A) preview, pass {"house":[...]} with empty/no rooms.
"""
import ezdxf

# locked lot context (same numbers as the Stage A / Stage B verifiers)
BBOX = (0, 0, 80, 88)
CUTOUTS = [(0, 0, 35, 8), (75, 0, 80, 8), (0, 84, 75, 88)]
TREE = (77.5, 86, 3 ** 0.5)
ENVELOPE = (5, 15, 75, 69)          # rough setback box (front dips to 15 in the notch)
LOT_AREA = 6420
CAP = 0.35 * LOT_AREA               # 2247

# room -> (matplotlib fill, AutoCAD ACI color)
STYLE = {
    "living":   ("#6fa8dc", 5),
    "kitchen":  ("#ffd966", 2),
    "bedroom":  ("#93c47d", 3),
    "bathroom": ("#e06666", 1),
    "hallway":  ("#b7b7b7", 8),
    "garage":   ("#8e7cc3", 6),
}


# ------------------------------------------------------------------ DXF
# Draw a closed rectangle polyline on a layer (optional lineweight).
def _rect(msp, layer, r, color=7, lw=None):
    x1, y1, x2, y2 = r
    att = {"layer": layer, "color": color}
    if lw is not None:
        att["lineweight"] = lw
    msp.add_lwpolyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], close=True, dxfattribs=att)


# Place a text label at (x,y).
def _txt(msp, s, x, y, h=1.4, color=7, layer="LABELS"):
    msp.add_text(s, dxfattribs={"layer": layer, "height": h, "color": color}).set_placement((x, y))


# Draw a door: leaf line + quarter-circle swing arc, oriented by which wall it's on.
def _door(msp, dx, dy, rc):
    x1, y1, x2, y2 = rc
    w = 2.5
    if dx in (x1, x2):                        # door on a vertical wall
        msp.add_line((dx, dy - w / 2), (dx, dy + w / 2), dxfattribs={"layer": "DOORS", "color": 6})
        a = (0, 90) if dx == x1 else (90, 180)
        msp.add_arc((dx, dy - w / 2), w, a[0], a[1], dxfattribs={"layer": "DOORS", "color": 6})
    else:                                     # door on a horizontal wall
        msp.add_line((dx - w / 2, dy), (dx + w / 2, dy), dxfattribs={"layer": "DOORS", "color": 6})
        a = (0, 90) if dy <= (y1 + y2) / 2 else (270, 360)
        msp.add_arc((dx - w / 2, dy), w, a[0], a[1], dxfattribs={"layer": "DOORS", "color": 6})


# Draw a window as 3 short parallel lines (glazing) on the named wall.
def _window(msp, side, wx, wy, span=3.0):
    h = span / 2
    if side in ("S", "N"):
        for o in (0, 0.35, -0.35):
            msp.add_line((wx - h, wy + o), (wx + h, wy + o),
                         dxfattribs={"layer": "WINDOWS", "color": 4})
    else:
        for o in (0, 0.35, -0.35):
            msp.add_line((wx + o, wy - h), (wx + o, wy + h),
                         dxfattribs={"layer": "WINDOWS", "color": 4})


def _dim(msp, x1, y1, x2, y2, text, off=0):
    """Simple aligned dimension line with tick ends + label."""
    msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": "DIMS", "color": 8})
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    _txt(msp, text, mx, my + 0.4 + off, 1.1, 8, "DIMS")


# Build the layered DXF (CAD) drawing: lot, cutouts, envelope, tree, shell, rooms, doors/windows, dims.
def _write_dxf(cand, path, title):
    doc = ezdxf.new(setup=True)
    msp = doc.modelspace()
    for name in ("LOT", "CUTOUT", "ENVELOPE", "TREE", "SHELL", "ROOMS", "LABELS",
                 "WINDOWS", "DOORS", "ENTRY", "DIMS", "ANNO"):
        if name not in doc.layers:
            doc.layers.add(name)                 # one CAD layer per element class

    _rect(msp, "LOT", BBOX, 7)
    for c in CUTOUTS:
        _rect(msp, "CUTOUT", c, 8)
    _rect(msp, "ENVELOPE", ENVELOPE, 9)
    cx, cy, r = TREE
    msp.add_circle((cx, cy), r, dxfattribs={"layer": "TREE", "color": 1})
    _txt(msp, "PROTECTED TREE", cx - 6, cy + r + 1, 1.0, 1, "TREE")

    for h in cand["house"]:
        _rect(msp, "SHELL", h, 7, lw=50)

    for rm in cand.get("rooms", []):
        col = STYLE.get(rm["type"], ("#dddddd", 7))[1]
        for rc in rm["rects"]:
            _rect(msp, "ROOMS", rc, col, lw=25)
            x1, y1, x2, y2 = rc
            _txt(msp, rm["type"].upper(), (x1 + x2) / 2 - 4, (y1 + y2) / 2 + 0.4, 1.4, col)
            _txt(msp, f"{(x2-x1)*(y2-y1):.0f} sf", (x1 + x2) / 2 - 3, (y1 + y2) / 2 - 1.6, 1.0, col)
        for w in rm.get("windows", []):
            _window(msp, w[0], float(w[1]), float(w[2]))
        for d in rm.get("doors", []):
            _door(msp, float(d[0]), float(d[1]), rm["rects"][0])

    # overall footprint dims (bounding box of the shell)
    xs = [p for h in cand["house"] for p in (h[0], h[2])]
    ys = [p for h in cand["house"] for p in (h[1], h[3])]
    bx1, bx2, by1, by2 = min(xs), max(xs), min(ys), max(ys)
    _dim(msp, bx1, by1 - 3, bx2, by1 - 3, f"{bx2 - bx1:.0f} ft")
    _dim(msp, bx1 - 3, by1, bx1 - 3, by2, f"{by2 - by1:.0f} ft")

    e = cand.get("entry")
    if e:
        msp.add_circle((float(e[0]), float(e[1])), 1.2, dxfattribs={"layer": "ENTRY", "color": 2})
        _txt(msp, "ENTRY", float(e[0]) + 1.5, float(e[1]) - 1, 1.0, 2, "ENTRY")
    _txt(msp, title, 0, 92, 3.0, 7, "ANNO")
    doc.saveas(path)
    print("wrote", path)


# ------------------------------------------------------------------ PNG
# Build the matplotlib site plan: same geometry as the DXF + a compliance panel and legend.
def _write_png(cand, png, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, Circle, Arc

    fig = plt.figure(figsize=(13, 8))
    ax = fig.add_axes([0.02, 0.05, 0.62, 0.9]); ax.set_aspect("equal")
    ax.set_xlim(-6, 96); ax.set_ylim(-6, 96); ax.axis("off")

    ax.add_patch(Rectangle((0, 0), 80, 88, fill=False, ec="#cc0000", lw=2))
    for (x1, y1, x2, y2) in CUTOUTS:
        ax.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, fc="#222", ec="none", alpha=.35))
    ex1, ey1, ex2, ey2 = ENVELOPE
    ax.add_patch(Rectangle((ex1, ey1), ex2 - ex1, ey2 - ey1, fill=False, ec="#888",
                           lw=.8, ls="--"))
    cx, cy, r = TREE
    ax.add_patch(Circle((cx, cy), r, fill=False, ec="#2e7d32", lw=1.2, ls="--"))
    ax.text(cx, cy + r + 1.2, "protected tree", color="#2e7d32", ha="center", fontsize=7)

    foot = 0.0
    for rm in cand.get("rooms", []):
        fc = STYLE.get(rm["type"], ("#ddd", 7))[0]
        for rc in rm["rects"]:
            x1, y1, x2, y2 = [float(v) for v in rc]
            foot += (x2 - x1) * (y2 - y1)
            ax.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, fc=fc, ec="#202020",
                                   lw=1.3, alpha=.85))
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.7, rm["type"].upper(),
                    ha="center", va="center", fontsize=6.5, weight="bold")
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 - 1.7, f"{(x2-x1)*(y2-y1):.0f} SF",
                    ha="center", va="center", fontsize=5.5)
        for w in rm.get("windows", []):
            s, wx, wy = w[0], float(w[1]), float(w[2])
            if s in ("S", "N"):
                ax.plot([wx - 1.5, wx + 1.5], [wy, wy], color="#1565c0", lw=2.5)
            else:
                ax.plot([wx, wx], [wy - 1.5, wy + 1.5], color="#1565c0", lw=2.5)
        for d in rm.get("doors", []):
            dx, dy = float(d[0]), float(d[1])
            ax.add_patch(Arc((dx, dy), 5, 5, angle=0, theta1=0, theta2=90,
                             color="#ef6c00", lw=1.0))

    for h in cand["house"]:
        x1, y1, x2, y2 = h
        ax.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, fill=(not cand.get("rooms")),
                               fc="#cfe8ef", ec="#006064", lw=2.5, alpha=.5))
        if not cand.get("rooms"):
            foot += (x2 - x1) * (y2 - y1)

    # overall dims
    xs = [p for h in cand["house"] for p in (h[0], h[2])]
    ys = [p for h in cand["house"] for p in (h[1], h[3])]
    bx1, bx2, by1, by2 = min(xs), max(xs), min(ys), max(ys)
    ax.annotate("", (bx1, by1 - 3), (bx2, by1 - 3), arrowprops=dict(arrowstyle="<->", color="#444"))
    ax.text((bx1 + bx2) / 2, by1 - 5, f"{bx2 - bx1:.0f} ft", ha="center", fontsize=7, color="#444")
    ax.annotate("", (bx1 - 3, by1), (bx1 - 3, by2), arrowprops=dict(arrowstyle="<->", color="#444"))
    ax.text(bx1 - 5, (by1 + by2) / 2, f"{by2 - by1:.0f} ft", va="center", rotation=90,
            fontsize=7, color="#444")

    e = cand.get("entry")
    if e:
        ax.plot(float(e[0]), float(e[1]), "o", color="#fbc02d", ms=8)
        ax.text(float(e[0]) + 1.8, float(e[1]) - 1, "ENTRY", fontsize=6, color="#f9a825")

    # compliance panel
    p = fig.add_axes([0.66, 0.05, 0.32, 0.9]); p.axis("off")
    util = foot / CAP * 100
    head = [
        ("SBC SITE PLAN", 16, "bold", "#0d47a1"),
        (title, 8, "normal", "#333"),
        ("", 6, "normal", "#333"),
        ("COMPLIANCE DATA", 11, "bold", "#1b5e20"),
        (f"Gross Lot Area      {LOT_AREA:,} SF", 9, "normal", "#222"),
        (f"Max Footprint 35%   {CAP:,.0f} SF", 9, "normal", "#222"),
        (f"Actual Footprint    {foot:,.0f} SF", 9, "normal", "#222"),
        (f"Utilization         {util:.1f}% of cap", 9, "normal", "#222"),
        ("", 6, "normal", "#222"),
        ("OK SBC COMPLIANT" if foot <= CAP + 1 else "X OVER CAP", 12, "bold",
         "#1b5e20" if foot <= CAP + 1 else "#b71c1c"),
        ("", 6, "normal", "#222"),
        ("LEGEND", 11, "bold", "#e65100"),
    ]
    y = 0.97
    for txt, sz, wt, col in head:
        p.text(0.0, y, txt, fontsize=sz, weight=wt, color=col, transform=p.transAxes)
        y -= 0.045 if txt else 0.025
    legend = [("Property line", "#cc0000"), ("Exterior shell", "#006064")] + \
             [(t.capitalize(), STYLE[t][0]) for t in ("living", "kitchen", "bedroom",
                                                      "bathroom", "hallway")] + \
             [("Door swing", "#ef6c00"), ("Window", "#1565c0"), ("Setback/tree", "#888")]
    for name, col in legend:
        p.add_patch(plt.Rectangle((0.0, y - 0.004), 0.04, 0.022, color=col,
                                  transform=p.transAxes, clip_on=False))
        p.text(0.06, y, name, fontsize=8, color="#222", transform=p.transAxes)
        y -= 0.032

    fig.savefig(png, dpi=120, bbox_inches="tight")
    plt.close(fig)
    print("wrote", png)


# Public entry: always write the DXF; optionally also a PNG. Returns the DXF path.
def draw(cand, dxf_path, png=None, title="House Layout v7 — FINAL"):
    _write_dxf(cand, dxf_path, title)
    if png:
        _write_png(cand, png, title)
    return dxf_path


if __name__ == "__main__":
    draw({"house": [(5, 23, 75, 55), (35, 15, 75, 23)]}, "footprint_preview.dxf",
         png="footprint_preview.png", title="Footprint preview")
