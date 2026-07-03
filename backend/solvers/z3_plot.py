"""
Agent 2 (Stage A) — house FOOTPRINT verifier + area maximizer.   Z3 + exact rational.

Stage A locks ONLY the buildable house outline (the footprint). It does NOT look at
rooms/doors/windows -- that is Stage B (z3_interior.py).

Job:
  1. Prove the proposed footprint is legal under Seattle NR rules + this lot.
  2. Report how much footprint area is used vs the 35% coverage cap, and the headroom
     left, so Agent 1 can GROW toward the maximum legal footprint.

Diagnose only. Never emit coordinates -- Agent 1 re-derives every fix from the failed
constraint NAMES + the utilization number.

LOT (locked, feet, origin bottom-left, North = +Y):
  bounding box  x[0,80]  y[0,88]
  forbidden cutouts:
     SW notch    x[0,35]  y[0,8]
     SE notch    x[75,80] y[0,8]
     North strip x[0,75]  y[84,88]
  => south floor reaches y=0 ONLY in the central notch x[35,75]; the wings start at y=8.
  => real north boundary is y=84 for x<=75.
  protected tree: center (77.5, 86), keep-out radius sqrt(3).
  lot area = 6420 sq ft.  NR zone, lot >= 5000 sf -> coverage cap = 0.35 * 6420 = 2247 sq ft.

NR setbacks (from Seattle SBC md): front 15, rear 15, side 5.
  side:  x in [5, 75]
  rear:  y2 <= 84 - 15 = 69
  front: measured from the local south floor line ->
           y1 >= 15  in the notch  (x in [35,75])
           y1 >= 23  on a wing      (x < 35 or x > 75 ; floor at y=8)

CANDIDATE (Stage A) schema:
    footprint = {"house": [(x1,y1,x2,y2), ...]}     # union of axis-aligned rects
"""

from fractions import Fraction as F
from z3 import Solver, RealVal, And, Or, Not, If, unsat

# ----------------------------------------------------------------------------
# Locked lot / zoning numbers
# ----------------------------------------------------------------------------
WEST, EAST = 0, 80
SOUTH, TOP = 0, 88
NORTH = 84                      # real north boundary for x <= 75
WING_FLOOR = 8                  # wings start here; notch floor is 0
NOTCH_X1, NOTCH_X2 = 35, 75

SET_SIDE = 5
SET_REAR = 15
SET_FRONT = 15

CUTOUTS = [(0, 0, 35, 8), (75, 0, 80, 8), (0, 84, 75, 88)]
TREE_CX, TREE_CY, TREE_R2 = 77.5, 86, 3.0     # r = sqrt(3)

LOT_AREA = 6420
CAP = F(35, 100) * LOT_AREA                    # exact 2247
TARGET_UTIL = F(95, 100)                       # push footprint to >= 95% of cap

EPS = F(1, 10**6)


# ----------------------------------------------------------------------------
# Exact-rational helpers
# ----------------------------------------------------------------------------
def _fr(r):                                  # rect ints -> exact Fractions (no float drift)
    x1, y1, x2, y2 = r
    return F(x1), F(y1), F(x2), F(y2)


def _union_area(rects):
    """Exact union area; overlapping pieces counted once."""
    if not rects:
        return F(0)
    fr = [_fr(r) for r in rects]
    # break the plane into a grid on every rect edge; sum each cell whose center is covered
    xs = sorted({r[0] for r in fr} | {r[2] for r in fr})
    ys = sorted({r[1] for r in fr} | {r[3] for r in fr})
    total = F(0)
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2             # cell center x
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2         # cell center y
            if any(x1 < cx < x2 and y1 < cy < y2 for (x1, y1, x2, y2) in fr):
                total += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])   # covered cell -> add its area
    return total


def _share_wall(a, b):
    """Positive-length shared edge (corner-only touch rejected)."""
    ax1, ay1, ax2, ay2 = _fr(a)
    bx1, by1, bx2, by2 = _fr(b)
    xo = min(ax2, bx2) - max(ax1, bx1)
    yo = min(ay2, by2) - max(ay1, by1)
    return (xo > 0 and yo >= 0) or (xo >= 0 and yo > 0)


