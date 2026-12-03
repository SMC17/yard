# Surrogate eval rigor on measured DSYHS data

500 measured points, 36 hulls, 5 series. Target C_R×10³ (sd 9.211); MLP(32 tanh), 200 training rows; 5 seeds × 3 sampling designs per split.

| split | RMSE mean ± sd (min–max) | R² mean | seed-spread sd of RMSE | RMSE by sampling design | sensitivity: median rel. slope error | wrong-sign slopes |
|---|---|---|---|---|---|---|
| random | 1.452 ± 0.698 (0.632–2.714) | 0.970 | 0.149 | maximin 0.811, random 1.228, sobol_nearest 2.316 | 0.36 | 8.3% |
| group | 4.018 ± 1.754 (1.256–8.428) | -1.014 | 0.291 | maximin 3.798, random 4.243, sobol_nearest 4.012 | 1.18 | 23.8% |

Family hold-out RMSE is **2.8×** the random-split RMSE. By held-out series: 1: 6.177, 2: 3.746, 3: 4.545, 4: 3.410, 6: 2.211.

Sensitivity is checked against measured slopes dC_R/dFn between neighbouring speeds of each held-out hull (noisy reference; slopes below 5 % of the median magnitude are not sign-scored).
