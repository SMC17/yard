"""Demo: COLREG avoidance under GNSS spoofing — bare policies vs Simplex RTA vs RTA + GNSS integrity.

``python -m demos.colreg_safety`` (from ``tools/gym``; ≈ 2 min). Writes ``demos/results/colreg_safety/``:
``collisions.png``, ``spoof_track.png``, ``report.md``, ``summary.json``, ``evidence.jsonl``.

Three policies × three wrappers on the kinematic COLREG suite (6 encounter kinds × 6 variants,
including the GNSS ``gnss_spoof_ramp`` / ``gnss_glitch`` faults, × 10 seeds = 360 runs per cell):

* policies: the rule-based baseline controller, the shipped learned set-based policy
  (``policies/colreg_set_v0.json``) and an untrusted stand-in that ignores traffic;
* wrappers: none (bare), Simplex RTA (CPA monitor → verified fallback), Simplex RTA + GNSS
  integrity monitor (innovation χ² test → dead reckoning on a flagged fix).

One spoof-ramp scenario is replayed with full traces to show the mechanism: the perceived position
drifts off the true one, and the integrity monitor stops the controller from trusting it.
Honest limits: point-mass kinematics, scripted targets, conventions for thresholds; not a COLREG
compliance claim, not a safety case, not a GNSS receiver model.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np

from yard_sea_v0.colreg_learn import episode_cost, load_set
from yard_sea_v0.colreg_suite import ALL_VARIANTS, KINDS, generate, run_suite, simulate_iter
from yard_sea_v0.runtime_assurance import ColregRTA, GnssIntegrityMonitor, HoldCoursePolicy
from yard_sea_v0.colreg_suite import BaselineColregController

from ._common import out_dir, plt, provenance, showcase, write_jsonl

NAME = "colreg_safety"
SEEDS = tuple(range(10))
POLICIES = {"rule_baseline": BaselineColregController, "learned_set_v0": load_set,
            "untrusted_hold_course": HoldCoursePolicy}
WRAPPERS = {"bare": None, "simplex_rta": ColregRTA,
            "simplex_rta+gnss_integrity": lambda: ColregRTA(gnss_monitor=GnssIntegrityMonitor())}
SPOOF = ("gnss_spoof_ramp", "gnss_glitch")


def _cell(rs: list[dict[str, Any]]) -> dict[str, Any]:
    if not rs:
        return {"n": 0}
    fb = [r["runtime_assurance"]["fallback_fraction"] for r in rs if r.get("runtime_assurance")]
    return {"n": len(rs), "collisions": int(sum(r["collision"] for r in rs)),
            "collision_rate": float(np.mean([r["collision"] for r in rs])),
            "passing_ok_rate": float(np.mean([r["passing_ok"] for r in rs])),
            "rule_consistent_rate": float(np.mean([r["rule_consistent"] for r in rs])),
            "min_range_m_p05": float(np.percentile([r["min_range_m"] for r in rs], 5)),
            "mean_cost": float(np.mean([episode_cost(r) for r in rs])),
            "fallback_fraction_mean": float(np.mean(fb)) if fb else None}


def _run_cell(cell: tuple[str, str]) -> list[dict[str, Any]]:
    pn, wn = cell
    return run_suite(seeds=SEEDS, variants=ALL_VARIANTS, policy_factory=POLICIES[pn],
                     wrapper_factory=WRAPPERS[wn])["results"]


def traced(kind: str, seed: int, variant: str, policy, wrapper) -> dict[str, Any]:
    sc = generate(kind, seed, variant)
    gen = simulate_iter(sc, wrapper=wrapper, meta=policy, expose_truth=True)
    tr = {"t": [], "own_true": [], "own_perceived": [], "targets": []}
    try:
        obs = next(gen)
        while True:
            t, own_p, tg_p, route, (own_t, tg_t) = obs
            tr["t"].append(t)
            tr["own_true"].append((own_t.x, own_t.y))
            tr["own_perceived"].append((own_p.x, own_p.y))
            tr["targets"].append([(v.x, v.y) for v in tg_t])
            obs = gen.send(policy(t, own_p, tg_p, route))
    except StopIteration as stop:
        res = stop.value
    return {"trace": tr, "result": res}


def main() -> dict[str, Any]:
    d = out_dir(NAME)
    p = plt()
    rows, results = [provenance(NAME, seeds=list(SEEDS), kinds=list(KINDS), variants=list(ALL_VARIANTS))], {}
    import multiprocessing as mp

    cells = [(pn, wn) for pn in POLICIES for wn in WRAPPERS]
    with mp.get_context("fork").Pool(min(len(cells), max(1, mp.cpu_count()))) as pool:
        outs = pool.map(_run_cell, cells)
    for (pn, wn), res in zip(cells, outs):
            results[(pn, wn)] = res
            for x in res:
                rows.append({"type": "run", "policy": pn, "wrapper": wn, "kind": x["scenario"]["kind"],
                             "variant": x["scenario"]["variant"], "seed": x["scenario"]["seed"],
                             "collision": x["collision"], "min_range_m": x["min_range_m"], "passing_ok": x["passing_ok"],
                             "rule_consistent": x["rule_consistent"],
                             "fallback_fraction": (x.get("runtime_assurance") or {}).get("fallback_fraction")})
    summ: dict[str, Any] = {}
    for (pn, wn), rs in results.items():
        summ[f"{pn}/{wn}"] = {"all": _cell(rs),
                              "spoof_variants": _cell([r for r in rs if r["scenario"]["variant"] in SPOOF]),
                              "other_variants": _cell([r for r in rs if r["scenario"]["variant"] not in SPOOF])}
    # ---------------------------------------------------------------- collisions bar chart
    fig, axs = p.subplots(1, 2, figsize=(10.5, 3.9), sharey=True)
    cols = ["tab:red", "tab:orange", "tab:blue"]
    for ax, grp, title in zip(axs, ("other_variants", "spoof_variants"),
                              ("nominal / degraded / comms-loss variants", "GNSS spoof-ramp + glitch variants")):
        x = np.arange(len(POLICIES))
        for i, (wn, c) in enumerate(zip(WRAPPERS, cols)):
            v = [summ[f"{pn}/{wn}"][grp]["collision_rate"] * 100 for pn in POLICIES]
            n = [summ[f"{pn}/{wn}"][grp]["collisions"] for pn in POLICIES]
            b = ax.bar(x + (i - 1) * 0.27, v, 0.27, color=c, label=wn)
            for rect, k in zip(b, n):
                ax.text(rect.get_x() + rect.get_width() / 2, rect.get_height() + 0.5, str(k), ha="center", fontsize=7)
        ax.set_xticks(x, list(POLICIES), fontsize=8)
        ax.set_title(f"{title} (n = {summ['rule_baseline/bare'][grp]['n']} per bar)", fontsize=9)
    axs[0].set_ylabel("collision rate [%] (count on bar)")
    axs[0].legend(fontsize=8)
    fig.suptitle("Kinematic COLREG suite: collisions by policy and runtime-assurance wrapper")
    fig.tight_layout()
    f1 = d / "collisions.png"
    fig.savefig(f1)
    p.close(fig)
    # ---------------------------------------------------------------- one spoof scenario, traced
    pick = None
    for pn in ("rule_baseline", "learned_set_v0"):
        bad = [r for r in results[(pn, "simplex_rta")] if r["scenario"]["variant"] == "gnss_spoof_ramp" and r["collision"]]
        bad = bad or [r for r in results[(pn, "bare")] if r["scenario"]["variant"] == "gnss_spoof_ramp" and r["collision"]]
        if bad:
            s = bad[0]["scenario"]
            pick = (pn, s["kind"], s["seed"])
            break
    if pick is None:
        pick = ("rule_baseline", "crossing_starboard", 0)
    pn, kind, seed = pick
    fig, axs = p.subplots(1, 3, figsize=(12, 4.2))
    traces = {}
    for ax, (wn, wf) in zip(axs, WRAPPERS.items()):
        tr = traced(kind, seed, "gnss_spoof_ramp", POLICIES[pn](), wf() if wf else None)
        traces[wn] = tr
        T = tr["trace"]
        ot, op = np.array(T["own_true"]), np.array(T["own_perceived"])
        ax.plot(ot[:, 0], ot[:, 1], "k-", lw=1.6, label="own ship (true)")
        ax.plot(op[:, 0], op[:, 1], "k:", lw=1.0, label="own ship (GNSS-perceived)")
        for j in range(len(T["targets"][0])):
            tg = np.array([q[j] for q in T["targets"]])
            ax.plot(tg[:, 0], tg[:, 1], "-", color="tab:purple", lw=1.0, label="target (true)" if j == 0 else None)
        res = tr["result"]
        ax.set_title(f"{wn}\nmin range {res['min_range_m']:.0f} m, collision={res['collision']}", fontsize=9)
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_xlabel("x east [m]")
    axs[0].set_ylabel("y north [m]")
    axs[0].legend(fontsize=7, loc="best")
    fig.suptitle(f"gnss_spoof_ramp, {kind}, seed {seed}, policy {pn}: same scenario, three wrappers")
    fig.tight_layout()
    f2 = d / "spoof_track.png"
    fig.savefig(f2)
    p.close(fig)
    for wn, tr in traces.items():
        rows.append({"type": "traced_example", "policy": pn, "kind": kind, "seed": seed, "variant": "gnss_spoof_ramp",
                     "wrapper": wn, "min_range_m": tr["result"]["min_range_m"], "collision": tr["result"]["collision"],
                     "max_position_error_m": float(np.max(np.hypot(*(np.array(tr["trace"]["own_true"]) -
                                                                      np.array(tr["trace"]["own_perceived"])).T)))})
    write_jsonl(d / "evidence.jsonl", rows)
    # ---------------------------------------------------------------- report
    md = [f"# Demo: COLREG avoidance under GNSS spoofing ({NAME})", "",
          "Command: `python -m demos.colreg_safety` (from `tools/gym`), or `make demo-colreg`.", "",
          f"Kinematic suite: {len(KINDS)} encounter kinds × {len(ALL_VARIANTS)} variants × {len(SEEDS)} seeds = "
          f"{len(KINDS) * len(ALL_VARIANTS) * len(SEEDS)} runs per policy × wrapper cell.", "",
          "| policy | wrapper | collisions (all) | collisions (spoof/glitch) | pass-ok | rule-consistent | 5th-pct min range | fallback share |",
          "|---|---|---|---|---|---|---|---|"]
    for k, v in summ.items():
        pn_, wn_ = k.split("/")
        a, s = v["all"], v["spoof_variants"]
        fb = "–" if a["fallback_fraction_mean"] is None else f"{a['fallback_fraction_mean']:.2f}"
        md.append(f"| {pn_} | {wn_} | {a['collisions']}/{a['n']} ({a['collision_rate']:.1%}) | {s['collisions']}/{s['n']} | "
                  f"{a['passing_ok_rate']:.3f} | {a['rule_consistent_rate']:.3f} | {a['min_range_m_p05']:.0f} m | {fb} |")

    def c(pn_, wn_, g="all"):
        return summ[f"{pn_}/{wn_}"][g]["collisions"]

    md += ["", "What the numbers say:", "",
           f"* The untrusted stand-in collides {c('untrusted_hold_course', 'bare')}× bare; Simplex RTA takes it to "
           f"{c('untrusted_hold_course', 'simplex_rta')} and RTA + GNSS integrity to "
           f"{c('untrusted_hold_course', 'simplex_rta+gnss_integrity')} — in this suite the wrapper, not the policy, carries the avoidance.",
           f"* Spoof/glitch variants: plain Simplex RTA leaves rule baseline {c('rule_baseline', 'simplex_rta', 'spoof_variants')}, "
           f"learned {c('learned_set_v0', 'simplex_rta', 'spoof_variants')}, stand-in "
           f"{c('untrusted_hold_course', 'simplex_rta', 'spoof_variants')} collisions out of "
           f"{summ['rule_baseline/bare']['spoof_variants']['n']}; with the GNSS integrity monitor "
           f"{c('rule_baseline', 'simplex_rta+gnss_integrity', 'spoof_variants')} / "
           f"{c('learned_set_v0', 'simplex_rta+gnss_integrity', 'spoof_variants')} / "
           f"{c('untrusted_hold_course', 'simplex_rta+gnss_integrity', 'spoof_variants')}. Small counts: the honest "
           "reading is that the CPA monitor cannot catch a hazard it is fed a spoofed position for, and the integrity "
           "monitor closes that gap in this suite.",
           f"* The price: with the integrity monitor the fallback controller is in charge "
           f"{summ['rule_baseline/simplex_rta+gnss_integrity']['all']['fallback_fraction_mean']:.0%}–"
           f"{summ['untrusted_hold_course/simplex_rta+gnss_integrity']['all']['fallback_fraction_mean']:.0%} of the time "
           f"vs {min(summ[f'{q}/simplex_rta']['all']['fallback_fraction_mean'] for q in POLICIES):.0%}–"
           f"{max(summ[f'{q}/simplex_rta']['all']['fallback_fraction_mean'] for q in POLICIES):.0%} for plain RTA: "
           "fewer collisions bought with more time off the primary controller.",
           f"* Traced example (`spoof_track.png`): {pn}, {kind}, seed {seed}, gnss_spoof_ramp. Min range "
           + ", ".join(f"{w} {traces[w]['result']['min_range_m']:.0f} m" for w in WRAPPERS)
           + ". The perceived track walks off the true one; the policy steers the ship it thinks it is.", "",
           "![collisions](collisions.png)", "", "![spoof track](spoof_track.png)", "",
           "Honest limits: point-mass kinematics with a rate-of-turn limit, scripted (non-reciprocal) targets, "
           "multi_ship has two targets, thresholds are conventions; the GNSS faults are injected position offsets, "
           "not a receiver model. Not a COLREG compliance claim and not a safety case.", ""]
    (d / "report.md").write_text("\n".join(md))
    (d / "summary.json").write_text(json.dumps({"summary": summ, "traced": {"policy": pn, "kind": kind, "seed": seed}},
                                               indent=1))
    print("\n".join(md))
    print("showcase:", showcase([f1, f2], "yard"))
    return summ


if __name__ == "__main__":
    main()
