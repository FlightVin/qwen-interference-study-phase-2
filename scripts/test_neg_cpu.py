"""CPU tests for the negative-interference screen (owner 2026-11-30). Every checked number is
recomputed independently.

  1. trainer: per-layer / per-module cos(g_c, g_h) and norms, Adam-rescaled norms, EMA directions,
     zero-gradient AdamW steps (update norm), copy/restore of weights + Adam state
  2. graders: code tests (sandboxed), program output, missing premise, table, IFEval
  3. a fake end-to-end run (tiny model, fake sampler): every-round evaluation, Adam probe, EMA,
     checkpoint and resume
Usage: python scripts/test_neg_cpu.py
"""

import copy
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from transformers import Qwen3Config, Qwen3ForCausalLM  # noqa: E402

from ri import grpo, tasks  # noqa: E402
from ri.grpo import Trainer  # noqa: E402

ok_all = True


def check(cond, what):
    global ok_all
    ok_all &= bool(cond)
    print(("PASS " if cond else "FAIL ") + what, flush=True)


def close(a, b, rel=2e-2, abs_=5e-3):
    return a is not None and b is not None and abs(a - b) <= abs_ + rel * max(abs(a), abs(b))


# ---------------------------------------------------------------------------------------------
# 1. trainer diagnostics
torch.manual_seed(0)
V = 300
cfg = Qwen3Config(vocab_size=V, hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=4,
                  num_key_value_heads=2, head_dim=8, tie_word_embeddings=True)
base = Qwen3ForCausalLM(cfg)


def group(key, n, p_correct, rng):
    atts = []
    for i in range(n):
        atts.append({"prompt_token_ids": [rng.randrange(V) for _ in range(5)],
                     "token_ids": [rng.randrange(V) for _ in range(rng.randint(3, 9))],
                     "correct": i < max(1, int(n * p_correct))})
    return {"key": key, "attempts": atts}


rng = random.Random(1)
t = Trainer(model=copy.deepcopy(base), device="cpu", autocast=False)
t.track_ema = True
t.hard_direction({"x": [([1, 2, 3], [4, 5, 6, 7])]}, 0)


def grads_of(tr, groups):
    tr.opt.zero_grad(set_to_none=True)
    tr._backward_groups(groups, None)
    g = [p.grad.detach().clone() if p.grad is not None else torch.zeros_like(p) for p in tr.params]
    tr.opt.zero_grad(set_to_none=True)
    return g


def cos_by(keys, a, b, sel):
    num = sum(float((x * y).sum()) for k, x, y in zip(keys, a, b) if sel(k))
    na = sum(float((x * x).sum()) for k, x in zip(keys, a) if sel(k))
    nb = sum(float((y * y).sum()) for k, y in zip(keys, b) if sel(k))
    return num / math.sqrt(na * nb) if na > 0 and nb > 0 else None


