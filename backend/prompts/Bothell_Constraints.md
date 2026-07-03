# BOTHELL ZONING CONSTRAINT SPECIFICATION (LLM OPTIMIZED)

## OBJECTIVE

Generate a legally compliant residential, mixed-use, commercial, office, or employment development proposal according to the current Bothell Municipal Code.

The proposal must satisfy:

- Zoning regulations
- Use permissions
- Setback requirements
- Height restrictions
- FAR requirements
- Lot coverage requirements
- Open space requirements
- Landscaping requirements
- Impervious surface requirements
- Building separation requirements
- Overlay requirements
- Critical area restrictions
- Shoreline restrictions
- Parking requirements

Reject any solution violating a hard constraint.

---

## INPUT:

lot_length:
  unit: ft

lot_width:
  unit: ft

zone:
  - R-C
  - R-L1
  - R-L2
  - R-M1
  - R-M2
  - R-M3
  - R-M4
  - R-AC
  - R-MHP
  - OP
  - NB
  - CB
  - GC
  - LI
  - MU-N
  - MU-C
  - MU-E
  - C-G
  - E-MC

housing_type:
  - single_family
  - middle_housing
  - duplex
  - triplex
  - fourplex
  - sixplex
  - multifamily
  - co_living
  - dormitory
  - townhouse
  - apartment
  - mixed_use

corner_lot:
  type: boolean

alley_present:
  type: boolean

shoreline_property:
  type: boolean

critical_area_present:
  type: boolean

tree_inventory:
  - x_coordinate_ft
  - y_coordinate_ft
  - trunk_diameter_inches

---

## DERIVED VARIABLES

lot_area:
  formula: lot_length * lot_width
  unit: sq_ft

---

## CITY-WIDE ZONING CHARACTERISTICS

R-C:
  description: Residential Conservation

R-L1:
  description: Residential Low Density 1

R-L2:
  description: Residential Low Density 2

R-M1:
  description: Residential Medium Density 1

R-M2:
  description: Residential Medium Density 2

R-M3:
  description: Residential Medium Density 3

R-M4:
  description: Residential Medium Density 4

R-AC:
  description: Residential Activity Center

R-MHP:
  description: Manufactured Home Park

OP:
  description: Office Professional

NB:
  description: Neighborhood Business

CB:
  description: Community Business

GC:
  description: General Commercial

LI:
  description: Light Industrial

MU-N:
  description: Mixed Use Neighborhood

  typical_max_height:
    value: 5
    unit: stories

  target_far:
    value: 3.0
    unit: ratio

MU-C:
  description: Mixed Use Community

  typical_max_height:
    value: 5
    unit: stories

  target_far:
    value: 3.0
    unit: ratio

MU-E:
  description: Mixed Use Employment

  typical_max_height:
    value: 7
    unit: stories

  target_far:
    value: 3.5
    unit: ratio

C-G:
  description: Commercial General Overlay

  typical_max_height:
    value: 3
    unit: stories

  target_far:
    value: 2.0
    unit: ratio

E-MC:
  description: Employment Medium City

  typical_max_height:
    value: 5
    unit: stories

  target_far:
    value: 3.0
    unit: ratio

---

## LAND USE PERMISSIONS

OP:
  permitted_uses:
    - office
    - professional_services
    - financial_services
    - legal_services
    - medical_offices
    - travel_services
    - insurance_services
    - veterinary_clinics
    - hotels
    - hostels

NB:
  permitted_uses:
    - office
    - retail
    - personal_services
    - financial_services
    - restaurants
    - hostels
    - lodging
    - neighborhood_commercial

CB:
  permitted_uses:
    - retail
    - entertainment
    - restaurants
    - office
    - multifamily
    - hotels
    - hostels

GC:
  permitted_uses:
    - retail
    - vehicle_services
    - outdoor_display
    - repair_services
    - hotels

LI:
  permitted_uses:
    - manufacturing
    - warehousing
    - distribution
    - office
    - industrial_support

MU-N:
  permitted_uses:
    - multifamily
    - office
    - retail
    - mixed_use

MU-C:
  permitted_uses:
    - multifamily
    - retail
    - office
    - mixed_use
    - transit_oriented_development

MU-E:
  permitted_uses:
    - multifamily
    - office
    - retail
    - employment
    - mixed_use

---

## RESIDENTIAL DENSITY

R-C:
  maximum_middle_housing_units:
    value: 2
    unit: dwelling_units_per_lot

R-L1:
  maximum_middle_housing_units:
    value: 4
    unit: dwelling_units_per_lot

R-L2:
  maximum_middle_housing_units:
    value: 4
    unit: dwelling_units_per_lot

R-M1:
  maximum_middle_housing_units:
    value: 4
    unit: dwelling_units_per_lot

R-M2:
  maximum_middle_housing_units:
    value: 4
    unit: dwelling_units_per_lot

R-M3:
  maximum_middle_housing_units:
    value: 4
    unit: dwelling_units_per_lot

major_transit_stop_bonus:

  R-C:
    maximum_units:
      value: 4
      unit: dwelling_units_per_lot

  R-L:
    maximum_units:
      value: 6
      unit: dwelling_units_per_lot

  R-M:
    maximum_units:
      value: 6
      unit: dwelling_units_per_lot

