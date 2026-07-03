# House Layout Studio — Neuro-Symbolic House Generator (Web App)

A responsive web application that generates a **legal residential house layout** for a
user-chosen plot, using a **neuro-symbolic loop**: a Large Language Model (Agent 1)
proposes a layout, and a **Z3 + exact-rational verifier** (Agent 2) checks it against
hard building-code and architectural constraints. The model and the solver run a live
**generate → verify → fix** loop until every constraint passes — with the layout, the
per-constraint pass/fail, and the reasoning streamed to the browser in real time.

This README documents the **full project journey** (what was tried and what failed across
the previous versions), the **model and provider problems** encountered, the **current
method**, and the **web UI**.

### Who is who in the loop

| Role | Who | Job |
|---|---|---|
| **Agent 1 — Generator** | **Kimi K2.5** (`moonshotai.kimi-k2.5`, via AWS Bedrock; swappable through `$LAYOUT_MODEL`) | Proposes the layout. Reads the failed-constraint report and re-derives a fix. The *design* brain. |
| **Agent 2 — Verifier** | **Z3 + exact-rational solver** (`z3_plot.py`, `z3_interior.py`) — **authored by Claude Opus 4.8 (high effort)** | The *sound oracle*. Checks the proposal against every hard constraint, returns only **failed names + a no-coordinate report**. Never proposes coordinates. |
| Orchestrator | `pipeline.py` (FastAPI/SSE) | Runs the generate → verify → fix loop, streams events to the browser, gates pause/step/stop. |

> **Important:** at **runtime** there are **two** actors — Kimi (LLM) and the Z3 verifier.
> Claude Opus 4.8 (high effort) is the model that **wrote the Z3 constraint code** (the entire
> `solvers/` logic), not a model that runs inside the loop. The loop itself never calls Claude.

See **§14** for the detailed step-by-step + flowchart.

---

## 1. The Core Idea

Generating a floor plan that is *actually legal* is hard for an LLM alone — it hallucinates
overlaps, rooms that spill outside the lot, missing windows, illegal circulation, etc.
Pure constraint solvers (Z3 / MILP) *can* guarantee legality but produce sterile, unnatural
layouts and scale badly.

**Neuro-symbolic split:**

- **Agent 1 (LLM / "neural")** — proposes a human-plausible layout (rooms, doors, windows).
- **Agent 2 (Z3 / "symbolic")** — the *sound oracle*. Verifies the proposal exactly and
  returns **only the names of the failed constraints + a printed report**. It never returns
  corrected coordinates.

The LLM re-derives every fix itself from that feedback. This "**no-leak**" rule is the
heart of the thesis: if the verifier handed back fixed coordinates, the LLM would just be a
transcriber and the symbolic solver would be doing the real work. Keeping feedback to
*failed-constraint names + violation-location pointers* (where the error is in the model's
**own** output, never the answer) preserves the claim that the **LLM is doing the design**.

### Two stages

1. **Stage A — Footprint.** Find the largest legal building outline on the lot under zoning
   rules (setbacks, lot-coverage cap, connectivity, rectilinear polygon, tree keep-out).
   Verified by `z3_plot.py` (constraints **P1–P7**). Once it passes, the footprint is
   **locked**.
2. **Stage B — Interior.** Fill the locked footprint with rooms / hallways / doors / windows
   under **17 constraints (I1–I17)**: tiling, room program, bathroom rules, hallway,
   windows, circulation, garage. Verified by `z3_interior.py`.

---

## 2. Version History — What Was Tried and What Failed

### v6 / earlier — single-shot and MILP experiments
Early attempts generated the whole house in one shot, and a MILP formulation
(`house_layout_milp`) was tried for the footprint. Single-shot LLM output was almost never
legal; MILP was legal but rigid and hard to extend to the messy "realism" constraints
(window-per-exterior-wall, no pass-through bedrooms, en-suite logic).

### v7 — manual two-stage (the quality baseline)
The two-stage method (footprint → lock → interior) was validated **by hand**: a human ran
the model, copied the layout into the verifier, read the failed names, and asked the model
to fix them. This produced the **best-quality reference layout** (`iter_01b` in
`house_layout_v7/outputs`) — a clean 8-room plan with a hallway spine, garage and living to
the south, bedrooms to the north. v7 proved the method works; the bottleneck was that a
human sat in the loop.

### v8 — automated loop (`house_layout_v8`)
v8 **automated** the generate→verify→fix loop via cloud LLM APIs. Key facts:

- Loop runs up to `MAX_ITERS = 12` per stage: call model → parse the `footprint` /
  `interior` code block → verify → feed the report back → repeat.
- **Streaming** output (reasoning + answer print live), per-iteration **DXF render**, and a
  **token + time usage CSV** per stage (`part_a_usage.csv`, `part_b_usage.csv`).
- Statelessness of chat APIs means the **full message history is resent every iteration** —
  the conversation grows, so later iterations cost more tokens.

v8 is where most of the model/provider pain (Section 3) happened, and where the convergence
behavior (Section 5) was characterized.

### Current — Web App (`house_layout_app`, this folder)
A FastAPI backend + single-page frontend wrapping the v8 pipeline, adding: **custom plot
input**, **per-city setbacks**, **live SVG architectural rendering**, **pause / step / stop**,
**output saving**, and **human-in-the-loop refine / continue**. Details in Sections 6–8.

