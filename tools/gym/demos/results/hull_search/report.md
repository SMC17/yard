# Demo: fixed-mission hull search with the validation envelope (hull_search)

Command: `python -m demos.hull_search` (from `tools/gym`), or `make demo-hull`.

Parent: L 230 m, B 32.2 m, T 10.8 m, Cb 0.65, Fn 0.2 (KCS proportions, inside the tank-validated envelope). 8 seeds × 40 steps, tiered reward. All arms are judged the same way: total L1 calm-water resistance R_T at the parent's speed in m/s.

| arm | R_T reduction (L1, median) | min … max | Michell cross-check (median) | C_T-coefficient reduction | displacement change | finals in validated envelope | claims accepted |
|---|---|---|---|---|---|---|---|
| default_reward | -312.2% | -365.8% … -248.8% | -273.9% | +0.3% | +1144.5% | 0/8 | 4/8 |
| fixed_mission | +12.5% | +11.0% … +14.1% | -11.6% | -13.1% | -2.8% | 0/8 | 8/8 |
| fixed_mission+envelope_gate | +7.9% | +4.0% … +9.6% | +11.9% | -6.3% | -2.7% | 8/8 | 8/8 |
| random (arm 3 rules) | -15.3% | -70.0% … +24.3% | -12.2% | -1.3% | +32.9% | 1/8 | 0/8 |

What the numbers say:

* **Default reward is the pitfall.** The C_T coefficient changes by only +0.3% (reduction) while displacement grows +1144%; at the parent's mission that hull needs 312% more resistance. Its claims are judged on C_T, so they can pass (4/8). Use `reward_mode="fixed_mission"` for like-for-like design.
* **Fixed mission without the gate** reports +12.5%, but 8/8 finals leave the tank-validated envelope (fuller, shorter hulls at higher Fn, near tank points where this oracle was > 10 % off).
* **With `envelope_gate=True`** the median gain is +7.9% and 8/8 finals stay inside. Up to ≈ 2 % of any gain is available just by sitting at the −3 % edge of the displacement band (R_T ∝ ∇^(2/3) scaling); medians sit near that edge (-2.7%).
* **Second oracle.** Michell thin-ship gives +11.9% for the gated arm vs -11.6% for the ungated one; see `cross_oracle.png` for per-seed agreement. Michell here uses Wigley-form synthetic offsets, so it is a sanity check on direction, not a second measurement.
* **Offline grade** of the best gated run (seed 2) from its HMAC-signed log: score **1** (recomputed return 28.134; reasons: none).

Best gated hull: L 192.2 m, B 30.33 m, T 11.00 m, Cb 0.788, LCB +0.008 L, Fn at mission speed 0.219.

![progress](progress.png)

![envelope](envelope.png)

![cross-oracle](cross_oracle.png)

Honest limits: L1 Holtrop-Mennen-style estimate on a box-like parametric hull, calm water only; the fixed-displacement band and the freeboard floor are conventions; the validated envelope is a 6-D box around 7 measured points and says nothing about seakeeping, structure or propulsion. Not an ITTC powering prediction, not a class assessment.
