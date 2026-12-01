"""Analysis of the negative-interference screen (owner 2026-11-30, A9): 8 companion sets x 32 rounds.

Prints per-run tables and writes figures to <out>/:
  fig1_cos.png      per-step cos(g_c, g_h), 4-round mean, and the EMA-direction cosine
  fig2_modules.png  mean cos(g_c, g_h) per layer, MLP and attention weights
  fig3_evals.png    train/held-out pass@1 of hard problems and companions, every round
  fig4_probe.png    Adam probe: update norm and change in correct-answer log-probability
Usage: python3 neg_analysis.py <fetched dir> <out dir>
"""

import json
import math
import os
import random
import statistics as st
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

SETS = ["code", "cruxeval", "easymath", "logic", "ifeval", "table", "mip", "measured"]
LABEL = {"code": "Code (MBPP)", "cruxeval": "Program output (CRUXEval)", "easymath": "Very easy math",
         "logic": "Logic puzzles", "ifeval": "Instruction following", "table": "Tables (HiTab)",
         "mip": "Missing premise", "measured": "Base conversion (#8)"}
INK, MUTED, GRID = "#1f2328", "#6e7781", "#e6e8eb"
BLUE, ORANGE, RED = "#2f6db5", "#d9822b", "#c0392b"
plt.rcParams.update({"font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5,
                     "ytick.labelsize": 6.5, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED,
                     "legend.fontsize": 6.5, "legend.frameon": False})


def load(d, run):
    p = os.path.join(d, run)
    if not os.path.exists(os.path.join(p, "rounds.jsonl")):
        return None
    R = [json.loads(l) for l in open(os.path.join(p, "rounds.jsonl")) if l.strip()]
    P = [json.loads(l) for l in open(os.path.join(p, "probes.jsonl"))] if os.path.exists(os.path.join(p, "probes.jsonl")) else []
    E = {}
    for f in os.listdir(p):
        if f.startswith("eval_r") and f.endswith(".json"):
            e = json.load(open(os.path.join(p, f)))
            E[e["round"]] = e
    return {"rounds": R, "probes": P, "evals": E}


def boot_ci(by_round, reps=4000, seed=0):
    """Mean over steps with a 95% bootstrap CI that resamples whole rounds (steps in a round share a sample)."""
    rounds = [v for v in by_round.values() if v]
    if not rounds:
        return None, None, None
    allv = [x for v in rounds for x in v]
    rng = random.Random(seed)
    ms = []
    for _ in range(reps):
        s = [x for _ in rounds for x in rounds[rng.randrange(len(rounds))]]
        ms.append(sum(s) / len(s))
    ms.sort()
    return sum(allv) / len(allv), ms[int(0.025 * reps)], ms[int(0.975 * reps)]


def sign_p(k, n):
    """Two-sided sign test p-value for k negatives out of n."""
    if n == 0:
        return None
    m = min(k, n - k)
    p = sum(math.comb(n, i) for i in range(m + 1)) / 2 ** n
    return min(1.0, 2 * p)


def step_series(R, f):
    out = []
    for r in R:
        for k, s in enumerate(r["steps"]):
            v = f(s)
            if v is not None:
                out.append((r["round"] + k / 4, r["round"], v))
    return out


