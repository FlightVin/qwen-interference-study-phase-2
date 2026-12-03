"""Modal app for the negative-interference screen (owner 2026-11-30): build and screen the companion
sets, CPU tests, and the 32-round GRPO runs on A100-80GB.

Volume `ri-neg-data` at /data holds everything (RI_DATA=/data/ri): final/ (hard sets), neg/candidates,
neg/final (screened sets), neg/raw (screening texts), runs/<run>/ (logs, evals, probes, checkpoint).

  modal run ri/modal_neg.py::upload          hard sets from the main study -> volume
  modal run ri/modal_neg.py::prefetch        model into the HF cache volume (once, before parallel jobs)
  modal run ri/modal_neg.py::tests           CPU tests (trainer diagnostics, graders, fake run)
  modal run ri/modal_neg.py::build --sets code,cruxeval,...
  modal run ri/modal_neg.py::screen --sets code,...
  modal run ri/modal_neg.py::smoke --set code
  modal run --detach ri/modal_neg.py::launch --sets code,...
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import modal

GPU = "A100-80GB"
IFEVAL_COMMIT = "master"   # google-research/instruction_following_eval; file hashes are logged by tests()
_IFE = "https://raw.githubusercontent.com/google-research/google-research/" + IFEVAL_COMMIT + "/instruction_following_eval/"

image = (
    modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .apt_install("clang", "build-essential", "curl")
    .uv_pip_install(
        "vllm==0.31.0",
        "transformers==5.10.4",
        "math-verify[antlr4_13_2]==0.9.0",
        "reasoning-gym==0.1.25",
        "datasets==3.6.0",
        "langdetect==1.0.9",
        "immutabledict==4.2.1",
        "nltk==3.9.1",
        "absl-py==2.1.0",
    )
    .run_commands(
        "mkdir -p /opt/ifeval/instruction_following_eval && cd /opt/ifeval/instruction_following_eval && "
        "touch __init__.py && for f in instructions.py instructions_registry.py instructions_util.py; do "
        f"curl -fsSL {_IFE}$f -o $f; done && sha256sum *.py",
        "python -c \"import nltk; nltk.download('punkt', quiet=True); nltk.download('punkt_tab', quiet=True)\"",
    )
    .env({"HF_XET_HIGH_PERFORMANCE": "1", "PYTHONPATH": "/opt/ifeval:/root", "TOKENIZERS_PARALLELISM": "false",
          "VLLM_USE_FLASHINFER_SAMPLER": "0", "RI_DATA": "/data/ri"})
    .add_local_python_source("ri")
    .add_local_dir("scripts", "/root/scripts")
)

app = modal.App("ri-neg", image=image)
hf_cache = modal.Volume.from_name("ri-hf-cache", create_if_missing=True)
data = modal.Volume.from_name("ri-neg-data", create_if_missing=True)
VOLS = {"/root/.cache/huggingface": hf_cache, "/data": data}


def _committer(stop: threading.Event, every: float = 90.0):
    while not stop.wait(every):
        try:
            data.commit()
        except Exception as e:  # never kill a job over a commit
            print(f"!! volume commit failed: {e!r}", flush=True)


def _run(cmd: list[str], env: dict | None = None) -> int:
    print("$ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, env={**os.environ, **(env or {})}).returncode


# ---- one-time setup ----------------------------------------------------------------------------
@app.function(volumes=VOLS, cpu=4, memory=16384, timeout=3600)
def prefetch_model():
    from huggingface_hub import snapshot_download

    from ri import config

    p = snapshot_download(config.MODEL_ID, revision=config.MODEL_REVISION)
    hf_cache.commit()
    return p


@app.local_entrypoint()
def prefetch():
    print(prefetch_model.remote())


@app.local_entrypoint()
def upload(src: str = "slurm-agentic-engineering/results/final-2026-11-16"):
    """Copy the main study's sets (hard_train with stored correct solutions, hard_heldout,
    math500_check, and the four companion sets the main-study setups load) to /data/ri/final."""
    import gzip
    import io

    with data.batch_upload(force=True) as b:
        for name in ("hard_train", "hard_heldout", "math500_check", "companion_related", "companion_conflicting",
                     "companion_guided", "companion_unrelated"):
            raw = gzip.open(f"{src}/{name}.json.gz").read()
            b.put_file(io.BytesIO(raw), f"/ri/final/{name}.json")
            print(f"uploaded {name}.json ({len(raw) // 1024} KB)")


# ---- tests --------------------------------------------------------------------------------------
@app.function(volumes=VOLS, cpu=8, memory=32768, timeout=3600)
def run_tests() -> int:
    env = {"HF_HUB_OFFLINE": "1"}
    rc = 0
    for t in ("scripts/test_grpo_cpu.py", "scripts/test_neg_cpu.py")[1 if os.environ.get("RI_ONLY_NEG") else 0:]:
        rc |= _run([sys.executable, f"/root/{t}"], env)
    return rc


@app.local_entrypoint()
def tests():
    rc = run_tests.remote()
    print("TESTS", "PASSED" if rc == 0 else f"FAILED (rc {rc})")


# ---- build and screen ---------------------------------------------------------------------------
@app.function(volumes=VOLS, cpu=4, memory=16384, timeout=3600)
def build_set(name: str, extra: int = 0) -> dict:
    """extra > 0: keep the existing candidates and add `extra` new ones (seeded) from the rest."""
    import json
    import random

    from ri import negsets

    cands = negsets.BUILDERS[name]()
    if extra:
        data.reload()
        old = json.load(open(f"/data/ri/neg/candidates/{name}.json"))["items"]
        have = {it["id"] for it in old}
        rest = sorted([it for it in cands if it["id"] not in have], key=lambda it: it["id"])
        new = random.Random(f"cand-extra/{name}/{len(old)}").sample(rest, min(extra, len(rest)))
        cands = old + sorted(new, key=lambda it: it["id"])
    elif name != "mip":
        cands = negsets._sample(cands, negsets.N_CAND.get(name), name)
    os.makedirs("/data/ri/neg/candidates", exist_ok=True)
    with open(f"/data/ri/neg/candidates/{name}.json", "w") as f:
        json.dump({"name": name, "kind": negsets.KIND[name], "items": cands}, f)
    data.commit()
    return {"set": name, "candidates": len(cands), "example": {k: str(v)[:160] for k, v in cands[0].items()}}


@app.local_entrypoint()
def build(sets: str, extra: int = 0):
    for r in build_set.map(sets.split(","), kwargs={"extra": extra}):
        print(r)


@app.function(volumes=VOLS, gpu=GPU, cpu=8, memory=65536, timeout=3 * 3600)
def screen_set(name: str) -> dict:
    import collections
    import json

    os.environ["HF_HUB_OFFLINE"] = "1"
    from ri import negsets, tasks
    from ri.engine import Engine
    from ri.runner import seed_for

    data.reload()
    c = json.load(open(f"/data/ri/neg/candidates/{name}.json"))
    cp = f"/data/ri/neg/final/{name}.counts.json"
    prev = json.load(open(cp)) if os.path.exists(cp) else {"counts": {}, "mean_tokens": {}}
    todo = [it for it in c["items"] if it["id"] not in prev["counts"]]   # screen only new candidates
    items = [{"id": it["id"], "prompt": tasks.prompt_for(c["kind"], it), "grader": it["grader"], "n": 16,
              "seed": seed_for(it["id"], "neg-screen")} for it in todo]
    t0 = time.time()
    counts, toks, trunc = dict(prev["counts"]), dict(prev["mean_tokens"]), 0
    res = {"generated_tokens": 0}
    if items:
        eng = Engine(raw_root="/data/ri/neg/raw", grade_workers=6)
        res = eng.run({"tag": f"screen-{name}", "chunk": len(prev["counts"]), "return_texts": "none", "items": items})
        counts.update({r["id"]: sum(a["correct"] for a in r["attempts"]) for r in res["items"]})
        toks.update({r["id"]: sum(a["tokens"] for a in r["attempts"]) / 16 for r in res["items"]})
        trunc = sum(a["truncated"] for r in res["items"] for a in r["attempts"])
    out = negsets.select(name, c["items"], counts)
    out["screen"] = {"seconds": round(time.time() - t0), "generated_tokens": res["generated_tokens"],
                     "mean_tokens": sum(toks.values()) / max(1, len(toks)), "truncated_attempts": trunc,
                     "histogram": dict(sorted(collections.Counter(counts.values()).items()))}
    os.makedirs("/data/ri/neg/final", exist_ok=True)
    with open(f"/data/ri/neg/final/{name}.json", "w") as f:
        json.dump(out, f)
    with open(f"/data/ri/neg/final/{name}.counts.json", "w") as f:
        json.dump({"counts": counts, "mean_tokens": toks}, f)
    data.commit()
    return {"set": name, "n_candidates": out["n_candidates"], "in_band": out["n_in_band"], "train": len(out["train"]),
            "test": len(out["test"]), "complete": out["complete"], **out["screen"]}


@app.local_entrypoint()
def screen(sets: str):
    for r in screen_set.map(sets.split(","), return_exceptions=True):
        print(r)


@app.function(volumes=VOLS, gpu=GPU, cpu=8, memory=98304, timeout=4 * 3600)
def grad_screen_fn() -> dict:
    os.environ.update({"HF_HUB_OFFLINE": "1", "VLLM_ENABLE_V1_MULTIPROCESSING": "0"})
    from ri import gradscreen

    data.reload()
    out = gradscreen.run("/data/ri/final", "/data/ri/neg/final", "/data/ri/neg/gradscreen.json")
    data.commit()
    return {"winner": out["winner"], "hard_reliability": out["hard_reliability"], "seconds": out["seconds"],
            "pools": {k: {kk: v.get(kk) for kk in ("cos_all", "cos_attn", "cos_mlp", "reliability")} for k, v in out["pools"].items()}}


@app.local_entrypoint()
def grad_screen():
    import json

    print(json.dumps(grad_screen_fn.remote(), indent=1))


# ---- training -----------------------------------------------------------------------------------
TRAIN_ARGS = ["--seed", "0", "--rounds", "32", "--eval-rounds", "32", "--eval-every", "1",
              "--probe-rounds", "8,16,24,32", "--probe-zero", "6", "--track-ema",
              "--ckpt-every", "8", "--dir-every", "5", "--save-weights", "32", "--gpu-mem", "0.35",
              "--grade-workers", "6"]


@app.function(volumes=VOLS, gpu=GPU, cpu=8, memory=98304, timeout=24 * 3600,
              retries=modal.Retries(max_retries=1, initial_delay=30.0))
def train(name: str, extra: list[str] | None = None) -> int:
    data.reload()
    stop = threading.Event()
    th = threading.Thread(target=_committer, args=(stop,), daemon=True)
    th.start()
    env = {"HF_HUB_OFFLINE": "1", "VLLM_CACHE_ROOT": "/tmp/vllm", "RI_DISK_RESERVE_GB": "0", "RI_CKPT_LOCK_DIR": "/tmp", "TRITON_CACHE_DIR": "/tmp/triton",
           "TORCHINDUCTOR_CACHE_DIR": "/tmp/inductor", "PYTHONPATH": "/opt/ifeval:/root"}
    cmd = [sys.executable, "/root/scripts/train_grpo.py", "--setup", f"neg-{name}",
           "--companions", f"/data/ri/neg/final/{name}.json"] + TRAIN_ARGS + list(extra or [])
    try:
        rc = _run(cmd, env)
    finally:
        stop.set()
        data.commit()
    print(f"TRAIN neg-{name} exit {rc}", flush=True)
    return rc


GPU_MID = "B200"


@app.function(volumes=VOLS, gpu=GPU_MID, cpu=8, memory=98304, timeout=24 * 3600,
              retries=modal.Retries(max_retries=1, initial_delay=30.0))
def train_mid(setup: str, seed: int, cap: float | None, extra: list[str] | None = None) -> int:
    """Main-study setup (owner 2026-12-01: companion-gradient cap), 128 rounds with the main study's
    defaults (evals at 32/64/96/128, d_H every 5 rounds, weights at 64 and 128, gpu-mem 0.35). Only the
    checkpoint interval differs (16 rounds: fewer large writes to the volume; a restart redoes <= 16 rounds).
    cap=None runs the setup without the cap (owner 2026-12-02: seed-2 Hard only and + Unrelated controls);
    the run is then named <setup>-s<seed>-r128 and --comp-cap is not passed (comp_cap None, as in the midterm)."""
    data.reload()
    stop = threading.Event()
    th = threading.Thread(target=_committer, args=(stop,), daemon=True)
    th.start()
    env = {"HF_HUB_OFFLINE": "1", "VLLM_CACHE_ROOT": "/tmp/vllm", "RI_DISK_RESERVE_GB": "0", "RI_CKPT_LOCK_DIR": "/tmp",
           "TRITON_CACHE_DIR": "/tmp/triton", "TORCHINDUCTOR_CACHE_DIR": "/tmp/inductor", "PYTHONPATH": "/opt/ifeval:/root"}
    run = f"{setup}-s{seed}-r128" if cap is None else f"{setup}-cap{cap:g}-s{seed}-r128"
    cmd = [sys.executable, "/root/scripts/train_grpo.py", "--setup", setup, "--seed", str(seed), "--run", run,
           "--ckpt-every", "16", "--grade-workers", "6"] + ([] if cap is None else ["--comp-cap", str(cap)])
    cmd += list(extra or [])
    try:
        rc = _run(cmd, env)
    finally:
        stop.set()
        data.commit()
    print(f"TRAIN {run} exit {rc}", flush=True)
    return rc


@app.local_entrypoint()
def smoke(set: str = "code"):
    """3 rounds, small evaluations, a probe at round 2, eval at 3, checkpoint at 2; run name *-smoke."""
    rc = train.remote(set, ["--rounds", "3", "--eval-rounds", "3", "--probe-rounds", "2", "--ckpt-every", "2",
                            "--save-weights", "", "--smoke", "--run", f"neg-{set}-s0-smoke"])
    print("SMOKE", "PASSED" if rc == 0 else f"FAILED (rc {rc})")


@app.local_entrypoint()
def launch(sets: str):
    calls = {s: train.spawn(s) for s in sets.split(",")}
    for s, c in calls.items():
        print(f"spawned neg-{s}: {c.object_id}", flush=True)
    left = dict(calls)
    while left:   # report each run as it ends, in any order
        for s, c in list(left.items()):
            try:
                rc = c.get(timeout=0)
            except TimeoutError:
                continue
            except Exception as e:
                if "TimeoutError" in type(e).__name__ or "timed out" in str(e).lower():
                    continue
                print(f"FAILED neg-{s}: {e!r}", flush=True)
                left.pop(s)
                continue
            print(f"{'DONE' if rc == 0 else 'FAILED'} neg-{s}: exit {rc}", flush=True)
            left.pop(s)
        time.sleep(30)
    print("ALL RUNS ENDED", flush=True)