b = grpo.EMA_BETA
ema_c = ema_h = None
for step in range(3):
    comp, hard = [group(f"c{step}", 8, 0.5, rng)], [group(f"h{step}", 8, 0.25, rng)]
    shadow = Trainer(model=copy.deepcopy(t.model), device="cpu", autocast=False)   # same weights: independent gradients
    gc, gh = grads_of(shadow, comp), grads_of(shadow, hard)
    # Adam preconditioner before this step (from the state)
    st0 = {p: {k: (v.clone() if torch.is_tensor(v) else v) for k, v in t.opt.state[p].items()} for p in t.params if p in t.opt.state}
    diag = t.step(comp, hard, None)
    keys = list(zip(t.layers, t.modules))
    check(close(diag["cos_comp_hard"], cos_by(keys, gc, gh, lambda k: True)), f"step {step}: total cos(g_c, g_h)")
    for L in sorted(set(t.layers)):
        check(close(diag["per_layer"][L]["cos_comp_hard"], cos_by(keys, gc, gh, lambda k: k[0] == L)),
              f"step {step}: per-layer cos {L}")
    for M in ("attn", "mlp"):
        check(close(diag["per_module"][M]["cos_comp_hard"], cos_by(keys, gc, gh, lambda k: k[1] == M)),
              f"step {step}: per-module cos {M}")
        nm = math.sqrt(sum(float((x * x).sum()) for k, x in zip(keys, gh) if k[1] == M))
        check(close(diag["per_module"][M]["norm_hard"], nm), f"step {step}: per-module |g_h| {M}")
    # EMA
    ema_c = [(1 - b) * x if ema_c is None else b * e + (1 - b) * x for e, x in zip(ema_c or gc, gc)]
    ema_h = [(1 - b) * x if ema_h is None else b * e + (1 - b) * x for e, x in zip(ema_h or gh, gh)]
    check(close(diag["ema"]["cos"], cos_by(keys, ema_c, ema_h, lambda k: True)), f"step {step}: EMA cosine")
    check(close(diag["ema"]["per_module"]["mlp"], cos_by(keys, ema_c, ema_h, lambda k: k[1] == "mlp")),
          f"step {step}: EMA cosine (mlp)")
    # Adam-scaled gradients of this step: v_t includes this step's (clipped) gradient
    gtot = [x + y for x, y in zip(gc, gh)]
    coef = min(1.0, 1.0 / (math.sqrt(sum(float((x * x).sum()) for x in gtot)) + 1e-6))
    b2_, eps_ = 0.999, 1e-8
    tt = {p: (float(st0[p]["step"]) if p in st0 else 0.0) + 1 for p in t.params}
    den = [((st0[p]["exp_avg_sq"] * b2_ if p in st0 else 0.0) + (1 - b2_) * (g * coef) ** 2).div(1 - b2_ ** tt[p]).sqrt() + eps_
           for g, p in zip(gtot, t.params)]
    fc = [x * coef / d_ for x, d_ in zip(gc, den)]
    fh = [x * coef / d_ for x, d_ in zip(gh, den)]
    a_s = diag["update"]["adam_step"]
    check(close(a_s["norm_comp"], math.sqrt(sum(float((x * x).sum()) for x in fc))), f"step {step}: Adam-step |g_c|")
    check(close(a_s["norm_hard"], math.sqrt(sum(float((x * x).sum()) for x in fh))), f"step {step}: Adam-step |g_h|")
    check(close(a_s["cos_comp_hard"], cos_by(keys, fc, fh, lambda k: True)), f"step {step}: Adam-step cos")
    check(close(a_s["per_module"]["mlp"]["cos_comp_hard"], cos_by(keys, fc, fh, lambda k: k[1] == "mlp")),
          f"step {step}: Adam-step cos (mlp)")
    # Adam-rescaled norms (only once the state exists)
    if st0:
        b2, eps = 0.999, 1e-8
        uc = [x / ((st0[p]["exp_avg_sq"] / (1 - b2 ** float(st0[p]["step"]))).sqrt() + eps) for x, p in zip(gc, t.params)]
        uh = [x / ((st0[p]["exp_avg_sq"] / (1 - b2 ** float(st0[p]["step"]))).sqrt() + eps) for x, p in zip(gh, t.params)]
        check(close(diag["adam"]["norm_comp"], math.sqrt(sum(float((x * x).sum()) for x in uc))), f"step {step}: Adam |g_c|")
        check(close(diag["adam"]["norm_hard"], math.sqrt(sum(float((x * x).sum()) for x in uh))), f"step {step}: Adam |g_h|")
        check(close(diag["adam"]["cos_comp_hard"], cos_by(keys, uc, uh, lambda k: True)), f"step {step}: Adam cos")

