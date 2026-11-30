"""Companion sets of the negative-interference screen (owner 2026-11-30): candidate builders and the
screening rule. Builders run in a Modal CPU container (downloads stay on the Modal volume).

Each candidate: {id, source, question | code+input, grader}. ri.tasks.prompt_for(kind, item) makes
the prompt. Screening samples 16 attempts per candidate from the base model; a candidate is kept if
its correct count is in the set's band. 64 kept items train, 32 are held out (seeded split).
"""

from __future__ import annotations

import json
import random

KIND = {"code": "code_tests", "cruxeval": "code_output", "easymath": "math", "logic": "word_task",
        "ifeval": "ifeval", "table": "table", "mip": "mip", "measured": "word_task"}
BAND = {s: (5, 11) for s in KIND}          # 30-70% of 16, as the main study
BAND["easymath"] = (13, 15)                # very easy: 81-94% (16/16 gives no signal)
BAND["ifeval"] = (4, 12)                   # only 541 prompts exist: 25-75% (owner screen, 2026-11-30)
N_TRAIN, N_TEST = 64, 32
N_CAND = {"code": None, "cruxeval": 360, "easymath": 480, "logic": 400, "ifeval": None, "table": 400, "mip": None}


def _sample(items, n, tag):
    items = sorted(items, key=lambda it: it["id"])
    if n is None or len(items) <= n:
        return items
    return sorted(random.Random(f"cand/{tag}").sample(items, n), key=lambda it: it["id"])


def build_code():
    from datasets import load_dataset

    out = []
    for split in ("train", "test", "validation", "prompt"):
        for r in load_dataset("google-research-datasets/mbpp", "sanitized", split=split):
            out.append({"id": f"mbpp-{r['task_id']}", "source": f"mbpp-sanitized/{split}", "question": r["prompt"],
                        "tests": list(r["test_list"]),
                        "grader": {"type": "code_tests", "tests": list(r["test_list"]), "imports": list(r["test_imports"])}})
    return out


def build_cruxeval():
    from datasets import load_dataset

    return [{"id": f"crux-{r['id']}", "source": "cruxeval/test", "code": r["code"], "input": r["input"],
             "grader": {"type": "code_output", "gold": r["output"]}}
            for r in load_dataset("cruxeval-org/cruxeval", split="test")]


def build_easymath():
    from datasets import load_dataset

    from ri.grading import gold_parses, last_boxed

    out = []
    for sub in ("algebra", "counting_and_probability", "geometry", "intermediate_algebra", "number_theory",
                "prealgebra", "precalculus"):
        for i, r in enumerate(load_dataset("EleutherAI/hendrycks_math", sub, split="train")):
            if r["level"] not in ("Level 1", "Level 2"):
                continue
            gold = last_boxed(r["solution"])
            if not gold or not gold_parses(gold):
                continue
            out.append({"id": f"math-{sub}-{i:04d}", "source": f"hendrycks_math/{sub}/train/{r['level']}",
                        "question": r["problem"], "grader": {"type": "math", "gold": gold}})
    return out


def _rg(task, count, seed, params=None):
    import reasoning_gym as rg

    ds = rg.create_dataset(task, size=count, seed=seed, **(params or {}))
    out = []
    for i in range(count):
        e = json.loads(json.dumps(ds[i], default=str))
        out.append({"id": f"rg-{task}-s{seed}-{i:03d}", "source": f"reasoning_gym/{task}", "question": e["question"],
                    "grader": {"type": "word_task", "task": task, "entry": e}})
    return out


def build_logic():
    return _rg("knights_knaves", 240, 7101) + _rg("zebra_puzzles", 240, 7102)


def build_ifeval():
    import ast

    from datasets import load_dataset

    out = []
    for r in load_dataset("google/IFEval", split="train"):
        ids = r["instruction_id_list"]
        kws = r["kwargs"]
        if isinstance(ids, str):
            ids, kws = ast.literal_eval(ids), ast.literal_eval(kws)
        out.append({"id": f"ifeval-{r['key']}", "source": "google/IFEval", "question": r["prompt"],
                    "grader": {"type": "ifeval", "entry": {"instruction_id_list": list(ids), "kwargs": list(kws),
                                                           "question": r["prompt"]}}})
    return out


