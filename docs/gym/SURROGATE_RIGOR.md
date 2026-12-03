# Surrogate evaluation rigor (`surrogate_eval.py`, `surrogate_rigor.py`)

`surrogate_eval.py` (domain-neutral, shared byte-for-byte with SMC17/strip) replaces one
random-split error number with: random split **vs** leave-one-family-out, each over several seeds
**and** several training-set sampling designs (random, maximin, Sobol-nearest), reported as
mean / sd / min / max, plus a **sensitivity-mismatch** score (surrogate slope vs reference slope:
median relative error and wrong-sign share).

Yard study on measured data (`python -m yard_sea_v0.surrogate_rigor`, `reports/validation/surrogate_rigor.md`):
DSYHS upright bare-hull resistance, 500 points, 36 hulls, 5 series (CC0). Target C_R × 10³
(C_T − ITTC-57 C_F), inputs L/B, B/T, C_P, C_M, LCB/L, L/∇^⅓, Fn; MLP(32 tanh), 200 training rows,
5 seeds × 3 designs. Families = DSYHS series.

| split | RMSE mean ± sd (min–max) | R² mean | seed sd of RMSE | RMSE by design | median rel. slope error | wrong-sign slopes |
|---|---|---|---|---|---|---|
| random 80/20 | 1.45 ± 0.70 (0.63–2.71) | 0.970 | 0.15 | maximin 0.81, random 1.23, Sobol 2.32 | 0.36 | 8.3 % |
| leave-one-series-out | 4.02 ± 1.75 (1.26–8.43) | −1.01 | 0.29 | maximin 3.80, random 4.24, Sobol 4.01 | 1.18 | 23.8 % |

Holding out a whole family makes RMSE 2.8× worse, and a quarter of the dC_R/dFn slopes on held-out
hulls have the wrong sign. The negative family-hold-out R² is per held-out series (small within-series
variance), so the RMSE is the number to read. Sampling design alone moves random-split RMSE by
almost 3× (0.81 → 2.32). Sensitivity reference = measured slopes between neighbouring speeds (noisy).
This evaluates a learned surrogate of model-scale yacht data, not any gym oracle on ships.
