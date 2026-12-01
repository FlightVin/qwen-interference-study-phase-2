"""GRPO trainer with the plan's gradient diagnostics (plan: "Training settings", "Gradient
measurements").

Objective per step: L = -(1/32) * sum over attempts of mean_t min(r_t A, clip(r_t, 0.8, 1.2) A),
A = (reward - group mean) / (group std + 1e-6), r_t = pi(token) / pi_old(token); no KL or entropy
term. AdamW (lr 2e-6, betas 0.9/0.999, no weight decay), gradient-norm clip 1.0. Weights and Adam
state in fp32; forward and backward under bf16 autocast.

Each step runs two backward passes, companion groups first, then hard groups, so the update equals
one combined backward pass while the companion gradient g_c can be read off (hard part g_h = g - g_c).
Logged per step: norms, cos(g_c, d_H), cos(g_h, d_H), cos(g_c, g_h), the same cosines per layer,
and after Adam's per-weight rescaling (g / (sqrt(v_hat) + eps), Adam state before the step).
d_H, the hard direction, is the gradient (ascent) of the mean teacher-forced log-likelihood of the
correct hard solutions, each problem weighted equally.
"""

from __future__ import annotations

import math
import os
import re
import time

LOGP_CHUNK = int(os.environ.get("RI_LOGP_CHUNK", "1024"))
CLIP = 0.2
# 4 steps per round, each 1 hard + 1 companion group x 16 attempts = 32 attempts (owner 2026-11-16, as the
# previous study's per-step mean). The same fixed divisor in Hard only keeps its hard part identical.
LOSS_DIVISOR = 32.0


def advantages(rewards: list[float]) -> list[float]:
    n = len(rewards)
    mu = sum(rewards) / n
    sd = math.sqrt(sum((r - mu) ** 2 for r in rewards) / n)
    return [(r - mu) / (sd + 1e-6) for r in rewards]


CHUNK_ELEMS = 1 << 24


def _chunks(*ts):
    """Aligned flat fp32 chunks of same-shaped tensors (None stays None)."""
    n = next(t for t in ts if t is not None).numel()
    flats = [t.reshape(-1) if t is not None else None for t in ts]
    for s in range(0, n, CHUNK_ELEMS):
        yield [f[s:s + CHUNK_ELEMS].float() if f is not None else None for f in flats]


def layer_of(name: str) -> str:
    m = re.search(r"layers\.(\d+)\.", name)
    if m:
        return f"L{int(m.group(1)):02d}"
    if "embed" in name:
        return "embed"
    if "lm_head" in name:
        return "head"
    return "norm"


def module_of(name: str) -> str:
    if "self_attn" in name:
        return "attn"
    if ".mlp." in name:
        return "mlp"
    return "other"   # norms, embeddings, lm_head


EMA_BETA = float(os.environ.get("RI_EMA_BETA", "0.95"))   # running directions: ~20 steps (5 rounds)


