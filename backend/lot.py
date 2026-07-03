"""
Lot / zoning geometry for drawing (the LAND under the house + setbacks + tree).

Numbers come straight from the Stage-A verifier constants (solvers/z3_plot.py)
so the picture matches what Z3 actually checks. Only Seattle is encoded; other
cities return None until their z3_<city>.py exists.
"""
import solvers.z3_plot as zp


# ---------------------------------------------------------------------------
# Generic rectilinear-lot geometry (for user-drawn custom plots)
# ---------------------------------------------------------------------------
def shoelace_area(verts):
    n = len(verts)
    a = 0.0
    for i in range(n):
        x1, y1 = verts[i]
        x2, y2 = verts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def poly_bbox(verts):
    xs = [p[0] for p in verts]
    ys = [p[1] for p in verts]
    return [min(xs), min(ys), max(xs), max(ys)]


def _pt_in_poly(x, y, verts):
    """Ray-cast point-in-polygon (verts = closed rectilinear ring)."""
    n = len(verts)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = verts[i]
        xj, yj = verts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def poly_to_rects(verts):
    """Decompose a rectilinear polygon into axis-aligned rects via vertical slabs.
    Exact for rectilinear shapes."""
    xs = sorted({round(p[0], 6) for p in verts})
    ys = sorted({round(p[1], 6) for p in verts})
    rects = []
    for i in range(len(xs) - 1):
        x1, x2 = xs[i], xs[i + 1]
        cx = (x1 + x2) / 2
        j = 0
        while j < len(ys) - 1:
            y1 = ys[j]
            cy = (y1 + ys[j + 1]) / 2
            if _pt_in_poly(cx, cy, verts):
                # extend up while cells stay inside -> one tall rect
                k = j
                while k < len(ys) - 1 and _pt_in_poly(cx, (ys[k] + ys[k + 1]) / 2, verts):
                    k += 1
                rects.append((x1, y1, x2, ys[k]))
                j = k
            else:
                j += 1
    return rects


def _buildable_rect(bbox, setbacks, street):
    """Inset the lot bbox by setbacks; street edge uses front, opposite uses rear,
    the two perpendicular edges use side. Returns [x1,y1,x2,y2]."""
    x1, y1, x2, y2 = bbox
    f, r, s = setbacks["front"], setbacks["rear"], setbacks["side"]
    if street == "S":   return [x1 + s, y1 + f, x2 - s, y2 - r]
    if street == "N":   return [x1 + s, y1 + r, x2 - s, y2 - f]
    if street == "W":   return [x1 + f, y1 + s, x2 - r, y2 - s]
    if street == "E":   return [x1 + r, y1 + s, x2 - f, y2 - s]
    return [x1 + s, y1 + f, x2 - s, y2 - r]


def _clip(r, box):
    x1 = max(r[0], box[0]); y1 = max(r[1], box[1])
    x2 = min(r[2], box[2]); y2 = min(r[3], box[3])
    return [x1, y1, x2, y2] if (x2 > x1 and y2 > y1) else None


def build_lot(verts, setbacks, coverage_pct, street="S", tree=None):
    """Build a lot dict from a user-drawn rectilinear polygon (feet).

    buildable = the street-aware setback inset INTERSECTED with the plot polygon,
    so the legal area can never lie outside the plot (correct for L/T/notched lots)."""
    bbox = poly_bbox(verts)
    area = shoelace_area(verts)
    rects = poly_to_rects(verts)
    inset = _buildable_rect(bbox, setbacks, street)

    # legal buildable area = (plot rects) ∩ (inset rectangle), still rectilinear & disjoint
    brects = [c for c in (_clip(r, inset) for r in rects) if c]
    barea = sum((b[2] - b[0]) * (b[3] - b[1]) for b in brects)

    cap = coverage_pct / 100.0 * area
    return {
        "city": "custom",
        "units": "ft",
        "street": street,
        "bbox": bbox,
        "plot_verts": [list(v) for v in verts],
        "rects": [list(r) for r in rects],     # rectilinear decomposition (for Z3 containment)
        "cutouts": [],
        "notch_x": [bbox[0], bbox[2]],
        "setbacks": dict(setbacks),
        "buildable_rect": inset,               # raw inset bbox (reference)
        "buildable_rects": brects,             # LEGAL area: inset clipped to the plot (never outside)
        "buildable_area": barea,
        # legacy keys the renderer's dashed-setback drawing reads:
        "buildable": {"x": [inset[0], inset[2]], "rear_y": inset[3],
                      "front_notch_y": inset[1], "front_wing_y": inset[1]},
        "tree": tree,
        "cap_sqft": cap,
        "lot_area": area,
        "coverage_pct": coverage_pct,
    }


def seattle_lot():
    # Lot outline polygon (matches z3_plot bbox minus the SW/SE notches & north strip).
    # CCW, feet, origin bottom-left, North = +Y.
    plot_verts = [
        [0, 8], [0, 84], [75, 84], [75, 88], [80, 88],
        [80, 8], [75, 8], [75, 0], [35, 0], [35, 8],
    ]
    return {
        "city": "seattle",
        "units": "ft",
        "street": "south",
        "bbox": [zp.WEST, zp.SOUTH, zp.EAST, zp.TOP],
        "plot_verts": plot_verts,
        "cutouts": [list(c) for c in zp.CUTOUTS],
        "north_edge": zp.NORTH,
        "wing_floor": zp.WING_FLOOR,
        "notch_x": [zp.NOTCH_X1, zp.NOTCH_X2],
        "setbacks": {"front": zp.SET_FRONT, "rear": zp.SET_REAR, "side": zp.SET_SIDE},
        # buildable envelope (inset rectangle pieces) for the dashed setback lines:
        #   side:  x in [5, 75]
        #   rear:  y <= 69 (= 84 - 15)
        #   front: y >= 15 in notch (x 35..75), y >= 23 on wings
        "buildable": {
            "x": [zp.WEST + zp.SET_SIDE, zp.EAST - zp.SET_SIDE],
            "rear_y": zp.NORTH - zp.SET_REAR,
            "front_notch_y": zp.SOUTH + zp.SET_FRONT,        # 15 in the notch (floor y=0)
            "front_wing_y": zp.WING_FLOOR + zp.SET_FRONT,    # 23 on the wings (floor y=8)
        },
        "tree": {"cx": zp.TREE_CX, "cy": zp.TREE_CY, "r": (zp.TREE_R2) ** 0.5},
        "cap_sqft": float(zp.CAP),
        "lot_area": zp.LOT_AREA,
    }


# The original Seattle lot OUTLINE (same notched polygon the Seattle verifier uses), reused as
# the default drawable lot for the other cities. Each city keeps its OWN setbacks + coverage,
# so the buildable envelope differs while the land shape matches Seattle's.
SEATTLE_PLOT_VERTS = [
    [0, 8], [0, 84], [75, 84], [75, 88], [80, 88],
    [80, 8], [75, 8], [75, 0], [35, 0], [35, 8],
]
DEFAULT_LOT_CITIES = ("bellevue", "bothell", "redmond")


def get_lot(city):
    if city == "seattle":
        return seattle_lot()
    if city not in DEFAULT_LOT_CITIES:
        return None
    import cities                                          # lazy: cities does not import lot
    c = cities.get_city(city)
    lt = build_lot(SEATTLE_PLOT_VERTS, c["setbacks"], c["coverage"], street="S", tree=None)
    lt["city"] = city                                      # build_lot tags "custom"; restore id
    return lt
