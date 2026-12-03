"""Sparse-probe COLREG mode: observation contract, privileged critic input, shipped weights, report."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gymnasium")

from yard_sea_v0 import sparse_probe as sp  # noqa: E402
from yard_sea_v0.colreg_stub import Vessel  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _v(x, y, c=0.0, s=5.0):
    return Vessel(x=x, y=y, course_deg=c, speed=s)


def test_probe_sectors_and_empty():
    own = _v(0, 0, 0)
    r = sp.probe_ranges(own, [_v(0, 1000), _v(1000, 0), _v(0, -2000), _v(-3000, 0)])
    assert r == pytest.approx([0.25, 0.25, 0.5, 0.75])
    assert sp.probe_ranges(own, []) == [1.0] * 4
    assert sp.probe_ranges(own, [_v(0, 9000)])[0] == 1.0  # beyond range scale = empty
    # sectors are relative to own course: heading east, a target to the north is on the port side
    assert sp.probe_ranges(_v(0, 0, 90.0), [_v(0, 1000)])[3] == pytest.approx(0.25)


def test_sparse_obs_has_no_target_kinematics():
    own = _v(0, 0, 10.0)
    a = sp.sparse_obs(own, [_v(0, 1000, 180.0, 9.0)], 0.0, None)
    b = sp.sparse_obs(own, [_v(0, 1000, 45.0, 1.0)], 0.0, None)
    assert a.shape == (sp.N_SPARSE,) and np.allclose(a, b)  # target course / speed invisible to the actor
    assert a[0] == pytest.approx(math.sin(math.radians(10.0)))
    c = sp.sparse_obs(own, [_v(0, 800)], 0.0, list(a[2:6]))
    assert c[6] == pytest.approx(10.0 * (0.2 - 0.25))  # closing-rate probe


def test_env_privileged_state_shapes():
    env = sp.SparseProbeEnv()
    obs, info = env.reset(seed=3)
    assert obs.shape == (sp.N_SPARSE,) and info["privileged"].shape == (sp.N_PRIV,)
    for _ in range(5):
        obs, r, done, trunc, info = env.step(np.array([0.0], np.float32))
        assert obs.shape == (sp.N_SPARSE,) and info["privileged"].shape == (sp.N_PRIV,)
        if done or trunc:
            break


def test_ppo_smoke_both_critics():
    for priv in (True, False):
        r = sp.ppo_train(privileged_critic=priv, total_steps=1024, n_envs=2, n_steps=128, epochs=1, seed=0)
        assert r["privileged_critic"] is priv and set(r["actor"]) == {f"{i}.{k}" for i in (0, 2, 4) for k in ("weight", "bias")}


def test_shipped_policy_loads_and_steers_within_limits():
    d = json.loads((ROOT / "policies" / "sparse_probe_privileged_critic_seed0.json").read_text())
    pol = sp.SparsePolicy(d["actor"])
    h = pol(0.0, _v(0, 0, 0.0), [_v(0, 1500, 180.0)], 0.0)
    dev = (h + 180.0) % 360.0 - 180.0
    assert abs(dev) <= sp.MAX_ALT_DEG + 1e-9


def test_report_matches_json_and_is_honest():
    out = json.loads((ROOT / "reports" / "validation" / "sparse_probe.json").read_text())
    assert len(out["runs"]) == 4
    s = sp.summarize(out)
    assert s["privileged/bare"]["collision_worst"] <= 0.02
    assert s["sparse/bare"]["collision_worst"] > s["privileged/bare"]["collision_worst"]  # the reported seed failure
    assert s["sparse/rta"]["collision_worst"] < s["sparse/bare"]["collision_worst"]
    md = (ROOT / "reports" / "validation" / "sparse_probe.md").read_text()
    assert md == sp.render_md(out) and "not a COLREG compliance" in md
