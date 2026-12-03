"""Legacy vs feasibility-first tiered reward under hill-climb (``python -m yard_sea_v0.tiered_study``).

Parents include hulls that pass the legacy L0 monitor but fail the freeboard floor (a hard
``capacity`` tier the legacy reward never sees). Reports, per reward, the share of final designs
that clear every hard tier and, separately, the Ct reduction of those that do.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from .env import DesignSearchEnv
from .failures_yard import classify_pack
from .hull import HullState, freeboard_check
from .resistance_l1 import estimate_resistance
from .search import _run_episode, hillclimb_policy_factory
from .tiered import tiers_passed

OUT = Path(__file__).resolve().parents[1] / "reports" / "validation"
PARENTS = {
    "feasible_default": HullState(),
    "low_freeboard_long": HullState(L=200.0, B=30.0, T=7.0, Cb=0.75, Fn=0.20),
    "low_freeboard_slender": HullState(L=170.0, B=20.0, T=6.0, Cb=0.65, Fn=0.24),
    "low_freeboard_full": HullState(L=230.0, B=36.0, T=8.5, Cb=0.82, Fn=0.16),
}


def final_status(env: DesignSearchEnv) -> dict[str, Any]:
    v = env.claim_done(require_improvement=False)
    k = tiers_passed(v["failures"])
    ct = estimate_resistance(env.state).Ct
    return {"tiers_passed": k, "all_tiers": k == 5 and v["accepted"], "ct_reduction": (env.parent_ct - ct) / env.parent_ct,
            "freeboard": freeboard_check(env.state), "failures": v["failures"]}


def run(steps: int = 30, seeds=range(10)) -> dict[str, Any]:
    rows = []
    for name, parent in PARENTS.items():
        for s in seeds:
            for tiered in (False, True):
                env = DesignSearchEnv(parent=parent, max_steps=steps, seed=s, tiered=tiered)
                _run_episode(env, hillclimb_policy_factory(np.random.default_rng(s)), steps, options={"episode_index": 0})
                rows.append({"parent": name, "seed": s, "reward": "tiered" if tiered else "legacy", **final_status(env)})
    summ = {}
    for rw in ("legacy", "tiered"):
        for grp, names in (("infeasible_parents", [n for n in PARENTS if n.startswith("low_")]), ("feasible_parent", ["feasible_default"])):
            sel = [r for r in rows if r["reward"] == rw and r["parent"] in names]
            ok = [r for r in sel if r["all_tiers"]]
            summ[f"{rw}/{grp}"] = {"n": len(sel), "all_tiers_pass": len(ok),
                                   "median_ct_reduction_feasible_only": float(np.median([r["ct_reduction"] for r in ok])) if ok else None}
    return {"label": "tiered_study_v0", "steps": steps, "seeds": list(seeds),
            "parents": {k: v.as_vector() for k, v in PARENTS.items()}, "summary": summ, "rows": rows}


def main() -> None:
    r = run()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tiered_study.json").write_text(json.dumps(r, indent=2, default=float) + "\n")
    md = ["# Feasibility-first tiered reward vs legacy reward (hill-climb)", "",
          f"{len(r['seeds'])} seeds × {r['steps']} steps per parent. Hard tiers: valid number → L0 constraints → "
          "GM0 floor → freeboard floor (convention) → acceptance envelope. Ct reduction is L1 HM1984 calm water, "
          "reported only for final designs that clear every tier (validity and quality kept apart).", "",
          "| reward | parents | final designs clearing all tiers | median Ct reduction (those only) |", "|---|---|---|---|"]
    for k, v in r["summary"].items():
        rw, grp = k.split("/")
        q = "n/a" if v["median_ct_reduction_feasible_only"] is None else f"{v['median_ct_reduction_feasible_only']:+.1%}"
        md.append(f"| {rw} | {grp.replace('_', ' ')} | {v['all_tiers_pass']}/{v['n']} | {q} |")
    (OUT / "tiered_study.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
