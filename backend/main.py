"""
FastAPI server for the House Layout app.

  GET  /                -> the single-page UI (frontend/index.html)
  GET  /api/cities      -> city dropdown data
  POST /api/generate    -> Server-Sent Events stream of the generate->verify->fix loop

Run:
  set AWS_BEARER_TOKEN_BEDROCK=...   (your Bedrock key; never commit it)
  uvicorn main:app --reload --port 8000
Open http://localhost:8000
"""
import os
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import cities
import pipeline
import lot as lotmod
import runlog
from controller import CTRL
import solvers.z3_interior as z3_interior
import solvers.z3_plot_generic as zpg

HERE = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.join(HERE, "..", "frontend")

app = FastAPI(title="House Layout — Neuro-Symbolic")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# Body of POST /api/generate. Pydantic validates + fills defaults for any missing field.
class GenRequest(BaseModel):
    city: str = "seattle"
    shape: str = "auto"            # auto | rectangle | L | T  (Agent-1 hint, NOT verifier-enforced)
    width: int | None = None       # soft footprint width hint (ft) — only used if both width+depth set
    depth: int | None = None       # soft footprint depth hint (ft)
    bedrooms: int = 3
    bathrooms: int = 2
    garage: bool = True
    max_iters: int = 12            # iteration cap per stage
    # --- custom user-drawn lot (overrides the city's fixed lot when present) ---
    lot_verts: list[list[float]] | None = None    # rectilinear polygon, feet
    setbacks: dict | None = None                  # {front,rear,side}
    coverage: float = 50.0                        # coverage cap %
    street: str = "S"                             # which lot edge faces the street


# Build the Stage-A system prompt for a CUSTOM lot (Seattle uses a fixed prompt file instead).
# Bakes the drawn lot's polygon, setbacks, buildable rect, and coverage cap into the text.
def generic_stage_a_prompt(lot: dict) -> str:
    b = lot["buildable_rect"]; sb = lot["setbacks"]
    return (
        "You are Agent 1, Stage A. Design the largest LEGAL house FOOTPRINT on the user's lot.\n"
        "Output EXACTLY one Python code block defining `footprint = {\"house\": [(x1,y1,x2,y2), ...]}` "
        "(axis-aligned rects, feet, origin bottom-left, North=+Y). No prose.\n\n"
        f"LOT polygon (feet): {lot['plot_verts']}\n"
        f"Lot area: {lot['lot_area']:.0f} sq ft. Street side: {lot['street']}.\n"
        f"Setbacks: front {sb['front']}, rear {sb['rear']}, side {sb['side']} ft.\n"
        f"=> Every house rect MUST lie inside the BUILDABLE rectangle x[{b[0]},{b[2]}] y[{b[1]},{b[3]}] "
        f"AND inside the lot polygon.\n"
        f"Coverage cap: footprint area <= {lot['cap_sqft']:.0f} sq ft (= {lot['coverage_pct']:.0f}% of lot).\n"
        "Rules: pieces must form ONE connected outline (share a positive-length wall); "
        "maximize area toward the cap; overlaps count once.\n"
        "Agent 2 (Z3 + exact) returns only the failed-constraint NAMES + a report. Re-derive fixes yourself."
    )


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND, "index.html"))   # serve the single-page UI


@app.get("/api/cities")
def api_cities():
    return {"cities": cities.list_cities()}                      # dropdown data (id, label, setbacks, ...)


@app.get("/api/lot/{city}")
def api_lot(city: str):
    lt = lotmod.get_lot(city)                                    # city's default drawable lot
    if lt is None:
        return JSONResponse({"error": f"no drawable lot for '{city}' yet"}, status_code=404)
    return lt


# Body of POST /api/buildable (live preview of legal area while drawing a custom plot).
class BuildableReq(BaseModel):
    verts: list[list[float]]
    city: str = "seattle"
    street: str = "S"


@app.post("/api/buildable")
def api_buildable(req: BuildableReq):
    """Take plot coordinates -> return the LEGAL buildable area (setback inset clipped
    to the plot) using the selected city's setbacks. No model call."""
    if not req.verts or len(req.verts) < 4:
        return JSONResponse({"error": "need >=4 vertices"}, status_code=400)
    try:
        c = cities.get_city(req.city)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    lt = lotmod.build_lot(req.verts, c["setbacks"], c["coverage"], req.street)
    return {
        "lot": lt,
        "buildable_rects": lt["buildable_rects"],
        "buildable_area": lt["buildable_area"],
        "lot_area": lt["lot_area"],
        "cap_sqft": lt["cap_sqft"],
        "setbacks": c["setbacks"],
        "coverage": c["coverage"],
    }


class Control(BaseModel):
    action: str          # pause | resume | stop | step_on | step_off