class Trainer:
    def __init__(self, model=None, lr: float = 2e-6, device: str | None = None, autocast: bool = True):
        import torch

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        if model is None:
            from transformers import AutoModelForCausalLM

            from ri import config

            model = AutoModelForCausalLM.from_pretrained(config.MODEL_ID, revision=config.MODEL_REVISION,
                                                         dtype=torch.float32)
        self.model = model.to(self.device)
        self.model.gradient_checkpointing_enable()
        self.model.config.use_cache = False
        self.model.train()
        self.named = [(n, p) for n, p in self.model.named_parameters() if p.requires_grad]
        self.params = [p for _, p in self.named]
        self.layers = [layer_of(n) for n, _ in self.named]
        self.modules = [module_of(n) for n, _ in self.named]
        self.layer_names = sorted(set(self.layers))
        self.opt = torch.optim.AdamW(self.params, lr=lr, betas=(0.9, 0.999), eps=1e-8, weight_decay=0.0,
                                     fused=self.device == "cuda")
        self.autocast = autocast and self.device == "cuda"
        self.d_H = None          # hard direction (bf16, list per parameter), or None
        self.d_H_round = None
        self.lik_dir = None      # value of the objective whose ascent gradient is d_H (set with d_H)
        # Update tracking (owner 2026-11-16, A8): running companion momentum m^c (bf16), so the actual
        # Adam update splits exactly into companion and hard parts (m = m^c + m^h by linearity).
        # m^c stays in pinned CPU memory and streams through the GPU in chunks after the backward
        # passes: training already peaks near 39 of 44 GiB on an L40S, so 3.2 GiB more is unsafe.
        self.track_update = True
        # Companion-gradient cap (owner 2026-12-01): if set, the companion gradient g_c is scaled so
        # that |g_c| <= comp_cap before the hard backward and before the global 1.0 clip. Every
        # diagnostic below (norms, cosines, update split) then sees the capped g_c that is used.
        self.comp_cap = None
        self.track_error = None
        self.comp_m = None
        self.comp_m_reset = False
        # Running (EMA) directions of the companion and hard gradients (owner 2026-11-30): fp32 on the
        # GPU (13.6 GB for Qwen3-1.7B, fits an 80 GB A100). Each is updated only on steps where its
        # part has signal. Off unless track_ema is set (the main-study runs did not use it).
        self.track_ema = False
        self.ema_c = None
        self.ema_h = None
        self.ema_n = {"comp": 0, "hard": 0}

    # ---- log-probabilities ---------------------------------------------------------------------
    def _ctx(self):
        import contextlib

        torch = self.torch
        return torch.autocast("cuda", dtype=torch.bfloat16) if self.autocast else contextlib.nullcontext()

    def token_logps(self, prompt_ids: list[int], comp_ids: list[int], grad: bool, entropy: bool = False):
        """Per-token log-probabilities of comp_ids given prompt_ids (fp32 tensor [T]); with
        entropy=True also the summed token entropy (float, no gradient)."""
        torch = self.torch
        from torch.utils.checkpoint import checkpoint

        ids = torch.tensor([list(prompt_ids) + list(comp_ids)], device=self.device)
        tgt = ids[0, len(prompt_ids):]
        P = len(prompt_ids)
        with torch.set_grad_enabled(grad), self._ctx():
            hidden = self.model.model(input_ids=ids).last_hidden_state[0, P - 1:-1]

            def part(h, t):
                lg = self.model.lm_head(h).float()
                return lg.gather(1, t[:, None])[:, 0] - torch.logsumexp(lg, dim=1)

            pieces, ent = [], 0.0
            for s in range(0, hidden.shape[0], LOGP_CHUNK):
                h, t = hidden[s:s + LOGP_CHUNK], tgt[s:s + LOGP_CHUNK]
                pieces.append(checkpoint(part, h, t, use_reentrant=False) if grad else part(h, t))
                if entropy:
                    with torch.no_grad():
                        lg = self.model.lm_head(h.detach()).float()
                        lp = torch.log_softmax(lg, dim=1)
                        ent += float(-(lp.exp() * lp).sum())
            lp = torch.cat(pieces)
        return (lp, ent) if entropy else lp

    # ---- GRPO step -----------------------------------------------------------------------------
    def _backward_groups(self, groups: list[dict], old: dict | None) -> dict:
        """groups: [{"attempts": [{"prompt_token_ids", "token_ids", "correct"}], "key"}]; backward of
        this part of the loss (adds to .grad). old: {(key, i): old per-token logps} or None (on-policy)."""
        torch = self.torch
        st = {"attempts": 0, "loss": 0.0, "clipped_tokens": 0, "tokens": 0, "ratio_max": 1.0}
        for g in groups:
            A = advantages([float(a["correct"]) for a in g["attempts"]])
            for i, (a, adv) in enumerate(zip(g["attempts"], A)):
                if abs(adv) < 1e-12 or not a["token_ids"]:
                    continue
                lp = self.token_logps(a["prompt_token_ids"], a["token_ids"], grad=True)
                ref = old[(g["key"], i)].to(lp.device) if old is not None else lp.detach()
                ratio = torch.exp(lp - ref)
                surr = torch.minimum(ratio * adv, torch.clamp(ratio, 1 - CLIP, 1 + CLIP) * adv)
                loss = -surr.mean() / LOSS_DIVISOR
                loss.backward()
                st["attempts"] += 1
                st["loss"] += float(loss.detach())
                with torch.no_grad():
                    st["clipped_tokens"] += int(((ratio - 1).abs() > CLIP).sum())
                    st["tokens"] += ratio.numel()
                    st["ratio_max"] = max(st["ratio_max"], float(ratio.max()))
        return st

    def old_logps_and_entropy(self, groups: list[dict], want_old: set) -> tuple[dict, dict]:
        """No-grad pass over every attempt: per-attempt mean token entropy for all; per-token
        log-probabilities (CPU) for groups whose key is in want_old."""
        old, ent = {}, {}
        for g in groups:
            for i, a in enumerate(g["attempts"]):
                if not a["token_ids"]:
                    continue
                lp, e = self.token_logps(a["prompt_token_ids"], a["token_ids"], grad=False, entropy=True)
                ent[(g["key"], i)] = e / len(a["token_ids"])
                if g["key"] in want_old:
                    old[(g["key"], i)] = lp.detach().float().cpu()
        return old, ent

    def _snapshot(self):
        return [p.grad.detach().to(self.torch.bfloat16).clone() if p.grad is not None else None for p in self.params]

    def step(self, comp_groups: list[dict], hard_groups: list[dict], old: dict | None) -> dict:
        """One optimizer step on (companion + hard) groups with diagnostics."""
        torch = self.torch
        t0 = time.time()
        self.opt.zero_grad(set_to_none=True)
        cs = self._backward_groups(comp_groups, old)
        if self.comp_cap is not None and cs["attempts"]:
            with torch.no_grad():
                sq = sum(float(torch.dot(f, f)) for p in self.params if p.grad is not None
                         for (f,) in _chunks(p.grad))
                raw = math.sqrt(sq)
                scale = min(1.0, self.comp_cap / raw) if raw > 0 else 1.0
                if scale < 1.0:
                    for p in self.params:
                        if p.grad is not None:
                            p.grad.mul_(scale)
            cs["norm_raw"], cs["cap_scale"] = raw, scale
        g_c = self._snapshot() if cs["attempts"] else None
        hs = self._backward_groups(hard_groups, old)
        # A step without signal is still a step: zero gradients (not None), so Adam's momentum
        # applies as in standard GRPO implementations and every round has exactly 2 updates.
        for p in self.params:
            if p.grad is None:
                p.grad = torch.zeros_like(p)
        grads = [p.grad for p in self.params]
        d = self.d_H
        diag = {"comp": cs, "hard": hs}

        # per-layer sums: |g|^2, <g,g_c>, |g_c|^2, <g,d>, <g_c,d>, |d|^2 (g_h = g - g_c), in
        # 16M-element chunks with float64 accumulators so temporaries stay small on a 48 GB GPU
        KEYS = ("gg", "ggc", "gcgc", "gd", "gcd", "dd")
        acc = {}
        none = [None] * len(grads)
        with torch.no_grad():
            for lay, mod, g, gc, dd in zip(self.layers, self.modules, grads, g_c or none, d or none):
                a = acc.setdefault((lay, mod), {k: torch.zeros((), dtype=torch.float64, device=g.device) for k in KEYS})
                for gf, gcf, df in _chunks(g, gc, dd):
                    a["gg"] += torch.dot(gf, gf).double()
                    if gcf is not None:
                        a["ggc"] += torch.dot(gf, gcf).double()
                        a["gcgc"] += torch.dot(gcf, gcf).double()
                    if df is not None:
                        a["gd"] += torch.dot(gf, df).double()
                        a["dd"] += torch.dot(df, df).double()
                        if gcf is not None:
                            a["gcd"] += torch.dot(gcf, df).double()
        acc = {key: {k: float(v) for k, v in a.items()} for key, a in acc.items()}

        def total(keys):
            return {k: sum(acc[x][k] for x in keys) for k in KEYS}

        def cosines(s):
            gh_gh = max(s["gg"] - 2 * s["ggc"] + s["gcgc"], 0.0)
            ghd = s["gd"] - s["gcd"]
            ghgc = s["ggc"] - s["gcgc"]
            c = lambda num, a, b: num / math.sqrt(a * b) if a > 0 and b > 0 else None
            return {"norm_comp": math.sqrt(s["gcgc"]), "norm_hard": math.sqrt(gh_gh), "norm_total": math.sqrt(s["gg"]),
                    "cos_comp_H": c(s["gcd"], s["gcgc"], s["dd"]), "cos_hard_H": c(ghd, gh_gh, s["dd"]),
                    "cos_comp_hard": c(ghgc, s["gcgc"], gh_gh), "cos_total_H": c(s["gd"], s["gg"], s["dd"])}

        tot = total(acc.keys())
        diag.update(cosines(tot))
        LK = ("cos_comp_H", "cos_hard_H", "cos_comp_hard", "norm_comp", "norm_hard")
        diag["per_layer"] = {lay: {k: v for k, v in cosines(total([x for x in acc if x[0] == lay])).items() if k in LK}
                             for lay in sorted({x[0] for x in acc})}
        diag["per_module"] = {mod: {k: v for k, v in cosines(total([x for x in acc if x[1] == mod])).items() if k in LK}
                              for mod in sorted({x[1] for x in acc})}
        diag["per_layer_module"] = {f"{lay}.{mod}": {k: v for k, v in cosines(acc[(lay, mod)]).items()
                                                     if k in ("cos_comp_hard", "norm_comp", "norm_hard")}
                                    for lay, mod in sorted(acc) if mod != "other"}

        # Adam-rescaled cosines (preconditioner from the state before this step)
        diag["adam"] = None
        st0 = self.opt.state.get(self.params[0], {})
        if d is not None and "exp_avg_sq" in st0:
            b2, eps = self.opt.param_groups[0]["betas"][1], self.opt.param_groups[0]["eps"]
            z = lambda: torch.zeros((), dtype=torch.float64, device=self.params[0].device)
            s = {k: z() for k in ("uu", "uuc", "ucuc", "ud", "ucd", "dd")}
            with torch.no_grad():
                for p, g, gc, dd in zip(self.params, grads, g_c or none, d):
                    if dd is None or p not in self.opt.state:
                        continue
                    stp = self.opt.state[p]
                    bc = 1 - b2 ** float(stp["step"])
                    for gf, gcf, df, vf in _chunks(g, gc, dd, stp["exp_avg_sq"]):
                        den = (vf / bc).sqrt_().add_(eps)
                        u = gf / den
                        s["uu"] += torch.dot(u, u).double()
                        s["ud"] += torch.dot(u, df).double()
                        s["dd"] += torch.dot(df, df).double()
                        if gcf is not None:
                            uc = gcf / den
                            s["uuc"] += torch.dot(u, uc).double()
                            s["ucuc"] += torch.dot(uc, uc).double()
                            s["ucd"] += torch.dot(uc, df).double()
            s = {k: float(v) for k, v in s.items()}
            r = cosines({"gg": s["uu"], "ggc": s["uuc"], "gcgc": s["ucuc"], "gd": s["ud"], "gcd": s["ucd"], "dd": s["dd"]})
            diag["adam"] = {k: r[k] for k in ("cos_comp_H", "cos_hard_H", "cos_comp_hard", "cos_total_H",
                                              "norm_comp", "norm_hard", "norm_total")}
        if hs["attempts"] == 0:
            # No hard signal: g_h is exactly 0. g - bf16(g_c) would leave rounding noise (~0.3% of
            # |g_c|), so report zero and no hard cosines rather than noise.
            diag.update(norm_hard=0.0, cos_hard_H=None, cos_comp_hard=None)
            for grp in ("per_layer", "per_module", "per_layer_module"):
                for v in diag[grp].values():
                    v.update({k: None for k in ("cos_hard_H", "cos_comp_hard") if k in v})
                    v["norm_hard"] = 0.0
            if diag["adam"]:
                diag["adam"].update(cos_hard_H=None, cos_comp_hard=None, norm_hard=0.0)

        if self.track_ema:
            diag["ema"] = self._ema_update(g_c, cs["attempts"] > 0, hs["attempts"] > 0)
        norm = float(torch.nn.utils.clip_grad_norm_(self.params, 1.0))
        diag["grad_norm_preclip"] = norm
        if self.track_update:
            try:
                diag["update"] = self._update_terms(g_c, min(1.0, 1.0 / (norm + 1e-6)), d, tot, hs["attempts"] > 0)
            except Exception as e:   # diagnostics only read the training state; never kill training
                self.track_update, self.track_error, self.comp_m = False, repr(e), None
                diag["update"] = {"error": repr(e)}
                print(f"!! update tracking failed and is now off: {e!r}", flush=True)
                if self.device == "cuda":
                    torch.cuda.empty_cache()
        del g_c
        self.opt.step()
        self.opt.zero_grad(set_to_none=True)
        diag["seconds"] = round(time.time() - t0, 2)
        return diag

    def _ema_update(self, g_c, comp_signal: bool, hard_signal: bool) -> dict:
        """EMA_c <- b EMA_c + (1-b) g_c (if companion signal); EMA_h likewise with g_h = g - g_c.
        Returns cos(EMA_c, EMA_h) in total, per module and per layer, and the EMA norms."""
        torch = self.torch
        b = EMA_BETA
        if self.ema_c is None:
            self.ema_c = [torch.zeros_like(p, dtype=torch.float32) for p in self.params]
            self.ema_h = [torch.zeros_like(p, dtype=torch.float32) for p in self.params]
        none = [None] * len(self.params)
        dev = self.params[0].device
        acc = {}
        with torch.no_grad():
            for lay, mod, p, gc, ec, eh in zip(self.layers, self.modules, self.params, g_c or none, self.ema_c, self.ema_h):
                g = p.grad
                if comp_signal and gc is not None:
                    ec.mul_(b).add_(gc.float(), alpha=1 - b)
                if hard_signal:
                    gh = g.float() - (gc.float() if gc is not None else 0.0)
                    eh.mul_(b).add_(gh, alpha=1 - b)
                    del gh
                a = acc.setdefault((lay, mod), [torch.zeros((), dtype=torch.float64, device=dev) for _ in range(3)])
                a[0] += torch.dot(ec.reshape(-1), eh.reshape(-1)).double()
                a[1] += torch.dot(ec.reshape(-1), ec.reshape(-1)).double()
                a[2] += torch.dot(eh.reshape(-1), eh.reshape(-1)).double()
        self.ema_n["comp"] += int(comp_signal and g_c is not None)
        self.ema_n["hard"] += int(hard_signal)
        acc = {k: [float(x) for x in v] for k, v in acc.items()}
        cos = lambda v: v[0] / math.sqrt(v[1] * v[2]) if v[1] > 0 and v[2] > 0 else None
        sm = lambda keys: [sum(acc[k][i] for k in keys) for i in range(3)]
        tot = sm(list(acc))
        return {"beta": b, "n_comp": self.ema_n["comp"], "n_hard": self.ema_n["hard"], "cos": cos(tot),
                "norm_comp": math.sqrt(tot[1]), "norm_hard": math.sqrt(tot[2]),
                "per_module": {m: cos(sm([k for k in acc if k[1] == m])) for m in sorted({k[1] for k in acc})},
                "per_layer": {L: cos(sm([k for k in acc if k[0] == L])) for L in sorted({k[0] for k in acc})}}

    def adam_state_copy(self):
        """CPU copy of the weights and the AdamW state (for the Adam probe; restore() puts it back)."""
        cp = lambda v: v.detach().to("cpu", copy=True) if hasattr(v, "detach") else v
        return {"params": [cp(p) for p in self.params],
                "opt": {i: {k: cp(v) for k, v in self.opt.state[p].items()} for i, p in enumerate(self.params)
                        if p in self.opt.state}}

    def restore(self, snap):
        torch = self.torch
        with torch.no_grad():
            for p, c in zip(self.params, snap["params"]):
                p.copy_(c.to(p.device))
            for i, st in snap["opt"].items():
                p = self.params[i]
                for k, v in st.items():
                    if hasattr(v, "to") and k in self.opt.state[p] and hasattr(self.opt.state[p][k], "copy_") \
                            and self.opt.state[p][k].shape == v.shape:
                        self.opt.state[p][k].copy_(v.to(self.opt.state[p][k].device))
                    else:
                        self.opt.state[p][k] = v.to(p.device) if hasattr(v, "to") and v.dim() > 0 else v

    def zero_grad_step(self) -> float:
        """One AdamW step with every gradient exactly zero (Adam probe). Returns |Delta theta|,
        computed exactly from the state before the step: m <- b1 m, v <- b2 v,
        Delta = -lr (m / bc1) / (sqrt(v / bc2) + eps)."""
        torch = self.torch
        grp = self.opt.param_groups[0]
        lr, (b1, b2), eps = grp["lr"], grp["betas"], grp["eps"]
        ss = torch.zeros((), dtype=torch.float64, device=self.params[0].device)
        with torch.no_grad():
            for p in self.params:
                st = self.opt.state.get(p)
                if not st:
                    continue
                t = float(st["step"]) + 1
                bc1, bc2 = 1 - b1 ** t, 1 - b2 ** t
                for m, v in zip(st["exp_avg"].reshape(-1).split(CHUNK_ELEMS), st["exp_avg_sq"].reshape(-1).split(CHUNK_ELEMS)):
                    u = lr * (m.float() * b1 / bc1) / ((v.float() * b2 / bc2).sqrt_().add_(eps))
                    ss += torch.dot(u, u).double()
            for p in self.params:
                p.grad = torch.zeros_like(p)
        self.opt.step()
        self.opt.zero_grad(set_to_none=True)
        return math.sqrt(float(ss))

    def _update_terms(self, g_c, coef, d, tot, hard_signal) -> dict:
        """The actual AdamW update of this step and its parts, computed from the clipped gradient and
        the optimizer state before the step (owner 2026-11-16, A8):
            m_t = b1 m + (1-b1) g,  v_t = b2 v + (1-b2) g^2,
            Delta = -lr (m_t / bc1) / (sqrt(v_t / bc2) + eps) = -lr P_t m_t / bc1   (weight decay 0),
        which is exactly the step opt.step() then applies. With the running companion momentum
        m^c_t = b1 m^c + (1-b1) coef g_c: Delta = Delta_c + Delta_h, Delta_c = -lr P_t m^c_t / bc1;
        Delta_c_fresh uses this step's companion gradient only. First-order effects use d_H (ascent
        of the hard-solution log-likelihood objective): d_H^T Delta. a_h = -(m_t - m^c_t)/bc1 is the
        hard part of the momentum (an EMA of the hard reward-ascent direction); a_h^T Delta_c is the
        companion update's first-order effect along it. sgd_* are the same effects for a plain SGD
        step of the same lr (-lr coef d^T g)."""
        torch = self.torch
        grp = self.opt.param_groups[0]
        lr, (b1, b2), eps = grp["lr"], grp["betas"], grp["eps"]
        st0 = self.opt.state.get(self.params[0], {})
        t = (float(st0["step"]) if "step" in st0 else 0.0) + 1
        bc1, bc2 = 1 - b1 ** t, 1 - b2 ** t
        if g_c is not None and self.comp_m is None:
            self.comp_m = [self._pin(torch.zeros(p.shape, dtype=torch.bfloat16)) for p in self.params]
        dev = self.params[0].device
        z = lambda: torch.zeros((), dtype=torch.float64, device=dev)
        KEYS = ("du", "duc", "ducf", "uu", "ucuc", "uhuh", "ucuh", "ahuc", "ahah", "dd")
        S = {k: z() for k in KEYS}
        # Adam-scaled gradients of this step (owner 2026-11-30): g_c and g_h (clipped) divided by Adam's
        # denominator sqrt(v_t / bc2) + eps, with v_t including this step's gradient (what Adam applies).
        F = {}
        lay = {}
        none = [None] * len(self.params)
        dot = lambda a, b: torch.dot(a, b).double()
        with torch.no_grad():
            for L, M, p, gc, mc, dd in zip(self.layers, self.modules, self.params, g_c or none, self.comp_m or none, d or none):
                stp = self.opt.state.get(p, {})
                flat = lambda x: x.reshape(-1) if x is not None else None
                G, GC, MC, M0, V0, D = (flat(x) for x in (p.grad, gc, mc, stp.get("exp_avg"), stp.get("exp_avg_sq"), dd))
                la = lay.setdefault(L, [z(), z()])
                for s0 in range(0, G.numel(), CHUNK_ELEMS):
                    sl = slice(s0, s0 + CHUNK_ELEMS)
                    g = G[sl].float()
                    m = (M0[sl].float() * b1 if M0 is not None else 0.0) + (1 - b1) * g
                    v = (V0[sl].float() * b2 if V0 is not None else 0.0) + (1 - b2) * g * g
                    den = (v / bc2).sqrt_().add_(eps)
                    u = -lr * (m / bc1) / den
                    fa = F.setdefault(M, [z(), z(), z()])
                    gcs = GC[sl].float() * coef if GC is not None else None
                    ahg = (g - gcs) / den if gcs is not None else g / den
                    fa[1] += dot(ahg, ahg)
                    if gcs is not None:
                        acg = gcs / den
                        fa[0] += dot(acg, acg)
                        fa[2] += dot(acg, ahg)
                        del acg
                    del ahg, gcs
                    uc = ucf = mcf = None
                    if MC is not None:
                        mcf = MC[sl].to(dev).float() * b1
                        if GC is not None:
                            gcf = GC[sl].float() * coef
                            mcf = mcf + (1 - b1) * gcf
                            ucf = -lr * ((1 - b1) * gcf / bc1) / den
                        MC[sl].copy_(mcf)
                        uc = -lr * (mcf / bc1) / den
                    uh = u - uc if uc is not None else u
                    ah = -(m - mcf) / bc1 if mcf is not None else -m / bc1
                    S["uu"] += dot(u, u)
                    S["uhuh"] += dot(uh, uh)
                    S["ahah"] += dot(ah, ah)
                    if uc is not None:
                        S["ucuc"] += dot(uc, uc)
                        S["ucuh"] += dot(uc, uh)
                        S["ahuc"] += dot(ah, uc)
                    if D is not None:
                        df = D[sl].float()
                        S["dd"] += dot(df, df)
                        S["du"] += dot(df, u)
                        la[1] += dot(df, uh)
                        if uc is not None:
                            S["duc"] += dot(df, uc)
                            la[0] += dot(df, uc)
                        if ucf is not None:
                            S["ducf"] += dot(df, ucf)
        S = {k: float(v) for k, v in S.items()}
        cos = lambda num, a, b: num / math.sqrt(a * b) if a > 0 and b > 0 else None
        has_c = self.comp_m is not None
        F = {k: [float(x) for x in v] for k, v in F.items()}

        def fresh(keys):
            cc, hh, ch = (sum(F[k][i] for k in keys) for i in range(3))
            if not hard_signal:
                return {"norm_comp": math.sqrt(cc), "norm_hard": 0.0, "cos_comp_hard": None}
            return {"norm_comp": math.sqrt(cc), "norm_hard": math.sqrt(hh),
                    "cos_comp_hard": cos(ch, cc, hh) if g_c is not None else None}
        adam_step = fresh(list(F))
        adam_step["per_module"] = {k: fresh([k]) for k in sorted(F)}
        out = {"t": t, "clip_coef": coef, "lr": lr,
               "d_dot_u": S["du"], "d_dot_u_comp": S["duc"] if has_c else None,
               "d_dot_u_comp_fresh": S["ducf"] if g_c is not None else None,
               "d_dot_u_hard": S["du"] - S["duc"],
               "norm_u": math.sqrt(S["uu"]), "norm_u_comp": math.sqrt(S["ucuc"]), "norm_u_hard": math.sqrt(S["uhuh"]),
               "cos_u_H": cos(S["du"], S["uu"], S["dd"]),
               "cos_u_comp_H": cos(S["duc"], S["ucuc"], S["dd"]) if has_c else None,
               "cos_u_hard_H": cos(S["du"] - S["duc"], S["uhuh"], S["dd"]),
               "cos_u_comp_hard": cos(S["ucuh"], S["ucuc"], S["uhuh"]) if has_c else None,
               "ahard_dot_u_comp": S["ahuc"] if has_c else None,
               "cos_u_comp_ahard": cos(S["ahuc"], S["ucuc"], S["ahah"]) if has_c else None,
               "sgd_d_dot_comp": -lr * coef * tot["gcd"] if g_c is not None else None,
               "sgd_d_dot_hard": -lr * coef * (tot["gd"] - tot["gcd"]) if hard_signal else 0.0,
               "per_layer": {L: [float(a) if has_c else None, float(b)] for L, (a, b) in sorted(lay.items())},
               "comp_m_reset": self.comp_m_reset, "adam_step": adam_step}
        self.comp_m_reset = False
        return out

    # ---- hard direction and likelihood --------------------------------------------------------
    def hard_direction(self, sols: dict, round_: int):
        """sols: {hard_id: [(prompt_ids, comp_ids), ...]}. Sets self.d_H (bf16, on this device)."""
        torch = self.torch
        self.opt.zero_grad(set_to_none=True)
        n = len(sols)
        obj = 0.0
        for hid, seqs in sols.items():
            for p, c in seqs:
                lp = self.token_logps(p, c, grad=True)
                term = lp.mean() / (n * len(seqs))
                (-term).backward()   # descent on -likelihood
                obj += float(term.detach())
        self.lik_dir = obj   # the objective whose ascent gradient is d_H, at the weights d_H was taken
        self.d_H = [(-p.grad).detach().to(torch.bfloat16).clone() if p.grad is not None else None for p in self.params]
        self.opt.zero_grad(set_to_none=True)
        self.d_H_round = round_

    def _pin(self, x):
        return x.pin_memory() if self.device == "cuda" else x

    def offload_direction(self, to_cpu: bool):
        if self.d_H is not None:
            dev = "cpu" if to_cpu else self.device
            self.d_H = [x.to(dev, non_blocking=False) if x is not None else None for x in self.d_H]

    def likelihood(self, sols: dict) -> dict:
        """Mean token log-likelihood per hard problem (mean over its solutions), no gradient."""
        out = {}
        for hid, seqs in sols.items():
            vals = [float(self.token_logps(p, c, grad=False).mean()) for p, c in seqs]
            out[hid] = sum(vals) / len(vals)
        return out

    # ---- weights for vLLM, checkpoints ---------------------------------------------------------
    def weights_for_vllm(self):
        """(name, bf16 tensor) pairs with Hugging Face names, converted one tensor at a time."""
        for n, p in self.model.named_parameters():
            yield n, p.detach().to(self.torch.bfloat16)

    def snapshot_cpu(self) -> dict:
        """Copies of the weights and the optimizer state in CPU memory (a few seconds), so the
        checkpoint file can be written in the background while training continues."""
        cp = lambda v: v.detach().to("cpu", copy=True) if hasattr(v, "detach") else v
        sd = self.opt.state_dict()
        opt = {"state": {k: {kk: cp(vv) for kk, vv in st.items()} for k, st in sd["state"].items()},
               "param_groups": [dict(g) for g in sd["param_groups"]]}
        comp = [x.detach().to("cpu", copy=True) for x in self.comp_m] if self.comp_m is not None else None
        ema = ({"c": [x.to("cpu", copy=True) for x in self.ema_c],
                "h": [x.to("cpu", copy=True) for x in self.ema_h], "n": dict(self.ema_n)}
               if self.ema_c is not None else None)
        return {"model": {k: cp(v) for k, v in self.model.state_dict().items()}, "opt": opt, "comp_m": comp, "ema": ema}

    def save_snapshot(self, snap: dict, path: str, meta: dict):
        tmp = path + ".tmp"
        self.torch.save({"model": snap["model"], "opt": snap["opt"], "comp_m": snap.get("comp_m"), "ema": snap.get("ema"),
                         "meta": meta}, tmp)
        os.replace(tmp, path)

    def save(self, path: str, meta: dict):
        """Atomic: write path + '.tmp', then rename over path."""
        torch = self.torch
        tmp = path + ".tmp"
        ema = {"c": self.ema_c, "h": self.ema_h, "n": dict(self.ema_n)} if self.ema_c is not None else None
        torch.save({"model": self.model.state_dict(), "opt": self.opt.state_dict(), "comp_m": self.comp_m, "ema": ema,
                    "meta": meta}, tmp)
        os.replace(tmp, path)

    def load(self, path: str) -> dict:
        torch = self.torch
        ck = torch.load(path, map_location="cpu", weights_only=False)  # no second GPU copy
        self.model.load_state_dict(ck["model"])
        self.opt.load_state_dict(ck["opt"])
        em = ck.get("ema")
        if em is not None:
            self.ema_c = [x.to(self.device, torch.float32) for x in em["c"]]
            self.ema_h = [x.to(self.device, torch.float32) for x in em["h"]]
            self.ema_n = dict(em["n"])
        cm = ck.get("comp_m")
        if cm is not None:
            self.comp_m = [self._pin(x) for x in cm]
        elif self.track_update and ck["meta"].get("round", 0) > 0:
            # a checkpoint from before update tracking: the companion momentum restarts from zero
            self.comp_m, self.comp_m_reset = None, True
        return ck["meta"]

    def save_bf16(self, path: str):
        from safetensors.torch import save_file

        sd = {n: p.detach().to(self.torch.bfloat16).cpu().contiguous() for n, p in self.model.named_parameters()}
        save_file(sd, path + ".tmp")
        os.replace(path + ".tmp", path)
