"""fixed_mission reward mode and the tank-validated envelope gate."""
import math

import numpy as np

from yard_sea_v0.env import DesignSearchEnv, mission_score, snap_to_mission_speed
from yard_sea_v0.failures_yard import classify_pack
from yard_sea_v0.hull import HullState
from yard_sea_v0.grading_yard import make_task

P = HullState(L=230.0, B=32.2, T=10.8, Cb=0.65, lcb_frac=0.0, kg_frac=0.55, Fn=0.20)


def test_mission_speed_is_held_in_m_per_s():
    h = snap_to_mission_speed(HullState(L=200.0, B=31.0, T=11.0, Cb=0.70, Fn=0.30), P)
    assert abs(h.Fn * math.sqrt(9.80665 * h.L) - P.Fn * math.sqrt(9.80665 * P.L)) < 1e-9


def test_parent_scores_zero_and_band_is_enforced():
    m = mission_score(P, P)
    assert m["accepted"] and abs(m["score"]) < 1e-12
    big = HullState(L=260.0, B=36.0, T=12.0, Cb=0.70, lcb_frac=0.0, kg_frac=0.55, Fn=0.20)
    mb = mission_score(big, P)
    assert not mb["accepted"] and mb["score"] is None and mb["displacement_change"] > 0.03
    fl = classify_pack({"monitor": {"allow": True}, "resistance": {"Ct": 1e-3, "Rt_N": 1.0}, "fixed_mission": mb})
    assert [(f.type, f.code) for f in fl] == [("constraint", "displacement_outside_mission_band")]


def test_bigger_hull_cannot_win_fixed_mission():
    """The default reward pays for volume; fixed_mission must not (the hull_search demo pitfall)."""
    big = HullState(L=240.0, B=33.5, T=11.0, Cb=0.65, lcb_frac=0.0, kg_frac=0.55, Fn=0.20)
    e = DesignSearchEnv(parent=P, reward_mode="fixed_mission")
    d = DesignSearchEnv(parent=P)
    assert e.candidate_reward(big) == -1.0
    assert d.candidate_reward(big) > d.candidate_reward(P)


def test_env_step_snaps_fn_and_claim_uses_rt():
    env = DesignSearchEnv(parent=P, max_steps=3, reward_mode="fixed_mission", tiered=True)
    env.reset(seed=0)
    env.step(np.array([0.3, 0, 0, 0, 0, 0, 0.9], np.float32))  # an Fn push is overridden by the mission speed
    v0 = P.Fn * math.sqrt(9.80665 * P.L)
    assert abs(env.state.Fn * math.sqrt(9.80665 * env.state.L) - v0) < 1e-9
    c = env.claim_done(require_improvement=False)
    assert "mission_score" in c["measured"] and "Rt_N" in c["measured"] and c["fixed_mission"] is not None
    assert c["multi_froude"] is None


def test_envelope_gate_rejects_outside_and_keeps_inside():
    # an ungated fixed_mission search result (B/T 2.16, outside the validated box)
    outside = HullState(L=178.6088, B=27.6835, T=12.8442, Cb=0.7946, lcb_frac=0.0263, kg_frac=0.5784, Fn=0.227)
    g = DesignSearchEnv(parent=P, reward_mode="fixed_mission", envelope_gate=True, tiered=True)
    u = DesignSearchEnv(parent=P, reward_mode="fixed_mission", tiered=True)
    assert g.candidate_reward(outside) < 0 <= u.candidate_reward(outside)
    assert g.candidate_reward(P) > 0
    lg = DesignSearchEnv(parent=P, reward_mode="fixed_mission", envelope_gate=True)
    assert lg.candidate_reward(outside) == -1.0
    lg.reset(seed=0)
    lg.state = snap_to_mission_speed(outside, P)
    c = lg.claim_done(require_improvement=False)
    assert not c["accepted"] and "outside_tank_validated_envelope" in c["reasons"]
    assert any(f["code"] == "outside_tank_validated_envelope" for f in c["failures"])


def test_task_hash_unchanged_without_gate():
    assert "envelope_gate" not in make_task(P)
    assert make_task(P, envelope_gate=True)["envelope_gate"] is True


def test_claim_record_carries_advisory_applicability_without_changing_verdict():
    """claim_done passes hull= to accept_l1 so the claim's acceptance record has the advisory
    method-range / tank-envelope checks (as step packs do); advisory checks never change ``accepted``."""
    env = DesignSearchEnv(parent=P, max_steps=2)
    env.reset(seed=0)
    c = env.claim_done(require_improvement=False)
    names = {k["name"] for k in c["acceptance"]["checks"]}
    assert {"in_declared_method_range", "in_tank_validated_envelope"} <= names
    assert all(k.get("advisory") for k in c["acceptance"]["checks"] if k["name"].startswith(("in_declared", "in_tank")))
    assert c["accepted"] and "acceptance_failed" not in ",".join(c["reasons"])
