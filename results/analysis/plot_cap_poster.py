"""Poster figure for the companion-gradient cap (A10, A12), one panel per seed, in the style of the midterm report:
(a) hard success in training (8-round mean of hard_success; stall shading for the uncapped + Unrelated run:
    8-round companion success >= 80% while 8-round hard success < 5%), same as midterm panel (c);
(b) companion share of the squared gradient norm |g_c|^2 / (|g_c|^2 + |g_h|^2), per-step value, round mean,
    8-round mean, same as midterm panel (d).
Lines: Hard only (panel a only), + Unrelated, + Unrelated with the companion gradient capped at |g_c| <= 0.5;
with --related also + Related and + Related, cap 0.5.
Usage: plot_cap_poster.py <out.png> <seed-0 dir> <seed-1 dir> [<seed-2 dir> ...] [--related]
Seeds are numbered in the order given. Each dir holds hard/ unrelated/ unrelated-cap/ (and related/ related-cap/) with rounds.jsonl."""
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = sys.argv[1]
DIRS = [a for a in sys.argv[2:] if not a.startswith("--")]
WITH_RELATED = "--related" in sys.argv[2:]
INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
RUNS = [("hard", "Hard only", "#3d3c39", (5, 2.5))]
if WITH_RELATED:
    RUNS += [("related", "+ Related", "#2a78d6", None), ("related-cap", "+ Related, cap 0.5", "#2a78d6", (1.4, 1.1))]
RUNS += [("unrelated", "+ Unrelated", "#eb6834", None), ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", (1.4, 1.1))]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
                     "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK2, "axes.grid": True,
                     "grid.color": GRID, "grid.linewidth": 0.5, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "legend.fontsize": 7, "lines.linewidth": 1.3,
                     "figure.facecolor": "white", "axes.facecolor": "white", "xtick.major.size": 2,
                     "ytick.major.size": 2})
R = list(range(1, 129))


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


def spans(rounds):
    out = []
    for rd in rounds:
        if out and rd == out[-1][1] + 1:
            out[-1][1] = rd
        else:
            out.append([rd, rd])
    return out


def share(st):
    c, h = st["norm_comp"] ** 2, st["norm_hard"] ** 2
    return 100 * c / (c + h) if c + h > 0 else None


def load(D):
    rows = {}
    for key, *_ in RUNS:
        rows[key] = [json.loads(l) for l in open(f"{D}/{key}/rounds.jsonl") if l.strip()]
        assert [r["round"] for r in rows[key]] == R, (D, key)
    return rows


def draw(a, x, y, key):
    _, lab, col, dash = next(r for r in RUNS if r[0] == key)
    pts = [(p, q) for p, q in zip(x, y) if q is not None]
    a.plot([p[0] for p in pts], [p[1] for p in pts], color=col, label=lab, **({"dashes": dash} if dash else {}))


fig = plt.figure(figsize=(6.5, 1.75))
outer = fig.add_gridspec(1, 2, left=0.065, right=0.982, top=0.68, bottom=0.21, wspace=0.17)
DATA = [load(D) for D in DIRS]
for p, (title, ylabel) in enumerate((("(a) Training success on hard problems", "hard success in training (%)"),
                                     ("(b) Companion share of the gradient", "companion share of $|g|^2$ (%)"))):
    inner = outer[p].subgridspec(1, len(DATA), wspace=0.07)
    axs = [fig.add_subplot(inner[0])]
    axs += [fig.add_subplot(inner[i], sharey=axs[0]) for i in range(1, len(DATA))]
    a0, a1 = axs[0], axs[-1]
    for s, a in enumerate(axs):
        rows = DATA[s]
        if p == 0:
            c8 = roll([r["comp_success"] for r in rows["unrelated"]])
            h8 = roll([r["hard_success"] for r in rows["unrelated"]])
            sp = spans([rd for rd, c, h in zip(R, c8, h8) if c >= 0.8 and h < 0.05])
            for x0, x1 in sp:
                a.axvspan(x0 - 0.5, x1 + 0.5, color="#eb6834", alpha=0.18, linewidth=0)
            if sum(x1 - x0 + 1 for x0, x1 in sp) >= 3:
                a.text((sp[0][0] + sp[-1][1]) / 2, 40, "stall", ha="center", fontsize=6, color=INK2)
            for key, *_ in RUNS:
                draw(a, R, [100 * v for v in roll([r["hard_success"] for r in rows[key]])], key)
            a.set(ylim=(0, 45))
        else:
            for key, *_ in RUNS[1:]:
                draw(a, R, roll([mean([share(st) for st in r["steps"]]) for r in rows[key]]), key)
            a.axhline(50, color=BASE, linewidth=0.8)
            a.set(ylim=(0, 100))
        a.set(xlabel="round", xticks=[0, 32, 64, 96, 128] if len(DATA) <= 2 else [0, 64, 128])
        a.set_title(f"seed {s}", fontsize=6.5, pad=2)
    a0.set_ylabel(ylabel)
    for a in axs[1:]:
        a.tick_params(labelleft=False)
    pa, pb = a0.get_position(), a1.get_position()
    fig.text((pa.x0 + pb.x1) / 2, pa.y1 + 0.11, title, ha="center", fontsize=7.5, fontweight="bold", color=INK)
h = [plt.Line2D([], [], color=c, label=l, **({"dashes": d} if d else {})) for _, l, c, d in RUNS]
fig.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, 1.01), ncol=len(h), handlelength=2.6, columnspacing=1.8)
fig.savefig(OUT, dpi=300)
print("wrote", OUT)
