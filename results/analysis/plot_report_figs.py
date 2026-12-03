"""Midterm report figures (Progress section): Hard only, + Related, + Unrelated; seed 0 and seed 1 side by side.
Usage: plot_report_figs.py <seed-0 dir> <seed-1 dir> <out dir> [companion label suffix, e.g. ", cap 0.5"]
Same data layout as plot_seeds_compare.py (hard/ related/ unrelated/ with rounds.jsonl, run.json, eval_r*.json;
<seed-0 dir>/hard/eval_r000.json is the shared base evaluation). Writes fig_ab.png (takeaways A, B) and fig_cd.png (300 dpi) (C: gradient alignment; D: token use), sized for a 6.5 in text width, and
prints every number the report quotes, so the text can be checked against the data."""
import json
import os
import random
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

D0, D1, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
# Same series colours and markers as plot_seeds_compare.py (palette validated 2026-11-17).
RUNS = [("hard", "Hard only", "#3d3c39", "o", (5, 2.5)),
        ("related", "+ Related", "#2a78d6", "s", None),
        ("unrelated", "+ Unrelated", "#eb6834", "^", None)]
# Optional suffix for the companion-run labels, for a figure whose related/ and unrelated/ folders hold other runs
# (for example the capped runs, drawn in the midterm style).
SUFFIX = sys.argv[4] if len(sys.argv) > 4 else ""
RUNS = [(k, lab + (SUFFIX if k != "hard" else ""), *rest) for k, lab, *rest in RUNS]
# Companion-gradient cap runs (owner 2026-12-01, A10): added only when <seed dir>/<key> exists. Same hue as the
# uncapped setup (hue = companion set), dotted line and hollow markers (= capped at |g_c| <= 0.5).
CAPPED = [("related-cap", "+ Related, cap 0.5", "#2a78d6", "s", (1.4, 1.1)),
          ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", "^", (1.4, 1.1))]
RUNS += [r for r in CAPPED if os.path.isdir(f"{D0}/{r[0]}")]
COMP = [r[0] for r in RUNS if r[0] != "hard"]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
                     "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK2, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": 0.5, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "legend.fontsize": 7, "lines.linewidth": 1.3, "pdf.fonttype": 42,
                     "figure.facecolor": "white", "axes.facecolor": "white", "xtick.major.size": 2,
                     "ytick.major.size": 2})
ER = [0, 32, 64, 96, 128]
R = list(range(1, 129))
base = json.load(open(f"{D0}/hard/eval_r000.json"))


def load(D):
    rows, ev, l0 = {}, {}, {}
    for key, *_ in RUNS:
        rows[key] = [json.loads(l) for l in open(f"{D}/{key}/rounds.jsonl") if l.strip()]
        assert [r["round"] for r in rows[key]] == R, (D, key)
        ev[key] = {0: base, **{r: json.load(open(f"{D}/{key}/eval_r{r:03d}.json")) for r in ER[1:]}}
        l0[key] = json.load(open(f"{D}/{key}/run.json"))["likelihood_r0"]
    return rows, ev, l0


SEEDS = [load(D0), load(D1)]


def mean(xs):
    xs = [x for x in xs if x is not None and x == x]
    return sum(xs) / len(xs) if xs else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


def boot_ci(vals, n=2000, seed=0):
    rng = random.Random(seed)
    ms = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def paired_boot(ev_a, ev_b, setk, n=4000, seed=0):
    """Mean over problems of (a - b) success rate, with a 95% bootstrap interval over problems."""
    ia, ib = ev_a["sets"][setk]["items"], ev_b["sets"][setk]["items"]
    d = [ia[k]["n_correct"] / ia[k]["n_attempts"] - ib[k]["n_correct"] / ib[k]["n_attempts"] for k in ia]
    lo, hi = boot_ci(d, n, seed)
    return 100 * sum(d) / len(d), 100 * lo, 100 * hi


def ema(v, beta=0.9):
    out, m, w = [], 0.0, 0.0
    for x in v:
        if x is not None:
            m, w = beta * m + (1 - beta) * x, beta * w + (1 - beta)
        out.append(m / w if w > 0 else None)
    return out