---

## HEIGHT CONSTRAINTS

MU-N:
  max_height:
    value: 5
    unit: stories

MU-C:
  max_height:
    value: 5
    unit: stories

MU-E:
  max_height:
    value: 7
    unit: stories

C-G:
  max_height:
    value: 3
    unit: stories

E-MC:
  max_height:
    value: 5
    unit: stories

other_zones:
  max_height:
    source: applicable_subarea_code_lookup()

---

## FAR CONSTRAINTS

MU-N:
  target_far:
    value: 3.0
    unit: ratio

MU-C:
  target_far:
    value: 3.0
    unit: ratio

MU-E:
  target_far:
    value: 3.5
    unit: ratio

C-G:
  target_far:
    value: 2.0
    unit: ratio

E-MC:
  target_far:
    value: 3.0
    unit: ratio

R-AC:
  minimum_far:
    source: subarea_plan_lookup()

---

## SETBACKS

setbacks:
  source: applicable_subarea_code_lookup()

Constraint:

building_footprint:
  must_be_inside: buildable_envelope

---

## BUILDABLE ENVELOPE

buildable_width:
  formula: lot_width - left_setback - right_setback
  unit: ft

buildable_length:
  formula: lot_length - front_setback - rear_setback
  unit: ft

buildable_envelope_area:
  formula: buildable_width * buildable_length
  unit: sq_ft

Constraint:

building_footprint_area:
  unit: sq_ft

building_footprint_area:
  less_than_or_equal_to: buildable_envelope_area

---

## LOT COVERAGE

maximum_lot_coverage:
  source: subarea_code_lookup()

Constraint:

building_footprint_area:
  less_than_or_equal_to: max_lot_coverage * lot_area

---

## OPEN SPACE

minimum_open_space:
  source: subarea_code_lookup()

Constraint:

open_space_area:
  greater_than_or_equal_to: minimum_open_space_requirement

open_space_area:
  unit: sq_ft

---

## LANDSCAPING

landscaping_requirement:
  source: zoning_and_subarea_lookup()

Constraint:

landscaped_area:
  unit: sq_ft

landscaped_area:
  greater_than_or_equal_to: minimum_required_landscape_area

---

## IMPERVIOUS SURFACE

maximum_impervious_surface:
  source: stormwater_and_subarea_lookup()

Constraint:

impervious_surface_area:
  unit: sq_ft

impervious_surface_area:
  less_than_or_equal_to: allowable_impervious_surface

Impervious surfaces include:

  - building
  - garage
  - driveway
  - parking
  - patio
  - paved_walkway

---

## BUILDING SEPARATION

minimum_building_separation:
  source: building_code_and_subarea_lookup()

Constraint:

distance_between_structures:
  unit: ft

distance_between_structures:
  greater_than_or_equal_to: minimum_building_separation

---

## PARKING REQUIREMENTS

parking_requirements:
  source: BMC_parking_code_lookup()

Constraint:

required_parking_spaces:
  satisfied: true

---

## SHORELINE REGULATIONS

if shoreline_property == true:

  shoreline_buffer:
    source: shoreline_master_program

  Constraint:

  building_footprint:
    must_not_intersect: shoreline_buffer

---

## CRITICAL AREA PROTECTION

if critical_area_present == true:

  critical_area_buffer:
    source: BMC_critical_area_code_lookup()

  Constraint:

  building_footprint:
    must_not_intersect: critical_area_buffer

---

## TREE PROTECTION

tree_protection_area:
  source: city_tree_preservation_code_lookup()

Constraint:

building_footprint:
  must_not_intersect: required_tree_protection_area

---

## ACTIVITY CENTER RULES

if zone == R-AC:

  minimum_far:
    source: applicable_subarea_plan

  maximum_far:
    controlled_by:
      - height_limits
      - setbacks
      - parking_requirements
      - landscaping_requirements

---

## MIXED USE REQUIREMENTS

if zone in [MU-N, MU-C, MU-E]:

  mixed_use_allowed:
    value: true

  residential_allowed:
    value: true

  commercial_allowed:
    value: true

---

## VALIDATION CHECKLIST

□ zoning district identified

□ permitted use verified

□ buildable envelope satisfied

□ front setback satisfied

□ rear setback satisfied

□ side setbacks satisfied

□ lot coverage satisfied

□ FAR satisfied

□ open space satisfied

□ landscaping satisfied

□ impervious surface satisfied

□ height restriction satisfied

□ density restriction satisfied

□ building separation satisfied

□ parking requirement satisfied

□ shoreline regulation satisfied

□ critical area regulation satisfied

□ tree protection satisfied

□ overlay requirements satisfied

□ subarea regulations satisfied

Only return solutions where every check passes.

---

## OPTIMIZATION OBJECTIVE

1. Maximize gross floor area.
2. Maximize FAR utilization.
3. Maximize lot coverage.
4. Minimize unused buildable area.
5. Preserve required open space.
6. Preserve protected trees.
7. Avoid shoreline conflicts.
8. Avoid critical-area conflicts.
9. Minimize setback wastage.
10. Minimize regulatory conflicts.