---

## 3. The Model Odyssey — Every Model Tried, and Why It Broke

| Model | Provider | Outcome |
|---|---|---|
| `deepseek-ai/deepseek-v4-pro` | NVIDIA (OpenAI-compat) | Worked, non-stream; baseline. |
| `nvidia/nemotron-3-ultra-550b-a55b` | NVIDIA | Reasoning model, **far too slow** — one Stage-B call stalled ~**28 minutes**. Unusable in a loop. |
| `google/gemma-4-31b-it` | NVIDIA | Faster, non-reasoning, **but free-tier queue latency** killed it (see Section 4). |
| `google/gemma-4-31b-it:free` | OpenRouter | **429 RateLimitError** — "temporarily rate-limited upstream". Free model is shared and throttled. |
| `deepseek.v3.2` | AWS Bedrock | Serverless; ran, but hit Bedrock auth/throughput hurdles first (Section 4). |
| `gemma-3-12b-it` | AWS Bedrock | Marketplace-gated; not cleanly available. |
| `us.deepseek.r1-v1:0` | AWS Bedrock | Good reasoning model. Needed the **US cross-region inference profile** (`us.` prefix). Best single-model quality, but **still stalled at 9/17** after 12 iterations (Section 5). |
| `nvidia.nemotron-super-3-120b` | AWS Bedrock | Serverless id; blocked by the **payment-instrument** problem (Section 4). |
| `us.anthropic.claude-sonnet-4-6` | AWS Bedrock | Strong + fast. Required the Anthropic **use-case form**, a **valid payment method**, and dropping `top_p` (Claude rejects `temperature` + `top_p` together). Once unblocked: works well. |
| `moonshotai.kimi-k2.5` | AWS Bedrock | **Current default.** Fast (4–7 s/iter typical). Reached **13/17 by iter 5** on a hard L-shaped footprint; reasoning time spikes on non-convex lots. |

**Takeaway:** model *quality* was rarely the blocker. Provider plumbing (auth, throughput
profiles, free-tier queues, payment) and the **constraint geometry** (Section 5) caused most
of the failures.

---

## 4. API Keys, Free Tiers, Auth, and Payment — the Real Time Sinks

### Free-tier latency (NVIDIA)
The same trivial 56-token call took **~420 s** on the NVIDIA free tier versus **~11 s**
when the queue was empty. The model wasn't slow — the **free shared queue** was. This made
iterative loops impractical: 12 iterations × queue latency = tens of minutes of waiting.

### Free-model rate limits (OpenRouter)
`:free` models are shared upstream. Calls returned **429 "temporarily rate-limited
upstream"**, and a naive `except Exception` initially mis-handled 429 as a "bad argument"
and stripped the reasoning flag, then retried into another 429. Fixed with explicit
**`RateLimitError` backoff** (5 → 90 s, 6 retries) separated from `BadRequestError`.

### AWS Bedrock — a sequence of distinct walls
Bedrock was the most capable but had the most gotchas, hit in this order:

1. **`IncompleteSignatureException`** — boto3/botocore **< 1.39** doesn't support the single
   **Bedrock API bearer key** (`AWS_BEARER_TOKEN_BEDROCK`); it silently fell back to SigV4
   with no credentials. Fix: `pip install -U boto3 botocore` + restart kernel.
2. **`ValidationException: on-demand throughput isn't supported`** — some models (e.g.
   DeepSeek R1) require a **cross-region inference profile**, not the raw model id. Fix:
   prepend `us.` (e.g. `us.deepseek.r1-v1:0`).
3. **`ValidationException: invalid model identifier`** — the id string on the website is the
   *display* id; the callable id differs. Fix: stop guessing and **list it for real** via
   `bedrock.list_inference_profiles()` / `list_foundation_models()`.
4. **`ResourceNotFoundException: use case details have not been submitted`** — Anthropic
   models require a one-time **use-case form** in the Bedrock console (then ~15 min to
   propagate).
5. **`AccessDeniedException: INVALID_PAYMENT_INSTRUMENT`** — the real root cause behind a
   confusing "Marketplace offer accepted → agreement expired" email pair: the AWS account
   had **no valid payment method**, so the Marketplace subscription for any paid model could
   not complete. **Every paid model fails until a valid card is on the account.**
6. **`ValidationException: temperature and top_p cannot both be specified`** — Claude on
   Bedrock rejects sending both. Fix: send **only `temperature`**.

**Lesson:** for Bedrock, fix billing first, then use `list_inference_profiles()` to get the
exact `us.`-prefixed id, then send only `temperature`.

---

## 5. Convergence Behavior — Why Sometimes 6–7 Iterations, Sometimes Never

The loop is **stochastic** (sampling temperature = 1, model nondeterminism). On a good run
the interior solves in **6–7 iterations**; on a bad run it can hit `MAX_ITERS` with a few
constraints still failing. This is expected, and there are concrete reasons:

### The hard constraint cluster
A small set of constraints interact and cause **whack-a-mole**, where fixing one breaks
another:

- **I2 (rooms disjoint)** and **I3 (tile the footprint exactly)** — exact-area tiling. With
  name-only feedback, the model nudges a room, fills one gap, and opens another.
- **I12 (windows)** — one window per exterior wall; after any resize the wall geometry
  changes and windows must move.