def analyse(d, out):
    os.makedirs(out, exist_ok=True)
    runs = {s: load(d, f"neg-{s}-s0") for s in SETS}
    runs = {s: v for s, v in runs.items() if v}
    rows = []
    print("\n== cos(g_c, g_h) per step (steps where both parts have signal); CI: bootstrap over rounds")
    print(f"{'set':10s} {'rounds':>6s} {'n':>4s} {'mean':>8s} {'95% CI':>20s} {'neg':>7s} {'sign p':>7s} | phases r1-8 / 9-16 / 17-24 / 25-32 | EMA cos: last, %neg (r>=5) | attn mlp | Adam-step cos")
    for s, v in runs.items():
        R = v["rounds"]
        by_round = {}
        for r in R:
            by_round[r["round"]] = [x["cos_comp_hard"] for x in r["steps"] if x.get("cos_comp_hard") is not None]
        m, lo, hi = boot_ci(by_round)
        allv = [x for xs in by_round.values() for x in xs]
        k = sum(x < 0 for x in allv)
        ph = []
        for a in range(1, 33, 8):
            xs = [x for rr, xs in by_round.items() if a <= rr < a + 8 for x in xs]
            ph.append(st.mean(xs) if xs else float("nan"))
        ema = step_series(R, lambda x: (x.get("ema") or {}).get("cos"))
        ema_late = [c for _, rr, c in ema if rr >= 5]
        mod = {M: [x["per_module"][M]["cos_comp_hard"] for r in R for x in r["steps"]
                   if x.get("per_module") and x["per_module"].get(M, {}).get("cos_comp_hard") is not None] for M in ("attn", "mlp")}
        ad = [((x.get("update") or {}).get("adam_step") or {}).get("cos_comp_hard") for r in R for x in r["steps"]]
        ad = [a for a in ad if a is not None]
        row = {"set": s, "rounds": len(R), "n": len(allv), "mean": m, "lo": lo, "hi": hi, "neg": k, "p": sign_p(k, len(allv)),
               "phases": ph, "ema_last": ema[-1][2] if ema else None,
               "ema_negfrac": (sum(c < 0 for c in ema_late) / len(ema_late)) if ema_late else None,
               "ema_late_mean": st.mean(ema_late) if ema_late else None,
               "attn": st.mean(mod["attn"]) if mod["attn"] else None, "mlp": st.mean(mod["mlp"]) if mod["mlp"] else None,
               "adam": st.mean(ad) if ad else None}
        rows.append(row)
        f = lambda x: f"{x:+.4f}" if x is not None and not (isinstance(x, float) and math.isnan(x)) else "   -   "
        print(f"{s:10s} {len(R):6d} {len(allv):4d} {f(m):>8s} [{f(lo)}, {f(hi)}] {k:3d}/{len(allv):<3d} {row['p']:7.3f} | "
              + " / ".join(f(x) for x in ph) + f" | {f(row['ema_last'])}, {100 * (row['ema_negfrac'] or 0):3.0f}% | "
              f"{f(row['attn'])} {f(row['mlp'])} | {f(row['adam'])}")

    print("\n== gradient sizes (median over steps with signal) and clipping")
    print(f"{'set':10s} {'|g_c|':>7s} {'|g_h|':>7s} {'comp share |g|^2':>17s} {'clipped':>8s} | Adam-step |g_c| |g_h| comp share")
    for s, v in runs.items():
        st_ = [x for r in v["rounds"] for x in r["steps"]]
        nc = [x["norm_comp"] for x in st_ if x.get("norm_comp")]
        nh = [x["norm_hard"] for x in st_ if x.get("norm_hard")]
        both = [x for x in st_ if x.get("norm_comp") and x.get("norm_hard")]
        share = st.median(x["norm_comp"] ** 2 / (x["norm_comp"] ** 2 + x["norm_hard"] ** 2) for x in both) if both else None
        clip = sum(x["grad_norm_preclip"] > 1 for x in st_) / len(st_)
        A = [(x.get("update") or {}).get("adam_step") for x in st_]
        A = [a for a in A if a and a.get("norm_comp") and a.get("norm_hard")]
        ash = st.median(a["norm_comp"] ** 2 / (a["norm_comp"] ** 2 + a["norm_hard"] ** 2) for a in A) if A else None
        print(f"{s:10s} {st.median(nc) if nc else 0:7.3f} {st.median(nh) if nh else 0:7.3f} {share if share is not None else float('nan'):17.2f} "
              f"{100 * clip:7.0f}% | {st.median(a['norm_comp'] for a in A) if A else 0:9.2f} {st.median(a['norm_hard'] for a in A) if A else 0:6.2f} "
              f"{ash if ash is not None else float('nan'):6.2f}")

    print("\n== evaluations: pass@1 at round 0 -> 32 (16 attempts on hard sets at 0/32, 4 in between); mean of rounds 1-31")
    for s, v in runs.items():
        E = v["evals"]
        g = lambda r, k: E[r]["sets"][k]["pass@k"]["1"] if r in E and k in E[r]["sets"] else None
        mids = lambda k: st.mean(g(r, k) for r in range(1, 32) if g(r, k) is not None) if any(g(r, k) is not None for r in range(1, 32)) else None
        fx = lambda x: f"{100 * x:5.1f}" if x is not None else "  -  "
        print(f"{s:10s} " + " | ".join(f"{k} {fx(g(0, k))} -> {fx(g(32, k))} (mid {fx(mids(k))})"
                                       for k in ("hard_train", "hard_heldout", "comp_train", "comp_test")))

    print("\n== Adam probe: update norm (real steps 1-4, zero-gradient steps 5-10) and change in mean token log-prob")
    for s, v in runs.items():
        for p in v["probes"]:
            un = p["update_norm"]
            lp = p["logp"]
            dz = lambda k: (lp[-1][k] - lp[4][k]) if lp[-1][k] is not None and lp[4][k] is not None else None
            dr = lambda k: (lp[4][k] - lp[0][k]) if lp[4][k] is not None and lp[0][k] is not None else None
            fx = lambda x: f"{x:+.2e}" if x is not None else "   -    "
            print(f"{s:10s} r{p['round']:02d} |u| real {un[1]:.2e}..{un[4]:.2e} zero {un[5]:.2e}..{un[-1]:.2e} "
                  f"(sum zero/real {sum(un[5:]) / sum(un[1:5]):.2f}) | dlogp hard real {fx(dr('hard_all'))} zero {fx(dz('hard_all'))} "
                  f"| comp real {fx(dr('comp_round'))} zero {fx(dz('comp_round'))} | restored exact {p['restored_logp'] == lp[4]}")

    json.dump(rows, open(os.path.join(out, "summary.json"), "w"), indent=1)
    figures(runs, rows, out)


