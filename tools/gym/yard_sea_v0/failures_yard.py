"""Yard rules for typed failures (``failures.py``) on evidence packs and teacher results."""

from __future__ import annotations

import math
from typing import Any, Mapping

from .failures import Rule, TypedFailure, typed

RULES: tuple[Rule, ...] = (
    (r"^gm0_below_floor", "stability"),
    (r"^freeboard_below_floor", "capacity"),
    (r"(?i)mesh|snappy|\bstl", "mesh"),
    (r"simpleFoam_failed|diverg|not_settled|settl|not_converged", "divergence"),
    (r"timeout|timed_out", "timeout"),
    (r"not_available|unavailable|not_installed|no_binary|docker|loader", "oracle_unavailable"),
    (r"_finite$", "nonfinite"),
    (r"fidelity", "fidelity_mismatch"),
    (r"^(Fn_in_envelope|Rn_above|Ct_plausible|Cw_non_negative|in_declared|in_tank)", "envelope"),
    (r"^(L_B|T_B|Cb|lcb_frac)_out_of_band|non_positive|hydrostatic_model_outside", "constraint"),
)


def classify_pack(pack: Mapping[str, Any]) -> list[TypedFailure]:
    """Typed failures for one yard step / claim evidence pack (empty list = valid)."""
    out: list[TypedFailure] = []
    mon = pack.get("monitor") or {}
    if mon and not mon.get("allow", True):
        out += typed(mon.get("reason_codes") or [], RULES, source="monitor")
    res = pack.get("resistance")
    if mon.get("allow", True) and res is not None:
        for k in ("Ct", "Rt_N"):
            v = res.get(k)
            if v is None or not math.isfinite(float(v)):
                out.append(TypedFailure("nonfinite", f"{k}_finite", str(v), "oracle"))
    acc = pack.get("acceptance") or {}
    out += [f for f in typed(acc.get("failed_checks") or [], RULES, source="acceptance", default="envelope")
            if (f.type, f.code) not in {(g.type, g.code) for g in out}]
    for key in ("multi_froude", "sea_state"):
        mf = pack.get(key)
        if isinstance(mf, Mapping) and mf.get("accepted") is False:
            out.append(TypedFailure("envelope", f"{key}_not_accepted", "", key))
    ap = pack.get("envelope_gate")  # set only when the env gates on the envelope (advisory "applicability" is not a failure)
    if isinstance(ap, Mapping) and ap.get("in_validated_envelope") is False:
        out.append(TypedFailure("envelope", "outside_tank_validated_envelope", "; ".join(ap.get("violations") or [])[:200],
                                "envelope_gate"))
    fm = pack.get("fixed_mission")
    if isinstance(fm, Mapping) and fm.get("accepted") is False:
        out.append(TypedFailure("constraint", "displacement_outside_mission_band",
                                f"{fm.get('displacement_change', float('nan')):+.3f} vs ±{fm.get('disp_tol', 0):.3f}", "fixed_mission"))
    fb = pack.get("freeboard")
    if isinstance(fb, Mapping) and fb.get("passed") is False:
        out.append(TypedFailure("capacity", "freeboard_below_floor",
                                f"{fb['freeboard_m']:.3f}<{fb['required_m']:.3f}", "freeboard"))
    if pack.get("type") == "claim" and not pack.get("accepted", True):
        out += [TypedFailure("claim", r.split(":", 1)[0], r.partition(":")[2], "claim") for r in pack.get("reasons", [])]
    return out


def classify_teacher(result: Mapping[str, Any] | None, *, keys: tuple[str, ...] = ("Ct",)) -> list[TypedFailure]:
    """Typed failures for an L1.5 / L2 / L3 teacher result dict (OpenFOAM, Capytaine, Michell)."""
    r = dict(result or {})
    if r.get("skipped"):
        reason = str(r.get("skip_reason") or "skipped")
        return typed([reason], RULES, source=str(r.get("teacher") or "teacher"), default="oracle_unavailable")
    out = []
    for k in keys:
        v = r.get(k)
        if v is None or not (isinstance(v, (int, float)) and math.isfinite(float(v))):
            out.append(TypedFailure("nonfinite", f"{k}_finite", str(v), str(r.get("teacher") or "teacher")))
    return out
