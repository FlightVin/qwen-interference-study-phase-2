"""Companion share of the gradient WITH the cross term (owner 2026-12-01):
    share = |g_c|^2 / |g_c + g_h|^2 = |g_c|^2 / (|g_c|^2 + |g_h|^2 + 2 |g_c| |g_h| cos(g_c, g_h)).
The midterm panel (d) used |g_c|^2 / (|g_c|^2 + |g_h|^2), which leaves out the cross term.
|g_c + g_h| is the logged grad_norm_preclip (it matches the formula to ~1e-7 on every step).
Same averaging as panel (d): per step -> mean of the 4 steps of a round -> 8-round running mean.
A step with no hard gradient counts 100%, a step with no companion gradient 0%, a step with neither is skipped.
With a negative cosine the share can pass 100%; it and the hard share do not add to 100% (the rest is the cross term).
Usage: plot_share_cos.py <seed-0 dir> <seed-1 dir> <out.png>
Each dir holds related/ unrelated/ related-cap/ unrelated-cap/ with rounds.jsonl (missing runs are skipped)."""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

D0, D1, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
# Same colours as plot_report_figs.py: hue = companion set; dotted + hollow = companion gradient capped at 0.5.
RUNS = [("related", "+ Related", "#2a78d6", None), ("unrelated", "+ Unrelated", "#eb6834", None),
        ("related-cap", "+ Related, cap 0.5", "#2a78d6", (1.4, 1.1)),
        ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", (1.4, 1.1))]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
                     "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK2, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": 0.5, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "legend.fontsize": 7, "lines.linewidth": 1.3,
                     "figure.facecolor": "white", "axes.facecolor": "white"})


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


def share_old(s):
    c, h = s["norm_comp"] ** 2, s["norm_hard"] ** 2
    return 100 * c / (c + h) if c + h > 0 else None


def share_cos(s):
    if s["norm_comp"] > 0 and s["norm_hard"] == 0:
        return 100.0   # exact; the separately computed norms differ by up to ~1e-4 relative (rounding)
    t = s["grad_norm_preclip"] ** 2
    return 100 * s["norm_comp"] ** 2 / t if t > 0 else None


def both(s):
    return s["norm_comp"] > 0 and s["norm_hard"] > 0


data = {}
for si, D in enumerate((D0, D1)):
    for key, *_ in RUNS:
        p = f"{D}/{key}/rounds.jsonl"
        if os.path.exists(p):
            data[key, si] = [json.loads(l) for l in open(p) if l.strip()]


def per_round(rows, f, only_both=False):
    return [mean([f(s) for s in r["steps"] if not only_both or both(s)]) for r in rows]


PANELS = [("(a) Companion share $|g_c|^2 / |g_c + g_h|^2$, all steps (as panel (d))", lambda rows: per_round(rows, share_cos), (0, 105)),
          ("(b) Same, only steps where both groups have a gradient", lambda rows: per_round(rows, share_cos, True), (0, 105)),
          ("(c) Effect of the cos term: (a) minus the midterm panel (d) value, percentage points",
           lambda rows: [None if a is None or b is None else a - b
                         for a, b in zip(per_round(rows, share_cos), per_round(rows, share_old))], None)]
fig = plt.figure(figsize=(6.5, 5.6))
gs = fig.add_gridspec(len(PANELS), 2, left=0.085, right=0.99, top=0.885, bottom=0.07, hspace=0.75, wspace=0.07)
for i, (title, f, ylim) in enumerate(PANELS):
    a0 = fig.add_subplot(gs[i, 0])
    a1 = fig.add_subplot(gs[i, 1], sharey=a0)
    for si, a in enumerate((a0, a1)):
        for key, lab, col, dash in RUNS:
            if (key, si) not in data:
                continue
            y = roll(f(data[key, si]))
            pts = [(x, v) for x, v in zip(range(1, len(y) + 1), y) if v is not None]
            a.plot([p[0] for p in pts], [p[1] for p in pts], color=col, label=lab, **({"dashes": dash} if dash else {}))
        a.axhline(50 if ylim else 0, color=BASE, linewidth=0.8)
        a.set(xticks=[0, 32, 64, 96, 128], xlabel="round" if i == len(PANELS) - 1 else None)
        if ylim:
            a.set_ylim(*ylim)
        a.set_title(f"seed {si}", fontsize=6.5, pad=2)
    a1.tick_params(labelleft=False)
    a0.set_ylabel("%" if ylim else "points")
    pa, pb = a0.get_position(), a1.get_position()
    fig.text(pa.x0 - 0.06, pa.y1 + 0.035, title, ha="left", fontsize=7.5, fontweight="bold", color=INK)
h = [plt.Line2D([], [], color=c, label=l, **({"dashes": d} if d else {})) for k, l, c, d in RUNS
     if any(key == k for key, _ in data)]
fig.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=len(h), handlelength=2.4, columnspacing=1.6)
fig.savefig(OUT, dpi=300)
print("wrote", OUT)

# Numbers: 32-round block means of the per-round values (before the running mean), old vs with the cos term.
B = ((0, 32), (32, 64), (64, 96), (96, 128))
for key, *_ in RUNS:
    for si in (0, 1):
        if (key, si) not in data:
            continue
        rows = data[key, si]
        st = [s for r in rows for s in r["steps"]]
        over = sum(1 for s in st if both(s) and share_cos(s) > 100)
        for name, fo, fc, ob in (("all steps ", share_old, share_cos, False), ("both-grad ", share_old, share_cos, True)):
            o, c = per_round(rows, fo, ob), per_round(rows, fc, ob)
            print(f"{key:14s} s{si} {name} old " + " / ".join(f"{mean(o[a:b]):5.1f}" for a, b in B)
                  + " | with cos " + " / ".join(f"{mean(c[a:b]):5.1f}" for a, b in B)
                  + (f" | both-gradient steps over 100%: {over}/{len(st)}" if not ob else ""))
