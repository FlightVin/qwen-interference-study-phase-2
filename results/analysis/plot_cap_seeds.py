"""Companion-gradient cap across seeds (A10 seeds 0-1, A11 seeds 2-3; owner 2026-12-01).
Top row: pass@1 at round 128, one dot per seed, a bar at the seed mean.
Bottom row: seed-mean pass@1 at each evaluation round.
Hard only, + Related and + Unrelated have seeds 0-1 (midterm); the capped runs have seeds 0-3.
Usage: plot_cap_seeds.py <layout dir> <out.png>
<layout dir>/s<seed>/<key>/ holds rounds.jsonl, run.json and eval_r*.json for each run that exists;
<layout dir>/s0/hard/eval_r000.json is the shared base evaluation."""
import itertools
import json
import os
import random
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

L, OUT = sys.argv[1], sys.argv[2]
INK, INK2, MUTED, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
# Same colours, markers and dashes as plot_report_figs.py: hue = companion set; dotted + hollow = cap 0.5.
RUNS = [("hard", "Hard only", "#3d3c39", "o", (5, 2.5)),
        ("related", "+ Related", "#2a78d6", "s", None),
        ("related-cap", "+ Related, cap 0.5", "#2a78d6", "s", (1.4, 1.1)),
        ("unrelated", "+ Unrelated", "#eb6834", "^", None),
        ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", "^", (1.4, 1.1))]
SETS = [("hard_heldout", "Held-out hard problems"), ("hard_train", "Training hard problems"), ("math500", "MATH-500")]
SHORT = {"hard": "Hard\nonly", "related": "Rel.", "related-cap": "Rel.\ncap", "unrelated": "Unrel.",
         "unrelated-cap": "Unrel.\ncap"}
YLIM = {"hard_heldout": (0, 20), "hard_train": (0, 40), "math500": (50, 90)}
ER = [0, 32, 64, 96, 128]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7,
                     "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK, "axes.titleweight": "bold",
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5, "axes.spines.top": False,
                     "axes.spines.right": False, "legend.frameon": False, "legend.fontsize": 7, "lines.linewidth": 1.4,
                     "figure.facecolor": SURF, "axes.facecolor": SURF})

base = json.load(open(f"{L}/s0/hard/eval_r000.json"))
EV, ROWS = {}, {}   # (key, seed) -> {round: eval}, rounds
for sd in sorted(os.listdir(L)):
    s = int(sd[1:])
    for key, *_ in RUNS:
        d = f"{L}/{sd}/{key}"
        if not os.path.isdir(d):
            continue
        ROWS[key, s] = [json.loads(l) for l in open(f"{d}/rounds.jsonl") if l.strip()]
        assert [r["round"] for r in ROWS[key, s]] == list(range(1, 129)), d
        EV[key, s] = {0: base, **{r: json.load(open(f"{d}/eval_r{r:03d}.json")) for r in ER[1:]}}
SEEDS = {key: sorted(s for k, s in EV if k == key) for key, *_ in RUNS}


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def p1(key, s, setk, r=128):
    return 100 * EV[key, s][r]["sets"][setk]["pass@k"]["1"]


def style(key, markers=True):
    _, lab, col, mk, dash = next(x for x in RUNS if x[0] == key)
    kw = dict(color=col, label=lab)
    if dash:
        kw["dashes"] = dash
    if markers:
        kw.update(marker=mk, markersize=3.5, markeredgecolor=SURF, markeredgewidth=0.7)
        if key.endswith("-cap"):
            kw.update(markerfacecolor=SURF, markeredgecolor=col, markeredgewidth=0.9)
    return kw


fig = plt.figure(figsize=(6.5, 4.6))
gs = fig.add_gridspec(2, 3, left=0.075, right=0.99, top=0.84, bottom=0.075, hspace=0.78, wspace=0.25,
                      height_ratios=[1.15, 1])
for c, (setk, title) in enumerate(SETS):
    # Top: round-128 pass@1 per seed.
    a = fig.add_subplot(gs[0, c])
    for i, (key, lab, col, mk, dash) in enumerate(RUNS):
        ys = [p1(key, s, setk) for s in SEEDS[key]]
        xs = [i + (j - (len(ys) - 1) / 2) * 0.11 for j in range(len(ys))]
        kw = style(key)
        kw.pop("dashes", None)
        kw.pop("label")
        a.plot(xs, ys, linestyle="none", **{**kw, "markersize": 4.2})
        a.plot([i - 0.3, i + 0.3], [mean(ys)] * 2, color=col, linewidth=1.6, solid_capstyle="butt")
    a.set_xticks(range(len(RUNS)))
    a.set_xticklabels([f"{SHORT[k]}\nn={len(SEEDS[k])}" for k, *_ in RUNS], fontsize=5.8, color=INK2, va="top")
    a.tick_params(axis="x", length=0)
    a.grid(axis="x", visible=False)
    a.set_xlim(-0.55, len(RUNS) - 0.45)
    a.set_ylim(*YLIM[setk])
    a.set_title(f"({'abc'[c]}) {title}", loc="left", pad=4)
    if c == 0:
        a.set_ylabel("pass@1 (%)")
    # Bottom: seed-mean pass@1 per evaluation round.
    b = fig.add_subplot(gs[1, c])
    for key, *_ in RUNS:
        b.plot(ER, [mean([p1(key, s, setk, r) for s in SEEDS[key]]) for r in ER], **style(key))
    b.set(xticks=ER, xlabel="round", ylim=a.get_ylim())
    b.set_title(f"({'def'[c]}) {title}", loc="left", pad=4)
    if c == 0:
        b.set_ylabel("pass@1 (%)")
