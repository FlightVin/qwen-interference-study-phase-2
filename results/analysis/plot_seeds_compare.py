"""Seed 0 and seed 1 side by side for every panel (Hard only, + Related, + Unrelated, + Conflicting), 128 rounds.
Usage: plot_seeds_compare.py <seed-0 dir> <seed-1 dir> <out.png> [runs, default hard,related,unrelated,conflicting] [label suffix]
Each dir holds hard/ related/ unrelated/ conflicting/ with rounds.jsonl, run.json and eval_r*.json;
<seed-0 dir>/hard/eval_r000.json is the shared base evaluation (one base run, used for both seeds)."""
import json
import random
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

D0, D1, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
KEEP = sys.argv[4].split(",") if len(sys.argv) > 4 else None   # subset of run keys; colours stay fixed per run
INK, INK2, MUTED, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
# Palette checked 2026-11-17 (OKLab x100, all pairs): normal 24.0, protan 12.6, deutan 9.2, tritan 9.6.
# Aqua contrast is 2.7:1, so every series also has its own marker, and the headline panels are direct-labelled.
RUNS = [("hard", "Hard only", "#3d3c39", "o", (5, 2.5)),
        ("related", "+ Related", "#2a78d6", "s", None),
        ("unrelated", "+ Unrelated", "#eb6834", "^", None),
        ("conflicting", "+ Conflicting", "#1baf7a", "D", None),
        # Companion-gradient cap runs (owner 2026-12-01, A10), only when named in [runs]: same hue as the uncapped
        # setup (hue = companion set), dotted line and hollow markers (= companion gradient capped at |g_c| <= 0.5).
        ("related-cap", "+ Related, cap 0.5", "#2a78d6", "s", (1.4, 1.1)),
        ("unrelated-cap", "+ Unrelated, cap 0.5", "#eb6834", "^", (1.4, 1.1))]
# Optional suffix for the companion-run labels, for a figure whose related/ and unrelated/ folders hold other runs
# (for example the capped runs, drawn in the midterm style).
SUFFIX = sys.argv[5] if len(sys.argv) > 5 else ""
RUNS = [(k, lab + (SUFFIX if k != "hard" else ""), *rest) for k, lab, *rest in RUNS]
if KEEP:
    RUNS = [r for r in RUNS if r[0] in KEEP]
else:
    RUNS = [r for r in RUNS if not r[0].endswith("-cap")]
assert RUNS[0][0] == "hard", "Hard only must be kept: panels use RUNS[1:] for companion runs"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlesize": 9.5, "axes.titleweight": "bold",
                     "axes.titlecolor": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
                     "legend.fontsize": 8, "lines.linewidth": 2, "figure.facecolor": SURF, "axes.facecolor": SURF})

base = json.load(open(f"{D0}/hard/eval_r000.json"))


def load(D):
    rows, ev, l0 = {}, {}, {}
    for key, *_ in RUNS:
        rows[key] = [json.loads(l) for l in open(f"{D}/{key}/rounds.jsonl") if l.strip()]
        assert [r["round"] for r in rows[key]] == list(range(1, 129)), (D, key)
        ev[key] = {0: base, **{r: json.load(open(f"{D}/{key}/eval_r{r:03d}.json")) for r in (32, 64, 96, 128)}}
        l0[key] = json.load(open(f"{D}/{key}/run.json"))["likelihood_r0"]
    return rows, ev, l0


ER = [0, 32, 64, 96, 128]
HINT = dict(boxstyle="round,pad=0.25", facecolor=SURF, edgecolor=GRID, alpha=0.9)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def roll(xs, w=8):
    return [mean(xs[max(0, i - w + 1):i + 1]) for i in range(len(xs))]


def boot_ci(vals, n=2000, seed=0):
    rng = random.Random(seed)
    ms = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def style(key):
    _, lab, col, mk, dash = next(r for r in RUNS if r[0] == key)
    kw = dict(color=col, label=lab, solid_capstyle="round")
    if dash:
        kw["dashes"] = dash
    if key.endswith("-cap"):
        kw["markerfacecolor"] = SURF
    return kw, mk


def mec(key):
    """Marker edge: the surface colour (a ring) for filled markers; the series colour for hollow (capped) ones."""
    return next(r[2] for r in RUNS if r[0] == key) if key.endswith("-cap") else SURF


