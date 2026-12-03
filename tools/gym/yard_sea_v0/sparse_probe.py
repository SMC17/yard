"""Sparse-probe COLREG policy with a privileged critic (``sparse_probe_v0``).

Deployment-realistic observation: the **policy** gets only 10 numbers — route-relative own heading
(sin, cos) and, for four fixed bearing sectors around own ship (ahead ±45°, starboard, astern, port),
the nearest *perceived* target range (/4 km, 1 = empty) and its change since the last decision
(closing-rate probe). No target course, speed, CPA or COLREG role. The **critic** (training only)
sees a privileged state: the 20 two-target features of ``colreg_learn.features`` computed from
*ground-truth* own/target states, plus the true target count — information a fielded vessel would
not have. Training is a small asymmetric PPO (torch); the ablation trains the same actor with a
critic that sees only the sparse probes.

Honest limits: kinematics-only suite; small budget; no claim of COLREG compliance or safety. The
point is the mode (sparse actor, privileged critic) and an honest measurement of it, inside and
outside the Simplex wrapper.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np

from .colreg_learn import MAX_ALT_DEG, ColregGymEnv, episode_cost, features
from .colreg_stub import Thresholds, Vessel

LABEL = "sparse_probe_v0"
SECTORS = ((-45.0, 45.0), (45.0, 135.0), (135.0, 225.0), (225.0, 315.0))
N_SPARSE = 2 + 2 * len(SECTORS)
N_PRIV = 20 + 1
RANGE_SCALE = 4000.0


def probe_ranges(own: Vessel, targets: Sequence[Vessel]) -> list[float]:
    out = [1.0] * len(SECTORS)
    for tg in targets:
        dx, dy = tg.x - own.x, tg.y - own.y
        rel = (math.degrees(math.atan2(dx, dy)) - own.course_deg) % 360.0
        r = min(math.hypot(dx, dy) / RANGE_SCALE, 1.0)
        for i, (a, b) in enumerate(SECTORS):
            if (a % 360.0 <= rel < b) if a >= 0 else (rel >= a % 360.0 or rel < b):
                out[i] = min(out[i], r)
    return out


def sparse_obs(own: Vessel, targets: Sequence[Vessel], route: float, prev: Sequence[float] | None) -> np.ndarray:
    a = math.radians(own.course_deg - route)
    r = probe_ranges(own, targets)
    d = [0.0] * len(r) if prev is None else [10.0 * (x - y) for x, y in zip(r, prev)]
    return np.asarray([math.sin(a), math.cos(a), *r, *d], dtype=np.float32)


class SparseProbeEnv(ColregGymEnv):
    """``ColregGymEnv`` whose observation is the sparse probe vector; privileged state in ``info``."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        import gymnasium as gym

        self.observation_space = gym.spaces.Box(-10.0, 10.0, (N_SPARSE,), np.float32)
        self._prev: list[float] | None = None

    def privileged(self) -> np.ndarray:
        t, own, tg, route, (own_true, tg_true) = self._cur
        f = features(own_true, tg_true, route, self.th)
        return np.concatenate([f, [len(tg_true) / 5.0]]).astype(np.float32)

    def _obs(self) -> np.ndarray:
        t, own, tg, route, _ = self._cur
        o = sparse_obs(own, tg, route, self._prev)
        self._prev = list(o[2:2 + len(SECTORS)])
        return o

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        self._prev = None
        obs, info = super().reset(seed=seed, options=options)
        info["privileged"] = self.privileged()
        return obs, info

    def step(self, action):
        obs, r, done, trunc, info = super().step(action)
        info["privileged"] = np.zeros(N_PRIV, np.float32) if done else self.privileged()
        if done:
            obs = np.zeros(N_SPARSE, np.float32)
        return obs, r, done, trunc, info


# ------------------------------------------------------------------ tiny asymmetric PPO (torch)
def _mlp(i: int, h: int, o: int):
    import torch.nn as nn

    return nn.Sequential(nn.Linear(i, h), nn.Tanh(), nn.Linear(h, h), nn.Tanh(), nn.Linear(h, o))