- **I15 (no pass-through)** — bedrooms/baths/garage must be dead-ends; a convenient door for
  circulation often turns a bedroom into a corridor.

### A real infeasibility that was masking model quality
With DeepSeek R1 the loop stalled at **9/17** for 12 iterations. Diagnosis showed two root
causes, **neither a model-quality problem**:
1. **I17 garage-front was geometrically impossible** on the locked footprint — the required
   garage setback sat below the footprint's own south edges, so no garage could be both
   south-exterior *and* setback-compliant. **Fixed** by relaxing I17 to "south exterior wall
   on the footprint edge + 200–480 sq ft" (dropping the unsatisfiable setback).
2. **I2 + I3 exact-tiling** with flat name-only feedback. **Mitigated** by **richer feedback**:
   the verifier now prints **violation-location pointers** — e.g.
   `I2: living<->kitchen overlap at x[50,55] y[30,40]`,
   `I3: BLANK boxes: x[5,35] y[23,30]; …`,
   `I12: bedroom window N@(41,55) is NOT on an exterior wall`.
   These are **error pointers from the model's own output** (where the violation is), **not**
   corrected coordinates — so the no-leak rule still holds, but the model has a much better
   chance of fixing the right thing.

Other tightenings: **exactly 3 bedrooms** (no min/max), **bathrooms need only ≥1 window**
(not one per exterior wall).

### What to do when it stalls (built into the UI)
- **Continue** — run more iterations on the *same* conversation (the model already has the
  last failure report). The "2 constraints short" case usually finishes with one Continue.
- **Refine (chat)** — type a change in natural language; the model edits the interior and Z3
  re-checks all 17.

So "sometimes 6–7 iters, sometimes not" is the nature of a stochastic generator against a
hard combinatorial constraint set — the Continue / Refine controls exist precisely to push a
near-miss over the line without restarting.

---

## 6. The Web App — What It Does

### Plot input
- **City default lot** — every city draws a default lot on selection: all four use Seattle's
  original notched outline (6420 ft²), but Bellevue / Bothell / Redmond each apply their **own**
  setbacks + coverage, so the shaded legal buildable area differs per city. (Seattle's lot is
  Z3-verified; the other three draw + accept custom geometry, but their Stage-A Z3 is still TODO.)
- **Custom lot** — type the plot **vertices** (`x,y`, one per line) to define **any
  rectilinear polygon** (rectangle, L, T, notched). The app validates rectilinearity
  (edges must be horizontal/vertical), auto-closes the ring, and computes:
  - the **lot area** (shoelace),
  - the **legal buildable area** = the city's setback inset **clipped to the plot polygon**
    (so it can never lie outside the land — correct for L/T/notched lots),
  - drawn shaded green with its ft² inside the plot.

### Per-city zoning
Setbacks and coverage come from each city's constraint file and are applied automatically:
- **Seattle (NR)** — front 15 / rear 15 / side 5 ft, coverage 35% (Stage-A Z3 fully encoded).
- **Bellevue (R1)** — front 35 / rear 25 / side 5 ft, coverage 35% (setbacks used for custom
  lots; full Stage-A Z3 not yet encoded).
- **Bothell** — front 20 / rear 20 / side 5 ft, coverage 35% (defaults; verify against MC).
- **Redmond (NR)** — front 10 / rear 5 / side 3 ft, coverage 50%.

### Live architectural drawing (SVG)
Rendered like a real plan, North up:
- the **lot land** polygon + street label,
- **setbacks dashed and labelled** (front/rear/side per city),
- **tree keep-out** (Seattle),
- **rooms** colour-coded with **name + area (ft²)**,
- **windows** as wall openings, **doors** as swing arcs, **entry** marker,
- **North arrow** + **scale bar**, on a blueprint-grid backdrop.

### Loop controls
- **Pause / Resume** between iterations, **Step mode** (auto-pause each iteration), **Stop**.
- **Iteration pills** (green pass / red fail), **constraint chips** (✓/✗), live verifier
  report, and the model's streamed answer.

### Human-in-the-loop
- **Continue (+6 iters)** — appears when a run ends below 17/17.
- **Suggest a change** — free-text edit applied to the finished interior, re-verified by Z3.

### Outputs (saved per run)
Each run writes `outputs/run_<timestamp>/`:
`part_a_usage.csv`, `part_b_usage.csv` (iter, prompt/completion/total tokens, seconds,
result + TOTAL row — same format as v8), `footprint.json`, `interior.json`,
`report_A.txt` / `report_B.txt`, `meta.json`, and `refineN` / `continueN` variants.

---

## 7. Architecture & File Map

```
house_layout_app/
├── backend/
│   ├── main.py              # FastAPI: /, /api/cities, /api/lot, /api/buildable,
│   │                        #          /api/generate (SSE), /api/control,
│   │                        #          /api/refine (SSE), /api/continue (SSE)
│   ├── pipeline.py          # generate→verify→fix loop as an event GENERATOR;
│   │                        #   run_full / run_refine / run_continue / _fix_loop
│   ├── llm.py               # Bedrock converse_stream wrapper (bearer key from env)
│   ├── controller.py        # pause / resume / step / stop gate (between iterations)
│   ├── cities.py            # city registry: setbacks, coverage, Stage-A verifier, prompt
│   ├── lot.py               # custom-lot geometry: shoelace, polygon→rects, buildable clip
│   ├── runlog.py            # per-run CSV + JSON + report saver
│   ├── prompts/             # prompt_plot.md, prompt_interior.md, *_Constraints.md
│   └── solvers/             # z3_plot.py (Seattle P1–P7), z3_plot_generic.py (custom lot),
│                            #   z3_interior.py (I1–I17), render_full.py
├── frontend/
│   └── index.html           # single-file UI: form, vertex input, live SVG, controls,
│                            #   constraint panel, refine/continue, SSE reader
├── outputs/                 # run_<timestamp>/ folders (CSV + JSON + reports)
├── requirements.txt
└── README.md
```

