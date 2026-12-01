"""Leakage check: are related (or conflicting) companions near-duplicates of held-out problems or of
steps in their solutions? Usage: leak_check.py <final-data-dir> <scratchpad>"""
import difflib
import gzip
import json
import math
import re
import sys
from collections import Counter

import numpy as np

D, S = sys.argv[1], sys.argv[2]
load = lambda f: json.load(gzip.open(f"{D}/{f}"))["items"]
rel, con, held, train = load("companion_related.json.gz"), load("companion_conflicting.json.gz"), load("hard_heldout.json.gz"), load("hard_train.json.gz")


def toks(t):
    w = re.findall(r"[a-z]+|\d+", t.lower())
    return w + [a + "_" + b for a, b in zip(w, w[1:])]


def nums(t):
    return {n for n in re.findall(r"\d+", t) if len(n) >= 2}


docs = {}
for it in rel + con + held + train:
    docs[("p", it["id"])] = it["problem"]
for it in held:
    docs[("s", it["id"])] = it.get("solution") or ""
keys = list(docs)
tf = [Counter(toks(docs[k])) for k in keys]
df = Counter(t for c in tf for t in c)
N = len(keys)
vocab = {t: i for i, t in enumerate(df)}
M = np.zeros((N, len(vocab)))
for r, c in enumerate(tf):
    for t, n in c.items():
        M[r, vocab[t]] = (1 + math.log(n)) * math.log((1 + N) / (1 + df[t]))
M /= np.linalg.norm(M, axis=1, keepdims=True) + 1e-12
row = {k: i for i, k in enumerate(keys)}


def sim(a, b):
    return float(M[row[a]] @ M[row[b]])


def best(group, against, kind="p"):
    """for each item of `against`, the most similar item of `group` (TF-IDF cosine)"""
    out = {}
    for h in against:
        s = [(sim(("p", g["id"]), (kind, h["id"])), g["id"]) for g in group]
        out[h["id"]] = max(s)
    return out


norm_ans = lambda a: re.sub(r"[\s\$\\{}]|\\boxed|\\text", "", str(a)).lower()
print("== 1. max TF-IDF cosine to each held-out PROBLEM (median / max over the 32 held-out problems)")
B = {}
for name, grp in (("related", rel), ("conflicting", con), ("hard_train", train)):
    b = best(grp, held)
    B[name] = b
    v = sorted(x[0] for x in b.values())
    print(f"  {name:12s} median {np.median(v):.3f}  max {v[-1]:.3f}  >=0.5: {sum(x >= 0.5 for x in v)}  >=0.3: {sum(x >= 0.3 for x in v)}")
print("  reference: related vs ITS OWN paired train problem, median",
      f"{np.median([sim(('p', r['id']), ('p', r['pair_hard_id'])) for r in rel]):.3f}")

print("== 2. max TF-IDF cosine to each held-out SOLUTION (a companion that is a step of a held-out solution)")
for name, grp in (("related", rel), ("conflicting", con), ("hard_train", train)):
    v = sorted(x[0] for x in best(grp, held, "s").values())
    print(f"  {name:12s} median {np.median(v):.3f}  max {v[-1]:.3f}")
print("  reference: related vs its paired train problem's SOLUTION, median",
      f"{np.median([float(M[row[('p', r['id'])]] @ (lambda v: v / (np.linalg.norm(v) + 1e-12))(np.array([0.0])) ) if False else 0 for r in rel]):.3f}" if False else "")

print("== 3. top 8 related-companion / held-out pairs (problem text)")
pairs = sorted(((sim(("p", r["id"]), ("p", h["id"])), r, h) for r in rel for h in held), key=lambda x: -x[0])[:8]
for s, r, h in pairs:
    ratio = difflib.SequenceMatcher(None, r["problem"], h["problem"]).ratio()
    shared = nums(r["problem"]) & nums(h["problem"])
    print(f"  cos {s:.3f} char-ratio {ratio:.2f} shared numbers {sorted(shared)[:5]} | {r['id']} <-> {h['id']}")
    print(f"     REL : {r['problem'][:150]}")
    print(f"     HELD: {h['problem'][:150]}")

print("== 4. exact answer matches with held-out answers")
ha = {h["id"]: norm_ans(h["answer"]) for h in held}
for name, grp in (("related", rel), ("conflicting", con), ("hard_train", train)):
    m = [(g["id"], hid, a) for g in grp for hid, a in ha.items() if norm_ans(g["answer"]) == a]
    print(f"  {name:12s} {len(m)} matches: {m[:8]}")

print("== 5. do related-s0's held-out gains sit on problems with a similar related companion?")
ev = lambda p: {k: v["n_correct"] for k, v in json.load(open(p))["sets"]["hard_heldout"]["items"].items()}
base = ev(f"{S}/final_unrel/base_eval_r000.json")
rel96 = ev(f"{S}/final_related_s0/eval_r096.json")
h0 = ev(f"{S}/final_hard_s0/eval_r096.json")
h1 = ev(f"{S}/final_hard_s1/eval_r096.json")
rows = []
for h in held:
    i = h["id"]
    rows.append((B["related"][i][0], rel96[i] - base[i], rel96[i] - (h0[i] + h1[i]) / 2, i, B["related"][i][1]))
rows.sort(key=lambda x: -x[0])
x = np.array([r[0] for r in rows]); g = np.array([r[1] for r in rows]); gh = np.array([r[2] for r in rows])
rank = lambda a: np.argsort(np.argsort(a))
sp = lambda a, b: float(np.corrcoef(rank(a), rank(b))[0, 1])
print(f"  Spearman(similarity, gain vs base) {sp(x, g):+.2f} | Spearman(similarity, gain vs Hard-only mean) {sp(x, gh):+.2f}")
top, rest = rows[:8], rows[8:]
print(f"  8 most-similar held-out problems: mean gain vs base {np.mean([r[1] for r in top]):+.2f} of 16 | other 24: {np.mean([r[1] for r in rest]):+.2f}")
print(f"  total correct at r96: related-s0 {sum(rel96.values())}, hard-s0 {sum(h0.values())}, hard-s1 {sum(h1.values())}, base {sum(base.values())} (of 512)")
print("  per problem (most similar first): sim, gain vs base, gain vs Hard-only mean, id, closest companion")
for r in rows[:10]:
    print(f"    {r[0]:.3f} {r[1]:+3d} {r[2]:+5.1f}  {r[3]}  {r[4]}")
print("  largest gains vs base:")
for r in sorted(rows, key=lambda r: -r[1])[:8]:
    print(f"    gain {r[1]:+3d} (vs Hard-only {r[2]:+5.1f}) sim {r[0]:.3f} {r[3]} closest {r[4]}")
