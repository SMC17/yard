# Typed failures and validity vs quality (`failures.py`, `failures_yard.py`)

Every step and claim evidence pack now carries `failures`: a list of typed failures
(`mesh`, `divergence`, `nonfinite`, `timeout`, `oracle_unavailable`, `constraint`,
`stability`, `capacity`, `envelope`, `fidelity_mismatch`, `claim`). Monitor rejections are
typed by their L0 violation (e.g. `gm0_below_floor` → `stability`), acceptance-gate failures by
check name, teacher skips by reason (`checkMesh_failed` → `mesh`, `simpleFoam_failed` →
`divergence`, missing binaries → `oracle_unavailable`). `failures_yard.classify_teacher` does the
same for OpenFOAM / Capytaine / Michell result dicts.

A freeboard floor (`hull.freeboard_check`, **convention**: freeboard ≥ max(0.3 m, 0.01 L) on the
box-like depth model, not a Load Line assessment) is recorded in every pack as a `capacity`
failure. It is not part of the legacy L0 monitor, so existing rewards are unchanged.

`failures.validity_quality_report` reports validity (rate, Wilson 95 % interval, failure
histogram) and quality of valid rows only, never one blended number.
`python -m yard_sea_v0.validity_report` → `reports/validation/validity_quality.md`:

| policy | evaluations | validity rate (95 % CI) | failures by type | quality median | quality best |
|---|---|---|---|---|---|
| random | 270 | 96.7 % (93.8–98.2 %) | constraint 9 | −2.07 % | +5.57 % |
| hillclimb | 270 | 99.3 % (97.3–99.8 %) | capacity 1, constraint 1 | +8.41 % | +22.22 % |

`failures.py` is domain-neutral and shared byte-for-byte with SMC17/strip (`tests/test_shared_sync.py`).