# Forward a UI button press to the global run controller (affects the loop between iterations).
@app.post("/api/control")
def api_control(c: Control):
    a = c.action
    if a == "pause":      CTRL.pause()
    elif a == "resume":   CTRL.resume()
    elif a == "stop":     CTRL.stop()
    elif a == "step_on":  CTRL.set_step(True);  CTRL.pause()
    elif a == "step_off": CTRL.set_step(False); CTRL.resume()
    else:
        return JSONResponse({"error": f"unknown action '{a}'"}, status_code=400)
    return {"ok": True, "paused": CTRL.paused, "step": CTRL.step}


def _read(path):                                 # read a prompt file as UTF-8 text
    with open(path, encoding="utf-8") as f:
        return f.read()


# Turn the form inputs into one English "user preferences" sentence appended to Agent-1's first msg.
# shape/width/depth are SOFT HINTS only (Z3 never checks them).
def _prefs(req: GenRequest) -> str:
    bits = [f"Target program: {req.bedrooms} bedrooms, {req.bathrooms} bathrooms,"
            f" {'a garage' if req.garage else 'no garage'}."]
    if req.shape and req.shape != "auto":
        bits.append(f"Preferred footprint shape: {req.shape}.")
    if req.width and req.depth:                   # only when BOTH set
        bits.append(f"Approx lot envelope hint: {req.width} x {req.depth} ft.")
    return " ".join(bits)


def _sse(ev: dict) -> str:                        # format one dict as a Server-Sent-Events frame
    return f"data: {json.dumps(ev)}\n\n"


# Main entry point: kick off the two-stage loop and stream it back to the browser over SSE.
@app.post("/api/generate")
def api_generate(req: GenRequest):
    try:
        city = cities.get_city(req.city)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=400)

    # custom user-drawn lot overrides the city's fixed lot -> build a verifier + prompt for it
    custom_lot = None
    if req.lot_verts and len(req.lot_verts) >= 4:
        sb = req.setbacks or {"front": 15, "rear": 15, "side": 5}
        custom_lot = lotmod.build_lot(req.lot_verts, sb, req.coverage, req.street)
        verify_a = zpg.make_verifier(custom_lot)          # generic Stage-A verifier bound to this lot
        stage_a_prompt = generic_stage_a_prompt(custom_lot)
    else:
        verify_a = city["verify"]                         # fixed Stage-A verifier (Seattle only)
        if verify_a is None:                              # other cities: constraints not yet encoded
            return JSONResponse(
                {"error": f"{city['label']}: no fixed Stage-A Z3 (constraints are markdown-only). "
                          f"Draw a custom lot, or pick Seattle."},
                status_code=422)
        stage_a_prompt = _read(city["prompt"])

    draw_lot = custom_lot if custom_lot else lotmod.get_lot(req.city)   # lot to draw in the UI
    stage_b_prompt = _read(os.path.join(HERE, "prompts", "prompt_interior.md"))   # shared I1-I17 prompt
    prefs = _prefs(req)

    # first user turn for each stage (Stage B template gets the locked footprint filled in later)
    a_first = ("Begin Stage A. Emit ONLY the `footprint` Python code block, no prose.\n"
               f"User preferences: {prefs}")
    b_first_tmpl = ("Stage A is locked. house = {house}\n"
                    f"User preferences: {prefs}\n"
                    "Begin Stage B. Copy this exact `house` into your output and emit ONLY the `interior` code block.")

    CTRL.reset(step=False)   # fresh run: not paused, not stepping
    model = os.environ.get("LAYOUT_MODEL", "us.anthropic.claude-sonnet-4-6")   # swappable generator
    run_dir = runlog.new_run({"city": req.city, "model": model, "request": req.model_dump()})  # outputs/run_*
    record = {}   # pipeline fills this with the Stage-B conversation + final interior (for refine/continue)

    # generator that drives the pipeline and yields SSE frames; consumed by StreamingResponse below
    def stream():
        yield _sse({"type": "meta", "city": ("Custom lot" if custom_lot else city["label"]), "model": model,
                    "lot": draw_lot,
                    "run_dir": os.path.relpath(run_dir, os.path.join(HERE, ".."))})
        stats = {"A": [], "B": []}          # per-stage usage rows (tokens/seconds/result) for the CSV
        last_report = {"A": "", "B": ""}    # last verifier report text per stage
        try:
            # run_full = Stage A -> lock footprint -> Stage B; yields every loop event
            for ev in pipeline.run_full(
                stage_a_prompt, stage_b_prompt,
                verify_a, z3_interior.verify,
                a_first, b_first_tmpl, max_iters=req.max_iters, record=record):

                t = ev.get("type")
                if t == "iter_result":                  # one iteration finished -> log its usage row
                    st = ev["stage"]; u = ev.get("usage", {})
                    stats[st].append({"iter": ev["iter"],
                                      "prompt": u.get("prompt", 0), "completion": u.get("completion", 0),
                                      "total": u.get("total", 0), "sec": ev.get("seconds", 0),
                                      "result": "PASS" if ev.get("sat") else f"FAIL({len(ev.get('failed', []))})"})
                    if ev.get("report"):
                        last_report[st] = ev["report"]
                elif t == "stage_done":                 # a stage ended -> persist its outputs to run_dir
                    st = ev["stage"]
                    runlog.write_usage(run_dir, st, stats[st])
                    runlog.save_json(run_dir, "footprint.json" if st == "A" else "interior.json", ev.get("candidate"))
                    runlog.save_text(run_dir, f"report_{st}.txt", last_report[st])
                    ev = {**ev, "saved": True}
                    if st == "B" and record.get("msgs") and record.get("house"):
                        # stash the session so refine/continue can resume the same chat later;
                        # arm human-in-the-loop: refine (chat) always; continue when not yet solved
                        SESSION.update({"msgs": record.get("msgs"), "house": record.get("house"),
                                        "run_dir": run_dir, "refine_n": 0})
                        ev = {**ev, "can_refine": True, "can_continue": not ev.get("sat")}

                yield _sse(ev)                           # forward the (possibly augmented) event
        except Exception as e:
            yield _sse({"type": "error", "stage": "?", "message": f"{type(e).__name__}: {e}"})
        yield _sse({"type": "done", "run_dir": os.path.relpath(run_dir, os.path.join(HERE, ".."))})

    # SSE response: no caching, no proxy buffering, so frames reach the browser immediately
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---- human-in-the-loop refine ----
# Single-run app: one global session holding the last Stage-B chat + locked house, so the
# user can refine/continue without re-running Stage A. (Not multi-user safe; fine for a local thesis app.)
SESSION = {}