# zero-gradient steps and restore
snap = t.adam_state_copy()
before = [p.detach().clone() for p in t.params]
st_before = {i: {k: (v.clone() if torch.is_tensor(v) else v) for k, v in t.opt.state[p].items()} for i, p in enumerate(t.params)}
for k in range(3):
    p0 = [p.detach().clone() for p in t.params]
    n = t.zero_grad_step()
    real = math.sqrt(sum(float(((p - q) ** 2).sum()) for p, q in zip(t.params, p0)))
    check(close(n, real, abs_=0.0) and n > 0, f"zero-gradient step {k}: reported |dtheta| {n:.3e} = actual {real:.3e}")
check(any(not torch.equal(p, q) for p, q in zip(t.params, before)), "zero-gradient steps moved the weights (momentum)")
t.restore(snap)
check(all(torch.equal(p, q) for p, q in zip(t.params, before)), "restore: weights identical")
same = all(torch.equal(t.opt.state[p][k], v) if torch.is_tensor(v) else t.opt.state[p][k] == v
           for i, p in enumerate(t.params) for k, v in st_before[i].items())
check(same, "restore: Adam state identical")

# companion-gradient cap (owner 2026-12-01): g_c is scaled to |g_c| <= cap before the hard backward
tc = Trainer(model=copy.deepcopy(base), device="cpu", autocast=False)
tc.hard_direction({"x": [([1, 2, 3], [4, 5, 6, 7])]}, 0)
nrm = lambda gs: math.sqrt(sum(float((x * x).sum()) for x in gs))
for step, factor in enumerate((None, 0.3, 10.0)):
    comp, hard = [group(f"cc{step}", 8, 0.5, rng)], [group(f"ch{step}", 8, 0.25, rng)]
    shadow = Trainer(model=copy.deepcopy(tc.model), device="cpu", autocast=False)
    gc, gh = grads_of(shadow, comp), grads_of(shadow, hard)
    ngc = nrm(gc)
    tc.comp_cap = None if factor is None else factor * ngc
    f = 1.0 if factor is None else min(1.0, factor)
    diag = tc.step(comp, hard, None)
    keys = list(zip(tc.layers, tc.modules))
    tag = f"cap {factor} x |g_c|"
    check(close(diag["norm_comp"], f * ngc), f"{tag}: logged |g_c| = scaled |g_c|")
    check(close(diag["norm_hard"], nrm(gh)), f"{tag}: |g_h| unchanged")
    check(close(diag["grad_norm_preclip"], nrm([f * x + y for x, y in zip(gc, gh)])), f"{tag}: total = scale*g_c + g_h")
    check(close(diag["cos_comp_hard"], cos_by(keys, gc, gh, lambda k: True)), f"{tag}: cosine unchanged")
    if factor is None:
        check("cap_scale" not in diag["comp"], f"{tag}: no cap fields without a cap")
    else:
        check(close(diag["comp"]["norm_raw"], ngc) and close(diag["comp"]["cap_scale"], f), f"{tag}: raw norm and scale logged")

# ---------------------------------------------------------------------------------------------
# 2. graders
G = lambda grader, text, tr=False: tasks.grade_task(grader, text, tr)[0]
ct = {"type": "code_tests", "tests": ["assert add(2, 3) == 5", "assert add(-1, 1) == 0"], "imports": []}
check(G(ct, "Here:\n```python\ndef add(a, b):\n    return a + b\n```"), "code: correct solution passes")
check(not G(ct, "```python\ndef add(a, b):\n    return a - b\n```"), "code: wrong solution fails")
check(not G(ct, "```python\ndef add(a, b):\n    while True:\n        pass\n```"), "code: infinite loop fails (timeout)")
check(not G(ct, "```python\ndef add(a, b):\n    return a + b\n```", True), "code: truncated response fails")
probe_file = "/data/ri/.sandbox_write_probe" if os.path.isdir("/data/ri") else None
if probe_file and os.getuid() == 0:
    G(ct, f"```python\nopen({probe_file!r}, 'w').write('x')\ndef add(a, b):\n    return a + b\n```")
    check(not os.path.exists(probe_file), "code: sandboxed code cannot write to the data volume")
