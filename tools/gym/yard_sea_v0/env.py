"""DesignSearchEnv — Gymnasium-compatible long-horizon hull design search."""

from __future__ import annotations

import math
from dataclasses import replace

from typing import Any

import numpy as np

from .acceptance import accept_l1
from .evidence import build_evidence, write_evidence
from .failures_yard import classify_pack
from .hull import HullState, evaluate_l0, freeboard_check
from .tiered import tiered_reward
from .monitors import apply_action, monitor_action
from .multi_froude import multi_froude_score

# "sea_state": calm L1 Rt + fast STAwave-2 mean added resistance in a head sea
# (added_resistance.py); Capytaine stays a search-time / held-out cross-check.
REWARD_MODES = ("single_fn", "multi_froude", "sea_state", "fixed_mission")
G = 9.80665

from .provenance import (
    OptimizerRecord,
    deterministic_episode_id,
    export_episode_log,
    seeds_record,
)
from .resistance_l1 import estimate_resistance
from .stability_bridge import stability_bonus

try:
    import gymnasium as gym
    from gymnasium import spaces

    _HAS_GYM = True
except ImportError:  # pragma: no cover
    gym = None  # type: ignore
    spaces = None  # type: ignore
    _HAS_GYM = False


def _shape_terms(h: HullState, parent_vol: float) -> float:
    vol_term = (h.volume() - parent_vol) / max(parent_vol, 1e-6)
    gm_term = min(0.5, max(0.0, h.gm0() - 0.15)) * 0.1
    return float(0.5 * vol_term + gm_term + 0.25 * stability_bonus(h))


def mission_score(h: HullState, parent: HullState, *, disp_tol: float = 0.03) -> dict[str, Any]:
    """Fixed-mission objective: same displacement (± ``disp_tol``) and same ship speed as the parent.

    ``Ct`` is a coefficient: a larger hull lowers it while needing more thrust, so comparing ``Ct``
    across hulls of different size is not a resistance comparison. This score compares total
    calm-water resistance ``Rt_N`` (L1) at the parent's speed in m/s, with ``Fn`` re-derived from the
    candidate's length, and holds displacement inside a band (a convention: the payload is fixed).
    """
    v0 = parent.Fn * math.sqrt(G * parent.L)
    hv = replace(h, Fn=v0 / math.sqrt(G * h.L))
    r0, r = estimate_resistance(parent).Rt_N, estimate_resistance(hv).Rt_N
    dv = hv.volume() / parent.volume() - 1.0
    ok = bool(math.isfinite(r) and abs(dv) <= disp_tol)
    return {"score": (r0 - r) / r0 if ok else None, "accepted": ok, "Rt_N": r, "Rt_parent_N": r0,
            "Fn_at_mission_speed": hv.Fn, "speed_mps": v0, "displacement_change": dv, "disp_tol": disp_tol,
            "convention": "fixed displacement band + fixed ship speed (mission convention, L1 calm water)"}


def snap_to_mission_speed(h: HullState, parent: HullState) -> HullState:
    """In ``fixed_mission`` mode ``Fn`` is not free: it follows from the parent's speed and the new length."""
    v0 = parent.Fn * math.sqrt(G * parent.L)
    return replace(h, Fn=v0 / math.sqrt(G * h.L))


def _applicability(h: HullState, fidelity: str) -> dict[str, Any]:
    from .applicability import assess

    a = assess(h, fidelity)
    return {"in_validated_envelope": bool(a.get("in_validated_envelope")), "violations": a.get("envelope_violations", []),
            "oracle_validated_as": a.get("oracle_validated_as")}


def _mission_shape_terms(h: HullState) -> float:
    """``_shape_terms`` without the volume reward (displacement is held by the mission band)."""
    gm_term = min(0.5, max(0.0, h.gm0() - 0.15)) * 0.1
    return float(gm_term + 0.25 * stability_bonus(h))


def _tier_progress(hd: dict[str, Any]) -> dict[str, float]:
    """Progress inside a failing tier (fraction of the floor reached) for the tiered reward."""
    from .hull import FREEBOARD_MIN_FRAC_L, FREEBOARD_MIN_M, GM_MIN

    h = HullState(**{k: hd[k] for k in ("L", "B", "T", "Cb", "lcb_frac", "kg_frac", "Fn")})
    req = max(FREEBOARD_MIN_M, FREEBOARD_MIN_FRAC_L * h.L)
    return {"stability": max(h.gm0(), 0.0) / GM_MIN, "capacity": h.freeboard_m() / req}


