"""
Generate -> verify -> fix loop, refactored from the v8 notebook `run_loop`
into a GENERATOR that yields structured events the web server can stream (SSE).

Each yielded dict has a "type":
  - "stage_start"  {stage}
  - "iter_start"   {stage, iter}
  - "token"        {stage, iter, kind: reasoning|answer, text}
  - "iter_result"  {stage, iter, candidate, passed[], failed[], report, usage{}, seconds, sat}
  - "stage_done"   {stage, sat, candidate}
  - "error"        {stage, message}

No solution coordinates ever leave the verifier — only failed-constraint names +
its printed report (which may contain violation-LOCATION pointers, never fixes).
"""
import io
import re
import contextlib
import ast

import llm
from controller import CTRL, Stopped

MAX_ITERS = 12


# Pull the model's `var` dict (footprint/interior) out of its reply: take the last ```python```
# block and parse it using ast.literal_eval. 
def _extract(text, var):
    blocks = re.findall(r"```(?:python)?\s*(.*?)```", text, re.S)
    code = blocks[-1] if blocks else text       # last fenced block, else the whole reply
    code = code.strip()
    if not code:
        raise ValueError("Code block is empty")
    try:
        ns = ast.literal_eval(code)
    except (ValueError, SyntaxError) as e:
        raise ValueError(f"Failed to parse code block: {e}")
    if not isinstance(ns, dict):
        raise ValueError("Code block does not evaluate to a dictionary")
    if var not in ns:
        raise ValueError(f"Code block does not contain `{var}`")
    return ns[var]


# Run the verifier while capturing its printed report. Returns (failed_names, report_text).
# The verifier prints to stdout; we redirect it so the report can be streamed to the UI.
def _report(verify_fn, cand):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        failed = verify_fn(cand)
    return failed, buf.getvalue()


# Normalize the Bedrock usage object into a plain {prompt,completion,total} dict.
def _usage(u):
    if not u:
        return {"prompt": 0, "completion": 0, "total": 0}
    return {"prompt": getattr(u, "prompt_tokens", 0),
            "completion": getattr(u, "completion_tokens", 0),
            "total": getattr(u, "total_tokens", 0)}


def run_stage(stage, system_prompt, first_user, var, verify_fn, max_iters=MAX_ITERS, record=None):
    """Yield events for one stage's generate->verify->fix loop.
    If `record` dict is passed, its ["msgs"] is bound to the live conversation and
    ["candidate"] is updated at stage_done (so a later refine can continue it)."""
    yield {"type": "stage_start", "stage": stage}
    # conversation seed: system prompt (the rules) + first user turn
    msgs = [{"role": "system", "content": system_prompt},
            {"role": "user", "content": first_user}]
    if record is not None:
        record["msgs"] = msgs           # share the live msgs list so refine can continue this chat
    cand = None                          # last parsed candidate (kept across iterations)

    for it in range(1, max_iters + 1):
        # pause/stop gate BETWEEN iterations (UI control)
        if CTRL.paused:
            yield {"type": "paused", "stage": stage, "next_iter": it}
        try:
            CTRL.gate()
        except Stopped:
            yield {"type": "stopped", "stage": stage, "at_iter": it}
            yield {"type": "stage_done", "stage": stage, "sat": False, "candidate": cand}
            return
        yield {"type": "resumed", "stage": stage, "iter": it}

        yield {"type": "iter_start", "stage": stage, "iter": it}

        # collect streamed tokens during the model call, then replay them as events
        # (generators can't yield from inside the callback)
        buffered = []

        def on_token(kind, text):
            buffered.append((kind, text))

        reply, usage, sec = llm.ask(msgs, on_token=on_token)   # ONE generator call (Agent 1)
        # flush streamed tokens (kept compact: one event per chunk)
        for kind, text in buffered:
            yield {"type": "token", "stage": stage, "iter": it, "kind": kind, "text": text}

        msgs.append({"role": "assistant", "content": reply})   # add reply to the chat history

        try:
            cand = _extract(reply, var)         # parse the code block into a dict
        except Exception as e:                  # malformed output -> mark PARSE, ask to re-send
            yield {"type": "iter_result", "stage": stage, "iter": it,
                   "candidate": None, "passed": [], "failed": ["PARSE"],
                   "report": f"parse failed: {e}", "usage": _usage(usage),
                   "seconds": round(sec, 1), "sat": False}
            msgs.append({"role": "user",
                         "content": f"Output must be ONE ```python``` block defining `{var}`. Re-send it."})
            continue

        failed, report = _report(verify_fn, cand)   # Agent 2 (Z3) verdict + report text
        sat = not failed                            # satisfied = nothing failed
        yield {"type": "iter_result", "stage": stage, "iter": it,
               "candidate": cand, "passed": [], "failed": failed,
               "report": report, "usage": _usage(usage),
               "seconds": round(sec, 1), "sat": sat}

        if sat:                                     # all constraints pass -> stage done
            if record is not None:
                record["candidate"] = cand
            yield {"type": "stage_done", "stage": stage, "sat": True, "candidate": cand}
            return

        CTRL.after_iter()   # step mode: auto-pause before next iteration
        # feed the report back (NO fix coordinates — only failed names + the model's own error pointers)
        msgs.append({"role": "user",
                     "content": report + f"\nFix the failed constraints. Re-emit ONLY the `{var}` code block."})

    # ran out of iterations without passing -> hand back the best/last candidate anyway
    if record is not None:
        record["candidate"] = cand
    yield {"type": "stage_done", "stage": stage, "sat": False, "candidate": cand}


