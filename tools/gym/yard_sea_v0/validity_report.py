"""Validity vs quality report for random and hill-climb search (``python -m yard_sea_v0.validity_report``).

Writes ``reports/validation/validity_quality.{json,md}``: per policy, the validity rate of
every step evaluation (typed-failure histogram, Wilson 95 % interval) and, separately, the
quality of valid evaluations only (relative calm-water Ct reduction vs the parent, L1).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from .env import DesignSearchEnv
from .failures import validity_quality_report
from .hull import HullState
from .search import hillclimb_policy_factory, random_policy_factory

OUT = Path(__file__).resolve().parents[1] / "reports" / "validation"
PARENTS = (
    HullState(),
    HullState(L=90.0, B=15.0, T=6.0, Cb=0.70, Fn=0.22),
    HullState(L=160.0, B=26.0, T=10.0, Cb=0.80, Fn=0.18),
)


def rows_for(policy_name: str, *, steps: int = 30, seeds=range(3)) -> list[dict[str, Any]]:
    rows = []
    for i, parent in enumerate(PARENTS):
        for s in seeds:
            rng = np.random.default_rng(1000 * i + s)
            pol = (random_policy_factory if policy_name == "random" else hillclimb_policy_factory)(rng)
            env = DesignSearchEnv(parent=parent, max_steps=steps, seed=s)
            env.reset(seed=s)
            obs = env._obs()
            for _ in range(steps):
                obs, _r, term, trunc, info = env.step(pol(obs, env))
                pack = env.evidence_packs[-1]
                ct = (pack.get("resistance") or {}).get("Ct")
                q = None if ct is None else (env.parent_ct - ct) / env.parent_ct
                rows.append({"parent": i, "seed": s, "failures": pack["failures"], "quality": q})
                if term or trunc:
                    break
    return rows


def run(steps: int = 30) -> dict[str, Any]:
    out = {"label": "validity_quality_v0", "steps": steps, "parents": [p.as_vector() for p in PARENTS],
           "quality": "relative calm-water Ct reduction vs parent (L1 HM1984), valid steps only", "policies": {}}
    for name in ("random", "hillclimb"):
        out["policies"][name] = validity_quality_report(rows_for(name, steps=steps))
    return out


def main() -> None:
    r = run()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "validity_quality.json").write_text(json.dumps(r, indent=2) + "\n")
    md = ["# Validity vs quality (typed failures)", "", f"3 parents × 3 seeds × {r['steps']} steps per policy. "
          "Validity = step produced a usable, accepted, in-range number with no typed failure (freeboard floor "
          "is a labelled convention). Quality = relative Ct reduction vs parent over valid steps only.", "",
          "| policy | evaluations | validity rate (95 % CI) | failures by type | quality median | quality best |",
          "|---|---|---|---|---|---|"]
    for name, rep in r["policies"].items():
        v, q = rep["validity"], rep["quality_valid_only"]
        ft = ", ".join(f"{k} {c}" for k, c in sorted(v["rows_with_failure_type"].items())) or "none"
        md.append(f"| {name} | {v['n']} | {v['rate']:.1%} ({v['wilson95'][0]:.1%}–{v['wilson95'][1]:.1%}) | {ft} | "
                  f"{q['median']:+.2%} | {q['best']:+.2%} |")
    md += ["", "Validity and quality are separate questions: a policy can raise quality by gambling on invalid "
           "steps, which only shows up in the validity column.", ""]
    (OUT / "validity_quality.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
