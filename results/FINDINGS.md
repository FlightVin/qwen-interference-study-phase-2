# FINDINGS — append-only durable results

<!-- `ae harvest` appends one line per harvested experiment. Add a dated entry for every durable
     conclusion, with the evidence (result path, numbers, SE) and how it was verified. Correct an
     entry by appending a dated CORRECTION; never edit history silently. -->

## 2026-11-15 — Hard-problem screening (Babel, 6 GPUs) — results/curation-2026-11-15/
- 1,310 of 1,961 Omni-MATH candidates screened; 0 unfinished claims. Status: 86 qualified (2–4/128),
  521 too easy, 703 too hard, 0 length-limited. 144M generated tokens, 10.6 GPU-hours generating.
- Qualified by difficulty bin: d4.0–4.75 37/498, d5.0 12/232, d5.25–5.75 18/279, d6.0–6.75 7/118,
  d7.0–7.75 5/84, d8.0–9.5 7/99.
- MATH-500 check set built (100 problems × 16 attempts; g0, 1.19M tokens at 5,481 tok/s on L40S).
- Word tasks (Reasoning Gym) are too hard for Qwen3-1.7B non-thinking: most items 0/16 at every level
  except spell_backward 5–7 letters. Grading also missed answers wrapped as \boxed{\text{...}}.
  Only 25 of 64 unrelated companions qualified (unrelated_diag.json).

## 2026-11-16 — Pool-level gradient check (job 11174625, commit 311874b, results/pool/)
Base Qwen3-1.7B, final pools. Pool direction G = sum of the pool's group GRPO gradients, once per
independent attempt set; H = sum of unit hard directions (32 training problems).
| pool | cos(G1,G2) | cos_H set1 / set2 / both | per-problem + | own + |
|---|---|---|---|---|
| related (62) | 0.124 | +0.013 / +0.036 / +0.032 | 15/32 | 37/64 |
| conflicting (59) | 0.115 | −0.030 / +0.008 / −0.016 | 18/32 | 37/62 |
| guided (32; 20+16 with signal) | 0.013 | +0.003 / +0.028 / +0.020 | 18/32 | 16/36 |
| unrelated (64) | 0.278 | +0.029 / +0.016 / +0.028 | 18/32 | – |
- Summing raises reliability only to 0.01–0.28 (single groups 0.02–0.08): groups within a pool are
  nearly orthogonal. Set-to-set differences in cos_H are as large as the pool differences, so the
  planned order (conflicting < unrelated < related < guided) is neither confirmed nor refuted.
- Per-problem and own-companion sign tests are at chance (p ≥ 0.16).
- Per-problem profiles are reproducible across sets (Spearman 0.57–0.77, guided −0.10) and shared
  across pools (related/conflicting/unrelated 0.66–0.78): at step 0 any GRPO update moves the hard
  problems in a similar per-problem pattern, regardless of the companions.
- Limits: first-order, base model only; each hard direction from 2–4 stored correct solutions.

## 2026-11-17 11:00 — leakage check: related companions vs held-out (no leakage found)
Question: is + Related s0's held-out gain (15.0% pass@1 at r96 vs 4.1% / 7.4% Hard only s0 / s1)
caused by companions that duplicate held-out problems? Method: TF-IDF (word uni+bigram) cosine,
char ratio, shared numbers, exact answers; laptop copy results/final-2026-11-16; script
scratchpad leak_check.py. Result:
- Max similarity of any related companion to each held-out problem: median 0.083, max 0.240; the same
  as conflicting companions (0.093 / 0.236) and hard_train problems (0.095 / 0.196). Related vs its own
  paired train problem: median 0.272. No pair >= 0.3; the top pairs share only generic words.
- Similarity to held-out solutions: same as baselines (median 0.074 vs 0.072 / 0.067).
- 3 exact answer matches (45, 50, 1/2), common values; those problems gained 0, 0, +1.
- Gains are not on similar problems: Spearman(similarity, gain vs base) -0.21, vs Hard-only mean
  +0.07; 8 most similar problems gain +2.1 of 16 on average, the other 24 also +2.1. Largest gain
  (omni-0970, +12 of 16) has similarity 0.028. 20 of 32 problems gained; 77 vs 9 base correct of 512.
Conclusion: the held-out gain is not leakage by these measures. One seed; related-s1 pending.

