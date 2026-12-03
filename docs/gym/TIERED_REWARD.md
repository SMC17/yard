# Feasibility-first tiered reward (`tiered.py`, `DesignSearchEnv(tiered=True)`)

PhyCAD-style: hard tiers are checked in order, and quality only counts once every one passes.

| tier | failure types (`failures.py`) | yard source |
|---|---|---|
| 1 valid number | mesh, divergence, nonfinite, timeout, oracle_unavailable | oracle / teacher |
| 2 constraints | constraint | L0 bands (L/B, T/B, Cb, LCB) |
| 3 stability | stability | GM0 ≥ 0.15 m |
| 4 capacity | capacity | freeboard ≥ max(0.3 m, 0.01 L) (**convention**, not ICLL) |
| 5 envelope | envelope, fidelity_mismatch | L1 acceptance gate (+ multi-Froude / sea-state acceptance) |

`reward = −1 + (k + p)/K` while tier k+1 fails (p ∈ [0, 1) = progress inside the failing tier:
GM0 / floor, freeboard / required), else `0.5 (1 + tanh(quality))` clamped inside (0, 1), where quality is
the reward mode's own reward. Any design that clears every tier outranks any design that does not.
Monitor-rejected proposals also get partial credit by tier instead of a flat −1.
`candidate_reward` follows the same rule, so look-ahead search sees it too.

Study (`python -m yard_sea_v0.tiered_study`, hill-climb, 10 seeds × 30 steps,
`reports/validation/tiered_study.md`). Three parents pass the legacy monitor but fail the freeboard floor:

| reward | parents | final designs clearing all tiers | median Ct reduction (those only) |
|---|---|---|---|
| legacy | infeasible parents | 22/30 | +4.9 % |
| legacy | feasible parent | 9/10 | +4.7 % |
| tiered | infeasible parents | 30/30 | +7.2 % |
| tiered | feasible parent | 10/10 | +6.7 % |

The freeboard floor is a labelled convention on the box-like depth model (depth = max(1.25 T, T + 0.5 m));
Ct is L1 HM1984 calm water. `tiered.py` is domain-neutral and shared byte-for-byte with SMC17/strip.
