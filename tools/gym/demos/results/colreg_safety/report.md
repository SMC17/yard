# Demo: COLREG avoidance under GNSS spoofing (colreg_safety)

Command: `python -m demos.colreg_safety` (from `tools/gym`), or `make demo-colreg`.

Kinematic suite: 6 encounter kinds × 6 variants × 10 seeds = 360 runs per policy × wrapper cell.

| policy | wrapper | collisions (all) | collisions (spoof/glitch) | pass-ok | rule-consistent | 5th-pct min range | fallback share |
|---|---|---|---|---|---|---|---|
| rule_baseline | bare | 1/360 (0.3%) | 1/120 | 0.967 | 0.942 | 796 m | – |
| rule_baseline | simplex_rta | 1/360 (0.3%) | 1/120 | 0.967 | 0.942 | 796 m | 0.05 |
| rule_baseline | simplex_rta+gnss_integrity | 0/360 (0.0%) | 0/120 | 0.981 | 0.953 | 1039 m | 0.46 |
| learned_set_v0 | bare | 4/360 (1.1%) | 2/120 | 0.942 | 0.689 | 729 m | – |
| learned_set_v0 | simplex_rta | 0/360 (0.0%) | 0/120 | 0.972 | 0.689 | 925 m | 0.06 |
| learned_set_v0 | simplex_rta+gnss_integrity | 0/360 (0.0%) | 0/120 | 0.981 | 0.733 | 1004 m | 0.47 |
| untrusted_hold_course | bare | 222/360 (61.7%) | 80/120 | 0.119 | 0.333 | 16 m | – |
| untrusted_hold_course | simplex_rta | 1/360 (0.3%) | 0/120 | 0.950 | 0.942 | 748 m | 0.21 |
| untrusted_hold_course | simplex_rta+gnss_integrity | 0/360 (0.0%) | 0/120 | 0.975 | 0.953 | 986 m | 0.56 |

What the numbers say:

* The untrusted stand-in collides 222× bare; Simplex RTA takes it to 1 and RTA + GNSS integrity to 0 — in this suite the wrapper, not the policy, carries the avoidance.
* Spoof/glitch variants: plain Simplex RTA leaves rule baseline 1, learned 0, stand-in 0 collisions out of 120; with the GNSS integrity monitor 0 / 0 / 0. Small counts: the honest reading is that the CPA monitor cannot catch a hazard it is fed a spoofed position for, and the integrity monitor closes that gap in this suite.
* The price: with the integrity monitor the fallback controller is in charge 46%–56% of the time vs 5%–21% for plain RTA: fewer collisions bought with more time off the primary controller.
* Traced example (`spoof_track.png`): rule_baseline, crossing_port, seed 4, gnss_spoof_ramp. Min range bare 33 m, simplex_rta 33 m, simplex_rta+gnss_integrity 1088 m. The perceived track walks off the true one; the policy steers the ship it thinks it is.

![collisions](collisions.png)

![spoof track](spoof_track.png)

Honest limits: point-mass kinematics with a rate-of-turn limit, scripted (non-reciprocal) targets, multi_ship has two targets, thresholds are conventions; the GNSS faults are injected position offsets, not a receiver model. Not a COLREG compliance claim and not a safety case.