## 2026-11-18 10:05 — r128 results, two seeds, four setups (guided pending)
pass@1 % at round 128 (train / held-out / MATH-500); 32 train + 32 held-out problems × 16 attempts, MATH-500
subset 100 × 4. Base: 1.2 / 1.8 / 74.0; held-out pass@16 base 28.1.
| setup | s0 | s1 | held-out pass@16 s0 / s1 |
|---|---|---|---|
| Hard only | 25.0 / 2.5 / 67.0 | 24.2 / 6.2 / 74.0 | 34.4 / 37.5 |
| + Unrelated | 19.7 / 2.5 / 72.5 | 26.2 / 8.8 / 82.5 | 34.4 / 50.0 |
| + Conflicting | 31.2 / 9.4 / 77.5 | 24.8 / 7.4 / 76.8 | 53.1 / 46.9 |
| + Related | 32.2 / 12.9 / 81.8 | 30.5 / 13.7 / 80.0 | 62.5 / 62.5 |
- + Related has the highest held-out pass@1 and pass@16 in both seeds. Conflicting is between Related and
  Hard only in both seeds. Unrelated vs Hard only is not consistent across seeds.
- Held-out pass@1 fell from r96 to r128 in 6 of 8 runs (e.g. related 15.0 -> 12.9 / 13.7) while truncation
  at the token cap rose to 20–36% in all runs except unrelated-s0 (0.2%). Truncation, not lost skill, may
  explain part of the late drop; unverified.
- MATH-500 seed spread within a setup is up to 10 points (unrelated 72.5 vs 82.5), so one-seed MATH-500
  differences between setups are not reliable. Source: ~/arnav/drl-results/train-*-r128/eval_r*.json.

## 2026-11-18 10:20 — companion–hard gradient cosine, two seeds
Mean over optimizer steps with both signals of cos(g_companion, g_hard), before clipping (SE over steps):
related s0 +0.0069 (0.0035), s1 +0.0091 (0.0029); unrelated s0 +0.0008 (0.0024), s1 +0.0008 (0.0021);
conflicting s0 +0.0093 (0.0029), s1 +0.0185 (0.0038). Conflicting companions, chosen to oppose the hard
gradient, align with it most in both seeds; unrelated is ~0. Steps are autocorrelated, so the SEs are optimistic.
Figures: results/plots-final/s0-comparison-r128.png, s1-comparison-r128.png.
- 2026-11-18 10:40 note: the two figures above are replaced by one paired figure,
  results/plots-final/seeds-comparison-r128.png (script results/analysis/plot_seeds_compare.py).

## 2026-11-18 — two-seed analysis: interference mechanism (scratchpad hyp.py / hyp2.py on rounds.jsonl + evals)
- Onset of hard learning (8-round mean hard success first >= 10%, s0 / s1): Guided 30 / 28, Conflicting 31 / 35,
  Hard only 34 / 35, Related 37 / 35, Unrelated 75 / 48. Only Unrelated is slower.
- Plan verdict rule for Unrelated: (1) train pass@1 minus Hard only, paired bootstrap over 32 problems:
  s0 r32 -9.0 [-16.0,-3.1], r64 -11.5 [-21.3,-1.4]; s1 r32 -4.5 [-7.6,-1.8], r64 -9.8 [-18.4,-1.0],
  r96 -11.7 [-21.7,-1.0]; r128 not different. Met in both seeds. (2) stall while companion success rises: met.
  (3) falling likelihood during the stall: NOT met (lik -0.01 / -0.05 at r32 / r64). Verdict by the rule: not
  "consistent with ray interference". Conflicting: no difference from Hard only at any eval.
- Magnitude, not direction: median |g_comp| Unrelated 2.36 / 2.36 vs 0.47–0.73 for other companions; global clip
  (1.0) active on 77% / 70% of Unrelated steps vs 7–33% elsewhere; mean |hard part of AdamW update| (s1)
  Hard only 1.94e-2, Guided 1.33e-2, Related 1.06e-2, Conflicting 0.95e-2, Unrelated 0.61e-2. Loss is the
  per-attempt token mean, so short Unrelated answers (171–349 tokens) get large per-token weight.
- Direction: raw cos(g_c, g_h) >= 0 in all runs; Adam scaling shrinks it to +0.000..+0.008; at momentum level
  cos(u_comp, hard momentum) is negative on 84–91% of steps for Related/Conflicting/Guided (mean -0.005..-0.006),
  65% for Unrelated (-0.001). Possible bf16 artifact (comp_m is bf16); unverified.