def panel_grid(n):
    cols = 4
    rows = math.ceil(n / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(7.2, 1.75 * rows), sharex=True, squeeze=False)
    return fig, axes.ravel()


def figures(runs, rows, out):
    # 1. per-step cosine, 4-round mean, EMA cosine
    sets = list(runs)
    fig, axes = panel_grid(len(sets))
    lim = 0.0
    for ax, s in zip(axes, sets):
        R = runs[s]["rounds"]
        ser = step_series(R, lambda x: x.get("cos_comp_hard"))
        ema = step_series(R, lambda x: (x.get("ema") or {}).get("cos"))
        if ser:
            x, rr, y = zip(*ser)
            ax.scatter(x, y, s=4, color=MUTED, alpha=0.45, linewidths=0, label="per step")
            blocks = [(a + 2, st.mean([c for _, r_, c in ser if a <= r_ < a + 4])) for a in range(1, 33, 4)
                      if any(a <= r_ < a + 4 for _, r_, _ in ser)]
            ax.plot(*zip(*blocks), color=INK, lw=1.2, marker="o", ms=2.5, label="4-round mean")
            lim = max(lim, max(abs(v) for v in y))
        if ema:
            ax.plot([e[0] for e in ema], [e[2] for e in ema], color=BLUE, lw=1.2, label="EMA directions")
        ax.axhline(0, color=INK, lw=0.6)
        ax.set_title(LABEL[s])
    for ax in axes[len(sets):]:
        ax.axis("off")
    lim = min(max(lim, 0.05), 0.25)
    for ax in axes[:len(sets)]:
        ax.set_ylim(-lim, lim)
        ax.set_xlim(0, 33)
    axes[0].set_ylabel("cos(g_c, g_h)")
    axes[min(4, len(axes) - 1)].set_ylabel("cos(g_c, g_h)")
    for ax in axes[-4:]:
        ax.set_xlabel("round")
    axes[0].legend(loc="upper left", ncol=1, handlelength=1.2)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig1_cos.png"), dpi=300)
    plt.close(fig)

    # 2. per-layer, per-module mean cosine (heatmap, diverging around 0)
    layers = [f"L{i:02d}" for i in range(28)]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4), sharey=True)
    vmax = 0.0
    mats = {}
    for M in ("mlp", "attn"):
        mat = np.full((len(sets), len(layers)), np.nan)
        for i, s in enumerate(sets):
            for j, L in enumerate(layers):
                xs = [x["per_layer_module"][f"{L}.{M}"]["cos_comp_hard"] for r in runs[s]["rounds"] for x in r["steps"]
                      if x.get("per_layer_module") and x["per_layer_module"].get(f"{L}.{M}", {}).get("cos_comp_hard") is not None]
                if xs:
                    mat[i, j] = st.mean(xs)
        mats[M] = mat
        vmax = max(vmax, np.nanmax(np.abs(mat)) if np.isfinite(mat).any() else 0)
    vmax = vmax or 0.05
    for ax, M in zip(axes, ("mlp", "attn")):
        im = ax.imshow(mats[M], cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
        ax.set_title({"mlp": "MLP weights", "attn": "Attention weights"}[M])
        ax.set_xticks(range(0, 28, 3))
        ax.set_xticklabels([str(i) for i in range(0, 28, 3)])
        ax.set_xlabel("layer")
        ax.grid(False)
    axes[0].set_yticks(range(len(sets)))
    axes[0].set_yticklabels([LABEL[s] for s in sets])
    cb = fig.colorbar(im, ax=axes, fraction=0.025, pad=0.02)
    cb.set_label("mean cos(g_c, g_h)")
    fig.savefig(os.path.join(out, "fig2_modules.png"), dpi=300, bbox_inches="tight")
    plt.close(fig)

    # 3. evaluations every round: hard problems and companions on their own scales
    for fname, keys, ymax in (("fig3_hard.png", (("hard_train", RED, "-", "train (32 problems)"),
                                                  ("hard_heldout", RED, ":", "held-out (32 problems)")), 15),
                              ("fig3_comp.png", (("comp_train", BLUE, "-", "companion train (32)"),
                                                  ("comp_test", BLUE, ":", "companion test (32)")), 100)):
        eval_fig(runs, sets, fname, keys, ymax, out)

    # 4. Adam probe: mean over the 4 probes of each run
    probe_fig(runs, sets, out)


def eval_fig(runs, sets, fname, keys, ymax, out):
    fig, axes = panel_grid(len(sets))
    for ax, s in zip(axes, sets):
        E = runs[s]["evals"]
        for k, c, ls, lab in keys:
            pts = sorted((r, e["sets"][k]["pass@k"]["1"]) for r, e in E.items() if k in e["sets"])
            if not pts:
                continue
            r_, y = zip(*pts)
            y = np.array(y)
            sm = np.convolve(y, np.ones(3) / 3, mode="same")   # 3-round moving mean (4 attempts per round)
            sm[0], sm[-1] = y[0], y[-1]
            ax.plot(r_, 100 * sm, color=c, ls=ls, lw=1.1, label=lab)
        ax.set_title(LABEL[s])
        ax.set_ylim(0, ymax)
    for ax in axes[len(sets):]:
        ax.axis("off")
    axes[0].set_ylabel("pass@1 (%)")
    axes[min(4, len(axes) - 1)].set_ylabel("pass@1 (%)")
    for ax in axes[-4:]:
        ax.set_xlabel("round")
    axes[0].legend(loc="upper left", handlelength=1.6)
    fig.tight_layout()
    fig.savefig(os.path.join(out, fname), dpi=300)
    plt.close(fig)


def probe_fig(runs, sets, out):
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6))
    cmap = plt.get_cmap("tab10")
    for i, s in enumerate(sets):
        P = runs[s]["probes"]
        if not P:
            continue
        un = np.array([[np.nan if u is None else u for u in p["update_norm"]] for p in P])
        axes[0].plot(range(1, 11), np.nanmean(un[:, 1:], axis=0), color=cmap(i), lw=1, marker="o", ms=2, label=LABEL[s])
        for ax, k in ((axes[1], "hard_all"), (axes[2], "comp_round")):
            d = np.array([[np.nan if (x[k] is None or p["logp"][0][k] is None) else x[k] - p["logp"][0][k] for x in p["logp"]] for p in P])
            ax.plot(range(0, 11), np.nanmean(d, axis=0), color=cmap(i), lw=1, marker="o", ms=2)
    for ax in axes:
        ax.axvspan(4.5, 10.5, color=GRID, alpha=0.6, lw=0)
        ax.set_xlabel("probe step")
        ax.set_xticks(range(0, 11, 2))
    axes[0].set_ylabel("|parameter update|")
    axes[1].set_ylabel("change in mean log-prob")
    axes[1].set_title("Correct hard solutions")
    axes[2].set_title("Correct companion answers")
    axes[0].set_title("Update norm")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, fontsize=6, handlelength=1.4)
    fig.text(0.5, 0.235, "Steps 1-4: real gradients. Shaded steps 5-10: zero gradient (Adam momentum only). Mean of the probes at rounds 8, 16, 24, 32.",
             ha="center", fontsize=6, color=MUTED)
    fig.tight_layout(rect=(0, 0.25, 1, 1))
    fig.savefig(os.path.join(out, "fig4_probe.png"), dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    analyse(sys.argv[1], sys.argv[2])