def cummean(v):
    out, tot, n = [], 0.0, 0
    for x in v:
        if x is not None:
            tot, n = tot + x, n + 1
        out.append(tot / n if n else None)
    return out


def step_series(rows, f):
    xs, v = [], []
    for r in rows:
        n = len(r["steps"])
        for i, st in enumerate(r["steps"]):
            x = f(st)
            xs.append(r["round"] - 1 + (i + 1) / n)
            v.append(None if x is None or x != x else x)
    return xs, v


def style(key, markers=False):
    _, lab, col, mk, dash = next(r for r in RUNS if r[0] == key)
    kw = dict(color=col, label=lab)
    if dash:
        kw["dashes"] = dash
    if markers:
        kw.update(marker=mk, markersize=3.5, markeredgecolor="white", markeredgewidth=0.7)
        if key.endswith("-cap"):
            kw.update(markerfacecolor="white", markeredgecolor=col, markeredgewidth=0.9)
    return kw


def line(ax, x, y, key, markers=False):
    pts = [(a, b) for a, b in zip(x, y) if b is not None]
    ax.plot([p[0] for p in pts], [p[1] for p in pts], **style(key, markers))


def share(s):
    c, h = s["norm_comp"] ** 2, s["norm_hard"] ** 2
    return 100 * c / (c + h) if c + h > 0 else None


def stall_rounds(rows):
    """Rounds where the 8-round mean companion success is >= 80% while the 8-round mean hard success is < 5%."""
    c = roll([r["comp_success"] for r in rows])
    h = roll([r["hard_success"] for r in rows])
    return [rd for rd, a, b in zip(R, c, h) if a is not None and a >= 0.8 and b < 0.05]


def spans(rounds):
    out = []
    for rd in rounds:
        if out and rd == out[-1][1] + 1:
            out[-1][1] = rd
        else:
            out.append([rd, rd])
    return out


# ---------- figure scaffolding: a row of seed-0 | seed-1 pairs with a shared y-axis ----------
TOP_IN, BOTTOM_IN, LEFT = (0.62 if len(RUNS) <= 3 else 0.78), 0.36, 0.088   # inches above / below the axes; left margin as a fraction


def figure(height, nrows, ncols, ratios=None, wspace=0.22, hspace=0.0, legend_base=False, markers=True):
    fig = plt.figure(figsize=(6.5, height))
    gs = fig.add_gridspec(nrows, ncols, left=LEFT, right=0.99, top=1 - TOP_IN / height, bottom=BOTTOM_IN / height,
                          wspace=wspace, hspace=hspace, width_ratios=ratios)
    handles = [plt.Line2D([], [], **style(k, markers)) for k, *_ in RUNS]
    if legend_base:
        handles.append(plt.Line2D([], [], color=MUTED, linestyle=":", linewidth=1.2, label="Base model"))
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 1.0),
               ncol=len(handles) if len(handles) <= 4 else (len(handles) + 1) // 2, handlelength=2.4,
               columnspacing=1.6)
    return fig, gs


def pair(fig, cell, label, draw):
    inner = cell.subgridspec(1, 2, wspace=0.07)
    a0 = fig.add_subplot(inner[0])
    a1 = fig.add_subplot(inner[1], sharey=a0)
    for s, a in enumerate((a0, a1)):
        draw(a, s)
        a.set_title(f"seed {s}", fontsize=6.5, pad=2)
    a1.tick_params(labelleft=False)
    a1.set_ylabel("")
    pa, pb = a0.get_position(), a1.get_position()
    fig.text((pa.x0 + pb.x1) / 2, pa.y1 + 0.2 / fig.get_figheight(), label, ha="center", fontsize=7.5, fontweight="bold", color=INK)
    return a0, a1


# ---------- Figure: transfer to held-out problems (takeaway A) ----------
def heldout_pass1(a, s):
    rows, ev, l0 = SEEDS[s]
    for j, (key, *_) in enumerate(RUNS):
        y = [100 * ev[key][r]["sets"]["hard_heldout"]["pass@k"]["1"] for r in ER]
        ci = [boot_ci([it["n_correct"] / it["n_attempts"] for it in ev[key][r]["sets"]["hard_heldout"]["items"].values()])
              for r in ER]
        xj = [r + (j - (len(RUNS) - 1) / 2) * (2.2 if len(RUNS) <= 3 else 1.8) for r in ER]
        kw = style(key, True)
        a.errorbar(xj, y, yerr=[[v - 100 * c[0] for v, c in zip(y, ci)], [100 * c[1] - v for v, c in zip(y, ci)]],
                   capsize=1.5, elinewidth=0.7, **kw)
    a.set(xlabel="round", xticks=ER, ylim=(0, 25))
    if s == 0:
        a.set_ylabel("held-out pass@1 (%)")


