 ## Files

  ### Root
  | File | Description | Input → Output |
  |------|-------------|----------------|
  | `README.md` | Project overview, architecture, full constraint reference, run instructions. | — → docs |
  | `HOW_THE_LOOP_WORKS.md` | Deep-dive on the generate→verify→fix loop with flowchart + worked example. | — → docs |
  | `SLIDE_NOTES.md` | Speaker notes per slide for the presentation deck. | — → docs |
  | `requirements.txt` | Python deps (fastapi, uvicorn, boto3, z3-solver, ezdxf, matplotlib). | — → install list |

  ### `frontend/`
  | File | Description | Input → Output |
  |------|-------------|----------------|
  | `index.html` | Single-page UI (vanilla JS): form, live SVG floor-plan, iteration pills, constraint chips, SSE client.
  | user form + SSE stream → rendered drawing + control actions |

  ### `backend/`
  | File | Description | Input → Output |
  |------|-------------|----------------|
  | `main.py` | FastAPI server; routes for cities, lot, buildable preview, generate (SSE), control, refine, continue. |
  HTTP requests → SSE event stream + JSON |
  | `pipeline.py` | The generate→verify→fix loop as an event generator; runs Stage A then Stage B, plus refine/continue.
  | prompts + verifier fns → loop events |
  | `llm.py` | AWS Bedrock `converse_stream` wrapper (Agent 1); streams tokens, retries on throttling. | message list →
  `(answer, usage, seconds)` |
  | `controller.py` | Global run controller: pause/resume/step/stop gating between iterations. | UI actions → gate state
  |
  | `cities.py` | City registry: per-city setbacks, coverage, Stage-A verifier + prompt. | city id → city config |
  | `lot.py` | Lot geometry: Seattle fixed lot + custom rectilinear-polygon lots (buildable inset, area, cap). | city id
  / vertices → lot dict |
  | `runlog.py` | Per-run output saver: usage CSVs, final JSON, verifier reports, meta. | run dir + stats → files in
  `outputs/run_<ts>/` |

  ### `backend/solvers/`
  | File | Description | Input → Output |
  |------|-------------|----------------|
  | `z3_plot.py` | Stage-A footprint verifier (Agent 2) for Seattle: P1–P7 via Z3 + exact rationals. | `{"house":[...]}`
  → failed names + report |
  | `z3_interior.py` | Stage-B interior verifier (Agent 2): I1–I18 (tiling, sizing, circulation, windows, aspect ratio).
  | `interior` dict → failed names + report |
  | `z3_plot_generic.py` | Stage-A verifier factory for *custom* lots: builds a P1–P5 checker bound to a lot dict. | lot
  dict → `verify(footprint)` |
  | `render_full.py` | Final-layout renderer: layered DXF (CAD) + optional matplotlib PNG with compliance panel. |
  candidate + paths → `.dxf` / `.png` |

  ### `backend/prompts/`
  | File | Description | Input → Output |
  |------|-------------|----------------|
  | `prompt_plot.md` | Stage-A system prompt (Seattle footprint rules P1–P7) for Agent 1. | read as text → prompt |
  | `prompt_interior.md` | Stage-B system prompt (interior rules I1–I18, build order) for Agent 1. | read as text →
  prompt |
  | `Seattle_Downtown_SBC_Constraints.md` | Seattle zoning source (setbacks, coverage) — Z3-encoded. | reference → zoning
  rules |
  | `Bellevue_Constraints.md` | Bellevue zoning source — reference-only (Z3 TODO). | reference → zoning rules |
  | `Bothell_Constraints.md` | Bothell zoning source — reference-only (Z3 TODO). | reference → zoning rules |
  | `Redmond_Invariant_Rules.md` | Redmond zoning source — reference-only (Z3 TODO). | reference → zoning rules |