**Event protocol (SSE).** The pipeline yields typed dicts streamed to the browser:
`meta`, `stage_start`, `iter_start`, `token`, `iter_result` (candidate + failed[] + report +
usage), `paused`/`resumed`/`stopped`, `locked`, `stage_done` (with `can_refine` /
`can_continue`), `error`, `done`. Stages: **A** footprint, **B** interior, **R** refine,
**C** continue.

---

## 8. How to Run

```powershell
cd C:\Users\rohan\AIGurukul\house_layout_app
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Bedrock API key — NEVER commit it; set per shell:
$env:AWS_BEARER_TOKEN_BEDROCK = "<your-bedrock-api-key>"
$env:LAYOUT_MODEL = "moonshotai.kimi-k2.5"        # or us.anthropic.claude-sonnet-4-6, us.deepseek.r1-v1:0
$env:AWS_REGION   = "us-east-1"

cd backend
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000**. Pick a city (or Custom → type vertices → **Show plot**),
set the room program, **Generate**. Stage A streams and locks the footprint, then Stage B
streams the interior toward 17/17. If it stalls, use **Continue** or **Suggest a change**.

Example custom L-lot vertices:
```
0,0
60,0
60,25
35,25
35,40
0,40
```

---

## 9. Known Limitations / Future Work

- **Room counts are prompt hints, not verifier-enforced.** `z3_interior` currently fixes the
  quota at 3 bedrooms / 2 baths / 1 garage. Parameterize `QUOTA_EXACT` to make the form
  fields drive the verifier.
- **Footprint-shape dropdown is a soft hint, not enforced**, and `rectangle` conflicts with
  Seattle's `P7_nonrect` (which requires a non-rectangular outline) — use Auto/L/T for
  Seattle. Enforcing shape in the verifier is a future step.
- **Setback model on custom lots** measures front/rear/side from the lot **bounding box**
  edges, then clips to the plot. True per-edge erosion at concave notch walls is a
  refinement.
- **Only Seattle has a fully-encoded Stage-A Z3.** Bellevue / Bothell / Redmond ship
  setbacks + markdown constraints; their full Stage-A verifiers are TODO (drop a
  `solvers/z3_<city>.py` and flip `cities.py`).
- **Single global session** (one active run refined/continued at a time) — fine for local
  single-user; multi-user needs per-session keys.
- **Convergence is stochastic** — see Section 5; Continue/Refine are the mitigations.

---

## 10. Security Notes

- The Bedrock API key is read from `AWS_BEARER_TOKEN_BEDROCK` (env) **only** — never
  hardcoded, never committed. Rotate it if it ever lands in chat, a file, or a commit.
- Do not commit keys, `.env`, `__pycache__`, or the `outputs/` runs if they contain anything
  sensitive.
- **No data leak in feedback:** the verifier returns failed-constraint names + violation-
  **location** pointers (errors in the model's own output), never corrected/solution
  coordinates. This is the integrity guarantee of the method.
- `pipeline._extract` runs the model's emitted code block via `exec` to read one data dict.
  Keep the server **local / trusted**; for untrusted input switch to `ast.literal_eval` on
  the dict literal.
- `aws configure` stores the secret in plaintext at `~/.aws/credentials` — prefer the single
  bearer key via env, and use least-privilege IAM.

---

## 11. Full Constraint Reference

These are the hard constraints the Z3 + exact-rational verifier checks. Every one returns
**only its name + a no-coordinate diagnostic** when it fails.

### Stage A — Footprint (`z3_plot.py`, Seattle NR lot)

Lot: bbox `x[0,80] y[0,88]`, cutouts SW `x[0,35]y[0,8]`, SE `x[75,80]y[0,8]`, North `x[0,75]y[84,88]`;
protected tree center `(77.5,86)` r=√3; lot area 6420 sq ft; coverage cap 35% = **2247 sq ft**.

| # | Name | Type | Rule |
|---|---|---|---|
| **P1** | `inside_lot` | Z3 | Every house rect stays in the buildable lot (inside bbox, clear of the 3 cutouts; north edge y=84 for x≤75). |
| **P2** | `setbacks` | Z3 | NR setbacks front 15 / rear 15 / side 5. Side: `x∈[5,75]`. Rear: `y2≤69`. Front: `y1≥15` in notch (x∈[35,75]), `y1≥23` on a wing (floor y=8). |
| **P3** | `clears_tree` | Z3 | No rect enters the tree keep-out circle (center (77.5,86), r=√3). |
| **P4** | `coverage` | Exact | Union footprint area ≤ 2247 sq ft (overlaps counted once). |
| **P5** | `connected` | Computed | Footprint is ONE outline — adjacent pieces share a positive-length wall (no gaps, no corner-only touch). |
| **P6** | `underbuilt` | Exact | Footprint is legal but must GROW to ≥95% of cap (≥2135 sq ft). Only flagged once P1–P5/P7 pass. |
| **P7** | `nonrect` | Exact | Outline must be a rectilinear polygon (L/T/U/Z/cross), NOT a plain rectangle: union ≠ its bounding-box area, ≥2 pieces. |

### Stage B — Interior (`z3_interior.py`, 17 constraints)

Program quota: exactly **1 living + 1 kitchen + 2 bathroom + 1 garage + 3 bedroom**, ≥1 hallway.
"Carpet area" = locked footprint union area.

| # | Name | Type | Rule |
|---|---|---|---|
| **I1** | `rooms_inside` | Z3 | Every room rect lies fully inside the locked footprint. |
| **I2** | `disjoint` | Exact | Room interiors pairwise disjoint (shared walls OK, shared area not). Hint reports overlap box. |
| **I3** | `tile` | Exact | Rooms tile the footprint exactly — union area = footprint area. Hint reports BLANK boxes + spill. |
| **I4** | `program` | Structural | Room mix = 1 living, 1 kitchen, 2 bath, 1 garage, 3 bedroom, ≥1 hallway. |
| **I5** | `living_entry` | Computed | Entry sits on the south wall of the **living** room. |
| **I6** | `living_size` | Exact | Living = 15–25% of carpet (~20%). |
| **I7** | `kitchen_size` | Exact | Kitchen = 10–20% of carpet (~15%). |
| **I8** | `bath_bedroom` | Computed | Each bathroom shares a wall with a bedroom (en-suite/adjacent). |
| **I9** | `baths_apart` | Exact | Two bathroom centers ≥15 ft apart. |
| **I10** | `bath_small` | Exact | Each bath strictly smaller than every living/kitchen/bedroom AND ≤8% of carpet. |
| **I11** | `hallway` | Computed | A hallway shares a wall with ≥2 rooms and connects components. |
| **I12** | `windows` | Computed | living/kitchen/bedroom: exactly ONE window per EXTERIOR wall; bathroom: ≥1 if it has any exterior wall; NO window on an interior wall. |
| **I13** | `doors` | Computed | Each room ≥1 door; every door on a wall shared with another room. Only allowed exterior door = living's south entry. |
| **I14** | `circulation` | Computed | Every room reachable from the entry via a door chain (halls open to each other). |
| **I15** | `no_passthru` | Computed | bedroom/bath/garage are dead-ends — never link 2 other rooms (route through halls). |
| **I16** | `garage_door` | Computed | Exactly 1 garage, joined by a door that does NOT open into a bedroom/bathroom. |
| **I17** | `garage_front` | Z3/Exact | Garage has a south exterior wall (driveway side) on the footprint edge + car-sized 200–480 sq ft. |

---

## 12. Key Code Snippets

### The no-leak verifier contract (Stage A)
The verifier returns **only failed names + a printed report** — never fixed coordinates.
`_valid(pred)` proves a rect legal iff `Not(pred)` is **unsat**:

```python
def _valid(pred):
    s = Solver()
    s.add(Not(pred))
    return s.check() == unsat          # legal  <=>  no counterexample

