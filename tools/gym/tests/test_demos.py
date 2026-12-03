"""Demos run end to end and reproduce their committed numbers (demos/results/*/summary.json)."""
import json
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")

ROOT = Path(__file__).resolve().parents[1] / "demos" / "results"


@pytest.fixture
def tmp_results(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMOS_RESULTS_DIR", str(tmp_path))
    monkeypatch.setenv("DEMOS_SHOWCASE_DIR", "")
    return tmp_path


def _same(a, b, path=""):
    if isinstance(a, dict):
        assert set(a) == set(b), path
        for k in a:
            _same(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list):
        assert len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, f"{path}[{i}]")
    elif isinstance(a, float):
        assert a == pytest.approx(b, rel=1e-9, abs=1e-12), path
    else:
        assert a == b, path


@pytest.mark.parametrize("mod, files", [
    ("hull_search", ["progress.png", "envelope.png", "cross_oracle.png", "report.md", "evidence.jsonl",
                     "best_episode.signed.jsonl", "summary.json"]),
    ("grader_release", ["grader_matrix.png", "report.md", "evidence.jsonl", "summary.json"]),
    ("colreg_safety", ["collisions.png", "spoof_track.png", "report.md", "evidence.jsonl", "summary.json"]),
])
def test_demo_reproduces(tmp_results, mod, files):
    import importlib

    m = importlib.import_module(f"demos.{mod}")
    m.main()
    for f in files:
        assert (tmp_results / mod / f).stat().st_size > 0, f
    _same(json.loads((tmp_results / mod / "summary.json").read_text()), json.loads((ROOT / mod / "summary.json").read_text()))
    for line in (tmp_results / mod / "evidence.jsonl").read_text().splitlines():
        json.loads(line)


def test_committed_headline_numbers():
    h = json.loads((ROOT / "hull_search" / "summary.json").read_text())["summary"]
    g = h["fixed_mission+envelope_gate"]
    assert g["in_validated_envelope"] == g["n"] and g["rt_reduction_l1_median"] > 0 and g["rt_reduction_michell_median"] > 0
    assert h["fixed_mission"]["in_validated_envelope"] < h["fixed_mission"]["n"]
    assert h["default_reward"]["rt_reduction_l1_median"] < 0 < h["default_reward"]["displacement_change_median"]
    gr = json.loads((ROOT / "grader_release" / "summary.json").read_text())
    assert gr["offline_replay"]["passed"] and not gr["signature_only"]["passed"] and not gr["trust_self_report"]["passed"]
    c = json.loads((ROOT / "colreg_safety" / "summary.json").read_text())["summary"]
    assert c["untrusted_hold_course/bare"]["all"]["collision_rate"] > 0.3
    assert c["untrusted_hold_course/simplex_rta+gnss_integrity"]["all"]["collisions"] == 0
