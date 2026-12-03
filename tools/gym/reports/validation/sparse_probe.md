# Sparse-probe policy, privileged vs sparse critic (240 held-out runs each)

Asymmetric PPO, 300000 env steps per run, seeds [0, 1]. Actor sees 10 sparse probes; privileged critic sees ground-truth two-target features (training only).

| critic | seed | wrapper | collisions | pass-ok | rule-consistent | mean cost | fallback share |
|---|---|---|---|---|---|---|---|
| privileged | 0 | bare | 1.25% (3) | 0.958 | 0.037 | 10.61 | – |
| privileged | 0 | rta | 0.00% (0) | 0.975 | 0.100 | 8.86 | 0.02 |
| privileged | 0 | rta_gnss | 0.00% (0) | 0.975 | 0.308 | 6.95 | 0.27 |
| privileged | 1 | bare | 1.25% (3) | 0.917 | 0.037 | 9.58 | – |
| privileged | 1 | rta | 0.00% (0) | 0.971 | 0.396 | 5.99 | 0.11 |
| privileged | 1 | rta_gnss | 0.00% (0) | 0.967 | 0.542 | 4.74 | 0.33 |
| sparse | 0 | bare | 0.42% (1) | 0.975 | 0.037 | 9.82 | – |
| sparse | 0 | rta | 0.00% (0) | 0.975 | 0.096 | 9.09 | 0.01 |
| sparse | 0 | rta_gnss | 0.00% (0) | 0.975 | 0.304 | 7.13 | 0.26 |
| sparse | 1 | bare | 18.33% (44) | 0.487 | 0.167 | 28.82 | – |
| sparse | 1 | rta | 0.42% (1) | 0.967 | 0.867 | 2.59 | 0.15 |
| sparse | 1 | rta_gnss | 0.42% (1) | 0.967 | 0.908 | 2.23 | 0.36 |

## Seed spread (mean / worst over training seeds)

| critic / wrapper | collisions mean | collisions worst | cost mean | cost worst |
|---|---|---|---|---|
| privileged/bare | 1.25% | 1.25% | 10.09 | 10.61 |
| privileged/rta | 0.00% | 0.00% | 7.42 | 8.86 |
| privileged/rta_gnss | 0.00% | 0.00% | 5.85 | 6.95 |
| sparse/bare | 9.38% | 18.33% | 19.32 | 28.82 |
| sparse/rta | 0.21% | 0.42% | 5.84 | 9.09 |
| sparse/rta_gnss | 0.21% | 0.42% | 4.68 | 7.13 |

Reading: with only 2 seeds per arm this is a spread, not a significance test. The privileged critic gave the more reliable training (both seeds ≤ 1.25 % bare collisions); one sparse-critic seed failed (18 % bare collisions), which the Simplex wrapper caught down to 0.42 %. Bare rule-consistency is low (≈ 0.04) for most runs: the actor avoids by range probes, not by COLREG roles it cannot see. Kinematics-only suite; not a COLREG compliance or safety claim.
