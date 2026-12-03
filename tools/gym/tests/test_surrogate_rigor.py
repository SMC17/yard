"""Surrogate eval rigor: family hold-out, seed / sampling spread, sensitivity mismatch."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from yard_sea_v0.surrogate_eval import (
    MLP, group_splits, metrics, random_split, run_protocol, sensitivity_mismatch, spread, subsample,
)

REP = Path(__file__).resolve().parents[1] / "reports" / "validation" / "surrogate_rigor.json"


def test_mlp_fits_smooth_function_and_is_seed_deterministic():
    rng = np.random.default_rng(0)
    X = rng.uniform(-1, 1, (200, 2))
    y = np.sin(2 * X[:, 0]) + X[:, 1] ** 2
    a, b = MLP(seed=3, epochs=1500).fit(X, y), MLP(seed=3, epochs=1500).fit(X, y)
    assert np.allclose(a.predict(X), b.predict(X))
    assert metrics(y, a.predict(X))["r2"] > 0.98


def test_splits_and_designs():
    tr, te = random_split(100, 0.2, 0)
    assert len(te) == 20 and not set(tr) & set(te)
    gs = group_splits([0, 0, 1, 1, 2])
    assert [g for g, *_ in gs] == [0, 1, 2] and all(not set(a) & set(b) for _, a, b in gs)
    X = np.random.default_rng(1).uniform(size=(50, 3))
    for d in ("random", "maximin", "sobol_nearest"):
        idx = subsample(X, np.arange(50), 10, d, 0)
        assert len(set(idx.tolist())) == 10
    with pytest.raises(ValueError):
        subsample(X, np.arange(50), 10, "nope", 0)


def test_sensitivity_mismatch_detects_wrong_sign():
    r = sensitivity_mismatch([1.0, -1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0])
    assert r["wrong_sign_share"] == pytest.approx(0.25)
    assert sensitivity_mismatch([1, 2], [1, 2])["median_rel_slope_error"] == 0.0
    assert spread([1.0, 3.0])["sd"] == pytest.approx(np.sqrt(2))


def test_protocol_family_holdout_harder_than_random_on_grouped_toy():
    rng = np.random.default_rng(0)
    g = np.repeat(np.arange(4), 40)
    X = np.c_[rng.uniform(size=160), g + rng.normal(0, 0.05, 160)]
    y = np.sin(3 * X[:, 0]) + 0.5 * g ** 2
    r = run_protocol(X, y, g, n_train=80, seeds=[0], designs=("random",), model=lambda s: MLP(seed=s, epochs=800))
    assert r["summary"]["group_over_random_rmse"] > 1.5


def test_committed_dsyhs_report_shows_the_gap():
    s = json.loads(REP.read_text())["summary"]
    assert s["group_over_random_rmse"] > 1.5
    assert s["group"]["sensitivity"]["wrong_sign_share"]["mean"] > s["random"]["sensitivity"]["wrong_sign_share"]["mean"]
    assert s["random"]["rmse_seed_spread"]["n"] == 5 and len(s["random"]["rmse_by_design"]) == 3
