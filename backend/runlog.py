"""
Per-run output saver — mirrors the v8 CSV usage tables, plus final JSON + report.

Each run gets   outputs/run_<YYYYmmdd_HHMMSS>/   containing:
   part_a_usage.csv   part_b_usage.csv      (iter, prompt, completion, total, seconds, result + TOTAL)
   footprint.json     interior.json         (final locked candidate per stage)
   report_A.txt       report_B.txt          (last verifier report per stage)
   meta.json                                (city, model, request)
"""
import os
import csv
import json
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "..", "outputs")


# Create a fresh outputs/run_<timestamp>/ dir, write meta.json, return its path.
def new_run(meta: dict) -> str:
    os.makedirs(OUT_ROOT, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    d = os.path.join(OUT_ROOT, f"run_{ts}")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return d


# Write one stage's per-iteration usage table as CSV, with a TOTAL row summing the columns.
def write_usage(run_dir: str, stage: str, stats: list):
    """stats = list of {iter,prompt,completion,total,sec,result}."""
    name = {"A": "part_a_usage.csv", "B": "part_b_usage.csv"}.get(stage, f"{stage}_usage.csv")
    path = os.path.join(run_dir, name)
    tp = tc = tt = ts = 0                         # running totals
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iter", "prompt_tokens", "completion_tokens", "total_tokens", "seconds", "result"])
        for s in stats:
            w.writerow([s["iter"], s["prompt"], s["completion"], s["total"], f"{s['sec']:.2f}", s["result"]])
            tp += s["prompt"]; tc += s["completion"]; tt += s["total"]; ts += s["sec"]
        w.writerow(["TOTAL", tp, tc, tt, f"{ts:.2f}", ""])
    return path


# Dump an object as pretty JSON (skips if None).
def save_json(run_dir: str, name: str, obj):
    if obj is None:
        return
    with open(os.path.join(run_dir, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


# Write a plain-text file (skips if empty) — used for the verifier reports.
def save_text(run_dir: str, name: str, text: str):
    if not text:
        return
    with open(os.path.join(run_dir, name), "w", encoding="utf-8") as f:
        f.write(text)