def heldout_passk(a, s):
    rows, ev, l0 = SEEDS[s]
    st = base["sets"]["hard_heldout"]["pass@k"]
    ks = sorted(int(k) for k in st)
    a.plot(ks, [100 * st[str(k)] for k in ks], color=MUTED, linestyle=":", linewidth=1.2)
    for key, *_ in RUNS:
        st = ev[key][128]["sets"]["hard_heldout"]["pass@k"]
        line(a, ks, [100 * st[str(k)] for k in ks], key, markers=True)
    a.set_xscale("log", base=2)
    top = max(100 * ev_[key][128]["sets"]["hard_heldout"]["pass@k"][str(ks[-1])] for _, ev_, _ in SEEDS for key, *_ in RUNS)
    a.set(xlabel="k (attempts)", xticks=ks, ylim=(0, 70 if top <= 67 else 80))   # 80 only when a point would touch 70
    a.set_xticklabels([str(k) for k in ks])
    a.minorticks_off()
    if s == 0:
        a.set_ylabel("held-out pass@k (%)")




# ---------- Figure: slower hard learning with + Unrelated (takeaway B) ----------
def train_hard(a, s):
    rows, ev, l0 = SEEDS[s]
    sp = spans(stall_rounds(rows["unrelated"]))
    for x0, x1 in sp:
        a.axvspan(x0 - 0.5, x1 + 0.5, color="#eb6834", alpha=0.18, linewidth=0)
    if sum(x1 - x0 + 1 for x0, x1 in sp) >= 3:
        a.text((sp[0][0] + sp[-1][1]) / 2, 40, "stall", ha="center", fontsize=6, color=INK2)
    for key, *_ in RUNS:
        line(a, R, roll([100 * r["hard_success"] for r in rows[key]]), key)
    a.set(xlabel="round", xticks=[0, 32, 64, 96, 128], ylim=(0, 45))
    if s == 0:
        a.set_ylabel("hard success in training (%)")


def comp_share(a, s):
    rows, ev, l0 = SEEDS[s]
    for key in COMP:
        line(a, R, roll([mean([share(st) for st in r["steps"]]) for r in rows[key]]), key)
    a.axhline(50, color=BASE, linewidth=0.8)
    a.set(xlabel="round", xticks=[0, 32, 64, 96, 128], ylim=(0, 100))
    if s == 0:
        a.set_ylabel("companion share of $|g|^2$ (%)")




# ---------- Figure 2: gradient alignment (takeaway C) and token use (takeaway D) ----------
COS_W = 16                                     # rounds in the moving window of panel 2a
BUCKETS = [(1, 1), (2, 3), (4, 8), (9, 15)]    # correct answers (of 16) in the step's hard group
BUCKET_FROM = 33                               # panel 2b uses rounds 33-128, so early training does not set the trend


def round_cos(rows):
    return [mean([st["cos_comp_hard"] for st in r["steps"]]) for r in rows]


def cos_roll(a, s):
    rows, ev, l0 = SEEDS[s]
    a.axhline(0, color=BASE, linewidth=0.8)
    for key in COMP:
        line(a, R, roll(round_cos(rows[key]), COS_W), key)
    a.set(xlabel="round", xticks=[0, 32, 64, 96, 128])
    if s == 0:
        a.set_ylabel("cos($g_c$, $g_h$)")


def cos_by_correct(key):
    """Per-step cos(g_c, g_h), grouped by the number of correct answers in that step's hard group (both seeds)."""
    out = {b: [] for b in BUCKETS}
    for rows, ev, l0 in SEEDS:
        for r in rows[key]:
            if r["round"] < BUCKET_FROM:
                continue
            G = {g["key"]: g for g in r["groups"]}
            for i, st in enumerate(r["steps"]):
                c, g = st["cos_comp_hard"], G.get(f"h{i}")
                if c is None or c != c or g is None:
                    continue
                for b in BUCKETS:
                    if b[0] <= g["correct"] <= b[1]:
                        out[b].append(c)
    return out