def _connected(rects):
    """One outline? Flood-fill across shared walls from piece 0; all must be reachable."""
    n = len(rects)
    if n <= 1:
        return n == 1
    seen, stack = {0}, [0]
    while stack:
        i = stack.pop()
        for j in range(n):
            if j not in seen and _share_wall(rects[i], rects[j]):
                seen.add(j); stack.append(j)
    return len(seen) == n


# ----------------------------------------------------------------------------
# Z3 per-rect legality predicates  (rect legal  <=>  Not(pred) is unsat)
# ----------------------------------------------------------------------------
# Core Z3 idiom: a rect is LEGAL iff its rule holds everywhere, i.e. the NEGATION is unsat
# (no counterexample point exists). This is a proof, not a sample.
def _valid(pred):
    s = Solver()
    s.add(Not(pred))
    return s.check() == unsat


def _R(r):                                   # rect -> Z3 Real constants
    x1, y1, x2, y2 = r
    return RealVal(x1), RealVal(y1), RealVal(x2), RealVal(y2)


# rect lies entirely outside a cutout box (on at least one side of it)
def _disjoint(rect, cut):
    ax1, ay1, ax2, ay2 = _R(rect)
    bx1, by1, bx2, by2 = cut
    return Or(ax2 <= bx1, ax1 >= bx2, ay2 <= by1, ay1 >= by2)


# P1: inside the bbox AND clear of every cutout (= inside the real lot polygon)
def _inside_lot(rect):
    x1, y1, x2, y2 = _R(rect)
    box = And(x1 >= WEST, x2 <= EAST, y1 >= SOUTH, y2 <= TOP, x1 < x2, y1 < y2)
    clear = And(*[_disjoint(rect, c) for c in CUTOUTS])
    return And(box, clear)


def _front_floor(rx1, rx2):
    """Local south floor line under a rect spanning [rx1, rx2]."""
    return SOUTH if (rx1 >= NOTCH_X1 and rx2 <= NOTCH_X2) else WING_FLOOR


# P2: inside the setback envelope. Front uses the LOCAL floor (notch=0 -> 15, wing=8 -> 23).
def _setbacks(rect):
    x1, y1, x2, y2 = _R(rect)
    rx1, _, rx2, _ = rect
    floor = _front_floor(rx1, rx2)
    return And(x1 >= WEST + SET_SIDE,
               x2 <= EAST - SET_SIDE,
               y2 <= NORTH - SET_REAR,
               y1 >= floor + SET_FRONT)


# P3: nearest point of rect to the tree center is >= keep-out radius (squared, exact).
# If() clamps the tree center onto the rect to find that closest point.
def _clears_tree(rect):
    x1, y1, x2, y2 = _R(rect)
    cx = If(TREE_CX < x1, x1, If(TREE_CX > x2, x2, RealVal(TREE_CX)))
    cy = If(TREE_CY < y1, y1, If(TREE_CY > y2, y2, RealVal(TREE_CY)))
    return (cx - TREE_CX) ** 2 + (cy - TREE_CY) ** 2 >= TREE_R2


