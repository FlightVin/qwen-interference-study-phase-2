"""One-file final figure for + Unrelated seed 0 (128 rounds). Usage: plot_unrel_final.py <dir> <hard_s0_rounds> <out.png>"""
import json
import math
import random
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

D, HREF, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, MUTED, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
RAMP = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]   # sequential blue, rounds 0..128
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlesize": 10, "axes.titleweight": "bold",
                     "axes.titlecolor": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
                     "legend.fontsize": 8, "lines.linewidth": 2, "figure.facecolor": SURF, "axes.facecolor": SURF})

rows = [json.loads(l) for l in open(f"{D}/rounds.jsonl")]
href = [json.loads(l) for l in open(HREF)]
run = json.load(open(f"{D}/run.json"))
EV = {0: json.load(open(f"{D}/base_eval_r000.json"))}
for r in (32, 64, 96, 128):
    EV[r] = json.load(open(f"{D}/eval_r{r:03d}.json"))
ER = sorted(EV)
R = [r["round"] for r in rows]
SETS = [("hard_train", "Hard train (32)", BLUE), ("hard_heldout", "Hard held-out (32)", ORANGE), ("math500", "MATH-500 (100)", AQUA)]


def roll(xs, w=8):
    out = []
    for i in range(len(xs)):
        win = [x for x in xs[max(0, i - w + 1):i + 1] if x is not None]
        out.append(sum(win) / len(win) if win else None)
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def boot_ci(vals, n=2000, seed=0):
    rng = random.Random(seed)
    ms = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def plot_line(ax, x, y, **kw):
    pts = [(a, b) for a, b in zip(x, y) if b is not None]
    ax.plot([p[0] for p in pts], [p[1] for p in pts], solid_capstyle="round", **kw)


fig, axs = plt.subplots(3, 4, figsize=(20, 13.2))
fig.subplots_adjust(left=0.045, right=0.985, top=0.9, bottom=0.05, wspace=0.26, hspace=0.42)
ax = axs.flat

# 1 training success
a = ax[0]
hs = [r["hard_success"] for r in rows]
cs = [r["comp_success"] for r in rows]
a.scatter(R, hs, s=8, color=BLUE, alpha=0.25, linewidths=0)
plot_line(a, R, roll(hs), color=BLUE, label="Hard problems (64 attempts/round)")
plot_line(a, R, roll(cs), color=ORANGE, label="Unrelated companions")
plot_line(a, [r["round"] for r in href], roll([r["hard_success"] for r in href]), color=MUTED, linestyle="--", linewidth=1.6,
          label=f"Hard only s0, hard problems (rounds 1-{href[-1]['round']}, running)")
a.set(title="Training success per round (8-round mean)", xlabel="round", ylabel="fraction correct", ylim=(0, 1.02))
a.legend(loc="center right")

# 2 eval pass@1 with 95% item-bootstrap intervals
a = ax[1]
for key, lab, col in SETS:
    y = [EV[r]["sets"][key]["pass@k"]["1"] for r in ER]
    ci = [boot_ci([it["n_correct"] / it["n_attempts"] for it in EV[r]["sets"][key]["items"].values()]) for r in ER]
    a.errorbar(ER, y, yerr=[[v - c[0] for v, c in zip(y, ci)], [c[1] - v for v, c in zip(y, ci)]], color=col, marker="o",
               markersize=6, capsize=3, linewidth=2, label=lab)
    a.annotate(f"{100 * y[-1]:.1f}%", (ER[-1], y[-1]), xytext=(6, 0), textcoords="offset points", va="center", color=INK2, fontsize=8)
a.set(title="Evaluation pass@1 (95% interval over problems)", xlabel="round (0 = base model)", ylabel="pass@1", ylim=(0, 1.0), xticks=ER)
a.legend(loc="center left")