def budget(a, s):
    rows, ev, l0 = SEEDS[s]
    sw = base["sets"]["hard_heldout"]["success_within_tokens"]
    bs = sorted(int(b) for b in sw)
    a.plot(bs, [100 * sw[str(b)] for b in bs], color=MUTED, linestyle=":", linewidth=1.2)
    for key, *_ in RUNS:
        sw = ev[key][128]["sets"]["hard_heldout"]["success_within_tokens"]
        line(a, bs, [100 * sw[str(b)] for b in bs], key, markers=True)
    a.set_xscale("log", base=2)
    top = max(100 * ev_[key][128]["sets"]["hard_heldout"]["success_within_tokens"][str(bs[-1])] for _, ev_, _ in SEEDS for key, *_ in RUNS)
    a.set(xlabel="token budget", xticks=bs, ylim=(0, 15 if top <= 14 else 20))   # 20 only when a point would touch 15
    a.set_xticklabels(["1k", "2k", "4k", "8k"])
    a.minorticks_off()
    if s == 0:
        a.set_ylabel("held-out correct (%)")


# Figure 1 (takeaways A and B): two rows of two seed pairs.
fig, gs = figure(3.1 if len(RUNS) <= 3 else 3.45, 2, 2, hspace=0.85, legend_base=True)
pair(fig, gs[0, 0], "(a) Held-out pass@1 during training", heldout_pass1)
pair(fig, gs[0, 1], "(b) Held-out pass@k at round 128", heldout_passk)
pair(fig, gs[1, 0], "(c) Training success on hard problems", train_hard)
pair(fig, gs[1, 1], "(d) Companion share of the gradient", comp_share)
fig.savefig(f"{OUT}/fig_ab.png", dpi=300)

# Figure 2 (takeaways C and D): gradient cosine over training, held-out success within a token budget.
fig, gs = figure(1.75 if len(RUNS) <= 3 else 1.95, 1, 2, legend_base=True)
pair(fig, gs[0, 0], f"(a) cos($g_c$, $g_h$), {COS_W}-round mean", cos_roll)
pair(fig, gs[0, 1], "(b) Held-out correct within a token budget", budget)
CB = {key: cos_by_correct(key) for key in COMP}   # printed below; not plotted (time-confounded)
fig.savefig(f"{OUT}/fig_cd.png", dpi=300)
print("wrote", OUT)

