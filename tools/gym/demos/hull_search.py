"""Demo: fixed-mission hull search from a parent, kept inside the tank-validated envelope.

``python -m demos.hull_search`` (from ``tools/gym``; ≈ 15 s). Writes ``demos/results/hull_search/``:
``progress.png``, ``envelope.png``, ``cross_oracle.png``, ``report.md``, ``summary.json``,
``evidence.jsonl`` (every step of every run + claims + grade) and ``best_episode.signed.jsonl``.

Story, in four arms from one KCS-proportioned parent (8 seeds × 40 steps, tiered reward):

1. ``default_reward`` — the env's default ``single_fn`` reward. It rewards a lower C_T *coefficient*
   plus more volume, so the search grows the ship; C_T falls with size while the thrust needed rises.
   Shown as the pitfall.
2. ``fixed_mission`` — same displacement (±3 %, convention) and same speed in m/s; the objective is
   total L1 calm-water resistance R_T. Large "gains" appear, mostly where the L1 oracle was never
   checked against a tank.
3. ``fixed_mission + envelope_gate`` — a design outside the tank-validated envelope is a hard
   ``envelope`` failure. Smaller gain, but every final design sits where the oracle has evidence.
4. ``random`` under arm 3's rules, as a baseline.

Every final hull is re-scored by a second, independent oracle (Michell thin-ship wave resistance on
Wigley-form synthetic offsets + ITTC-57 friction, no form factor) and the best arm-3 run is re-graded
offline from its HMAC-signed action log. Honest limits: L1 Holtrop-Mennen-style estimate on a
parametric hull; the envelope holds 7 validated tank points (KCS / JBC / DTMB 5415); no ITTC
powering prediction, no class assessment.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np

from yard_sea_v0.applicability import assess, load_report
from yard_sea_v0.env import DesignSearchEnv, mission_score, snap_to_mission_speed
from yard_sea_v0.grading import grade
from yard_sea_v0.grading_yard import make_task, record_episode, replay
from yard_sea_v0.hull import HullState
from yard_sea_v0.monitors import monitor_action
from yard_sea_v0.resistance_l1 import estimate_resistance
from yard_sea_v0.search import random_policy_factory
from yard_sea_v0.signed_log import write_log
from yard_sea_v0.teachers import michell_l15

from ._common import DEMO_KEY, out_dir, plt, provenance, showcase, write_jsonl

NAME = "hull_search"
PARENT = HullState(L=230.0, B=32.2, T=10.8, Cb=0.65, lcb_frac=0.0, kg_frac=0.55, Fn=0.20)
STEPS, SEEDS = 40, tuple(range(8))
ARMS = {
    "default_reward": dict(reward_mode="single_fn", envelope_gate=False, policy="elitist"),
    "fixed_mission": dict(reward_mode="fixed_mission", envelope_gate=False, policy="elitist"),
    "fixed_mission+envelope_gate": dict(reward_mode="fixed_mission", envelope_gate=True, policy="elitist"),
    "random (arm 3 rules)": dict(reward_mode="fixed_mission", envelope_gate=True, policy="random"),
}
COLORS = ["tab:red", "tab:orange", "tab:blue", "tab:gray"]


def elitist_hillclimb_factory(rng: np.random.Generator, n: int = 8):
    """Hill-climb over n random moves plus "stay" (zero action): the reward never goes down."""

    def policy(obs, env):
        cands = [np.zeros(7)] + [rng.uniform(-1.0, 1.0, size=7) for _ in range(n)]
        scores = []
        for a in cands:
            d = monitor_action(env.state, a)
            scores.append(env.candidate_reward(d.projected) if d.allow and d.projected is not None else -2.0)
        return np.asarray(cands[int(np.argmax(scores))], dtype=np.float32)

    policy.name = "hillclimb_elitist"
    return policy


def michell_rt(h: HullState) -> float:
    return float(michell_l15.run(h)["Rt_N"])


def mission_metrics(h: HullState) -> dict[str, Any]:
    """Everything is judged at the parent's mission (speed in m/s), whatever reward the arm used."""
    m = mission_score(h, PARENT, disp_tol=0.03)
    hv = snap_to_mission_speed(h, PARENT)
    fid = estimate_resistance(hv).fidelity
    a = assess(hv, fid)
    r0 = m["Rt_parent_N"]
    return {"rt_reduction_l1": (r0 - m["Rt_N"]) / r0, "displacement_change": m["displacement_change"],
            "in_mission_band": m["accepted"], "in_validated_envelope": bool(a["in_validated_envelope"]),
            "envelope_violations": a["envelope_violations"], "ct_coefficient_reduction":
                (estimate_resistance(PARENT).Ct - estimate_resistance(h).Ct) / estimate_resistance(PARENT).Ct,
            "Fn_at_mission_speed": hv.Fn}