co = {"type": "code_output", "gold": "[(4, 1), (2, 3)]"}
check(G(co, r"The answer is \boxed{[(4, 1), (2, 3)]}"), "code output: list literal")
check(not G(co, r"\boxed{[(4, 1)]}"), "code output: wrong list")
check(G({"type": "code_output", "gold": "'abc'"}, r"\boxed{abc}"), "code output: string without quotes")
check(not G({"type": "code_output", "gold": "3"}, r"\boxed{3.0}"), "code output: int vs float differ")
check(G({"type": "mip", "gold": tasks.MIP_GOLD}, r"\boxed{\text{insufficient information}}"), "mip: unanswerable recognized")
check(not G({"type": "mip", "gold": tasks.MIP_GOLD}, r"\boxed{42}"), "mip: number on unanswerable fails")
check(G({"type": "mip", "gold": "540"}, r"\boxed{540}"), "mip: answerable correct")
check(not G({"type": "mip", "gold": "540"}, r"\boxed{\text{insufficient information}}"), "mip: refusing answerable fails")
check(G({"type": "table", "gold": "12.5"}, r"\boxed{12.50}"), "table: number")
check(G({"type": "table", "gold": "Yes"}, r"\boxed{yes.}"), "table: text")
ie = {"type": "ifeval", "entry": {"instruction_id_list": ["punctuation:no_comma", "change_case:english_lowercase"],
                                  "kwargs": [{}, {}], "question": "write a poem"}}
check(G(ie, "the sea is calm tonight and the stars are out"), "ifeval: all instructions followed")
check(not G(ie, "The sea, calm tonight"), "ifeval: violation detected")