# ---------- numbers quoted in the text ----------
for s, (rows, ev, l0) in enumerate(SEEDS):
    print(f"\n=== seed {s}")
    for key, lab, *_ in RUNS:
        rr = rows[key]
        h8 = roll([r["hard_success"] for r in rr])
        on10 = next((rd for rd, v in zip(R, h8) if v >= 0.10), None)
        st = [x for r in rr for x in r["steps"]]
        # Steps without signal (every attempt right, or every attempt wrong) have a zero gradient: left out here.
        gc = statistics.median(x["norm_comp"] for x in st if x["norm_comp"] > 0) if key != "hard" else None
        nz = [x for x in st if x["grad_norm_preclip"] > 0]
        clip = 100 * sum(x["grad_norm_preclip"] > 1.0 for x in nz) / len(nz)
        sh = mean([share(x) for x in st]) if key != "hard" else None
        sig = mean([g["signal"] for r in rr[:32] for g in r["groups"] if g["key"].startswith("h")])
        e = {r: ev[key][r]["sets"] for r in ER}
        h = e[128]["hard_heldout"]
        print(f"{lab:12s} onset10 {on10} | med|g_c| {gc} clip {clip:.0f}% share {sh} | hard signal r1-32 {sig:.2f}"
              f" | comp success r97-128 {mean([r['comp_success'] for r in rr[96:]])}")
        print(f"{'':12s} held-out p@1 {[round(100 * e[r]['hard_heldout']['pass@k']['1'], 1) for r in ER]} "
              f"p@16 r128 {100 * h['pass@k']['16']:.1f} | train p@1 {[round(100 * e[r]['hard_train']['pass@k']['1'], 1) for r in ER]}"
              f" | MATH-500 p@1 r128 {100 * e[128]['math500']['pass@k']['1']:.1f}")
        print(f"{'':12s} held-out r128: within budget {[round(100 * h['success_within_tokens'][b], 1) for b in ('1024', '2048', '4096', '8192')]}"
              f" | tokens/correct {h['tokens_per_correct']:.0f} | mean tokens {h['mean_tokens']:.0f} | trunc {100 * h['truncation_rate']:.1f}%")
        if key != "hard":
            rc = round_cos(rr)
            print(f"{'':12s} cos(c,h) per-round mean: r1-16 {mean(rc[:16]):+.4f} r17-64 {mean(rc[16:64]):+.4f} "
                  f"r65-96 {mean(rc[64:96]):+.4f} r97-128 {mean(rc[96:]):+.4f} | whole run {cummean(step_series(rr, lambda x: x['cos_comp_hard'])[1])[-1]:+.4f}")
            for setk in ("hard_heldout", "hard_train"):
                print(f"{'':12s} {setk} paired vs Hard only:",
                      " ".join(f"r{r} {d:+.1f} [{lo:+.1f},{hi:+.1f}]" for r in ER[1:]
                               for d, lo, hi in [paired_boot(ev[key][r], ev["hard"][r], setk)]))
            if key.endswith("-cap"):
                unc = key[:-4]
                for setk in ("hard_heldout", "hard_train", "math500"):
                    print(f"{'':12s} {setk} paired vs uncapped {unc}:",
                          " ".join(f"r{r} {d:+.1f} [{lo:+.1f},{hi:+.1f}]" for r in ER[1:]
                                   for d, lo, hi in [paired_boot(ev[key][r], ev[unc][r], setk)]))
            for k in ((key, key[:-4]) if key.endswith("-cap") else ()):
                for lo_r, hi_r in ((0, 32), (32, 64), (64, 128)):
                    sts = [x for r in rows[k][lo_r:hi_r] for x in r["steps"]]
                    both = [share(x) for x in sts if x["norm_comp"] > 0 and x["norm_hard"] > 0]
                    nzz = [x for x in sts if x["grad_norm_preclip"] > 0]
                    print(f"{'':12s} {k:14s} r{lo_r + 1}-{hi_r}: share all {mean([share(x) for x in sts]):.1f}% | both-grad "
                          f"{mean(both):.1f}% (n={len(both)}) | clipped {100 * sum(x['grad_norm_preclip'] > 1 for x in nzz) / len(nzz):.0f}%"
                          f" | hard-grad steps {sum(x['norm_hard'] > 0 for x in sts)}/{len(sts)}")
            c8 = roll([r["comp_success"] for r in rr])
            print(f"{'':12s} companion 8-round >= 80% first at r{next(rd for rd, v in zip(R, c8) if v >= 0.8)}; "
                  f"stall rounds {spans(stall_rounds(rr))}")
bh = base["sets"]["hard_heldout"]
print(f"\nbase held-out: p@1 {100 * bh['pass@k']['1']:.1f} p@16 {100 * bh['pass@k']['16']:.1f} | within budget "
      f"{[round(100 * bh['success_within_tokens'][b], 1) for b in ('1024', '2048', '4096', '8192')]} | tokens/correct "
      f"{bh['tokens_per_correct']:.0f} | MATH-500 {100 * base['sets']['math500']['pass@k']['1']:.1f}")
for key in CB:
    print(f"cos by hard correct (rounds {BUCKET_FROM}-128, both seeds) {key}:",
          " | ".join(f"{b[0]}-{b[1]}: {mean(CB[key][b]):+.4f} [{boot_ci(CB[key][b])[0]:+.4f},{boot_ci(CB[key][b])[1]:+.4f}] n={len(CB[key][b])}" for b in BUCKETS))
rows1 = SEEDS[1][0]
print("seed-1 mean |u_hard|:", {k: f"{mean([st['update']['norm_u_hard'] for r in rows1[k] for st in r['steps']]):.2e}" for k, *_ in RUNS})
