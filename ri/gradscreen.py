"""Gradient screen for companion set #8 (owner 2026-11-30): which task's GRPO gradient points most
against the hard problems' GRPO gradient at the base model?

For each candidate pool (12 Reasoning Gym tasks, plus 16 training items of each screened set for
comparison) and for the 32 training hard problems, two independent sets of 16 attempts per item are
sampled. Pooled direction G = summed GRPO gradient over all groups of one set (as in a batch).
Reported per pool: cos(G_c, G_h) averaged over the 4 independent (c set, h set) pairs, the companion
reliability cos(G_c1, G_c2), and the same cosines restricted to attention and MLP weights.
Candidate tasks are first screened (16 attempts on 64 items) and only in-band items (5-11 of 16) used.
"""

from __future__ import annotations

import json
import math
import random
import time

RG_TASKS = ["base_conversion", "basic_arithmetic", "bitwise_arithmetic", "calendar_arithmetic", "count_bits",
            "countdown", "cryptarithm", "fraction_simplification", "letter_counting", "number_sequence",
            "polynomial_multiplication", "rectangle_count"]
N_SCREEN, N_KEEP = 64, 16


def run(final_dir: str, neg_final_dir: str, out_path: str) -> dict:
    import torch

    from ri import negsets, tasks
    from ri.grpo import Trainer, module_of
    from ri.prompts import math_prompt
    from ri.runner import seed_for
    from ri.sampler import VLLMSampler

    t0 = time.time()
    sampler = VLLMSampler(gpu_memory_utilization=0.35, grade_workers=6)
    # 1. screen candidate task items
    cands = {}
    for i, task in enumerate(RG_TASKS):
        try:
            cands[task] = negsets._rg(task, N_SCREEN, 7200 + i)
        except Exception as e:
            print(f"!! {task}: {e!r}", flush=True)
    items = [{"key": it["id"], "prompt": tasks.prompt_for("word_task", it), "grader": it["grader"], "n": 16,
              "seed": seed_for(it["id"], "gs-screen")} for v in cands.values() for it in v]
    res = sampler.sample(items)
    pools, screen = {}, {}
    for task, v in cands.items():
        cnt = {it["id"]: sum(a["correct"] for a in res[it["id"]]) for it in v}
        ok = [it for it in v if 5 <= cnt[it["id"]] <= 11]
        random.Random(f"gs/{task}").shuffle(ok)
        screen[task] = {"in_band": len(ok), "mean_success": sum(cnt.values()) / (16 * len(v))}
        if len(ok) >= 8:
            pools[f"rg:{task}"] = [(tasks.prompt_for("word_task", it), it["grader"], it["id"]) for it in ok[:N_KEEP]]
    # the screened sets, for comparison with their training runs
    import os

    for name in negsets.KIND:
        p = os.path.join(neg_final_dir, f"{name}.json")
        if name != "measured" and os.path.exists(p):
            d = json.load(open(p))
            pools[f"set:{name}"] = [(tasks.prompt_for(d["kind"], it), it["grader"], it["id"]) for it in d["train"][:N_KEEP]]
    hard = json.load(open(os.path.join(final_dir, "hard_train.json")))["items"]
    pools_h = [(math_prompt(it["problem"]), {"type": "math", "gold": it["answer"]}, it["id"]) for it in hard]

    # 2. two independent attempt sets per item
    def sample_sets(pool, tag):
        its = [{"key": f"{tag}|{s}|{iid}", "prompt": pr, "grader": g, "n": 16, "seed": seed_for(iid, f"gs-{tag}-{s}")}
               for pr, g, iid in pool for s in (1, 2)]
        r = sampler.sample(its)
        return {s: [{"key": k, "attempts": r[k]} for k in r if k.split("|")[1] == str(s)] for s in (1, 2)}

    groups = {"hard": sample_sets(pools_h, "hard")}
    for name, pool in pools.items():
        groups[name] = sample_sets(pool, name.replace("|", "_"))
    sampler.sleep()
    print(f"== sampling done in {time.time() - t0:.0f} s", flush=True)

    # 3. pooled gradients and their cosines
    tr = Trainer()
    mods = [module_of(n) for n, _ in tr.named]

    def pooled(gs):
        tr.opt.zero_grad(set_to_none=True)
        st = tr._backward_groups(gs, None)
        if st["attempts"] == 0:
            return None
        v = [p.grad.detach().to(torch.bfloat16).clone() if p.grad is not None else None for p in tr.params]
        tr.opt.zero_grad(set_to_none=True)
        return v

    def dots(a, b):
        out = {"all": 0.0, "attn": 0.0, "mlp": 0.0}
        for m, x, y in zip(mods, a, b):
            if x is None or y is None:
                continue
            d = float(torch.dot(x.reshape(-1).float(), y.reshape(-1).float()))
            out["all"] += d
            if m in out:
                out[m] += d
        return out

    def cos(ab, aa, bb, k):
        return ab[k] / math.sqrt(aa[k] * bb[k]) if aa[k] > 0 and bb[k] > 0 else None

    H = {s: pooled(groups["hard"][s]) for s in (1, 2)}
    if H[1] is None or H[2] is None:
        raise RuntimeError("no hard group with signal in one attempt set")
    HH = {s: dots(H[s], H[s]) for s in (1, 2)}
    out = {"screen": screen, "hard_reliability": cos(dots(H[1], H[2]), HH[1], HH[2], "all"),
           "hard_signal_groups": {s: sum(0 < sum(a["correct"] for a in g["attempts"]) < 16 for g in groups["hard"][s])
                                  for s in (1, 2)}, "pools": {}}
    for name in pools:
        C = {s: pooled(groups[name][s]) for s in (1, 2)}
        if C[1] is None or C[2] is None:
            out["pools"][name] = {"error": "no signal"}
            continue
        CC = {s: dots(C[s], C[s]) for s in (1, 2)}
        rec = {"reliability": cos(dots(C[1], C[2]), CC[1], CC[2], "all")}
        for k in ("all", "attn", "mlp"):
            vals = [cos(dots(C[i], H[j]), CC[i], HH[j], k) for i in (1, 2) for j in (1, 2)]
            rec[f"cos_{k}"] = sum(vals) / 4 if None not in vals else None
            rec[f"cos_{k}_pairs"] = vals
        rec["n_items"] = len(pools[name])
        out["pools"][name] = rec
        del C
        torch.cuda.empty_cache()
        print(f"== {name}: cos {rec['cos_all']:+.4f} (attn {rec['cos_attn']:+.4f}, mlp {rec['cos_mlp']:+.4f}), "
              f"reliability {rec['reliability']:+.3f}", flush=True)
    rg = {k: v for k, v in out["pools"].items() if k.startswith("rg:") and "cos_all" in v and (v["reliability"] or 0) > 0}
    out["winner"] = min(rg, key=lambda k: rg[k]["cos_all"]).split(":", 1)[1] if rg else None
    out["seconds"] = round(time.time() - t0)
    json.dump(out, open(out_path, "w"), indent=1)
    sampler.close()
    return out
