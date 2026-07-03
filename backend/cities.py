"""
City registry for Stage A (footprint / zoning).

Only Stage A is city-specific (setbacks, coverage, lot, tree, etc.).
Stage B (interior, I1-I17) is shared across all cities.

Each city maps to:
  - label:    display name
  - verify:   the Stage-A Z3 verifier callable  (None = constraints not yet encoded)
  - prompt:   the Agent-1 Stage-A system prompt file
  - notes:    short status string for the UI

Seattle is fully encoded (solvers/z3_plot.py). The other cities have their
building-code constraints as markdown (backend/prompts/*_Constraints.md) but the
Z3 encoding is TODO -> verify=None. The API surfaces that cleanly instead of
pretending to verify.
"""
import os
import solvers.z3_plot as z3_plot

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPTS = os.path.join(HERE, "prompts")


def _p(name):
    return os.path.join(PROMPTS, name)


# Per-city zoning numbers (primary residential zone), pulled from the *_Constraints.md.
# Used to DRAW + verify setbacks on a user-drawn custom lot.
CITIES = {
    "seattle": {
        "label": "Seattle (NR)",
        "verify": z3_plot.verify,                 # encoded, P1-P7 (its own fixed lot)
        "prompt": _p("prompt_plot.md"),
        "constraints_md": _p("Seattle_Downtown_SBC_Constraints.md"),
        "status": "live",
        "setbacks": {"front": 15, "rear": 15, "side": 5},
        "coverage": 35,
        "notes": "NR: front 15, rear 15, side 5 ft; coverage 35%.",
    },
    "bellevue": {
        "label": "Bellevue (R1)",
        "verify": None,
        "prompt": _p("prompt_plot.md"),
        "constraints_md": _p("Bellevue_Constraints.md"),
        "status": "constraints-only",
        "setbacks": {"front": 35, "rear": 25, "side": 5},
        "coverage": 35,
        "notes": "R1: front 35, rear 25, side 5 ft; coverage 35%.",
    },
    "bothell": {
        "label": "Bothell (RC)",
        "verify": None,
        "prompt": _p("prompt_plot.md"),
        "constraints_md": _p("Bothell_Constraints.md"),
        "status": "constraints-only",
        "setbacks": {"front": 20, "rear": 20, "side": 5},
        "coverage": 35,
        "notes": "Residential default: front 20, rear 20, side 5 ft; coverage 35%.",
    },
    "redmond": {
        "label": "Redmond (NR)",
        "verify": None,
        "prompt": _p("prompt_plot.md"),
        "constraints_md": _p("Redmond_Invariant_Rules.md"),
        "status": "constraints-only",
        "setbacks": {"front": 10, "rear": 5, "side": 3},
        "coverage": 50,
        "notes": "NR: front 10, rear 5, side 3 ft; coverage 50%.",
    },
}


def list_cities():
    """Public shape for the UI dropdown."""
    return [
        {"id": cid, "label": c["label"], "status": c["status"], "notes": c["notes"],
         "setbacks": c["setbacks"], "coverage": c["coverage"]}
        for cid, c in CITIES.items()
    ]


def get_city(cid):
    if cid not in CITIES:
        raise KeyError(f"unknown city '{cid}'")
    return CITIES[cid]