- Likelihood accounting (s1, first-order sum of d_H . update vs observed): Hard only -1.00 vs -0.91, Related -0.70
  vs -0.65 (companion part -0.63), Unrelated -0.26 vs -0.24, Conflicting -0.85 vs -0.69 (companion part -0.004).
  Final hard-group entropy (from ~0.35): Unrelated 0.13 / 0.13, others 0.04–0.09; Unrelated also drifts least.
- CORRECTION (same day): criterion (2) for Unrelated is clear only in s0. Test: 8-round companion success >= 0.8
  while 8-round hard success < 5%: s0 rounds 41–55 (9 rounds), s1 1 round (37), Related 0 in both seeds. In s1
  Unrelated is slower (10% at round 48 vs 35; 20% at 98 vs 67) but does not stall.
- Held-out pass@1, Related minus Hard only, paired bootstrap over 32 problems: s0 r64 +5.1 [+1.8,+8.6],
  r96 +10.9 [+6.1,+16.4], r128 +10.4 [+5.1,+16.2]; s1 r32 +6.2 [+2.1,+11.1], r64 +9.0 [+4.9,+13.7],
  r96 +7.6 [+2.9,+12.3], r128 +7.4 [+4.5,+10.7]. Unrelated minus Hard only: no difference at r64–r128 in either
  seed. Related's held-out gain holds at a 4k-token budget (0.086 / 0.070 vs Hard only 0.020 / 0.035).

## 2026-11-18 — guided-s1-r128 complete (job 11180547 COMPLETED 17:41); all 10 r128 runs done
- Round-128 pass@1 (train / held-out / MATH-500): guided-s1 36.5 / 9.2 / 82.5; guided-s0 35.7 / 6.4 / 75.5.
  Held-out by eval (r32/64/96/128): s0 9.0/9.4/9.0/6.4, s1 5.5/9.2/11.1/9.2.
- Same-seed comparison: Guided has the highest train pass@1 in both seeds (Hard only 25.0/24.2, Related 32.2/30.5),
  but held-out pass@1 below Related (12.9/13.7) and above Hard only (2.5/6.2). Source:
  ~/arnav/drl-results/train-guided-s1-r128/eval_r*.json. Guided is not in the midterm report (owner).

