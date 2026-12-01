"""Split the companion-share curve into its parts (owner request 2026-12-01).

Usage: plot_share_split.py <logs-dir> <out.png>
<logs-dir> holds <run>-s<seed>/rounds.jsonl for run in RUNS (missing runs are skipped,
so the planned capped run "unrelated-cap" appears once its logs exist).

Rows, each an 8-round rolling mean of the per-round value:
 (a) companion share of |g|^2 over all steps (the midterm report curve, fig_cd d)
 (b) companion share of |g|^2 on steps where both groups have a gradient
 (c) % of steps where the hard group has a gradient
 (d) % of steps where the companion group has a gradient
 (e) % of steps where the total gradient norm was clipped (pre-clip norm > 1.0)
Prints the 32-round means of every row."""
import json, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

D, OUT = sys.argv[1], sys.argv[2]
RUNS = [("hard", "Hard only", "#3d3c39", (5, 2.5)),
        ("related", "+ Related", "#2a78d6", None),
        ("unrelated", "+ Unrelated", "#eb6834", None),
        # Companion-gradient cap runs (owner 2026-12-01, A10): same hue as the uncapped setup, dotted line.
        ("related-cap", "+ Related, cap 0.5", "#2a78d6", (1.4, 1.1)),
        ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", (1.4, 1.1))]
SEEDS = (0, 1)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


def per_step(x):
    c, h = (x.get("norm_comp") or 0) ** 2, (x.get("norm_hard") or 0) ** 2
    return {"share_all": 100 * c / (c + h) if c + h > 0 else None,
            "share_both": 100 * c / (c + h) if c > 0 and h > 0 else None,
            "hard_grad": 100.0 * (h > 0),
            "comp_grad": 100.0 * (c > 0),
            "clipped": 100.0 * ((x.get("grad_norm_preclip") or 0) > 1.0)}


ROWS = [("share_all", "(a) Companion share of $|g|^2$, all steps (report curve)", True),
        ("share_both", "(b) Companion share of $|g|^2$, steps where both groups have a gradient", True),
        ("hard_grad", "(c) Steps where the hard group has a gradient", False),
        ("comp_grad", "(d) Steps where the companion group has a gradient", True),
        ("clipped", "(e) Steps clipped (total norm > 1.0)", False)]

data = {}
for key, *_ in RUNS:
    for s in SEEDS:
        p = f"{D}/{key}-s{s}/rounds.jsonl"
        if os.path.exists(p):
            rows = [json.loads(l) for l in open(p) if l.strip()]
            data[key, s] = [{m: mean([per_step(x)[m] for x in r["steps"]]) for m, *_ in ROWS} for r in rows]

plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
fig = plt.figure(figsize=(9, 13), layout="constrained")
subs = fig.subfigures(len(ROWS), 1, hspace=0.02)
axes = [sf.subplots(1, 2, sharey=True) for sf in subs]
for i, (m, title, comp_only) in enumerate(ROWS):
    subs[i].suptitle(title, x=0.01, ha="left", fontsize=10, fontweight="bold")
    for j, s in enumerate(SEEDS):
        a = axes[i][j]
        for key, label, color, dash in RUNS:
            if (key, s) not in data or (comp_only and key == "hard"):
                continue
            v = [r[m] for r in data[key, s]]
            a.plot(range(1, len(v) + 1), roll(v), color=color, linewidth=1.8, label=label,
                   **({"dashes": dash} if dash else {}))
        if m.startswith("share"):
            a.axhline(50, color="#b5b3ad", linewidth=0.8)
        a.set(ylim=(0, 102), xticks=[0, 32, 64, 96, 128])
        a.grid(axis="y", color="#e6e4df", linewidth=0.6)
        a.set_title(f"seed {s}", fontsize=9, color="#555")
        if j == 0:
            a.set_ylabel("%")
        if i == len(ROWS) - 1:
            a.set_xlabel("round")
h, l = axes[2][0].get_legend_handles_labels()
fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, 0), ncol=len(h), frameon=False)
fig.savefig(OUT, dpi=160, bbox_inches="tight")

print("32-round means (rounds 1-32 / 33-64 / 65-96 / 97-128)")
for (key, s), rows in data.items():
    for m, *_ in ROWS:
        q = [mean([r[m] for r in rows[k:k + 32]]) for k in range(0, len(rows), 32)]
        print(f"{key:14s} s{s} {m:10s} " + " / ".join("  -  " if x is None else f"{x:5.1f}" for x in q))
