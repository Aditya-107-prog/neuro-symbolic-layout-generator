"""
Agent 2 (Stage B) — INTERIOR layout verifier.   Z3 + exact rational.

Stage B runs AFTER Stage A has locked the footprint. It checks that the rooms tile that
fixed footprint and that their arrangement is realistic (living at the SOUTH entry, baths
inside/next to bedrooms, two baths well apart, baths smallest, hallways connecting
components, one window per exterior wall, doors on shared walls, every room reachable, no
walking through a bedroom/bath, bedrooms roughly square — 18 constraints I1-I18).

Diagnose only -- return the NAMES of failed constraints (+ room-area %s in the report).
No coordinates. Agent 1 re-derives every fix and re-checks by hand.

Same lot as Stage A (see z3_plot.py header). The "carpet area" used for room-size
percentages is the footprint union area (the locked house area).

CANDIDATE (Stage B) schema:
    interior = {
        "house": [(x1,y1,x2,y2), ...],          # the LOCKED footprint from Stage A
        "entry": (x, y),                         # one point on the south house wall
        "rooms": [
            {"type": "living"|"kitchen"|"bedroom"|"bathroom"|"hallway",
             "rects":   [(x1,y1,x2,y2), ...],
             "windows": [("S"|"N"|"W"|"E", x, y), ...],   # one per EXTERIOR wall
             "doors":   [(x, y), ...]},                   # on SHARED walls
            ...
        ],
    }
"""

from fractions import Fraction as F

SIDES = ("S", "N", "W", "E")
EPS = F(1, 10**6)

# program mix
QUOTA_EXACT = {"living": 1, "kitchen": 1, "bathroom": 2, "garage": 1, "bedroom": 3}
QUOTA_MIN = {"hallway": 1}
WINDOW_TYPES = ("living", "kitchen", "bedroom", "bathroom")
STRICT_WIN = ("living", "kitchen", "bedroom")   # one window per exterior wall; bathroom needs only >=1
SIZED = ("living", "kitchen", "bedroom")        # rooms a bathroom must be smaller than
TERMINAL = ("bedroom", "bathroom", "garage")    # dead-end rooms (no walk-through)

# room-size bands (fraction of footprint/carpet area)
LIVING_BAND = (F(15, 100), F(25, 100))          # ~20%
KITCHEN_BAND = (F(10, 100), F(20, 100))         # ~15%
BATH_MAX = F(8, 100)                            # each bath <= 8% of carpet
MIN_BATH_DIST2 = F(15) ** 2                     # two baths' centers >= 15 ft apart
GARAGE_BAND = (200, 480)                         # car-sized: 1-car ~200, 2-car ~440 sq ft
BEDROOM_RATIO_MAX = F(2)                          # bedroom bbox: long side <= 2x short side (no skinny rooms)

# garage front setback (SBC): >= 20 ft from the local south floor line
GARAGE_FRONT = 20
NOTCH_X1, NOTCH_X2 = 35, 75
WING_FLOOR = 8


def _front_floor(rx1, rx2):
    """Local south floor line under a rect spanning [rx1, rx2]: 0 in the notch, 8 on a wing."""
    return 0 if (rx1 >= NOTCH_X1 and rx2 <= NOTCH_X2) else WING_FLOOR


# ----------------------------------------------------------------------------
# exact-rational geometry
# ----------------------------------------------------------------------------
def _fr(r):                                  # rect -> exact Fractions
    x1, y1, x2, y2 = r
    return F(x1), F(y1), F(x2), F(y2)


def _area(r):                                # rect area
    x1, y1, x2, y2 = _fr(r)
    return (x2 - x1) * (y2 - y1)


def _center(r):                              # rect centroid
    x1, y1, x2, y2 = _fr(r)
    return (x1 + x2) / 2, (y1 + y2) / 2


# Exact union area (grid-cell sweep; overlaps counted once). Same trick as z3_plot.
def _union_area(rects):
    if not rects:
        return F(0)
    fr = [_fr(r) for r in rects]
    xs = sorted({r[0] for r in fr} | {r[2] for r in fr})
    ys = sorted({r[1] for r in fr} | {r[3] for r in fr})
    tot = F(0)
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2
            if any(x1 < cx < x2 and y1 < cy < y2 for (x1, y1, x2, y2) in fr):
                tot += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return tot


