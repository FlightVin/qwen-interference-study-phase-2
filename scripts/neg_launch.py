"""Start runs of the negative-interference screen on the DEPLOYED Modal app `ri-neg` (they keep
running if this laptop disconnects), and watch them.

  python scripts/neg_launch.py spawn <ids-file> <set>[,<set>...] [-- extra train args]
  python scripts/neg_launch.py watch <ids-file>    exits at the first run that ends (prints it), or when all ended
"""

import json
import sys
import time

import modal


def spawn(ids_file, sets, extra):
    f = modal.Function.from_name("ri-neg", "train")
    try:
        ids = json.load(open(ids_file))
    except FileNotFoundError:
        ids = {}
    for s in sets:
        c = f.spawn(s, extra or None)
        ids[s] = {"call": c.object_id, "ended": None}
        print(f"spawned neg-{s}: {c.object_id}", flush=True)
    json.dump(ids, open(ids_file, "w"), indent=1)


def watch(ids_file):
    ids = json.load(open(ids_file))
    while True:
        live = {s: v for s, v in ids.items() if v["ended"] is None}
        if not live:
            print("ALL RUNS ENDED", flush=True)
            return
        for s, v in live.items():
            try:
                rc = modal.FunctionCall.from_id(v["call"]).get(timeout=0)
            except TimeoutError:
                continue
            except Exception as e:
                name = type(e).__name__
                if "Timeout" in name or "Deadline" in str(e) or "Connection" in name:
                    continue   # still running, or a transient network error: try again later
                v["ended"] = f"error {name}: {e}"
            else:
                v["ended"] = f"exit {rc}"
            json.dump(ids, open(ids_file, "w"), indent=1)
            print(f"ENDED neg-{s}: {v['ended']}", flush=True)
            return
        time.sleep(60)


if __name__ == "__main__":
    cmd, ids_file = sys.argv[1], sys.argv[2]
    if cmd == "spawn":
        extra = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        spawn(ids_file, sys.argv[3].split(","), extra)
    else:
        watch(ids_file)