# 3 pass@k base vs r128
a = ax[2]
for key, lab, col in SETS[:2]:
    for r, ls, tag in ((0, "--", "base"), (128, "-", "r128")):
        pk = EV[r]["sets"][key]["pass@k"]
        ks = sorted(int(k) for k in pk)
        a.plot(ks, [pk[str(k)] for k in ks], color=col, linestyle=ls, marker="o", markersize=5, label=f"{lab.split(' (')[0]}, {tag}")
a.set_xscale("log", base=2)
a.set(title="pass@k: at least 1 of k attempts correct", xlabel="k (attempts)", ylabel="pass@k", ylim=(0, 0.8), xticks=[1, 4, 8, 16])
a.set_xticklabels(["1", "4", "8", "16"])
a.legend(loc="upper left")

# 4 pass^k base vs r128
a = ax[3]
for key, lab, col in SETS[:2]:
    for r, ls, tag in ((0, "--", "base"), (128, "-", "r128")):
        s = EV[r]["sets"][key]
        ks = [1] + sorted(int(k) for k in s["pass^k"])
        a.plot(ks, [s["pass@k"]["1"]] + [s["pass^k"][str(k)] for k in ks[1:]], color=col, linestyle=ls, marker="o", markersize=5,
               label=f"{lab.split(' (')[0]}, {tag}")
a.set_xscale("log", base=2)
a.set(title="pass^k: all k attempts correct (reliability)", xlabel="k (attempts)", ylabel="pass^k", ylim=(0, 0.25), xticks=[1, 2, 4, 8])
a.set_xticklabels(["1", "2", "4", "8"])
a.legend(loc="upper right")

# 5 efficiency: success within a token budget (hard train)
a = ax[4]
for r, col in zip(ER, RAMP):
    sw = EV[r]["sets"]["hard_train"]["success_within_tokens"]
    bs = sorted(int(b) for b in sw)
    a.plot(bs, [sw[str(b)] for b in bs], color=col, marker="o", markersize=5, label="base" if r == 0 else f"round {r}")
a.set_xscale("log", base=2)
a.set(title="Efficiency: hard-train success within a token budget", xlabel="tokens allowed per attempt", ylabel="fraction correct",
      xticks=[1024, 2048, 4096, 8192], ylim=(0, 0.25))
a.set_xticklabels(["1k", "2k", "4k", "8k"])
a.legend(loc="upper left")

# 6 tokens per correct answer
a = ax[5]
for key, lab, col in SETS:
    y = [EV[r]["sets"][key]["tokens_per_correct"] for r in ER]
    a.plot(ER, y, color=col, marker="o", markersize=6, label=lab)
    a.annotate(f"{y[-1] / 1000:.1f}k", (ER[-1], y[-1]), xytext=(6, 0), textcoords="offset points", va="center", color=INK2, fontsize=8)
a.set_yscale("log")
a.set(title="Tokens spent per correct answer (evaluation)", xlabel="round (0 = base model)", ylabel="tokens (log scale)", xticks=ER)
a.legend(loc="upper left")

# 7 response length of hard attempts during training
a = ax[6]
hg = [[g for g in r["groups"] if g["key"].startswith("h")] for r in rows]
tc = [mean([g["tok_correct"] for g in gs]) for gs in hg]
tw = [mean([g["tok_wrong"] for g in gs]) for gs in hg]
tu = [mean([g["tok_mean"] for g in r["groups"] if g["key"].startswith("c")]) for r in rows]
plot_line(a, R, roll(tw), color=BLUE, label="Hard, wrong attempts")
plot_line(a, R, roll(tc), color=AQUA, label="Hard, correct attempts")
plot_line(a, R, roll(tu), color=ORANGE, label="Unrelated companions")
a.set(title="Response length during training (8-round mean)", xlabel="round", ylabel="tokens per attempt", ylim=(0, None))
a.legend(loc="upper left")