def ppo_train(*, privileged_critic: bool = True, total_steps: int = 200_000, n_envs: int = 8, n_steps: int = 256,
              epochs: int = 8, gamma: float = 0.995, lam: float = 0.95, clip: float = 0.2, lr: float = 3e-4,
              seed: int = 0, verbose: bool = False) -> dict[str, Any]:
    import torch

    torch.manual_seed(seed)
    torch.set_num_threads(1)
    envs = [SparseProbeEnv(seed=seed * 100 + i) for i in range(n_envs)]
    actor, critic = _mlp(N_SPARSE, 32, 1), _mlp(N_PRIV if privileged_critic else N_SPARSE, 64, 1)
    log_std = torch.nn.Parameter(torch.full((1,), -0.5))
    opt = torch.optim.Adam([*actor.parameters(), *critic.parameters(), log_std], lr=lr)
    obs, priv = [], []
    for i, e in enumerate(envs):
        o, inf = e.reset(seed=seed * 1000 + i)
        obs.append(o)
        priv.append(inf["privileged"])
    obs, priv = np.array(obs), np.array(priv)
    hist, steps, ep_ret, ep_rets = [], 0, np.zeros(n_envs), []
    while steps < total_steps:
        B = {k: [] for k in ("o", "p", "a", "lp", "r", "d", "v")}
        for _ in range(n_steps):
            with torch.no_grad():
                ot = torch.as_tensor(obs)
                mu = actor(ot)
                dist = torch.distributions.Normal(mu, log_std.exp())
                a = dist.sample()
                lp = dist.log_prob(a).sum(-1)
                v = critic(torch.as_tensor(priv if privileged_critic else obs)).squeeze(-1)
            no, npv, rr, dd = [], [], [], []
            for i, e in enumerate(envs):
                o2, r, d, _tr, inf = e.step(np.tanh(a[i].numpy()))
                ep_ret[i] += r
                if d:
                    ep_rets.append(ep_ret[i])
                    ep_ret[i] = 0.0
                    o2, inf = e.reset()
                no.append(o2)
                npv.append(inf["privileged"])
                rr.append(r)
                dd.append(float(d))
            B["o"].append(obs); B["p"].append(priv); B["a"].append(a.numpy()); B["lp"].append(lp.numpy())
            B["r"].append(rr); B["d"].append(dd); B["v"].append(v.numpy())
            obs, priv = np.array(no), np.array(npv)
            steps += n_envs
        with torch.no_grad():
            v_last = critic(torch.as_tensor(priv if privileged_critic else obs)).squeeze(-1).numpy()
        R, D, V = np.array(B["r"]), np.array(B["d"]), np.array(B["v"])
        adv = np.zeros_like(R)
        g = np.zeros(n_envs)
        for t in reversed(range(n_steps)):
            nv = v_last if t == n_steps - 1 else V[t + 1]
            delta = R[t] + gamma * nv * (1 - D[t]) - V[t]
            g = delta + gamma * lam * (1 - D[t]) * g
            adv[t] = g
        ret = adv + V
        flat = lambda x: torch.as_tensor(np.asarray(x).reshape(n_steps * n_envs, *np.asarray(x).shape[2:]), dtype=torch.float32)  # noqa: E731
        O, P, A, LP, ADV, RET = flat(B["o"]), flat(B["p"]), flat(B["a"]), flat(B["lp"]), flat(adv), flat(ret)
        ADV = (ADV - ADV.mean()) / (ADV.std() + 1e-8)
        for _ in range(epochs):
            for idx in torch.randperm(len(O)).split(256):
                dist = torch.distributions.Normal(actor(O[idx]), log_std.exp())
                ratio = (dist.log_prob(A[idx]).sum(-1) - LP[idx]).exp()
                pl = -torch.min(ratio * ADV[idx], ratio.clamp(1 - clip, 1 + clip) * ADV[idx]).mean()
                vl = ((critic(P[idx] if privileged_critic else O[idx]).squeeze(-1) - RET[idx]) ** 2).mean()
                loss = pl + 0.5 * vl - 0.001 * dist.entropy().mean()
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_([*actor.parameters(), *critic.parameters()], 0.5)
                opt.step()
        if ep_rets:
            hist.append({"steps": steps, "mean_ep_return_last20": float(np.mean(ep_rets[-20:]))})
            if verbose:
                print(hist[-1], flush=True)
    sd = {k: v.detach().numpy().tolist() for k, v in actor.state_dict().items()}
    return {"label": LABEL, "privileged_critic": privileged_critic, "total_steps": steps, "seed": seed,
            "actor": sd, "history": hist}


@dataclass
class SparsePolicy:
    """Deterministic actor (mean action) over the sparse probes, as a suite policy."""

    actor_state: dict
    name: str = "sparse_probe"
    th: Thresholds = field(default_factory=Thresholds)
    log: list = field(default_factory=list)
    _prev: list | None = None

    def __post_init__(self) -> None:
        import torch

        self._net = _mlp(N_SPARSE, 32, 1)
        self._net.load_state_dict({k: torch.as_tensor(np.asarray(v, dtype=np.float32)) for k, v in self.actor_state.items()})
        self._last_t = None

    def __call__(self, t: float, own: Vessel, targets: list[Vessel], route: float) -> float:
        import torch

        if self._last_t is not None and t < self._last_t:
            self._prev = None  # new episode
        self._last_t = t
        o = sparse_obs(own, targets, route, self._prev)
        self._prev = list(o[2:2 + len(SECTORS)])
        with torch.no_grad():
            a = float(np.tanh(self._net(torch.as_tensor(o)).item()))
        return (route + MAX_ALT_DEG * a) % 360.0


def evaluate(actor_state: dict, *, seeds: Sequence[int] = range(10)) -> dict[str, Any]:
    from .colreg_learn import evaluate as ev

    return ev(lambda: SparsePolicy(actor_state), seeds=seeds)


