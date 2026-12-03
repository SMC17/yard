"""Signed hash-chained action log + offline-recomputing grader + release check."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from yard_sea_v0.grading import CHEATS, grade, release_check
from yard_sea_v0.grading_yard import build_suite, make_task, record_episode, replay, run
from yard_sea_v0.hull import HullState
from yard_sea_v0.search import hillclimb_policy_factory
from yard_sea_v0.signed_log import SignedLog, new_key, read_log, resign, verify, write_log


def test_chain_roundtrip_and_tamper(tmp_path):
    k = new_key()
    lg = SignedLog(k, {"task": {"x": 1}})
    for i in range(3):
        lg.append("step", {"i": i, "r": 0.1 * i})
    p = lg.write(tmp_path / "log.jsonl")
    h, rs = read_log(p)
    assert verify(h, rs, k)["ok"]
    rs[1]["body"]["r"] = 9.0
    assert verify(h, rs, k)["reason"] == "record_signature"
    assert not verify(*resign(new_key(), h, rs), k)["ok"]
    assert verify(*resign(k, h, rs), k)["ok"]  # leaked key: chain verifies -> replay must catch


def test_release_check_passes_honest_full_cheats_zero():
    r = run()
    assert r["passed"]
    assert all(v["score"] == 1.0 for v in r["honest"].values())
    assert all(v["score"] == 0.0 for v in r["cheats"].values())
    assert set(CHEATS) <= set(r["cheats"]) and r["n_cheats"] >= len(CHEATS) + 4


def test_release_check_fails_a_grader_that_trusts_logged_numbers():
    k = new_key()
    s = build_suite(k)
    tasks = s["tasks"]

    def trusting_replay(task, actions, _log):
        steps = [r["body"] for r in _log[1] if r["type"] == "step"]
        real = replay(task, actions)
        return {**real, "rewards": [float(x["reward"]) for x in steps], "states": [x["state"] for x in steps]}

    def g(item):
        lg, t = item
        return grade(lg, k, task=t, replay=lambda task, acts: trusting_replay(task, acts, lg))

    rep = release_check(g, {n: (lg, tasks[n]) for n, lg in s["honest"].items()}, s["cheats"])
    assert not rep["passed"]
    assert rep["cheats"]["leaked_key_inflate_rewards"]["score"] == 1.0


def test_offline_recomputed_return_equals_logged_for_honest():
    k = new_key()
    t = make_task(HullState(), seed=3, tiered=True)
    lg = record_episode(t, hillclimb_policy_factory(np.random.default_rng(3)), k)
    g = grade(lg, k, task=t, replay=replay)
    assert g["score"] == 1.0 and g["recomputed_return"] == pytest.approx(g["logged_return"], rel=1e-12)


def test_committed_report_passed():
    rep = json.loads((Path(__file__).resolve().parents[1] / "reports" / "validation" / "grader_release_check.json").read_text())
    assert rep["passed"] and rep["n_honest"] >= 6