def run_full(stage_a_prompt, stage_b_prompt, verify_a, verify_b,
             a_first_user, b_first_user_tmpl, max_iters=MAX_ITERS, record=None):
    """Run Stage A, lock the footprint, then Stage B. Yields all events.
    b_first_user_tmpl is a format string taking {house}. `record` (if given) captures
    the Stage-B conversation + final candidate for later human-in-the-loop refine."""
    # ---- Stage A: footprint ----
    footprint = None
    for ev in run_stage("A", stage_a_prompt, a_first_user, "footprint", verify_a, max_iters):
        if ev["type"] == "stage_done":
            footprint = ev.get("candidate")     # remember the final footprint
        yield ev

    if not footprint or not footprint.get("house"):     # Stage A failed entirely -> can't continue
        yield {"type": "error", "stage": "A", "message": "Stage A produced no usable footprint; cannot start Stage B."}
        return

    # ---- lock the footprint, hand it to Stage B ----
    house = footprint["house"]
    yield {"type": "locked", "stage": "A", "house": house}
    if record is not None:
        record["house"] = house

    # ---- Stage B: interior on the locked footprint ----
    b_first_user = b_first_user_tmpl.format(house=house)   # inject the locked house into the prompt
    for ev in run_stage("B", stage_b_prompt, b_first_user, "interior", verify_b, max_iters, record=record):
        # force the locked footprint into any Stage-B candidate so the render matches (model can't move it)
        if ev["type"] in ("iter_result", "stage_done") and isinstance(ev.get("candidate"), dict):
            ev["candidate"]["house"] = house
        yield ev


def _fix_loop(msgs, house, verify_b, stage, max_iters, fix_note):
    """Shared verify->fix loop over an existing Stage-B conversation. Yields events."""
    cand = None
    for it in range(1, max_iters + 1):
        if CTRL.paused:                             # honor pause/stop between iterations
            yield {"type": "paused", "stage": stage, "next_iter": it}
        try:
            CTRL.gate()
        except Stopped:
            yield {"type": "stopped", "stage": stage, "at_iter": it}
            break
        yield {"type": "iter_start", "stage": stage, "iter": it}

        buffered = []
        reply, usage, sec = llm.ask(msgs, on_token=lambda k, t: buffered.append((k, t)))  # Agent 1
        for k, t in buffered:
            yield {"type": "token", "stage": stage, "iter": it, "kind": k, "text": t}
        msgs.append({"role": "assistant", "content": reply})

        try:
            cand = _extract(reply, "interior")
            cand["house"] = house                   # re-pin the locked footprint
        except Exception as e:
            yield {"type": "iter_result", "stage": stage, "iter": it, "candidate": None,
                   "passed": [], "failed": ["PARSE"], "report": f"parse failed: {e}",
                   "usage": _usage(usage), "seconds": round(sec, 1), "sat": False}
            msgs.append({"role": "user", "content": "Output must be ONE ```python``` block defining `interior`. Re-send it."})
            continue

        failed, report = _report(verify_b, cand)    # re-verify all 17 interior rules
        sat = not failed
        cand["house"] = house
        yield {"type": "iter_result", "stage": stage, "iter": it, "candidate": cand,
               "passed": [], "failed": failed, "report": report,
               "usage": _usage(usage), "seconds": round(sec, 1), "sat": sat}
        if sat:
            yield {"type": "stage_done", "stage": stage, "sat": True, "candidate": cand}
            return
        msgs.append({"role": "user", "content": report + "\n" + fix_note})   # report + fix instruction

    yield {"type": "stage_done", "stage": stage, "sat": False, "candidate": cand}


def run_refine(msgs, house, verify_b, instruction, max_iters=6):
    """Human-in-the-loop: apply a free-text user change to the EXISTING interior,
    keeping all 17 constraints satisfied. Reuses the saved Stage-B conversation `msgs`."""
    yield {"type": "stage_start", "stage": "R"}
    msgs.append({"role": "user", "content":
                 f"USER CHANGE REQUEST: {instruction}\n"
                 "Apply this to the current interior. You MAY move/resize rooms, doors, windows to honour it, "
                 "but the result MUST still satisfy ALL 17 interior constraints (I1-I17) and keep the SAME locked "
                 f"`house` = {house}. Re-emit ONLY the `interior` Python code block."})
    yield from _fix_loop(msgs, house, verify_b, "R", max_iters,
                         "Fix the failed constraints while keeping the user's change. Re-emit ONLY the `interior` code block.")


def run_continue(msgs, house, verify_b, max_iters=6):
    """Keep solving an unfinished interior — more iterations on the SAME conversation,
    no new user change. Use when a run hit max_iters with constraints still failing."""
    yield {"type": "stage_start", "stage": "C"}
    if msgs and msgs[-1]["role"] == "assistant":
        msgs.append({"role": "user",
                     "content": "Keep fixing the remaining failed constraints. Re-emit ONLY the `interior` code block."})
    yield from _fix_loop(msgs, house, verify_b, "C", max_iters,
                         "Fix the failed constraints. Re-emit ONLY the `interior` code block.")