def line(ax, x, y, key, markers=False, **extra):
    pts = [(a, b) for a, b in zip(x, y) if b is not None]
    if not pts:
        return
    kw, mk = style(key)
    if markers:
        kw.update(marker=mk, markersize=5.5, markeredgecolor=mec(key), markeredgewidth=1.2)
    kw.update(extra)
    ax.plot([p[0] for p in pts], [p[1] for p in pts], **kw)


def direct_labels(ax, ends, fmt, gap_frac=0.075):
    """Label the last point of each series in ink (not series colour); push labels apart vertically."""
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * gap_frac
    ends = sorted(ends, key=lambda e: e[1])
    ys = []
    for _, y, _ in ends:
        ys.append(max(y, ys[-1] + gap) if ys else y)
    for (x, y, lab), yl in zip(ends, ys):
        ax.annotate(f"{lab} {fmt(y)}", (x, y), xytext=(x + 5, yl), textcoords="data", va="center", fontsize=7.5,
                    color=INK2, annotation_clip=False)


def per_round(key, f):
    return [f(r) for r in ROWS[key]]


def step_mean(key, f):
    return per_round(key, lambda r: mean([f(s) for s in r["steps"]]))



CUM_FIT_FROM = 8   # running-mean row: y-axis fitted to rounds >= 8 (earlier values are a few noisy steps)
EMA_BETA = 0.9   # per optimizer step; the same constant as Adam's beta1 (momentum)


def step_series(key, f):
    """One value per optimizer step; x = round - 1 + (step index + 1) / steps per round. NaN -> None."""
    xs, v = [], []
    for r in ROWS[key]:
        n = len(r["steps"])
        for i, st in enumerate(r["steps"]):
            x = f(st)
            xs.append(r["round"] - 1 + (i + 1) / n)
            v.append(None if x is None or x != x else x)
    return xs, v


def ema(v, beta=EMA_BETA):
    """Bias-corrected EMA; steps without a value (None) are skipped, not counted as zero."""
    out, m, w = [], 0.0, 0.0
    for x in v:
        if x is not None:
            m = beta * m + (1 - beta) * x
            w = beta * w + (1 - beta)
        out.append(m / w if w > 0 else None)
    return out


def cummean(v):
    """Mean of all values from the first step to this step."""
    out, tot, n = [], 0.0, 0
    for x in v:
        if x is not None:
            tot += x
            n += 1
        out.append(tot / n if n else None)
    return out


SHOW_HINTS = True


def hint(a, txt):
    if SHOW_HINTS:
        a.text(0.02, 0.04, txt, transform=a.transAxes, fontsize=7.5, color=INK2, bbox=HINT)


