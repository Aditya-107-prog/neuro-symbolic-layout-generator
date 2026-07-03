# Redmond Building Constraint Specification (LLM Optimized)

## OBJECTIVE

Generate a legally compliant residential or mixed-use building proposal according to Redmond 2050 zoning regulations.

The proposal must satisfy:

* Zoning regulations
* Setback requirements
* Lot coverage limits
* Height restrictions
* FAR restrictions
* Open space requirements
* Impervious surface requirements
* Building separation requirements
* Garage requirements

Reject any solution violating a hard constraint.

---

# INPUT

```yaml
lot_length: float
lot_width: float

zone:
  - NR
  - NMF
  - NMU

housing_type:
  - detached_house
  - townhouse
  - duplex
  - triplex
  - fourplex
  - fiveplex
  - sixplex
  - apartment
  - mixed_use

alley_present: true | false

corner_lot: true | false

lake_sammamish_adjacent: true | false

trees:
  - x_coordinate
    y_coordinate
    trunk_diameter_inches
```

---

# DERIVED VARIABLES

```yaml
lot_area = lot_length * lot_width
```

---

# ZONE LOOKUP TABLE

## Neighborhood Residential (NR)

### Setbacks

```yaml
front_setback: 10 ft

side_interior_setback: 3 ft

side_street_setback: 10 ft

rear_setback: 5 ft

alley_setback: 2 ft
```

### Height

```yaml
max_height: 38 ft
```

### Density

```yaml
maximum_units: 6

maximum_adus: 2
```

### Lot Coverage

```yaml
max_lot_coverage: 50%
```

### Impervious Surface

```yaml
max_impervious_surface: 70%
```

### Open Space

```yaml
minimum_open_space: 20%
```

### Hardscape

```yaml
maximum_hardscape: 25%
```

### Garage

```yaml
garage_setback: 3 ft
```

### Building Separation

```yaml
minimum_building_separation: 5 ft
```

### Special Condition

```yaml
zero_lot_line_allowed: true
```

---

## Neighborhood Multifamily (NMF)

### Setbacks

```yaml
front_setback: 20 ft

side_interior_setback: 15 ft

side_street_setback: 15 ft

rear_setback: 10 ft

alley_setback: 4 ft
```

### Height

```yaml
max_height: 60 ft
```

### FAR

```yaml
base_far: 1.1

bonus_far: 1.5
```

### Lot Coverage

```yaml
max_lot_coverage: 60%
```

### Impervious Surface

```yaml
max_impervious_surface: 75%
```

### Open Space

```yaml
minimum_open_space: 20%
```

### Landscaping

```yaml
minimum_landscaping: 50%
```

### Hardscape

```yaml
maximum_hardscape: 25%
```

### Building Separation

```yaml
minimum_building_separation: 15 ft
```

---

## Neighborhood Mixed Use (NMU)

### Setbacks

```yaml
front_setback: 10 ft

side_interior_setback: 3 ft

side_street_setback: 10 ft

rear_setback: 5 ft

alley_setback: 2 ft
```

### Height

```yaml
max_height: 38 ft
```

### FAR

```yaml
base_far: 1.0

bonus_far: 1.4
```

### Lot Coverage

```yaml
max_lot_coverage: 70%
```

### Impervious Surface

```yaml
max_impervious_surface: 75%
```

### Open Space

```yaml
minimum_open_space: 20%
```

### Hardscape

```yaml
maximum_hardscape: 25%
```

### Garage

```yaml
garage_setback: 3 ft
```

### Building Separation

```yaml
minimum_building_separation: 5 ft
```

### Commercial Requirement

```yaml
minimum_commercial_floor_area: 500 sq ft
```

### Special Condition

```yaml
zero_lot_line_allowed: true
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

# LOT COVERAGE VALIDATION

```yaml
building_footprint_area
<=
zone.max_lot_coverage * lot_area
```

---

# IMPERVIOUS SURFACE VALIDATION

```yaml
impervious_surface_area
<=
zone.max_impervious_surface * lot_area
```

Impervious surfaces include:

```yaml
- buildings
- garages
- parking pads
- driveways
- paved walkways
- patios
```

---

# OPEN SPACE VALIDATION

```yaml
open_space_area
>=
zone.minimum_open_space * lot_area
```

---

# HARDSCAPE VALIDATION

```yaml
hardscape_area
<=
zone.maximum_hardscape * lot_area
```

---

# FAR VALIDATION

Applicable to NMF and NMU:

```yaml
gross_floor_area
<=
zone.base_far * lot_area
```

If bonus provisions are applied:

```yaml
gross_floor_area
<=
zone.bonus_far * lot_area
```

---

# HEIGHT VALIDATION

```yaml
building_height
<=
zone.max_height
```

---

# DENSITY VALIDATION

NR only:

```yaml
dwelling_unit_count
<=
6
```

```yaml
adu_count
<=
2
```

---

# GARAGE RULES

NR and NMU:

```yaml
garage_setback
>=
3 ft
```

---

# BUILDING SEPARATION

```yaml
distance_between_structures
>=
zone.minimum_building_separation
```

---

# LAKE SAMMAMISH BUFFER

If:

```yaml
lake_sammamish_adjacent = true
```

Then:

```yaml
minimum_setback = 35 ft
```

---

# MIXED USE REQUIREMENT

NMU only:

```yaml
commercial_floor_area
>=
500 sq ft
```

---

# TREE PROTECTION

```yaml
tree_protection_requirements:
  city_code_lookup()
```

Constraint:

```yaml
building_footprint
must_not_intersect
required_tree_protection_area
```

---

# PARKING REQUIREMENTS

```yaml
parking_requirements:
  city_code_lookup()
```

---

# CRITICAL AREA REQUIREMENTS

```yaml
critical_area_buffers:
  city_code_lookup()
```

Constraint:

```yaml
building_footprint
must_not_intersect
critical_area_buffer
```

---

# VALIDATION CHECKLIST

Before returning a solution:

□ Zoning district identified

□ Buildable envelope satisfied

□ Front setback satisfied

□ Rear setback satisfied

□ Side setback satisfied

□ Lot coverage satisfied

□ Impervious surface satisfied

□ Open space requirement satisfied

□ Hardscape requirement satisfied

□ FAR limit satisfied

□ Height limit satisfied

□ Density limit satisfied

□ Garage requirements satisfied

□ Building separation requirements satisfied

□ Lake Sammamish setback satisfied

□ Commercial space requirement satisfied (NMU only)

□ Tree protection requirements satisfied

□ Critical area requirements satisfied

□ Parking requirements satisfied

Only return solutions where every check passes.

---

# OPTIMIZATION OBJECTIVE

Among all legal solutions:

1. Maximize usable floor area.
2. Maximize FAR utilization.
3. Maximize allowable lot coverage.
4. Preserve required open space.
5. Minimize unused buildable land.
6. Preserve protected trees.
7. Avoid critical-area conflicts.
8. Minimize setback wastage.
9. Minimize code conflicts.

```
```