def verify(footprint):
    house = footprint["house"]
    failed = []
    if not all(_valid(_inside_lot(r)) for r in house): failed.append("P1_inside_lot")
    if not all(_valid(_setbacks(r))   for r in house): failed.append("P2_setbacks")
    if not all(_valid(_clears_tree(r)) for r in house): failed.append("P3_clears_tree")
    area = _union_area(house)
    if area > CAP + EPS:    failed.append("P4_coverage")
    if not _connected(house): failed.append("P5_connected")
    # ... P7 non-rect, P6 underbuilt ...
    return failed                       # NAMES ONLY — no coordinates leave
```

### Exact-rational union area (overlaps counted once)
Sweep over the x/y coordinate grid, test each cell's center for membership. Uses
`Fraction` so there is **no float drift** in coverage/tiling checks:

```python
def _union_area(rects):
    fr = [_fr(r) for r in rects]
    xs = sorted({r[0] for r in fr} | {r[2] for r in fr})
    ys = sorted({r[1] for r in fr} | {r[3] for r in fr})
    total = F(0)
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i+1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j+1]) / 2
            if any(x1 < cx < x2 and y1 < cy < y2 for (x1,y1,x2,y2) in fr):
                total += (xs[i+1]-xs[i]) * (ys[j+1]-ys[j])
    return total
```

### Setback predicate (per-wall, notch vs wing front line)
Front setback is measured off the *local* south floor (0 in the central notch, 8 on a wing):

```python
def _setbacks(rect):
    x1, y1, x2, y2 = _R(rect)
    rx1, _, rx2, _ = rect
    floor = _front_floor(rx1, rx2)        # 0 in notch x[35,75], else 8
    return And(x1 >= WEST + SET_SIDE,     # x >= 5
               x2 <= EAST - SET_SIDE,     # x <= 75
               y2 <= NORTH - SET_REAR,    # y2 <= 69
               y1 >= floor + SET_FRONT)   # y1 >= 15 (notch) / 23 (wing)