def draw(A):
    R = list(range(1, 129))

    # ---------- row 1: evaluation accuracy across training ----------
    for i, (setk, title, ylim) in enumerate((("hard_heldout", "Hard held-out pass@1 (32 problems)", (0, 0.25)),
                                             ("hard_train", "Hard train pass@1 (32 problems)", (0, 0.5)),
                                             ("math500", "MATH-500 pass@1 (100 problems)", (0.55, 0.92)))):
        a = A[i]
        ends = []
        for j, (key, lab, *_) in enumerate(RUNS):
            y = [EV[key][r]["sets"][setk]["pass@k"]["1"] for r in ER]
            ci = [boot_ci([it["n_correct"] / it["n_attempts"] for it in EV[key][r]["sets"][setk]["items"].values()]) for r in ER]
            xj = [r + (j - (len(RUNS) - 1) / 2) * 1.6 for r in ER]
            kw, mk = style(key)
            a.errorbar(xj, y, yerr=[[v - c[0] for v, c in zip(y, ci)], [c[1] - v for v, c in zip(y, ci)]], marker=mk,
                       markersize=5.5, markeredgecolor=mec(key), markeredgewidth=1.2, capsize=2.5, elinewidth=1, linewidth=2,
                       **{k: v for k, v in kw.items() if k != "solid_capstyle"})
            ends.append((xj[-1], y[-1], lab.replace("+ ", "").replace(SUFFIX, "")))
        a.set(title=title, xlabel="round (0 = base model)", ylabel="pass@1", ylim=ylim, xticks=ER, xlim=(-6, 190))
        direct_labels(a, ends, lambda v: f"{100 * v:.1f}%")

    a = A[3]
    for key, *_ in RUNS:
        line(a, ER, [EV[key][r]["sets"]["hard_heldout"]["pass@k"]["16"] for r in ER], key, markers=True)
    a.set(title="Hard held-out pass@16 (solved at least once in 16)", xlabel="round (0 = base model)", ylabel="pass@16",
          xticks=ER, ylim=(0, 0.8))

    a = A[4]
    for key, *_ in RUNS:
        line(a, ER, [EV[key][r]["sets"]["math500"]["pass^k"]["4"] for r in ER], key, markers=True)
    a.set(title="MATH-500 pass^4 (all 4 attempts correct)", xlabel="round (0 = base model)", ylabel="pass^4", xticks=ER, ylim=(0.4, 0.85))


    # ---------- row 2: k-curves at round 128 ----------
    def kcurve(a, setk, kind, title, ylim, ks_label):
        def vals(ev):
            s = ev["sets"][setk]
            if kind == "pass@k":
                ks = sorted(int(k) for k in s["pass@k"])
                return ks, [s["pass@k"][str(k)] for k in ks]
            ks = [1] + sorted(int(k) for k in s["pass^k"])
            return ks, [s["pass@k"]["1"]] + [s["pass^k"][str(k)] for k in ks[1:]]
        ks, yb = vals(base)
        a.plot(ks, yb, color=MUTED, linestyle=":", linewidth=1.6, label="Base model")
        for key, *_ in RUNS:
            ks, y = vals(EV[key][128])
            line(a, ks, y, key, markers=True)
        a.set_xscale("log", base=2)
        a.set(title=title, xlabel="k (attempts)", ylabel=kind, ylim=ylim, xticks=ks)
        a.set_xticklabels([str(k) for k in ks])
        a.minorticks_off()


    kcurve(A[5], "hard_heldout", "pass@k", "Held-out pass@k at round 128 (any of k correct)", (0, 0.8), None)
    kcurve(A[6], "hard_train", "pass@k", "Train pass@k at round 128", (0, 0.8), None)
    kcurve(A[7], "hard_heldout", "pass^k", "Held-out pass^k at round 128 (all k correct)", (0, 0.16), None)
    kcurve(A[8], "hard_train", "pass^k", "Train pass^k at round 128", (0, 0.4), None)

    a = A[9]
    LAD = [("pass^k", "4", "pass^4"), ("pass^k", "2", "pass^2"), ("pass@k", "1", "pass@1"), ("pass@k", "4", "pass@4")]
    xs = list(range(len(LAD)))
    a.plot(xs, [base["sets"]["math500"][m][k] for m, k, _ in LAD], color=MUTED, linestyle=":", linewidth=1.6, label="Base model")
    for key, *_ in RUNS:
        line(a, xs, [EV[key][128]["sets"]["math500"][m][k] for m, k, _ in LAD], key, markers=True)
    a.set(title="MATH-500 at round 128, strict to lenient", ylabel="fraction of problems", xticks=xs, ylim=(0.5, 1.0))
    a.set_xticklabels([t for *_, t in LAD])

    # ---------- row 3: efficiency ----------
    for a, setk, title, ylim in ((A[10], "hard_heldout", "Held-out: correct within a token budget, round 128", (0, 0.16)),
                                 (A[11], "hard_train", "Train: correct within a token budget, round 128", (0, 0.4))):
        sw = base["sets"][setk]["success_within_tokens"]
        bs = sorted(int(b) for b in sw)
        a.plot(bs, [sw[str(b)] for b in bs], color=MUTED, linestyle=":", linewidth=1.6, label="Base model")
        for key, *_ in RUNS:
            sw = EV[key][128]["sets"][setk]["success_within_tokens"]
            line(a, bs, [sw[str(b)] for b in bs], key, markers=True)
        a.set_xscale("log", base=2)
        a.set(title=title, xlabel="tokens allowed per attempt", ylabel="fraction of attempts correct", xticks=bs, ylim=ylim)
        a.set_xticklabels(["1k", "2k", "4k", "8k"])
        a.minorticks_off()

    a = A[12]
    for key, *_ in RUNS:
        line(a, ER, [EV[key][r]["sets"]["hard_heldout"]["mean_tokens"] for r in ER], key, markers=True)
    a.set(title="Held-out eval: mean response length", xlabel="round (0 = base model)", ylabel="tokens per attempt", xticks=ER, ylim=(0, 6500))

    a = A[13]
    for key, *_ in RUNS:
        line(a, ER, [100 * EV[key][r]["sets"]["hard_heldout"]["truncation_rate"] for r in ER], key, markers=True)
    a.set(title="Held-out eval: attempts cut at 8,192 tokens", xlabel="round (0 = base model)", ylabel="% of attempts", xticks=ER, ylim=(0, 40))

    a = A[14]
    for key, *_ in RUNS:
        line(a, ER, [EV[key][r]["sets"]["hard_train"]["tokens_per_correct"] for r in ER], key, markers=True)
    a.set_yscale("log")
    a.set(title="Train eval: tokens spent per correct answer", xlabel="round (0 = base model)", ylabel="tokens (log scale)", xticks=ER)
    a.minorticks_off()
    a.set_yticks([1e4, 2e4, 5e4, 1e5, 2e5])
    a.set_yticklabels(["10k", "20k", "50k", "100k", "200k"])

    # ---------- row 4: training ----------
    hard_groups = lambda r: [g for g in r["groups"] if g["key"].startswith("h")]
    a = A[15]
    for key, *_ in RUNS:
        line(a, R, roll(per_round(key, lambda r: r["hard_success"])), key)
    a.set(title="Training success on hard problems", xlabel="round", ylabel="fraction correct (64 attempts/round)", ylim=(0, 0.5))

    a = A[16]
    for key, *_ in RUNS[1:]:
        line(a, R, roll(per_round(key, lambda r: r["comp_success"])), key)
    a.set(title="Training success on companions", xlabel="round", ylabel="fraction correct (64 attempts/round)", ylim=(0, 1.02))
    hint(a, "Hard only has no companions")

    a = A[17]
    for key, *_ in RUNS:
        line(a, R, roll(per_round(key, lambda r: mean([g["tok_mean"] for g in hard_groups(r)]))), key)
    a.set(title="Training: response length on hard problems", xlabel="round", ylabel="tokens per attempt", ylim=(0, 6500))

    a = A[18]
    for key, *_ in RUNS:
        line(a, R, roll(per_round(key, lambda r: 100 * sum(g["truncated"] for g in hard_groups(r)) / sum(g["n"] for g in hard_groups(r)))), key)
    a.set(title="Training: hard attempts cut at 8,192 tokens", xlabel="round", ylabel="% of attempts", ylim=(0, 45))

    a = A[19]
    a.axhline(0, color=BASE, linewidth=1)
    for key, *_ in RUNS:
        l0 = L0[key]
        line(a, R, per_round(key, lambda r: mean([r["likelihood"][k] - l0[k] for k in r["likelihood"] if k in l0])), key)
    a.set(title="Likelihood of stored correct hard solutions", xlabel="round", ylabel="mean token log-prob, change vs base")
    hint(a, "lower = moved away from the base model's\ncorrect solutions")

    # ---------- rows 5-7: gradients; the same per-step values, three kinds of averaging ----------
    def share(s):
        c, h = s["norm_comp"] ** 2, s["norm_hard"] ** 2
        return 100 * c / (c + h) if c + h > 0 else None

    GRAD = [("cos(companion gradient, hard gradient)", lambda s: s["cos_comp_hard"], True, "cosine",
             "< 0: the two gradients pull in opposite directions"),
            ("cos(companion gradient, d_H)", lambda s: s["cos_comp_H"], True, "cosine",
             "> 0: a plain gradient step lowers the likelihood\nof the stored correct hard solutions"),
            ("cos(hard gradient, d_H)", lambda s: s["cos_hard_H"], False, "cosine",
             "< 0: a plain gradient step raises that likelihood"),
            ("cos(companion gradient, d_H) after Adam scaling", lambda s: (s["adam"] or {}).get("cos_comp_H"), True, "cosine",
             "per-weight 1/sqrt(v) scaling, no momentum"),
            ("Companion share of gradient size", share, True, "|g_c|^2 / (|g_c|^2 + |g_h|^2), %", None)]
    for m, mode in enumerate(("roll", "ema", "cum")):
        for p, (title, f, comp_only, ylab, txt) in enumerate(GRAD):
            a = A[20 + 5 * m + p]
            if ylab == "cosine":
                a.axhline(0, color=BASE, linewidth=1)
            late = [0.0]   # running-mean values from round CUM_FIT_FROM on; they set that row's y-axis
            for key, *_ in (RUNS[1:] if comp_only else RUNS):
                if mode == "roll":
                    line(a, R, roll(step_mean(key, f)), key)
                else:
                    xs, v = step_series(key, f)
                    y = ema(v) if mode == "ema" else cummean(v)
                    line(a, xs, y, key)
                    late += [b for x, b in zip(xs, y) if b is not None and x >= CUM_FIT_FROM]
            a.set(title=title, xlabel="round", ylabel=ylab)
            if ylab != "cosine":
                a.set_ylim(0, 100)
            elif mode == "cum":
                lo, hi = min(late), max(late)
                pad = 0.15 * (hi - lo)
                a.set_ylim(lo - pad, hi + pad)
            if txt and m == 0:
                hint(a, txt)