# 8 truncation during training
a = ax[7]
th = [sum(g["truncated"] for g in gs) / sum(g["n"] for g in gs) for gs in hg]
tcmp = [sum(g["truncated"] for g in r["groups"] if g["key"].startswith("c")) / max(1, sum(g["n"] for g in r["groups"] if g["key"].startswith("c"))) for r in rows]
plot_line(a, R, [100 * x for x in roll(th)], color=BLUE, label="Hard attempts")
plot_line(a, R, [100 * x for x in roll(tcmp)], color=ORANGE, label="Unrelated companions")
a.set(title="Attempts cut at 8,192 tokens (8-round mean)", xlabel="round", ylabel="% of attempts", ylim=(0, None))
a.legend(loc="upper left")

# 9 likelihood of stored correct hard solutions
a = ax[8]
l0 = run["likelihood_r0"]
dl = [mean([r["likelihood"][k] - l0[k] for k in r["likelihood"] if k in l0]) for r in rows]
a.axhline(0, color=BASE, linewidth=1)
plot_line(a, R, dl, color=BLUE)
a.set(title="Likelihood of stored correct hard solutions", xlabel="round", ylabel="mean token log-prob, change vs base")
a.annotate("lower = model drifted away from\nthe stored (base-model) solutions", (0.03, 0.06), xycoords="axes fraction", color=INK2, fontsize=8)

# 10 raw gradient alignment with the hard direction
a = ax[9]
cc = [mean([s["cos_comp_H"] for s in r["steps"]]) for r in rows]
ch = [mean([s["cos_hard_H"] for s in r["steps"]]) for r in rows]
a.axhline(0, color=BASE, linewidth=1)
plot_line(a, R, roll(cc), color=ORANGE, label="Companion gradient")
plot_line(a, R, roll(ch), color=BLUE, label="Hard gradient")
a.set(title="cos(gradient, hard direction d_H), 8-round mean", xlabel="round", ylabel="cosine")
a.legend(loc="upper right")

# 11 Adam-rescaled alignment
a = ax[10]
ac = [mean([(s["adam"] or {}).get("cos_comp_H") for s in r["steps"]]) for r in rows]
ah = [mean([(s["adam"] or {}).get("cos_hard_H") for s in r["steps"]]) for r in rows]
a.axhline(0, color=BASE, linewidth=1)
plot_line(a, R, roll(ac), color=ORANGE, label="Companion gradient")
plot_line(a, R, roll(ah), color=BLUE, label="Hard gradient")
a.set(title="Same, after Adam's per-weight scaling (no momentum)", xlabel="round", ylabel="cosine")
a.legend(loc="upper right")

# 12 companion share of the squared gradient norm
a = ax[11]


def share(s):
    c, h = s["norm_comp"] ** 2, s["norm_hard"] ** 2
    return c / (c + h) if c + h > 0 else None


sh = [mean([share(s) for s in r["steps"]]) for r in rows]
plot_line(a, R, [100 * x if x is not None else None for x in roll(sh)], color=ORANGE)
a.set(title="Companion share of gradient size, |g_c|^2 / (|g_c|^2 + |g_h|^2)", xlabel="round", ylabel="%", ylim=(0, 100))

b, f = EV[0]["sets"], EV[128]["sets"]
fig.suptitle("+ Unrelated, seed 0: final results after 128 rounds (16,384 attempts)", x=0.045, ha="left", fontsize=15, fontweight="bold", color=INK)
fig.text(0.045, 0.935, f"pass@1, base -> round 128:  hard train {100 * b['hard_train']['pass@k']['1']:.1f}% -> {100 * f['hard_train']['pass@k']['1']:.1f}%   |   "
         f"hard held-out {100 * b['hard_heldout']['pass@k']['1']:.1f}% -> {100 * f['hard_heldout']['pass@k']['1']:.1f}%   |   "
         f"MATH-500 {100 * b['math500']['pass@k']['1']:.1f}% -> {100 * f['math500']['pass@k']['1']:.1f}%.   Qwen3-1.7B, non-thinking; "
         "4 hard + 4 unrelated groups of 16 per round, 4 optimizer steps per round. Base = round-0 evaluation (shared by all setups).",
         ha="left", color=INK2, fontsize=9.5)
fig.savefig(OUT, dpi=110)
print("wrote", OUT)
