"""Fetch the small logs of the negative-interference runs from the Modal volume `ri-neg-data`
(rounds.jsonl, probes.jsonl, run.json, eval_rXXX.json; never samples or weights).

Usage: venv/bin/python neg_fetch.py <out dir> [run ...]
"""

import os
import sys

import modal

RUNS = [f"neg-{s}-s0" for s in ("code", "cruxeval", "easymath", "logic", "ifeval", "table", "mip", "measured")]


def main():
    out = sys.argv[1]
    runs = sys.argv[2:] or RUNS
    vol = modal.Volume.from_name("ri-neg-data")
    for run in runs:
        d = os.path.join(out, run)
        os.makedirs(d, exist_ok=True)
        try:
            entries = vol.listdir(f"/ri/runs/{run}")
        except Exception as e:
            print(f"{run}: {e!r}")
            continue
        n = 0
        for e in entries:
            name = os.path.basename(e.path)
            if name in ("rounds.jsonl", "probes.jsonl", "run.json") or (name.startswith("eval_r") and name.endswith(".json")):
                with open(os.path.join(d, name), "wb") as f:
                    for chunk in vol.read_file(e.path):
                        f.write(chunk)
                n += 1
        print(f"{run}: {n} files")


if __name__ == "__main__":
    main()