H = 31.5   # figure height, inches; vertical offsets below are given in inches / H
fig = plt.figure(figsize=(44, H))
outer = fig.add_gridspec(7, 5, left=0.03, right=0.988, top=1 - 2.8 / H, bottom=0.8 / H, wspace=0.16, hspace=0.75)
A0, A1 = [], []
for i in range(35):
    inner = outer[i // 5, i % 5].subgridspec(1, 2, wspace=0.1)
    A0.append(fig.add_subplot(inner[0]))
    A1.append(fig.add_subplot(inner[1]))
for A, D, hints in ((A0, D0, True), (A1, D1, False)):
    ROWS, EV, L0 = load(D)
    SHOW_HINTS = hints
    draw(A)

for i, (a, b) in enumerate(zip(A0, A1)):
    lo = min(a.get_ylim()[0], b.get_ylim()[0])
    hi = max(a.get_ylim()[1], b.get_ylim()[1])
    a.set_ylim(lo, hi)
    b.set_ylim(lo, hi)
    b.set_yticks(a.get_yticks())
    b.set_ylim(lo, hi)
    b.tick_params(labelleft=False)
    b.set_ylabel("")
    title = a.get_title()
    a.set_title("seed 0", fontsize=9, fontweight="normal", color=INK2, pad=4)
    b.set_title("seed 1", fontsize=9, fontweight="normal", color=INK2, pad=4)
    pa, pb = a.get_position(), b.get_position()
    fig.text((pa.x0 + pb.x1) / 2, pa.y1 + 0.43 / H, title, ha="center", fontsize=10.5, fontweight="bold", color=INK)

# ---------- headings, legend ----------
for row, txt in enumerate(("EVALUATION ACCURACY DURING TRAINING (bars: 95% interval over problems)", "PASS@K AND PASS^K AT ROUND 128 (dotted = base model)",
                           "EFFICIENCY", "TRAINING ROLLOUTS (8-round running mean)",
                           "GRADIENTS, before clipping: 8-round running mean (mean of the 4 optimizer steps per round, then 8 rounds)",
                           f"GRADIENTS: exponential moving average over optimizer steps (beta = {EMA_BETA}, as Adam's momentum; bias-corrected)",
                           f"GRADIENTS: running mean since round 1 (average of all optimizer steps so far; y-axis fitted to rounds {CUM_FIT_FROM}-128, earlier values can be off-scale)")):
    pos = A0[row * 5].get_position()
    fig.text(0.03, pos.y1 + 0.9 / H, txt, fontsize=10.5, fontweight="bold", color=INK2, ha="left")
handles = [plt.Line2D([], [], **{k: v for k, v in style(k_)[0].items() if k != "solid_capstyle"}, marker=style(k_)[1],
                      markersize=6, markeredgecolor=mec(k_)) for k_, *_ in RUNS]
handles.append(plt.Line2D([], [], color=MUTED, linestyle=":", linewidth=1.6, label="Base model"))
fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.988, 1 - 0.22 / H), ncol=min(len(handles), 6), fontsize=10, frameon=False)
NCAP = sum(k.endswith("-cap") for k, *_ in RUNS)
NWORD = {1: "one", 2: "two", 3: "three", 4: "four"}
fig.suptitle(f"Seed 0 and seed 1: {NWORD[len(RUNS) - NCAP]} setups" + (f" and {NWORD[NCAP]} companion-capped run{'s' * (NCAP > 1)} (|g_c| <= 0.5)" if NCAP else "")
             + " compared after 128 rounds" + (f" (companion runs: {SUFFIX.lstrip(', ')})" if SUFFIX else ""), x=0.03, y=1 - 0.34 / H, ha="left", fontsize=16, fontweight="bold", color=INK)
fig.text(0.03, 1 - 0.86 / H, "Each panel pair: seed 0 left, seed 1 right, same y-axis. "
         "Qwen3-1.7B, non-thinking. Per round: 4 hard + 4 companion groups of 16 attempts, 4 optimizer steps. "
         "Evaluation: 16 attempts per problem at rounds 0, 32, 64, 96, 128; round 0 is one base-model evaluation, shared by both seeds.\n"
         "d_H = direction that raises the likelihood of the stored correct hard solutions (recomputed every 5 rounds). "
         "Gradients are loss gradients, so a plain step moves along minus the gradient.",
         ha="left", va="top", color=INK2, fontsize=9.5)
fig.savefig(OUT, dpi=100)
print("wrote", OUT)
