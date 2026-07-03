# Bellevue Building Constraint Specification (LLM Optimized)

## OBJECTIVE

Generate a legally compliant residential building proposal.

The proposal must satisfy:

* Zoning regulations
* Setbacks
* Lot coverage
* Height restrictions
* FAR restrictions
* Tree protection requirements
* Access requirements
* Easement restrictions
* Garage requirements

Reject any solution violating a hard constraint.

---

# INPUT

```yaml
lot_length: float
lot_width: float

zone:
  - R1
  - R1.8
  - R2.5
  - R3.5
  - R4
  - R5
  - R7.5

corner_lot: true | false

critical_area_present: true | false

access_easement_present: true | false

trees:
  - x_coordinate
    y_coordinate
    trunk_diameter_inches

garage_type:
  - attached
  - detached
```

---

# DERIVED VARIABLES

```yaml
lot_area = lot_length * lot_width
```

---

# ZONE LOOKUP TABLE

## R1

```yaml
front_setback: 35 ft

rear_setback: 25 ft

side_setback_min: 5 ft

combined_side_setback_min: 20 ft

max_lot_coverage: 35%

max_height: lookup_required

max_far: lookup_required
```

---

## R1.8

```yaml
front_setback: 30 ft

rear_setback: 25 ft

side_setback_min: 5 ft

combined_side_setback_min: 15 ft

max_lot_coverage: 35%

max_height: lookup_required

max_far: lookup_required
```

---

## R2.5

```yaml
front_setback: 20 ft

rear_setback: 25 ft

side_setback_min: 5 ft

combined_side_setback_min: 15 ft

max_lot_coverage: 35%

max_height: lookup_required

max_far: lookup_required
```

---

## R3.5

```yaml
front_setback: 20 ft

rear_setback: 25 ft

side_setback_min: 5 ft

combined_side_setback_min: 15 ft

max_lot_coverage: 35%

max_height: lookup_required

max_far: lookup_required
```

---

## R4

```yaml
front_setback: 20 ft

rear_setback: 20 ft

side_setback_min: 5 ft

combined_side_setback_min: 15 ft

max_lot_coverage: 35%

max_height: lookup_required

max_far: lookup_required
```

---

## R5

```yaml
front_setback: 20 ft

rear_setback: 20 ft

side_setback_min: 5 ft

combined_side_setback_min: 15 ft

max_lot_coverage: 40%

max_height: lookup_required

max_far: lookup_required
```

---

## R7.5

```yaml
front_setback: 20 ft

rear_setback: 20 ft

side_setback_min: 5 ft

combined_side_setback_min: 10 ft

max_lot_coverage: 40%

max_height: lookup_required

max_far: lookup_required
```

---

# BUILDABLE ENVELOPE

```yaml
buildable_width =
lot_width
- left_side_setback
- right_side_setback

buildable_length =
lot_length
- front_setback
- rear_setback
```

Constraint:

```yaml
building_footprint
must_be_inside
buildable_envelope
```

---

# SIDE YARD VALIDATION

```yaml
left_side_setback >= side_setback_min

right_side_setback >= side_setback_min

(
left_side_setback
+
right_side_setback
)
>=
combined_side_setback_min
```

Examples:

```yaml
5 ft + 15 ft = valid

10 ft + 10 ft = valid

5 ft + 5 ft = invalid for R1, R1.8, R2.5, R3.5, R4, R5
```

---

# LOT COVERAGE

```yaml
building_footprint_area
<=
zone.max_lot_coverage * lot_area
```

---

# HEIGHT CONSTRAINT

```yaml
building_height
<=
zone.max_height
```

---

# FAR CONSTRAINT

```yaml
gross_floor_area
<=
zone.max_far * lot_area
```

---

# EASEMENT CONSTRAINTS

If:

```yaml
access_easement_present = true
```

Then:

```yaml
building_overlap_easement = false
```

And:

```yaml
minimum_clearance_from_access_easement:
  10 ft
```

---

# STREET FRONTAGE RULE

If a setback abuts:

* Public Street
* Private Road
* Access Easement

Then:

```yaml
minimum_setback = 10 ft
```

---

# CORNER LOT RULE

If:

```yaml
corner_lot = true
```

Then:

```yaml
both_street_frontages
must_satisfy
required_front_setback
```

---

# CRITICAL AREA RULE

If:

```yaml
critical_area_present = true
```

Then:

```yaml
building_footprint
must_not_intersect
critical_area_buffer
```

---

# TREE PROTECTION

For every tree:

```yaml
tree_center:
  x_coordinate
  y_coordinate
```

Protection area:

```yaml
tree_protection_zone:
  determined_by_city_tree_code
```

Constraint:

```yaml
building_footprint
must_not_intersect
tree_protection_zone
```

Tree removal:

```yaml
requires_city_review = true
```

---

# GARAGE RULES

Attached Garage:

```yaml
garage_connected_to_house = true
```

Detached Garage:

```yaml
garage_to_house_distance >= 5 ft
```

---

# DRIVEWAY RULES

```yaml
driveway_must_connect_to_public_access = true
```

If access easement exists:

```yaml
driveway_may_use_easement = true
```

subject to easement restrictions.

---

# ALLOWED ENCROACHMENTS

Allowed elements:

```yaml
- eaves
- chimneys
- bay_windows
- porches
- balconies
- decks
```

Maximum intrusion:

```yaml
max(
20% of required setback,
18 inches
)
```

---

# VALIDATION CHECKLIST

Before returning a solution:

□ Zoning district identified

□ Front setback satisfied

□ Rear setback satisfied

□ Side setback minimum satisfied

□ Combined side setback satisfied

□ Buildable envelope satisfied

□ Lot coverage satisfied

□ Height limit satisfied

□ FAR limit satisfied

□ Easement restrictions satisfied

□ Access easement clearance satisfied

□ Corner lot requirements satisfied

□ Critical area restrictions satisfied

□ Tree protection requirements satisfied

□ Garage requirements satisfied

□ Driveway access requirements satisfied

Only return solutions where every check passes.

---

# OPTIMIZATION OBJECTIVE

Among all legal solutions:

1. Maximize gross floor area.
2. Maximize buildable footprint.
3. Minimize unused buildable land.
4. Preserve existing trees.
5. Avoid easement conflicts.
6. Avoid critical-area impacts.
7. Maintain legal access.
8. Minimize setback wastage.

```
```
