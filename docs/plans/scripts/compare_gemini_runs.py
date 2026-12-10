"""Compare Gemini migration eval runs against the 2.5 baselines.

Usage: python3 -I docs/plans/scripts/compare_gemini_runs.py path/to/results.csv
"""

import csv
import json
import statistics
import sys
from collections import defaultdict

BRANCH = "feat/gemini-model-migration"
EXCEPTION_BASELINE = "a44a6ad"  # gemini-2.5-pro, judge gemini-2.5-flash
SUMMARY_BASELINES = ("c3e0b48", "0876604")  # gemini-2.5-flash

rows = list(csv.DictReader(open(sys.argv[1])))


def details(r):
    try:
        return json.loads(r["details"])
    except (json.JSONDecodeError, TypeError):
        return {}


def label(r):
    if r["branch_name"] == BRANCH:
        # Group by commit rather than run date, so backfilled documents join their run.
        return f"{r['inference_model']} / judge {r['evaluation_model']} ({r['commit_sha'][:7]})"
    return f"BASELINE {r['inference_model']} / judge {r['evaluation_model']}"


def is_baseline(r):
    return r["commit_sha"].startswith(EXCEPTION_BASELINE) or r["commit_sha"].startswith(
        SUMMARY_BASELINES
    )


TRUTHSET_SIZE = 10

selected = [r for r in rows if r["branch_name"] == BRANCH or is_baseline(r)]

# Drop partial runs (smoke tests, single-document judge checks): keep only
# migration runs whose metrics cover the whole truthset.
run_files = defaultdict(set)
for r in selected:
    run_files[(label(r), r["metric_name"])].add(r["file_name"])
selected = [
    r
    for r in selected
    if is_baseline(r) or len(run_files[(label(r), r["metric_name"])]) >= TRUTHSET_SIZE
]

# metric -> run label -> file -> [scores]
scores = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
correct = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
for r in selected:
    try:
        s = float(r["score"])
    except ValueError:
        continue
    scores[r["metric_name"]][label(r)][r["file_name"]].append(s)
    if r["metric_name"].startswith("deterministic"):
        c = details(r).get("correctness", {}).get("score")
        if c is not None:
            correct[r["metric_name"]][label(r)][r["file_name"]].append(c)


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


print("=== Mean score per metric per run (n = rows) ===")
for metric in sorted(scores):
    print(f"\n{metric}")
    for run, files in sorted(scores[metric].items()):
        allv = [v for vs in files.values() for v in vs]
        print(f"  {mean(allv):.2f}  n={len(allv):<3} {run}")

print("\n=== Deterministic correctness (human label match) per run ===")
for metric in sorted(correct):
    print(f"\n{metric}")
    for run, files in sorted(correct[metric].items()):
        allv = [v for vs in files.values() for v in vs]
        print(f"  {mean(allv):.2f}  n={len(allv):<3} {run}")

print("\n=== Per-document means, exception metrics ===")
for metric in sorted(m for m in scores if ":" in m):
    print(f"\n{metric}")
    runs = sorted(scores[metric])
    files = sorted({f for run in runs for f in scores[metric][run]})
    for i, run in enumerate(runs):
        print(f"  [{i}] {run}")
    for f in files:
        cells = []
        for run in runs:
            vs = scores[metric][run].get(f, [])
            cells.append(f"{mean(vs):.2f}" if vs else "  - ")
        print(f"  {'  '.join(cells)}  {f[:60]}")

# USD per 1M tokens (input, output). Cached input is billed at a discount;
# these figures ignore it, so costs are an upper bound.
PRICES = {
    "gemini-3.5-flash-lite": [(0.30, 2.50)],
    "gemini-3.8-flash": [(0.75, 3.75), (1.50, 7.50)],  # now, from 2027-01-01
    "gemini-4-hydrogen": [(1.50, 7.50)],
}

print("\n=== Inference tokens and cost per document (runs with usage) ===")
usage_runs = defaultdict(list)
for r in selected:
    if r["metric_name"] != "inference_duration":
        continue
    usage = details(r).get("usage")
    if usage:
        usage_runs[(label(r), r["inference_model"])].append(usage)
for (run, model), usages in sorted(usage_runs.items()):
    tin = mean([u["input"] or 0 for u in usages])
    tout = mean([u["output"] or 0 for u in usages])
    costs = ", ".join(
        f"${(tin * pi + tout * po) / 1e6:.4f}" for pi, po in PRICES.get(model, [])
    )
    print(
        f"  in {tin:6.0f}  out {tout:5.0f}  cost/doc {costs:<20} n={len(usages):<3} {run}"
    )
