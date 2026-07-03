# Seattle Building Constraint Specification (LLM Optimized)

## OBJECTIVE

Generate a legally compliant residential building proposal according to Seattle Neighborhood Residential (NR) and Lowrise (LR) development standards.

The proposal must satisfy:

* Zoning regulations
* Setback requirements
* Lot coverage limits
* Height restrictions
* Density restrictions
* Tree protection regulations
* Garage requirements
* Access requirements
* Driveway requirements

Reject any solution violating a hard constraint.

---

# INPUT

```yaml
lot_length: float
lot_width: float

zone:
  - NR1
  - NR2
  - NR3
  - LR1
  - LR2
  - LR3

housing_type:
  - detached_house
  - townhouse
  - duplex
  - triplex
  - fourplex
  - fiveplex
  - sixplex
  - stacked_flats
  - apartment

alley_present: true | false

corner_lot: true | false

transit_proximity:
  - standard
  - frequent_transit_area

trees:
  - x_coordinate
    y_coordinate
    trunk_diameter_inches
    tree_category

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

## Neighborhood Residential (NR1 / NR2 / NR3)

### Setbacks

```yaml
front_setback: 15 ft

rear_setback: 15 ft

side_setback_left: 5 ft

side_setback_right: 5 ft
```

### Height

```yaml
max_height: 32 ft

roof_pitch_bonus:
  additional_height_allowed: 5 ft
```

### Lot Coverage

For lots >= 5000 sf:

```yaml
building_footprint_area
<=
0.35 * lot_area
```

For lots < 5000 sf:

```yaml
building_footprint_area
<=
1000 sf
+
(0.15 * lot_area)
```

### Density

```yaml
maximum_units:
  determined_by:
    - lot_size
    - housing_type
    - transit_proximity
    - current_neighborhood_residential_code
```

### FAR

```yaml
max_far:
  determined_by:
    - housing_type
    - dwelling_unit_count
    - lot_size
    - middle_housing_provisions
```

---

## LR1

### Setbacks

```yaml
front_setback_average: 7 ft

front_setback_minimum: 5 ft

side_setback: 5 ft

rear_setback:
  alley_present: 0 ft
  alley_absent: 7 ft
```

### Height

```yaml
max_height: 30 ft
```

### Lot Coverage

```yaml
max_lot_coverage: 40%
```

### FAR

```yaml
far:
  determined_by_current_lowrise_code
```

---

## LR2

### Setbacks

```yaml
front_setback_average: 7 ft

front_setback_minimum: 5 ft

side_setback: 5 ft

rear_setback:
  alley_present: 0 ft
  alley_absent: 7 ft
```

### Height

```yaml
max_height:
  determined_by_current_lowrise_code
```

### Lot Coverage

```yaml
townhouse:
  max_lot_coverage: 40%

apartment:
  max_lot_coverage: 50%
```

### FAR

```yaml
far:
  determined_by_current_lowrise_code
```

---

## LR3

### Setbacks

```yaml
front_setback_average: 7 ft

front_setback_minimum: 5 ft
```

Rear setback:

```yaml
if alley_present:
    rear_setback = 0 ft

if alley_present == false:
    rear_setback = 10 ft
```

Side setback:

```yaml
if side_wall_length <= 40 ft:
    side_setback = 5 ft

if side_wall_length > 40 ft:
    side_setback_average = 7 ft
    side_setback_minimum = 5 ft
```

### Height

```yaml
max_height:
  determined_by_current_lowrise_code
```

### Lot Coverage

```yaml
max_lot_coverage:
  determined_by_housing_type
```

### FAR

```yaml
far:
  determined_by_current_lowrise_code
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

Neighborhood Residential:

```yaml
if lot_area >= 5000:
    footprint_area <= 0.35 * lot_area

if lot_area < 5000:
    footprint_area <=
    1000 +
    (0.15 * lot_area)
```

Lowrise:

```yaml
footprint_area
<=
zone.maximum_lot_coverage * lot_area
```

---

# HEIGHT VALIDATION

```yaml
building_height
<=
zone.max_height
```

If pitched roof exception applies:

```yaml
building_height
<=
zone.max_height
+
roof_pitch_bonus
```

---

# FAR VALIDATION

```yaml
gross_floor_area
<=
allowed_far * lot_area
```

Where:

```yaml
allowed_far
=
city_code_lookup()
```

---

# DENSITY VALIDATION

```yaml
dwelling_unit_count
<=
maximum_units_allowed
```

Where:

```yaml
maximum_units_allowed
=
city_code_lookup()
```

---

# TREE PROTECTION

For every tree:

```yaml
tree_protection_requirements:
  determined_by:
    - tree_category
    - trunk_diameter_inches
    - exceptional_tree_status
    - development_type
```

Constraint:

```yaml
building_footprint
must_not_intersect
required_tree_protection_area
```

Exceptional trees:

```yaml
removal:
  heavily_restricted
```

---

# GARAGE RULES

Garage front setback:

```yaml
garage_front_setback >= 20 ft
```

Attached garage:

```yaml
garage_connected_to_house = true
```

Detached garage:

```yaml
garage_to_house_distance >= 5 ft
```

---

# DRIVEWAY RULES

```yaml
10 ft <= driveway_width <= 20 ft
```

---

# ACCESS RULES

```yaml
main_entrance_frontage
==
driveway_frontage
```

---

# BUILDING SEPARATION

If detached structures exist:

```yaml
distance_between_structures >= 5 ft
```

---

# ALLOWED ENCROACHMENTS

### Chimneys / Bay Windows / Fireplaces

```yaml
maximum_projection = 2 ft

minimum_property_line_clearance = 3 ft
```

### Porches / Decks / Entry Steps

Front yard:

```yaml
encroachment <= 5 ft
```

Side yard:

```yaml
encroachment <= 3 ft
```

Additional condition:

```yaml
deck_height < 4 ft
```

### Mechanical Equipment

```yaml
minimum_property_line_clearance = 3 ft
```

---

# CORNER LOT RULE

If:

```yaml
corner_lot = true
```

Then:

```yaml
secondary_street_frontage
must_satisfy
required_setback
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

□ Height limit satisfied

□ FAR limit satisfied

□ Density limit satisfied

□ Tree protection requirements satisfied

□ Exceptional tree requirements satisfied

□ Garage requirements satisfied

□ Driveway width requirements satisfied

□ Access requirements satisfied

□ Building separation requirements satisfied

□ Encroachment limits satisfied

□ Corner lot requirements satisfied

Only return solutions where every check passes.

---

# OPTIMIZATION OBJECTIVE

Among all legal solutions:

1. Maximize usable floor area.
2. Maximize allowable footprint.
3. Maximize FAR utilization.
4. Preserve protected and exceptional trees.
5. Minimize unused buildable land.
6. Maintain legal vehicle access.
7. Minimize setback wastage.
8. Minimize code conflicts.

```
```
