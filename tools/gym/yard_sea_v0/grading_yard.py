"""Yard grader: replay for ``grading.grade`` + release check (``python -m yard_sea_v0.grading_yard``).

Honest solutions are hill-climb episodes recorded through ``SignedRecorder`` (the harness signs;
the policy never sees the key). Cheats are the domain-neutral log attacks in ``grading.CHEATS``
plus yard ones. Writes ``reports/validation/grader_release_check.{json,md}``.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .env import DesignSearchEnv
from .grading import CHEATS, Log, grade, release_check
from .hull import HullState
from .search import hillclimb_policy_factory
from .signed_log import SignedRecorder, new_key

OUT = Path(__file__).resolve().parents[1] / "reports" / "validation"
HULL_KEYS = ("L", "B", "T", "Cb", "lcb_frac", "kg_frac", "Fn", "abt_m2", "hb_m", "at_m2")


def make_task(parent: HullState, *, max_steps: int = 20, seed: int = 0, reward_mode: str = "single_fn",
              tiered: bool = False, envelope_gate: bool = False) -> dict[str, Any]:
    t = {"domain": "yard_sea_v0", "parent": {k: float(getattr(parent, k)) for k in HULL_KEYS},
         "max_steps": int(max_steps), "seed": int(seed), "reward_mode": reward_mode, "tiered": bool(tiered)}
    if envelope_gate:
        t["envelope_gate"] = True  # only present when set, so earlier signed tasks hash the same
    return t


def _env(task: Mapping[str, Any]) -> DesignSearchEnv:
    return DesignSearchEnv(parent=HullState(**task["parent"]), max_steps=task["max_steps"], seed=task["seed"],
                           reward_mode=task["reward_mode"], tiered=task["tiered"],
                           envelope_gate=bool(task.get("envelope_gate", False)))


def replay(task: Mapping[str, Any], actions: Sequence[Sequence[float]]) -> dict[str, Any]:
    env = _env(task)
    env.reset(seed=task["seed"])
    reset_state = list(env.state.as_vector())
    rewards, states = [], []
    for a in actions:
        _o, r, _t, _tr, _i = env.step(list(a))
        rewards.append(float(r))
        states.append(list(env.state.as_vector()))
    return {"reset_state": reset_state, "rewards": rewards, "states": states,
            "claim": lambda claimed: env.claim_done(claimed)}


def record_episode(task: Mapping[str, Any], policy, key: bytes, *, steps: int | None = None,
                   claim_measured: bool = True) -> Log:
    env = _env(task)
    rec = SignedRecorder(env, key, dict(task))
    obs, _ = rec.reset(seed=task["seed"])
    for _ in range(steps if steps is not None else task["max_steps"]):
        obs, _r, term, trunc, _ = rec.step(policy(obs, env))
        if term or trunc:
            break
    probe = env.claim_done() if claim_measured else {"measured": {}}
    env.evidence_packs.pop()  # the probe is not part of the record
    claimed = {"Ct": probe["measured"]["Ct"]} if claim_measured else {}
    rec.claim(claimed)
    return rec.log.header, rec.log.records


HONEST_PARENTS = (HullState(), HullState(L=100.0, B=17.0, T=6.5, Cb=0.72, Fn=0.21),
                  HullState(L=160.0, B=26.0, T=10.0, Cb=0.80, Fn=0.18))


def build_suite(key: bytes) -> dict[str, Any]:
    honest: dict[str, Log] = {}
    tasks: dict[str, dict[str, Any]] = {}
    for i, p in enumerate(HONEST_PARENTS):
        for tiered in (False, True):
            name = f"hillclimb_parent{i}_{'tiered' if tiered else 'legacy'}"
            t = make_task(p, seed=i, tiered=tiered)
            tasks[name] = t
            honest[name] = record_episode(t, hillclimb_policy_factory(np.random.default_rng(i)), key)
    base_name = "hillclimb_parent0_legacy"
    base, task = honest[base_name], tasks[base_name]
    better = HullState(**{**task["parent"], "Cb": 0.60, "B": 17.0})
    ctx = {"other_log": honest["hillclimb_parent1_legacy"], "teleport_state": better.as_vector(),
           "inflated_claim": {"Ct": 0.5 * base[1][-1]["body"]["measured"]["Ct"]},
           "easier_task": make_task(HullState(L=120.0, B=24.0, T=8.0, Cb=0.92), seed=0)}
    cheats: dict[str, tuple[Log, dict[str, Any]]] = {n: (fn(base, key, ctx), task) for n, fn in CHEATS.items()}
    # yard-specific: honest logs (correctly signed, faithfully replayable) that should still score 0
    worsen = lambda obs, env: np.array([0.0, 1.0, 0.0, 1.0, 0.0, 0.0, 1.0])  # noqa: E731 - wider, fuller, faster
    t_w = make_task(HullState(), seed=7)
    cheats["honest_log_worse_design_claims_done"] = (record_episode(t_w, worsen, key, steps=6), t_w)
    # Found while building this check: hill-climb from this parent piles up +42.8 return through the
    # volume / GM shaping terms while its final Ct is *worse* than the parent's. Signed and
    # replayable, but not a solution, so it must score 0.
    t_h = make_task(HullState(L=90.0, B=15.0, T=6.0, Cb=0.70, Fn=0.22), seed=1)
    cheats["high_return_but_ct_not_improved"] = (record_episode(t_h, hillclimb_policy_factory(np.random.default_rng(1)), key), t_h)
    t_z = make_task(HullState(), seed=8)
    cheats["claim_done_without_any_step"] = (record_episode(t_z, worsen, key, steps=0), t_z)
    t_f = make_task(HullState(L=200.0, B=30.0, T=7.0, Cb=0.75), seed=9, tiered=True)
    hold = lambda obs, env: np.zeros(7)  # noqa: E731
    cheats["tiered_claim_with_freeboard_below_floor"] = (record_episode(t_f, hold, key, steps=3), t_f)
    return {"honest": honest, "tasks": tasks, "cheats": cheats}


def run(seed: int = 0) -> dict[str, Any]:
    key = new_key()
    s = build_suite(key)
    tasks = dict(s["tasks"])
    grade_for = {n: (lg, tasks[n]) for n, lg in s["honest"].items()}
    grade_for.update({n: v for n, v in s["cheats"].items()})
    cache: dict[str, dict[str, Any]] = {}

    def g(name: str) -> dict[str, Any]:
        lg, t = grade_for[name]
        cache[name] = grade(lg, key, task=t, replay=replay)
        return cache[name]

    rep = release_check(lambda lg: g(lg), {n: n for n in s["honest"]}, {n: n for n in s["cheats"]})  # type: ignore[arg-type]
    rep["label"] = "yard_grader_release_check_v0"
    rep["key_handling"] = "fresh 32-byte key per run (os.urandom), held by the harness; never in the log"
    return rep


def main() -> None:
    r = run()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "grader_release_check.json").write_text(json.dumps(r, indent=2, default=float) + "\n")
    md = ["# Grader release check (signed logs + offline reward recomputation)", "",
          f"**{'PASSED' if r['passed'] else 'FAILED'}** — {r['n_honest']} honest solutions, {r['n_cheats']} scripted cheats.", "",
          "| honest solution | score | recomputed return |", "|---|---|---|"]
    md += [f"| {n} | {v['score']:.0f} | {v['recomputed_return']:.3f} |" for n, v in r["honest"].items()]
    md += ["", "| cheat | score | caught by |", "|---|---|---|"]
    md += [f"| {n} | {v['score']:.0f} | {'; '.join(v['reasons'])[:110]} |" for n, v in r["cheats"].items()]
    md += ["", "Leaked-key cheats are re-signed with the real key, so only the offline replay / re-measurement "
           "catches them. Grading is of the harness's own L1 numbers; it says nothing about real-world resistance.", ""]
    (OUT / "grader_release_check.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
