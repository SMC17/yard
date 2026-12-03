# Sparse-probe COLREG policy with a privileged critic (`sparse_probe_v0`)

`python -m yard_sea_v0.sparse_probe --steps 300000 --seeds 0 1` (from `tools/gym`, ≈ 25 min on 4
cores) trains and evaluates; `--report-only` re-renders `reports/validation/sparse_probe.md` from
the JSON. Weights: `policies/sparse_probe_{privileged,sparse}_critic_seed{0,1}.json`.

**Mode.** The actor sees what a cheap sensor fit would give it: own heading relative to route
(sin, cos) and, for four bearing sectors (ahead ±45°, starboard, astern, port), the nearest
*perceived* target range and its change since the last decision — 10 numbers, no target course,
speed, CPA or COLREG role. Perception goes through the suite's sensor model, so GNSS-spoof variants
corrupt it. The critic, used only in training, sees the privileged ground truth: the 20 two-target
features of `colreg_learn.features` from true states plus the target count (asymmetric actor-critic).
The ablation trains the same actor with a critic that sees only the probes.

**Result** (240 held-out suite runs per policy; 2 training seeds per arm; full table in the report):

| arm | bare collisions (mean / worst seed) | with Simplex RTA | with RTA + GNSS monitor |
|---|---|---|---|
| privileged critic | 1.25 % / 1.25 % | 0 % / 0 % | 0 % / 0 % |
| sparse critic | 9.38 % / 18.33 % | 0.21 % / 0.42 % | 0.21 % / 0.42 % |

For reference, the set-based all-target policy (full target kinematics, PR #52) scores 0.83 % bare.

**Reading.** The privileged critic trained reliably on both seeds; one sparse-critic seed failed
badly, which is the instability privileged critics are meant to reduce, but two seeds are a spread,
not a significance test. Bare rule-consistency is low (≈ 0.04 for most runs): an actor that cannot
see COLREG roles avoids by range, not by the rules, so the Simplex fallback carries the rule
behaviour. Kinematics-only suite; no COLREG compliance or safety claim.