def _uncovered_boxes(house, rects):
    """Sub-rectangles INSIDE the footprint that no room covers (the blank gaps). Localizes I3."""
    fr_h = [_fr(r) for r in house]
    fr_r = [_fr(r) for r in rects]
    xs = sorted({v for r in fr_h + fr_r for v in (r[0], r[2])})
    ys = sorted({v for r in fr_h + fr_r for v in (r[1], r[3])})
    blanks = []
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2
            in_house = any(x1 < cx < x2 and y1 < cy < y2 for x1, y1, x2, y2 in fr_h)
            in_room = any(x1 < cx < x2 and y1 < cy < y2 for x1, y1, x2, y2 in fr_r)
            if in_house and not in_room:
                blanks.append((xs[i], ys[j], xs[i + 1], ys[j + 1]))
    return blanks


# True if two rects share positive AREA (used for I2 disjointness).
def _overlap(a, b):
    ax1, ay1, ax2, ay2 = _fr(a)
    bx1, by1, bx2, by2 = _fr(b)
    return (min(ax2, bx2) - max(ax1, bx1)) > 0 and (min(ay2, by2) - max(ay1, by1)) > 0


# True if two rects share a positive-length WALL (touch along an edge, not just a corner).
def _share_wall(a, b):
    ax1, ay1, ax2, ay2 = _fr(a)
    bx1, by1, bx2, by2 = _fr(b)
    xo = min(ax2, bx2) - max(ax1, bx1)
    yo = min(ay2, by2) - max(ay1, by1)
    return (xo > 0 and yo >= 0) or (xo >= 0 and yo > 0)


# True if any rect of room a shares a wall with any rect of room b.
def _rooms_share(a, b):
    return any(_share_wall(ra, rb) for ra in a["rects"] for rb in b["rects"])


# True if point is strictly inside the house union (used to tell interior vs exterior walls).
def _point_in_house(px, py, house):
    for x1, y1, x2, y2 in (_fr(h) for h in house):
        if x1 < px < x2 and y1 < py < y2:
            return True
    return False


def _exterior_side(rect, side, house):
    """side is exterior if a point just outside its midpoint is not inside the house."""
    x1, y1, x2, y2 = _fr(rect)
    d = EPS * 100
    if side == "S":
        mx, my = (x1 + x2) / 2, y1 - d
    elif side == "N":
        mx, my = (x1 + x2) / 2, y2 + d
    elif side == "W":
        mx, my = x1 - d, (y1 + y2) / 2
    else:
        mx, my = x2 + d, (y1 + y2) / 2
    return not _point_in_house(mx, my, house)


# True if window (side, x, y) actually sits on that named wall of rect.
def _window_on_side(win, rect):
    side, wx, wy = win[0], F(win[1]), F(win[2])
    x1, y1, x2, y2 = _fr(rect)
    if side == "S":
        return wy == y1 and x1 <= wx <= x2
    if side == "N":
        return wy == y2 and x1 <= wx <= x2
    if side == "W":
        return wx == x1 and y1 <= wy <= y2
    return wx == x2 and y1 <= wy <= y2          # E


# True if point lies on rect's perimeter (used for door placement / adjacency).
def _on_boundary(px, py, rect):
    x1, y1, x2, y2 = _fr(rect)
    return ((px == x1 or px == x2) and y1 <= py <= y2) or \
           ((py == y1 or py == y2) and x1 <= px <= x2)


# True if point is on the boundary of any rect of a room.
def _room_on_boundary(px, py, rm):
    return any(_on_boundary(px, py, rc) for rc in rm["rects"])


def _covered_by_union(rect, cover):
    """Seam-safe: rect is inside the union iff adding it does not grow the union area
    (a rect straddling the shared edge of two abutting pieces is still fully covered)."""
    return abs(_union_area(list(cover) + [rect]) - _union_area(list(cover))) <= EPS


def _adjacency(rooms):
    """Edge i-j if a door of either room lies on the shared wall of both, OR both are
    hallways sharing a wall (halls are open to each other)."""
    n = len(rooms)
    adj = {i: set() for i in range(n)}
    for i, rm in enumerate(rooms):
        for d in rm.get("doors", []):
            dx, dy = F(d[0]), F(d[1])
            for j, om in enumerate(rooms):
                if j != i and _room_on_boundary(dx, dy, rm) and _room_on_boundary(dx, dy, om):
                    adj[i].add(j); adj[j].add(i)
    for i in range(n):
        for j in range(i + 1, n):
            if rooms[i]["type"] == "hallway" and rooms[j]["type"] == "hallway" \
                    and _rooms_share(rooms[i], rooms[j]):
                adj[i].add(j); adj[j].add(i)
    return adj