# ----------------------------------------------------------------------------
# Diagnostics (NO coordinates)
# ----------------------------------------------------------------------------
DIAG = {
    "P1_inside_lot": "A house piece leaves the buildable lot. bbox x[0,80] y[0,88]; clear "
                     "cutouts SW x[0,35]y[0,8], SE x[75,80]y[0,8], North x[0,75]y[84,88]. "
                     "North edge is y=84 for x<=75.",
    "P2_setbacks":   "A piece breaks NR setbacks (front 15 / rear 15 / side 5). Side: x in "
                     "[5,75]. Rear: y2 <= 69. Front: y1 >= 15 in the notch (x in [35,75]); "
                     "y1 >= 23 on a wing (x<35 or x>75, floor at y=8).",
    "P3_clears_tree":"A piece enters the tree keep-out (center (77.5,86), r=sqrt(3)).",
    "P4_coverage":   "Footprint exceeds the 35% cap (2247 sq ft). Shrink. Overlaps count once.",
    "P5_connected":  "Footprint is not ONE connected outline. Adjacent pieces must share a "
                     "positive-length wall (no gaps, no corner-only touches).",
    "P6_underbuilt": "Footprint is legal but too small. Grow toward the 2247 sq ft cap "
                     "(target >= 95%). Extend pieces / add a piece inside the setback envelope.",
    "P7_nonrect":    "Footprint is a plain rectangle. Make it a rectilinear polygon (L / T / U "
                     "/ Z / cross): use >=2 abutting pieces with at least one concave corner so "
                     "the union does NOT fill its bounding box.",
}

ORDER = [
    ("P1_inside_lot", "P1 inside lot",        "Z3"),
    ("P2_setbacks",   "P2 setbacks 15/15/5",  "Z3"),
    ("P3_clears_tree","P3 clears tree",       "Z3"),
    ("P4_coverage",   "P4 coverage <=2247",   "Exact"),
    ("P5_connected",  "P5 one outline",       "Computed"),
    ("P7_nonrect",    "P7 rectilinear poly",  "Exact"),
    ("P6_underbuilt", "P6 area maximized",    "Exact"),
]


# Agent 2 entry point: check P1-P7, print the report, return the list of FAILED names.
def verify(footprint):
    house = footprint["house"]
    failed = []

    # P1-P3: Z3-proven per-rect predicates (every piece must satisfy each)
    if not all(_valid(_inside_lot(r)) for r in house):
        failed.append("P1_inside_lot")
    if not all(_valid(_setbacks(r)) for r in house):
        failed.append("P2_setbacks")
    if not all(_valid(_clears_tree(r)) for r in house):
        failed.append("P3_clears_tree")

    area = _union_area(house)
    if area > CAP + EPS:                 # P4: coverage cap (exact)
        failed.append("P4_coverage")
    if not _connected(house):           # P5: one connected outline
        failed.append("P5_connected")

    # P7 rectilinear (non-rectangular) outline: union must NOT fill its bounding box.
    xs = [p for h in house for p in (h[0], h[2])]
    ys = [p for h in house for p in (h[1], h[3])]
    bbox_area = (F(max(xs)) - F(min(xs))) * (F(max(ys)) - F(min(ys))) if house else F(0)
    if len(house) < 2 or abs(area - bbox_area) < EPS:
        failed.append("P7_nonrect")

    util = (area / CAP) if CAP else F(0)            # fraction of the cap used
    legal_so_far = not failed                       # only flag underbuilt once it's legal
    if legal_so_far and util < TARGET_UTIL:         # P6: legal but too small -> grow toward 95%
        failed.append("P6_underbuilt")

    headroom = CAP - area                           # area left under the cap
    print("=== Agent 2 (Stage A) footprint report — Z3 + exact ===")
    print(f"  pieces={len(house)}  footprint={float(area):.1f} sq ft  cap={float(CAP):.0f}  "
          f"utilization={float(util)*100:.1f}%  headroom={float(headroom):.1f} sq ft")
    for key, name, typ in ORDER:
        print(f"  [{'FAIL' if key in failed else 'PASS'}] {name:20s} ({typ})")
    print(f"  ---> {len(ORDER) - len(failed)}/{len(ORDER)} passed.")
    if failed:
        print("  Feedback for Agent 1 (NO coordinates):")
        for f in failed:
            print(f"    - {f}: {DIAG[f]}")
    else:
        print("  Footprint LEGAL and MAXIMIZED. Lock it and proceed to Stage B (interior).")
    print()
    return failed


if __name__ == "__main__":
    # quick self-test: L-shape, 2140 sq ft (95.2% of cap), non-rectangular
    demo = {"house": [(5, 23, 75, 49), (35, 15, 75, 23)]}
    verify(demo)