```

### Location-pointer feedback (Stage B I2) — still no leak
The hint names WHERE the violation is **in the model's own output** (the overlap box of two
rects it submitted), never a corrected position:

```python
for i in range(len(all_rects)):
    for j in range(i + 1, len(all_rects)):
        if owner_idx[i] != owner_idx[j] and _overlap(all_rects[i], all_rects[j]):
            ax1, ay1, ax2, ay2 = _fr(all_rects[i]); bx1, by1, bx2, by2 = _fr(all_rects[j])
            ox1, oy1 = max(ax1, bx1), max(ay1, by1)
            ox2, oy2 = min(ax2, bx2), min(ay2, by2)
            overlaps.append(f"{owner[i]}<->{owner[j]} overlap at "
                            f"x[{float(ox1):.0f},{float(ox2):.0f}] y[{float(oy1):.0f},{float(oy2):.0f}]")
```

### The generate → verify → fix loop (pipeline, as an SSE generator)
Call model → parse its `footprint`/`interior` code block → verify → feed the report back:

```python
for it in range(1, max_iters + 1):
    CTRL.gate()                                   # pause/step/stop between iters
    reply, usage, sec = llm.ask(msgs, on_token=on_token)
    msgs.append({"role": "assistant", "content": reply})
    cand = _extract(reply, var)                    # exec the ```python``` block -> dict
    failed, report = _report(verify_fn, cand)      # capture verifier stdout
    sat = not failed
    yield {"type": "iter_result", "iter": it, "candidate": cand,
           "failed": failed, "report": report, "sat": sat}
    if sat:
        yield {"type": "stage_done", "sat": True, "candidate": cand}
        return
    msgs.append({"role": "user",
                 "content": report + f"\nFix the failed constraints. Re-emit ONLY the `{var}` code block."})
```

### Bedrock streaming call (only `temperature`, no `top_p`)
Claude on Bedrock rejects both params together — send temperature alone:

```python
resp = client.converse_stream(
    modelId=MODEL,
    messages=bedrock_msgs,
    system=[{"text": system_prompt}],
    inferenceConfig={"maxTokens": 16384, "temperature": 1},   # NO topP
)
```

### Custom-lot buildable area (setback inset clipped to the plot)
Legal buildable = the bbox setback inset **intersected** with the plot polygon's rects, so it
can never spill outside an L/T/notched lot:

```python
inset = _buildable_rect(bbox, setbacks, street)     # erode bbox by setbacks
buildable_rects = [c for r in plot_rects if (c := _clip(r, inset))]
buildable_area  = sum(shoelace-style area of each clipped rect)
```

---

## 13. A Complete Passing Example (Real Z3 Solver Output)

Below is **one fully legal solution** on the Seattle lot, with the **actual printed output of
the Z3 + exact verifier** for both stages (run, not invented). All 24 constraints pass
(7 footprint + 17 interior).

### Stage A — the locked footprint

An L-shaped footprint, 2 pieces, 2140 sq ft = 95.2% of the 2247 cap:

```python
footprint = {"house": [(5, 23, 75, 49), (35, 15, 75, 23)]}
```

**Z3 Stage-A solver output:**

```text
=== Agent 2 (Stage A) footprint report — Z3 + exact ===
  pieces=2  footprint=2140.0 sq ft  cap=2247  utilization=95.2%  headroom=107.0 sq ft
  [PASS] P1 inside lot        (Z3)
  [PASS] P2 setbacks 15/15/5  (Z3)
  [PASS] P3 clears tree       (Z3)
  [PASS] P4 coverage <=2247   (Exact)
  [PASS] P5 one outline       (Computed)
  [PASS] P7 rectilinear poly  (Exact)
  [PASS] P6 area maximized    (Exact)
  ---> 7/7 passed.
  Footprint LEGAL and MAXIMIZED. Lock it and proceed to Stage B (interior).