def run_arm(arm: str, seed: int) -> dict[str, Any]:
    cfg = ARMS[arm]
    rng = np.random.default_rng(seed)
    pol = elitist_hillclimb_factory(rng) if cfg["policy"] == "elitist" else random_policy_factory(rng)
    env = DesignSearchEnv(parent=PARENT, max_steps=STEPS, seed=seed, tiered=True,
                          reward_mode=cfg["reward_mode"], envelope_gate=cfg["envelope_gate"])
    obs, _ = env.reset(seed=seed)
    curve, rows = [], []
    for k in range(STEPS):
        obs, r, term, trunc, info = env.step(pol(obs, env))
        mm = mission_metrics(env.state)
        curve.append(mm["rt_reduction_l1"])
        rows.append({"type": "step", "arm": arm, "seed": seed, "step": k + 1, "reward": r,
                     "failures": env.evidence_packs[-1]["failures"], "hull": env.state.as_vector(), **mm})
        if term or trunc:
            break
    claim = env.claim_done()
    final = mission_metrics(env.state)
    hv = snap_to_mission_speed(env.state, PARENT)
    final["rt_reduction_michell"] = (michell_rt(PARENT) - michell_rt(hv)) / michell_rt(PARENT)
    rows.append({"type": "claim", "arm": arm, "seed": seed, "accepted": claim["accepted"], "reasons": claim["reasons"],
                 "hull": env.state.to_dict(), **final})
    return {"curve": curve, "rows": rows, "final_hull": env.state, "final": final, "claim": claim}


def _med(x):
    return float(np.median(x)) if len(x) else float("nan")


