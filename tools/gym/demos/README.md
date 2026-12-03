# Yard-Sea-v0 demos

Three runnable end-to-end demonstrations. Each runs on a laptop in under a minute, from `tools/gym`
with the gym requirements installed (numpy, gymnasium, matplotlib):

```bash
cd tools/gym
python -m demos.hull_search      # or: make demo-hull     (~5 s)
python -m demos.colreg_safety    # or: make demo-colreg   (~25 s on 8 cores, ~2 min on 1)
python -m demos.grader_release   # or: make demo-grader   (~1 s)
python -m demos                  # all three;  make test-demos checks they reproduce
```

Each writes `demos/results/<demo>/`: PNG plots, `report.md` (numbers + reading + limits),
`summary.json` (the numbers `tests/test_demos.py` re-derives) and `evidence.jsonl` (one JSON record
per step / run / grade, with a provenance header). Results are committed and reproduce exactly:
seeds are fixed and the signed logs use a **public, fixed demo key** (`demos/_common.py`) — fine for
a demo, never for a real grading run (`signed_log.new_key()`). Key PNGs are also copied to
`$DEMOS_SHOWCASE_DIR/yard/` (default `/workspace/demos-out/yard/`; set it empty to skip).

## 1. `hull_search` — fixed-mission hull search, kept inside the validated envelope

From a KCS-proportioned parent (L 230 m, Fn 0.20), 8 seeds × 40 steps, tiered reward. All arms are
judged by total L1 calm-water resistance R_T at the parent's speed in m/s:

| arm | R_T reduction (L1, median) | Michell cross-check | finals in tank-validated envelope |
|---|---|---|---|
| default reward (`single_fn`) | −312 % (displacement +1144 %) | −274 % | 0/8 |
| `fixed_mission` | +12.5 % | **−11.6 %** | 0/8 |
| `fixed_mission` + `envelope_gate` | **+7.9 %** | **+11.9 %** | **8/8** |
| random, arm-3 rules | −15.3 % | −12.2 % | 1/8 |

What it shows: (1) the default reward pays for volume, so "lower C_T" can mean a ship 12× bigger
that needs 4× the thrust — `reward_mode="fixed_mission"` (new: same displacement ±3 %, same speed,
objective R_T) fixes the comparison; (2) without a gate the search finds its gains where the L1
oracle was never checked against a tank, and a second oracle reverses the sign; (3)
`envelope_gate=True` (new) makes leaving the tank-validated envelope a hard failure — a smaller gain
that survives the cross-check. The best gated run re-grades to score 1 from its signed log.
Limits: L1 HM-style estimate on a parametric hull; Michell uses Wigley-form synthetic offsets (a
direction check, not a measurement); envelope = box around 7 validated tank points; ≈ 2 % of any
gain comes from sitting at the −3 % displacement edge. Not an ITTC powering prediction.

## 2. `colreg_safety` — Simplex RTA and GNSS integrity under spoofing

6 encounter kinds × 6 variants (incl. `gnss_spoof_ramp`, `gnss_glitch`) × 10 seeds = 360 runs per cell:

| policy | bare | Simplex RTA | RTA + GNSS integrity |
|---|---|---|---|
| rule baseline | 1 collision | 1 | 0 |
| learned set-based (`colreg_set_v0`) | 4 | 0 | 0 |
| untrusted stand-in (ignores traffic) | 222 (61.7 %) | 1 | 0 |

The spoof-ramp trace shows the rule baseline's one collision: the perceived track walks 2.6 km off
the true one, the CPA monitor is fed the spoofed position and does not intervene; with the integrity
monitor the same run passes at 1088 m. Price: with the integrity monitor the fallback is in charge
46–56 % of the time (5–21 % for plain RTA). Limits: point-mass kinematics, scripted targets,
convention thresholds, injected GNSS offsets (no receiver model), small collision counts. Not a
COLREG compliance claim, not a safety case.

## 3. `grader_release` — why the grader replays instead of trusting the log

6 honest hill-climb solutions and 18 scripted cheats, three graders:

| grader | release check | cheats scored 0 |
|---|---|---|
| trust the claim record | FAIL | 6/18 |
| verify HMAC chain, then trust | FAIL | 12/18 |
| shipped: signature + task + structure + replay + re-measure | **PASS** | **18/18** (honest 6/6 → 1) |

The six cheats that survive signature checking are re-signed with a leaked key (inflated rewards,
teleported state, inflated claim, task swap, over budget, NaN reward). Limit: the grader proves the
episode happened as logged under the harness's own oracle, not that the hull is good in a tank.