# Flood-fill the adjacency graph from `start`; returns the set of reachable rooms (for I14).
def _reach(start, adj):
    seen, stack = {start}, [start]
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if v not in seen:
                seen.add(v); stack.append(v)
    return seen


# ----------------------------------------------------------------------------
# diagnostics
# ----------------------------------------------------------------------------
DIAG = {
    "I1_rooms_inside":  "A room rect is not fully inside the locked footprint. Keep every rect "
                        "within the house union.",
    "I2_disjoint":      "Two rooms overlap in area. Interiors must be pairwise disjoint "
                        "(shared walls OK, shared area not).",
    "I3_tile":          "Rooms do not tile the footprint exactly (blank space or spill). Their "
                        "union area must equal the locked footprint area.",
    "I4_program":       "Wrong room mix. Need exactly 1 living + 1 kitchen + 2 bathroom + "
                        "1 garage + exactly 3 bedrooms, and at least 1 hallway.",
    "I5_living_entry":  "The living room must own the entry. Put the entry on the south wall of "
                        "the living room (real homes open into the living room).",
    "I6_living_size":   "Living room must be ~20% of the carpet area (15-25%). Resize it.",
    "I7_kitchen_size":  "Kitchen must be ~15% of the carpet area (10-20%). Resize it.",
    "I8_bath_bedroom":  "Each bathroom must share a wall with a bedroom (en-suite / adjacent).",
    "I9_baths_apart":   "The two bathrooms are too close (centers < 15 ft apart). Separate them.",
    "I10_bath_small":   "Each bathroom must be strictly smaller than every living/kitchen/"
                        "bedroom (and <= 8% of carpet).",
    "I11_hallway":      "Need a hallway/corridor that shares a wall with 2+ rooms and actually "
                        "connects components.",
    "I12_windows":      "Window placement wrong. living/kitchen/bedroom need ONE window per "
                        "EXTERIOR wall; a bathroom needs only >=1 window (if it has any exterior "
                        "wall). NO window may sit on an interior (shared) wall.",
    "I13_doors":        "Door placement wrong. Each room needs >=1 door, every door on a wall "
                        "shared with another room. The living's south entry door is the only "
                        "allowed exterior door.",
    "I14_circulation":  "A room is unreachable from the entry. Connect every room via a chain of "
                        "doors (halls are open to each other).",
    "I15_no_passthru":  "A bedroom/bathroom/garage is used as a corridor (links 2 other rooms). "
                        "They must be dead-ends; route circulation through halls.",
    "I16_garage_door":  "Garage problem. Need exactly 1 garage, connected to the house by a "
                        "door, and that door must NOT open into a bedroom or bathroom (open it "
                        "to a hall/kitchen/living/mudroom).",
    "I17_garage_front": "Garage placement wrong. The garage must face south (a south EXTERIOR "
                        "wall on the footprint edge, for the driveway) and be car-sized "
                        "(200-480 sq ft).",
    "I18_bed_aspect":   "A bedroom is too long/skinny. Each bedroom's bounding box longest side "
                        "must be <= 2x its shortest side (keep rooms roughly square, not "
                        "corridor-shaped). Reshape it.",
}

ORDER = [
    ("I1_rooms_inside", "I1 rooms inside",     "Z3"),
    ("I2_disjoint",     "I2 rooms disjoint",   "Exact"),
    ("I3_tile",         "I3 tiles footprint",  "Exact"),
    ("I4_program",      "I4 room mix",         "Structural"),
    ("I5_living_entry", "I5 living at entry",  "Computed"),
    ("I6_living_size",  "I6 living ~20%",      "Exact"),
    ("I7_kitchen_size", "I7 kitchen ~15%",     "Exact"),
    ("I8_bath_bedroom", "I8 bath by bedroom",  "Computed"),
    ("I9_baths_apart",  "I9 baths >=15 apart", "Exact"),
    ("I10_bath_small",  "I10 bath smallest",   "Exact"),
    ("I11_hallway",     "I11 hallway connects","Computed"),
    ("I12_windows",     "I12 window per wall", "Computed"),
    ("I13_doors",       "I13 doors on shared", "Computed"),
    ("I14_circulation", "I14 all reachable",   "Computed"),
    ("I15_no_passthru", "I15 no thru priv",    "Computed"),
    ("I16_garage_door", "I16 garage door ok",  "Computed"),
    ("I17_garage_front","I17 garage south+size","Z3/Exact"),
    ("I18_bed_aspect",  "I18 bedroom aspect",   "Exact"),
]