# ---------------------------------------------------------------------------------------------
# 3. fake end-to-end run
src = Path(os.environ.get("RI_DATA", "/data/ri")) / "final"
with tempfile.TemporaryDirectory() as td:
    ff = Path(td) / "fake_final"
    ff.mkdir()
    for name in ("hard_train", "hard_heldout", "math500_check"):
        d = json.loads((src / f"{name}.json").read_text())
        d["items"] = d["items"][:6]
        (ff / f"{name}.json").write_text(json.dumps(d))
    comp = {"name": "fake", "kind": "math",
            "train": [{"id": f"fk-{i}", "question": f"What is {i}+1?", "grader": {"type": "math", "gold": str(i + 1)}} for i in range(8)],
            "test": [{"id": f"fkt-{i}", "question": f"What is {i}+2?", "grader": {"type": "math", "gold": str(i + 2)}} for i in range(4)]}
    cf = Path(td) / "comp.json"
    cf.write_text(json.dumps(comp))
    env = {**os.environ, "RI_DATA": td, "RI_DISK_RESERVE_GB": "0", "RI_CKPT_LOCK_DIR": td}
    base_cmd = [sys.executable, str(Path(__file__).resolve().parent / "train_grpo.py"), "--setup", "neg-easymath",
                "--seed", "0", "--fake", "--companions", str(cf), "--eval-every", "1", "--eval-rounds", "4",
                "--probe-rounds", "2", "--probe-zero", "3", "--track-ema", "--ckpt-every", "2", "--dir-every", "2",
                "--save-weights", ""]
    r1 = subprocess.run(base_cmd + ["--rounds", "3", "--keep-ckpt"], env=env, capture_output=True, text=True)
    check(r1.returncode == 0, "fake run rounds 1-3")
    if r1.returncode:
        print(r1.stdout[-3000:], r1.stderr[-3000:])
    r2 = subprocess.run(base_cmd + ["--rounds", "4"], env=env, capture_output=True, text=True)
    check(r2.returncode == 0 and "resumed from round 2" in r2.stdout, "fake run resumes from the round-2 checkpoint")
    if r2.returncode:
        print(r2.stdout[-3000:], r2.stderr[-3000:])
    rd = Path(td) / "runs" / "neg-easymath-s0-fake"
    rounds = [json.loads(l) for l in (rd / "rounds.jsonl").read_text().splitlines() if l]
    check([r["round"] for r in rounds] == [1, 2, 3, 4], "rounds.jsonl holds rounds 1-4 once each")
    st = rounds[-1]["steps"][0]
    check(all(k in st for k in ("per_module", "per_layer_module", "ema", "adam")), "steps log per-module, EMA and Adam diagnostics")
    check(rounds[-1]["steps"][-1]["ema"]["n_comp"] > 4, "EMA counters continue after resume")
    evs = sorted(p.name for p in rd.glob("eval_r*.json"))
    check(evs == [f"eval_r{i:03d}.json" for i in range(5)], f"evaluation every round, 0-4 ({evs})")
    e0 = json.loads((rd / "eval_r000.json").read_text())
    check(set(e0["sets"]) == {"hard_train", "hard_heldout", "comp_train", "comp_test", "math500"}, "round-0 evaluation is full")
    e1 = json.loads((rd / "eval_r001.json").read_text())
    check(set(e1["sets"]) == {"hard_train", "hard_heldout", "comp_train", "comp_test"} and e1["attempts"]["hard_train"] == 4,
          "per-round evaluation is small")
    pr = [json.loads(l) for l in (rd / "probes.jsonl").read_text().splitlines() if l]
    check(len(pr) == 1 and pr[0]["kind"] == ["start"] + ["real"] * 4 + ["zero"] * 3, "one probe: start, 4 real, 3 zero steps")
    check(pr[0]["restored_logp"] == pr[0]["logp"][4], "probe: state restored exactly after the zero-gradient steps")
    check(all(x is not None and x > 0 for x in pr[0]["update_norm"][5:]), "probe: zero-gradient steps still move the weights")
    # capped run: every step with a companion gradient is capped; resuming with another cap is refused
    cap_cmd = base_cmd + ["--run", "capfake", "--probe-rounds", ""]
    r3 = subprocess.run(cap_cmd + ["--rounds", "3", "--keep-ckpt", "--comp-cap", "1e-4"], env=env, capture_output=True, text=True)
    check(r3.returncode == 0, "capped fake run rounds 1-3")
    if r3.returncode:
        print(r3.stdout[-3000:], r3.stderr[-3000:])
    cd = Path(td) / "runs" / "capfake"
    cr = [json.loads(l) for l in (cd / "rounds.jsonl").read_text().splitlines() if l]
    cs_ = [s for r in cr for s in r["steps"] if s["comp"]["attempts"]]
    check(json.loads((cd / "run.json").read_text())["comp_cap"] == 1e-4, "run.json records comp_cap")
    check(cs_ and all(s["norm_comp"] <= 1.03e-4 and s["comp"]["cap_scale"] < 1 for s in cs_),
          f"capped run: |g_c| <= cap on all {len(cs_)} companion steps")
    r4 = subprocess.run(cap_cmd + ["--rounds", "4", "--comp-cap", "0.5"], env=env, capture_output=True, text=True)
    check(r4.returncode != 0 and "refusing to resume with 0.5" in (r4.stdout + r4.stderr), "resume with a different cap is refused")
    if r4.returncode == 0 or "refusing to resume with 0.5" not in (r4.stdout + r4.stderr):
        print(r4.stdout[-2000:], r4.stderr[-2000:])
    r5 = subprocess.run(cap_cmd + ["--rounds", "4", "--comp-cap", "1e-4"], env=env, capture_output=True, text=True)
    check(r5.returncode == 0 and "resumed from round 2" in r5.stdout, "resume with the same cap works")
    if r5.returncode:
        print(r5.stdout[-2000:], r5.stderr[-2000:])

print("ALL PASSED" if ok_all else "SOME FAILED", flush=True)
sys.exit(0 if ok_all else 1)