def build_table():
    """Guru's HiTab subset. The user turn is kept without Guru's own answer-format lines (our prompt
    asks for \\boxed{} like every other set)."""
    import re

    import pandas as pd
    from huggingface_hub import hf_hub_download

    path = hf_hub_download("LLM360/guru-RL-92k", "train/table__hitab_4.3k.parquet", repo_type="dataset")
    df = pd.read_parquet(path)
    print("table columns:", list(df.columns), flush=True)
    out = []
    for i, r in df.iterrows():
        msgs = r["prompt"]
        user = [m for m in msgs if m["role"] == "user"][-1]["content"]
        gt = r["reward_model"]["ground_truth"]
        gt = gt if isinstance(gt, str) else json.dumps(gt.tolist() if hasattr(gt, "tolist") else gt)
        user = re.sub(r"(?is)\n[^\n]*(\\boxed|final answer|answer format|<answer>)[^\n]*", "\n", user).strip()
        if len(user) > 12000 or not gt or gt.startswith("["):
            continue   # very long tables; list answers (exact list match is ambiguous)
        out.append({"id": f"hitab-{i:05d}", "source": "guru/table__hitab", "question": user,
                    "grader": {"type": "table", "gold": gt.strip()}})
    return out


def build_mip():
    """MiP-GSM8K and MiP-MATH (Fan et al. 2025): each problem in its original form (answer) and with a
    needed premise removed (gold = MIP_GOLD). Pair id = the problem."""
    import urllib.request

    from ri.tasks import MIP_GOLD

    base = "https://raw.githubusercontent.com/tianyi-lab/MiP-Overthinking/main/data/"
    out = []
    gsm = json.loads(urllib.request.urlopen(base + "gsm8k.json", timeout=60).read())
    for i, r in enumerate(gsm):
        gold = r["answer"].split("####")[-1].strip().replace(",", "")
        out.append({"id": f"mip-gsm-{i:03d}-a", "pair": f"mip-gsm-{i:03d}", "source": "MiP-GSM8K/original",
                    "question": r["question"], "grader": {"type": "mip", "gold": gold}})
        out.append({"id": f"mip-gsm-{i:03d}-u", "pair": f"mip-gsm-{i:03d}", "source": "MiP-GSM8K/missing-premise",
                    "question": r["insufficient_question"], "grader": {"type": "mip", "gold": MIP_GOLD}})
    math = json.loads(urllib.request.urlopen(base + "math.json", timeout=60).read())
    for i, r in enumerate(math):
        q = r.get("insufficient_question")
        if not q or not r.get("question"):
            continue
        out.append({"id": f"mip-math-{i:03d}-a", "pair": f"mip-math-{i:03d}", "source": "MiP-MATH/original",
                    "question": r["question"], "grader": {"type": "mip", "gold": r["answer"]}})
        out.append({"id": f"mip-math-{i:03d}-u", "pair": f"mip-math-{i:03d}", "source": "MiP-MATH/missing-premise",
                    "question": q, "grader": {"type": "mip", "gold": MIP_GOLD}})
    return out


def build_measured():
    """400 items of the task the gradient screen found most negative (neg/gradscreen.json)."""
    w = json.load(open("/data/ri/neg/gradscreen.json"))["winner"]
    if not w:
        raise RuntimeError("gradient screen found no reliable task")
    return _rg(w, 400, 7300)


BUILDERS = {"code": build_code, "cruxeval": build_cruxeval, "easymath": build_easymath, "logic": build_logic,
            "ifeval": build_ifeval, "table": build_table, "mip": build_mip, "measured": build_measured}


def select(name: str, cands: list[dict], counts: dict) -> dict:
    """counts: {id: correct of 16}. Keeps band items; seeded 64/32 split. MiP keeps whole pairs whose
    two versions are both in the band, so train and test hold each problem in both forms."""
    lo, hi = BAND[name]
    rng = random.Random(f"split/{name}")
    if name == "mip":
        pairs = {}
        for it in cands:
            pairs.setdefault(it["pair"], []).append(it)
        ok = [v for k, v in sorted(pairs.items()) if len(v) == 2 and all(lo - 3 <= counts.get(x["id"], -1) <= hi + 3 for x in v)]
        rng.shuffle(ok)
        tr = [x for v in ok[:N_TRAIN // 2] for x in v]
        te = [x for v in ok[N_TRAIN // 2:N_TRAIN // 2 + N_TEST // 2] for x in v]
    else:
        ok = sorted([it for it in cands if lo <= counts.get(it["id"], -1) <= hi], key=lambda it: it["id"])
        rng.shuffle(ok)
        tr, te = ok[:N_TRAIN], ok[N_TRAIN:N_TRAIN + N_TEST]
    for it in tr + te:
        it["base_correct_of_16"] = counts.get(it["id"])
    return {"name": name, "kind": KIND[name], "band": [lo, hi] if name != "mip" else [lo - 3, hi + 3],
            "n_candidates": len(cands), "n_in_band": len(ok), "train": tr, "test": te,
            "complete": len(tr) == N_TRAIN and len(te) == N_TEST}