h = [plt.Line2D([], [], **style(k)) for k, *_ in RUNS]
fig.legend(handles=h, loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=len(h), handlelength=2.6, columnspacing=1.4)
fig.text(0.5, 0.94, "Cap 0.5: the companion gradient's length is limited to 0.5 before the hard group's gradient is added.",
         ha="center", fontsize=6.2, color=MUTED)
for ax_row, text in ((0, "Round 128: one dot per seed, bar = seed mean, n = number of seeds"),
                     (1, "Seed mean at each evaluation round")):
    y = gs[ax_row, 0].get_position(fig).y1 + 0.052
    fig.text(0.012, y, text, ha="left", fontsize=7, color=INK2, fontstyle="italic")
fig.savefig(OUT, dpi=300)
print("wrote", OUT)

# ---------- Numbers ----------


def perm_p(a, b):
    """One-sided exact permutation p over seeds: P(mean(A) - mean(B) >= observed) under random relabelling."""
    obs, pool, n = mean(a) - mean(b), a + b, len(a)
    diffs = [mean([pool[i] for i in idx]) - mean([pool[i] for i in range(len(pool)) if i not in idx])
             for idx in itertools.combinations(range(len(pool)), n)]
    return sum(d >= obs - 1e-9 for d in diffs) / len(diffs), len(diffs)


def item_boot(ka, kb, setk, n=4000, seed=0):
    """Difference of seed-mean pass@1 (A - B); 95% interval from resampling problems (same draw for all runs).
    Seeds stay fixed, so the interval leaves out seed-to-seed spread."""
    items = list(EV[ka, SEEDS[ka][0]][128]["sets"][setk]["items"])
    rate = {(k, s): [EV[k, s][128]["sets"][setk]["items"][i]["n_correct"] / EV[k, s][128]["sets"][setk]["items"][i]["n_attempts"]
                     for i in items] for k in (ka, kb) for s in SEEDS[k]}
    rng = random.Random(seed)

    def diff(idx):
        return 100 * (mean([mean([rate[ka, s][i] for i in idx]) for s in SEEDS[ka]])
                      - mean([mean([rate[kb, s][i] for i in idx]) for s in SEEDS[kb]]))
    ds = sorted(diff([rng.randrange(len(items)) for _ in items]) for _ in range(n))
    return diff(range(len(items))), ds[int(0.025 * n)], ds[int(0.975 * n)]


print("\n=== pass@1 at round 128 (%), per seed | seed mean [min, max]")
for setk, title in SETS:
    print(f"-- {title}")
    for key, lab, *_ in RUNS:
        v = [p1(key, s, setk) for s in SEEDS[key]]
        print(f"  {lab:22s} " + " ".join(f"s{s} {x:5.1f}" for s, x in zip(SEEDS[key], v))
              + f" | mean {mean(v):5.1f} [{min(v):.1f}, {max(v):.1f}]")
print("\n=== held-out pass@16 at round 128 (%)")
for key, lab, *_ in RUNS:
    v = [100 * EV[key, s][128]["sets"]["hard_heldout"]["pass@k"]["16"] for s in SEEDS[key]]
    print(f"  {lab:22s} " + " ".join(f"s{s} {x:5.1f}" for s, x in zip(SEEDS[key], v)) + f" | mean {mean(v):5.1f}")

print("\n=== seed-mean differences at round 128 (points): item-bootstrap 95% interval (seeds fixed) | exact seed permutation p")
for ka, kb in (("related-cap", "related"), ("unrelated-cap", "unrelated"), ("related-cap", "hard"),
               ("unrelated-cap", "hard"), ("related", "hard"), ("unrelated", "hard"), ("related-cap", "unrelated-cap")):
    for setk, title in SETS:
        d, lo, hi = item_boot(ka, kb, setk)
        pa = [p1(ka, s, setk) for s in SEEDS[ka]]
        pb = [p1(kb, s, setk) for s in SEEDS[kb]]
        pg, n = perm_p(pa, pb)
        pl, _ = perm_p(pb, pa)
        print(f"  {ka:13s} - {kb:13s} {setk:12s} {d:+5.1f} [{lo:+5.1f}, {hi:+5.1f}] | p(A>B) {pg:.3f} p(A<B) {pl:.3f} "
              f"(of {n} relabellings; {len(pa)} vs {len(pb)} seeds)")


def share(x):
    c, h = x["norm_comp"] ** 2, x["norm_hard"] ** 2
    return 100 * c / (c + h) if c + h > 0 else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


print("\n=== mechanics per run (r1-32 unless stated)")
for key, lab, *_ in RUNS:
    for s in SEEDS[key]:
        rr = ROWS[key, s]
        h8 = roll([r["hard_success"] for r in rr])
        on10 = next((rd for rd, v in zip(range(1, 129), h8) if v >= 0.10), None)
        st = [x for r in rr[:32] for x in r["steps"]]
        both = [share(x) for x in st if x["norm_comp"] > 0 and x["norm_hard"] > 0]
        nz = [x for x in st if x["grad_norm_preclip"] > 0]
        clip = 100 * sum(x["grad_norm_preclip"] > 1.0 for x in nz) / len(nz)
        cs = mean([r["comp_success"] for r in rr[96:]]) if key != "hard" else None
        e = EV[key, s][128]["sets"]["hard_heldout"]
        print(f"  {lab:22s} s{s} first round hard train success >= 10% (8-round mean): {on10} | "
              f"both-grad share {mean(both) if both else float('nan'):5.1f}% | clipped {clip:3.0f}% | "
              f"companion success r97-128 {cs if cs is None else round(cs, 2)} | held-out r128 mean tokens "
              f"{e['mean_tokens']:.0f} trunc {100 * e['truncation_rate']:.1f}%")