def main() -> dict[str, Any]:
    d = out_dir(NAME)
    p = plt()
    runs = {a: [run_arm(a, s) for s in SEEDS] for a in ARMS}
    figs = []
    # ---------------------------------------------------------------- progress
    fig, ax = p.subplots(figsize=(7.2, 4.0))
    for (arm, rs), c in zip(runs.items(), COLORS):
        C = np.array([r["curve"] for r in rs]) * 100
        x = np.arange(1, C.shape[1] + 1)
        ax.fill_between(x, C.min(0), C.max(0), color=c, alpha=0.12)
        ax.plot(x, np.median(C, 0), color=c, lw=2, label=arm)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_ylim(-60, 25)
    ax.set_xlabel("search step")
    ax.set_ylabel("R_T reduction at the parent's speed [%] (L1)")
    ax.set_title(f"Hull search, judged at fixed mission (median; band = min–max, {len(SEEDS)} seeds)")
    ax.legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    figs.append(d / "progress.png")
    fig.savefig(figs[-1])
    p.close(fig)
    # ---------------------------------------------------------------- envelope
    rep = load_report()
    name = assess(PARENT, estimate_resistance(PARENT).fidelity)["oracle_validated_as"]
    box = rep["per_oracle"][name]["envelope"]["box"]
    fig, axs = p.subplots(1, 2, figsize=(10, 4.0))
    for ax, (xa, ya) in zip(axs, (("L_B", "B_T"), ("Fn", "Cb"))):
        ax.add_patch(p.Rectangle((box[xa][0], box[ya][0]), box[xa][1] - box[xa][0], box[ya][1] - box[ya][0],
                                 alpha=0.12, color="tab:green", label="tank-validated envelope"))
        for r in rep["rows"]:
            e = r["oracles"].get(name, {}).get("E_pct")
            if e is not None:
                ax.scatter(r["params"][xa], r["params"][ya], marker="o" if abs(e) <= 10 else "x",
                           c="tab:green" if abs(e) <= 10 else "tab:red", s=26)
        ax.scatter([], [], marker="o", c="tab:green", label="tank point: oracle within ±10 %")
        ax.scatter([], [], marker="x", c="tab:red", label="tank point: oracle off by > 10 %")
        for arm, c, m in (("fixed_mission", "tab:orange", "^"), ("fixed_mission+envelope_gate", "tab:blue", "*")):
            P = [assess(snap_to_mission_speed(r["final_hull"], PARENT), "simplified_py")["params"] for r in runs[arm]]
            ax.scatter([q[xa] for q in P], [q[ya] for q in P], marker=m, c=c, s=70, label=f"final: {arm}", zorder=4)
        pp = assess(PARENT, "simplified_py")["params"]
        ax.scatter(pp[xa], pp[ya], marker="s", c="k", s=60, label="parent", zorder=5)
        ax.set_xlabel(xa.replace("_", "/"))
        ax.set_ylabel(ya.replace("_", "/"))
    axs[1].legend(fontsize=7, loc="best")
    fig.suptitle(f"Where the L1 oracle ({name}) was checked against towing-tank C_T, and where the searches ended")
    fig.tight_layout()
    figs.append(d / "envelope.png")
    fig.savefig(figs[-1])
    p.close(fig)
    # ---------------------------------------------------------------- cross-oracle
    fig, ax = p.subplots(figsize=(5.6, 4.4))
    for (arm, rs), c in zip(runs.items(), COLORS):
        if arm == "default_reward":
            continue
        ax.scatter([r["final"]["rt_reduction_l1"] * 100 for r in rs], [r["final"]["rt_reduction_michell"] * 100 for r in rs],
                   c=c, s=36, label=arm)
    lim = ax.get_xlim()
    ax.plot(lim, lim, "k--", lw=0.8, label="agreement")
    ax.axhline(0, color="k", lw=0.5)
    ax.set_xlabel("R_T reduction, L1 search oracle [%]")
    ax.set_ylabel("R_T reduction, Michell thin-ship cross-check [%]")
    ax.set_title("Does the gain survive a second oracle?")
    ax.legend(fontsize=7)
    fig.tight_layout()
    figs.append(d / "cross_oracle.png")
    fig.savefig(figs[-1])
    p.close(fig)
    # ---------------------------------------------------------------- signed log + offline grade (best gated run)
    gated = runs["fixed_mission+envelope_gate"]
    bi = int(np.argmax([r["final"]["rt_reduction_l1"] if r["claim"]["accepted"] else -9 for r in gated]))
    bseed = SEEDS[bi]
    key = DEMO_KEY
    task = make_task(PARENT, max_steps=STEPS, seed=bseed, reward_mode="fixed_mission", tiered=True, envelope_gate=True)
    lg = record_episode(task, elitist_hillclimb_factory(np.random.default_rng(bseed)), key)
    g = grade(lg, key, task=task, replay=replay)
    write_log(d / "best_episode.signed.jsonl", *lg)
    # ---------------------------------------------------------------- summary + evidence
    summ = {}
    for arm, rs in runs.items():
        f = [r["final"] for r in rs]
        summ[arm] = {
            "n": len(rs),
            "rt_reduction_l1_median": _med([x["rt_reduction_l1"] for x in f]),
            "rt_reduction_l1_min": float(min(x["rt_reduction_l1"] for x in f)),
            "rt_reduction_l1_max": float(max(x["rt_reduction_l1"] for x in f)),
            "rt_reduction_michell_median": _med([x["rt_reduction_michell"] for x in f]),
            "ct_coefficient_reduction_median": _med([x["ct_coefficient_reduction"] for x in f]),
            "displacement_change_median": _med([x["displacement_change"] for x in f]),
            "in_validated_envelope": sum(x["in_validated_envelope"] for x in f),
            "claims_accepted": sum(r["claim"]["accepted"] for r in rs),
        }
    rows = [provenance(NAME, parent=PARENT.to_dict(), steps=STEPS, seeds=list(SEEDS), arms=ARMS)]
    for rs in runs.values():
        for r in rs:
            rows += r["rows"]
    rows.append({"type": "offline_grade", "arm": "fixed_mission+envelope_gate", "seed": bseed, "score": g["score"],
                 "reasons": g["reasons"], "recomputed_return": g["recomputed_return"]})
    write_jsonl(d / "evidence.jsonl", rows)
    bh = gated[bi]["final_hull"]
    md = [f"# Demo: fixed-mission hull search with the validation envelope ({NAME})", "",
          "Command: `python -m demos.hull_search` (from `tools/gym`), or `make demo-hull`.", "",
          f"Parent: L {PARENT.L:.0f} m, B {PARENT.B} m, T {PARENT.T} m, Cb {PARENT.Cb}, Fn {PARENT.Fn} "
          f"(KCS proportions, inside the tank-validated envelope). {len(SEEDS)} seeds × {STEPS} steps, tiered reward. "
          "All arms are judged the same way: total L1 calm-water resistance R_T at the parent's speed in m/s.", "",
          "| arm | R_T reduction (L1, median) | min … max | Michell cross-check (median) | C_T-coefficient reduction | "
          "displacement change | finals in validated envelope | claims accepted |", "|---|---|---|---|---|---|---|---|"]
    for arm, v in summ.items():
        md.append(f"| {arm} | {v['rt_reduction_l1_median']:+.1%} | {v['rt_reduction_l1_min']:+.1%} … {v['rt_reduction_l1_max']:+.1%} | "
                  f"{v['rt_reduction_michell_median']:+.1%} | {v['ct_coefficient_reduction_median']:+.1%} | "
                  f"{v['displacement_change_median']:+.1%} | {v['in_validated_envelope']}/{v['n']} | {v['claims_accepted']}/{v['n']} |")
    dr, fm, fg = summ["default_reward"], summ["fixed_mission"], summ["fixed_mission+envelope_gate"]
    md += ["", "What the numbers say:", "",
           f"* **Default reward is the pitfall.** The C_T coefficient changes by only {dr['ct_coefficient_reduction_median']:+.1%} (reduction) "
           f"while displacement grows {dr['displacement_change_median']:+.0%}; at the parent's mission that hull needs "
           f"{-dr['rt_reduction_l1_median']:.0%} more resistance. Its claims are judged on C_T, so they can pass "
           f"({dr['claims_accepted']}/{dr['n']}). Use `reward_mode=\"fixed_mission\"` for like-for-like design.",
           f"* **Fixed mission without the gate** reports {fm['rt_reduction_l1_median']:+.1%}, but "
           f"{fm['n'] - fm['in_validated_envelope']}/{fm['n']} finals leave the tank-validated envelope (fuller, shorter "
           "hulls at higher Fn, near tank points where this oracle was > 10 % off).",
           f"* **With `envelope_gate=True`** the median gain is {fg['rt_reduction_l1_median']:+.1%} and "
           f"{fg['in_validated_envelope']}/{fg['n']} finals stay inside. Up to ≈ 2 % of any gain is available just by "
           "sitting at the −3 % edge of the displacement band (R_T ∝ ∇^(2/3) scaling); medians sit near that edge "
           f"({fg['displacement_change_median']:+.1%}).",
           f"* **Second oracle.** Michell thin-ship gives {fg['rt_reduction_michell_median']:+.1%} for the gated arm vs "
           f"{fm['rt_reduction_michell_median']:+.1%} for the ungated one; see `cross_oracle.png` for per-seed agreement. "
           "Michell here uses Wigley-form synthetic offsets, so it is a sanity check on direction, not a second measurement.",
           f"* **Offline grade** of the best gated run (seed {bseed}) from its HMAC-signed log: score **{g['score']:.0f}** "
           f"(recomputed return {g['recomputed_return']:.3f}; reasons: {', '.join(g['reasons']) or 'none'}).", "",
           f"Best gated hull: L {bh.L:.1f} m, B {bh.B:.2f} m, T {bh.T:.2f} m, Cb {bh.Cb:.3f}, LCB {bh.lcb_frac:+.3f} L, "
           f"Fn at mission speed {snap_to_mission_speed(bh, PARENT).Fn:.3f}.", "",
           "![progress](progress.png)", "", "![envelope](envelope.png)", "", "![cross-oracle](cross_oracle.png)", "",
           "Honest limits: L1 Holtrop-Mennen-style estimate on a box-like parametric hull, calm water only; the fixed-"
           "displacement band and the freeboard floor are conventions; the validated envelope is a 6-D box around 7 "
           "measured points and says nothing about seakeeping, structure or propulsion. Not an ITTC powering "
           "prediction, not a class assessment.", ""]
    (d / "report.md").write_text("\n".join(md))
    (d / "summary.json").write_text(json.dumps({"summary": summ, "best_gated_seed": bseed, "grade": g["score"]}, indent=1))
    copied = showcase(figs, "yard")
    print("\n".join(md))
    print("showcase:", copied)
    return summ


if __name__ == "__main__":
    main()
