"""Feasibility-first tiered reward (shared tiered.py + yard env wiring)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from yard_sea_v0.env import DesignSearchEnv
from yard_sea_v0.hull import HullState
from yard_sea_v0.tiered import DEFAULT_TIERS, tiered_reward, tiers_passed

K = len(DEFAULT_TIERS)


def f(t):
    return {"type": t, "code": t}


def test_ordering_any_feasible_beats_any_infeasible():
    worst_feasible = tiered_reward([], -50.0)["reward"]
    best_infeasible = tiered_reward([f("envelope")], None, progress={"envelope": 0.999})["reward"]
    assert worst_feasible > 0 > best_infeasible


def test_more_leading_tiers_is_better_and_order_is_strict():
    rs = [tiered_reward([f(t)], None)["reward"] for t in ("mesh", "constraint", "stability", "capacity", "envelope")]
    assert rs == sorted(rs) and len(set(rs)) == K
    # a later-tier failure does not count once an earlier tier fails
    assert tiers_passed([f("constraint"), f("capacity")]) == 1


def test_quality_monotone_and_progress_bounded():
    assert tiered_reward([], 0.2)["reward"] > tiered_reward([], 0.1)["reward"]
    a = tiered_reward([f("capacity")], None, progress={"capacity": 0.5})["reward"]
    b = tiered_reward([f("capacity")], None, progress={"capacity": 5.0})["reward"]
    assert a < b < tiered_reward([f("envelope")], None)["reward"]


def test_nonfinite_quality_is_not_valid():
    assert tiered_reward([], float("nan"))["tiers_passed"] == 0


def test_env_tiered_rewards_freeboard_progress():
    parent = HullState(L=200.0, B=30.0, T=7.0, Cb=0.75)
    env = DesignSearchEnv(parent=parent, tiered=True)
    env.reset(seed=0)
    _, r, *_ = env.step(np.zeros(7))
    assert -1 < r < 0 and env.evidence_packs[-1]["tiered"]["failed_tier"] == "capacity"
    _, r2, *_ = env.step(np.array([0, 0, 1.0, 0, 0, 0, 0]))  # deeper draft -> more freeboard on the depth model
    assert r2 > r
    legacy = DesignSearchEnv(parent=parent)
    legacy.reset(seed=0)
    assert legacy.step(np.zeros(7))[1] > 0  # legacy reward never sees the freeboard tier


def test_candidate_reward_matches_step_when_feasible():
    env = DesignSearchEnv(tiered=True)
    env.reset(seed=0)
    h = env.state
    c = env.candidate_reward(h)
    _, r, *_ = env.step(np.zeros(7))
    assert c == pytest.approx(r)


def test_committed_study():
    s = json.loads((Path(__file__).resolve().parents[1] / "reports" / "validation" / "tiered_study.json").read_text())["summary"]
    assert s["tiered/infeasible_parents"]["all_tiers_pass"] >= s["legacy/infeasible_parents"]["all_tiers_pass"]
