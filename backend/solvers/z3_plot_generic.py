"""
Generic Stage-A footprint verifier for a USER-DRAWN rectilinear lot.

Unlike z3_plot.py (Seattle hard-coded constants), this builds a verifier from a
runtime `lot` dict (see lot.build_lot): polygon rects, bbox, setbacks (street-aware
buildable rectangle), coverage cap, optional tree keep-out.

verify(footprint) -> failed[]  (and prints a report, same shape as z3_plot) so the
pipeline's no-leak feedback loop works unchanged.

Setback model (documented): measured from the lot BOUNDING BOX edges — street edge
uses `front`, opposite uses `rear`, the two perpendicular edges use `side`. The
footprint must also lie inside the actual (possibly non-convex) lot polygon.
"""
from fractions import Fraction as F

EPS = F(1, 10 ** 6)


def _fr(r):
    x1, y1, x2, y2 = r
    return F(x1), F(y1), F(x2), F(y2)


def _union_area(rects):
    if not rects:
        return F(0)
    fr = [_fr(r) for r in rects]
    xs = sorted({r[0] for r in fr} | {r[2] for r in fr})
    ys = sorted({r[1] for r in fr} | {r[3] for r in fr})
    total = F(0)
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2
            if any(x1 < cx < x2 and y1 < cy < y2 for (x1, y1, x2, y2) in fr):
                total += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return total


# Exact area of rect ∩ (union of lot_rects). If it equals the rect's own area, the rect is
# wholly inside that union (used for P1 inside-lot and P2 inside-buildable, no Z3 needed).
def _inter_area(rect, lot_rects):
    """Exact area of rect ∩ (union of lot_rects)."""
    rx1, ry1, rx2, ry2 = _fr(rect)
    lot = [_fr(r) for r in lot_rects]
    xs = sorted({rx1, rx2} | {v for r in lot for v in (r[0], r[2]) if rx1 <= v <= rx2})
    ys = sorted({ry1, ry2} | {v for r in lot for v in (r[1], r[3]) if ry1 <= v <= ry2})
    total = F(0)
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2
            if any(x1 < cx < x2 and y1 < cy < y2 for (x1, y1, x2, y2) in lot):
                total += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return total


def _rect_area(r):
    x1, y1, x2, y2 = _fr(r)
    return (x2 - x1) * (y2 - y1)


def _connected(rects):
    n = len(rects)
    if n <= 1:
        return n == 1
    def share(a, b):
        ax1, ay1, ax2, ay2 = a; bx1, by1, bx2, by2 = b
        xo = min(ax2, bx2) - max(ax1, bx1)
        yo = min(ay2, by2) - max(ay1, by1)
        return (xo > 0 and yo >= 0) or (xo >= 0 and yo > 0)
    seen, stack = {0}, [0]
    while stack:
        i = stack.pop()
        for j in range(n):
            if j not in seen and share(rects[i], rects[j]):
                seen.add(j); stack.append(j)
    return len(seen) == n


# True if rect fits within a single buildable bbox b (tolerant compare).
def _in_buildable(rect, b):
    x1, y1, x2, y2 = rect
    return x1 >= b[0] - 1e-9 and y1 >= b[1] - 1e-9 and x2 <= b[2] + 1e-9 and y2 <= b[3] + 1e-9


# True if rect's closest point to the tree center is >= keep-out radius (same idea as z3_plot._clears_tree).
def _clears_tree(rect, tree):
    if not tree:
        return True
    x1, y1, x2, y2 = rect
    cx = min(max(tree["cx"], x1), x2)            # clamp tree center onto the rect -> nearest point
    cy = min(max(tree["cy"], y1), y2)
    return (cx - tree["cx"]) ** 2 + (cy - tree["cy"]) ** 2 >= tree["r"] ** 2 - 1e-9


DIAG = {
    "P1_inside_lot": "A house piece leaves the lot polygon. Keep every piece inside the drawn plot.",
    "P2_setbacks":   "A piece breaks the setback envelope (front/rear/side from the lot edges). "
                     "Stay inside the dashed buildable rectangle.",
    "P3_clears_tree":"A piece enters the tree keep-out circle.",
    "P4_coverage":   "Footprint exceeds the coverage cap. Shrink (overlaps count once).",
    "P5_connected":  "Footprint is not ONE connected outline. Pieces must share a positive-length wall.",
}
ORDER = [("P1_inside_lot", "P1 inside lot", "Exact"),
         ("P2_setbacks", "P2 setbacks", "Exact"),
         ("P3_clears_tree", "P3 clears tree", "Exact"),
         ("P4_coverage", "P4 coverage cap", "Exact"),
         ("P5_connected", "P5 one outline", "Computed")]


def make_verifier(lot):
    """Return a verify(footprint)->failed closure bound to this lot dict."""
    # capture this lot's geometry once; the returned verify() closes over these
    lot_rects = lot["rects"]
    build_rects = lot.get("buildable_rects") or [lot["buildable_rect"]]
    tree = lot.get("tree")
    cap = F(lot["cap_sqft"]).limit_denominator(10 ** 6)
    has_tree = bool(tree)

    def verify(footprint):
        house = footprint["house"]
        failed = []

        # P1: every rect fully inside the lot polygon (inter-area == own area)
        if not all(_inter_area(r, lot_rects) == _rect_area(r) for r in house):
            failed.append("P1_inside_lot")
        # P2 setback: each house rect must lie wholly within the (plot-clipped) legal buildable area
        if not all(_inter_area(r, build_rects) == _rect_area(r) for r in house):
            failed.append("P2_setbacks")
        if has_tree and not all(_clears_tree(r, tree) for r in house):   # P3 (only if lot has a tree)
            failed.append("P3_clears_tree")

        area = _union_area(house)
        if area > cap + EPS:                     # P4 coverage cap
            failed.append("P4_coverage")
        if not _connected(house):                # P5 one connected outline
            failed.append("P5_connected")

        util = (area / cap) if cap else F(0)
        print("=== Agent 2 (Stage A · custom lot) footprint report — exact ===")
        print(f"  pieces={len(house)}  footprint={float(area):.1f} sq ft  cap={float(cap):.0f}  "
              f"utilization={float(util)*100:.1f}%  headroom={float(cap-area):.1f} sq ft")
        order = ORDER if has_tree else [o for o in ORDER if o[0] != "P3_clears_tree"]
        for key, name, typ in order:
            print(f"  [{'FAIL' if key in failed else 'PASS'}] {name:18s} ({typ})")
        print(f"  ---> {len(order) - len(failed)}/{len(order)} passed.")
        if failed:
            print("  Feedback for Agent 1 (NO coordinates):")
            for f in failed:
                print(f"    - {f}: {DIAG[f]}")
        else:
            print("  Footprint LEGAL on the custom lot. Lock it and proceed to Stage B.")
        print()
        return failed

    return verify
