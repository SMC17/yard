# `reward_mode="fixed_mission"` and `envelope_gate=True`

**fixed_mission.** `C_T` is a coefficient: a bigger hull lowers it while needing more thrust, and the
default `single_fn` reward also pays `0.5·Δ∇/∇0` for volume. A search under the default reward from a
KCS-proportioned parent grows displacement by ≈ 11× and needs ≈ 4× the resistance at the original
speed (`demos/hull_search`). `fixed_mission` compares like for like: the candidate's `Fn` is re-derived
from the parent's ship speed in m/s and its own length (the Fn action is overridden), displacement must
stay within ±`disp_tol` (default 3 %, a convention for "same payload"; outside it is a typed
`constraint` failure `displacement_outside_mission_band`), and the quality term is
`2·(R_T0 − R_T)/R_T0` (L1 calm water) plus the small GM / stability terms, without the volume term.
`claim_done` judges improvement on `R_T` at the mission, not on `C_T`.

**envelope_gate.** `applicability.assess` already reports, advisorily, whether a design lies inside
the box spanned by tank points where the L1 oracle was within ±10 % of measured C_T (and whose nearest
tank point did not fail). With `envelope_gate=True` that becomes a hard `envelope` failure
`outside_tank_validated_envelope` in the step pack (key `envelope_gate`), the candidate reward, the
tiered reward and `claim_done`. In the demo the ungated fixed-mission search ends outside the envelope
in 8/8 seeds with +12.5 % (L1) that a Michell thin-ship cross-check reverses (−11.6 %); gated, 8/8 stay
inside with +7.9 % (L1) / +11.9 % (Michell, Wigley-form offsets — a direction check only).

Both are off by default, so existing tasks, signed logs and studies are unchanged
(`grading_yard.make_task` only adds `envelope_gate` to the task when set).