## 2026-11-30/12-01 — Negative-interference screen (A9): 8 companion sets x 32 rounds, Modal A100-80GB, seed 0
Question: which genuine companion set gives a consistently negative cos(g_c, g_h) with the Omni-MATH hard problems?
Data: results/neg-screen-2026-11-30/ (logs, figures); code commits 7b2dc90, f3671bc (local).
| set | steps | mean cos [95% CI, rounds bootstrap] | neg steps | EMA cos %neg (r>=5) | comp share |g|^2 | clipped | hard train r0->r32 | hard held-out r0->r32 |
|---|---|---|---|---|---|---|---|---|---|
| code (MBPP) | 24 | +0.003 [-0.007, +0.014] | 10/24 | 41% | 0.92 | 53% | 2.1 -> 3.9 | 2.1 -> 3.5 |
| program output (CRUXEval) | 31 | +0.003 [-0.007, +0.013] | 15/31 | 20% | 0.87 | 70% | 2.1 -> 5.3 | 2.1 -> 3.7 |
| very easy math (MATH L1-2, 81-94%) | 29 | +0.001 [-0.011, +0.012] | 15/29 | 79% | 0.84 | 27% | 2.1 -> 8.8 | 2.3 -> 7.6 |
| logic (knights/knaves, zebra) | 55 | -0.003 [-0.010, +0.005] | 32/55 | 84% (last -0.043) | 0.70 | 11% | 2.1 -> 9.4 | 2.1 -> 7.6 |
| IFEval | 43 | +0.004 [-0.002, +0.010] | 23/43 | 52% | 0.97 | 83% | 2.1 -> 3.7 | 1.8 -> 3.7 |
| tables (HiTab) | 39 | -0.000 [-0.008, +0.008] | 19/39 | 19% | 0.98 | 91% | 2.1 -> 5.1 | 2.0 -> 4.5 |
| missing premise (MiP, 50/50) | 40 | +0.001 [-0.007, +0.010] | 20/40 | 17% | 0.94 | 61% | 2.1 -> 6.4 | 2.1 -> 3.9 |
| base conversion (#8, gradient screen) | 18 | -0.002 [-0.011, +0.009] | 11/18 | 81% | 0.81 | 38% | 2.1 -> 5.1 | 2.3 -> 3.7 |
- No set gives a consistently negative raw cos(g_c, g_h): every 95% CI contains 0, no sign test p < 0.25. Per-layer x
  module means stay within +-0.02 with no layer band negative across sets (fig2). EMA-direction cosines are
  autocorrelated (~20-step memory, ~5 independent windows), so logic's 84% negative is weak evidence.
- Adam-step cos(g_c, g_h) is negative in all 8 sets (-0.01 to -0.11) but a simulation with independent random
  gradients gives -0.04 to -0.09 (shared denominator built from (g_c+g_h)^2): a measurement bias, not interference.
- Magnitude again: companion share of |g|^2 0.70-0.98, clipping 11-91% of steps. Sets with less clipping learned the
  hard problems more (Spearman rho(clipped %, hard train r32) = -0.63, n = 8, p ~ 0.1; logic/easymath 11-27% clipped,
  8.8-9.4% train vs IFEval/tables/code 53-91%, 3.7-5.1%). One seed; no A100 Hard-only control.
- Round-0 gradient screen (pooled, split halves) did not predict training cosines: hard pooled direction reliability
  cos(H1, H2) = 0.005 at round 0.
- Adam probe (rounds 8/16/24/32, 32 probes): 6 zero-gradient steps move the weights 0.92-1.31x as far in total as the
  4 real steps; log-prob of stored correct hard solutions falls in the real steps (30/32 probes) and keeps falling at
  the same rate in the zero-gradient steps (31/32). Restore exact in 32/32.
- Cost ~$97 (8 runs 22.2 GPU-h ~$81; screening, gradient screen, smoke, tests ~$16). Evaluation every round used more
  GPU time (1.1-2.6 h per run) than training (0.9-1.5 h).

## 2026-12-01 — Companion-gradient cap |g_c| <= 0.5 (A10): 4 runs, 128 rounds, seeds 0 and 1, same schedules as the midterm
Files: `results/cap-2026-12-01/` (fig_ab, fig_cd, seeds-comparison-r128-cap, share_split, numbers_*.txt, runs/). All 4 runs: 128 rounds, evals r32/64/96/128, one start, max |g_c| 0.50006.
| run (seed 0 / seed 1) | held-out p@1 r128 % | paired vs uncapped, r128 [95% CI] | MATH-500 r128 % | held-out p@16 r128 % | first round hard train >= 10% |
|---|---|---|---|---|---|
| Hard only | 2.5 / 6.2 | - | 67.0 / 74.0 | 34.4 / 37.5 | 34 / 35 |
| + Related | 12.9 / 13.7 | - | 81.8 / 80.0 | 62.5 / 62.5 | 37 / 35 |
| + Related, cap 0.5 | 14.1 / 15.0 | +1.2 [-4.9,+6.6] / +1.4 [-3.9,+6.4] | 81.8 / 82.0 | 71.9 / 62.5 | 37 / 43 |
| + Unrelated | 2.5 / 8.8 | - | 72.5 / 82.5 | 34.4 / 50.0 | 75 / 48 |
| + Unrelated, cap 0.5 | 10.4 / 5.3 | +7.8 [+3.3,+12.7] / -3.5 [-7.8,+0.4] | 77.8 / 77.0 | 65.6 / 50.0 | 36 / 53 |
- The cap works as designed. Companion share of |g|^2 on steps where both groups have a gradient, rounds 1-32: Unrelated 95/95% -> 49/52%; Related 63/66% -> 50/49%. Steps clipped at 1.0, rounds 1-32: Unrelated 96/98% -> 3/0%; Related 18/19% -> 5/4%.
- The Adam update moves toward the hard group (seed 1; seed-0 midterm runs did not track it): median companion share of |u|^2 per 32-round block Unrelated 96/87/73/67% -> 67/55/30/28%; Related 80/67/69/61% -> 65/46/42/37%. Mean |u_hard| Unrelated 6.1e-3 -> 1.17e-2, Related 1.06e-2 -> 1.24e-2 (Hard only 1.94e-2).
- Companions still learn: companion training success r97-128 Related 0.91/0.91 -> 0.92/0.92; Unrelated 0.93/0.95 -> 0.96/0.94.
- + Related: no held-out change (both CIs contain 0). + Unrelated: the effect depends on the seed. Seed 0 gains +7.8 and learns the hard problems 39 rounds earlier; seed 1 loses 3.5 (CI contains 0 at r128; r96 -3.3 [-6.8,-0.2]) and is 5.5 points lower on MATH-500 [-10.5,-0.8].
- The uncapped Unrelated seed 0 was the weakest midterm run (onset round 75; held-out 2.5%; short answers: 2,214 mean tokens, 0.2% truncated). Capped seed 0 writes 5,127 tokens (28% truncated), like the other runs. Part of the seed-0 gain can be a return from an outlier run.
- Observation, not interpreted: whole-run mean cos(g_c, g_h) is higher with the cap (Related +0.007/+0.009 -> +0.023/+0.019; Unrelated +0.001/+0.001 -> +0.003/+0.007). Cosine is scale-free, so this comes from a different trajectory, not from the cap itself.
- Verdict: the cap stops the companion from taking over the gradient, the clip and the Adam update. With 2 seeds it does not reliably improve held-out transfer of the hard problems.
- Cost ~10.5 container-h at ~$8.64/h ~ $91 (training 8.9 h, evaluation 1.4 h). Modal total ~$189 of the $250 cap.

## 2026-12-02 — Companion-gradient cap, seeds 2 and 3 (A11): 4 runs, 128 rounds; 4-seed comparison
Files: `results/cap-2026-12-01/runs/*-s{2,3}-r128`, `results/cap-2026-12-01/seeds0-3/` (cap_seeds.png, numbers_cap_seeds.txt; script `results/analysis/plot_cap_seeds.py`). All 4 runs: exit 0, 128 contiguous rounds, evals r32/64/96/128, one start, max |g_c| 0.50006. Hard only and the uncapped runs have seeds 0-1 only (midterm).
| run (seeds) | held-out p@1 r128 %, per seed -> mean | hard train p@1 r128 % | MATH-500 p@1 r128 % |
|---|---|---|---|
| Hard only (0-1) | 2.5, 6.2 -> 4.4 | 25.0, 24.2 -> 24.6 | 67.0, 74.0 -> 70.5 |
| + Related (0-1) | 12.9, 13.7 -> 13.3 | 32.2, 30.5 -> 31.3 | 81.8, 80.0 -> 80.9 |
| + Related, cap 0.5 (0-3) | 14.1, 15.0, 12.5, 12.5 -> 13.5 | 34.0, 32.0, 24.2, 32.8 -> 30.8 | 81.8, 82.0, 81.5, 79.8 -> 81.2 |
| + Unrelated (0-1) | 2.5, 8.8 -> 5.7 | 19.7, 26.2 -> 22.9 | 72.5, 82.5 -> 77.5 |
| + Unrelated, cap 0.5 (0-3) | 10.4, 5.3, 11.1, 10.0 -> 9.2 | 27.5, 29.1, 31.8, 32.0 -> 30.1 | 77.8, 77.0, 78.8, 81.2 -> 78.7 |
Seed-mean differences at r128, points [95% interval from resampling problems, seeds fixed] | one-sided exact permutation p over seeds (4 vs 2 seeds: 15 relabellings, smallest possible p 0.067):
- Related cap - Related: held-out +0.2 [-3.3,+3.8], train -0.6 [-6.0,+5.4], MATH-500 +0.4 [-2.9,+3.9]. No effect.
- Unrelated cap - Unrelated: held-out +3.5 [+1.5,+6.0] p 0.133; train +7.2 [+0.9,+13.2] p 0.067 (all 4 capped seeds above both uncapped seeds); MATH-500 +1.2 [-1.7,+4.2].
- Unrelated cap - Related cap (4 vs 4, 70 relabellings): held-out -4.3 [-8.2,-0.9] p 0.014; train -0.6 [-6.6,+4.7]; MATH-500 -2.6 [-5.2,0.0] p 0.029.
- The held-out gain rests mostly on uncapped Unrelated seed 0 (2.5%, the outlier run with short answers). Against uncapped seed 1 (8.8%) the capped seeds give 10.4, 5.3, 11.1, 10.0.
- Mechanics in seeds 2/3 match seeds 0/1: both-gradient companion share r1-32 Related cap 53.7/56.3%, Unrelated cap 56.7/60.3% (seeds 0/1: 49-52%); clipped steps r1-32 0-1%; companion success r97-128 0.91-0.98. First round with 8-round mean hard train success >= 10%: Related cap 37/43/34/28, Unrelated cap 36/53/53/33 (uncapped Unrelated 75/48, Hard only 34/35).
- Verdict (4 capped seeds): the cap has no effect with + Related. With + Unrelated it brings training-problem success up to the + Related level in every seed (30.1 vs 31.3), but held-out transfer gains only 3.5 points on average and stays 4.3 points below + Related, cap 0.5 (4.1 below uncapped + Related). The cap removes the companion's dominance of the update; it does not give + Unrelated the transfer that + Related gives. Limit: the uncapped controls have 2 seeds, one an outlier.
- Cost: training + evaluation 9.5 h; containers ~10.2 h (spawn 21:54 EST, ends 00:11-00:37) at ~$8.64/h ~ $88. Owner's Modal balance was $140 before A11 -> ~$52 left (estimate; the Modal dashboard is authoritative).
- 2026-12-02 (poster): the A9 intervals recomputed with a bootstrap over steps (method of the midterm Takeaway C) give the same verdict: every 95% CI contains 0. Logic -0.0025 [-0.0087, +0.0035] (32/55 steps < 0), base conversion -0.0015 [-0.0109, +0.0086], tables -0.0003 [-0.0095, +0.0084], MiP +0.0009 [-0.0076, +0.0098], easy math +0.0011 [-0.0098, +0.0121], CRUXEval +0.0032 [-0.0103, +0.0168], code +0.0034 [-0.0079, +0.0150], IFEval +0.0039 [-0.0024, +0.0099].

## 2026-12-02 — Seed-2 controls for the cap (A12): Hard only and uncapped + Unrelated, 128 rounds, same schedule as unrelated-cap0.5-s2
Files: `results/cap-2026-12-01/runs/{hard,unrelated}-s2-r128`. Both exit 0, 128 contiguous rounds, one start, comp_cap None, 4 evals. Schedules identical to the capped seed-2 run (checked in run.json).
| seed 2 | 10% / 20% hard train success (8-round mean) at round | train success per 32-round block % | train p@1 r32/64/96/128 % | held-out p@1 r128 % | MATH-500 r128 % |
|---|---|---|---|---|---|
| Hard only | 24 / 49 | 7.8 / 18.8 / 27.3 / 27.9 | 16.0 / 23.0 / 28.3 / 30.1 | 6.4 | 75.0 |
| + Unrelated | 71 / 105 | 2.6 / 4.8 / 11.4 / 16.3 | 3.9 / 8.8 / 12.1 / 21.1 | 3.1 | 78.5 |
| + Unrelated, cap 0.5 | 53 / 75 | 3.8 / 9.7 / 20.8 / 27.9 | 5.3 / 19.7 / 26.8 / 31.8 | 11.1 | 78.8 |
Paired over 32 problems (points [95% CI]):
- Uncapped - Hard only, train: r32 -12.1 [-19.7,-6.1], r64 -14.3 [-21.7,-6.4], r96 -16.2 [-26.4,-6.4], r128 -9.0 [-18.2,+0.4]. Strong slowdown (47 rounds later to 10%).
- Capped - Hard only, train: r32 -10.7 [-18.4,-4.7], r64 -3.3 [-9.6,+2.7], r96 -1.6 [-10.0,+6.8], r128 +1.8 [-9.8,+13.1]. Still behind at r32, level from r64. Held-out r128 +4.7 [+0.8,+8.8].
- Capped - uncapped, train: r64 +10.9 [+3.3,+19.7], r96 +14.6 [+3.9,+25.6], r128 +10.7 [-0.6,+21.7]; held-out r64 +4.1 [+1.2,+7.4], r96 +4.3 [+0.6,+8.2], r128 +8.0 [+4.3,+12.1].
- Verdict (seed 2): the cap removes most of the + Unrelated slowdown (10% at round 53 vs 71, vs 24 for Hard only) and the capped run matches Hard only on training problems from round 64. Seeds 0 and 2 show a clear gain from the cap; seed 1 a small, late one.
- Cost: containers ~4.5 h (19:06-21:10 and 19:06-21:30 EST) ~ $39 at ~$8.64/h; owner's balance was $60 -> ~$21 left (estimate).
