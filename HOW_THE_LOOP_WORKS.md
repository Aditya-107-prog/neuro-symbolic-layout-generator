# How the Loop Works — The Neuro-Symbolic Generate → Verify → Fix Engine

A deep, standalone walkthrough of the engine that drives House Layout Studio. This document
explains **every actor, every step, every event, and every escape hatch** of the loop, with
flowcharts, real code, and real solver output. (For the project journey, model history, and
constraint reference, see `README.md`.)

---

## Table of Contents
1. [The one-paragraph summary](#1-the-one-paragraph-summary)
2. [The actors](#2-the-actors-who-does-what)
3. [The two stages](#3-the-two-stages)
4. [Master flowchart](#4-master-flowchart)
5. [Anatomy of a single iteration](#5-anatomy-of-a-single-iteration-the-real-code-path)
6. [The message history (and why it grows)](#6-the-message-history-and-why-it-grows)
7. [The no-leak feedback contract](#7-the-no-leak-feedback-contract-the-heart-of-the-method)
8. [Pause / Step / Stop — the controller](#8-pause--step--stop--the-controller)
9. [The event stream (SSE)](#9-the-event-stream-sse-what-the-browser-sees)
10. [Termination, stalls, and human-in-the-loop](#10-termination-stalls-and-human-in-the-loop)
11. [Fully worked example — A then B](#11-fully-worked-example--stage-a-then-stage-b)
12. [Where Claude Opus 4.8 fits](#12-where-claude-opus-48-fits)
13. [FAQ / gotchas](#13-faq--gotchas)

---

## 1. The one-paragraph summary

A single LLM (**Kimi K2.5**, "Agent 1") proposes a house layout as a Python dict. A **Z3 +
exact-rational verifier** ("Agent 2", written by **Claude Opus 4.8, high effort**) checks that
proposal against hard building-code + architectural constraints and returns **only the names of
the failed constraints plus a no-coordinate report**. The orchestrator appends that report to
the chat and asks Kimi to fix it. This **generate → verify → fix** cycle repeats up to 12 times
per stage. It runs **twice**: Stage A finds a legal building **footprint**, which is then
**locked**; Stage B fills that footprint with a legal **interior**. Because the verifier never
hands back corrected coordinates, the LLM does all the actual design — that is what makes the
system *neuro-symbolic* rather than "a solver with an LLM wrapper."

---

## 2. The actors — who does what

| Actor | Identity | Responsibility | Never does |
|---|---|---|---|
| **Agent 1 — Generator** | **Kimi K2.5** (`moonshotai.kimi-k2.5`) on AWS Bedrock; swap via `$LAYOUT_MODEL` | Reads prompt + all prior failure reports; emits ONE ```python``` block (`footprint` or `interior` dict). Re-derives every fix itself. | — |
| **Agent 2 — Verifier** | **Z3 + exact-rational solver**: `solvers/z3_plot.py` (P1–P7), `solvers/z3_interior.py` (I1–I17) | Checks the proposal exactly; prints a report; returns the list of failed-constraint names. | **Never** returns a corrected coordinate or a satisfying model. |
| **Orchestrator** | `pipeline.py` (generator function), `main.py` (FastAPI + SSE) | Builds messages, calls Agent 1, runs Agent 2, decides loop/stop, streams events. | — |
| **Controller** | `controller.py` (`threading.Event` gate) | Pause / Resume / Step / Stop between iterations. | — |
| **The author of Agent 2** | **Claude Opus 4.8 (high effort)** | Wrote the entire `solvers/` package (geometry, Z3 predicates, no-leak reports, constraint encodings). | **Does not run inside the loop.** |

> **Read this twice:** at run time there are exactly **two** things executing — **Kimi** and the
> **Z3 verifier**. Claude Opus 4.8 is the model that *engineered* the verifier; it is not called
> during a run.

---

## 3. The two stages

The problem is split so each stage has a small, checkable job.

### Stage A — Footprint (`z3_plot.py`, constraints P1–P7)
Find the **largest legal building outline** on the lot under zoning rules: inside the lot,
setbacks (front/rear/side), coverage cap, tree keep-out, one connected outline, a
non-rectangular (rectilinear) shape, and ≥95% of the coverage cap (maximize). Output:

```python
footprint = {"house": [(x1, y1, x2, y2), ...]}   # union of axis-aligned rects
```

When P1–P7 all pass, the footprint is **locked** — its `house` rect list is frozen and passed
into Stage B verbatim.

### Stage B — Interior (`z3_interior.py`, constraints I1–I17)
Fill the **locked** footprint with rooms, doors, windows, and an entry, satisfying 17 realism +
code constraints (exact tiling, room program, bathroom rules, hallway connectivity, windows per
exterior wall, circulation, no walk-through bedrooms, garage placement). Output:

```python
interior = {
    "house": [...],                                  # the LOCKED footprint (echoed back)
    "entry": (x, y),                                 # one point on the south house wall
    "rooms": [
        {"type": "living"|"kitchen"|"bedroom"|"bathroom"|"hallway"|"garage",
         "rects":   [(x1,y1,x2,y2), ...],
         "windows": [("S"|"N"|"W"|"E", x, y), ...],
         "doors":   [(x, y), ...]},
        ...
    ],
}
```

The orchestrator **forces** `interior["house"]` back to the locked footprint after every parse,
so a Stage-B proposal can never silently change the building outline.

---

## 4. Master flowchart

```mermaid
flowchart TD
    U([User picks city / custom lot<br/>+ room program]) --> P[pipeline.run_full]

    P --> A0

    subgraph SA["STAGE A — FOOTPRINT  (z3_plot.py · P1–P7)"]
        direction TB
        A0["Build Agent-1 prompt:<br/>lot bbox, cutouts, setbacks,<br/>coverage cap, tree"] --> A1
        A1["AGENT 1 = KIMI<br/>stream reasoning+answer<br/>emit footprint = house: rects"]:::kimi --> A2
        A2["_extract():<br/>regex last python block<br/>exec -> dict"] --> A3
        A3{"AGENT 2 = Z3<br/>verify(footprint)<br/>P1–P7 pass?"}:::z3
        A3 -- "NO -> failed names + report<br/>(utilization %, headroom,<br/>NO coordinates)" --> A4["append report to chat:<br/>'Fix failed constraints.<br/>Re-emit footprint block.'"]
        A4 --> A5{iter < 12?}
        A5 -- yes --> A1
        A5 -- no --> AX[["Stage A exhausted:<br/>no usable footprint<br/>(error event)"]]
        A3 -- "YES -> verify returns []" --> ALOCK[["LOCK footprint<br/>house is frozen"]]:::done
    end

    ALOCK --> B0

    subgraph SB["STAGE B — INTERIOR  (z3_interior.py · I1–I17)"]
        direction TB
        B0["Build Agent-1 prompt:<br/>locked house + program quota<br/>(3 bed / 2 bath / 1 garage...)"] --> B1
        B1["AGENT 1 = KIMI<br/>emit interior =<br/>rooms, doors, windows, entry"]:::kimi --> B2
        B2["_extract -> dict<br/>FORCE house = locked footprint"] --> B3
        B3{"AGENT 2 = Z3<br/>verify(interior)<br/>I1–I17 pass?"}:::z3
        B3 -- "NO -> failed names +<br/>location pointers into<br/>model's OWN output" --> B4["append report to chat:<br/>'Fix failed constraints.<br/>Re-emit interior block.'"]
        B4 --> B5{iter < 12?}
        B5 -- yes --> B1
        B5 -- no --> BSTALL[["Below 17/17:<br/>offer Continue / Refine"]]
        B3 -- "YES -> verify returns []" --> DONE[["PASS 17/17<br/>render + save outputs/"]]:::done
    end

    BSTALL -. "Continue: run_continue<br/>+6 iters, SAME chat" .-> B1
    DONE   -. "Refine: run_refine<br/>user types a change" .-> B1

    classDef kimi fill:#fde68a,stroke:#b45309,color:#000;
    classDef z3 fill:#bfdbfe,stroke:#1e40af,color:#000;
    classDef done fill:#bbf7d0,stroke:#15803d,color:#000;
```

### ASCII fallback (no Mermaid renderer)

```text
  user input
      │
      ▼
╔═══════════════════════ STAGE A — FOOTPRINT (P1–P7) ═══════════════════════╗
║                                                                            ║
║   ┌─────────────────┐  propose footprint   ┌───────────┐                   ║
║   │ AGENT 1 : KIMI  │ ───────────────────► │ _extract  │                   ║
║   │  (generator)    │                      │  -> dict  │                   ║
║   └────────▲────────┘                      └─────┬─────┘                   ║
║            │  report: failed NAMES only                │                    ║
║            │  (+ utilization %, headroom)               ▼                    ║
║   ┌────────┴───────────────────────────┐      ┌──────────────┐             ║
║   │ AGENT 2 : Z3 VERIFIER              │ ◄──── │  verify()    │             ║
║   │ z3_plot.py  (by Claude Opus 4.8)   │      └──────────────┘             ║
║   └────────┬───────────────────────────┘                                   ║
║      pass? │ no  → loop  (max 12 iters)                                     ║
║            │ yes → LOCK footprint  ───────────────┐                         ║
╚════════════╪══════════════════════════════════════╪═════════════════════════╝
             │                                       │ locked house
             ▼                                       ▼
╔═══════════════════════ STAGE B — INTERIOR (I1–I17) ═══════════════════════╗
║   AGENT 1 KIMI ──► _extract (force house=locked) ──► AGENT 2 Z3            ║
║   (rooms/doors/windows/entry)                       (z3_interior.py)        ║
║                                                                            ║
║   pass 17/17?  ── yes ─► render layout + save outputs/run_<ts>/            ║
║                └─ no  ─► loop ≤12 → then Continue (+6) or Refine (chat)     ║
╚════════════════════════════════════════════════════════════════════════════╝
```

---

## 5. Anatomy of a single iteration (the real code path)

One pass of `pipeline.run_stage` (lightly trimmed):

```python
for it in range(1, max_iters + 1):          # max_iters = 12
    # 1) GATE: honor pause / step / stop between iterations
    if CTRL.paused:
        yield {"type": "paused", "stage": stage, "next_iter": it}
    CTRL.gate()                              # blocks here while paused; raises Stopped on stop
    yield {"type": "iter_start", "stage": stage, "iter": it}

    # 2) AGENT 1 (Kimi) generates — tokens stream live to the browser
    buffered = []
    reply, usage, sec = llm.ask(msgs, on_token=lambda k, t: buffered.append((k, t)))
    for kind, text in buffered:
        yield {"type": "token", "stage": stage, "iter": it, "kind": kind, "text": text}
    msgs.append({"role": "assistant", "content": reply})

    # 3) EXTRACT the candidate dict from the python block
    try:
        cand = _extract(reply, var)          # var = "footprint" or "interior"
    except Exception as e:
        yield {"type": "iter_result", ..., "failed": ["PARSE"], "report": f"parse failed: {e}"}
        msgs.append({"role": "user", "content": f"Output must be ONE ```python``` block defining `{var}`. Re-send it."})
        continue

    # 4) AGENT 2 (Z3) verifies — capture its printed report, get failed names
    failed, report = _report(verify_fn, cand)
    sat = not failed
    yield {"type": "iter_result", "stage": stage, "iter": it, "candidate": cand,
           "failed": failed, "report": report, "usage": _usage(usage),
           "seconds": round(sec, 1), "sat": sat}

    # 5) DECISION
    if sat:
        yield {"type": "stage_done", "stage": stage, "sat": True, "candidate": cand}
        return                               # converged
    CTRL.after_iter()                        # step mode: auto-pause before next iter
    msgs.append({"role": "user",
                 "content": report + f"\nFix the failed constraints. Re-emit ONLY the `{var}` code block."})
# fell out of the for-loop -> exhausted (sat == False)
yield {"type": "stage_done", "stage": stage, "sat": False, "candidate": cand}
```

The two helpers it leans on:

```python
def _extract(text, var):
    blocks = re.findall(r"```(?:python)?\s*(.*?)```", text, re.S)
    code = blocks[-1] if blocks else text     # take the LAST fenced block
    ns = {}
    exec(code, ns)                            # model output -> a data dict
    if var not in ns:
        raise ValueError(f"model output had no `{var}` dict")
    return ns[var]

def _report(verify_fn, cand):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):     # capture the verifier's printed report
        failed = verify_fn(cand)
    return failed, buf.getvalue()             # (list-of-names, printed-text)
```

> **Security note:** `_extract` runs the model's emitted code via `exec` to read one data dict.
> Keep the server **local / trusted**. For untrusted input, swap `exec` for `ast.literal_eval`
> on the dict literal so no arbitrary code runs.

---

## 6. The message history (and why it grows)

Chat APIs are **stateless** — the model remembers nothing between calls, so the **entire
conversation is resent on every iteration**. The list looks like:

```text
iter 1 sends:  [system, user(task)]
iter 2 sends:  [system, user(task), assistant(proposal#1), user(report#1 + "fix it")]
iter 3 sends:  [system, user(task), assistant#1, user(report#1), assistant#2, user(report#2), ...]
...
```

Consequences:
- **Later iterations cost more tokens** (prompt grows by one proposal + one report each loop).
  The per-stage `*_usage.csv` shows `prompt_tokens` climbing while `completion_tokens` stays
  roughly flat. This is why the loop is capped at 12 — cost and latency grow with depth.
- **The model has full context** of everything it already tried and every failure — that is
  what lets it stop repeating the same mistake (most of the time; see the whack-a-mole note in
  `README.md` §5).
- **Continue / Refine reuse this same list** (the `record["msgs"]` saved at stage end), so the
  model picks up exactly where it left off, last failure report still in view.

---

## 7. The no-leak feedback contract (the heart of the method)

This is the single most important design rule. **Agent 2 returns only what is wrong, never how
to fix it.**

### What the verifier IS allowed to return
1. **Failed-constraint names** — e.g. `["I2_disjoint", "I12_windows", "I15_no_passthru"]`.
2. **A printed report** containing:
   - a generic description of each failed rule (no numbers from the answer key), and
   - **violation-location pointers into the model's OWN submitted coordinates** — i.e. "*this
     rect you wrote overlaps that rect you wrote, here*", e.g.:
     ```text
     - I2_disjoint: Two rooms overlap in area...
         -> living<->kitchen overlap at x[50,55] y[30,40]
     - I3_tile: Rooms do not tile the footprint exactly...
         -> BLANK (uncovered) boxes: x[5,35] y[23,30]; rooms cover 1980 vs footprint 2140 (-160)
     - I12_windows: Window placement wrong...
         -> bedroom window N@(41,55) is NOT on an exterior wall
     ```

### What the verifier is NEVER allowed to return
- A **corrected coordinate** ("move the window to (44,49)").
- A **satisfying model** from Z3 (the solver *can* produce one — that would be the leak).
- Any number that constitutes part of the **answer**.

### Why it matters
If Agent 2 handed back fixed coordinates, Agent 1 would just **transcribe** them and the Z3
solver would be doing the design. The whole claim — *the LLM is doing spatial reasoning* —
would collapse. The location pointers are a careful middle ground: they point at the **error in
the model's own output** (which it already knows), giving it a much better chance of fixing the
*right* thing, **without** revealing the solution. The `verify()` function therefore returns a
plain `list` of names and `print()`s the report; it never `return`s geometry.

---

## 8. Pause / Step / Stop — the controller

`controller.py` is a thread gate built on `threading.Event`, checked **between iterations** (so
a halt never corrupts a half-finished proposal).

```python
class Controller:
    def gate(self):           # called at the top of each iteration
        if self._stop: raise Stopped()
        self._gate.wait()     # blocks while paused
        if self._stop: raise Stopped()
    def after_iter(self):     # in step mode, auto-pause before the next iteration
        if self._step: self.pause()
```

| Control | Effect |
|---|---|
| **Pause** | Loop blocks at the next `gate()`; current iteration finishes first. |
| **Resume** | Releases the gate; loop continues. |
| **Step** | Auto-pauses after every iteration — advance one at a time. |
| **Stop** | `gate()` raises `Stopped`; the stage ends cleanly with `sat=False`. |

The UI buttons POST to `/api/control` which flips these flags on the global `CTRL`.

---

## 9. The event stream (SSE) — what the browser sees

`pipeline` is a **generator**; `main.py` wraps each yielded dict as a Server-Sent Event. The
frontend reads the stream with `fetch` + `ReadableStream` (an `EventSource` can't POST) and
updates the SVG live.

| Event `type` | When | Key fields |
|---|---|---|
| `meta` | run start | city, model, request |
| `stage_start` | each stage begins | `stage` (A/B/R/C) |
| `iter_start` | each iteration begins | `stage`, `iter` |
| `token` | streamed model output | `kind` (reasoning/answer), `text` |
| `iter_result` | after verify | `candidate`, `failed[]`, `report`, `usage{}`, `seconds`, `sat` |
| `paused` / `resumed` / `stopped` | controller actions | `stage`, `iter` |
| `locked` | Stage A passes | `house` (the frozen footprint) |
| `stage_done` | stage ends | `sat`, `candidate`, `can_refine`, `can_continue` |
| `error` | unrecoverable | `message` |
| `done` | run fully finished | — |

**Stages:** `A` footprint · `B` interior · `R` refine · `C` continue.

Each run also writes `outputs/run_<timestamp>/`: `part_a_usage.csv`, `part_b_usage.csv`
(iter, prompt/completion/total tokens, seconds, result, + TOTAL row), `footprint.json`,
`interior.json`, `report_A.txt`, `report_B.txt`, `meta.json`, and `refineN` / `continueN`
variants.

---

## 10. Termination, stalls, and human-in-the-loop

A stage ends in one of three ways:

1. **Converged** — `verify` returns `[]`. Stage A locks; Stage B renders + saves. Typical good
   run: **Stage A 1–2 iters, Stage B 6–7 iters**.
2. **Exhausted** — hit `MAX_ITERS = 12` still failing. Usually the hard cluster **I2/I3/I12/I15**
   (exact tiling ↔ windows ↔ no-passthru interacting; fixing one re-breaks another). The run
   doesn't die — it offers two escape hatches.
3. **Stopped** — user hit Stop; stage ends with `sat=False`.

### The two human-in-the-loop hatches (Stage B only)

```python
def run_continue(msgs, house, verify_b, max_iters=6):
    # +6 more iterations on the SAME conversation, no new instruction.
    # The model still has the last failure report -> usually finishes a "2-short" run.

def run_refine(msgs, house, verify_b, instruction, max_iters=6):
    # Apply a free-text user change ("make the kitchen bigger", "move the garage west"),
    # then re-verify ALL 17 constraints. The change must keep the layout legal.
```

Both reuse the saved Stage-B `msgs` (so full context is intact) and force `house` back to the
locked footprint each iteration. **Continue** is for *near-misses*; **Refine** is for *taste*
("I want a change") — the design stays legal because Z3 re-checks everything.

---

## 11. Fully worked example — Stage A then Stage B

Real, verified output on the Seattle lot. (Footprint and interior both run through the actual
verifiers; all 24 checks pass.)

### Stage A — proposal and solver output

```python
footprint = {"house": [(5, 23, 75, 49), (35, 15, 75, 23)]}   # L-shape, 2 pieces, 2140 sq ft
```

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

→ `verify` returns `[]` → footprint **locked** as `house`.

### Stage B — proposal and solver output

```python
interior = {
    "house": [(5, 23, 75, 49), (35, 15, 75, 23)],      # locked footprint, echoed back
    "entry": (20, 23),                                  # south wall of the living room
    "rooms": [
        {"type": "living",   "rects": [(5, 23, 35, 36)],
         "windows": [("S", 10, 23), ("W", 5, 30)], "doors": [(20, 23), (20, 36)]},
        {"type": "kitchen",  "rects": [(35, 23, 75, 32)],
         "windows": [("E", 75, 27)], "doors": [(55, 32), (55, 23)]},
        {"type": "garage",   "rects": [(35, 15, 75, 23)],
         "windows": [], "doors": [(55, 23)]},
        {"type": "hallway",  "rects": [(35, 32, 75, 36), (5, 36, 75, 40)],
         "windows": [], "doors": [(20, 36), (55, 32), (15, 40), (29, 40), (43, 40), (57, 40), (68, 40)]},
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

→ `verify` returns `[]` → render the layout, save the run, loop ends.

### How to read the result
- **Living** SW corner, entry on its south wall — you open into the living room (I5).
- **Garage** in the south wing, south wall on the lot edge for the driveway (I17).
- **Kitchen** east of the living, window on the east exterior wall.
- **Hallway** spine runs east–west; every bedroom and bathroom hangs off it as a dead-end
  (I15 — no walking through a private room).
- **3 bedrooms + 2 bathrooms** along the north wall; baths tucked between bedrooms (en-suite
  adjacency, I8), 28 ft apart (I9), each window on the north exterior wall (I12).

---

## 12. Where Claude Opus 4.8 fits

Claude Opus 4.8 (high effort) is **not** an actor in the runtime loop — it never gets called
during a generate→verify→fix cycle. Its role is **upstream**: it **engineered Agent 2**, i.e.
the whole `solvers/` package —

- the **exact-rational geometry** (`Fraction`-based union area, point-in-polygon, shared-wall
  and connectivity tests) so there is zero float drift in coverage / tiling checks;
- the **Z3 legality predicates** (`_valid(pred)` ⇔ `Not(pred)` is `unsat`) for inside-lot,
  setbacks, and tree keep-out;
- the **no-leak diagnostic reports** — including the violation-location pointers that point at
  the model's own errors without leaking the fix;
- the full **constraint encodings**: footprint **P1–P7** and interior **I1–I17**.

So the credit line is: **layout designed by Kimi (Agent 1), checked by Z3 (Agent 2), and Z3's
checker authored by Claude Opus 4.8.**

---

## 13. FAQ / gotchas

**Q: Is there a second LLM critiquing Kimi?**
No. Runtime = Kimi + Z3 only. The "Agent 2" is the deterministic Z3 verifier, not an LLM.

**Q: Can I swap Kimi for another model?**
Yes — set `$LAYOUT_MODEL` (e.g. `us.anthropic.claude-sonnet-4-6`, `us.deepseek.r1-v1:0`). The
loop logic is model-agnostic; only generation quality / speed changes.

**Q: Why two stages instead of generating the whole house at once?**
Locking the footprint first shrinks Stage B's search space to "tile *this fixed* polygon," which
is far more tractable than "design a legal house from scratch" and keeps the building outline
stable while the interior iterates.

**Q: Why does it sometimes never converge?**
Stochastic sampling (temperature = 1) against a hard combinatorial constraint set; the
I2/I3/I12/I15 cluster causes whack-a-mole. Use **Continue** (more iters) or **Refine** (nudge).
See `README.md` §5.

**Q: Where do the failed-constraint names come from?**
Each verifier has an `ORDER`/`DIAG` table mapping a constraint key (e.g. `I12_windows`) to a
human description; `verify()` appends the key to `failed` when the check trips and prints the
matching `DIAG` line (+ any location pointer) to the report.

**Q: Does the verifier ever cheat by reading the locked footprint into the interior?**
The orchestrator **forces** `interior["house"]` = locked footprint after every parse, so the
interior is always tiled against the *correct* outline — but room positions, sizes, doors, and
windows are entirely Kimi's to choose.