class RefineReq(BaseModel):
    instruction: str
    max_iters: int = 6


class ContinueReq(BaseModel):
    max_iters: int = 6


def _refine_stream(gen, run_dir, tag, extra_meta):
    """Common SSE wrapper for refine/continue: tracks usage, saves, yields events."""
    yield _sse({"type": "meta", **extra_meta})
    last_report, stats = "", []
    try:
        for ev in gen:
            t = ev.get("type")
            if t == "iter_result":
                u = ev.get("usage", {})
                stats.append({"iter": ev["iter"], "prompt": u.get("prompt", 0),
                              "completion": u.get("completion", 0), "total": u.get("total", 0),
                              "sec": ev.get("seconds", 0),
                              "result": "PASS" if ev.get("sat") else f"FAIL({len(ev.get('failed', []))})"})
                if ev.get("report"):
                    last_report = ev["report"]
            elif t == "stage_done":
                runlog.write_usage(run_dir, tag, stats)
                runlog.save_json(run_dir, f"interior_{tag}.json", ev.get("candidate"))
                runlog.save_text(run_dir, f"report_{tag}.txt", last_report)
                # refine always available; continue only while not solved
                ev = {**ev, "saved": True, "can_refine": True, "can_continue": not ev.get("sat")}
            yield _sse(ev)
    except Exception as e:
        yield _sse({"type": "error", "stage": tag, "message": f"{type(e).__name__}: {e}"})
    yield _sse({"type": "done"})


# Apply a free-text user edit to the saved interior, re-verifying all 17 rules.
@app.post("/api/refine")
def api_refine(req: RefineReq):
    if not SESSION.get("msgs") or not SESSION.get("house"):
        return JSONResponse({"error": "no interior in session — run a layout first"}, status_code=409)
    if not req.instruction.strip():
        return JSONResponse({"error": "empty instruction"}, status_code=400)
    CTRL.reset(step=False)
    SESSION["refine_n"] = SESSION.get("refine_n", 0) + 1
    n = SESSION["refine_n"]
    gen = pipeline.run_refine(SESSION["msgs"], SESSION["house"], z3_interior.verify,
                              req.instruction, max_iters=req.max_iters)
    return StreamingResponse(
        _refine_stream(gen, SESSION["run_dir"], f"refine{n}", {"refine": n, "instruction": req.instruction}),
        media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# Give an unfinished interior more iterations on the same chat (no new user change).
@app.post("/api/continue")
def api_continue(req: ContinueReq):
    if not SESSION.get("msgs") or not SESSION.get("house"):
        return JSONResponse({"error": "no interior in session — run a layout first"}, status_code=409)
    CTRL.reset(step=False)
    SESSION["cont_n"] = SESSION.get("cont_n", 0) + 1
    n = SESSION["cont_n"]
    gen = pipeline.run_continue(SESSION["msgs"], SESSION["house"], z3_interior.verify, max_iters=req.max_iters)
    return StreamingResponse(
        _refine_stream(gen, SESSION["run_dir"], f"continue{n}", {"continue": n}),
        media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