# Agent 2 (Stage B) entry point: check I1-I18, print the report, return the FAILED names.
# `extra` collects richer location-pointer hints (always into the model's OWN coords, never fixes).
def verify(interior):
    house = interior["house"]
    entry = interior.get("entry")
    rooms = interior.get("rooms", [])
    failed = []

    carpet = _union_area(house)                  # locked footprint area = denominator for room %s
    all_rects = [rc for rm in rooms for rc in rm["rects"]]
    owner = [rm["type"] for rm in rooms for rc in rm["rects"]]   # room type per rect (for hints)
    owner_idx = [i for i, rm in enumerate(rooms) for rc in rm["rects"]]
    bath_rects = [rc for rm in rooms if rm["type"] == "bathroom" for rc in rm["rects"]]
    bed_rooms = [rm for rm in rooms if rm["type"] == "bedroom"]
    sized_rects = [rc for rm in rooms if rm["type"] in SIZED for rc in rm["rects"]]
    extra = {}                                                  # failed-name -> richer hint string

    # I1
    spill = sorted({owner[k] for k, rc in enumerate(all_rects) if not _covered_by_union(rc, house)})
    if spill:
        failed.append("I1_rooms_inside")
        extra["I1_rooms_inside"] = "rooms with a rect OUTSIDE the footprint: " + ", ".join(spill)
    # I2  -- report WHICH room pairs overlap and the OVERLAP BOX (the model's own coords)
    overlaps = []
    for i in range(len(all_rects)):
        for j in range(i + 1, len(all_rects)):
            if owner_idx[i] != owner_idx[j] and _overlap(all_rects[i], all_rects[j]):
                ax1, ay1, ax2, ay2 = _fr(all_rects[i]); bx1, by1, bx2, by2 = _fr(all_rects[j])
                ox1, oy1 = max(ax1, bx1), max(ay1, by1)
                ox2, oy2 = min(ax2, bx2), min(ay2, by2)
                overlaps.append(f"{owner[i]}<->{owner[j]} overlap at "
                                f"x[{float(ox1):.0f},{float(ox2):.0f}] y[{float(oy1):.0f},{float(oy2):.0f}]")
    if overlaps:
        failed.append("I2_disjoint")
        extra["I2_disjoint"] = "; ".join(sorted(set(overlaps)))
    # I3  -- report the BLANK boxes (footprint not covered) and any SPILL rects (outside footprint)
    room_union = _union_area(all_rects)
    if abs(room_union - carpet) > EPS:
        failed.append("I3_tile")
        blanks = _uncovered_boxes(house, all_rects)
        spill = sorted({owner[k] for k, rc in enumerate(all_rects) if not _covered_by_union(rc, house)})
        msg = []
        if blanks:
            msg.append("BLANK (uncovered) boxes: "
                       + "; ".join(f"x[{float(a):.0f},{float(c):.0f}] y[{float(b):.0f},{float(d):.0f}]"
                                   for a, b, c, d in blanks[:6]))
        if spill:
            msg.append("rooms spilling OUTSIDE the footprint: " + ", ".join(spill))
        diff = float(room_union - carpet)
        msg.append(f"rooms cover {float(room_union):.0f} vs footprint {float(carpet):.0f} sq ft "
                   f"({'+' if diff>=0 else ''}{diff:.0f})")
        extra["I3_tile"] = " | ".join(msg)
    # I4
    counts = {}
    for rm in rooms:
        counts[rm["type"]] = counts.get(rm["type"], 0) + 1
    ok = all(counts.get(k, 0) == v for k, v in QUOTA_EXACT.items()) and \
        all(counts.get(k, 0) >= v for k, v in QUOTA_MIN.items())
    if not ok:
        failed.append("I4_program")
    # I5  -- entry must sit on the living room's SOUTH wall AND that wall must be the footprint's
    #        south EXTERIOR edge (street side). Stops the living drifting to the north.
    living_entry = False
    if entry is not None:
        ex, ey = F(entry[0]), F(entry[1])
        for rm in rooms:
            if rm["type"] == "living":
                for rc in rm["rects"]:
                    x1, y1, x2, y2 = _fr(rc)
                    if y1 == ey and x1 <= ex <= x2 and _exterior_side(rc, "S", house):
                        living_entry = True
    if not living_entry:
        failed.append("I5_living_entry")
        extra["I5_living_entry"] = ("entry must be on the LIVING room's south wall, and that wall "
                                    "must be on the footprint's south (street) exterior edge")
    # I6 / I7  (size bands)
    def _type_area(t):
        return sum((_area(rc) for rm in rooms if rm["type"] == t for rc in rm["rects"]), F(0))
    if carpet > 0:
        la = _type_area("living") / carpet
        if not (LIVING_BAND[0] <= la <= LIVING_BAND[1]):
            failed.append("I6_living_size")
        ka = _type_area("kitchen") / carpet
        if not (KITCHEN_BAND[0] <= ka <= KITCHEN_BAND[1]):
            failed.append("I7_kitchen_size")
    else:
        failed += ["I6_living_size", "I7_kitchen_size"]
    # I8
    if not bath_rects or not all(
            any(_share_wall(b, bd) for bdr in bed_rooms for bd in bdr["rects"])
            for b in bath_rects):
        failed.append("I8_bath_bedroom")
    # I9
    apart = True
    for i in range(len(bath_rects)):
        for j in range(i + 1, len(bath_rects)):
            (ax, ay), (bx, by) = _center(bath_rects[i]), _center(bath_rects[j])
            if (ax - bx) ** 2 + (ay - by) ** 2 < MIN_BATH_DIST2:
                apart = False
    if not apart:
        failed.append("I9_baths_apart")
    # I10
    bath_small = bool(bath_rects) and bool(sized_rects)
    if bath_small:
        mx_bath = max(_area(b) for b in bath_rects)
        bath_small = mx_bath < min(_area(r) for r in sized_rects) and \
            mx_bath <= BATH_MAX * carpet
    if not bath_small:
        failed.append("I10_bath_small")
    # I11
    hall_rects = [rc for rm in rooms if rm["type"] == "hallway" for rc in rm["rects"]]
    others = [rc for rm in rooms if rm["type"] != "hallway" for rc in rm["rects"]]
    if not any(sum(1 for o in others if _share_wall(h, o)) >= 2 for h in hall_rects):
        failed.append("I11_hallway")
    # I12  windows: no window on an interior wall (all rooms); living/kitchen/bedroom need one
    #       per EXTERIOR wall; a bathroom needs only >=1 window if it has any exterior wall.
    win_ok = True
    win_hint = []
    for rm in rooms:
        wins = rm.get("windows", [])
        for w in wins:
            on_ext = any(_window_on_side(w, rc) and _exterior_side(rc, w[0], house)
                         for rc in rm["rects"])
            if not on_ext:
                win_ok = False
                win_hint.append(f"{rm['type']} window {w[0]}@({w[1]},{w[2]}) is NOT on an exterior wall")
        if rm["type"] in STRICT_WIN:
            for rc in rm["rects"]:
                for s in SIDES:
                    if _exterior_side(rc, s, house):
                        cnt = sum(1 for w in wins if w[0] == s and _window_on_side(w, rc))
                        if cnt != 1:
                            win_ok = False
                            x1, y1, x2, y2 = _fr(rc)
                            win_hint.append(f"{rm['type']} rect x[{float(x1):.0f},{float(x2):.0f}]"
                                            f" y[{float(y1):.0f},{float(y2):.0f}] has {cnt} windows on "
                                            f"its exterior {s} wall (need exactly 1)")
        elif rm["type"] == "bathroom":
            has_ext = any(_exterior_side(rc, s, house) for rc in rm["rects"] for s in SIDES)
            if has_ext and len(wins) < 1:           # at least one window, not one per wall
                win_ok = False
                win_hint.append(f"{rm['type']} touches an exterior wall but has 0 windows (need >=1)")
    if not win_ok:
        failed.append("I12_windows")
        if win_hint:
            extra["I12_windows"] = "; ".join(win_hint[:6])
    # I13  doors
    door_ok = True
    for rm in rooms:
        doors = rm.get("doors", [])
        if not doors:
            door_ok = False
            continue
        for d in doors:
            dx, dy = F(d[0]), F(d[1])
            on_own = any(_on_boundary(dx, dy, rc) for rc in rm["rects"])
            shared = any(_on_boundary(dx, dy, o) for o in all_rects if o not in rm["rects"])
            is_entry = (entry is not None and rm["type"] == "living"
                        and dx == F(entry[0]) and dy == F(entry[1]))
            if not (on_own and (shared or is_entry)):
                door_ok = False
    if not door_ok:
        failed.append("I13_doors")
    # I14 / I15  circulation
    adj = _adjacency(rooms)
    n = len(rooms)
    start = None
    if entry is not None:
        ex, ey = F(entry[0]), F(entry[1])
        for i, rm in enumerate(rooms):
            if rm["type"] == "living" and any(_fr(rc)[1] == ey and _fr(rc)[0] <= ex <= _fr(rc)[2]
                                              for rc in rm["rects"]):
                start = i
    if start is None:
        start = next((i for i, rm in enumerate(rooms) if rm["type"] == "living"),
                     0 if rooms else None)
    if n and start is not None and len(_reach(start, adj)) == n:
        pass
    else:
        failed.append("I14_circulation")
    passthru = False
    for i, rm in enumerate(rooms):
        if rm["type"] in TERMINAL:
            if sum(1 for j in adj[i] if rooms[j]["type"] not in TERMINAL) >= 2:
                passthru = True
    if passthru:
        failed.append("I15_no_passthru")
    # I16 garage connects by a door, not into a bedroom/bathroom
    gidx = [i for i, rm in enumerate(rooms) if rm["type"] == "garage"]
    garage_ok = len(gidx) == 1
    for gi in gidx:
        if not adj[gi] or any(rooms[j]["type"] in ("bedroom", "bathroom") for j in adj[gi]):
            garage_ok = False
    if not garage_ok:
        failed.append("I16_garage_door")
    # I17 garage faces south (south exterior wall on the footprint edge) + car-sized
    garage_front = bool(gidx)
    g_hint = []
    for gi in gidx:
        rm = rooms[gi]
        has_south = any(_exterior_side(rc, "S", house) for rc in rm["rects"])   # driveway side
        area = sum(_area(rc) for rc in rm["rects"])
        if not has_south:
            g_hint.append("garage has NO south exterior wall (must touch the footprint's south edge)")
        if not (GARAGE_BAND[0] <= area <= GARAGE_BAND[1]):
            g_hint.append(f"garage area {float(area):.0f} sq ft is outside 200-480")
        if not has_south or not (GARAGE_BAND[0] <= area <= GARAGE_BAND[1]):
            garage_front = False
    if not garage_front:
        failed.append("I17_garage_front")
        if g_hint:
            extra["I17_garage_front"] = "; ".join(g_hint)
    # I18 bedroom aspect ratio: each bedroom's bounding box long side <= BEDROOM_RATIO_MAX * short
    #     side, so no long/skinny corridor-shaped bedrooms.
    ratio_ok = bool(bed_rooms)
    r_hint = []
    for rm in bed_rooms:
        xs = [v for rc in rm["rects"] for v in (_fr(rc)[0], _fr(rc)[2])]
        ys = [v for rc in rm["rects"] for v in (_fr(rc)[1], _fr(rc)[3])]
        w, h = max(xs) - min(xs), max(ys) - min(ys)            # bedroom bounding box
        lo, hi = (w, h) if w <= h else (h, w)
        if lo <= 0 or hi > BEDROOM_RATIO_MAX * lo:
            ratio_ok = False
            r_hint.append(f"bedroom bbox {float(w):.0f}x{float(h):.0f} ratio "
                          f"{float(hi/lo) if lo>0 else 0:.2f} > {float(BEDROOM_RATIO_MAX):.1f}")
    if not ratio_ok:
        failed.append("I18_bed_aspect")
        if r_hint:
            extra["I18_bed_aspect"] = "; ".join(r_hint)

    # report
    print("=== Agent 2 (Stage B) interior report — Z3 + exact ===")
    print(f"  carpet(footprint)={float(carpet):.1f} sq ft   rooms={len(rooms)}")
    if carpet > 0:
        for t in ("living", "kitchen", "bedroom", "bathroom", "garage", "hallway"):
            a = _type_area(t)
            if a > 0:
                print(f"    {t:9s} {float(a):7.1f} sq ft  ({float(a/carpet)*100:4.1f}%)")
    for key, name, typ in ORDER:
        print(f"  [{'FAIL' if key in failed else 'PASS'}] {name:22s} ({typ})")
    print(f"  ---> {len(ORDER) - len(failed)}/{len(ORDER)} passed.")
    if failed:
        print("  Feedback for Agent 1 (NO coordinates):")
        for f in failed:
            print(f"    - {f}: {DIAG[f]}")
            if f in extra:
                print(f"        -> {extra[f]}")
    else:
        print("  Interior PASS. Render the final layout.")
    print()
    return failed


if __name__ == "__main__":
    print("z3_interior loaded. Import verify(interior) and pass a Stage-B candidate.")