```

The footprint is **locked** and handed to Stage B as `house`.

### Stage B — the interior that tiles it

9 rooms (1 living + 1 kitchen + 1 garage + 1 hallway spine + 3 bedrooms + 2 bathrooms),
tiling the locked footprint exactly:

```python
interior = {
    "house": [(5, 23, 75, 49), (35, 15, 75, 23)],      # locked footprint
    "entry": (20, 23),                                  # south wall of the living room
    "rooms": [
        {"type": "living",   "rects": [(5, 23, 35, 36)],
         "windows": [("S", 10, 23), ("W", 5, 30)], "doors": [(20, 23), (20, 36)]},
        {"type": "kitchen",  "rects": [(35, 23, 75, 32)],
         "windows": [("E", 75, 27)], "doors": [(55, 32), (55, 23)]},
        {"type": "garage",   "rects": [(35, 15, 75, 23)],
         "windows": [], "doors": [(55, 23)]},
        {"type": "hallway",  "rects": [(35, 32, 75, 36), (5, 36, 75, 40)],
         "windows": [], "doors": [(20, 36), (55, 32), (15, 40), (29, 40),
                                   (43, 40), (57, 40), (68, 40)]},
        {"type": "bedroom",  "rects": [(5, 40, 25, 49)],
         "windows": [("N", 15, 49), ("W", 5, 44)], "doors": [(15, 40)]},
        {"type": "bathroom", "rects": [(25, 40, 33, 49)],
         "windows": [("N", 29, 49)], "doors": [(29, 40)]},
        {"type": "bedroom",  "rects": [(33, 40, 53, 49)],
         "windows": [("N", 43, 49)], "doors": [(43, 40)]},
        {"type": "bathroom", "rects": [(53, 40, 61, 49)],
         "windows": [("N", 57, 49)], "doors": [(57, 40)]},
        {"type": "bedroom",  "rects": [(61, 40, 75, 49)],
         "windows": [("N", 68, 49), ("E", 75, 44)], "doors": [(68, 40)]},
    ],
}
```

**Z3 Stage-B solver output:**

```text
=== Agent 2 (Stage B) interior report — Z3 + exact ===
  carpet(footprint)=2140.0 sq ft   rooms=9
    living      390.0 sq ft  (18.2%)
    kitchen     360.0 sq ft  (16.8%)
    bedroom     486.0 sq ft  (22.7%)
    bathroom    144.0 sq ft  ( 6.7%)
    garage      320.0 sq ft  (15.0%)
    hallway     440.0 sq ft  (20.6%)
  [PASS] I1 rooms inside        (Z3)
  [PASS] I2 rooms disjoint      (Exact)
  [PASS] I3 tiles footprint     (Exact)
  [PASS] I4 room mix            (Structural)
  [PASS] I5 living at entry     (Computed)
  [PASS] I6 living ~20%         (Exact)
  [PASS] I7 kitchen ~15%        (Exact)
  [PASS] I8 bath by bedroom     (Computed)
  [PASS] I9 baths >=15 apart    (Exact)
  [PASS] I10 bath smallest      (Exact)
  [PASS] I11 hallway connects   (Computed)
  [PASS] I12 window per wall    (Computed)
  [PASS] I13 doors on shared    (Computed)
  [PASS] I14 all reachable      (Computed)
  [PASS] I15 no thru priv       (Computed)
  [PASS] I16 garage door ok     (Computed)
  [PASS] I17 garage south+size  (Z3/Exact)
  ---> 17/17 passed.
  Interior PASS. Render the final layout.
```

`verify()` returns `[]` (empty failed-list) — the loop **terminates**, the layout is rendered,
and the run is saved to `outputs/run_<timestamp>/`. This is the target state every generate →
verify → fix loop drives toward.

### Reading the layout
- **Living** SW corner, entry on its south wall — you open into the living room.
- **Garage** in the south wing, south wall on the lot edge for the driveway.
- **Kitchen** beside the living, east window.
- **Hallway** spine runs east–west; every bedroom and bathroom hangs off it (dead-ends, no
  walk-through).
- **3 bedrooms + 2 bathrooms** along the north wall; baths tucked between bedrooms (en-suite
  adjacency), the two baths 28 ft apart, each window on the north exterior wall.

---

## 14. How the Loop Works — Step by Step (with Flowchart)

> **Deep dive:** a far more comprehensive standalone walkthrough lives in
> **[`HOW_THE_LOOP_WORKS.md`](HOW_THE_LOOP_WORKS.md)** — full code path of one iteration,
> message-growth mechanics, the no-leak contract, controller, SSE event table, both worked
> examples, and an FAQ. The section below is the summary.

The whole system is a **generate → verify → fix** loop run **twice** (Stage A footprint, then
Stage B interior). Two actors only:

- **Agent 1 = Kimi K2.5** — the LLM generator. Sees the prompt + every prior failure report,
  emits one ```python``` code block (`footprint` dict in Stage A, `interior` dict in Stage B).
- **Agent 2 = Z3 verifier** — exact-rational + Z3 solver code (written by **Claude Opus 4.8,
  high effort**). Returns `[]` if legal, else a list of **failed-constraint names** + a printed
  **no-coordinate** report.

### Full flowchart

```mermaid
flowchart TD
    U([User: city / custom lot + room program]) --> A0

    subgraph STAGE_A["STAGE A — Footprint (z3_plot.py, P1-P7)"]
        A0[Build Agent-1 prompt:<br/>lot geometry, setbacks, coverage cap] --> A1
        A1["Agent 1 = KIMI<br/>proposes footprint = house: rects"] --> A2
        A2["_extract: exec the python block -> dict"] --> A3
        A3{"Agent 2 = Z3<br/>verify(footprint)<br/>P1-P7 all pass?"}
        A3 -- "NO: failed names + report<br/>(no coordinates)" --> A4["append report to chat<br/>'Fix failed constraints,<br/>re-emit footprint block'"]
        A4 --> A5{iter < MAX_ITERS=12?}
        A5 -- yes --> A1
        A5 -- no --> AX[[Stage A failed:<br/>no usable footprint]]
        A3 -- "YES: returns []" --> ALOCK[[LOCK footprint as house]]
    end

    ALOCK --> B0

    subgraph STAGE_B["STAGE B — Interior (z3_interior.py, I1-I17)"]
        B0["Build Agent-1 prompt:<br/>locked house + program quota"] --> B1
        B1["Agent 1 = KIMI<br/>proposes interior:<br/>rooms, doors, windows, entry"] --> B2
        B2["_extract -> dict<br/>force house = locked footprint"] --> B3
        B3{"Agent 2 = Z3<br/>verify(interior)<br/>I1-I17 all pass?"}
        B3 -- "NO: failed names + location pointers<br/>(model's own coords, no fix)" --> B4["append report to chat<br/>'Fix failed constraints,<br/>re-emit interior block'"]
        B4 --> B5{iter < MAX_ITERS=12?}
        B5 -- yes --> B1
        B5 -- no --> BSTALL[[Stalls below 17/17<br/>-> offer Continue / Refine]]
        B3 -- "YES: returns []" --> DONE[[Interior PASS 17/17<br/>render + save outputs]]
    end

    BSTALL -. "Continue: +6 iters, same chat" .-> B1
    DONE -. "Refine: user types a change" .-> B1

    classDef kimi fill:#fde68a,stroke:#b45309,color:#000;
    classDef z3 fill:#bfdbfe,stroke:#1e40af,color:#000;
    classDef done fill:#bbf7d0,stroke:#15803d,color:#000;
    class A1,B1 kimi;
    class A3,B3 z3;
    class ALOCK,DONE done;
