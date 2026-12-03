"""Typed failures + validity/quality separation (shared module + yard rules)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from yard_sea_v0.env import DesignSearchEnv
from yard_sea_v0.failures import FAILURE_TYPES, TypedFailure, classify_code, validity_quality_report, wilson
from yard_sea_v0.failures_yard import RULES, classify_pack, classify_teacher
from yard_sea_v0.hull import HullState, freeboard_check


def test_unknown_type_rejected():
    with pytest.raises(ValueError):
        TypedFailure("bogus", "x")


@pytest.mark.parametrize("code,typ", [
    ("gm0_below_floor", "stability"), ("L_B_out_of_band", "constraint"), ("Ct_finite", "nonfinite"),
    ("Fn_in_envelope", "envelope"), ("snappyHexMesh_failed", "mesh"), ("simpleFoam_failed", "divergence"),
    ("solve_timeout", "timeout"), ("openfoam_not_available", "oracle_unavailable"),
    ("fidelity_matches_parent", "fidelity_mismatch"), ("freeboard_below_floor", "capacity"),
])
def test_yard_rules(code, typ):
    assert classify_code(code, RULES) == typ


def test_teacher_skip_reasons_typed():
    assert classify_teacher({"skipped": True, "skip_reason": "checkMesh_failed", "teacher": "openfoam_l3"})[0].type == "mesh"
    assert classify_teacher({"skipped": True, "skip_reason": "simpleFoam_failed"})[0].type == "divergence"
    assert classify_teacher({"Ct": float("nan")})[0].type == "nonfinite"
    assert classify_teacher({"Ct": 0.003}) == []


def test_wilson_bounds():
    lo, hi = wilson(0, 240)
    assert lo == 0.0 and 0.01 < hi < 0.02
    assert wilson(5, 10)[0] < 0.5 < wilson(5, 10)[1]


def test_report_keeps_invalid_out_of_quality():
    rows = [{"failures": [], "quality": 0.1}, {"failures": [{"type": "mesh"}], "quality": 9.0},
            {"failures": [], "quality": None}]
    r = validity_quality_report(rows)
    assert r["validity"]["n_valid"] == 1 and r["quality_valid_only"]["best"] == pytest.approx(0.1)
    assert r["validity"]["no_number_rate"] == pytest.approx(1 / 3)
    assert set(r["validity"]["rows_with_failure_type"]) <= set(FAILURE_TYPES)


def test_env_packs_carry_typed_failures():
    env = DesignSearchEnv(max_steps=3)
    env.reset(seed=0)
    _, _, _, _, info = env.step(np.zeros(7))
    assert info["failures"] == [] and env.evidence_packs[-1]["freeboard"]["passed"]
    _, r, _, _, info = env.step(np.array([0, 0, 0, 0, 1.0, 0, 0]) * 0 + np.array([0, -1, 1, 0, 0, 1, 0]))
    if info["rejected"]:
        assert r == -1.0 and info["failures"] and all(f["type"] in FAILURE_TYPES for f in info["failures"])


def test_freeboard_convention():
    assert freeboard_check(HullState())["passed"]
    fb = freeboard_check(HullState(L=300.0, T=8.0))
    assert not fb["passed"] and fb["required_m"] == pytest.approx(3.0)


def test_claim_failures_typed():
    env = DesignSearchEnv(max_steps=2)
    env.reset(seed=0)
    v = env.claim_done({"Ct": 1.0})
    assert not v["accepted"] and any(f["type"] == "claim" for f in v["failures"])


def test_committed_report():
    rep = json.loads((Path(__file__).resolve().parents[1] / "reports" / "validation" / "validity_quality.json").read_text())
    for name in ("random", "hillclimb"):
        assert 0 < rep["policies"][name]["validity"]["rate"] <= 1