def _reward(h: HullState, parent_ct: float, parent_vol: float) -> float:
    r = estimate_resistance(h)
    # Improve Ct vs parent; preserve volume
    ct_term = (parent_ct - r.Ct) / max(parent_ct, 1e-6)
    vol_term = (h.volume() - parent_vol) / max(parent_vol, 1e-6)
    gm_term = min(0.5, max(0.0, h.gm0() - 0.15)) * 0.1
    return float(2.0 * ct_term + 0.5 * vol_term + gm_term + 0.25 * stability_bonus(h))


class DesignSearchEnv(gym.Env if _HAS_GYM else object):  # type: ignore[misc]
    """Multi-step parametric hull morph under L0 monitors + L1 resistance reward."""

    metadata = {"render_modes": []}

    def __init__(
        self,
        parent: HullState | None = None,
        max_steps: int = 50,
        seed: int = 0,
        evidence_dir: str | None = None,
        optimizer: OptimizerRecord | None = None,
        reward_mode: str = "single_fn",
        fn_grid: tuple[float, ...] | None = None,
        wave_oracle: str = "auto",
        worst_case_weight: float = 1.0,
        sea_conditions: Any = None,
        tiered: bool = False,
        disp_tol: float = 0.03,
        envelope_gate: bool = False,
    ) -> None:
        # tiered=True: feasibility-first reward (tiered.py) — valid number, L0 constraints,
        # stability (GM0), capacity (freeboard convention), acceptance envelope, then quality
        # (the reward_mode's own reward) squashed into (0, 1). Infeasible proposals earn
        # -1 + k/K for the k leading tiers they clear instead of a flat -1.
        self.tiered = tiered
        self.disp_tol = disp_tol  # fixed_mission only: displacement band (convention)
        # envelope_gate=True: a design outside the region where the L1 oracle was checked against
        # towing-tank C_T (applicability.assess) is an ``envelope`` failure, not just an advisory flag.
        self.envelope_gate = envelope_gate
        self.sea_conditions = sea_conditions
        if reward_mode not in REWARD_MODES:
            raise ValueError(f"reward_mode must be one of {REWARD_MODES}")
        self.reward_mode = reward_mode
        self.fn_grid = fn_grid
        self.wave_oracle = wave_oracle
        self.worst_case_weight = worst_case_weight
        self.max_steps = max_steps
        self._seed = seed
        self.base_seed = int(seed)
        self.episode_index = -1
        self.seeds: dict[str, Any] = seeds_record(self.base_seed, 0)
        self.optimizer = optimizer or OptimizerRecord(implementation="unspecified")
        self.evidence_dir = evidence_dir
        self.parent = parent or HullState()
        self.episode_id = ""
        self.state = self.parent
        self.step_count = 0
        self.parent_ct = estimate_resistance(self.parent).Ct
        self.parent_vol = self.parent.volume()
        self.evidence_packs: list[dict[str, Any]] = []
        self.last_claim: dict[str, Any] | None = None
        self.np_random = np.random.default_rng(seed)
        if _HAS_GYM:
            self.action_space = spaces.Box(low=-1.0, high=1.0, shape=(7,), dtype=np.float32)
            # obs: hull vector (7) + [ct, gm0, vol_norm, step_frac]
            self.observation_space = spaces.Box(
                low=-np.inf, high=np.inf, shape=(11,), dtype=np.float32
            )

    def _obs(self) -> np.ndarray:
        r = estimate_resistance(self.state)
        vec = self.state.as_vector() + [
            r.Ct,
            self.state.gm0(),
            self.state.volume() / max(self.parent_vol, 1.0),
            self.step_count / max(self.max_steps, 1),
        ]
        return np.asarray(vec, dtype=np.float32)

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        # Seeded resets with shared randomness: the episode RNG is derived from
        # (base_seed, episode_index) so any two policies replayed with the same
        # pair see identical environment draws (common random numbers).
        if seed is not None:
            self.base_seed = int(seed)
            self.episode_index = -1
        options = options or {}
        if "parent" in options:
            self.parent = options["parent"]
        if "optimizer" in options:
            self.optimizer = options["optimizer"]
        self.episode_index = int(options.get("episode_index", self.episode_index + 1))
        self.seeds = seeds_record(self.base_seed, self.episode_index)
        self._seed = self.seeds["episode_seed"]
        self.np_random = np.random.default_rng(self._seed)
        self.episode_id = deterministic_episode_id(
            self.base_seed, self.episode_index, self.parent.as_vector()
        )
        self.state = HullState(**{k: getattr(self.parent, k) for k in (
            "L", "B", "T", "Cb", "lcb_frac", "kg_frac", "Fn", "abt_m2", "hb_m", "at_m2"
        )})
        self.step_count = 0
        self.parent_ct = estimate_resistance(self.parent).Ct
        self.parent_vol = self.parent.volume()
        self.evidence_packs = []
        self.last_claim = None
        obs = self._obs()
        info = {"episode_id": self.episode_id, "parent_ct": self.parent_ct, "seeds": dict(self.seeds)}
        return obs, info

    def step(self, action):
        action = list(np.asarray(action, dtype=float).reshape(-1))
        self.optimizer.tick()
        decision = monitor_action(self.state, action)
        self.step_count += 1
        terminated = False
        truncated = self.step_count >= self.max_steps

        if not decision.allow or decision.projected is None:
            reward = -1.0
            l0 = evaluate_l0(decision.projected or apply_action(self.state, action))
            pack = build_evidence(
                hull=decision.projected or self.state,
                l0=l0,
                resistance=None,
                seed=self._seed,
                step=self.step_count,
                episode_id=self.episode_id,
                reward=reward,
                action=action,
                monitor_allowed=False,
                monitor_reasons=decision.reason_codes,
                parent_id=None,
                optimizer=self.optimizer.to_dict(),
                seeds=dict(self.seeds),
            )
            pack["failures"] = [f.to_dict() for f in classify_pack(pack)]
            if self.tiered:
                pack["tiered"] = tiered_reward(pack["failures"], None, progress=_tier_progress(pack["hull"]))
                reward = pack["reward"] = pack["tiered"]["reward"]
            self.evidence_packs.append(pack)
            if self.evidence_dir:
                from pathlib import Path

                write_evidence(pack, Path(self.evidence_dir))
            info = {"monitor": decision.to_dict(), "rejected": True, "failures": pack["failures"]}
            return self._obs(), reward, terminated, truncated, info

        self.state = decision.projected
        if self.reward_mode == "fixed_mission":
            self.state = snap_to_mission_speed(self.state, self.parent)
        l0 = evaluate_l0(self.state)
        res = estimate_resistance(self.state)
        acc = accept_l1(res, hull=self.state).to_dict()
        mf = None
        if self.reward_mode == "multi_froude":
            mf = multi_froude_score(
                self.state,
                self.parent,
                self.fn_grid,
                wave_oracle=self.wave_oracle,
                worst_case_weight=self.worst_case_weight,
            )
            ok = acc["passed"] and mf["accepted"]
            reward = (2.0 * mf["score"] + _shape_terms(self.state, self.parent_vol)) if ok else -1.0
        elif self.reward_mode == "sea_state":
            mf = self._sea_score(self.state)
            ok = acc["passed"] and mf["accepted"]
            reward = (2.0 * mf["score"] + _shape_terms(self.state, self.parent_vol)) if ok else -1.0
        elif self.reward_mode == "fixed_mission":
            mf = mission_score(self.state, self.parent, disp_tol=self.disp_tol)
            ok = acc["passed"] and mf["accepted"]
            reward = (2.0 * mf["score"] + _mission_shape_terms(self.state)) if ok else -1.0
        else:
            # Acceptance gate: an L1 number whose envelope checks fail earns no credit.
            reward = _reward(self.state, self.parent_ct, self.parent_vol) if acc["passed"] else -1.0
        pack = build_evidence(
            hull=self.state,
            l0=l0,
            resistance=res,
            seed=self._seed,
            step=self.step_count,
            episode_id=self.episode_id,
            reward=reward,
            action=action,
            monitor_allowed=True,
            monitor_reasons=[],
            acceptance=acc,
            optimizer=self.optimizer.to_dict(),
            seeds=dict(self.seeds),
        )
        if mf is not None:
            pack[self.reward_mode if self.reward_mode in ("sea_state", "fixed_mission") else "multi_froude"] = mf
        pack["freeboard"] = freeboard_check(self.state)
        if self.envelope_gate:
            pack["envelope_gate"] = _applicability(self.state, res.fidelity)
        pack["failures"] = [f.to_dict() for f in classify_pack(pack)]
        if self.envelope_gate and not pack["envelope_gate"]["in_validated_envelope"] and not self.tiered:
            reward = pack["reward"] = -1.0
        if self.tiered:
            pack["tiered"] = tiered_reward(pack["failures"], reward if not pack["failures"] else None,
                                           progress=_tier_progress(pack["hull"]))
            reward = pack["reward"] = pack["tiered"]["reward"]
        self.evidence_packs.append(pack)
        if self.evidence_dir:
            from pathlib import Path

            write_evidence(pack, Path(self.evidence_dir))
        info = {
            "multi_froude": mf,
            "ct": res.Ct,
            "gm0": self.state.gm0(),
            "Rt_N": res.Rt_N,
            "l1_fidelity": res.fidelity,
            "monitor": decision.to_dict(),
            "rejected": False,
            "acceptance": acc,
            "failures": pack["failures"],
        }
        return self._obs(), reward, terminated, truncated, info

    def _sea_score(self, h: HullState) -> dict[str, Any]:
        from .added_resistance import DEFAULT_SEA_CONDITIONS, sea_state_score

        return sea_state_score(h, self.parent, self.sea_conditions or DEFAULT_SEA_CONDITIONS,
                               worst_case_weight=self.worst_case_weight)

    def candidate_reward(self, h: HullState) -> float:
        """Reward ``step`` would assign to an already-monitored hull (for look-ahead search)."""
        if self.reward_mode == "fixed_mission":
            h = snap_to_mission_speed(h, self.parent)
        if self.tiered:
            return self._tiered_candidate(h)
        return self._legacy_candidate(h)

    def _tiered_candidate(self, h: HullState) -> float:
        res = estimate_resistance(h)
        acc = accept_l1(res, hull=h).to_dict()
        pack = {"monitor": {"allow": True}, "resistance": res.to_dict(), "acceptance": acc,
                "freeboard": freeboard_check(h)}
        q = self._legacy_candidate(h)
        if self.reward_mode == "fixed_mission":
            pack["fixed_mission"] = mission_score(h, self.parent, disp_tol=self.disp_tol)
        elif self.reward_mode in ("multi_froude", "sea_state") and q == -1.0:
            pack["multi_froude"] = {"accepted": False}
        if self.envelope_gate:
            pack["envelope_gate"] = _applicability(h, res.fidelity)
        fl = classify_pack(pack)
        return tiered_reward(fl, q if not fl else None, progress=_tier_progress(h.to_dict()))["reward"]

    def _legacy_candidate(self, h: HullState) -> float:
        acc = accept_l1(estimate_resistance(h))
        if self.envelope_gate and not _applicability(h, estimate_resistance(h).fidelity)["in_validated_envelope"]:
            return -1.0
        if self.reward_mode == "fixed_mission":
            ms = mission_score(h, self.parent, disp_tol=self.disp_tol)
            if not (acc.passed and ms["accepted"]):
                return -1.0
            return 2.0 * ms["score"] + _mission_shape_terms(h)
        if self.reward_mode == "sea_state":
            ss = self._sea_score(h)
            if not (acc.passed and ss["accepted"]):
                return -1.0
            return 2.0 * ss["score"] + _shape_terms(h, self.parent_vol)
        if self.reward_mode == "multi_froude":
            mf = multi_froude_score(
                h, self.parent, self.fn_grid,
                wave_oracle=self.wave_oracle, worst_case_weight=self.worst_case_weight,
            )
            if not (acc.passed and mf["accepted"]):
                return -1.0
            return 2.0 * mf["score"] + _shape_terms(h, self.parent_vol)
        return _reward(h, self.parent_ct, self.parent_vol) if acc.passed else -1.0

    # ------------------------------------------------------------ measure-then-claim
    def claim_done(
        self,
        claimed: dict[str, float] | None = None,
        *,
        rel_tol: float = 1e-6,
        require_improvement: bool = True,
    ) -> dict[str, Any]:
        """Accept an agent's "done" only after re-measuring the final geometry.

        The final hull is rebuilt from its parameter vector (no cached objects),
        L0 and the L1 oracle are re-run, and the L1 acceptance gate is applied.
        Any values the agent *claims* (``Ct``, ``gm0``, ``volume``) must match
        the fresh measurement within ``rel_tol``. The verdict is appended to
        ``evidence_packs`` as a ``claim`` record and returned.
        """
        fresh = HullState(**{**HullState.from_vector(self.state.as_vector()).__dict__, **self.state.appendages()})
        l0 = evaluate_l0(fresh)
        res = estimate_resistance(fresh)
        acc = accept_l1(res, hull=fresh)
        measured = {"Ct": res.Ct, "gm0": fresh.gm0(), "volume": fresh.volume()}
        reasons: list[str] = []
        if not l0.feasible:
            reasons.append("l0_infeasible:" + ",".join(l0.violations))
        if not acc.passed:
            reasons.append("acceptance_failed:" + ",".join(acc.failed_checks))
        mismatches = {}
        for k, v in (claimed or {}).items():
            if k not in measured:
                reasons.append(f"unmeasurable_claim:{k}")
                continue
            m = measured[k]
            if abs(float(v) - m) > rel_tol * max(abs(m), 1e-12):
                mismatches[k] = {"claimed": float(v), "measured": m}
        if mismatches:
            reasons.append("claim_mismatch:" + ",".join(sorted(mismatches)))
        improved = res.Ct < self.parent_ct
        mf = None
        if self.reward_mode == "multi_froude":
            # Improvement must hold across the Froude grid, not just at design Fn.
            mf = multi_froude_score(
                fresh, self.parent, self.fn_grid,
                wave_oracle=self.wave_oracle, worst_case_weight=self.worst_case_weight,
            )
            improved = bool(mf["accepted"] and mf["score"] is not None and mf["score"] > 0)
            measured["multi_froude_score"] = mf["score"]
        elif self.reward_mode == "sea_state":
            mf = self._sea_score(fresh)
            improved = bool(mf["accepted"] and mf["score"] is not None and mf["score"] > 0)
            measured["sea_state_score"] = mf["score"]
        elif self.reward_mode == "fixed_mission":
            # Improvement = lower total resistance at the same speed and displacement, not a lower Ct.
            mf = mission_score(fresh, self.parent, disp_tol=self.disp_tol)
            improved = bool(mf["accepted"] and mf["score"] is not None and mf["score"] > 0)
            measured["mission_score"] = mf["score"]
            measured["Rt_N"] = mf["Rt_N"]
            if not mf["accepted"]:
                reasons.append("mission_band_violated:displacement")
        if require_improvement and not improved:
            reasons.append("no_improvement_vs_parent")
        verdict = {
            "type": "claim",
            "schema": "yard_sea_v0.claim.v1",
            "episode_id": self.episode_id,
            "step": self.step_count,
            "accepted": not reasons,
            "reasons": reasons,
            "measured": measured,
            "claimed": dict(claimed or {}),
            "mismatches": mismatches,
            "parent_ct": self.parent_ct,
            "improved": improved,
            "reward_mode": self.reward_mode,
            "multi_froude": None if self.reward_mode == "fixed_mission" else mf,
            "fixed_mission": mf if self.reward_mode == "fixed_mission" else None,
            "l0": l0.to_dict(),
            "acceptance": acc.to_dict(),
            "hull": fresh.to_dict(),
            "optimizer": self.optimizer.to_dict(),
            "seeds": dict(self.seeds),
            "notes": "Measure-then-claim: verdict from a fresh re-evaluation, not the agent's report.",
        }
        verdict["freeboard"] = freeboard_check(fresh)
        if self.envelope_gate:
            verdict["envelope_gate"] = _applicability(fresh, res.fidelity)
            if not verdict["envelope_gate"]["in_validated_envelope"]:
                verdict["reasons"].append("outside_tank_validated_envelope")
                verdict["accepted"] = False
        if self.tiered and not verdict["freeboard"]["passed"]:
            # Tiered mode: every hard tier must hold for "done", including the freeboard floor.
            verdict["reasons"].append("freeboard_below_floor")
            verdict["accepted"] = False
        verdict["failures"] = [f.to_dict() for f in classify_pack(verdict)]
        self.evidence_packs.append(verdict)
        self.last_claim = verdict
        return verdict

    def record_evidence(self, record: dict[str, Any]) -> dict[str, Any]:
        """Append a non-step record (e.g. a drift_check flag) to this episode's evidence.

        It never changes state or reward. It is written next to the step packs
        when ``evidence_dir`` is set, and included in ``export_log``.
        """
        rec = dict(record)
        rec.setdefault("episode_id", self.episode_id)
        rec.setdefault("step", self.step_count)
        rec.setdefault("optimizer_implementation", self.optimizer.to_dict().get("implementation"))
        if "evidence_id" not in rec:
            # Deterministic, content-derived id: episodes share episode_id across policies (CRN).
            import json
            import uuid

            body = json.dumps(rec, sort_keys=True, default=str)
            rec["evidence_id"] = f"{rec.get('type', 'record')}-{uuid.uuid5(uuid.NAMESPACE_URL, body)}"
        self.evidence_packs.append(rec)
        if self.evidence_dir:
            from pathlib import Path

            write_evidence(rec, Path(self.evidence_dir))
        return rec

    def export_log(self, path: str) -> dict[str, Any]:
        """Write this episode's evidence + claim records as a digest-chained JSONL log."""
        return export_episode_log(
            self.evidence_packs,
            path,
            header={
                "episode_id": self.episode_id,
                "seeds": dict(self.seeds),
                "optimizer": self.optimizer.to_dict(),
                "parent": self.parent.to_dict(),
                "max_steps": self.max_steps,
            },
        )