```

If your viewer can't render Mermaid, the same loop as plain text:

```text
                ┌──────────────────────────────────────────────┐
   user input → │  STAGE A  (footprint, constraints P1–P7)      │
                │                                               │
                │   ┌───────────────┐   propose    ┌─────────┐  │
                │   │ AGENT 1: KIMI │ ───────────► │ extract │  │
                │   │  (generator)  │   footprint  │  dict   │  │
                │   └───────▲───────┘              └────┬────┘  │
                │           │ report (names only)       │       │
                │           │ NO coordinates            ▼       │
                │   ┌───────┴────────────────────┐  ┌────────┐  │
                │   │ AGENT 2: Z3 VERIFIER        │◄─┤ verify │  │
                │   │ (z3_plot.py, by Claude 4.8) │  └────────┘  │
                │   └───────┬────────────────────┘              │
                │     pass? │ no  → loop (≤12 iters)            │
                │           │ yes → LOCK footprint              │
                └───────────┼───────────────────────────────────┘
                            ▼
                ┌──────────────────────────────────────────────┐
                │  STAGE B  (interior, constraints I1–I17)      │
                │   AGENT 1 KIMI  →  extract  →  AGENT 2 Z3     │
                │   (rooms/doors/windows)        (z3_interior)  │
                │   pass 17/17? yes → render + save             │
                │              no  → loop ≤12, then Continue /  │
                │                    Refine (human in the loop) │
                └──────────────────────────────────────────────┘
```

### Step by step (one iteration)

What happens on each pass of the loop (`pipeline.run_stage` → `_extract` → `_report`):

1. **Build the message list.** `[system prompt, user turn]` on iter 1; on later iters the chat
   already holds every prior `(assistant proposal, verifier report)` pair. Chat APIs are
   stateless, so the **whole history is resent each iteration** (later iters cost more tokens).
2. **Agent 1 (Kimi) generates.** `llm.ask(msgs)` streams reasoning + answer tokens live to the
   browser. Kimi must reply with exactly one ```python``` block defining `footprint` (A) or
   `interior` (B).
3. **Extract the candidate.** `_extract` pulls the last ```python``` block and `exec`s it to get
   the dict. If there's no valid block, the iteration is marked `PARSE` failed and Kimi is asked
   to re-send only the code block.
4. **Agent 2 (Z3) verifies.** `verify(candidate)` runs the exact-rational + Z3 checks
   (P1–P7 or I1–I17). It **prints a report** (captured via `redirect_stdout`) and **returns the
   list of failed names**.
5. **Decision.**
   - **`failed == []`** → constraints all pass. Stage A: **lock** the footprint and move to
     Stage B. Stage B: **render + save**, loop ends.
   - **`failed != []`** → append the report to the chat with *"Fix the failed constraints,
     re-emit ONLY the code block"* and loop back to step 2 — **up to `MAX_ITERS = 12`**.
6. **Gate.** Between iterations the `Controller` checks **pause / step / stop** (so the UI can
   halt the loop without killing the server).

### The no-leak feedback (why this is neuro-symbolic, not just a solver)

The verifier (Agent 2) **never hands back a fixed coordinate.** It returns only:
- the **names** of the failed constraints (e.g. `I2_disjoint`, `I12_windows`), and
- **violation-location pointers into the model's OWN output** — e.g.
  `living<->kitchen overlap at x[50,55] y[30,40]`, or
  `bedroom window N@(41,55) is NOT on an exterior wall`.

That tells Kimi **where its own proposal is wrong**, never what the right answer is. Kimi
re-derives every fix. If Agent 2 returned corrected coordinates, the LLM would be a transcriber
and the solver would be doing the design — so the no-leak rule is the integrity guarantee of the
method. (Concrete report text in **§5** and **§12**.)

### Termination & escape hatches
- **Converged** — `verify` returns `[]`. Typical good run: Stage A 1–2 iters, Stage B 6–7 iters.
- **Exhausted** — hit `MAX_ITERS=12` still failing (the hard I2/I3/I12/I15 cluster, §5). Then:
  - **Continue** — `run_continue` adds +6 iterations on the *same* chat (Kimi keeps the last
    report). The "2 short" case usually finishes.
  - **Refine** — `run_refine`: user types a natural-language change; Kimi edits the interior and
    Z3 re-checks all 17. This is the **human-in-the-loop** touch.

### Where Claude Opus 4.8 fits
Claude Opus 4.8 (high effort) is **not** in the runtime loop. It is the model that **engineered
Agent 2** — the entire `solvers/` package: the exact-rational union-area geometry, the Z3
legality predicates, the no-leak diagnostic reports, and the I1–I17 / P1–P7 constraint encodings.
At run time only **Kimi + Z3** execute.
