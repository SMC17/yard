"""Surrogate evaluation rigor on measured tank data (``python -m yard_sea_v0.surrogate_rigor``).

Data: DSYHS upright bare-hull resistance (500 measured points, 36 hulls, 5 series; CC0, vendored).
Target: residuary coefficient ``C_R = C_T − C_F`` (ITTC-1957 line, at the measured Re), ×1e3.
Inputs: L/B, B/T, C_P, C_M, LCB/L, L/∇^(1/3), Fn. Surrogate: ``surrogate_eval.MLP``.

Protocol (``surrogate_eval.run_protocol``): random 80/20 split vs leave-one-*series*-out (whole hull
family held out), each over 5 seeds × 3 training-set sampling designs, 200 training rows.
Sensitivity mismatch: for each held-out hull, the measured slope dC_R/dFn between neighbouring
speeds versus the surrogate's slope at the midpoint.

Writes ``reports/validation/surrogate_rigor.{json,md}``. This evaluates a learned surrogate of
model-scale yacht data; it is not a validation of any gym oracle on ships.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .dsyhs import load
from .surrogate_eval import MLP, run_protocol, sensitivity_mismatch

OUT = Path(__file__).resolve().parents[1] / "reports" / "validation"
FEATURES = ("L_B", "B_T", "Cp", "Cm", "lcb_L", "L_vol13", "Fn")


def ittc57(re: float) -> float:
    return 0.075 / (math.log10(re) - 2.0) ** 2


def dataset() -> dict[str, Any]:
    pts = load()
    X = np.array([[p["lwl"] / p["bwl"], p["bwl"] / p["tc"], p["cp"], p["cm"], p["lcb"] / p["lwl"],
                   p["lwl"] / p["volc"] ** (1 / 3), p["Fn"]] for p in pts])
    y = np.array([(p["CT"] - ittc57(p["Re"])) * 1e3 for p in pts])
    return {"X": X, "y": y, "series": [p["series"] for p in pts], "hull": [p["sysser"] for p in pts]}


def measured_slopes(X: np.ndarray, y: np.ndarray, hulls: list[int], idx: np.ndarray):
    """Neighbouring-speed slopes dC_R/dFn per held-out hull: (midpoint rows, measured slopes)."""
    mids, ref = [], []
    hs = np.asarray(hulls)
    for h in sorted(set(hs[idx].tolist())):
        r = idx[hs[idx] == h]
        r = r[np.argsort(X[r, 6])]
        for a, b in zip(r, r[1:]):
            dfn = X[b, 6] - X[a, 6]
            if dfn > 1e-3:
                mids.append(0.5 * (X[a] + X[b]))
                ref.append((y[b] - y[a]) / dfn)
    return np.asarray(mids), np.asarray(ref)


def run(seeds=range(5), n_train: int = 200) -> dict[str, Any]:
    d = dataset()
    X, y = d["X"], d["y"]

    def sens(model, te):
        mids, ref = measured_slopes(X, y, d["hull"], te)
        if len(mids) == 0:
            return {"n": 0, "median_rel_slope_error": math.nan, "wrong_sign_share": math.nan}
        h = 0.01
        up, dn = mids.copy(), mids.copy()
        up[:, 6] += h
        dn[:, 6] -= h
        sur = (model.predict(up) - model.predict(dn)) / (2 * h)
        return sensitivity_mismatch(sur, ref)

    res = run_protocol(X, y, d["series"], n_train=n_train, seeds=list(seeds), sensitivity=sens)
    res.update({"label": "yard_surrogate_rigor_dsyhs_v0", "target": "C_R x 1e3 (C_T - ITTC57 C_F)",
                "features": FEATURES, "n_points": int(len(y)), "n_hulls": len(set(d["hull"])),
                "families": "DSYHS series (leave-one-series-out)", "n_train": n_train,
                "y_sd": float(np.std(y)), "seeds": list(seeds)})
    return res


def main() -> None:
    r = run()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "surrogate_rigor.json").write_text(json.dumps(r, indent=1, default=float) + "\n")
    s = r["summary"]

    def line(split):
        o = s[split]
        sm = o["sensitivity"]
        return (f"| {split} | {o['rmse']['mean']:.3f} ± {o['rmse']['sd']:.3f} ({o['rmse']['min']:.3f}–{o['rmse']['max']:.3f}) | "
                f"{o['r2']['mean']:.3f} | {o['rmse_seed_spread']['sd']:.3f} | "
                + ", ".join(f"{k} {v:.3f}" for k, v in o["rmse_by_design"].items())
                + f" | {sm['median_rel_slope_error']['mean']:.2f} | {sm['wrong_sign_share']['mean']:.1%} |")

    md = ["# Surrogate eval rigor on measured DSYHS data", "",
          f"{r['n_points']} measured points, {r['n_hulls']} hulls, 5 series. Target C_R×10³ (sd {r['y_sd']:.3f}); "
          f"MLP(32 tanh), {r['n_train']} training rows; 5 seeds × 3 sampling designs per split.", "",
          "| split | RMSE mean ± sd (min–max) | R² mean | seed-spread sd of RMSE | RMSE by sampling design | sensitivity: median rel. slope error | wrong-sign slopes |",
          "|---|---|---|---|---|---|---|", line("random"), line("group"), "",
          f"Family hold-out RMSE is **{s['group_over_random_rmse']:.1f}×** the random-split RMSE. By held-out series: "
          + ", ".join(f"{k}: {v:.3f}" for k, v in s["group"]["rmse_by_group"].items()) + ".", "",
          "Sensitivity is checked against measured slopes dC_R/dFn between neighbouring speeds of each held-out hull "
          "(noisy reference; slopes below 5 % of the median magnitude are not sign-scored).", ""]
    (OUT / "surrogate_rigor.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