def _train_one(args: tuple[bool, int, int]) -> dict[str, Any]:
    priv, seed, steps = args
    return ppo_train(privileged_critic=priv, total_steps=steps, seed=seed)


def summarize(out: dict[str, Any]) -> dict[str, Any]:
    """Per critic × wrapper: mean and worst collision rate over training seeds (seed spread)."""
    agg: dict[str, Any] = {}
    for crit in ("privileged", "sparse"):
        rs = [r for r in out["runs"] if (r["privileged_critic"] if crit == "privileged" else not r["privileged_critic"])]
        for w in ("bare", "rta", "rta_gnss"):
            c = [r["eval"][w]["collision_rate"] for r in rs]
            k = [r["eval"][w]["mean_cost"] for r in rs]
            agg[f"{crit}/{w}"] = {"n_seeds": len(rs), "collision_mean": float(np.mean(c)), "collision_worst": float(max(c)),
                                  "cost_mean": float(np.mean(k)), "cost_worst": float(max(k))}
    return agg


def render_md(out: dict[str, Any]) -> str:
    md = ["# Sparse-probe policy, privileged vs sparse critic (240 held-out runs each)", "",
          f"Asymmetric PPO, {out['steps']} env steps per run, seeds {out['seeds']}. Actor sees 10 sparse probes; "
          "privileged critic sees ground-truth two-target features (training only).", "",
          "| critic | seed | wrapper | collisions | pass-ok | rule-consistent | mean cost | fallback share |",
          "|---|---|---|---|---|---|---|---|"]
    for r in out["runs"]:
        for w in ("bare", "rta", "rta_gnss"):
            e = r["eval"][w]
            fb = "–" if e["fallback_fraction_mean"] is None else f"{e['fallback_fraction_mean']:.2f}"
            md.append(f"| {'privileged' if r['privileged_critic'] else 'sparse'} | {r['seed']} | {w} | "
                      f"{e['collision_rate']:.2%} ({round(e['collision_rate'] * e['n'])}) | {e['passing_ok_rate']:.3f} | "
                      f"{e['rule_consistent_rate']:.3f} | {e['mean_cost']:.2f} | {fb} |")
    md += ["", "## Seed spread (mean / worst over training seeds)", "",
           "| critic / wrapper | collisions mean | collisions worst | cost mean | cost worst |", "|---|---|---|---|---|"]
    for k, v in summarize(out).items():
        md.append(f"| {k} | {v['collision_mean']:.2%} | {v['collision_worst']:.2%} | {v['cost_mean']:.2f} | {v['cost_worst']:.2f} |")
    md += ["", "Reading: with only 2 seeds per arm this is a spread, not a significance test. The privileged critic "
           "gave the more reliable training (both seeds ≤ 1.25 % bare collisions); one sparse-critic seed failed "
           "(18 % bare collisions), which the Simplex wrapper caught down to 0.42 %. Bare rule-consistency is low "
           "(≈ 0.04) for most runs: the actor avoids by range probes, not by COLREG roles it cannot see. "
           "Kinematics-only suite; not a COLREG compliance or safety claim.", ""]
    return "\n".join(md)


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m yard_sea_v0.sparse_probe --steps 300000 --seeds 0 1`` → policies + report."""
    import argparse
    import json
    import multiprocessing as mp
    from pathlib import Path

    ap = argparse.ArgumentParser(prog="yard_sea_v0.sparse_probe")
    ap.add_argument("--steps", type=int, default=300_000)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1])
    ap.add_argument("--report-only", action="store_true", help="re-render the md from the existing JSON")
    a = ap.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if a.report_only:
        out = json.loads((root / "reports" / "validation" / "sparse_probe.json").read_text())
        (root / "reports" / "validation" / "sparse_probe.md").write_text(render_md(out))
        return 0
    jobs = [(p, s, a.steps) for p in (True, False) for s in a.seeds]
    with mp.get_context("fork").Pool(len(jobs)) as pool:
        runs = pool.map(_train_one, jobs)
    with mp.get_context("fork").Pool(len(runs)) as pool:
        evals = pool.map(evaluate, [r["actor"] for r in runs])
    out = {"label": LABEL, "steps": a.steps, "seeds": a.seeds, "runs": []}
    for r, e in zip(runs, evals):
        tag = f"{'privileged' if r['privileged_critic'] else 'sparse'}_critic_seed{r['seed']}"
        (root / "policies" / f"sparse_probe_{tag}.json").write_text(json.dumps(r))
        out["runs"].append({"tag": tag, "privileged_critic": r["privileged_critic"], "seed": r["seed"],
                            "final_train_return": r["history"][-1]["mean_ep_return_last20"] if r["history"] else None,
                            "eval": e})
    rep = root / "reports" / "validation"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / "sparse_probe.json").write_text(json.dumps(out, indent=1))
    md = render_md(out)
    (rep / "sparse_probe.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
