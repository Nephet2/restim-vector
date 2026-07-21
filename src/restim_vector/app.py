from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import re
import sys
import time
import webbrowser
from collections import deque
from dataclasses import dataclass, asdict, field
from pathlib import Path

try:
    import msvcrt
except ImportError:
    msvcrt = None

from aiohttp import ClientSession, ClientTimeout, FormData, web
import websockets

VERSION = "0.1.0rc1+rc1d"
DISPLAY_VERSION = "0.1.0 RC1d"


PRESETS = {"A": 0.25, "B": 0.50, "C": 1.00, "D": 2.00}
SPEED_SCALES = {"2": 2.0, "3": 3.0, "4": 4.0, "5": 5.0}
SEND_RATES = {"1": 20.0, "2": 25.0, "3": 30.0}

SYNTHETIC_DEVICE = {
    "DeviceName": "Handy (Restim Bridge)",
    "DeviceIndex": 0,
    "DeviceMessages": {
        "LinearCmd": [{
            "ActuatorType": "Position",
            "StepCount": 100,
            "FeatureDescriptor": "Stroker",
        }],
        "ScalarCmd": [{
            "ActuatorType": "Vibrate",
            "StepCount": 20,
            "FeatureDescriptor": "Vibrator",
        }],
        "StopDeviceCmd": {},
    },
}


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


class AsymmetricResponse:
    """Causal attack/release smoother used to soften live Volume changes."""

    def __init__(self, attack_s: float = 0.65, release_s: float = 1.20, initial: float = 0.0) -> None:
        self.attack_s = max(0.001, float(attack_s))
        self.release_s = max(0.001, float(release_s))
        self.value = clamp01(initial)
        self.last_time: float | None = None

    def reset(self, value: float = 0.0, now: float | None = None) -> None:
        self.value = clamp01(value)
        self.last_time = now

    def step(self, now: float, target: float) -> float:
        target = clamp01(target)
        if self.last_time is None:
            self.last_time = now
            return self.value
        dt = max(0.0, now - self.last_time)
        self.last_time = now
        tau = self.attack_s if target > self.value else self.release_s
        blend = 1.0 - math.exp(-dt / tau)
        self.value += (target - self.value) * blend
        return clamp01(self.value)


class P0CandidateBank:
    """Stateful logged-only calibrated slow-release P0 candidate family."""

    def __init__(self, release_s: float = 0.10) -> None:
        self.release_s = float(release_s)
        self.slow_release = AsymmetricResponse(attack_s=0.25, release_s=self.release_s, initial=0.0)

    def set_release(self, release_s: float, now: float | None = None) -> None:
        release_s = float(release_s)
        if release_s not in {0.10, 0.30, 0.75, 1.50}:
            raise ValueError("P0 release must be one of 0.10, 0.30, 0.75, or 1.50 seconds")
        current = self.slow_release.value
        self.release_s = release_s
        self.slow_release = AsymmetricResponse(attack_s=0.25, release_s=release_s, initial=current)
        self.slow_release.reset(current, now)

    def reset(self, now: float | None = None) -> None:
        self.slow_release.reset(0.0, now)

    def generate(
        self, now: float, alpha: float, beta: float, normalised_speed: float,
        minimum_pct: int, maximum_pct: int,
    ) -> dict[str, float]:
        alpha = clamp01(alpha)
        beta = clamp01(beta)
        speed = clamp01(normalised_speed)
        radius = clamp01(math.hypot(alpha - 0.5, beta - 0.5) / 0.5)
        root_radius = math.sqrt(radius)
        shaped_activity = clamp01(0.65 * root_radius + 0.35 * speed)
        slow_activity = self.slow_release.step(now, shaped_activity)

        # Operator min/max values are a scaling window, not clipping limits.
        # The full normalised activity remains expressive across any selected
        # range; min == max deliberately produces a fixed output.
        scaled = map_candidate_to_range(slow_activity, minimum_pct, maximum_pct)
        return {
            "shaped_activity": shaped_activity,
            "slow_activity": slow_activity,
            "baseline_40_gain_30": scaled,
            "baseline_42_gain_30": scaled,
            "baseline_45_gain_27": scaled,
        }


class C0CandidateBank:
    """Hybrid causal logged-only carrier-frequency candidate family.

    The 1.8N comparison showed that B58/G29 best matched overall level, while
    fast-drop/slow-recovery dynamics best matched temporal shape. 1.8N combines
    those findings in three nearby variants so calibration and response timing
    can be compared against a known reference trace.
    """

    def __init__(self) -> None:
        self.envelope_slow = AsymmetricResponse(attack_s=0.30, release_s=1.20, initial=0.0)
        # Rising activity recovers slowly; falling activity drops quickly.
        self.hybrid_a_response = AsymmetricResponse(attack_s=1.80, release_s=0.12, initial=0.0)
        self.hybrid_b_response = AsymmetricResponse(attack_s=1.80, release_s=0.08, initial=0.0)
        self.hybrid_c_response = AsymmetricResponse(attack_s=2.50, release_s=0.12, initial=0.0)

    def reset(self, now: float | None = None) -> None:
        self.envelope_slow.reset(0.0, now)
        self.hybrid_a_response.reset(0.0, now)
        self.hybrid_b_response.reset(0.0, now)
        self.hybrid_c_response.reset(0.0, now)

    def generate(self, now: float, l0: float, alpha: float, beta: float, normalised_speed: float, minimum_pct: int, maximum_pct: int) -> dict[str, float]:
        speed = clamp01(normalised_speed)
        alpha_beta_envelope = clamp01(max(abs(clamp01(alpha) - 0.5), abs(clamp01(beta) - 0.5)) * 2.0)
        smoothed_envelope = self.envelope_slow.step(now, alpha_beta_envelope)
        activity = clamp01(0.73 * smoothed_envelope + 0.27 * speed)

        hybrid_a_activity = self.hybrid_a_response.step(now, activity)
        hybrid_b_activity = self.hybrid_b_response.step(now, activity)
        hybrid_c_activity = self.hybrid_c_response.step(now, activity)

        # Preserve each candidate's temporal character while scaling its
        # complete 0..1 activity into the operator-selected output window.
        return {
            "hybrid_a_b58_g29": map_candidate_to_range(hybrid_a_activity, minimum_pct, maximum_pct),
            "hybrid_b_b59_g28_fast_drop": map_candidate_to_range(hybrid_b_activity, minimum_pct, maximum_pct),
            "hybrid_c_b57_g30_slow_recovery": map_candidate_to_range(hybrid_c_activity, minimum_pct, maximum_pct),
        }


class P1P3CandidateBank:
    """Logged-only causal Pulse Width (P1) and Rise Time (P3) candidates.

    RFP defaults shown by the user:
      P1 = Speed 66.7% + Alpha-Limited 33.3%, range 5..65%
      P3 = Beta-Mirrored 50% + Speed-Inverted 50%, range 0..80%
      Beta mirror threshold = 0.5

    Several plausible causal definitions were evaluated side by side so the reference
    reference run can identify RFP's exact interpretation before either axis
    is permitted into outgoing T-Code.
    """

    def __init__(self) -> None:
        self.p1_slow = AsymmetricResponse(attack_s=0.18, release_s=0.45, initial=0.0)
        self.p3_slow = AsymmetricResponse(attack_s=0.35, release_s=0.65, initial=0.5)

    def reset(self, now: float | None = None) -> None:
        self.p1_slow.reset(0.0, now)
        self.p3_slow.reset(0.5, now)

    @staticmethod
    def _bounded(value: float, minimum_pct: int, maximum_pct: int) -> float:
        # Historical name retained for compatibility; semantics are scaling.
        return map_candidate_to_range(value, minimum_pct, maximum_pct)

    def generate(
        self, now: float, alpha: float, beta: float, normalised_speed: float,
        p1_min_pct: int, p1_max_pct: int, p3_min_pct: int, p3_max_pct: int,
        beta_mirror_threshold: float = 0.5,
    ) -> dict[str, float]:
        alpha = clamp01(alpha)
        beta = clamp01(beta)
        speed = clamp01(normalised_speed)
        threshold = max(0.001, min(0.5, float(beta_mirror_threshold)))

        # Plausible Alpha-Limited interpretations.
        alpha_direct = alpha
        alpha_centre_distance = clamp01(abs(alpha - 0.5) * 2.0)
        alpha_upper_limited = clamp01(max(0.0, alpha - threshold) / (1.0 - threshold))
        alpha_beta_gated = alpha if beta <= threshold else min(alpha, 1.0 - beta)
        alpha_beta_gated = clamp01(alpha_beta_gated)

        p1_direct_activity = clamp01((2.0 / 3.0) * speed + (1.0 / 3.0) * alpha_direct)
        p1_centre_activity = clamp01((2.0 / 3.0) * speed + (1.0 / 3.0) * alpha_centre_distance)
        p1_limited_activity = clamp01((2.0 / 3.0) * speed + (1.0 / 3.0) * alpha_upper_limited)
        p1_gated_activity = clamp01((2.0 / 3.0) * speed + (1.0 / 3.0) * alpha_beta_gated)
        p1_smoothed_activity = self.p1_slow.step(now, p1_gated_activity)

        # Plausible Beta-Mirrored interpretations. Mirroring folds the Beta
        # signal around the threshold so either side contributes comparably.
        beta_folded = clamp01(abs(beta - threshold) / threshold)
        beta_lower_mirror = beta if beta <= threshold else 1.0 - beta
        beta_lower_mirror = clamp01(beta_lower_mirror / threshold)
        beta_upper_mirror = 1.0 - beta_lower_mirror
        speed_inverted = 1.0 - speed

        p3_folded_activity = clamp01(0.5 * beta_folded + 0.5 * speed_inverted)
        p3_lower_activity = clamp01(0.5 * beta_lower_mirror + 0.5 * speed_inverted)
        p3_upper_activity = clamp01(0.5 * beta_upper_mirror + 0.5 * speed_inverted)
        p3_smoothed_activity = self.p3_slow.step(now, p3_lower_activity)

        return {
            "p1_speed_alpha_direct": self._bounded(p1_direct_activity, p1_min_pct, p1_max_pct),
            "p1_speed_alpha_centre": self._bounded(p1_centre_activity, p1_min_pct, p1_max_pct),
            "p1_speed_alpha_limited": self._bounded(p1_limited_activity, p1_min_pct, p1_max_pct),
            "p1_speed_alpha_beta_gated": self._bounded(p1_gated_activity, p1_min_pct, p1_max_pct),
            "p1_smoothed_gated": self._bounded(p1_smoothed_activity, p1_min_pct, p1_max_pct),
            # Selected output keys now scale the full smoothed activity into
            # the operator range. Names remain stable for logs and tooling.
            "p1_cal_b03_g50": self._bounded(p1_smoothed_activity, p1_min_pct, p1_max_pct),
            "p1_cal_b04_g519": self._bounded(p1_smoothed_activity, p1_min_pct, p1_max_pct),
            "p1_cal_b05_g54": self._bounded(p1_smoothed_activity, p1_min_pct, p1_max_pct),
            "p3_beta_folded_speed_inverted": self._bounded(p3_folded_activity, p3_min_pct, p3_max_pct),
            "p3_beta_lower_mirrored": self._bounded(p3_lower_activity, p3_min_pct, p3_max_pct),
            "p3_beta_upper_mirrored": self._bounded(p3_upper_activity, p3_min_pct, p3_max_pct),
            "p3_smoothed_lower_mirrored": self._bounded(p3_smoothed_activity, p3_min_pct, p3_max_pct),
            # Selected output keys scale the full smoothed activity into the
            # operator range. Names remain stable for logs and tooling.
            "p3_cal_b00_g35": self._bounded(p3_smoothed_activity, p3_min_pct, p3_max_pct),
            "p3_cal_bm017_g371": self._bounded(p3_smoothed_activity, p3_min_pct, p3_max_pct),
            "p3_cal_b00_g39": self._bounded(p3_smoothed_activity, p3_min_pct, p3_max_pct),
        }



def read_key() -> str | None:
    if msvcrt is None or not msvcrt.kbhit():
        return None
    key = msvcrt.getwch()
    if key in ("\x00", "\xe0"):
        if msvcrt.kbhit():
            msvcrt.getwch()
        return None
    return key.upper()


def format_tcode(alpha: float, beta: float, volume: float | None, interval_ms: int, pulse_frequency: float | None = None, carrier_frequency: float | None = None, pulse_width: float | None = None, rise_time: float | None = None) -> str:
    a = min(int(clamp01(alpha) * 9999), 9999)
    b = min(int(clamp01(beta) * 9999), 9999)
    command = f"L0{a:04d}I{interval_ms} L1{b:04d}I{interval_ms}"
    if volume is not None:
        v = min(int(clamp01(volume) * 9999), 9999)
        command += f" V0{v:04d}I{interval_ms}"
    if pulse_frequency is not None:
        p0 = min(int(clamp01(pulse_frequency) * 9999), 9999)
        command += f" P0{p0:04d}I{interval_ms}"
    if carrier_frequency is not None:
        c0 = min(int(clamp01(carrier_frequency) * 9999), 9999)
        command += f" C0{c0:04d}I{interval_ms}"
    if pulse_width is not None:
        p1 = min(int(clamp01(pulse_width) * 9999), 9999)
        command += f" P1{p1:04d}I{interval_ms}"
    if rise_time is not None:
        p3 = min(int(clamp01(rise_time) * 9999), 9999)
        command += f" P3{p3:04d}I{interval_ms}"
    return command


class SlewLimiter:
    """Causal rate limiter for live control axes."""
    def __init__(self, rate_per_second: float = 0.20, initial: float = 0.0) -> None:
        self.rate_per_second = max(0.001, float(rate_per_second))
        self.value = clamp01(initial)
        self.last_time: float | None = None

    def reset(self, value: float, now: float | None = None) -> float:
        self.value = clamp01(value)
        self.last_time = time.perf_counter() if now is None else now
        return self.value

    def step(self, now: float, target: float) -> float:
        target = clamp01(target)
        if self.last_time is None:
            self.last_time = now
            self.value = target
            return self.value
        dt = max(0.0, now - self.last_time)
        self.last_time = now
        maximum_change = self.rate_per_second * dt
        delta = target - self.value
        if abs(delta) <= maximum_change:
            self.value = target
        else:
            self.value += maximum_change if delta > 0 else -maximum_change
        self.value = clamp01(self.value)
        return self.value


class LiveTarget:
    def __init__(self) -> None:
        self.start_pos = 0.5
        self.target_pos = 0.5
        self.started_at = time.perf_counter()
        self.duration_s = 0.1
        self.last_received_at = 0.0
        self.command_count = 0
        self.script_endpoint_s = 0.0

    def reset_script_timeline(self) -> None:
        self.script_endpoint_s = 0.0
        self.command_count = 0

    def estimated_script_time_s(self, now: float) -> float:
        if self.command_count <= 0:
            return 0.0
        remaining = max(0.0, self.duration_s - max(0.0, now - self.started_at))
        return max(0.0, self.script_endpoint_s - remaining)

    def current_position(self, now: float) -> float:
        if self.duration_s <= 0:
            return self.target_pos
        p = clamp01((now - self.started_at) / self.duration_s)
        return self.start_pos + p * (self.target_pos - self.start_pos)

    def set_target(self, position: float, duration_ms: int, now: float) -> None:
        current = self.current_position(now)
        self.start_pos = current
        self.target_pos = clamp01(position)
        self.started_at = now
        self.duration_s = max(0.001, duration_ms / 1000.0)
        self.script_endpoint_s += self.duration_s
        self.last_received_at = now
        self.command_count += 1


class PresetEngine:
    def __init__(
        self,
        full_scale_speed: float = 4.0,
        min_distance: float = 0.20,
        speed_threshold: float = 0.57,
        initial_preset: str = "A",
        switch_blend_s: float = 0.25,
    ) -> None:
        self.full_scale_speed = full_scale_speed
        self.min_distance = min_distance
        self.speed_threshold = speed_threshold
        self.preset = initial_preset
        self.switch_blend_s = switch_blend_s

        self.history: deque[tuple[float, float]] = deque()
        self.max_history_s = max(PRESETS.values()) + 0.5
        self.last_l0: float | None = None
        self.last_time: float | None = None
        self.current_speed = 0.0
        self.blend_start_speed = 0.0
        self.blend_start_time: float | None = None

    @property
    def window_s(self) -> float:
        return PRESETS[self.preset]

    def set_preset(self, preset: str, now: float) -> bool:
        if preset not in PRESETS or preset == self.preset:
            return False
        self.preset = preset
        self.blend_start_speed = self.current_speed
        self.blend_start_time = now
        return True

    def set_full_scale_speed(self, value: float, now: float) -> bool:
        value = float(value)
        if value <= 0 or abs(value - self.full_scale_speed) < 1e-12:
            return False
        self.full_scale_speed = value
        self.blend_start_speed = self.current_speed
        self.blend_start_time = now
        return True

    def reset_input_history(self) -> None:
        self.history.clear()
        self.last_l0 = None
        self.last_time = None
        self.current_speed = 0.0
        self.blend_start_speed = 0.0
        self.blend_start_time = None

    def step(self, now: float, l0: float) -> dict:
        l0 = clamp01(l0)
        if self.last_l0 is None or self.last_time is None:
            raw_speed = 0.0
        else:
            dt = max(now - self.last_time, 1e-9)
            raw_speed = abs(l0 - self.last_l0) / dt

        self.history.append((now, raw_speed))
        cutoff = now - self.max_history_s
        while self.history and self.history[0][0] < cutoff:
            self.history.popleft()

        window_cutoff = now - self.window_s
        values = [v for t, v in self.history if t >= window_cutoff]
        target_speed = sum(values) / len(values) if values else 0.0

        if self.blend_start_time is not None and self.switch_blend_s > 0:
            p = clamp01((now - self.blend_start_time) / self.switch_blend_s)
            eased = p * p * (3.0 - 2.0 * p)
            self.current_speed = self.blend_start_speed + eased * (
                target_speed - self.blend_start_speed
            )
            if p >= 1.0:
                self.blend_start_time = None
        else:
            self.current_speed = target_speed

        normalised_speed = clamp01(self.current_speed / self.full_scale_speed)
        radius_ratio = clamp01(normalised_speed / self.speed_threshold)
        radius_scale = self.min_distance + (1.0 - self.min_distance) * radius_ratio
        radius = 0.5 * radius_scale

        theta = (1.0 - l0) * (3.0 * math.pi / 2.0)
        alpha = clamp01(0.5 + radius * math.cos(theta))
        beta = clamp01(0.5 + radius * math.sin(theta))

        self.last_l0 = l0
        self.last_time = now
        return {
            "preset": self.preset,
            "window_s": self.window_s,
            "l0": l0,
            "raw_speed": raw_speed,
            "smoothed_speed": self.current_speed,
            "normalised_speed": normalised_speed,
            "radius": radius,
            "alpha": alpha,
            "beta": beta,
        }


class LatestState:
    def __init__(self) -> None:
        self.sequence = 0
        self.generated_at = 0.0
        self.alpha = 0.5
        self.beta = 0.5
        self.volume = 0.0
        self.volume_live = True
        self.volume_disable_pending: float | None = None
        self.pulse_frequency = 0.0
        self.carrier_frequency = 0.0
        self.p0_live = False
        self.p0_disable_pending: float | None = None
        self.c0_live = False
        self.c0_disable_pending: float | None = None
        self.p1_live = False
        self.p1_disable_pending: float | None = None
        self.p3_live = False
        self.p3_disable_pending: float | None = None
        self.pulse_width = 0.0
        self.rise_time = 0.0

    def update(self, now: float, alpha: float, beta: float, volume: float, pulse_frequency: float | None = None, carrier_frequency: float | None = None, pulse_width: float | None = None, rise_time: float | None = None) -> None:
        self.sequence += 1
        self.generated_at = now
        self.alpha = alpha
        self.beta = beta
        self.volume = volume
        if pulse_frequency is not None:
            self.pulse_frequency = clamp01(pulse_frequency)
        if carrier_frequency is not None:
            self.carrier_frequency = clamp01(carrier_frequency)
        if pulse_width is not None:
            self.pulse_width = clamp01(pulse_width)
        if rise_time is not None:
            self.rise_time = clamp01(rise_time)


@dataclass
class ControlState:
    volume_min_pct: int = 40
    volume_max_pct: int = 100
    carrier_frequency_min_pct: int = 50
    carrier_frequency_max_pct: int = 100
    pulse_frequency_min_pct: int = 50
    pulse_frequency_max_pct: int = 99
    pulse_width_min_pct: int = 5
    pulse_width_max_pct: int = 65
    rise_time_min_pct: int = 0
    rise_time_max_pct: int = 80
    neutral_latched: bool = False
    invert_input: bool = False
    logging_enabled: bool = False
    shutdown_requested: bool = False
    shutdown_reason: str = ""
    live_volume_enabled: bool = True
    live_p0_enabled: bool = False
    pulse_frequency_target: float = 0.0
    pulse_frequency_transmitted: float = 0.0
    live_c0_enabled: bool = False
    carrier_frequency_target: float = 0.0
    carrier_frequency_transmitted: float = 0.0
    frequency_slew_pct_per_s: float = 100.0
    p0_slew_pct_per_s: float = 100.0
    p0_release_s: float = 0.10
    p0_capture_limiter_interventions: int = 0
    p0_capture_limiter_intervention_pct: float = 0.0
    live_p1_enabled: bool = False
    pulse_width_target: float = 0.0
    pulse_width_transmitted: float = 0.0
    live_p3_enabled: bool = False
    rise_time_target: float = 0.0
    rise_time_transmitted: float = 0.0
    shape_slew_pct_per_s: float = 10.0
    p1_slew_pct_per_s: float = 100.0
    p3_slew_pct_per_s: float = 100.0
    input_source: str = "mfp"
    darling_output_mode: str = "dry_run"
    darling_selected: bool = False
    darling_connected: bool = True
    darling_running: bool = False
    darling_position: float = 0.5
    darling_received_position: float = 0.5
    darling_sequence: int = 0
    darling_last_seen: float = 0.0
    darling_preview_alpha: float = 0.5
    darling_preview_beta: float = 0.5
    darling_preview_volume: float = 0.0
    darling_volume_equalisation_enabled: bool = True
    darling_volume_equalisation_target: float = 1.0
    darling_volume_equalisation_applied: float = 1.0
    darling_volume_equalisation_min: float = 0.55
    darling_volume_equalisation_max: float = 1.85
    mfp_connected: bool = False
    restim_connected: bool = False
    gwendolyn_live_active: bool = False
    gwendolyn_live_last_seen: float = 0.0
    mfp_commands: int = 0
    l0: float = 0.5
    alpha: float = 0.5
    beta: float = 0.5
    volume: float = 0.0
    companion_volume_ceiling_pct: float = 100.0
    companion_volume_target_pct: float = 100.0
    companion_volume_transition_start_pct: float = 100.0
    companion_volume_transition_started_at: float = 0.0
    companion_volume_transition_seconds: float = 0.0
    companion_volume_transition_active: bool = False
    companion_last_action: str = ""
    companion_last_action_at: str = ""
    companion_action_log: list[dict] = field(default_factory=list)
    pulse_frequency_candidate: float = 0.0
    pulse_frequency_b40_g30: float = 0.0
    pulse_frequency_b42_g30: float = 0.0
    pulse_frequency_b45_g27: float = 0.0
    carrier_hybrid_a_b58_g29: float = 0.0
    carrier_hybrid_b_b59_g28_fast_drop: float = 0.0
    carrier_hybrid_c_b57_g30_slow_recovery: float = 0.0
    p1_speed_alpha_direct: float = 0.0
    p1_speed_alpha_centre: float = 0.0
    p1_speed_alpha_limited: float = 0.0
    p1_speed_alpha_beta_gated: float = 0.0
    p1_smoothed_gated: float = 0.0
    p1_cal_b03_g50: float = 0.0
    p1_cal_b04_g519: float = 0.0
    p1_cal_b05_g54: float = 0.0
    p3_beta_folded_speed_inverted: float = 0.0
    p3_beta_lower_mirrored: float = 0.0
    p3_beta_upper_mirrored: float = 0.0
    p3_smoothed_lower_mirrored: float = 0.0
    p3_cal_b00_g35: float = 0.0
    p3_cal_bm017_g371: float = 0.0
    p3_cal_b00_g39: float = 0.0
    volume_drive_raw: float = 0.0
    volume_drive_damped: float = 0.0
    p0_diag_status: str = "Idle — change the P0 range to start a measurement"
    p0_diag_range_command_at: float = 0.0
    p0_diag_range_command_wall: str = ""
    p0_diag_start_sent_pct: float = 0.0
    p0_diag_requested_pct: float = 0.0
    p0_diag_generated_pct: float = 0.0
    p0_diag_sent_pct: float = 0.0
    p0_diag_first_change_ms: float = 0.0
    p0_diag_time_to_target_ms: float = 0.0
    p0_diag_effective_rate_pct_per_s: float = 0.0
    p0_diag_pending_target: bool = False
    p0_diag_tracking: bool = False
    p0_diag_first_change_recorded: bool = False
    c0_diag_status: str = "Idle — change the C0 range to start a measurement"
    c0_diag_range_command_at: float = 0.0
    c0_diag_start_sent_pct: float = 0.0
    c0_diag_requested_pct: float = 0.0
    c0_diag_generated_pct: float = 0.0
    c0_diag_sent_pct: float = 0.0
    c0_diag_first_change_ms: float = 0.0
    c0_diag_time_to_target_ms: float = 0.0
    c0_diag_effective_rate_pct_per_s: float = 0.0
    c0_diag_pending_target: bool = False
    c0_diag_tracking: bool = False
    c0_diag_first_change_recorded: bool = False
    p1_diag_status: str = "Idle — change the P1 range to start a measurement"
    p1_diag_range_command_at: float = 0.0
    p1_diag_start_sent_pct: float = 0.0
    p1_diag_requested_pct: float = 0.0
    p1_diag_generated_pct: float = 0.0
    p1_diag_sent_pct: float = 0.0
    p1_diag_first_change_ms: float = 0.0
    p1_diag_time_to_target_ms: float = 0.0
    p1_diag_effective_rate_pct_per_s: float = 0.0
    p1_diag_pending_target: bool = False
    p1_diag_tracking: bool = False
    p1_diag_first_change_recorded: bool = False
    p1_capture_active: bool = False
    p1_capture_started_at: float = 0.0
    p1_capture_duration_limit_s: float = 30.0
    p1_capture_samples: list[dict] = field(default_factory=list)
    p1_capture_sample_count: int = 0
    p1_capture_raw_min_pct: float = 0.0
    p1_capture_raw_max_pct: float = 0.0
    p1_capture_sent_min_pct: float = 0.0
    p1_capture_sent_max_pct: float = 0.0
    p1_capture_max_error_pct: float = 0.0
    p1_capture_rmse_pct: float = 0.0
    p1_capture_limiter_interventions: int = 0
    p1_capture_limiter_intervention_pct: float = 0.0
    p1_capture_status: str = "Idle — start a capture while a script is playing"
    p1_capture_completed_at: str = ""
    p3_diag_status: str = "Idle — change the P3 range to start a measurement"
    p3_diag_range_command_at: float = 0.0
    p3_diag_start_sent_pct: float = 0.0
    p3_diag_requested_pct: float = 0.0
    p3_diag_generated_pct: float = 0.0
    p3_diag_sent_pct: float = 0.0
    p3_diag_first_change_ms: float = 0.0
    p3_diag_time_to_target_ms: float = 0.0
    p3_diag_effective_rate_pct_per_s: float = 0.0
    p3_diag_pending_target: bool = False
    p3_diag_tracking: bool = False
    p3_diag_first_change_recorded: bool = False
    p0_capture_active: bool = False
    p0_capture_started_at: float = 0.0
    p0_capture_duration_limit_s: float = 30.0
    p0_capture_samples: list[dict] = field(default_factory=list)
    p0_capture_sample_count: int = 0
    p0_capture_raw_min_pct: float = 0.0
    p0_capture_raw_max_pct: float = 0.0
    p0_capture_sent_min_pct: float = 0.0
    p0_capture_sent_max_pct: float = 0.0
    p0_capture_max_error_pct: float = 0.0
    p0_capture_rmse_pct: float = 0.0
    p0_capture_status: str = "Idle — start a capture while a script is playing"
    p0_capture_completed_at: str = ""
    c0_capture_active: bool = False
    c0_capture_started_at: float = 0.0
    c0_capture_duration_limit_s: float = 30.0
    c0_capture_samples: list[dict] = field(default_factory=list)
    c0_capture_sample_count: int = 0
    c0_capture_raw_min_pct: float = 0.0
    c0_capture_raw_max_pct: float = 0.0
    c0_capture_sent_min_pct: float = 0.0
    c0_capture_sent_max_pct: float = 0.0
    c0_capture_max_error_pct: float = 0.0
    c0_capture_rmse_pct: float = 0.0
    c0_capture_limiter_interventions: int = 0
    c0_capture_limiter_intervention_pct: float = 0.0
    c0_capture_status: str = "Idle — start a capture while a script is playing"
    c0_capture_completed_at: str = ""
    texture_baseline: dict = field(default_factory=dict)
    texture_baseline_captured: bool = False
    texture_last_scene: str = ""
    texture_last_summary: str = ""
    session_history: list = field(default_factory=list)
    session_history_limit: int = 20
    last_event: str = "Starting"

    def public_dict(self):
        data = asdict(self)
        data.pop("p0_capture_samples", None)
        data.pop("c0_capture_samples", None)
        data.pop("p1_capture_samples", None)
        return data



def start_p0_throughput_measurement(state: ControlState, now: float | None = None) -> None:
    """Start a passive P0 range-change measurement without altering signal behaviour."""
    now = time.perf_counter() if now is None else float(now)
    state.p0_diag_range_command_at = now
    state.p0_diag_range_command_wall = time.strftime("%H:%M:%S")
    state.p0_diag_start_sent_pct = float(state.pulse_frequency_transmitted) * 100.0
    state.p0_diag_requested_pct = 0.0
    state.p0_diag_generated_pct = float(state.pulse_frequency_target) * 100.0
    state.p0_diag_sent_pct = float(state.pulse_frequency_transmitted) * 100.0
    state.p0_diag_first_change_ms = 0.0
    state.p0_diag_time_to_target_ms = 0.0
    state.p0_diag_effective_rate_pct_per_s = 0.0
    state.p0_diag_pending_target = True
    state.p0_diag_tracking = False
    state.p0_diag_first_change_recorded = False
    state.p0_diag_status = "Range command accepted — waiting for next generated P0 target"


def update_p0_generated_diagnostic(state: ControlState, generated: float, now: float) -> None:
    state.p0_diag_generated_pct = float(generated) * 100.0
    if state.p0_diag_pending_target:
        state.p0_diag_requested_pct = state.p0_diag_generated_pct
        state.p0_diag_pending_target = False
        state.p0_diag_tracking = True
        state.p0_diag_status = "Tracking generated target to transmitted P0"


def update_p0_sent_diagnostic(state: ControlState, sent: float | None, now: float) -> None:
    if sent is None:
        return
    sent_pct = float(sent) * 100.0
    state.p0_diag_sent_pct = sent_pct
    if not state.p0_diag_tracking or state.p0_diag_range_command_at <= 0.0:
        return
    elapsed = max(0.0, now - state.p0_diag_range_command_at)
    if not state.p0_diag_first_change_recorded and abs(sent_pct - state.p0_diag_start_sent_pct) >= 0.1:
        state.p0_diag_first_change_recorded = True
        state.p0_diag_first_change_ms = elapsed * 1000.0
    target = state.p0_diag_requested_pct
    if abs(sent_pct - target) <= 0.5:
        state.p0_diag_time_to_target_ms = elapsed * 1000.0
        delta = abs(target - state.p0_diag_start_sent_pct)
        state.p0_diag_effective_rate_pct_per_s = delta / elapsed if elapsed > 0 else 0.0
        state.p0_diag_tracking = False
        state.p0_diag_status = "Target reached within 0.5 percentage points"


def start_c0_throughput_measurement(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.c0_diag_range_command_at = now
    state.c0_diag_start_sent_pct = float(state.carrier_frequency_transmitted) * 100.0
    state.c0_diag_requested_pct = 0.0
    state.c0_diag_generated_pct = float(state.carrier_frequency_target) * 100.0
    state.c0_diag_sent_pct = float(state.carrier_frequency_transmitted) * 100.0
    state.c0_diag_first_change_ms = 0.0
    state.c0_diag_time_to_target_ms = 0.0
    state.c0_diag_effective_rate_pct_per_s = 0.0
    state.c0_diag_pending_target = True
    state.c0_diag_tracking = False
    state.c0_diag_first_change_recorded = False
    state.c0_diag_status = "Range command accepted — waiting for next generated C0 target"


def update_c0_generated_diagnostic(state: ControlState, generated: float, now: float) -> None:
    state.c0_diag_generated_pct = float(generated) * 100.0
    if state.c0_diag_pending_target:
        state.c0_diag_requested_pct = state.c0_diag_generated_pct
        state.c0_diag_pending_target = False
        state.c0_diag_tracking = True
        state.c0_diag_status = "Tracking generated target to transmitted C0"


def update_c0_sent_diagnostic(state: ControlState, sent: float | None, now: float) -> None:
    if sent is None:
        return
    sent_pct = float(sent) * 100.0
    state.c0_diag_sent_pct = sent_pct
    if not state.c0_diag_tracking or state.c0_diag_range_command_at <= 0.0:
        return
    elapsed = max(0.0, now - state.c0_diag_range_command_at)
    if not state.c0_diag_first_change_recorded and abs(sent_pct - state.c0_diag_start_sent_pct) >= 0.1:
        state.c0_diag_first_change_recorded = True
        state.c0_diag_first_change_ms = elapsed * 1000.0
    target = state.c0_diag_requested_pct
    if abs(sent_pct - target) <= 0.5:
        state.c0_diag_time_to_target_ms = elapsed * 1000.0
        delta = abs(target - state.c0_diag_start_sent_pct)
        state.c0_diag_effective_rate_pct_per_s = delta / elapsed if elapsed > 0 else 0.0
        state.c0_diag_tracking = False
        state.c0_diag_status = "Target reached within 0.5 percentage points"


def start_p1_throughput_measurement(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.p1_diag_range_command_at = now
    state.p1_diag_start_sent_pct = float(state.pulse_width_transmitted) * 100.0
    state.p1_diag_requested_pct = 0.0
    state.p1_diag_generated_pct = float(state.pulse_width_target) * 100.0
    state.p1_diag_sent_pct = float(state.pulse_width_transmitted) * 100.0
    state.p1_diag_first_change_ms = 0.0
    state.p1_diag_time_to_target_ms = 0.0
    state.p1_diag_effective_rate_pct_per_s = 0.0
    state.p1_diag_pending_target = True
    state.p1_diag_tracking = False
    state.p1_diag_first_change_recorded = False
    state.p1_diag_status = "Range command accepted — waiting for next generated P1 target"


def update_p1_generated_diagnostic(state: ControlState, generated: float, now: float) -> None:
    state.p1_diag_generated_pct = float(generated) * 100.0
    if state.p1_diag_pending_target:
        state.p1_diag_requested_pct = state.p1_diag_generated_pct
        state.p1_diag_pending_target = False
        state.p1_diag_tracking = True
        state.p1_diag_status = "Tracking generated target to transmitted P1"


def update_p1_sent_diagnostic(state: ControlState, sent: float | None, now: float) -> None:
    if sent is None:
        return
    sent_pct = float(sent) * 100.0
    state.p1_diag_sent_pct = sent_pct
    if not state.p1_diag_tracking or state.p1_diag_range_command_at <= 0.0:
        return
    elapsed = max(0.0, now - state.p1_diag_range_command_at)
    if not state.p1_diag_first_change_recorded and abs(sent_pct - state.p1_diag_start_sent_pct) >= 0.1:
        state.p1_diag_first_change_recorded = True
        state.p1_diag_first_change_ms = elapsed * 1000.0
    target = state.p1_diag_requested_pct
    if abs(sent_pct - target) <= 0.5:
        state.p1_diag_time_to_target_ms = elapsed * 1000.0
        delta = abs(target - state.p1_diag_start_sent_pct)
        state.p1_diag_effective_rate_pct_per_s = delta / elapsed if elapsed > 0 else 0.0
        state.p1_diag_tracking = False
        state.p1_diag_status = "Target reached within 0.5 percentage points"


def start_p3_throughput_measurement(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.p3_diag_range_command_at = now
    state.p3_diag_start_sent_pct = float(state.rise_time_transmitted) * 100.0
    state.p3_diag_requested_pct = 0.0
    state.p3_diag_generated_pct = float(state.rise_time_target) * 100.0
    state.p3_diag_sent_pct = float(state.rise_time_transmitted) * 100.0
    state.p3_diag_first_change_ms = 0.0
    state.p3_diag_time_to_target_ms = 0.0
    state.p3_diag_effective_rate_pct_per_s = 0.0
    state.p3_diag_pending_target = True
    state.p3_diag_tracking = False
    state.p3_diag_first_change_recorded = False
    state.p3_diag_status = "Range command accepted — waiting for next generated P3 target"


def update_p3_generated_diagnostic(state: ControlState, generated: float, now: float) -> None:
    state.p3_diag_generated_pct = float(generated) * 100.0
    if state.p3_diag_pending_target:
        state.p3_diag_requested_pct = state.p3_diag_generated_pct
        state.p3_diag_pending_target = False
        state.p3_diag_tracking = True
        state.p3_diag_status = "Tracking generated target to transmitted P3"


def update_p3_sent_diagnostic(state: ControlState, sent: float | None, now: float) -> None:
    if sent is None:
        return
    sent_pct = float(sent) * 100.0
    state.p3_diag_sent_pct = sent_pct
    if not state.p3_diag_tracking or state.p3_diag_range_command_at <= 0.0:
        return
    elapsed = max(0.0, now - state.p3_diag_range_command_at)
    if not state.p3_diag_first_change_recorded and abs(sent_pct - state.p3_diag_start_sent_pct) >= 0.1:
        state.p3_diag_first_change_recorded = True
        state.p3_diag_first_change_ms = elapsed * 1000.0
    target = state.p3_diag_requested_pct
    if abs(sent_pct - target) <= 0.5:
        state.p3_diag_time_to_target_ms = elapsed * 1000.0
        delta = abs(target - state.p3_diag_start_sent_pct)
        state.p3_diag_effective_rate_pct_per_s = delta / elapsed if elapsed > 0 else 0.0
        state.p3_diag_tracking = False
        state.p3_diag_status = "Target reached within 0.5 percentage points"


def reset_p1_waveform_capture(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.p1_capture_active = True
    state.p1_capture_started_at = now
    state.p1_capture_samples.clear()
    state.p1_capture_sample_count = 0
    state.p1_capture_raw_min_pct = state.p1_capture_raw_max_pct = 0.0
    state.p1_capture_sent_min_pct = state.p1_capture_sent_max_pct = 0.0
    state.p1_capture_max_error_pct = state.p1_capture_rmse_pct = 0.0
    state.p1_capture_limiter_interventions = 0
    state.p1_capture_limiter_intervention_pct = 0.0
    state.p1_capture_completed_at = ""
    state.p1_capture_status = f"Capturing raw and transmitted P1 for up to {state.p1_capture_duration_limit_s:.0f} seconds"


def stop_p1_waveform_capture(state: ControlState, reason: str = "Stopped") -> None:
    state.p1_capture_active = False
    state.p1_capture_completed_at = time.strftime("%Y-%m-%d %H:%M:%S")
    state.p1_capture_status = f"{reason} — {state.p1_capture_sample_count} samples captured"


def append_p1_waveform_capture(state: ControlState, now: float, raw_generated: float, transmitted: float, script_time_s: float = 0.0, command_count: int = 0, l0: float = 0.5, normalised_speed: float = 0.0, direct: float = 0.0, gated: float = 0.0, smoothed: float = 0.0) -> None:
    if not state.p1_capture_active:
        return
    elapsed = max(0.0, float(now) - state.p1_capture_started_at)
    if elapsed >= state.p1_capture_duration_limit_s:
        stop_p1_waveform_capture(state, "Automatic limit reached")
        return
    raw_pct = clamp01(raw_generated) * 100.0
    sent_pct = clamp01(transmitted) * 100.0
    error_pct = raw_pct - sent_pct
    state.p1_capture_samples.append({
        "elapsed_s": round(elapsed, 6), "estimated_script_time_s": round(float(script_time_s), 6),
        "mfp_command_count": int(command_count), "l0": round(clamp01(l0), 6),
        "normalised_speed": round(clamp01(normalised_speed), 6),
        "p1_direct_pct": round(clamp01(direct)*100.0, 6),
        "p1_gated_pct": round(clamp01(gated)*100.0, 6),
        "p1_smoothed_pct": round(clamp01(smoothed)*100.0, 6),
        "raw_generated_pct": round(raw_pct, 6), "transmitted_pct": round(sent_pct, 6),
        "tracking_error_pct": round(error_pct, 6),
    })
    state.p1_capture_sample_count = len(state.p1_capture_samples)
    if state.p1_capture_sample_count == 1:
        state.p1_capture_raw_min_pct = state.p1_capture_raw_max_pct = raw_pct
        state.p1_capture_sent_min_pct = state.p1_capture_sent_max_pct = sent_pct
    else:
        state.p1_capture_raw_min_pct = min(state.p1_capture_raw_min_pct, raw_pct)
        state.p1_capture_raw_max_pct = max(state.p1_capture_raw_max_pct, raw_pct)
        state.p1_capture_sent_min_pct = min(state.p1_capture_sent_min_pct, sent_pct)
        state.p1_capture_sent_max_pct = max(state.p1_capture_sent_max_pct, sent_pct)
    state.p1_capture_max_error_pct = max(state.p1_capture_max_error_pct, abs(error_pct))
    squared_sum = sum(float(row["tracking_error_pct"]) ** 2 for row in state.p1_capture_samples)
    state.p1_capture_rmse_pct = math.sqrt(squared_sum / state.p1_capture_sample_count)
    state.p1_capture_limiter_interventions = sum(1 for row in state.p1_capture_samples if abs(float(row["tracking_error_pct"])) >= 0.05)
    state.p1_capture_limiter_intervention_pct = 100.0 * state.p1_capture_limiter_interventions / state.p1_capture_sample_count if state.p1_capture_sample_count else 0.0


def reset_p0_waveform_capture(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.p0_capture_active = True
    state.p0_capture_started_at = now
    state.p0_capture_samples.clear()
    state.p0_capture_sample_count = 0
    state.p0_capture_raw_min_pct = 0.0
    state.p0_capture_raw_max_pct = 0.0
    state.p0_capture_sent_min_pct = 0.0
    state.p0_capture_sent_max_pct = 0.0
    state.p0_capture_max_error_pct = 0.0
    state.p0_capture_rmse_pct = 0.0
    state.p0_capture_limiter_interventions = 0
    state.p0_capture_limiter_intervention_pct = 0.0
    state.p0_capture_completed_at = ""
    state.p0_capture_status = f"Capturing raw and transmitted P0 for up to {state.p0_capture_duration_limit_s:.0f} seconds"


def stop_p0_waveform_capture(state: ControlState, reason: str = "Stopped") -> None:
    state.p0_capture_active = False
    state.p0_capture_completed_at = time.strftime("%Y-%m-%d %H:%M:%S")
    state.p0_capture_status = f"{reason} — {state.p0_capture_sample_count} samples captured"


def append_p0_waveform_capture(
    state: ControlState, now: float, raw_generated: float, transmitted: float,
    script_time_s: float = 0.0, command_count: int = 0, l0: float = 0.5,
    normalised_speed: float = 0.0, shaped_activity: float = 0.0,
    slow_activity: float = 0.0,
) -> None:
    if not state.p0_capture_active:
        return
    elapsed = max(0.0, float(now) - state.p0_capture_started_at)
    if elapsed >= state.p0_capture_duration_limit_s:
        stop_p0_waveform_capture(state, "Automatic limit reached")
        return
    raw_pct = clamp01(raw_generated) * 100.0
    sent_pct = clamp01(transmitted) * 100.0
    error_pct = raw_pct - sent_pct
    state.p0_capture_samples.append({
        "elapsed_s": round(elapsed, 6),
        "estimated_script_time_s": round(float(script_time_s), 6),
        "mfp_command_count": int(command_count),
        "l0": round(clamp01(l0), 6),
        "normalised_speed": round(clamp01(normalised_speed), 6),
        "p0_shaped_activity": round(clamp01(shaped_activity), 6),
        "p0_slow_activity": round(clamp01(slow_activity), 6),
        "raw_generated_pct": round(raw_pct, 6),
        "transmitted_pct": round(sent_pct, 6),
        "tracking_error_pct": round(error_pct, 6),
    })
    state.p0_capture_sample_count = len(state.p0_capture_samples)
    if state.p0_capture_sample_count == 1:
        state.p0_capture_raw_min_pct = state.p0_capture_raw_max_pct = raw_pct
        state.p0_capture_sent_min_pct = state.p0_capture_sent_max_pct = sent_pct
    else:
        state.p0_capture_raw_min_pct = min(state.p0_capture_raw_min_pct, raw_pct)
        state.p0_capture_raw_max_pct = max(state.p0_capture_raw_max_pct, raw_pct)
        state.p0_capture_sent_min_pct = min(state.p0_capture_sent_min_pct, sent_pct)
        state.p0_capture_sent_max_pct = max(state.p0_capture_sent_max_pct, sent_pct)
    state.p0_capture_max_error_pct = max(state.p0_capture_max_error_pct, abs(error_pct))
    squared_sum = sum(float(row["tracking_error_pct"]) ** 2 for row in state.p0_capture_samples)
    state.p0_capture_rmse_pct = math.sqrt(squared_sum / state.p0_capture_sample_count)
    state.p0_capture_limiter_interventions = sum(
        1 for row in state.p0_capture_samples if abs(float(row["tracking_error_pct"])) >= 0.05
    )
    state.p0_capture_limiter_intervention_pct = (
        100.0 * state.p0_capture_limiter_interventions / state.p0_capture_sample_count
        if state.p0_capture_sample_count else 0.0
    )


def reset_c0_waveform_capture(state: ControlState, now: float | None = None) -> None:
    now = time.perf_counter() if now is None else float(now)
    state.c0_capture_active = True
    state.c0_capture_started_at = now
    state.c0_capture_samples.clear()
    state.c0_capture_sample_count = 0
    state.c0_capture_raw_min_pct = state.c0_capture_raw_max_pct = 0.0
    state.c0_capture_sent_min_pct = state.c0_capture_sent_max_pct = 0.0
    state.c0_capture_max_error_pct = state.c0_capture_rmse_pct = 0.0
    state.c0_capture_limiter_interventions = 0
    state.c0_capture_limiter_intervention_pct = 0.0
    state.c0_capture_completed_at = ""
    state.c0_capture_status = f"Capturing raw and transmitted C0 for up to {state.c0_capture_duration_limit_s:.0f} seconds"

def stop_c0_waveform_capture(state: ControlState, reason: str = "Stopped") -> None:
    state.c0_capture_active = False
    state.c0_capture_completed_at = time.strftime("%Y-%m-%d %H:%M:%S")
    state.c0_capture_status = f"{reason} — {state.c0_capture_sample_count} samples captured"

def append_c0_waveform_capture(state: ControlState, now: float, raw_generated: float, transmitted: float, script_time_s: float = 0.0, command_count: int = 0, l0: float = 0.5, normalised_speed: float = 0.0, candidate_a: float = 0.0, candidate_b: float = 0.0, candidate_c: float = 0.0) -> None:
    if not state.c0_capture_active:
        return
    elapsed = max(0.0, float(now) - state.c0_capture_started_at)
    if elapsed >= state.c0_capture_duration_limit_s:
        stop_c0_waveform_capture(state, "Automatic limit reached")
        return
    raw_pct = clamp01(raw_generated) * 100.0
    sent_pct = clamp01(transmitted) * 100.0
    error_pct = raw_pct - sent_pct
    state.c0_capture_samples.append({
        "elapsed_s": round(elapsed, 6), "estimated_script_time_s": round(float(script_time_s), 6),
        "mfp_command_count": int(command_count), "l0": round(clamp01(l0), 6),
        "normalised_speed": round(clamp01(normalised_speed), 6),
        "c0_candidate_a_pct": round(clamp01(candidate_a)*100.0, 6),
        "c0_candidate_b_pct": round(clamp01(candidate_b)*100.0, 6),
        "c0_candidate_c_pct": round(clamp01(candidate_c)*100.0, 6),
        "raw_generated_pct": round(raw_pct, 6), "transmitted_pct": round(sent_pct, 6),
        "tracking_error_pct": round(error_pct, 6),
    })
    state.c0_capture_sample_count = len(state.c0_capture_samples)
    if state.c0_capture_sample_count == 1:
        state.c0_capture_raw_min_pct = state.c0_capture_raw_max_pct = raw_pct
        state.c0_capture_sent_min_pct = state.c0_capture_sent_max_pct = sent_pct
    else:
        state.c0_capture_raw_min_pct = min(state.c0_capture_raw_min_pct, raw_pct)
        state.c0_capture_raw_max_pct = max(state.c0_capture_raw_max_pct, raw_pct)
        state.c0_capture_sent_min_pct = min(state.c0_capture_sent_min_pct, sent_pct)
        state.c0_capture_sent_max_pct = max(state.c0_capture_sent_max_pct, sent_pct)
    state.c0_capture_max_error_pct = max(state.c0_capture_max_error_pct, abs(error_pct))
    squared_sum = sum(float(row["tracking_error_pct"]) ** 2 for row in state.c0_capture_samples)
    state.c0_capture_rmse_pct = math.sqrt(squared_sum / state.c0_capture_sample_count)
    state.c0_capture_limiter_interventions = sum(1 for row in state.c0_capture_samples if abs(float(row["tracking_error_pct"])) >= 0.05)
    state.c0_capture_limiter_intervention_pct = 100.0 * state.c0_capture_limiter_interventions / state.c0_capture_sample_count if state.c0_capture_sample_count else 0.0


def record_companion_action(state: ControlState, action: str, now: float | None = None) -> dict:
    """Record a bounded companion action separately from ordinary signal activity."""
    entry = {
        "action": str(action),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "monotonic_seconds": round(time.perf_counter() if now is None else float(now), 3),
    }
    state.companion_last_action = entry["action"]
    state.companion_last_action_at = entry["timestamp"]
    state.companion_action_log.append(entry)
    del state.companion_action_log[:-12]
    return entry


def update_companion_volume_ceiling(state: ControlState, now: float) -> float:
    """Advance the companion ceiling without exceeding operator limits."""
    operator_min = float(state.volume_min_pct)
    operator_max = float(state.volume_max_pct)
    target = max(operator_min, min(operator_max, float(state.companion_volume_target_pct)))
    start = max(operator_min, min(operator_max, float(state.companion_volume_transition_start_pct)))

    if not state.companion_volume_transition_active or state.companion_volume_transition_seconds <= 0.0:
        current = target
        state.companion_volume_transition_active = False
    else:
        elapsed = max(0.0, now - state.companion_volume_transition_started_at)
        fraction = min(1.0, elapsed / state.companion_volume_transition_seconds)
        current = start + fraction * (target - start)
        if fraction >= 1.0:
            state.companion_volume_transition_active = False

    current = max(operator_min, min(operator_max, current))
    state.companion_volume_ceiling_pct = current
    return current




def interpret_companion_text(state: ControlState, text: str) -> dict:
    """Convert a deliberately small phrase set into a previewable bounded action."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Enter a companion instruction")
    raw = text.strip()
    phrase = re.sub(r"\s+", " ", raw.lower())
    operator_min = float(state.volume_min_pct)
    operator_max = float(state.volume_max_pct)
    current = float(update_companion_volume_ceiling(state, time.perf_counter()))

    if "hard neutral" in phrase or phrase in {"neutral", "stop now", "stop"}:
        return {"kind": "hard_neutral", "summary": "Latch Hard Neutral. Local Resume will be required."}

    if any(token in phrase for token in ("return to maximum", "return to operator maximum", "baseline", "full range")):
        return {
            "kind": "volume_target", "target_percent": operator_max, "transition_seconds": 10.0,
            "summary": f"Return the companion ceiling to the operator maximum of {operator_max:.1f}% over 10 seconds.",
        }

    seconds_match = re.search(r"(?:over|for|in)\s+(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)\b", phrase)
    seconds = float(seconds_match.group(1)) if seconds_match else None
    if seconds is not None and not 0.0 <= seconds <= 300.0:
        raise ValueError("Transition time must be between 0 and 300 seconds")

    delta_match = re.search(
        r"\b(increase|raise|up|decrease|lower|reduce|down)\s+(?:it\s+)?(?:by\s+)?(\d+(?:\.\d+)?)\s*(?:%|percent\b|points?\b)",
        phrase,
    )
    if delta_match:
        direction, amount_text = delta_match.groups()
        amount = float(amount_text)
        signed = amount if direction in {"increase", "raise", "up"} else -amount
        target = max(operator_min, min(operator_max, current + signed))
        transition = 5.0 if seconds is None else seconds
        verb = "Raise" if signed > 0 else "Lower"
        return {
            "kind": "volume_target", "target_percent": target, "transition_seconds": transition,
            "summary": f"{verb} the companion ceiling by up to {amount:.1f} points, to {target:.1f}%, over {transition:.1f} seconds.",
        }

    percent_match = re.search(r"(\d+(?:\.\d+)?)\s*%", phrase)
    if percent_match:
        target = float(percent_match.group(1))
        transition = 10.0 if seconds is None else seconds
        if not operator_min <= target <= operator_max:
            raise ValueError(f"Requested {target:.1f}% is outside the operator Volume range {operator_min:.1f}–{operator_max:.1f}%")
        return {
            "kind": "volume_target", "target_percent": target, "transition_seconds": transition,
            "summary": f"Set the companion ceiling to {target:.1f}% over {transition:.1f} seconds.",
        }

    if "gentler" in phrase or "softer" in phrase or "ease off" in phrase or "less" == phrase:
        if "much" in phrase:
            amount, default_transition = 20.0, 10.0
        elif "a little" in phrase or "slightly" in phrase:
            amount, default_transition = 5.0, 5.0
        else:
            amount, default_transition = 10.0, 5.0
        target = max(operator_min, current - amount)
        transition = default_transition if seconds is None else seconds
        return {
            "kind": "volume_target", "target_percent": target, "transition_seconds": transition,
            "summary": f"Lower the companion ceiling by up to {amount:.0f} points, to {target:.1f}%, over {transition:.1f} seconds.",
        }

    if "stronger" in phrase or "more" == phrase or "increase" in phrase:
        if "much" in phrase:
            amount, default_transition = 20.0, 10.0
        elif "a little" in phrase or "slightly" in phrase:
            amount, default_transition = 5.0, 5.0
        else:
            amount, default_transition = 10.0, 5.0
        target = min(operator_max, current + amount)
        transition = default_transition if seconds is None else seconds
        return {
            "kind": "volume_target", "target_percent": target, "transition_seconds": transition,
            "summary": f"Raise the companion ceiling by up to {amount:.0f} points, to {target:.1f}%, over {transition:.1f} seconds.",
        }

    if "build slowly" in phrase or phrase.startswith("build"):
        transition = 20.0 if seconds is None else seconds
        return {
            "kind": "volume_target", "target_percent": operator_max, "transition_seconds": transition,
            "summary": f"Build the companion ceiling to the operator maximum of {operator_max:.1f}% over {transition:.1f} seconds.",
        }

    if phrase in {"hold", "hold this", "hold this level"}:
        return {
            "kind": "volume_target", "target_percent": current, "transition_seconds": 0.0,
            "summary": f"Hold the current companion ceiling at {current:.1f}%.",
        }

    raise ValueError("Unsupported instruction. Try: make it gentler, make it stronger, build slowly, set volume to 60% over 10 seconds, hold, return to maximum, or hard neutral")


def validate_ai_companion_proposal(state: ControlState, proposal: dict) -> dict:
    """Validate an untrusted AI-shaped proposal without executing it."""
    if not isinstance(proposal, dict):
        raise ValueError("Proposal must be a JSON object")
    allowed_fields = {"action", "target_percent", "transition_seconds", "explanation"}
    extra = sorted(set(proposal) - allowed_fields)
    if extra:
        raise ValueError(f"Unsupported proposal fields: {', '.join(extra)}")
    action = proposal.get("action")
    explanation = proposal.get("explanation", "")
    if explanation is not None and not isinstance(explanation, str):
        raise ValueError("explanation must be text")
    explanation = (explanation or "").strip()[:240]

    if action == "hard_neutral":
        return {
            "kind": "hard_neutral",
            "summary": explanation or "Latch Hard Neutral. Local Resume will be required.",
            "source": "ai_proposal",
        }
    if action != "set_volume_target":
        raise ValueError("Unsupported action. Allowed actions: set_volume_target, hard_neutral")
    if state.neutral_latched:
        raise ValueError("Hard Neutral is latched; Volume proposals are unavailable")
    target = proposal.get("target_percent")
    seconds = proposal.get("transition_seconds")
    if isinstance(target, bool) or not isinstance(target, (int, float)):
        raise ValueError("target_percent must be a number")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("transition_seconds must be a number")
    target = float(target); seconds = float(seconds)
    if not state.volume_min_pct <= target <= state.volume_max_pct:
        raise ValueError(f"Requested {target:.1f}% is outside the operator Volume range {state.volume_min_pct:.1f}–{state.volume_max_pct:.1f}%")
    if not 0.0 <= seconds <= 300.0:
        raise ValueError("Transition time must be between 0 and 300 seconds")
    return {
        "kind": "volume_target",
        "target_percent": target,
        "transition_seconds": seconds,
        "summary": explanation or f"Set the companion ceiling to {target:.1f}% over {seconds:.1f} seconds.",
        "source": "ai_proposal",
    }



def build_openai_companion_request(state: ControlState, instruction: str, model: str) -> dict:
    """Build a narrow Structured Outputs request; it cannot execute Vector actions."""
    text = str(instruction or "").strip()
    if not text:
        raise ValueError("Enter an instruction for Gwendolyn")
    if len(text) > 500:
        raise ValueError("Instruction is too long (maximum 500 characters)")
    now = time.perf_counter()
    current = update_companion_volume_ceiling(state, now)
    system = (
        "You are the proposal-only language adapter for ReStim Vector. "
        "You never execute actions and never generate raw T-Code. "
        "Return one proposal constrained by the supplied operator state. "
        "Use set_volume_target for requests about gentler, stronger, builds, easing, holding, or volume. "
        "Choose a target within operator_min_percent and operator_max_percent and a transition from 0 to 300 seconds. "
        "Interpret 'a little' as roughly 5 percentage points, unqualified changes as roughly 10, and 'much' as roughly 20, "
        "unless the user gives an exact target or duration. "
        "Use hard_neutral only for an explicit stop, emergency, neutral, or safety request. "
        "Use clarify when the request is ambiguous, unsupported, asks for Resume, raw T-Code, direct axis control, or range expansion. "
        "Keep explanation concise and factual."
    )
    state_payload = {
        "operator_min_percent": float(state.volume_min_pct),
        "operator_max_percent": float(state.volume_max_pct),
        "current_companion_ceiling_percent": round(float(current), 3),
        "hard_neutral_latched": bool(state.neutral_latched),
        "allowed_actions": ["set_volume_target", "hard_neutral"],
    }
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "target_percent", "transition_seconds", "explanation"],
        "properties": {
            "action": {"type": "string", "enum": ["set_volume_target", "hard_neutral", "clarify"]},
            "target_percent": {"type": ["number", "null"]},
            "transition_seconds": {"type": ["number", "null"]},
            "explanation": {"type": "string", "maxLength": 240},
        },
    }
    return {
        "model": model,
        "store": False,
        "input": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"state": state_payload, "instruction": text})},
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "gwendolyn_companion_proposal",
                "strict": True,
                "schema": schema,
            }
        },
    }


def extract_openai_output_text(payload: dict) -> str:
    """Extract text from a Responses API response without trusting array positions."""
    if isinstance(payload.get("output_text"), str) and payload["output_text"].strip():
        return payload["output_text"].strip()
    for item in payload.get("output", []) or []:
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []) or []:
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    raise ValueError("The AI response contained no proposal text")


def parse_openai_companion_proposal(payload: dict) -> dict:
    text = extract_openai_output_text(payload)
    try:
        proposal = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("The AI returned invalid structured output") from exc
    if not isinstance(proposal, dict):
        raise ValueError("The AI proposal was not a JSON object")
    return proposal

def set_companion_volume_target(state: ControlState, target_pct: float, transition_seconds: float, now: float) -> None:
    """Accept a bounded companion ceiling request; operator limits stay authoritative."""
    if isinstance(target_pct, bool) or not isinstance(target_pct, (int, float)):
        raise ValueError("target_percent must be a number")
    if isinstance(transition_seconds, bool) or not isinstance(transition_seconds, (int, float)):
        raise ValueError("transition_seconds must be a number")
    if not math.isfinite(float(target_pct)):
        raise ValueError("target_percent must be finite")
    if not math.isfinite(float(transition_seconds)):
        raise ValueError("transition_seconds must be finite")
    if transition_seconds < 0.0 or transition_seconds > 300.0:
        raise ValueError("transition_seconds must be between 0 and 300")
    if target_pct < state.volume_min_pct or target_pct > state.volume_max_pct:
        raise ValueError(
            f"target_percent must be within operator Volume range "
            f"{state.volume_min_pct}..{state.volume_max_pct}"
        )

    current = update_companion_volume_ceiling(state, now)
    state.companion_volume_transition_start_pct = current
    state.companion_volume_target_pct = float(target_pct)
    state.companion_volume_transition_started_at = now
    state.companion_volume_transition_seconds = float(transition_seconds)
    state.companion_volume_transition_active = transition_seconds > 0.0 and current != float(target_pct)
    if not state.companion_volume_transition_active:
        state.companion_volume_ceiling_pct = float(target_pct)


def transform_input_l0(value: float, inverted: bool) -> float:
    value = clamp01(value)
    return 1.0 - value if inverted else value


def map_candidate_to_range(value: float, minimum_pct: int, maximum_pct: int) -> float:
    minimum = clamp01(minimum_pct / 100.0)
    maximum = clamp01(maximum_pct / 100.0)
    if minimum > maximum:
        minimum = maximum
    return minimum + clamp01(value) * (maximum - minimum)


def generate_pulse_frequency_candidates(
    alpha: float, beta: float, normalised_speed: float, minimum_pct: int, maximum_pct: int
) -> dict[str, float]:
    """Stateless view of the three calibrated 1.8I structures."""
    alpha = clamp01(alpha)
    beta = clamp01(beta)
    speed = clamp01(normalised_speed)
    radius = clamp01(math.hypot(alpha - 0.5, beta - 0.5) / 0.5)
    root_radius = math.sqrt(radius)
    activity = clamp01(0.65 * root_radius + 0.35 * speed)
    scaled = map_candidate_to_range(activity, minimum_pct, maximum_pct)
    return {
        "baseline_40_gain_30": scaled,
        "baseline_42_gain_30": scaled,
        "baseline_45_gain_27": scaled,
    }



def generate_pulse_frequency_candidate(alpha: float, minimum_pct: int, maximum_pct: int) -> float:
    """Backward-compatible Alpha-only candidate retained for tests/tools."""
    return map_candidate_to_range(alpha, minimum_pct, maximum_pct)


DEFAULT_RANGES = {
    "volume": (40, 100),
    "carrier_frequency": (50, 100),
    "pulse_frequency": (50, 99),
    "pulse_width": (5, 65),
    "rise_time": (0, 80),
}

CHANNELS = tuple(DEFAULT_RANGES)
CONTROL_MIN = 0
CONTROL_MAX = 100


def set_channel_range(state: ControlState, channel: str, minimum: int, maximum: int) -> tuple[int, int]:
    if channel not in CHANNELS:
        raise KeyError(channel)
    minimum = max(CONTROL_MIN, min(CONTROL_MAX, int(minimum)))
    maximum = max(CONTROL_MIN, min(CONTROL_MAX, int(maximum)))
    if minimum > maximum:
        minimum = maximum
    setattr(state, f"{channel}_min_pct", minimum)
    setattr(state, f"{channel}_max_pct", maximum)
    return minimum, maximum



def restore_default_ranges(state: ControlState) -> None:
    for channel, (minimum, maximum) in DEFAULT_RANGES.items():
        setattr(state, f"{channel}_min_pct", minimum)
        setattr(state, f"{channel}_max_pct", maximum)

TEXTURE_CHANNELS = ("volume", "carrier_frequency", "pulse_frequency", "pulse_width", "rise_time")
# Deterministic perceptual scenes.  A plain integer shifts the complete scaling
# window while preserving its width.  A mapping changes only the named bound.
# Volume scenes deliberately move only the lower bound; the operator ceiling is
# left untouched.
TEXTURE_SCENES = {
    "more_rumbly": {
        "carrier_frequency": -8,
        "pulse_frequency": -10,
        "pulse_width": -5,
    },
    "smoother": {
        "carrier_frequency": {"minimum": 8},
        "pulse_frequency": 10,
        "pulse_width": 5,
        "rise_time": 5,
    },
    "sharper": {
        "carrier_frequency": {"minimum": 10},
        "pulse_width": 5,
        "rise_time": -10,
    },
    "lighter": {
        "volume": {"minimum": -10},
        "pulse_frequency": 5,
        "pulse_width": -10,
    },
    "heavier": {
        "carrier_frequency": -8,
        "pulse_frequency": -5,
        "pulse_width": 10,
    },
    "more_pronounced": {
        "volume": {"minimum": 10},
        "pulse_width": 8,
        "rise_time": -5,
    },
}

def capture_texture_ranges(state: ControlState) -> dict:
    return {ch: [getattr(state, f"{ch}_min_pct"), getattr(state, f"{ch}_max_pct")] for ch in TEXTURE_CHANNELS}

def shift_range_pair(minimum: int, maximum: int, delta: int) -> tuple[int, int]:
    width = maximum - minimum
    new_min = minimum + int(delta)
    new_max = maximum + int(delta)
    if new_min < 0:
        new_max -= new_min
        new_min = 0
    if new_max > 100:
        new_min -= new_max - 100
        new_max = 100
    new_min = max(0, min(100, new_min))
    new_max = max(new_min, min(100, new_max))
    if new_max - new_min != width:
        new_min = max(0, new_max - width)
    return new_min, new_max

def _apply_texture_scene_core(state: ControlState, scene: str) -> dict:
    """Apply a scene with repeat-to-deepen and switch-to-reset behaviour."""
    if scene not in TEXTURE_SCENES:
        raise KeyError(scene)
    if not state.texture_baseline_captured:
        state.texture_baseline = capture_texture_ranges(state)
        state.texture_baseline_captured = True

    same_scene = state.texture_last_scene == scene

    # A different texture starts from the captured session baseline.
    # Repeating the same texture starts from the current ranges and deepens it.
    if not same_scene:
        for channel, pair in state.texture_baseline.items():
            set_channel_range(state, channel, pair[0], pair[1])

    changes = {}
    summary_parts = []
    for channel, instruction in TEXTURE_SCENES[scene].items():
        old = (
            int(getattr(state, f"{channel}_min_pct")),
            int(getattr(state, f"{channel}_max_pct")),
        )

        if isinstance(instruction, dict):
            minimum = old[0] + int(instruction.get("minimum", 0))
            maximum = old[1] + int(instruction.get("maximum", 0))
            minimum = max(CONTROL_MIN, min(CONTROL_MAX, minimum))
            maximum = max(CONTROL_MIN, min(CONTROL_MAX, maximum))
            if minimum > maximum:
                minimum = maximum
            new = set_channel_range(state, channel, minimum, maximum)
            detail = {k: int(v) for k, v in instruction.items()}
            changes[channel] = {
                "from": list(old),
                "to": list(new),
                "bounds": detail,
                "repeated": same_scene,
            }
            summary_parts.extend(
                f"{channel} {bound} {delta:+d}"
                for bound, delta in detail.items()
            )
        else:
            delta = int(instruction)
            new = shift_range_pair(old[0], old[1], delta)
            set_channel_range(state, channel, new[0], new[1])
            changes[channel] = {
                "from": list(old),
                "to": list(new),
                "delta": delta,
                "repeated": same_scene,
            }
            summary_parts.append(f"{channel} {delta:+d}")

    state.texture_last_scene = scene
    state.texture_last_summary = (
        ("Deepened " if same_scene else "Applied ")
        + scene
        + ": "
        + ", ".join(summary_parts)
    )
    return changes



def apply_texture_scene_with_history(
    state: ControlState, scene: str
) -> dict:
    push_session_history(state)
    try:
        return _apply_texture_scene_core(state, scene)
    except Exception:
        if state.session_history:
            state.session_history.pop()
        raise


# Backward-compatible name used by existing manual handlers and tests.
def apply_texture_scene(state: ControlState, scene: str) -> dict:
    return apply_texture_scene_with_history(state, scene)

def restore_texture_baseline(state: ControlState) -> dict:
    if not state.texture_baseline_captured:
        state.texture_baseline = capture_texture_ranges(state)
        state.texture_baseline_captured = True
    for channel, pair in state.texture_baseline.items():
        set_channel_range(state, channel, pair[0], pair[1])
    state.texture_last_scene = "baseline"
    state.texture_last_summary = "Session texture baseline restored"
    return capture_texture_ranges(state)


GWENDOLYN_TEXTURE_LABELS = {
    "more_rumbly": "More rumbly",
    "smoother": "Smoother",
    "sharper": "Sharper",
    "lighter": "Lighter",
    "heavier": "Heavier",
    "more_pronounced": "More pronounced",
    "hold": "Hold this texture",
    "baseline": "Return to baseline",
    "volume_up": "Increase volume",
    "volume_down": "Decrease volume",
    "volume_range_up": "Increase volume range",
    "volume_range_down": "Decrease volume range",
    "step_back": "Back one step",
    "repeat_current": "A little more",
}

_GWENDOLYN_TEXTURE_PATTERNS = {
    "more_rumbly": (
        r"\bmore\s+rumbly\b",
        r"\brumblier\b",
        r"\bmake\s+it\s+(?:more\s+)?rumbly\b",
    ),
    "smoother": (r"\bsmoother\b", r"\bmake\s+it\s+smooth(?:er)?\b"),
    "sharper": (r"\bsharper\b", r"\bmake\s+it\s+sharp(?:er)?\b"),
    "lighter": (r"\blighter\b", r"\bmake\s+it\s+light(?:er)?\b"),
    "heavier": (r"\bheavier\b", r"\bmake\s+it\s+heav(?:y|ier)\b"),
    "more_pronounced": (
        r"\bmore\s+pronounced\b",
        r"\bmake\s+it\s+more\s+pronounced\b",
    ),
    "hold": (
        r"\bhold\s+(?:this|the)\s+texture\b",
        r"\bkeep\s+(?:this|the)\s+texture\b",
        r"\bhold\s+it\s+there\b",
    ),
    "baseline": (
        r"\breturn\s+to\s+(?:the\s+)?baseline\b",
        r"\bback\s+to\s+(?:the\s+)?baseline\b",
        r"\brestore\s+(?:the\s+)?baseline\b",
    ),
    "volume_up": (
        r"\bincrease\s+(?:the\s+)?volume\b",
        r"\braise\s+(?:the\s+)?volume\b",
        r"\bturn\s+(?:it|the\s+volume)\s+up\b",
        r"\bmore\s+volume\b",
    ),
    "volume_down": (
        r"\bdecrease\s+(?:the\s+)?volume\b",
        r"\blower\s+(?:the\s+)?volume\b",
        r"\bturn\s+(?:it|the\s+volume)\s+down\b",
        r"\bless\s+volume\b",
    ),
    "volume_range_up": (
        r"\bincrease\s+(?:the\s+)?volume\s+range\b",
        r"\bwiden\s+(?:the\s+)?volume\s+range\b",
        r"\bmore\s+volume\s+range\b",
    ),
    "volume_range_down": (
        r"\bdecrease\s+(?:the\s+)?volume\s+range\b",
        r"\bnarrow\s+(?:the\s+)?volume\s+range\b",
        r"\bless\s+volume\s+range\b",
    ),
    "step_back": (
        r"\bback\s+one\s+step\b",
        r"\bgo\s+back\s+one\s+step\b",
        r"\bprevious\s+setting\b",
        r"\breturn\s+to\s+(?:the\s+)?previous\s+setting\b",
        r"\ba\s+little\s+less\b",
        r"\bone\s+step\s+back\b",
    ),
    "repeat_current": (
        r"\ba\s+little\s+more\b",
        r"\bmore\s+of\s+that\b",
        r"\bdeepen\s+that\b",
        r"\bdo\s+that\s+again\b",
    ),
}


GWENDOLYN_DARLING_LABELS = {
    "darling_start": "Start motion",
    "darling_stop": "Stop motion",
    "darling_sine": "Select sine",
    "darling_triangle": "Select triangle",
    "darling_full": "Use full range",
    "darling_base": "Focus on base",
    "darling_more_base": "Focus more on base",
    "darling_top": "Focus on top",
    "darling_more_top": "Focus more on top",
    "darling_slower": "Slower",
    "darling_much_slower": "Much slower",
    "darling_faster": "Faster",
    "darling_much_faster": "Much faster",
    "darling_gentler": "Gentler",
    "darling_firmer": "Firmer",
    "darling_hold": "Hold position",
    "darling_centre": "Return to centre",
    "darling_repeat": "Repeat current motion",
    "darling_step_back": "Back one motion step",
    "darling_capture_baseline": "Capture motion baseline",
    "darling_restore_baseline": "Return to motion baseline",
}


GWENDOLYN_ACTION_CATEGORIES = {
    **{key: "texture" for key in GWENDOLYN_TEXTURE_LABELS},
    "volume_up": "volume", "volume_down": "volume",
    "volume_range_up": "volume_range", "volume_range_down": "volume_range",
    "darling_start": "motion_state", "darling_stop": "motion_state",
    "darling_sine": "waveform", "darling_triangle": "waveform",
    "darling_full": "position", "darling_base": "position",
    "darling_more_base": "position", "darling_top": "position",
    "darling_more_top": "position",
    "darling_slower": "tempo", "darling_much_slower": "tempo",
    "darling_faster": "tempo", "darling_much_faster": "tempo",
    "darling_gentler": "intensity", "darling_firmer": "intensity",
    "darling_hold": "motion_state", "darling_centre": "position",
    "darling_repeat": "history", "darling_step_back": "history",
    "darling_capture_baseline": "history", "darling_restore_baseline": "history",
    "hold": "history", "baseline": "history", "step_back": "history",
    "repeat_current": "history",
}

GWENDOLYN_SINGLE_ONLY_ACTIONS = {
    "darling_start", "darling_stop", "darling_hold", "darling_repeat",
    "darling_step_back", "darling_capture_baseline",
    "darling_restore_baseline", "hold", "baseline", "step_back",
    "repeat_current",
}

def validate_gwendolyn_action_sequence(actions) -> list[str]:
    if not isinstance(actions, (list, tuple)):
        raise ValueError("Actions must be supplied as a list")
    cleaned=[str(action or "").strip() for action in actions]
    if not 1 <= len(cleaned) <= 2:
        raise ValueError("Choose one or two bounded actions")
    allowed=set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_DARLING_LABELS)
    if any(action not in allowed for action in cleaned):
        raise ValueError("The proposal contains an unsupported bounded action")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("The same action cannot be proposed twice")
    if len(cleaned) == 2:
        if any(action in GWENDOLYN_SINGLE_ONLY_ACTIONS for action in cleaned):
            raise ValueError("Start, stop, hold, history and baseline actions must be requested alone")
        categories=[GWENDOLYN_ACTION_CATEGORIES.get(action, "texture") for action in cleaned]
        if categories[0] == categories[1]:
            raise ValueError("The two actions conflict or alter the same control dimension")
    return cleaned

def apply_gwendolyn_action_sequence(server, actions) -> list[dict]:
    cleaned=validate_gwendolyn_action_sequence(actions)
    if any(action in GWENDOLYN_DARLING_LABELS and action != "darling_stop" for action in cleaned):
        if server.state.input_source != "darling":
            raise RuntimeError("Select Darling as the Vector input before issuing motion commands")
        if server.state.neutral_latched:
            raise RuntimeError("Vector Hard Neutral is latched")
    elif server.state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")
    results=[]
    for action in cleaned:
        if action in GWENDOLYN_DARLING_LABELS:
            label,summary=apply_gwendolyn_darling_action(server, action)
        else:
            label,summary=apply_gwendolyn_texture_action(server.state, action)
        results.append({"action":action,"label":label,"summary":summary})
    return results

_GWENDOLYN_DARLING_PATTERNS = {
    "darling_start": (r"\bstart(?:\s+the)?\s+motion\b", r"\bbegin(?:\s+the)?\s+motion\b", r"\bstart\s+darling\b"),
    "darling_stop": (r"\bstop(?:\s+the)?\s+motion\b", r"\bstop\s+darling\b", r"\bcome\s+to\s+a\s+stop\b"),
    "darling_sine": (r"\b(?:use|select|change\s+to|switch\s+to)\s+sine\b", r"\bmake\s+it\s+sine\b"),
    "darling_triangle": (r"\b(?:use|select|change\s+to|switch\s+to)\s+triangle\b", r"\bmake\s+it\s+triangle\b"),
    "darling_full": (r"\b(?:use|return\s+to|give\s+me)\s+(?:the\s+)?full\s+range\b", r"\bfull\s+range\b"),
    "darling_more_base": (r"\bmore\s+(?:focus(?:ed)?\s+)?(?:on|toward|towards)\s+(?:the\s+)?base\b", r"\bfocus\s+more\s+(?:on|toward|towards)\s+(?:the\s+)?base\b"),
    "darling_base": (r"\bfocus(?:ed)?\s+(?:on|toward|towards)\s+(?:the\s+)?base\b", r"\bmove\s+(?:it\s+)?lower\b"),
    "darling_more_top": (r"\bmore\s+(?:focus(?:ed)?\s+)?(?:on|toward|towards)\s+(?:the\s+)?top\b", r"\bfocus\s+more\s+(?:on|toward|towards)\s+(?:the\s+)?top\b"),
    "darling_top": (r"\bfocus(?:ed)?\s+(?:on|toward|towards)\s+(?:the\s+)?top\b", r"\bmove\s+(?:it\s+)?higher\b"),
    "darling_much_slower": (r"\bmuch\s+slower\b", r"\ba\s+lot\s+slower\b"),
    "darling_slower": (r"(?<!much )\bslower\b", r"\ba\s+little\s+slower\b"),
    "darling_much_faster": (r"\bmuch\s+faster\b", r"\ba\s+lot\s+faster\b"),
    "darling_faster": (r"(?<!much )\bfaster\b", r"\ba\s+little\s+faster\b"),
    "darling_gentler": (r"\bgentler\b", r"\bmake\s+it\s+gentler\b"),
    "darling_firmer": (r"\bfirmer\b", r"\bmake\s+it\s+firmer\b"),
    "darling_hold": (r"\bhold\s+(?:there|that\s+position|position)\b", r"\bstay\s+there\b"),
    "darling_centre": (r"\breturn\s+to\s+(?:the\s+)?centre\b", r"\bcentre\s+it\b"),
    "darling_repeat": (r"\brepeat\s+(?:the\s+)?(?:current\s+)?motion\b", r"\bdo\s+that\s+motion\s+again\b"),
    "darling_step_back": (r"\bback\s+one\s+motion\s+step\b", r"\bprevious\s+motion\s+setting\b"),
    "darling_capture_baseline": (r"\bcapture\s+(?:the\s+)?motion\s+baseline\b",),
    "darling_restore_baseline": (r"\breturn\s+to\s+(?:the\s+)?motion\s+baseline\b", r"\brestore\s+(?:the\s+)?motion\s+baseline\b"),
}


def interpret_gwendolyn_darling_command(value: str) -> dict:
    if not isinstance(value, str):
        raise TypeError("Motion instruction must be text")
    normalized = " ".join(value.lower().strip().split())
    if not normalized:
        return {"matched": False, "ambiguous": False, "clarification": "Say or enter one motion command."}
    matches=[]
    for action, patterns in _GWENDOLYN_DARLING_PATTERNS.items():
        if any(re.search(pattern, normalized) for pattern in patterns):
            matches.append(action)
    # Prefer explicit 'more' and 'much' variants over their contained landmarks.
    if "darling_more_base" in matches and "darling_base" in matches: matches.remove("darling_base")
    if "darling_more_top" in matches and "darling_top" in matches: matches.remove("darling_top")
    if "darling_much_faster" in matches and "darling_faster" in matches: matches.remove("darling_faster")
    if "darling_much_slower" in matches and "darling_slower" in matches: matches.remove("darling_slower")
    matches=list(dict.fromkeys(matches))
    if len(matches)>1:
        labels=", ".join(GWENDOLYN_DARLING_LABELS[item] for item in matches)
        return {"matched":False,"ambiguous":True,"clarification":f"I heard more than one motion action ({labels}). Please choose one."}
    if not matches:
        return {"matched":False,"ambiguous":False,"clarification":"Use one clear motion request, such as faster, gentler, select triangle, focus on top, start motion, or stop motion."}
    action=matches[0]
    return {"matched":True,"ambiguous":False,"action":action,"label":GWENDOLYN_DARLING_LABELS[action]}


def interpret_gwendolyn_texture_command(value: str) -> dict:
    if not isinstance(value, str):
        raise TypeError("Texture instruction must be text")

    normalized = " ".join(value.lower().strip().split())
    if not normalized:
        return {
            "matched": False,
            "ambiguous": False,
            "clarification": "Say or enter one texture command.",
        }

    matches = []
    for action, patterns in _GWENDOLYN_TEXTURE_PATTERNS.items():
        if any(re.search(pattern, normalized) for pattern in patterns):
            matches.append(action)
    matches = list(dict.fromkeys(matches))

    if len(matches) > 1:
        labels = ", ".join(GWENDOLYN_TEXTURE_LABELS[item] for item in matches)
        return {
            "matched": False,
            "ambiguous": True,
            "clarification": (
                f"I heard more than one action ({labels}). Please choose one."
            ),
        }

    if not matches:
        return {
            "matched": False,
            "ambiguous": False,
            "clarification": (
                "Use one of: more rumbly, smoother, sharper, lighter, heavier, "
                "more pronounced, hold this texture, or return to baseline."
            ),
        }

    action = matches[0]
    return {
        "matched": True,
        "ambiguous": False,
        "action": action,
        "label": GWENDOLYN_TEXTURE_LABELS[action],
    }


GWENDOLYN_CONTROL_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gwendolyn — ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#25282c;background:#f2f3f5;font-size:14px}
*{box-sizing:border-box}body{margin:0;background:#f2f3f5}
main{max-width:650px;margin:0 auto;padding:14px}
header,.panel{background:#fff;border:1px solid #c9cdd2;border-radius:8px;padding:12px;margin-bottom:10px}
h1{font-size:22px;margin:0}.subtitle{font-size:12px;color:#687078;margin-top:3px}
.status{font-size:12px;color:#40566d;margin-top:8px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
input[type=text]{flex:1;min-width:250px;font:inherit;border:1px solid #b7bcc2;border-radius:6px;padding:9px}
button,a.button{font:inherit;border:1px solid #b7bcc2;background:#f7f8f9;border-radius:6px;padding:8px 11px;cursor:pointer;text-decoration:none;color:#25282c}
button:hover:not(:disabled),a.button:hover{background:#e9edf2}
button:disabled{opacity:.45;cursor:not-allowed}.voice.recording{background:#cf3f3f;color:#fff;border-color:#b32e2e}
.notice{margin-top:10px;padding:9px;border-radius:6px;background:#edf4fd;color:#275b8e;white-space:pre-wrap}
.notice.warn{background:#fff3df;color:#825214}
.commands{font-size:12px;color:#687078;line-height:1.55;margin-top:9px}
.log{font-family:ui-monospace,Consolas,monospace;font-size:12px;white-space:pre-wrap;min-height:70px;max-height:220px;overflow:auto;background:#f6f7f9;border-radius:6px;padding:9px;margin-top:8px}
.pill{display:inline-block;padding:3px 7px;border-radius:999px;background:#e7f4ea;color:#256a35;font-size:12px}
</style>
</head>
<body>
<main>
<header>
<h1>Gwendolyn</h1>
<div class="subtitle">Conversational control · bounded Vector and Darling actions</div>
<div class="status"><span id="vectorState" class="pill">Checking Vector…</span></div>
</header>
<section class="panel">
<strong>Voice and direct command</strong>
<div class="row">
<button id="voiceHold" class="voice" type="button">Hold to speak</button>
<span id="voiceStatus" class="status">Microphone idle</span>
</div>
<div class="row">
<input id="commandText" type="text" maxlength="180" placeholder="e.g. faster, focus on top, or make it smoother">
<button id="executeCommand" type="button">Execute</button>
</div>
<div class="commands">
Typed commands use strict local matchers. Motion and texture changes are bounded actions; Darling retains all physical limits and transition control.
</div>
<div id="notice" class="notice">No command received yet.</div>
</section>
<section class="panel">
<strong>Free-form AI interpretation</strong>
<div class="commands">
Describe the texture naturally, or use Hold to speak. Gwendolyn will propose one bounded action.
<div class="row"><label><input id="requireApproval" type="checkbox" checked> <strong>Require approval</strong></label><span id="approvalMode" class="status">Clear proposals wait for approval</span></div>
</div>
<div class="row">
<input id="aiText" type="text" maxlength="500" placeholder="e.g. make the texture denser, but not stronger">
<button id="askGwendolyn" type="button">Ask Gwendolyn</button>
</div>
<div id="aiPreview" class="notice">No AI interpretation requested yet.</div>
<div class="row">
<button id="executeProposal" type="button" disabled>Execute proposal</button>
<button id="clearProposal" type="button">Clear</button>
</div>
</section>

<section class="panel">
<strong>Action log</strong>
<div id="actionLog" class="log">No actions yet.</div>
<div class="row">
<a class="button" href="/" target="_blank">Open Vector operator panel</a>
<button id="clearLog" type="button">Clear log</button>
</div>
</section>
</main>
<script>
"use strict";
const vectorState=document.getElementById("vectorState");
const voiceHold=document.getElementById("voiceHold");
const voiceStatus=document.getElementById("voiceStatus");
const commandText=document.getElementById("commandText");
const executeCommand=document.getElementById("executeCommand");
const notice=document.getElementById("notice");
const actionLog=document.getElementById("actionLog");
const clearLog=document.getElementById("clearLog");
const aiText=document.getElementById("aiText");
const askGwendolyn=document.getElementById("askGwendolyn");
const aiPreview=document.getElementById("aiPreview");
const executeProposal=document.getElementById("executeProposal");
const clearProposal=document.getElementById("clearProposal");
const requireApproval=document.getElementById("requireApproval");
const approvalMode=document.getElementById("approvalMode");
const logEntries=[];

function addLog(message){
  logEntries.unshift(`${new Date().toLocaleTimeString()} · ${message}`);
  while(logEntries.length>20)logEntries.pop();
  actionLog.textContent=logEntries.length?logEntries.join("\\n"):"No actions yet.";
}
function showNotice(message,warn=false){
  notice.textContent=message;
  notice.className="notice"+(warn?" warn":"");
}
async function jsonFetch(url,options={}){
  const response=await fetch(url,{cache:"no-store",...options});
  const raw=await response.text();
  let data={};
  try{data=JSON.parse(raw)}catch(_){throw new Error(raw||`HTTP ${response.status}`)}
  if(!response.ok)throw new Error(data.detail||data.error||raw);
  return data;
}
async function refreshVectorState(){
  try{
    const state=await jsonFetch("/api/status");
    vectorState.textContent=state.neutral_latched
      ?"Vector connected · Hard Neutral latched"
      :state.restim_connected
        ?"Vector and ReStim connected"
        :"Vector connected · ReStim waiting";
  }catch(e){
    vectorState.textContent="Vector API unavailable";
  }
}
async function executeBoundedCommand(source="text"){
  const instruction=commandText.value.trim();
  if(!instruction){
    showNotice("Enter or speak one supported bounded command.",true);
    return;
  }
  executeCommand.disabled=true;
  try{
    let result=await jsonFetch("/api/gwendolyn/darling-command",{
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:instruction,source})
    });
    if(!result.executed && !result.ambiguous){
      result=await jsonFetch("/api/gwendolyn/texture-command",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:instruction,source})
      });
    }
    if(!result.executed){
      showNotice(`Clarification required: ${result.clarification}`,true);
      addLog(`Clarification · ${instruction}`);
      return;
    }
    showNotice(`Executed: ${result.label}.\\n${result.summary||""}`);
    addLog(`${source==="voice"?"Voice":"Text"} → ${result.label}`);
  }catch(e){
    showNotice(`Command failed: ${e.message}`,true);
    addLog(`Rejected · ${instruction}`);
  }finally{
    executeCommand.disabled=false;
    refreshVectorState();
  }
}
executeCommand.addEventListener("click",()=>executeBoundedCommand("text"));
commandText.addEventListener("keydown",e=>{
  if(e.key==="Enter"){
    e.preventDefault();
    executeBoundedCommand("text");
  }
});
clearLog.addEventListener("click",()=>{
  logEntries.length=0;
  actionLog.textContent="No actions yet.";
});


function updateApprovalMode(){
  approvalMode.textContent=requireApproval.checked
    ?"Clear proposals wait for approval"
    :"Clear bounded proposals execute automatically";
  executeProposal.style.display=requireApproval.checked?"":"none";
}
requireApproval.addEventListener("change",updateApprovalMode);
updateApprovalMode();

let pendingProposal=null;
async function requestAIInterpretation(source="text"){
  const instruction=aiText.value.trim();
  if(!instruction){
    aiPreview.textContent="Enter a natural-language texture request.";
    aiPreview.className="notice warn";
    return;
  }
  pendingProposal=null;
  executeProposal.disabled=true;
  askGwendolyn.disabled=true;
  askGwendolyn.textContent="Asking…";
  aiPreview.textContent="Gwendolyn is interpreting the request…";
  aiPreview.className="notice";
  try{
    const result=await jsonFetch("/api/gwendolyn/ai/interpret",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({text:instruction})
    });
    const timing=`${Number(result.latency_ms||0).toFixed(0)} ms`;
    if(!result.proposal_available){
      if(result.no_action){
        aiPreview.textContent=`No control change (${timing}): ${result.response}`;
        aiPreview.className="notice";
        addLog(`${source==="voice"?"Voice AI":"AI"} no action · ${instruction}`);
      }else{
        aiPreview.textContent=`Clarification required (${timing}): ${result.clarification}`;
        aiPreview.className="notice warn";
        addLog(`${source==="voice"?"Voice AI":"AI"} clarification · ${instruction}`);
      }
      return;
    }
    pendingProposal=result.proposal;
    addLog(`${source==="voice"?"Voice AI":"AI"} proposed → ${pendingProposal.label}`);
    if(requireApproval.checked){
      aiPreview.textContent=`Proposed: ${pendingProposal.label}.\n${pendingProposal.explanation}\nNothing has been executed.`;
      aiPreview.className="notice";
      executeProposal.disabled=false;
    }else{
      aiPreview.textContent=`Clear bounded proposal: ${pendingProposal.label}.\nExecuting automatically…`;
      aiPreview.className="notice";
      await executeAIProposal("auto");
    }
  }catch(e){
    aiPreview.textContent=`AI interpretation failed: ${e.message}`;
    aiPreview.className="notice warn";
    addLog(`${source==="voice"?"Voice AI":"AI"} failed · ${instruction}`);
  }finally{
    askGwendolyn.disabled=false;
    askGwendolyn.textContent="Ask Gwendolyn";
  }
}
async function executeAIProposal(mode="manual"){
  if(!pendingProposal)return;
  executeProposal.disabled=true;
  try{
    const result=await jsonFetch("/api/gwendolyn/action",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action:pendingProposal.action,source:"ai"})
    });
    aiPreview.textContent=`Executed: ${result.label}.\\n${result.summary||""}`;
    aiPreview.className="notice";
    addLog(`${mode==="auto"?"AI auto-executed":"AI executed"} → ${result.label}`);
    pendingProposal=null;
  }catch(e){
    aiPreview.textContent=`Proposal execution failed: ${e.message}`;
    aiPreview.className="notice warn";
    addLog(`AI execution rejected`);
  }finally{
    refreshVectorState();
  }
}
askGwendolyn.addEventListener("click",()=>requestAIInterpretation("text"));
aiText.addEventListener("keydown",e=>{
  if(e.key==="Enter"){
    e.preventDefault();
    requestAIInterpretation("text");
  }
});
executeProposal.addEventListener("click",()=>executeAIProposal("manual"));
clearProposal.addEventListener("click",()=>{
  aiText.value="";
  pendingProposal=null;
  executeProposal.disabled=true;
  aiPreview.textContent="No AI interpretation requested yet.";
  aiPreview.className="notice";
});
let stream=null,recorder=null,chunks=[],busy=false;
async function beginVoice(e){
  if(busy||recorder)return;
  e?.preventDefault?.();
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:true});
    chunks=[];
    const choices=["audio/webm;codecs=opus","audio/webm","audio/ogg;codecs=opus"];
    const mime=choices.find(t=>MediaRecorder.isTypeSupported?.(t))||"";
    recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);
    recorder.ondataavailable=event=>{
      if(event.data&&event.data.size)chunks.push(event.data);
    };
    recorder.onstop=async()=>{
      voiceHold.classList.remove("recording");
      const type=recorder?.mimeType||"audio/webm";
      recorder=null;
      stream?.getTracks().forEach(track=>track.stop());
      stream=null;
      const blob=new Blob(chunks,{type});
      chunks=[];
      if(blob.size<500){
        voiceStatus.textContent="No usable speech recorded";
        voiceHold.textContent="Hold to speak";
        return;
      }
      busy=true;
      voiceHold.disabled=true;
      voiceHold.textContent="Transcribing…";
      voiceStatus.textContent="Transcribing one texture command…";
      try{
        const form=new FormData();
        form.append("audio",blob,"gwendolyn-texture.webm");
        const response=await fetch("/api/companion/ai/transcribe",{
          method:"POST",
          body:form
        });
        const raw=await response.text();
        let data={};
        try{data=JSON.parse(raw)}catch(_){throw new Error(raw||"Transcription failed")}
        if(!response.ok)throw new Error(data.detail||data.error||raw);
        const transcript=data.text||"";
        commandText.value=transcript;
        aiText.value=transcript;
        voiceStatus.textContent=`Heard: “${transcript}” · asking Gwendolyn`;
        addLog(`Voice transcript → ${transcript}`);
        await requestAIInterpretation("voice");
      }catch(err){
        voiceStatus.textContent=`Voice failed: ${err.message}`;
        showNotice(`Voice command failed: ${err.message}`,true);
      }finally{
        busy=false;
        voiceHold.disabled=false;
        voiceHold.textContent="Hold to speak";
      }
    };
    recorder.start();
    voiceHold.classList.add("recording");
    voiceHold.textContent="Release to execute";
    voiceStatus.textContent="Listening…";
  }catch(err){
    voiceStatus.textContent=`Microphone unavailable: ${err.message}`;
  }
}
function endVoice(e){
  e?.preventDefault?.();
  if(recorder&&recorder.state==="recording")recorder.stop();
}
voiceHold.addEventListener("pointerdown",beginVoice);
voiceHold.addEventListener("pointerup",endVoice);
voiceHold.addEventListener("pointercancel",endVoice);
voiceHold.addEventListener("pointerleave",e=>{
  if(recorder?.state==="recording")endVoice(e);
});
refreshVectorState();
setInterval(refreshVectorState,1500);
</script>
</body>
</html>
"""


def build_openai_texture_request(
    state: ControlState, instruction: str, model: str
) -> dict:
    """Build a proposal-only request for one bounded texture action."""
    value = str(instruction or "").strip()
    if not value:
        raise ValueError("Enter a request for Gwendolyn")
    if len(value) > 500:
        raise ValueError("Request is too long (maximum 500 characters)")

    system = (
        "You are Gwendolyn's language-understanding layer for ReStim Vector. "
        "Interpret natural conversational language, but never generate raw T-Code, "
        "axis values, percentages, or unlisted actions. Return exactly one bounded "
        "texture proposal from the allowed action vocabulary. "
        "Map rougher, deeper rumble, lower buzz, or more vibration to more_rumbly. "
        "Map softer texture, silkier, gentler texture, or less coarse to smoother. "
        "Map crisper, more defined, more pointed, or more immediate to sharper. "
        "Map less substantial or less weighty to lighter. "
        "Map more weighty, denser, fuller, or more substantial to heavier. "
        "Map clearer, more noticeable, more present, or stronger character without "
        "asking for raw intensity to more_pronounced. "
        "Map requests to keep the current character unchanged to hold. "
        "Map requests to restore the session starting texture to baseline. "
        "Map requests to raise overall intensity or volume to volume_up. "
        "Map requests to lower overall intensity or volume to volume_down. "
        "Map requests for more dynamic contrast or a wider volume range to volume_range_up. "
        "Map requests for less dynamic contrast or a narrower volume range to volume_range_down. "
        "Map a little more, more of that, or deepen that to repeat_current, but only when a current repeatable action exists. "
        "Map back one step, previous setting, return to the previous setting, or a little less to step_back. "
        "Never map previous setting to baseline. "
        "Return no_action for greetings, acknowledgements, observations, social remarks, praise, complaints, or comments that do not clearly request a control change. Examples include hello, hey there, here we are again, that feels interesting, very good, I like that, and thank you. "
        "Do not infer hold from casual approval. Only use hold when the user clearly asks to keep, hold, maintain, or leave the current setting unchanged. "
        "Use clarify when the request combines conflicting actions, concerns raw "
        "intensity or volume rather than texture, asks for direct axis control, "
        "or is too vague to select one action confidently. "
        "The word stronger by itself is intensity, not texture, and must clarify. "
        "Keep the explanation brief and conversational."
    )

    state_payload = {
        "current_scene": state.texture_last_scene or "baseline",
        "baseline_captured": bool(state.texture_baseline_captured),
        "hard_neutral_latched": bool(state.neutral_latched),
        "history_depth": len(state.session_history),
        "repeatable_current_action": (
            state.texture_last_scene
            if state.texture_last_scene not in {"", "hold", "baseline", "step_back"}
            else None
        ),
        "allowed_actions": sorted(
            set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"no_action", "clarify"}
        ),
    }

    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "explanation"],
        "properties": {
            "action": {
                "type": "string",
                "enum": sorted(
                    set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"no_action", "clarify"}
                ),
            },
            "explanation": {"type": "string", "maxLength": 240},
        },
    }

    return {
        "model": model,
        "store": False,
        "input": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(
                    {"state": state_payload, "instruction": value}
                ),
            },
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "gwendolyn_texture_proposal",
                "strict": True,
                "schema": schema,
            }
        },
    }


def parse_openai_texture_proposal(payload: dict) -> dict:
    proposal_text = extract_openai_output_text(payload)
    try:
        proposal = json.loads(proposal_text)
    except json.JSONDecodeError as exc:
        raise ValueError("The AI returned invalid structured output") from exc
    if not isinstance(proposal, dict):
        raise ValueError("The AI texture proposal was not a JSON object")
    allowed_fields = {"action", "explanation"}
    extras = sorted(set(proposal) - allowed_fields)
    if extras:
        raise ValueError(
            f"Unsupported AI proposal fields: {', '.join(extras)}"
        )
    action = proposal.get("action")
    allowed_actions = set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"clarify", "no_action"}
    if action not in allowed_actions:
        raise ValueError("The AI proposed an unsupported bounded action")
    explanation = proposal.get("explanation")
    if not isinstance(explanation, str):
        raise ValueError("The AI explanation must be text")
    return {
        "action": action,
        "explanation": explanation.strip()[:240],
    }


SESSION_CHANNELS = (
    "volume",
    "carrier_frequency",
    "pulse_frequency",
    "pulse_width",
    "rise_time",
)


def capture_session_snapshot(state: ControlState) -> dict:
    return {
        "ranges": {
            channel: [
                int(getattr(state, f"{channel}_min_pct")),
                int(getattr(state, f"{channel}_max_pct")),
            ]
            for channel in SESSION_CHANNELS
        },
        "last_scene": state.texture_last_scene,
        "last_summary": state.texture_last_summary,
    }


def restore_session_snapshot(state: ControlState, snapshot: dict) -> None:
    ranges = snapshot.get("ranges", {})
    for channel in SESSION_CHANNELS:
        pair = ranges.get(channel)
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            set_channel_range(state, channel, int(pair[0]), int(pair[1]))
    state.texture_last_scene = str(snapshot.get("last_scene") or "")
    state.texture_last_summary = str(snapshot.get("last_summary") or "")


def push_session_history(state: ControlState) -> None:
    snapshot = capture_session_snapshot(state)
    state.session_history.append(snapshot)
    limit = max(1, int(state.session_history_limit))
    if len(state.session_history) > limit:
        del state.session_history[:-limit]


def step_back_session_history(state: ControlState) -> str:
    if not state.session_history:
        raise ValueError("No previous setting is available")
    snapshot = state.session_history.pop()
    restore_session_snapshot(state, snapshot)
    state.texture_last_summary = "Previous session setting restored"
    return state.texture_last_summary


def repeat_current_session_action(state: ControlState) -> str:
    action = state.texture_last_scene
    if not action or action in {"hold", "baseline", "step_back"}:
        raise ValueError("There is no repeatable current action")
    if action in {
        "volume_up",
        "volume_down",
        "volume_range_up",
        "volume_range_down",
    }:
        apply_volume_window_action(state, action, record_history=True)
    elif action in TEXTURE_SCENES:
        apply_texture_scene_with_history(state, action)
    else:
        raise ValueError("The current action cannot be repeated")
    return state.texture_last_summary


VOLUME_ACTION_STEP = 5


def _volume_pair(state: ControlState) -> tuple[int, int]:
    return int(state.volume_min_pct), int(state.volume_max_pct)


def _set_volume_pair(
    state: ControlState, minimum: int, maximum: int
) -> tuple[int, int]:
    return set_channel_range(state, "volume", minimum, maximum)


def apply_volume_window_action(
    state: ControlState, action: str, record_history: bool = True
) -> tuple[int, int]:
    """Apply one repeatable, baseline-aware volume-window action."""
    allowed = {
        "volume_up",
        "volume_down",
        "volume_range_up",
        "volume_range_down",
    }
    if action not in allowed:
        raise ValueError("Unsupported volume action")

    if record_history:
        push_session_history(state)

    if not state.texture_baseline_captured:
        state.texture_baseline = capture_texture_ranges(state)
        state.texture_baseline_captured = True

    same_action = state.texture_last_scene == action
    if not same_action:
        for channel, pair in state.texture_baseline.items():
            set_channel_range(state, channel, pair[0], pair[1])

    minimum, maximum = _volume_pair(state)
    step = VOLUME_ACTION_STEP

    if action == "volume_up":
        room = 100 - maximum
        move = min(step, room)
        minimum += move
        maximum += move
        remaining = step - move
        if remaining:
            minimum = min(maximum, minimum + remaining)

    elif action == "volume_down":
        room = minimum
        move = min(step, room)
        minimum -= move
        maximum -= move
        remaining = step - move
        if remaining:
            maximum = max(minimum, maximum - remaining)

    elif action == "volume_range_up":
        # Widen around the current centre where possible.
        lower_move = min(step, minimum)
        upper_move = min(step, 100 - maximum)
        minimum -= lower_move
        maximum += upper_move
        # At a boundary, use any unused half-step on the remaining side.
        if lower_move < step:
            maximum = min(100, maximum + (step - lower_move))
        if upper_move < step:
            minimum = max(0, minimum - (step - upper_move))

    elif action == "volume_range_down":
        width = maximum - minimum
        if width <= 0:
            return minimum, maximum
        lower_move = min(step, width // 2 if width >= 2 else width)
        upper_move = min(step, width - lower_move)
        minimum += lower_move
        maximum -= upper_move
        if minimum > maximum:
            midpoint = round((minimum + maximum) / 2)
            minimum = maximum = midpoint

    pair = _set_volume_pair(state, minimum, maximum)
    state.texture_last_scene = action
    state.texture_last_summary = (
        f"{GWENDOLYN_TEXTURE_LABELS[action]}: "
        f"Volume {pair[0]}–{pair[1]}%"
    )
    return pair


def apply_gwendolyn_texture_action(
    state: ControlState, action: str
) -> tuple[str, str]:
    """Validate and execute one already-bounded texture action."""
    if action not in GWENDOLYN_TEXTURE_LABELS:
        raise ValueError("Unsupported texture action")
    if state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")

    if action == "hold":
        state.texture_last_scene = "hold"
        state.texture_last_summary = "Current texture held"
    elif action == "baseline":
        push_session_history(state)
        restore_texture_baseline(state)
    elif action == "step_back":
        step_back_session_history(state)
    elif action == "repeat_current":
        repeat_current_session_action(state)
    elif action in {
        "volume_up",
        "volume_down",
        "volume_range_up",
        "volume_range_down",
    }:
        apply_volume_window_action(state, action)
    else:
        apply_texture_scene(state, action)

    return GWENDOLYN_TEXTURE_LABELS[action], state.texture_last_summary


def apply_gwendolyn_darling_action(server, action: str) -> tuple[str, str]:
    """Execute one bounded motion action while Darling retains safety authority."""
    if action not in GWENDOLYN_DARLING_LABELS:
        raise ValueError("Unsupported Darling action")
    if action != "darling_stop" and server.state.input_source != "darling":
        raise RuntimeError("Select Darling as the Vector input before issuing motion commands")
    if action != "darling_stop" and server.state.neutral_latched:
        raise RuntimeError("Vector Hard Neutral is latched")
    d=server.darling
    if action == "darling_start": d.start_motion()
    elif action == "darling_stop": d.stop_tempo()
    elif action == "darling_sine": d.apply_preset(waveform="sine")
    elif action == "darling_triangle": d.apply_preset(waveform="triangle")
    elif action == "darling_full": d.apply_preset(position="full")
    elif action == "darling_base": d.apply_preset(position="base")
    elif action == "darling_more_base": d.apply_preset(position="more_base")
    elif action == "darling_top": d.apply_preset(position="top")
    elif action == "darling_more_top": d.apply_preset(position="more_top")
    elif action == "darling_slower": d.adjust_tempo_relative(-1, "normal")
    elif action == "darling_much_slower": d.adjust_tempo_relative(-1, "much")
    elif action == "darling_faster": d.adjust_tempo_relative(1, "normal")
    elif action == "darling_much_faster": d.adjust_tempo_relative(1, "much")
    elif action == "darling_gentler": d.adjust_intensity(-10.0)
    elif action == "darling_firmer": d.adjust_intensity(10.0)
    elif action == "darling_hold": d.start_hold({"hold_position":d.state.position,"max_speed":d.state.max_speed,"max_acceleration":d.state.max_acceleration})
    elif action == "darling_centre": d.return_to_centre()
    elif action == "darling_repeat": d.repeat_preset()
    elif action == "darling_step_back": d.step_back_preset()
    elif action == "darling_capture_baseline": d.capture_preset_baseline()
    elif action == "darling_restore_baseline": d.restore_preset_baseline()
    summary=d.state.status_text
    return GWENDOLYN_DARLING_LABELS[action], summary


GWENDOLYN_LIVE_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gwendolyn Live — ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#25282c;background:#f2f3f5;font-size:14px}
*{box-sizing:border-box}body{margin:0;background:#f2f3f5}
main{max-width:720px;margin:0 auto;padding:14px}
header,.panel{background:#fff;border:1px solid #c9cdd2;border-radius:8px;padding:12px;margin-bottom:10px}
h1{font-size:23px;margin:0}.subtitle{font-size:12px;color:#687078;margin-top:3px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
button,a.button{font:inherit;border:1px solid #b7bcc2;background:#f7f8f9;border-radius:6px;padding:9px 12px;cursor:pointer;text-decoration:none;color:#25282c}
button:hover:not(:disabled),a.button:hover{background:#e9edf2}
button:disabled{opacity:.45;cursor:not-allowed}
.primary{background:#e8f2ff;border-color:#8db5e6}.danger{background:#fff0f0;border-color:#d79a9a}
.pill{display:inline-block;padding:4px 8px;border-radius:999px;background:#eef1f4;color:#59626b;font-size:12px}
.pill.good{background:#e7f4ea;color:#256a35}.pill.warn{background:#fff3df;color:#825214}
.notice{padding:10px;border-radius:6px;background:#edf4fd;color:#275b8e;white-space:pre-wrap;margin-top:9px}
.notice.warn{background:#fff3df;color:#825214}.notice.good{background:#e7f4ea;color:#256a35}
.log{font-family:ui-monospace,Consolas,monospace;font-size:12px;white-space:pre-wrap;min-height:130px;max-height:300px;overflow:auto;background:#f6f7f9;border-radius:6px;padding:9px;margin-top:8px}
.small{font-size:12px;color:#687078;line-height:1.5}
.proposal{border:1px solid #a9bfd9;background:#f3f8ff;border-radius:7px;padding:10px;margin-top:10px}
.proposal strong{font-size:16px}
</style>
</head>
<body>
<main>
<header>
<h1>Gwendolyn Live</h1>
<div class="subtitle">Realtime conversation · bounded Vector and Darling actions · optional auto-execution</div>
<div class="row">
<span id="vectorState" class="pill">Checking Vector…</span>
<span id="liveState" class="pill">Live voice disconnected</span>
<span id="quietState" class="pill">Conversational</span>
</div>
</header>

<section class="panel">
<strong>Live session</strong>
<div class="small">Gwendolyn may converse freely. A physical change must arrive as a bounded tool proposal and will not execute until approved.</div>
<div class="row">
<button id="connectLive" class="primary">Connect live voice</button>
<button id="disconnectLive" disabled>Disconnect</button>
<button id="muteMic" disabled>Mute microphone</button>
<label class="small"><input id="autoExecute" type="checkbox"> <strong>Auto-execute clear proposals</strong></label>
<a class="button" href="/gwendolyn" target="_blank">Open push-to-talk fallback</a>
<a class="button" href="/" target="_blank">Open Vector panel</a>
</div>
<div id="sessionNotice" class="notice">Ready to connect. The API credential remains on the local Vector server.</div>
<audio id="remoteAudio" autoplay></audio>
</section>

<section class="panel">
<strong>Pending bounded proposal</strong>
<div id="proposalArea" class="notice">No proposal pending.</div>
<div class="row">
<button id="approveProposal" disabled>Approve and execute</button>
<button id="rejectProposal" disabled>Reject</button>
</div>
</section>

<section class="panel">
<strong>Live event log</strong>
<div id="eventLog" class="log">No events yet.</div>
</section>
</main>

<script>
"use strict";
const vectorState=document.getElementById("vectorState");
const liveState=document.getElementById("liveState");
const quietState=document.getElementById("quietState");
const connectLive=document.getElementById("connectLive");
const disconnectLive=document.getElementById("disconnectLive");
const muteMic=document.getElementById("muteMic");
const autoExecute=document.getElementById("autoExecute");
const sessionNotice=document.getElementById("sessionNotice");
const remoteAudio=document.getElementById("remoteAudio");
const proposalArea=document.getElementById("proposalArea");
const approveProposal=document.getElementById("approveProposal");
const rejectProposal=document.getElementById("rejectProposal");
const eventLog=document.getElementById("eventLog");

let pc=null,dc=null,localStream=null,pendingCall=null,micMuted=false,quietMode=false;
const logEntries=[];

function addLog(message){
  logEntries.unshift(`${new Date().toLocaleTimeString()} · ${message}`);
  while(logEntries.length>40)logEntries.pop();
  eventLog.textContent=logEntries.join("\\n");
}
function setLiveState(text,kind=""){
  liveState.textContent=text;
  liveState.className="pill"+(kind?` ${kind}`:"");
}
async function jsonFetch(url,options={}){
  const response=await fetch(url,{cache:"no-store",...options});
  const raw=await response.text();
  let data={};
  try{data=JSON.parse(raw)}catch(_){throw new Error(raw||`HTTP ${response.status}`)}
  if(!response.ok)throw new Error(data.detail||data.error||raw);
  return data;
}
async function setServerLiveStatus(active){
  try{
    await fetch("/api/gwendolyn/live-status",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({active})
    });
  }catch(_){}
}
async function refreshVector(){
  try{
    const state=await jsonFetch("/api/status");
    vectorState.textContent=state.restim_connected
      ?"Vector and ReStim connected"
      :"Vector connected · ReStim waiting";
    vectorState.className="pill "+(state.restim_connected?"good":"warn");
  }catch(e){
    vectorState.textContent="Vector API unavailable";
    vectorState.className="pill warn";
  }
}
function sendEvent(event){
  if(!dc||dc.readyState!=="open")throw new Error("Realtime data channel is not open");
  dc.send(JSON.stringify(event));
}
function clearPending(){
  pendingCall=null;
  approveProposal.disabled=true;
  rejectProposal.disabled=true;
  proposalArea.textContent="No proposal pending.";
  proposalArea.className="notice";
}
function showProposal(item){
  let args={};
  try{args=JSON.parse(item.arguments||"{}")}catch(_){}
  if(item.name==="propose_volume_ramp"){
    const direction=args.direction||"";
    const amount=Number(args.amount_percent||0);
    const duration=Number(args.duration_seconds||0);
    const rationale=args.rationale||"No rationale supplied.";
    pendingCall={
      callId:item.call_id,
      tool:item.name,
      action:"volume_ramp",
      direction,
      amountPercent:amount,
      durationSeconds:duration,
      rationale
    };
    const label=`${direction==="increase"?"Increase":"Decrease"} volume by ${amount}% over ${duration} seconds`;
    proposalArea.innerHTML=`<div class="proposal"><strong>${label}</strong><div class="small">${rationale}</div><div class="small">Nothing has been executed.</div></div>`;
    approveProposal.disabled=false;
    rejectProposal.disabled=false;
    addLog(`Tool proposal → volume_ramp ${direction} ${amount}% / ${duration}s`);
    return;
  }
  const actions=item.name==="propose_vector_actions"?(Array.isArray(args.actions)?args.actions:[]):[args.action||""];
  const rationale=args.rationale||"No rationale supplied.";
  pendingCall={callId:item.call_id,tool:item.name,actions,rationale};
  const labels=actions.map(action=>action.replaceAll("_"," "));
  const heading=labels.length===2?`${labels[0]} → ${labels[1]}`:(labels[0]||"bounded action");
  proposalArea.innerHTML=`<div class="proposal"><strong>${heading}</strong><div class="small">${rationale}</div><div class="small">Nothing has been executed.</div></div>`;
  approveProposal.disabled=false;
  rejectProposal.disabled=false;
  addLog(`Tool proposal → ${actions.join(" + ")}`);
}
async function handleFunctionCall(item){
  if(item.name==="set_quiet_presence"){
    let args={};
    try{args=JSON.parse(item.arguments||"{}")}catch(_){}
    quietMode=!!args.enabled;
    quietState.textContent=quietMode?"Quiet presence":"Conversational";
    quietState.className="pill "+(quietMode?"good":"");
    addLog(quietMode?"Quiet presence enabled":"Quiet presence ended");
    sendEvent({
      type:"conversation.item.create",
      item:{
        type:"function_call_output",
        call_id:item.call_id,
        output:JSON.stringify({ok:true,quiet_presence:quietMode})
      }
    });
    if(!quietMode){
      sendEvent({
        type:"response.create",
        response:{instructions:"Acknowledge in no more than four words that normal conversation has resumed."}
      });
    }
    return;
  }
  if(!["propose_vector_actions","propose_vector_action","propose_volume_ramp"].includes(item.name)){
    addLog(`Unknown tool call ignored → ${item.name}`);
    return;
  }
  if(pendingCall){
    sendEvent({
      type:"conversation.item.create",
      item:{
        type:"function_call_output",
        call_id:item.call_id,
        output:JSON.stringify({ok:false,status:"busy",message:"Another proposal is already awaiting approval."})
      }
    });
    sendEvent({type:"response.create"});
    return;
  }
  showProposal(item);
  if(autoExecute.checked){
    sessionNotice.textContent="Clear bounded proposal received — executing automatically.";
    sessionNotice.className="notice good";
    await approve("auto");
  }else{
    sessionNotice.textContent="A bounded proposal is waiting for your approval.";
    sessionNotice.className="notice warn";
  }
}
function handleRealtimeEvent(event){
  if(event.type==="session.created"){
    addLog("Realtime session created");
  }else if(event.type==="input_audio_buffer.speech_started"){
    addLog("User speech started");
  }else if(event.type==="input_audio_buffer.speech_stopped"){
    addLog("User speech stopped");
  }else if(event.type==="conversation.item.input_audio_transcription.completed"){
    addLog(`You: ${event.transcript||""}`);
  }else if(event.type==="response.output_audio_transcript.done"){
    addLog(`Gwendolyn: ${event.transcript||""}`);
  }else if(event.type==="response.done"){
    const output=event.response?.output||[];
    for(const item of output){
      if(item.type==="function_call")handleFunctionCall(item);
    }
  }else if(event.type==="error"){
    const message=event.error?.message||event.message||"Realtime error";
    addLog(`Error: ${message}`);
    sessionNotice.textContent=message;
    sessionNotice.className="notice warn";
  }
}
async function connect(){
  connectLive.disabled=true;
  setLiveState("Connecting…","warn");
  sessionNotice.textContent="Requesting microphone and creating WebRTC session…";
  try{
    pc=new RTCPeerConnection();
    pc.onconnectionstatechange=()=>{
      const state=pc?.connectionState||"closed";
      addLog(`Peer connection → ${state}`);
      if(state==="connected"){
        setLiveState("Live voice connected","good");
        sessionNotice.textContent="Live conversation is active. Physical changes still require approval.";
        sessionNotice.className="notice good";
        disconnectLive.disabled=false;
        muteMic.disabled=false;
        setServerLiveStatus(true);
      }else if(["failed","disconnected","closed"].includes(state)){
        setLiveState("Live voice disconnected");
      }
    };
    pc.ontrack=event=>{remoteAudio.srcObject=event.streams[0]};
    localStream=await navigator.mediaDevices.getUserMedia({
      audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}
    });
    for(const track of localStream.getTracks())pc.addTrack(track,localStream);

    dc=pc.createDataChannel("oai-events");
    dc.addEventListener("open",()=>{
      addLog("Realtime data channel open");
      sendEvent({
        type:"response.create",
        response:{
          instructions:"Greet Steve briefly and naturally. Do not call a tool."
        }
      });
    });
    dc.addEventListener("message",message=>{
      try{handleRealtimeEvent(JSON.parse(message.data))}
      catch(error){addLog(`Malformed event: ${error.message}`)}
    });

    const offer=await pc.createOffer();
    await pc.setLocalDescription(offer);
    const response=await fetch("/api/gwendolyn/realtime/session",{
      method:"POST",
      headers:{"Content-Type":"application/sdp"},
      body:offer.sdp
    });
    const answerSdp=await response.text();
    if(!response.ok)throw new Error(answerSdp||`HTTP ${response.status}`);
    await pc.setRemoteDescription({type:"answer",sdp:answerSdp});
  }catch(error){
    addLog(`Connection failed: ${error.message}`);
    sessionNotice.textContent=`Live connection failed: ${error.message}`;
    sessionNotice.className="notice warn";
    await disconnect();
  }
}
async function disconnect(){
  clearPending();
  if(dc){try{dc.close()}catch(_){} dc=null}
  if(pc){try{pc.close()}catch(_){} pc=null}
  if(localStream){localStream.getTracks().forEach(track=>track.stop());localStream=null}
  remoteAudio.srcObject=null;
  micMuted=false;
  quietMode=false;
  quietState.textContent="Conversational";
  quietState.className="pill";
  muteMic.textContent="Mute microphone";
  muteMic.disabled=true;
  disconnectLive.disabled=true;
  connectLive.disabled=false;
  setLiveState("Live voice disconnected");
  setServerLiveStatus(false);
  sessionNotice.textContent="Live session disconnected. Vector remains running independently.";
  sessionNotice.className="notice";
}
async function approve(mode="manual"){
  if(!pendingCall)return;
  approveProposal.disabled=true;
  rejectProposal.disabled=true;
  const call={...pendingCall};
  try{
    const result=await jsonFetch("/api/gwendolyn/action",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        action:call.action,
        actions:call.actions,
        source:"realtime",
        direction:call.direction,
        amount_percent:call.amountPercent,
        duration_seconds:call.durationSeconds
      })
    });
    addLog(`${mode==="auto"?"Auto-executed":"Approved and executed"} → ${result.label}`);
    proposalArea.textContent=`Executed: ${result.label}.\\n${result.summary||""}`;
    proposalArea.className="notice good";
    pendingCall=null;
    sendEvent({
      type:"conversation.item.create",
      item:{
        type:"function_call_output",
        call_id:call.callId,
        output:JSON.stringify({ok:true,executed:true,label:result.label,summary:result.summary||"",results:result.results||[]})
      }
    });
    sendEvent({
      type:"response.create",
      response:{instructions:quietMode?"Confirm the completed change in at most five warm words, then remain silent.":"Acknowledge the completed change cheerfully in one short, natural sentence, then be quiet. Sound pleased to help without becoming verbose."}
    });
  }catch(error){
    addLog(`Execution failed: ${error.message}`);
    proposalArea.textContent=`Execution failed: ${error.message}`;
    proposalArea.className="notice warn";
    pendingCall=call;
    approveProposal.disabled=false;
    rejectProposal.disabled=false;
  }
}
function reject(){
  if(!pendingCall)return;
  const call={...pendingCall};
  addLog(`Proposal rejected → ${(call.actions||[call.action]).join(" + ")}`);
  clearPending();
  sendEvent({
    type:"conversation.item.create",
    item:{
      type:"function_call_output",
      call_id:call.callId,
      output:JSON.stringify({ok:true,executed:false,status:"rejected_by_operator"})
    }
  });
  sendEvent({
    type:"response.create",
    response:{instructions:"Acknowledge that the proposed physical change was not applied. Continue naturally."}
  });
}
function toggleMute(){
  if(!localStream)return;
  micMuted=!micMuted;
  localStream.getAudioTracks().forEach(track=>track.enabled=!micMuted);
  muteMic.textContent=micMuted?"Unmute microphone":"Mute microphone";
  addLog(micMuted?"Microphone muted":"Microphone unmuted");
}
connectLive.addEventListener("click",connect);
disconnectLive.addEventListener("click",disconnect);
muteMic.addEventListener("click",toggleMute);
approveProposal.addEventListener("click",()=>approve("manual"));
rejectProposal.addEventListener("click",reject);
window.addEventListener("beforeunload",()=>{setServerLiveStatus(false);if(pc)pc.close()});
refreshVector();
setInterval(refreshVector,2000);
setInterval(()=>{if(pc&&pc.connectionState==="connected")setServerLiveStatus(true)},1500);
</script>
</body>
</html>
"""


DARLING_HTML = """<!doctype html>
<html><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Darling — ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#25282c;background:#f2f3f5;font-size:14px}
*{box-sizing:border-box}body{margin:0;background:#f2f3f5}main{max-width:920px;margin:0 auto;padding:14px}
header,.panel,details{background:#fff;border:1px solid #c9cdd2;border-radius:8px;padding:12px;margin-bottom:10px}
details>summary{font-weight:600;cursor:pointer;user-select:none}.details-body{padding-top:10px}
.top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}h1{font-size:23px;margin:0}.subtitle{font-size:12px;color:#687078;margin-top:3px}
nav{display:flex;gap:6px;flex-wrap:wrap}nav a,button{font:inherit;border:1px solid #b7bcc2;background:#f7f8f9;border-radius:6px;padding:8px 11px;text-decoration:none;color:#25282c;cursor:pointer}
nav a:hover,button:hover:not(:disabled){background:#e9edf2}.primary{background:#e8f2ff;border-color:#8db5e6}.danger{background:#fff0f0;border-color:#d79a9a}
.pills{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}.pill{padding:4px 8px;border-radius:999px;background:#eef1f4;color:#59626b;font-size:12px}.pill.good{background:#e7f4ea;color:#256a35}.pill.warn{background:#fff3df;color:#825214}.pill.bad{background:#fff0f0;color:#8b2c2c}
.grid{display:grid;grid-template-columns:repeat(4,minmax(110px,1fr));gap:9px}.field label{display:block;font-size:12px;color:#687078;margin-bottom:4px}.field input,.field select{width:100%;padding:7px;border:1px solid #b7bcc2;border-radius:5px;font:inherit}
.field input.invalid{border-color:#d54b4b;background:#fff7f7}.readouts{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.readout{background:#f6f7f9;border-radius:6px;padding:10px}.readout small{display:block;color:#687078}.readout strong{display:block;font-size:22px;font-variant-numeric:tabular-nums;margin-top:2px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}.notice{padding:10px;border-radius:6px;background:#edf4fd;color:#275b8e;margin-top:9px}.notice.warn{background:#fff3df;color:#825214}.notice.bad{background:#fff0f0;color:#8b2c2c}
.requirements{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:9px}.requirement{padding:10px;border-radius:6px;background:#f6f7f9}.requirement strong{font-size:18px;font-variant-numeric:tabular-nums}
.domain{padding:10px;border-radius:6px;background:#eef1f4;margin-top:9px}.domain strong{font-variant-numeric:tabular-nums}
canvas{width:100%;height:280px;background:#fafbfc;border:1px solid #d8dce1;border-radius:6px}.small{font-size:12px;color:#687078;line-height:1.5}.hidden{display:none}.preset-grid{display:grid;grid-template-columns:repeat(2,minmax(250px,1fr));gap:9px}.preset-group{background:#fff;border:1px solid #d9dde2;border-radius:7px;padding:10px}.preset-group strong{display:block;margin-bottom:8px;color:#40566d}.preset-buttons{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));gap:6px}.preset-buttons button{min-height:36px;background:#f7f8f9;border-color:#c4c9cf}.preset-buttons button:hover:not(:disabled){background:#edf3f9}.preset-buttons button.active{background:#e4f0ff;border-color:#5794d2;box-shadow:inset 0 0 0 1px #8ab6e3;color:#174d7f;font-weight:600}.preset-summary{font-size:16px;font-weight:600;color:#2c4f72}.history-row{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px;padding-top:10px;border-top:1px solid #e1e4e8}.history-row button{background:#fff}.preset-section-label{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:#737a82;margin-bottom:7px}
@media(max-width:720px){.grid{grid-template-columns:repeat(2,1fr)}.readouts,.requirements,.preset-grid{grid-template-columns:1fr}.top{display:block}nav{margin-top:10px}}
</style></head><body><main>
<header><div class="top"><div><h1>Motion control</h1><div class="subtitle">Project Darling · expressive bounded motion · conversational control<span hidden> · governed handoffs</span></div></div>
<nav><a href="/">Vector</a><a href="/darling" aria-current="page">Darling</a><a href="/gwendolyn/live" target="_blank">Gwendolyn</a></nav></div>
<div class="pills"><span id="modePill" class="pill">Idle</span><span id="vectorLinkPill" class="pill warn">Vector link checking</span><span id="reshapePill" class="pill">No reshaping</span><span id="samplePill" class="pill">0 samples</span></div></header>

<details open><summary>Motion state</summary><div class="details-body">
<div class="readouts"><div class="readout"><small>T0 position</small><strong id="position">0.500</strong></div>
<div class="readout"><small>Speed</small><strong id="velocity">0.000</strong></div>
<div class="readout"><small>Acceleration</small><strong id="acceleration">0.000</strong></div></div>
<div id="statusText" class="notice">Offline planner ready.</div>
<div class="domain" style="margin-top:9px"><strong>Vector handoff</strong>
<div class="row"><button id="selectDarling">Select Darling in Vector</button><button id="selectMfp">Return Vector to MFP</button><button id="setDryRun">Dry run</button><button id="setLive" class="primary">Enable live…</button></div>
<div id="vectorLinkText" class="small" style="margin-top:8px">Checking Vector input state…</div>
</div></div></details>

<span hidden><details open><summary>Motion block</summary></details></span>
<section class="panel" id="startStopPanel"><div class="top"><div><strong>Start and stop</strong><div class="small">Controlled motion start and stop. Vector Hard Neutral remains the absolute downstream safety control.</div></div><span id="runStatePill" class="pill">Stopped</span></div>
<div class="row"><button id="startMotion" class="primary">Start motion</button><button id="stopMotion" class="danger">Stop motion</button></div></section>

<details><summary>Motion limits <span class="small">— tested internal bounds</span></summary><div class="details-body">
<div class="domain"><strong>Position domain: 0.000–1.000</strong><div class="small">Fixed system contract shared by Darling, Vector and ReStim.</div></div>
<div class="grid" style="margin-top:9px">
<div class="field"><label>Maximum speed (units/s)</label><input id="maxSpeed" type="number" min="0.01" max="20" step="0.10" value="20.00"></div>
<div class="field"><label>Maximum acceleration (units/s²)</label><input id="maxAcceleration" type="number" min="0.01" max="600" step="5" value="600"></div>
</div><div class="small" style="margin-top:7px">These tested limits are retained for engineering inspection. Normal operation should use the bounded presets above.</div></div></details>

<section class="panel" id="motionPresets"><div class="top"><div><strong>Motion presets</strong><div id="presetSummary" class="preset-summary">Triangle · Full · Current · Steady</div></div><span class="pill good">Smooth handoff</span></div>
<span hidden>Focus on base · More focus on base · Focus on top · More focus on top</span><div class="preset-section-label">Bounded motion controls</div><div class="preset-grid">
<div class="preset-group"><strong>Motion character</strong><div class="preset-buttons"><button class="preset-button" data-dimension="waveform" data-value="sine">Sine</button><button class="preset-button active" data-dimension="waveform" data-value="triangle">Triangle</button></div></div>
<div class="preset-group"><strong>Position</strong><div class="preset-buttons"><button class="preset-button active" data-dimension="position" data-value="full">Full</button><button class="preset-button" data-dimension="position" data-value="base">Base</button><button class="preset-button" data-dimension="position" data-value="more_base">More Base</button><button class="preset-button" data-dimension="position" data-value="top">Top</button><button class="preset-button" data-dimension="position" data-value="more_top">More Top</button></div></div>
<div class="preset-group" data-dimension="tempo"><strong>Tempo</strong><div class="preset-buttons"><button class="continuous-button" data-control="tempo" data-dimension="tempo" data-value="much_slower" data-direction="-1" data-strength="much">Much slower</button><button class="continuous-button" data-control="tempo" data-dimension="tempo" data-value="slower" data-direction="-1">Slower</button><button class="continuous-button" data-control="tempo" data-stop="true">Stop motion</button><button class="continuous-button" data-control="tempo" data-dimension="tempo" data-value="faster" data-direction="1">Faster</button><button class="continuous-button" data-control="tempo" data-dimension="tempo" data-value="much_faster" data-direction="1" data-strength="much">Much faster</button></div><div class="small" style="margin-top:6px"><span id="tempoCurrent">100%</span> current → <span id="tempoTarget">100%</span> target · limit <span id="tempoMaximum">—</span> · <span id="tempoZone">Motion</span></div></div>
<div class="preset-group" data-dimension="intensity"><strong>Intensity</strong><div class="preset-buttons"><button class="continuous-button" data-control="intensity" data-value="gentle" data-delta="-10">Gentler</button><button class="continuous-button" data-control="intensity" data-value="firm" data-delta="10">Firmer</button></div><div class="small" style="margin-top:6px"><span id="intensityCurrent">72%</span> current → <span id="intensityTarget">72%</span> target</div><span hidden data-value="steady">Steady descriptive zone</span></div>
</div>
<div class="preset-section-label" style="margin-top:12px">History and baseline</div><div class="history-row"><button id="capturePresetBaseline">Capture baseline</button><button id="returnPresetBaseline">Return to baseline</button><button id="repeatPreset">Repeat current</button><button id="stepBackPreset">Back one step</button></div>
<div id="presetNotice" class="notice">Change only the dimension you want. Tempo and intensity are preserved; position handoffs use a governed speed and acceleration envelope before motion resumes.</div>
<div class="requirements" style="margin-top:9px"><div class="requirement"><div class="small">Motion-linked volume equalisation</div><strong id="equalisationStatus" style="font-size:16px">1.00×</strong></div><div class="requirement"><div class="small">Effect</div><strong id="equalisationEffect" style="font-size:14px">Neutral</strong></div><div class="requirement"><div class="small">Purpose</div><strong style="font-size:14px">Counter stroke-length gain</strong></div></div>
</section>

<details><summary>Motion block<span hidden></span></summary><div class="details-body">
<div class="grid">
<div class="field"><label>Block</label><select id="blockType"><option value="hold">Hold</option><option value="sweep">Sweep</option><option value="sine" selected>Sine wave</option><option value="triangle">Triangle wave</option></select></div>
<div class="field holdField"><label>Hold position</label><input id="holdPosition" type="number" min="0" max="1" step="0.01" value="0.50"></div>
<div class="field sweepField"><label>Sweep low</label><input id="sweepLow" type="number" min="0" max="1" step="0.01" value="0.20"></div>
<div class="field sweepField"><label>Sweep high</label><input id="sweepHigh" type="number" min="0" max="1" step="0.01" value="0.80"></div>
<div class="field sineField"><label>Sine centre</label><input id="sineCentre" type="number" min="0" max="1" step="0.01" value="0.50"></div>
<div class="field sineField"><label>Requested amplitude</label><input id="sineAmplitude" type="number" min="0" max="0.5" step="0.01" value="0.40"></div>
<div class="field sineField"><label>Frequency (Hz)</label><input id="sineFrequency" type="number" min="0.01" max="10" step="0.10" value="1.00"></div>
<div class="field sineField"><label>Phase (degrees)</label><input id="sinePhase" type="number" min="-3600" max="3600" step="5" value="0"></div>
<div class="field triangleField"><label>Triangle centre</label><input id="triangleCentre" type="number" min="0" max="1" step="0.01" value="0.50"></div>
<div class="field triangleField"><label>Requested amplitude</label><input id="triangleAmplitude" type="number" min="0" max="0.5" step="0.01" value="0.40"></div>
<div class="field triangleField"><label>Frequency (Hz)</label><input id="triangleFrequency" type="number" min="0.01" max="10" step="0.10" value="1.00"></div>
<div class="field triangleField"><label>Phase (degrees)</label><input id="trianglePhase" type="number" min="-3600" max="3600" step="5" value="0"></div>
</div>
<div id="sineRequirements" class="sineField">
<div class="requirements">
<div class="requirement"><div class="small">Requested amplitude</div><strong id="requestedAmplitude">0.400</strong></div>
<div class="requirement"><div class="small">Applied amplitude</div><strong id="appliedAmplitude">0.400</strong></div>
<div class="requirement"><div class="small">Applied peak speed</div><strong id="appliedSpeed">2.51</strong></div>
<div class="requirement"><div class="small">Applied peak acceleration</div><strong id="appliedAcceleration">15.8</strong></div>
</div><div id="reshapeNotice" class="notice">Requested sine can be applied without reshaping.</div></div>
<div id="triangleRequirements" class="triangleField">
<div class="requirements">
<div class="requirement"><div class="small">Requested amplitude</div><strong id="triangleRequestedAmplitude">0.400</strong></div>
<div class="requirement"><div class="small">Applied amplitude</div><strong id="triangleAppliedAmplitude">0.400</strong></div>
<div class="requirement"><div class="small">Peak travel speed</div><strong id="triangleAppliedSpeed">1.61</strong></div>
<div class="requirement"><div class="small">Reversal character</div><strong id="triangleCharacter" style="font-size:14px">Rounded</strong></div>
</div><div id="triangleReshapeNotice" class="notice">Requested triangle can be applied without reshaping.</div>
<div class="domain"><strong>Motion character</strong><div class="small">Near-constant travel speed with acceleration-limited rounded reversals—closer to piecewise-linear funscript motion than a sine wave.</div></div>
</div>
<div class="row"><button id="startBlock" class="primary">Start block</button><button id="smoothStop">Smooth stop</button><button id="returnCentre">Return to centre</button><button id="hardStop" class="danger">Stop Darling motion</button></div>
<div class="small" style="margin-top:8px">When sine or triangle motion exceeds the limits, Darling preserves frequency and reduces amplitude. Triangle reversals are acceleration-limited rather than mathematically sharp.</div>
</div></details>

<details><summary>Offline motion trace</summary><div class="details-body"><div class="small">Grey is the requested position; blue is the feasible planned T0. No values are transmitted downstream.</div>
<canvas id="trace" width="880" height="280" style="margin-top:9px"></canvas></section>

<script>
const $=id=>document.getElementById(id);
const fields={max_speed:$("maxSpeed"),max_acceleration:$("maxAcceleration"),hold_position:$("holdPosition"),sweep_low:$("sweepLow"),sweep_high:$("sweepHigh"),sine_centre:$("sineCentre"),sine_amplitude:$("sineAmplitude"),sine_frequency_hz:$("sineFrequency"),sine_phase_deg:$("sinePhase"),triangle_centre:$("triangleCentre"),triangle_amplitude:$("triangleAmplitude"),triangle_frequency_hz:$("triangleFrequency"),triangle_phase_deg:$("trianglePhase")};
function payload(){const p={};for(const [key,input] of Object.entries(fields))p[key]=Number(input.value);return p}
function clamp(v,lo,hi){return Math.max(lo,Math.min(hi,v))}
function decimals(step){const s=String(step);return s.includes(".")?s.split(".")[1].length:0}
function installWheelInput(input){input.addEventListener("wheel",e=>{e.preventDefault();const step=Number(input.step||1)*(e.shiftKey?10:1),min=input.min===""?-Infinity:Number(input.min),max=input.max===""?Infinity:Number(input.max),direction=e.deltaY<0?1:-1;input.value=clamp(Number(input.value||0)+direction*step,min,max).toFixed(decimals(input.step||1));input.dispatchEvent(new Event("input",{bubbles:true}))},{passive:false})}
Object.values(fields).forEach(installWheelInput);
async function post(url,body={}){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}),data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.detail||data.error||`HTTP ${r.status}`);return data}
function clientValidate(){Object.values(fields).forEach(x=>x.classList.remove("invalid"));const p=payload(),errors=[],bad=(key,msg)=>{fields[key].classList.add("invalid");errors.push(msg)};if(!(p.hold_position>=0&&p.hold_position<=1))bad("hold_position","Hold position is outside 0–1.");if(!(p.sweep_low>=0&&p.sweep_low<p.sweep_high&&p.sweep_high<=1)){bad("sweep_low","Sweep endpoints are invalid.");bad("sweep_high","Sweep endpoints are invalid.")}if(!(p.sine_centre>=0&&p.sine_centre<=1))bad("sine_centre","Sine centre is outside 0–1.");if(!(p.triangle_centre>=0&&p.triangle_centre<=1))bad("triangle_centre","Triangle centre is outside 0–1.");return errors}
function reshape(){
 const p=payload(),omega=2*Math.PI*p.sine_frequency_hz;
 const geometric=Math.max(0,Math.min(p.sine_centre,1-p.sine_centre)),speedLimit=p.max_speed/omega,accelLimit=p.max_acceleration/(omega*omega);
 const applied=Math.max(0,Math.min(p.sine_amplitude,geometric,speedLimit,accelLimit));
 let factor="none";
 if(applied<p.sine_amplitude-1e-10){if(Math.abs(applied-accelLimit)<1e-9)factor="acceleration";else if(Math.abs(applied-speedLimit)<1e-9)factor="speed";else factor="geometric range"}
 $("requestedAmplitude").textContent=p.sine_amplitude.toFixed(3);$("appliedAmplitude").textContent=applied.toFixed(3);
 $("appliedSpeed").textContent=(applied*omega).toFixed(2);$("appliedAcceleration").textContent=(applied*omega*omega).toFixed(1);
 const reshaped=applied<p.sine_amplitude-1e-10;
 $("reshapeNotice").textContent=reshaped?`Frequency preserved at ${p.sine_frequency_hz.toFixed(2)} Hz; amplitude will reduce from ${p.sine_amplitude.toFixed(3)} to ${applied.toFixed(3)} due to ${factor}.`:"Requested sine can be applied without reshaping.";
 $("reshapeNotice").className="notice "+(reshaped?"warn":"");
 $("reshapePill").textContent=reshaped?`Reduced by ${factor}`:"No reshaping";$("reshapePill").className="pill "+(reshaped?"warn":"good");
 return {applied,factor,reshaped};
}
function triangleReshape(){
 const p=payload(),halfPeriod=1/(2*p.triangle_frequency_hz),a=p.max_acceleration,v=p.max_speed;
 const geometric=Math.max(0,Math.min(p.triangle_centre,1-p.triangle_centre));
 const unconstrainedPeak=a*halfPeriod/2;
 const distanceCapacity=v>=unconstrainedPeak?a*halfPeriod*halfPeriod/4:Math.max(0,v*halfPeriod-v*v/a);
 const motionAmplitude=distanceCapacity/2;
 const applied=Math.max(0,Math.min(p.triangle_amplitude,geometric,motionAmplitude));
 let factor="none";
 if(applied<p.triangle_amplitude-1e-10){
   if(Math.abs(applied-geometric)<1e-9)factor="geometric range";
   else factor=v<unconstrainedPeak?"speed and acceleration":"acceleration";
 }
 const distance=2*applied,disc=Math.max(0,(a*halfPeriod)**2-4*a*distance);
 const peak=Math.min(v,Math.max(0,(a*halfPeriod-Math.sqrt(disc))/2));
 const accelTime=peak/a,cruiseTime=Math.max(0,halfPeriod-2*accelTime);
 $("triangleRequestedAmplitude").textContent=p.triangle_amplitude.toFixed(3);
 $("triangleAppliedAmplitude").textContent=applied.toFixed(3);
 $("triangleAppliedSpeed").textContent=peak.toFixed(2);
 $("triangleCharacter").textContent=cruiseTime>0.001?"Constant-speed ramps":"Fully rounded";
 const reshaped=applied<p.triangle_amplitude-1e-10;
 $("triangleReshapeNotice").textContent=reshaped?`Frequency preserved at ${p.triangle_frequency_hz.toFixed(2)} Hz; amplitude will reduce from ${p.triangle_amplitude.toFixed(3)} to ${applied.toFixed(3)} due to ${factor}.`:"Requested triangle can be applied without reshaping.";
 $("triangleReshapeNotice").className="notice "+(reshaped?"warn":"");
 if($("blockType").value==="triangle"){$("reshapePill").textContent=reshaped?`Reduced by ${factor}`:"No reshaping";$("reshapePill").className="pill "+(reshaped?"warn":"good")}
 return {applied,factor,reshaped,peak,accelTime,cruiseTime};
}
function updateFields(){const type=$("blockType").value;document.querySelectorAll(".holdField").forEach(x=>x.classList.toggle("hidden",type!=="hold"));document.querySelectorAll(".sweepField").forEach(x=>x.classList.toggle("hidden",type!=="sweep"));document.querySelectorAll(".sineField").forEach(x=>x.classList.toggle("hidden",type!=="sine"));document.querySelectorAll(".triangleField").forEach(x=>x.classList.toggle("hidden",type!=="triangle"));reshape();triangleReshape();clientValidate()}
$("blockType").addEventListener("change",updateFields);Object.values(fields).forEach(x=>x.addEventListener("input",()=>{reshape();triangleReshape();clientValidate()}));
function draw(history){const c=$("trace"),ctx=c.getContext("2d"),w=c.width,h=c.height;ctx.clearRect(0,0,w,h);ctx.strokeStyle="#d8dce1";ctx.lineWidth=1;for(let i=0;i<=4;i++){const y=10+(h-20)*i/4;ctx.beginPath();ctx.moveTo(38,y);ctx.lineTo(w-10,y);ctx.stroke()}ctx.fillStyle="#687078";ctx.font="11px Segoe UI";ctx.fillText("1.0",8,15);ctx.fillText("0.0",8,h-8);if(!history||history.length<2)return;const line=(key,color)=>{ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();history.forEach((p,i)=>{const x=38+(w-48)*i/(history.length-1),y=10+(h-20)*(1-Number(p[key]));if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y)});ctx.stroke()};line("requested","#9ba1a8");line("planned","#1473e6")}
document.querySelectorAll(".preset-button").forEach(button=>button.onclick=async()=>{button.disabled=true;try{const body={};body[button.dataset.dimension]=button.dataset.value;apply(await post("/api/darling/preset",body));presetNotice.textContent=`Smooth handoff requested: ${button.textContent}.`}catch(e){presetNotice.textContent=e.message;presetNotice.className="notice bad"}finally{button.disabled=false}});
document.querySelectorAll(".continuous-button").forEach(button=>button.onclick=async()=>{button.disabled=true;try{const body=button.dataset.stop?{control:"tempo",stop:true}:{control:button.dataset.control,direction:Number(button.dataset.direction||0),strength:button.dataset.strength||"normal",delta:Number(button.dataset.delta||0)};apply(await post("/api/darling/continuous",body));presetNotice.textContent=`${button.textContent}: target updated without restarting the motion.`;presetNotice.className="notice"}catch(e){presetNotice.textContent=e.message;presetNotice.className="notice bad"}finally{button.disabled=false}});
capturePresetBaseline.onclick=async()=>{try{apply(await post("/api/darling/preset/baseline/capture"));presetNotice.textContent="Current motion preset captured as baseline.";presetNotice.className="notice"}catch(e){presetNotice.textContent=e.message}};
returnPresetBaseline.onclick=async()=>{try{apply(await post("/api/darling/preset/baseline/restore"));presetNotice.textContent="Returning smoothly to the captured baseline.";presetNotice.className="notice"}catch(e){presetNotice.textContent=e.message}};
repeatPreset.onclick=async()=>{try{apply(await post("/api/darling/preset/repeat"));presetNotice.textContent="Repeating the current preset with a controlled handoff.";presetNotice.className="notice"}catch(e){presetNotice.textContent=e.message}};
stepBackPreset.onclick=async()=>{try{apply(await post("/api/darling/preset/step-back"));presetNotice.textContent="Returning smoothly to the previous preset.";presetNotice.className="notice"}catch(e){presetNotice.textContent=e.message;presetNotice.className="notice warn"}};
function apply(s){
presetSummary.textContent=s.preset_status||"Triangle · Full · Current · Steady";
document.querySelectorAll(".preset-button").forEach(button=>{const dimension=button.dataset.dimension,value=button.dataset.value,current=dimension==="waveform"?s.active_waveform_preset:s.active_position_preset;button.classList.toggle("active",value===current)});
tempoCurrent.textContent=`${Number(s.tempo_current_pct??100).toFixed(0)}%`;tempoTarget.textContent=`${Number(s.tempo_target_pct??100).toFixed(0)}%`;tempoMaximum.textContent=`${Number(s.tempo_max_pct??0).toFixed(0)}%`;tempoZone.textContent=s.tempo_perception_zone||"Motion";intensityCurrent.textContent=`${Number(s.intensity_current_pct??72).toFixed(0)}%`;intensityTarget.textContent=`${Number(s.intensity_target_pct??72).toFixed(0)}%`;
const eq=Number(s.vector_volume_equalisation_applied??s.volume_equalisation_target??1);
equalisationStatus.textContent=`${eq.toFixed(2)}×`;
equalisationEffect.textContent=eq<0.98?"Reducing":eq>1.02?"Increasing":"Neutral";
stepBackPreset.disabled=!(s.preset_history&&s.preset_history.length);
returnPresetBaseline.disabled=!s.preset_baseline_captured;
const selected=!!s.vector_selected,live=selected&&s.vector_output_mode==="live";runStatePill.textContent=s.running?"Running":"Stopped";runStatePill.className="pill "+(s.running?"good":"warn");startMotion.disabled=s.running||!selected||s.vector_neutral_latched;stopMotion.disabled=!s.running;
$("vectorLinkPill").textContent=selected?`Vector: Darling ${live?"LIVE":"DRY RUN"}`:"Vector: MFP";
$("vectorLinkPill").className="pill "+(live?"good":selected?"warn":"");
$("vectorLinkText").textContent=selected?`Vector received T0 ${Number(s.vector_received_position||s.position).toFixed(3)} · preview α/β ${Number(s.vector_preview_alpha||0.5).toFixed(3)} / ${Number(s.vector_preview_beta||0.5).toFixed(3)} · ${live?"live downstream":"neutral downstream"}`:"Darling is not selected; Vector is using MFP.";
$("setDryRun").disabled=!selected||s.vector_output_mode==="dry_run";$("setLive").disabled=!selected||live||s.vector_neutral_latched;
$("position").textContent=Number(s.position).toFixed(3);$("velocity").textContent=Number(s.velocity).toFixed(3);$("acceleration").textContent=Number(s.acceleration).toFixed(1);$("modePill").textContent=s.mode.replaceAll("_"," ");$("modePill").className="pill "+(s.running?"good":"");$("samplePill").textContent=`${s.sample_count} samples`;$("statusText").textContent=s.validation_error?`Input rejected: ${s.validation_error}`:s.status_text;$("statusText").className="notice "+(s.validation_error?"bad":"");if(s.mode==="sine"||s.mode==="triangle"||s.reshaped){$("reshapePill").textContent=s.reshaped?`Reduced by ${s.limiting_factor}`:"No reshaping";$("reshapePill").className="pill "+(s.reshaped?"warn":"good")}draw(s.history||[])}
startMotion.onclick=async()=>{try{const r=await post("/api/gwendolyn/action",{action:"darling_start",source:"darling_ui"});apply(r.darling)}catch(e){statusText.textContent=e.message;statusText.className="notice bad"}};stopMotion.onclick=async()=>{try{const r=await post("/api/gwendolyn/action",{action:"darling_stop",source:"darling_ui"});apply(r.darling)}catch(e){statusText.textContent=e.message;statusText.className="notice bad"}};
selectDarling.onclick=async()=>{try{const r=await post("/api/input-source",{source:"darling"});vectorLinkText.textContent="Darling selected in Vector dry-run mode."}catch(e){vectorLinkText.textContent=e.message}};
selectMfp.onclick=async()=>{try{await post("/api/input-source",{source:"mfp"});vectorLinkText.textContent="Vector returned to MFP; Darling stopped."}catch(e){vectorLinkText.textContent=e.message}};
setDryRun.onclick=async()=>{try{await post("/api/darling/output-mode",{mode:"dry_run"});vectorLinkText.textContent="Dry run enabled: preview only, neutral downstream."}catch(e){vectorLinkText.textContent=e.message}};
setLive.onclick=async()=>{if(!confirm("Enable Darling live output to ReStim? Verify volume and hardware state first."))return;try{await post("/api/darling/output-mode",{mode:"live",confirm:true});vectorLinkText.textContent="Darling live output enabled."}catch(e){vectorLinkText.textContent=e.message}};
async function refresh(){try{apply(await(await fetch("/api/darling/status",{cache:"no-store"})).json())}catch(e){$("statusText").textContent=`Darling connection lost: ${e.message}`;$("statusText").className="notice bad"}}
$("startBlock").onclick=async()=>{const errors=clientValidate(),type=$("blockType").value;if(errors.length){$("statusText").textContent=`Input rejected: ${errors[0]}`;$("statusText").className="notice bad";return}try{apply(await post(`/api/darling/start/${type}`,payload()))}catch(e){$("statusText").textContent=`Input rejected: ${e.message}`;$("statusText").className="notice bad"}};
$("smoothStop").onclick=async()=>apply(await post("/api/darling/smooth-stop"));$("returnCentre").onclick=async()=>apply(await post("/api/darling/return-centre"));$("hardStop").onclick=async()=>apply(await post("/api/darling/stop"));
updateFields();setInterval(refresh,50);refresh();
</script></main></body></html>"""


CONTROL_PANEL_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#25282c;background:#f2f3f5;font-size:13px}
*{box-sizing:border-box}body{margin:0;background:#f2f3f5}main{max-width:760px;margin:0 auto;padding:12px}
h1{font-size:20px;margin:0}.subtitle{color:#687078;margin:2px 0 10px}.panel{background:#fff;border:1px solid #c9cdd2;border-radius:7px;padding:10px;margin:8px 0}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:12px}.conn{display:flex;gap:15px;flex-wrap:wrap;align-items:center}.indicator{display:flex;align-items:center;white-space:nowrap}.dot{width:13px;height:13px;border-radius:50%;display:inline-block;background:#9ba1a8;margin-right:6px;box-shadow:0 0 0 1px rgba(0,0,0,.08)}.dot.connected{background:#31a955}.dot.active{animation:activityPulse 1.8s ease-in-out infinite}.live-launch{font-size:12px;text-decoration:none;color:#174d7f;border:1px solid #9db8d3;background:#eef6ff;border-radius:5px;padding:4px 7px;white-space:nowrap}.live-launch:hover{background:#deedfc}.texture-strip>summary{font-weight:600;cursor:pointer;padding:5px 0 5px 14px;color:#25282c}.texture-strip>summary .active-readout{margin-right:10px}.texture-strip>summary .active-readout{float:right;font-weight:400}.texture-body{padding-top:8px}.dot.live{background:#1684e8}.dot.neutral{background:#e3a22f}.dot.bad{background:#d54b4b}@keyframes activityPulse{0%,100%{opacity:.48;filter:brightness(.82);box-shadow:0 0 0 1px rgba(0,0,0,.08)}50%{opacity:1;filter:brightness(1.2);box-shadow:0 0 8px currentColor}}
.inputline{display:flex;align-items:center;gap:8px}.inputline input,.enable{accent-color:#1473e6}.sectionhead{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:5px}.sectionhead h2{font-size:14px;margin:0}.active-readout{font-variant-numeric:tabular-nums;color:#40566d;white-space:nowrap}
.range-row{display:grid;grid-template-columns:22px 145px minmax(180px,1fr) 64px 28px 28px;gap:7px;align-items:center;min-height:42px}.axis-label{white-space:nowrap}.range-stack{display:grid;grid-template-rows:26px 6px;gap:1px}.dual{position:relative;height:26px}.live-meter{height:5px;border-radius:4px;background:#e0e3e7;overflow:hidden}.live-fill{height:100%;width:0;background:#31a955;transition:width .08s linear}.track,.fill{position:absolute;top:11px;height:4px;border-radius:4px}.track{left:0;right:0;background:#cfd3d8}.fill{background:#1473e6}.dual input{position:absolute;left:0;top:0;width:100%;height:25px;margin:0;background:transparent;pointer-events:none;appearance:none;-webkit-appearance:none}.dual input::-webkit-slider-runnable-track{height:4px;background:transparent}.dual input::-webkit-slider-thumb{-webkit-appearance:none;width:13px;height:13px;border-radius:50%;background:#fff;border:2px solid #1473e6;margin-top:-5px;pointer-events:auto}.dual input::-moz-range-thumb{width:11px;height:11px;border-radius:50%;background:#fff;border:2px solid #1473e6;pointer-events:auto}.range-value{text-align:right;font-variant-numeric:tabular-nums}
button{font:inherit;border:1px solid #b7bcc2;background:#f7f8f9;border-radius:5px;padding:5px 8px;cursor:pointer}button:hover:not(:disabled){background:#e9edf2}button:disabled{cursor:not-allowed;opacity:.42;filter:grayscale(.35)}.trim{padding:3px 0;font-weight:700}.safety{display:flex;gap:7px;align-items:center;flex-wrap:wrap}.restore{color:#174d7f}.neutral{background:#cf3f3f;color:white;border-color:#b32e2e}.resume{background:#1473e6;color:white;border-color:#0e61c3}.exit{background:#fff;color:#a12626;border-color:#cf7777;min-width:118px}.exit.arming{background:#cf3f3f;color:#fff}.event{margin-left:auto;color:#4f5964;font-size:12px;font-weight:500}
details{background:#fff;border:1px solid #c9cdd2;border-radius:7px;margin:8px 0}summary{cursor:pointer;padding:9px 10px;font-weight:600}.diag{padding:0 10px 10px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:6px}.status{border:1px solid #dde0e4;border-radius:5px;padding:6px;background:#fff;transition:opacity .15s,background .15s}.status.disabled{background:#f0f1f3;border-color:#d9dde1;opacity:.48}.status.disabled .value{color:#777}.label{font-size:10px;text-transform:uppercase;color:#737a82}.value{font-size:14px;font-variant-numeric:tabular-nums}.notice{padding:6px 8px;margin-top:6px;border-radius:5px;background:#eef5ff;color:#23547e}.notice.warn{background:#fff3df;color:#825214}.companion-grid{display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end}.field label{display:block;font-size:11px;color:#687078;margin-bottom:3px}.field input{width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit}.companion-state{margin-top:8px;font-variant-numeric:tabular-nums;color:#40566d}.companion-progress{height:8px;background:#dfe4e9;border-radius:99px;overflow:hidden;margin-top:7px}.companion-progress>div{height:100%;width:0;background:#2684ff;transition:width .2s linear}.companion-meta{font-size:11px;color:#687078;margin-top:6px}.companion-log{font-size:11px;margin-top:6px;max-height:76px;overflow:auto}.companion-log div{padding:2px 0;border-bottom:1px solid #edf0f2}.companion-actions{display:flex;gap:7px;flex-wrap:wrap;margin-top:8px}.director{margin-top:12px;padding-top:10px;border-top:1px solid #dfe3e7}.director-row{display:grid;grid-template-columns:1fr auto;gap:8px}.director input,.director textarea{width:100%;padding:7px;border:1px solid #b7bcc2;border-radius:5px;font:inherit}.director textarea{resize:vertical}.director-preview{margin-top:7px;padding:7px 8px;border-radius:5px;background:#f3f6f9;color:#40566d}.director-preview.warn{background:#fff3df;color:#825214}.director-actions{display:flex;gap:7px;margin-top:7px}.voice-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:7px}.voice-hold.recording{background:#cf3f3f;color:#fff;border-color:#b32e2e}.voice-status{font-size:11px;color:#687078;font-variant-numeric:tabular-nums}.voice-status.warn{color:#825214}@media(max-width:620px){.companion-grid{grid-template-columns:1fr 1fr}.companion-grid button{grid-column:1/-1}}.audit-only{display:none}
@media(max-width:620px){.range-row{grid-template-columns:22px 118px minmax(120px,1fr) 58px 25px 25px}.active-readout{font-size:11px}}
</style></head><body><main>
<div class="topbar"><div><div style="display:flex;align-items:center;justify-content:space-between;gap:12px">
<h1>ReStim Vector</h1>
<nav style="display:flex;gap:6px;font-size:12px">
<a class="live-launch" href="/">Vector</a>
<a class="live-launch" href="/gwendolyn/live" target="_blank">Gwendolyn Live</a>
<a class="live-launch" href="/darling" target="_blank">Darling</a>
</nav></div><div class="subtitle">0.1.0 RC1d · Darling Action Contract</div></div><div class="conn"><span class="indicator"><i id="mfpDot" class="dot"></i>MFP</span><span class="indicator"><i id="restimDot" class="dot"></i>ReStim</span><span class="indicator"><i id="outputDot" class="dot"></i><span id="outputState">Starting</span></span><span class="indicator"><i id="aiDot" class="dot"></i>AI</span></div></div>
<div class="panel inputline"><input id="invertInput" type="checkbox"><label for="invertInput">Invert input funscript</label><span id="orientationState" style="color:#687078">Normal input</span><span style="margin-left:auto;display:flex;align-items:center;gap:6px"><input id="loggingEnabled" type="checkbox"><label for="loggingEnabled">Logging</label><span id="loggingState" style="color:#687078">Off</span></span></div>
<div class="panel" id="inputSourcePanel">
<div class="sectionhead"><h2>Input source</h2><div id="inputSourceState" class="active-readout">MFP · live path</div></div>
<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
<label><input type="radio" name="inputSource" id="sourceMfp" value="mfp" checked> MFP</label>
<label><input type="radio" name="inputSource" id="sourceDarling" value="darling"> Darling</label>
<span style="width:1px;height:22px;background:#dfe3e7;margin:0 3px"></span>
<button id="darlingDryRun">Dry run</button>
<button id="darlingLive" class="restore">Enable live…</button>
</div>
<div id="darlingInputReadout" class="notice">MFP is the active input. Darling remains isolated.</div>
</div>
<details open><summary>Output ranges</summary><div class="diag"><div class="sectionhead"><h2>Operator scaling windows</h2><div id="activeReadout" class="active-readout">Ready</div></div><div id="ranges"></div><div id="rangeNotice" class="notice">Ranges ready</div><details class="texture-strip" style="margin-top:10px;padding-top:9px;border-top:1px solid #dfe3e7"><summary>Manual texture scenes <span class="active-readout">Grouped controls</span></summary><div class="texture-body"><div class="director"><div class="sectionhead"><h2>Volume range</h2></div><div class="companion-actions"><button class="volume-scene" data-action="volume_up">Increase volume</button><button class="volume-scene" data-action="volume_down">Decrease volume</button><button class="volume-scene" data-action="volume_range_up">Increase range</button><button class="volume-scene" data-action="volume_range_down">Decrease range</button></div></div><div class="director"><div class="sectionhead"><h2>Texture character</h2></div><div class="companion-actions"><button class="texture-scene" data-scene="more_rumbly">More rumbly</button><button class="texture-scene" data-scene="smoother">Smoother</button><button class="texture-scene" data-scene="sharper">Sharper</button><button class="texture-scene" data-scene="lighter">Lighter</button><button class="texture-scene" data-scene="heavier">Heavier</button><button class="texture-scene" data-scene="more_pronounced">More pronounced</button></div></div><div class="director"><div class="sectionhead"><h2>History and baseline</h2></div><div class="companion-actions"><button class="history-action" data-action="repeat_current">A little more</button><button class="history-action" data-action="step_back">Back one step</button><button id="textureBaselineCapture">Capture baseline</button><button id="textureHold">Hold this texture</button><button id="textureReturn">Return to baseline</button></div></div><div id="textureNotice" class="notice">Adjust volume, texture, or history independently. Safety and operator limits remain authoritative.</div></div></details></div></details>
<details id="legacyGwendolynControl" hidden><summary>Gwendolyn control</summary><div class="diag"><div class="sectionhead"><h2>Companion state</h2><div id="companionConnection" class="active-readout">Reading state…</div></div><div class="companion-grid"><div class="field"><label for="companionTarget">Volume ceiling target (%)</label><input id="companionTarget" type="number" min="0" max="100" step="1" value="60"></div><div class="field"><label for="companionSeconds">Transition time (seconds)</label><input id="companionSeconds" type="number" min="0" max="300" step="0.5" value="10"></div><button id="companionApply">Apply transition</button></div><div id="companionState" class="companion-state">Current ceiling — · Target — · Live V0 —</div><div id="companionProgressLabel" class="companion-meta">Transition progress — ready</div><div id="companionProgressTrack" class="companion-progress" role="progressbar" aria-label="Companion transition progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><div id="companionProgress"></div></div><div id="companionMeta" class="companion-meta">Last command: none</div><div id="companionLog" class="companion-log"></div><div class="companion-actions"><button id="companionBaseline">Return to operator maximum</button><button id="companionNeutral" class="neutral">Companion Hard Neutral</button></div><div id="companionNotice" class="notice">Manual structured commands only — no AI connected</div><div class="director"><div class="sectionhead"><h2>Gwendolyn text director</h2><div class="active-readout">Deterministic phrases only</div></div><div class="director-row"><input id="directorText" type="text" aria-label="Companion instruction"><button id="directorInterpret">Interpret</button></div><div class="director-examples">Examples: a little gentler · much stronger · decrease by 5% · build to 70% over 20 seconds</div><div id="directorPreview" class="director-preview">No instruction interpreted yet.</div><div class="director-actions"><button id="directorExecute" disabled>Execute approved action</button><button id="directorClear">Clear</button></div></div><div class="director"><div class="sectionhead"><h2>AI proposal contract test</h2><div class="active-readout">No AI connected</div></div><textarea id="proposalJson" rows="6" aria-label="AI proposal JSON">{
  "action": "set_volume_target",
  "target_percent": 72,
  "transition_seconds": 15,
  "explanation": "Reduce the companion ceiling gradually."
}</textarea><div class="director-examples">Allowed actions: set_volume_target · hard_neutral. Raw T-Code and Resume are forbidden.</div><div id="proposalPreview" class="director-preview">No proposal validated yet.</div><div class="director-actions"><button id="proposalValidate">Validate proposal</button><button id="proposalExecute" disabled>Execute validated proposal</button></div></div><div class="director"><div class="sectionhead"><h2>Gwendolyn live AI proposal</h2><div id="aiConnection" class="active-readout">Checking API key…</div></div><div class="voice-row"><button id="voiceHold" class="voice-hold" type="button">Hold to speak</button><span id="voiceStatus" class="voice-status">Microphone idle · audio is not saved</span></div><div class="director-row"><input id="aiText" type="text" maxlength="500" aria-label="Natural-language AI instruction"><button id="aiPropose">Ask Gwendolyn</button></div><div class="director-examples">Voice only fills the editable instruction box. It never asks or executes automatically.</div><div class="director-examples">Proposal only: the AI cannot execute, Resume, alter ranges, or generate raw T-Code.</div><div id="aiPreview" class="director-preview">No live AI proposal requested yet.</div><div class="director-actions"><button id="aiExecute" disabled>Execute validated AI proposal</button><button id="aiClear">Clear</button></div></div></div></details>
<div class="audit-only"><details><summary>C0 response test</summary><div class="diag"><div class="companion-grid"><div class="field"><label for="c0SlewRate">Vector C0 slew limit</label><select id="c0SlewRate" style="width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit"><option value="20">20 %/s — current</option><option value="50">50 %/s</option><option value="100">100 %/s</option></select></div><button id="c0SlewApply">Apply rate</button></div><div id="c0SlewNotice" class="notice">C0 remains at 20%/s until tested.</div></div></details>
<details><summary>P1 response test</summary><div class="diag"><div class="companion-grid"><div class="field"><label for="p1SlewRate">Vector P1 slew limit</label><select id="p1SlewRate" style="width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit"><option value="20">20 %/s</option><option value="50">50 %/s</option><option value="100" selected>100 %/s — recommended</option></select></div><button id="p1SlewApply">Apply rate</button></div><div id="p1SlewNotice" class="notice">P1 defaults to the proven stable 100%/s response.</div></div></details>
<details><summary>P3 response test</summary><div class="diag"><div class="companion-grid"><div class="field"><label for="p3SlewRate">Vector P3 slew limit</label><select id="p3SlewRate" style="width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit"><option value="20">20 %/s</option><option value="50">50 %/s</option><option value="100" selected>100 %/s — recommended</option></select></div><button id="p3SlewApply">Apply rate</button></div><div id="p3SlewNotice" class="notice">P3 defaults to the tested 100%/s response.</div></div></details>
<details open><summary>P0 response test</summary><div class="diag"><div class="companion-grid"><div class="field"><label for="p0SlewRate">Vector P0 slew limit</label><select id="p0SlewRate" style="width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit"><option value="20">20 %/s</option><option value="50">50 %/s</option><option value="100">100 %/s — recommended</option></select></div><div class="field"><label for="p0Release">P0 internal release damping</label><select id="p0Release" style="width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit"><option value="1.50">1.50 s — smoothest</option><option value="0.75">0.75 s</option><option value="0.30">0.30 s</option><option value="0.10">0.10 s — recommended</option></select></div><button id="p0SlewApply">Apply slew</button><button id="p0ReleaseApply">Apply damping</button></div><div id="p0SlewNotice" class="notice">P0 slew defaults to the proven stable 100%/s.</div><div id="p0ReleaseNotice" class="notice">P0 internal release damping defaults to 0.10 s — recommended.</div></div></details></div>
<div class="panel safety"><button id="restore" class="restore">Restore ranges</button><button id="neutral" class="neutral">Hard Neutral</button><button id="resume" class="resume" disabled>Resume output</button><button id="safeExit" class="exit">Hold to exit safely</button><span id="event" class="event">Starting…</span></div>
<div class="audit-only"><details><summary>C0 waveform fidelity capture</summary><div class="diag"><div class="companion-grid"><button id="c0CaptureStart">Start 30 s capture</button><button id="c0CaptureStop" disabled>Stop capture</button><a id="c0CaptureDownload" href="/api/c0-capture.csv" download style="align-self:center">Download C0 capture CSV</a></div><div id="c0CaptureNotice" class="notice">Idle — start a capture while a script is playing and Live C0 is enabled.</div><div class="grid"><div class="card"><strong>Capture samples</strong><span id="c0CaptureCount">0</span></div><div class="card"><strong>Raw / sent span</strong><span id="c0CaptureSpan">—</span></div><div class="card"><strong>Maximum tracking error</strong><span id="c0CaptureMaxError">—</span></div><div class="card"><strong>Tracking RMSE</strong><span id="c0CaptureRmse">—</span></div></div><div class="director-examples">Passive instrumentation. CSV includes the three internal C0 candidates, generated C0, transmitted C0 and reconstructed script time.</div></div></details>
<details><summary>P1 waveform fidelity capture</summary><div class="diag"><div class="companion-grid"><button id="p1CaptureStart">Start 30 s capture</button><button id="p1CaptureStop" disabled>Stop capture</button><a id="p1CaptureDownload" href="/api/p1-capture.csv" download style="align-self:center">Download P1 capture CSV</a></div><div id="p1CaptureNotice" class="notice">Idle — start a capture while a script is playing and Live P1 is enabled.</div><div class="grid"><div class="card"><strong>Capture samples</strong><span id="p1CaptureCount">0</span></div><div class="card"><strong>Raw / sent span</strong><span id="p1CaptureSpan">—</span></div><div class="card"><strong>Maximum tracking error</strong><span id="p1CaptureMaxError">—</span></div><div class="card"><strong>Tracking RMSE</strong><span id="p1CaptureRmse">—</span></div></div><div class="director-examples">Passive instrumentation. CSV includes direct, gated and internally smoothed P1 activity, generated P1, transmitted P1 and reconstructed script time.</div></div></details>
<details open><summary>P0 waveform fidelity capture</summary><div class="diag"><div class="companion-grid"><button id="p0CaptureStart">Start 30 s capture</button><button id="p0CaptureStop" disabled>Stop capture</button><a id="p0CaptureDownload" href="/api/p0-capture.csv" download style="align-self:center">Download capture CSV</a></div><div id="p0CaptureNotice" class="notice">Idle — start a capture while Howl Sync Test is playing and Live P0 is enabled.</div><div class="grid"><div class="card"><strong>Capture samples</strong><span id="p0CaptureCount">0</span></div><div class="card"><strong>Raw / sent span</strong><span id="p0CaptureSpan">—</span></div><div class="card"><strong>Maximum tracking error</strong><span id="p0CaptureMaxError">—</span></div><div class="card"><strong>Tracking RMSE</strong><span id="p0CaptureRmse">—</span></div></div><div class="director-examples">Passive instrumentation only. CSV now includes estimated MFP script time, L0, speed, pre-damping activity, damped activity, generated P0 and transmitted P0. Script time is reconstructed from MFP command durations and resets on reconnect.</div></div></details></div>

<details><summary>Diagnostics</summary><div class="diag"><div class="grid">
<div class="status"><div class="label">Commands</div><div id="commands" class="value">0</div></div><div class="status"><div class="label">Input (L0)</div><div id="l0" class="value">0.500</div></div><div class="status"><div class="label">Alpha / Beta (L0 / L1)</div><div id="ab" class="value">0.500 / 0.500</div></div><div id="diagV0" class="status"><div class="label">Volume (V0) output</div><div id="v0" class="value">Disabled</div></div>
<div id="diagC0" class="status"><div class="label">Carrier frequency (C0)</div><div id="c0status" class="value">Disabled</div></div><div class="status"><div class="label">C0 throughput state</div><div id="c0diagStatus" class="value">Idle</div></div><div class="status"><div class="label">C0 start / requested / sent</div><div id="c0diagValues" class="value">—</div></div><div class="status"><div class="label">C0 first change / target</div><div id="c0diagTimes" class="value">—</div></div><div class="status"><div class="label">C0 effective rate</div><div id="c0diagRate" class="value">—</div></div><div id="diagP0" class="status"><div class="label">Pulse frequency (P0)</div><div id="p0status" class="value">Disabled</div></div><div class="status"><div class="label">P0 throughput state</div><div id="p0diagStatus" class="value">Idle</div></div><div class="status"><div class="label">P0 start / requested / sent</div><div id="p0diagValues" class="value">—</div></div><div class="status"><div class="label">P0 first change / target</div><div id="p0diagTimes" class="value">—</div></div><div class="status"><div class="label">P0 effective rate</div><div id="p0diagRate" class="value">—</div></div><div id="diagP1" class="status"><div class="label">Pulse width (P1)</div><div id="p1status" class="value">Disabled</div></div><div class="status"><div class="label">P1 throughput state</div><div id="p1diagStatus" class="value">Idle</div></div><div class="status"><div class="label">P1 start / requested / sent</div><div id="p1diagValues" class="value">—</div></div><div class="status"><div class="label">P1 first change / target</div><div id="p1diagTimes" class="value">—</div></div><div class="status"><div class="label">P1 effective rate</div><div id="p1diagRate" class="value">—</div></div><div id="diagP3" class="status"><div class="label">Rise time (P3)</div><div id="p3status" class="value">Disabled</div></div><div class="status"><div class="label">P3 throughput state</div><div id="p3diagStatus" class="value">Idle</div></div><div class="status"><div class="label">P3 start / requested / sent</div><div id="p3diagValues" class="value">—</div></div><div class="status"><div class="label">P3 first change / target</div><div id="p3diagTimes" class="value">—</div></div><div class="status"><div class="label">P3 effective rate</div><div id="p3diagRate" class="value">—</div></div><div id="diagVDrive" class="status"><div class="label">Volume drive raw / damped</div><div id="vdrive" class="value">Disabled</div></div>
</div></div></details>
<script>
const definitions={volume:{label:"Volume",low:"volume_min_pct",high:"volume_max_pct",endpoint:"/api/live-volume",enabled:"live_volume_enabled",axis:"V0"},carrier_frequency:{label:"Carrier Frequency",low:"carrier_frequency_min_pct",high:"carrier_frequency_max_pct",endpoint:"/api/live-c0",enabled:"live_c0_enabled",axis:"C0"},pulse_frequency:{label:"Pulse Frequency",low:"pulse_frequency_min_pct",high:"pulse_frequency_max_pct",endpoint:"/api/live-p0",enabled:"live_p0_enabled",axis:"P0"},pulse_width:{label:"Pulse Width",low:"pulse_width_min_pct",high:"pulse_width_max_pct",endpoint:"/api/live-p1",enabled:"live_p1_enabled",axis:"P1"},rise_time:{label:"Rise Time",low:"rise_time_min_pct",high:"rise_time_max_pct",endpoint:"/api/live-p3",enabled:"live_p3_enabled",axis:"P3"}};
const controls={};let activeChannel="carrier_frequency";let pending={},editing={},rangePending={};let loggingPending=false;let trimHold=null;let exitHold=null;let lastCommandCount=0,lastCommandChange=0;
const statusMessage=document.getElementById("event");const companionNotice=document.getElementById("companionNotice");const companionProgress=document.getElementById("companionProgress");const companionMeta=document.getElementById("companionMeta");const companionLog=document.getElementById("companionLog");const directorText=document.getElementById("directorText"),directorPreview=document.getElementById("directorPreview"),directorExecute=document.getElementById("directorExecute");let directorAction=null;
async function post(url,data){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:data?JSON.stringify(data):undefined});if(!r.ok){const text=await r.text();try{const e=JSON.parse(text);throw new Error(e.detail||e.error||text)}catch(parsed){if(parsed instanceof SyntaxError)throw new Error(text);throw parsed}}return r.json()}
function showNotice(text,warn=false){rangeNotice.textContent=text;rangeNotice.className="notice"+(warn?" warn":"")}
const p0SlewRate=document.getElementById("p0SlewRate"),p0SlewApply=document.getElementById("p0SlewApply"),p0SlewNotice=document.getElementById("p0SlewNotice");
let selectorPending={p0Slew:null,c0Slew:null,p0Release:null,p1Slew:null,p3Slew:null};let selectorApplying={p0Slew:false,c0Slew:false,p0Release:false,p1Slew:false,p3Slew:false};
function markSelectorPending(key,element,notice,label){selectorPending[key]=element.value;notice.textContent=`${label} selected — press Apply.`;notice.className="notice"}
p0SlewRate.onchange=()=>markSelectorPending("p0Slew",p0SlewRate,p0SlewNotice,"P0 slew rate");
c0SlewRate.onchange=()=>markSelectorPending("c0Slew",c0SlewRate,c0SlewNotice,"C0 slew rate");
p1SlewRate.onchange=()=>markSelectorPending("p1Slew",p1SlewRate,p1SlewNotice,"P1 slew rate");
p3SlewRate.onchange=()=>markSelectorPending("p3Slew",p3SlewRate,p3SlewNotice,"P3 slew rate");
p0Release.onchange=()=>markSelectorPending("p0Release",p0Release,p0ReleaseNotice,"P0 damping");
p0Release.onchange=()=>{p0ReleaseNotice.textContent=`Selected ${Number(p0Release.value).toFixed(2)} s not yet applied`;p0ReleaseNotice.className="notice warn"};
p0ReleaseApply.onclick=async()=>{if(selectorApplying.p0Release)return;const selectedText=selectorPending.p0Release??p0Release.value;const selected=Number(selectedText);selectorApplying.p0Release=true;p0ReleaseApply.disabled=true;p0ReleaseApply.textContent="Applying…";try{const r=await post("/api/p0-release",{release_s:selected});const applied=Number(r.p0_release_s).toFixed(2);selectorPending.p0Release=null;p0Release.value=applied;p0ReleaseNotice.textContent=`P0 internal release damping set to ${applied} s.`;p0ReleaseNotice.className="notice"}catch(e){selectorPending.p0Release=selectedText;p0Release.value=selectedText;p0ReleaseNotice.textContent=`P0 damping update failed: ${e.message} · selection retained`;p0ReleaseNotice.className="notice warn"}finally{selectorApplying.p0Release=false;p0ReleaseApply.disabled=false;p0ReleaseApply.textContent="Apply damping"}};
c0SlewApply.onclick=async()=>{if(selectorApplying.c0Slew)return;const selectedText=selectorPending.c0Slew??c0SlewRate.value;const selectedRate=Number(selectedText);selectorApplying.c0Slew=true;c0SlewApply.disabled=true;c0SlewApply.textContent="Applying…";try{const s=await post("/api/c0-slew",{rate_pct_per_s:selectedRate});const applied=Number(s.frequency_slew_pct_per_s);selectorPending.c0Slew=null;c0SlewRate.value=String(Math.round(applied));c0SlewNotice.textContent=`C0 slew set to ${applied.toFixed(0)} %/s. Now change the C0 range to measure.`;c0SlewNotice.className="notice"}catch(e){selectorPending.c0Slew=selectedText;c0SlewRate.value=selectedText;c0SlewNotice.textContent=`C0 slew update failed: ${e.message} · selection retained`;c0SlewNotice.className="notice warn"}finally{selectorApplying.c0Slew=false;c0SlewApply.disabled=false;c0SlewApply.textContent="Apply rate"}};
p0SlewApply.onclick=async()=>{if(selectorApplying.p0Slew)return;const selectedText=selectorPending.p0Slew??p0SlewRate.value;const selectedRate=Number(selectedText);selectorApplying.p0Slew=true;p0SlewApply.disabled=true;p0SlewApply.textContent="Applying…";try{const s=await post("/api/p0-slew",{rate_pct_per_s:selectedRate});const applied=Number(s.p0_slew_pct_per_s);selectorPending.p0Slew=null;p0SlewRate.value=String(Math.round(applied));p0SlewNotice.textContent=`P0 slew set to ${applied.toFixed(0)} %/s. Now change the P0 range to start a measurement.`;p0SlewNotice.className="notice"}catch(e){selectorPending.p0Slew=selectedText;p0SlewRate.value=selectedText;p0SlewNotice.textContent=`P0 slew update failed: ${e.message} · selection retained`;p0SlewNotice.className="notice warn"}finally{selectorApplying.p0Slew=false;p0SlewApply.disabled=false;p0SlewApply.textContent="Apply slew"}};

p1SlewApply.onclick=async()=>{if(selectorApplying.p1Slew)return;const selectedText=selectorPending.p1Slew??p1SlewRate.value;const selectedRate=Number(selectedText);selectorApplying.p1Slew=true;p1SlewApply.disabled=true;p1SlewApply.textContent="Applying…";try{const s=await post("/api/p1-slew",{rate_pct_per_s:selectedRate});const applied=Number(s.p1_slew_pct_per_s);selectorPending.p1Slew=null;p1SlewRate.value=String(Math.round(applied));p1SlewNotice.textContent=`P1 slew set to ${applied.toFixed(0)} %/s. Now change the P1 range to measure.`;p1SlewNotice.className="notice"}catch(e){selectorPending.p1Slew=selectedText;p1SlewRate.value=selectedText;p1SlewNotice.textContent=`P1 slew update failed: ${e.message} · selection retained`;p1SlewNotice.className="notice warn"}finally{selectorApplying.p1Slew=false;p1SlewApply.disabled=false;p1SlewApply.textContent="Apply rate"}};
p3SlewApply.onclick=async()=>{if(selectorApplying.p3Slew)return;const selectedText=selectorPending.p3Slew??p3SlewRate.value;const selectedRate=Number(selectedText);selectorApplying.p3Slew=true;p3SlewApply.disabled=true;p3SlewApply.textContent="Applying…";try{const s=await post("/api/p3-slew",{rate_pct_per_s:selectedRate});const applied=Number(s.p3_slew_pct_per_s);selectorPending.p3Slew=null;p3SlewRate.value=String(Math.round(applied));p3SlewNotice.textContent=`P3 slew set to ${applied.toFixed(0)} %/s. Now change the P3 range to measure.`;p3SlewNotice.className="notice"}catch(e){selectorPending.p3Slew=selectedText;p3SlewRate.value=selectedText;p3SlewNotice.textContent=`P3 slew update failed: ${e.message} · selection retained`;p3SlewNotice.className="notice warn"}finally{selectorApplying.p3Slew=false;p3SlewApply.disabled=false;p3SlewApply.textContent="Apply rate"}};
c0CaptureStart.onclick=async()=>{try{await post("/api/c0-capture/start");c0CaptureNotice.textContent="C0 capture started"}catch(e){c0CaptureNotice.textContent=`C0 capture failed: ${e.message}`}};
c0CaptureStop.onclick=async()=>{try{await post("/api/c0-capture/stop");c0CaptureNotice.textContent="C0 capture stopped"}catch(e){c0CaptureNotice.textContent=`Stop failed: ${e.message}`}};
p0CaptureStart.onclick=async()=>{p0CaptureStart.disabled=true;try{const r=await post("/api/p0-capture/start",{});p0CaptureNotice.textContent=r.p0_capture_status||"Capture started"}catch(e){p0CaptureNotice.textContent=`Capture failed: ${e.message}`}};
p0CaptureStop.onclick=async()=>{p0CaptureStop.disabled=true;try{const r=await post("/api/p0-capture/stop",{});p0CaptureNotice.textContent=r.p0_capture_status||"Capture stopped"}catch(e){p0CaptureNotice.textContent=`Stop failed: ${e.message}`}};
p1CaptureStart.onclick=async()=>{p1CaptureStart.disabled=true;try{const r=await post("/api/p1-capture/start",{});p1CaptureNotice.textContent=r.p1_capture_status||"P1 capture started"}catch(e){p1CaptureNotice.textContent=`P1 capture failed: ${e.message}`;p1CaptureStart.disabled=false}};
p1CaptureStop.onclick=async()=>{p1CaptureStop.disabled=true;try{const r=await post("/api/p1-capture/stop",{});p1CaptureNotice.textContent=r.p1_capture_status||"P1 capture stopped"}catch(e){p1CaptureNotice.textContent=`P1 stop failed: ${e.message}`;p1CaptureStop.disabled=false}};
function createRow(channel,d){const row=document.createElement("div");row.className="range-row";row.innerHTML=`<input class="enable" type="checkbox" title="Transmit ${d.axis}"><span class="axis-label">${d.label}</span><div class="range-stack"><div class="dual"><div class="track"></div><div class="fill"></div><input class="low" type="range" min="0" max="100"><input class="high" type="range" min="0" max="100"></div><div class="live-meter" title="Live ${d.axis} output"><div class="live-fill"></div></div></div><output class="range-value"></output><button class="trim minus">−</button><button class="trim plus">+</button>`;ranges.appendChild(row);const enable=row.querySelector(".enable"),low=row.querySelector(".low"),high=row.querySelector(".high"),fill=row.querySelector(".fill"),liveFill=row.querySelector(".live-fill"),out=row.querySelector("output");controls[channel]={enable,low,high,fill,liveFill,out,d};const render=()=>{let a=+low.value,b=+high.value;if(a>b){if(document.activeElement===low)b=a;else a=b;low.value=a;high.value=b}fill.style.left=a+"%";fill.style.right=(100-b)+"%";out.value=a+"–"+b};controls[channel].render=render;const begin=()=>{editing[channel]=true;activeChannel=channel};const move=()=>{begin();render()};const save=async()=>{if(rangePending[channel])return;rangePending[channel]=true;activeChannel=channel;render();try{const s=await post("/api/range",{channel,minimum:+low.value,maximum:+high.value});editing[channel]=false;rangePending[channel]=false;applyState(s);showNotice(`${d.label} range ${low.value}–${high.value}`)}catch(e){editing[channel]=false;rangePending[channel]=false;showNotice(`${d.label} range update failed`,true)}};low.onpointerdown=begin;high.onpointerdown=begin;low.oninput=move;high.oninput=move;low.onchange=save;high.onchange=save;enable.onchange=async()=>{activeChannel=channel;pending[channel]=true;enable.disabled=true;try{const s=await post(d.endpoint,{enabled:enable.checked});applyState(s);showNotice(`${d.label} ${enable.checked?"enabled":"disabled"}`)}catch(e){showNotice(`${d.label} control failed`,true)}finally{pending[channel]=false;enable.disabled=false}};const stepTrim=async(delta)=>{activeChannel=channel;try{applyState(await post("/api/trim",{channel,delta}))}catch(e){showNotice(`${d.label} trim failed`,true)}};const stopTrimHold=()=>{if(!trimHold)return;clearTimeout(trimHold.delay);clearInterval(trimHold.repeat);trimHold=null};const bindTrimHold=(button,delta)=>{button.addEventListener("pointerdown",e=>{if(e.button!==undefined&&e.button!==0)return;e.preventDefault();stopTrimHold();button.setPointerCapture?.(e.pointerId);stepTrim(delta);const hold={delay:null,repeat:null};trimHold=hold;hold.delay=setTimeout(()=>{if(trimHold!==hold)return;hold.repeat=setInterval(()=>{if(trimHold===hold)stepTrim(delta)},200)},400)});for(const eventName of ["pointerup","pointercancel","pointerleave","lostpointercapture"]){button.addEventListener(eventName,stopTrimHold)};button.addEventListener("contextmenu",e=>e.preventDefault())};bindTrimHold(row.querySelector(".minus"),-1);bindTrimHold(row.querySelector(".plus"),1);render()}
for(const [k,d] of Object.entries(definitions))createRow(k,d);
function livePercentFor(ch,s){if(ch==="volume")return Number(s.volume||0)*100;if(ch==="carrier_frequency")return Number(s.carrier_frequency_transmitted||0)*100;if(ch==="pulse_frequency")return Number(s.pulse_frequency_transmitted||0)*100;if(ch==="pulse_width")return Number(s.pulse_width_transmitted||0)*100;return Number(s.rise_time_transmitted||0)*100}let inputSourcePending=false;
sourceMfp.onchange=async()=>{if(!sourceMfp.checked||inputSourcePending)return;inputSourcePending=true;try{const r=await post("/api/input-source",{source:"mfp"});applyState(r.state);darlingInputReadout.textContent="MFP selected. Darling was stopped and returned to dry run."}catch(e){darlingInputReadout.textContent=e.message;sourceDarling.checked=true}finally{inputSourcePending=false}};
sourceDarling.onchange=async()=>{if(!sourceDarling.checked||inputSourcePending)return;inputSourcePending=true;try{const r=await post("/api/input-source",{source:"darling"});applyState(r.state);darlingInputReadout.textContent="Darling selected in dry-run mode. Start motion from the Darling page when ready."}catch(e){darlingInputReadout.textContent=e.message;sourceMfp.checked=true}finally{inputSourcePending=false}};
darlingDryRun.onclick=async()=>{try{const r=await post("/api/darling/output-mode",{mode:"dry_run"});applyState(r.state);darlingInputReadout.textContent="Darling dry run: Vector computes the preview but transmits neutral output."}catch(e){darlingInputReadout.textContent=e.message}};
darlingLive.onclick=async()=>{if(!confirm("Enable Darling live output to ReStim? Verify volume and hardware state first."))return;try{const r=await post("/api/darling/output-mode",{mode:"live",confirm:true});applyState(r.state);darlingInputReadout.textContent="Darling live output enabled. Motion still starts only from the Darling page."}catch(e){darlingInputReadout.textContent=e.message}};
function applyState(s){
if(!inputSourcePending){sourceMfp.checked=s.input_source!=="darling";sourceDarling.checked=s.input_source==="darling"}
const darlingSelected=s.input_source==="darling",darlingLiveMode=darlingSelected&&s.darling_output_mode==="live";
darlingDryRun.disabled=!darlingSelected||s.darling_output_mode==="dry_run";
darlingLive.disabled=!darlingSelected||darlingLiveMode||s.neutral_latched;
inputSourceState.textContent=darlingSelected?`Darling · ${darlingLiveMode?"LIVE":"DRY RUN"}`:"MFP · live path";
darlingInputReadout.textContent=darlingSelected?`Darling T0 ${Number(s.darling_received_position||0.5).toFixed(3)} · preview α/β ${Number(s.darling_preview_alpha||0.5).toFixed(3)} / ${Number(s.darling_preview_beta||0.5).toFixed(3)} · ${s.darling_running?"running":"stopped"} · ${darlingLiveMode?"transmitting":"neutral downstream"}`:"MFP is the active input. Darling remains isolated.";
for(const [ch,c] of Object.entries(controls)){if(!editing[ch]&&!rangePending[ch]){c.low.value=s[c.d.low];c.high.value=s[c.d.high];c.render?.()}if(!pending[ch])c.enable.checked=!!s[c.d.enabled];const pct=Math.max(0,Math.min(100,livePercentFor(ch,s)));c.liveFill.style.width=(s[c.d.enabled]?pct:0)+"%";c.liveFill.parentElement.title=`Live ${c.d.axis} output ${pct.toFixed(1)}%`;}if(!loggingPending){loggingEnabled.checked=!!s.logging_enabled;loggingState.textContent=s.logging_enabled?"On":"Off"}}
function updateReadout(s){const d=definitions[activeChannel];let target=null,live=null;if(activeChannel==="volume"){target=s.volume;live=s.volume}else if(activeChannel==="carrier_frequency"){target=s.carrier_frequency_target;live=s.carrier_frequency_transmitted}else if(activeChannel==="pulse_frequency"){target=s.pulse_frequency_target;live=s.pulse_frequency_transmitted}else if(activeChannel==="pulse_width"){target=s.pulse_width_target;live=s.pulse_width_transmitted}else{target=s.rise_time_target;live=s.rise_time_transmitted}activeReadout.textContent=`${d.axis}  Target ${(target*100).toFixed(0)}  Live ${(live*100).toFixed(0)}`}
function setDiag(box,value,enabled,text){box.classList.toggle("disabled",!enabled);value.textContent=enabled?text:"Disabled"}
function setDot(dot,base,active=false){dot.className="dot "+base+(active?" active":"")}
function derivedStatus(s){if(s.neutral_latched)return"Hard Neutral — output latched";if(!s.restim_connected)return"ReStim disconnected — retrying…";if(s.input_source==="darling")return s.darling_output_mode==="live"?(s.darling_running?"Running from Darling":"Darling selected — stopped"):"Darling dry run";if(!s.mfp_connected)return"Ready — waiting for MFP";if(s.mfp_commands<=0)return"Ready — waiting for script playback";return"Running"}
document.querySelectorAll(".history-action").forEach(button=>{
  button.onclick=async()=>{
    try{
      const r=await post("/api/session/action",{action:button.dataset.action});
      applyState(r.state);
      textureNotice.textContent=r.summary;
      textureNotice.className="notice";
    }catch(e){
      textureNotice.textContent=`Session action failed: ${e.message}`;
      textureNotice.className="notice warn";
    }
  };
});
document.querySelectorAll(".volume-scene").forEach(button=>{
  button.onclick=async()=>{
    try{
      const r=await post("/api/volume/action",{action:button.dataset.action});
      applyState(r.state);
      textureNotice.textContent=r.summary;
      textureNotice.className="notice";
    }catch(e){
      textureNotice.textContent=`Volume action failed: ${e.message}`;
      textureNotice.className="notice warn";
    }
  };
});
document.querySelectorAll(".texture-scene").forEach(button=>button.onclick=async()=>{button.disabled=true;try{const r=await post("/api/texture/scene",{scene:button.dataset.scene});applyState(r.state);textureNotice.textContent=`Applied ${button.textContent}: ${r.summary}. Volume unchanged.`;textureNotice.className="notice"}catch(e){textureNotice.textContent=`Texture scene rejected: ${e.message}`;textureNotice.className="notice warn"}finally{button.disabled=false}});
textureBaselineCapture.onclick=async()=>{try{const r=await post("/api/texture/baseline/capture");textureNotice.textContent="Session texture baseline captured.";textureNotice.className="notice"}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};
textureHold.onclick=async()=>{try{const r=await post("/api/texture/hold");textureNotice.textContent="Holding current texture ranges; script variation continues within them.";textureNotice.className="notice"}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};
textureReturn.onclick=async()=>{try{const r=await post("/api/texture/baseline/restore");applyState(r.state);textureNotice.textContent="Returned to captured session texture baseline. Volume unchanged.";textureNotice.className="notice"}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};
restore.onclick=async()=>{applyState(await post("/api/restore-defaults"));showNotice("Startup ranges restored")};neutral.onclick=()=>post("/api/neutral");resume.onclick=()=>post("/api/resume");const cancelExit=()=>{if(exitHold){clearTimeout(exitHold);exitHold=null}safeExit.classList.remove("arming");safeExit.textContent="Hold to exit safely"};safeExit.addEventListener("pointerdown",e=>{if(e.button!==undefined&&e.button!==0)return;e.preventDefault();cancelExit();safeExit.classList.add("arming");safeExit.textContent="Keep holding…";exitHold=setTimeout(async()=>{exitHold=null;safeExit.textContent="Neutralising…";safeExit.disabled=true;try{await post("/api/safe-exit");document.body.innerHTML=`<main><div class="panel" style="margin-top:30px;text-align:center"><h1>ReStim Vector closed safely</h1><p>Hard Neutral was sent and the program is shutting down.</p><p>You may close this tab.</p></div></main>`;setTimeout(()=>window.close(),700)}catch(e){safeExit.disabled=false;cancelExit();showNotice("Safe exit failed",true)}},1000)});["pointerup","pointercancel","pointerleave"].forEach(n=>safeExit.addEventListener(n,cancelExit));window.addEventListener("blur",cancelExit);invertInput.onchange=async()=>{const s=await post("/api/invert-input",{enabled:invertInput.checked});applyState(s)};loggingEnabled.onchange=async()=>{loggingPending=true;loggingEnabled.disabled=true;try{const s=await post("/api/logging",{enabled:loggingEnabled.checked});loggingPending=false;applyState(s);showNotice(`Logging ${s.logging_enabled?"enabled":"disabled"}`)}catch(e){loggingPending=false;showNotice("Logging control failed",true)}finally{loggingEnabled.disabled=false}};

function showCompanionNotice(text,warn=false){companionNotice.textContent=text;companionNotice.className="notice"+(warn?" warn":"")}
function applyCompanionState(c){const v=c.volume||{};companionConnection.textContent=c.vector_connected?"Vector local API connected":"Vector API unavailable";companionState.textContent=`Current ceiling ${Number(v.companion_ceiling_percent||0).toFixed(1)}% · Target ${Number(v.companion_target_percent||0).toFixed(1)}% · Live V0 ${Number(v.live_percent||0).toFixed(1)}%${v.transition_active?" · Transitioning":""}`;const progress=Math.max(0,Math.min(100,Number(v.transition_progress_percent||0)));companionProgress.style.width=`${progress}%`;companionProgressTrack.setAttribute("aria-valuenow",String(progress));companionProgressLabel.textContent=v.transition_active?`Transition progress — ${progress.toFixed(0)}%`:`Transition complete — ${progress.toFixed(0)}%`;companionTarget.min=v.operator_min_percent??0;companionTarget.max=v.operator_max_percent??100;companionApply.disabled=!!c.hard_neutral;companionBaseline.disabled=!!c.hard_neutral;companionNeutral.disabled=!!c.hard_neutral;companionMeta.textContent=c.last_companion_action?`Last command: ${c.last_companion_action} · ${c.last_companion_action_at||""}`:"Last command: none";const entries=c.companion_action_log||[];companionLog.innerHTML=entries.slice().reverse().map(e=>`<div>${e.timestamp||""} — ${e.action||""}</div>`).join("")}
companionApply.onclick=async()=>{try{const target=Number(companionTarget.value),seconds=Number(companionSeconds.value);const r=await post("/api/companion/volume-target",{target_percent:target,transition_seconds:seconds});showCompanionNotice(`Accepted: ceiling ${r.accepted_target_percent.toFixed(1)}% over ${r.transition_seconds.toFixed(1)} seconds`)}catch(e){showCompanionNotice(`Companion request rejected: ${e.message}`,true)}};
companionBaseline.onclick=async()=>{try{const c=await(await fetch("/api/companion/state",{cache:"no-store"})).json();const max=Number(c.volume.operator_max_percent);companionTarget.value=max;const seconds=Number(companionSeconds.value);const r=await post("/api/companion/volume-target",{target_percent:max,transition_seconds:seconds});showCompanionNotice(`Returning companion ceiling to operator maximum ${max.toFixed(1)}%`)}catch(e){showCompanionNotice(`Baseline request rejected: ${e.message}`,true)}};
companionNeutral.onclick=async()=>{try{await post("/api/companion/hard-neutral");showCompanionNotice("Companion Hard Neutral latched — use the main Resume control locally",true)}catch(e){showCompanionNotice(`Hard Neutral request failed: ${e.message}`,true)}};
document.getElementById("directorInterpret").onclick=async()=>{directorExecute.disabled=true;directorAction=null;try{const r=await post("/api/companion/interpret",{text:directorText.value});directorAction=r.action;directorPreview.textContent=`Proposed action: ${directorAction.summary} Nothing has been executed.`;directorPreview.className="director-preview";directorExecute.disabled=false}catch(e){directorPreview.textContent=`Not understood: ${e.message}`;directorPreview.className="director-preview warn"}};
directorExecute.onclick=async()=>{if(!directorAction)return;try{if(directorAction.kind==="hard_neutral"){await post("/api/companion/hard-neutral")}else if(directorAction.kind==="volume_target"){await post("/api/companion/volume-target",{target_percent:directorAction.target_percent,transition_seconds:directorAction.transition_seconds})}else{throw new Error("Unsupported approved action")}showCompanionNotice(`Text director executed: ${directorAction.summary}`);directorPreview.textContent=`Executed: ${directorAction.summary}`;directorExecute.disabled=true;directorAction=null}catch(e){directorPreview.textContent=`Execution rejected: ${e.message}`;directorPreview.className="director-preview warn"}};
document.getElementById("directorClear").onclick=()=>{directorText.value="";directorAction=null;directorExecute.disabled=true;directorPreview.textContent="No instruction interpreted yet.";directorPreview.className="director-preview"};
directorText.addEventListener("keydown",e=>{if(e.key==="Enter")document.getElementById("directorInterpret").click()});

let proposalAction=null;
proposalValidate.onclick=async()=>{proposalExecute.disabled=true;proposalAction=null;try{let payload;try{payload=JSON.parse(proposalJson.value)}catch(_){throw new Error("Enter valid JSON")};const r=await post("/api/companion/proposal/validate",payload);proposalAction=r.action;proposalPreview.textContent=`Validated proposal: ${proposalAction.summary} Nothing has been executed.`;proposalPreview.className="director-preview";proposalExecute.disabled=false}catch(e){proposalPreview.textContent=`Proposal rejected: ${e.message}`;proposalPreview.className="director-preview warn"}};
proposalExecute.onclick=async()=>{if(!proposalAction)return;try{if(proposalAction.kind==="hard_neutral"){await post("/api/companion/hard-neutral")}else if(proposalAction.kind==="volume_target"){await post("/api/companion/volume-target",{target_percent:proposalAction.target_percent,transition_seconds:proposalAction.transition_seconds})}else{throw new Error("Unsupported validated action")}showCompanionNotice(`AI-shaped proposal executed: ${proposalAction.summary}`);proposalPreview.textContent=`Executed: ${proposalAction.summary}`;proposalExecute.disabled=true;proposalAction=null}catch(e){proposalPreview.textContent=`Execution rejected: ${e.message}`;proposalPreview.className="director-preview warn"}};
let aiAction=null;
let aiRequestInFlight=false;
async function refreshAIStatus(){try{const r=await(await fetch("/api/companion/ai/status",{cache:"no-store"})).json();aiConnection.textContent=r.connected?`OpenAI ready · ${r.model}`:"OPENAI_API_KEY unavailable";if(!aiRequestInFlight)aiPropose.disabled=!r.connected}catch(e){aiConnection.textContent="AI adapter unavailable";if(!aiRequestInFlight)aiPropose.disabled=true}}
aiPropose.onclick=async()=>{if(aiRequestInFlight)return;aiRequestInFlight=true;aiExecute.disabled=true;aiAction=null;aiPropose.disabled=true;aiPropose.textContent="Asking…";aiPreview.textContent="Asking Gwendolyn for one bounded proposal…";aiPreview.className="director-preview";try{const r=await post("/api/companion/ai/propose",{text:aiText.value});const timing=`${Number(r.latency_ms||0).toFixed(0)} ms${r.retry_count?` · retried ${r.retry_count}×`:""}`;if(!r.proposal_available){aiPreview.textContent=`Clarification required (${r.model} · ${timing}): ${r.clarification}`;aiPreview.className="director-preview warn";return}aiAction=r.action;aiPreview.textContent=`AI proposal (${r.model} · ${timing}): ${aiAction.summary} Nothing has been executed.`;aiPreview.className="director-preview";aiExecute.disabled=false}catch(e){aiPreview.textContent=`AI proposal failed: ${e.message} No action was taken.`;aiPreview.className="director-preview warn"}finally{aiRequestInFlight=false;aiPropose.textContent="Ask Gwendolyn";refreshAIStatus()}};
aiExecute.onclick=async()=>{if(!aiAction)return;try{if(aiAction.kind==="hard_neutral"){await post("/api/companion/hard-neutral")}else if(aiAction.kind==="volume_target"){await post("/api/companion/volume-target",{target_percent:aiAction.target_percent,transition_seconds:aiAction.transition_seconds})}else{throw new Error("Unsupported validated AI action")}showCompanionNotice(`Live AI proposal executed: ${aiAction.summary}`);aiPreview.textContent=`Executed: ${aiAction.summary}`;aiExecute.disabled=true;aiAction=null}catch(e){aiPreview.textContent=`Execution rejected: ${e.message}`;aiPreview.className="director-preview warn"}};
aiClear.onclick=()=>{aiText.value="";aiAction=null;aiExecute.disabled=true;aiPreview.textContent="No live AI proposal requested yet.";aiPreview.className="director-preview"};
let voiceStream=null,voiceRecorder=null,voiceChunks=[],voiceStartedAt=0,voiceTimer=null,voiceBusy=false;
function setVoiceStatus(text,warn=false){voiceStatus.textContent=text;voiceStatus.className="voice-status"+(warn?" warn":"")}
function stopVoiceTimer(){if(voiceTimer){clearInterval(voiceTimer);voiceTimer=null}}
async function uploadVoice(blob){voiceBusy=true;voiceHold.disabled=true;voiceHold.textContent="Transcribing…";setVoiceStatus("Transcribing speech…");try{const form=new FormData();form.append("audio",blob,"gwendolyn.webm");const r=await fetch("/api/companion/ai/transcribe",{method:"POST",body:form});const text=await r.text();let data={};try{data=JSON.parse(text)}catch(_){throw new Error(text||"Transcription failed")}if(!r.ok)throw new Error(data.detail||data.error||text);aiText.value=data.text||"";aiText.focus();setVoiceStatus(`Transcript ready · ${Number(data.latency_ms||0).toFixed(0)} ms · review before asking`);aiPreview.textContent="Voice transcript inserted. Review or edit it, then press Ask Gwendolyn.";aiPreview.className="director-preview"}catch(e){setVoiceStatus(`Transcription failed: ${e.message}`,true)}finally{voiceBusy=false;voiceHold.disabled=false;voiceHold.textContent="Hold to speak"}}
async function beginVoice(e){if(voiceBusy||voiceRecorder)return;if(e?.button!==undefined&&e.button!==0)return;e?.preventDefault?.();if(!navigator.mediaDevices?.getUserMedia||typeof MediaRecorder==="undefined"){setVoiceStatus("Microphone recording is not supported by this browser",true);return}try{voiceStream=await navigator.mediaDevices.getUserMedia({audio:true});voiceChunks=[];const choices=["audio/webm;codecs=opus","audio/webm","audio/ogg;codecs=opus"];const mime=choices.find(x=>MediaRecorder.isTypeSupported?.(x))||"";voiceRecorder=new MediaRecorder(voiceStream,mime?{mimeType:mime}:undefined);voiceRecorder.ondataavailable=ev=>{if(ev.data&&ev.data.size)voiceChunks.push(ev.data)};voiceRecorder.onstop=()=>{stopVoiceTimer();voiceHold.classList.remove("recording");const type=voiceRecorder?.mimeType||"audio/webm";voiceRecorder=null;voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;const blob=new Blob(voiceChunks,{type});voiceChunks=[];if(blob.size<500){setVoiceStatus("No usable speech was recorded",true);voiceHold.textContent="Hold to speak";return}uploadVoice(blob)};voiceStartedAt=performance.now();voiceRecorder.start(200);voiceHold.classList.add("recording");voiceHold.textContent="Release to transcribe";setVoiceStatus("Recording · 0.0 s");voiceTimer=setInterval(()=>{const seconds=(performance.now()-voiceStartedAt)/1000;setVoiceStatus(`Recording · ${seconds.toFixed(1)} s`);if(seconds>=30)endVoice()},100)}catch(e){voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;setVoiceStatus(e.name==="NotAllowedError"?"Microphone permission denied":`Microphone error: ${e.message}`,true)}}
function endVoice(){if(!voiceRecorder)return;try{if(voiceRecorder.state!=="inactive")voiceRecorder.stop()}catch(_){}stopVoiceTimer()}
voiceHold.addEventListener("pointerdown",beginVoice);["pointerup","pointercancel","pointerleave","lostpointercapture"].forEach(n=>voiceHold.addEventListener(n,endVoice));voiceHold.addEventListener("contextmenu",e=>e.preventDefault());

aiText.addEventListener("keydown",e=>{if(e.key==="Enter"&&!aiPropose.disabled)aiPropose.click()});
async function refreshCompanion(){try{applyCompanionState(await(await fetch("/api/companion/state",{cache:"no-store"})).json())}catch(e){companionConnection.textContent="Companion API unavailable"}}

async function refresh(){try{const s=await(await fetch("/api/status",{cache:"no-store"})).json();applyState(s);const now=Date.now();if(s.mfp_commands!==lastCommandCount){lastCommandCount=s.mfp_commands;lastCommandChange=now}const mfpActive=s.mfp_connected&&now-lastCommandChange<1200;const sourceActive=s.input_source==="darling"?!!s.darling_running:(s.mfp_connected&&s.mfp_commands>0);const outputActive=s.restim_connected&&sourceActive&&!s.neutral_latched&&(s.input_source!=="darling"||s.darling_output_mode==="live");invertInput.checked=s.invert_input;orientationState.textContent=s.invert_input?"Inverted input":"Normal input";setDot(mfpDot,s.mfp_connected?"connected":"bad",mfpActive);setDot(restimDot,s.restim_connected?"connected":"bad",outputActive);setDot(outputDot,s.neutral_latched?"neutral":(outputActive?"live":"connected"),outputActive);setDot(aiDot,s.gwendolyn_live_active?"live":"connected",!!s.gwendolyn_live_active);outputState.textContent=s.neutral_latched?"Neutral":(outputActive?"Live":"Ready");resume.disabled=!s.neutral_latched;neutral.disabled=!!s.neutral_latched;commands.textContent=s.mfp_commands;l0.textContent=s.l0.toFixed(3);ab.textContent=s.alpha.toFixed(3)+" / "+s.beta.toFixed(3);setDiag(diagV0,v0,s.live_volume_enabled,s.volume.toFixed(3));setDiag(diagC0,c0status,s.live_c0_enabled,`${(s.carrier_frequency_target*100).toFixed(0)} → ${(s.carrier_frequency_transmitted*100).toFixed(0)}`);if(selectorPending.c0Slew===null&&!selectorApplying.c0Slew&&document.activeElement!==c0SlewRate){c0SlewRate.value=String(Math.round(Number(s.frequency_slew_pct_per_s||100)))}c0diagStatus.textContent=s.c0_diag_status||"Idle";c0diagValues.textContent=`${Number(s.c0_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.c0_diag_requested_pct||0).toFixed(1)} → ${Number(s.c0_diag_sent_pct||0).toFixed(1)}%`;c0diagTimes.textContent=`${s.c0_diag_first_change_ms?Number(s.c0_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.c0_diag_time_to_target_ms?Number(s.c0_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;c0diagRate.textContent=s.c0_diag_effective_rate_pct_per_s?`${Number(s.c0_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.frequency_slew_pct_per_s||0).toFixed(1)} %/s`;c0CaptureNotice.textContent=s.c0_capture_status||"Idle";c0CaptureCount.textContent=String(s.c0_capture_sample_count||0);c0CaptureSpan.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_raw_min_pct).toFixed(1)}–${Number(s.c0_capture_raw_max_pct).toFixed(1)} / ${Number(s.c0_capture_sent_min_pct).toFixed(1)}–${Number(s.c0_capture_sent_max_pct).toFixed(1)}%`:"—";c0CaptureMaxError.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_max_error_pct).toFixed(2)}%`:"—";c0CaptureRmse.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.c0_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";c0CaptureStart.disabled=!!s.c0_capture_active;c0CaptureStop.disabled=!s.c0_capture_active;setDiag(diagP0,p0status,s.live_p0_enabled,`${(s.pulse_frequency_target*100).toFixed(0)} → ${(s.pulse_frequency_transmitted*100).toFixed(0)}`);if(selectorPending.p0Slew===null&&!selectorApplying.p0Slew&&document.activeElement!==p0SlewRate){const configured=Number(s.p0_slew_pct_per_s||100);p0SlewRate.value=String(Math.round(configured))}p0diagStatus.textContent=s.p0_diag_status||"Idle";p0diagValues.textContent=`${Number(s.p0_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p0_diag_requested_pct||0).toFixed(1)} → ${Number(s.p0_diag_sent_pct||0).toFixed(1)}%`;p0diagTimes.textContent=`${s.p0_diag_first_change_ms?Number(s.p0_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p0_diag_time_to_target_ms?Number(s.p0_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p0diagRate.textContent=s.p0_diag_effective_rate_pct_per_s?`${Number(s.p0_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p0_slew_pct_per_s||0).toFixed(1)} %/s`;p0CaptureNotice.textContent=s.p0_capture_status||"Idle";p0CaptureCount.textContent=String(s.p0_capture_sample_count||0);p0CaptureSpan.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_raw_min_pct).toFixed(1)}–${Number(s.p0_capture_raw_max_pct).toFixed(1)} / ${Number(s.p0_capture_sent_min_pct).toFixed(1)}–${Number(s.p0_capture_sent_max_pct).toFixed(1)}%`:"—";p0CaptureMaxError.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_max_error_pct).toFixed(2)}%`:"—";p0CaptureRmse.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.p0_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";if(selectorPending.p0Release===null&&!selectorApplying.p0Release&&document.activeElement!==p0Release){p0Release.value=Number(s.p0_release_s||0.1).toFixed(2)};p0CaptureStart.disabled=!!s.p0_capture_active;p0CaptureStop.disabled=!s.p0_capture_active;if(selectorPending.p1Slew===null&&!selectorApplying.p1Slew&&document.activeElement!==p1SlewRate){p1SlewRate.value=String(Math.round(Number(s.p1_slew_pct_per_s||100)))}p1diagStatus.textContent=s.p1_diag_status||"Idle";p1diagValues.textContent=`${Number(s.p1_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p1_diag_requested_pct||0).toFixed(1)} → ${Number(s.p1_diag_sent_pct||0).toFixed(1)}%`;p1diagTimes.textContent=`${s.p1_diag_first_change_ms?Number(s.p1_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p1_diag_time_to_target_ms?Number(s.p1_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p1diagRate.textContent=s.p1_diag_effective_rate_pct_per_s?`${Number(s.p1_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p1_slew_pct_per_s||0).toFixed(1)} %/s`;p1CaptureNotice.textContent=s.p1_capture_status||"Idle";p1CaptureCount.textContent=String(s.p1_capture_sample_count||0);p1CaptureSpan.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_raw_min_pct).toFixed(1)}–${Number(s.p1_capture_raw_max_pct).toFixed(1)} / ${Number(s.p1_capture_sent_min_pct).toFixed(1)}–${Number(s.p1_capture_sent_max_pct).toFixed(1)}%`:"—";p1CaptureMaxError.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_max_error_pct).toFixed(2)}%`:"—";p1CaptureRmse.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.p1_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";p1CaptureStart.disabled=!!s.p1_capture_active;p1CaptureStop.disabled=!s.p1_capture_active;setDiag(diagP1,p1status,s.live_p1_enabled,`${(s.pulse_width_target*100).toFixed(0)} → ${(s.pulse_width_transmitted*100).toFixed(0)}`);if(selectorPending.p3Slew===null&&!selectorApplying.p3Slew&&document.activeElement!==p3SlewRate){p3SlewRate.value=String(Math.round(Number(s.p3_slew_pct_per_s||100)))}p3diagStatus.textContent=s.p3_diag_status||"Idle";p3diagValues.textContent=`${Number(s.p3_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p3_diag_requested_pct||0).toFixed(1)} → ${Number(s.p3_diag_sent_pct||0).toFixed(1)}%`;p3diagTimes.textContent=`${s.p3_diag_first_change_ms?Number(s.p3_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p3_diag_time_to_target_ms?Number(s.p3_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p3diagRate.textContent=s.p3_diag_effective_rate_pct_per_s?`${Number(s.p3_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p3_slew_pct_per_s||0).toFixed(1)} %/s`;setDiag(diagP3,p3status,s.live_p3_enabled,`${(s.rise_time_target*100).toFixed(0)} → ${(s.rise_time_transmitted*100).toFixed(0)}`);setDiag(diagVDrive,vdrive,s.live_volume_enabled,s.volume_drive_raw.toFixed(3)+" / "+s.volume_drive_damped.toFixed(3));statusMessage.textContent=derivedStatus(s);updateReadout(s)}catch(e){statusMessage.textContent="Control panel connection lost";setDot(mfpDot,"bad");setDot(restimDot,"bad");setDot(outputDot,"bad")}}
setInterval(refresh,250);setInterval(refreshCompanion,250);setInterval(refreshAIStatus,5000);refresh();refreshCompanion();refreshAIStatus();document.addEventListener("keydown",e=>{if(e.key.toLowerCase()==="n")post("/api/neutral");if(e.key.toLowerCase()==="r"&&!resume.disabled)post("/api/resume")});window.addEventListener("blur",()=>{if(trimHold){clearTimeout(trimHold.delay);clearInterval(trimHold.repeat);trimHold=null}});
</script></main></body></html>"""


def shift_channel_range(state, channel: str, delta: int) -> tuple[int, int]:
    """Shift a channel range without changing width, clamped to 0..100."""
    if channel not in CHANNELS:
        raise KeyError(f"unknown channel: {channel}")
    delta = max(-5, min(5, int(delta)))
    low = getattr(state, f"{channel}_min_pct")
    high = getattr(state, f"{channel}_max_pct")
    width = high - low
    new_low = max(0, min(100 - width, low + delta))
    new_high = new_low + width
    return set_channel_range(state, channel, new_low, new_high)



@dataclass
class DarlingState:
    mode: str = "idle"
    position: float = 0.5
    velocity: float = 0.0
    acceleration: float = 0.0
    requested_position: float = 0.5
    min_position: float = 0.0
    max_position: float = 1.0
    max_speed: float = 20.0
    max_acceleration: float = 600.0
    hold_position: float = 0.5
    sweep_low: float = 0.2
    sweep_high: float = 0.8
    sweep_direction: int = 1
    sine_centre: float = 0.5
    sine_amplitude: float = 0.4
    requested_sine_amplitude: float = 0.4
    applied_sine_amplitude: float = 0.4
    sine_frequency_hz: float = 1.0
    sine_phase_deg: float = 0.0
    sine_started_at: float = 0.0
    triangle_centre: float = 0.5
    triangle_amplitude: float = 0.4
    requested_triangle_amplitude: float = 0.4
    applied_triangle_amplitude: float = 0.4
    triangle_frequency_hz: float = 1.0
    triangle_phase_deg: float = 0.0
    triangle_started_at: float = 0.0
    triangle_peak_speed: float = 0.0
    triangle_accel_time: float = 0.0
    triangle_cruise_time: float = 0.0
    required_peak_speed: float = 0.0
    required_peak_acceleration: float = 0.0
    applied_peak_speed: float = 0.0
    applied_peak_acceleration: float = 0.0
    limiting_factor: str = "none"
    reshaped: bool = False
    feasible: bool = True
    running: bool = False
    last_update: float = 0.0
    sample_count: int = 0
    status_text: str = "Offline planner ready"
    validation_error: str = ""
    output_connected: bool = False
    active_waveform_preset: str = "triangle"
    active_position_preset: str = "full"
    active_intensity_preset: str = "steady"
    active_tempo_preset: str = "current"
    tempo_current_pct: float = 100.0
    tempo_target_pct: float = 100.0
    tempo_max_pct: float = 1000.0
    intensity_current_pct: float = 72.0
    intensity_target_pct: float = 72.0
    control_ramp_seconds: float = 3.0
    tempo_slew_pct_per_s: float = 0.0
    intensity_slew_pct_per_s: float = 0.0
    motion_phase_cycles: float = 0.0
    tempo_stopped_at_endpoint: bool = False
    tempo_perception_zone: str = "Motion"
    preset_status: str = "Triangle · Full · 100% tempo · 72% intensity"
    motion_drive_proxy: float = 1.0
    full_range_drive_proxy: float = 1.0
    volume_equalisation_target: float = 1.0
    transition_speed_limit: float = 0.35
    transition_acceleration_limit: float = 1.50
    transition_active_speed_limit: float = 0.35
    transition_active_acceleration_limit: float = 1.50
    transition_distance: float = 0.0
    pending_preset: dict = field(default_factory=dict)
    preset_history: list[dict] = field(default_factory=list)
    preset_baseline: dict = field(default_factory=lambda: {
        "waveform": "triangle", "position": "full", "tempo": "current", "intensity": "steady"
    })
    preset_baseline_captured: bool = False

    def public_dict(self) -> dict:
        return asdict(self)


class DarlingMotionEngine:
    """Deterministic T0 planner for Darling Step 11."""

    def __init__(self) -> None:
        self.state = DarlingState()
        self._history: list[dict] = []

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    @staticmethod
    def _slew(current: float, target: float, dt: float, rate_per_second: float) -> float:
        step = max(0.0, rate_per_second) * max(0.0, dt)
        if target > current:
            return min(target, current + step)
        return max(target, current - step)

    @staticmethod
    def _position_spec(position: str) -> tuple[float, float]:
        specs = {
            "full": (0.50, 0.45),
            "base": (0.25, 0.22),
            "more_base": (0.125, 0.105),
            "top": (0.75, 0.22),
            "more_top": (0.875, 0.105),
        }
        try:
            return specs[str(position).lower()]
        except KeyError as exc:
            raise ValueError("Position preset must be full, base, more_base, top, or more_top") from exc

    @classmethod
    def maximum_frequency_for(cls, waveform: str, amplitude: float, max_speed: float, max_acceleration: float) -> float:
        amplitude = max(0.0, float(amplitude))
        if amplitude <= 1e-12:
            return 10.0
        if str(waveform).lower() == "sine":
            speed_limit = float(max_speed) / (2.0 * math.pi * amplitude)
            accel_limit = math.sqrt(float(max_acceleration) / amplitude) / (2.0 * math.pi)
            return max(0.0, min(10.0, speed_limit, accel_limit))
        if str(waveform).lower() != "triangle":
            raise ValueError("Waveform preset must be sine or triangle")
        lo, hi = 0.0, 10.0
        required_distance = 2.0 * amplitude
        for _ in range(60):
            mid = (lo + hi) / 2.0
            if mid <= 0.0 or cls.triangle_distance_capacity(mid, max_speed, max_acceleration) >= required_distance:
                lo = mid
            else:
                hi = mid
        return lo

    def _refresh_continuous_parameters(self) -> None:
        s = self.state
        centre, amplitude_cap = self._position_spec(s.active_position_preset)
        amplitude = amplitude_cap * self._clamp(s.intensity_current_pct / 100.0, 0.0, 1.0)
        max_frequency = self.maximum_frequency_for(
            s.active_waveform_preset, amplitude, s.max_speed, s.max_acceleration
        )
        s.tempo_max_pct = max_frequency * 100.0
        s.tempo_target_pct = self._clamp(s.tempo_target_pct, 0.0, s.tempo_max_pct)
        s.tempo_current_pct = self._clamp(s.tempo_current_pct, 0.0, s.tempo_max_pct)
        frequency = s.tempo_current_pct / 100.0
        if frequency < 2.5:
            s.tempo_perception_zone = "Motion"
        elif frequency < 3.5:
            s.tempo_perception_zone = "Crossover"
        else:
            s.tempo_perception_zone = "Intensity"
        if s.active_waveform_preset == "sine":
            s.sine_centre = centre
            s.requested_sine_amplitude = amplitude
            applied, limiting = self.feasible_sine_amplitude(
                amplitude, centre, max(frequency, 1e-9), s.max_speed, s.max_acceleration
            )
            s.applied_sine_amplitude = applied
            s.sine_amplitude = applied
            s.sine_frequency_hz = frequency
            s.limiting_factor = limiting
            s.reshaped = applied < amplitude - 1e-12
        else:
            s.triangle_centre = centre
            s.requested_triangle_amplitude = amplitude
            applied, limiting = self.feasible_triangle_amplitude(
                amplitude, centre, max(frequency, 1e-9), s.max_speed, s.max_acceleration
            )
            s.applied_triangle_amplitude = applied
            s.triangle_amplitude = applied
            s.triangle_frequency_hz = frequency
            s.triangle_peak_speed, s.triangle_accel_time, s.triangle_cruise_time = self.triangle_profile_parameters(
                applied, max(frequency, 1e-9), s.max_speed, s.max_acceleration
            )
            s.limiting_factor = limiting
            s.reshaped = applied < amplitude - 1e-12
        drive_multiplier = 2.0 * math.pi if s.active_waveform_preset == "sine" else 4.0
        s.motion_drive_proxy = max(1e-9, drive_multiplier * amplitude * frequency)
        full_amplitude = 0.45 * self._clamp(s.intensity_current_pct / 100.0, 0.0, 1.0)
        s.full_range_drive_proxy = max(1e-9, drive_multiplier * full_amplitude * frequency)
        s.volume_equalisation_target = max(0.55, min(1.85, s.full_range_drive_proxy / s.motion_drive_proxy))
        s.preset_status = (
            f"{s.active_waveform_preset.title()} · {s.active_position_preset.title()} · "
            f"{s.tempo_current_pct:.0f}%→{s.tempo_target_pct:.0f}% tempo · "
            f"{s.intensity_current_pct:.0f}%→{s.intensity_target_pct:.0f}% intensity"
        )

    def adjust_tempo(self, delta_pct: float) -> float:
        s = self.state
        self.update()
        _, amplitude_cap = self._position_spec(s.active_position_preset)
        target_amplitude = amplitude_cap * self._clamp(s.intensity_target_pct / 100.0, 0.0, 1.0)
        s.tempo_max_pct = self.maximum_frequency_for(
            s.active_waveform_preset, target_amplitude, s.max_speed, s.max_acceleration
        ) * 100.0
        s.tempo_target_pct = self._clamp(s.tempo_target_pct + float(delta_pct), 0.0, s.tempo_max_pct)
        s.tempo_slew_pct_per_s = abs(s.tempo_target_pct - s.tempo_current_pct) / max(0.01, s.control_ramp_seconds)
        if s.tempo_target_pct > 0.0 and s.mode == "tempo_paused":
            centre, amplitude_cap = self._position_spec(s.active_position_preset)
            amplitude = amplitude_cap * s.intensity_current_pct / 100.0
            high = centre + amplitude
            at_high = abs(s.position - high) <= abs(s.position - (centre - amplitude))
            s.motion_phase_cycles = (0.25 if at_high else 0.75) if s.active_waveform_preset == "sine" else (0.5 if at_high else 0.0)
            s.mode = s.active_waveform_preset
            s.running = True
            s.last_update = time.perf_counter()
            s.tempo_stopped_at_endpoint = False
        s.status_text = f"Tempo target {s.tempo_target_pct:.0f}% — ramping smoothly"
        return s.tempo_target_pct

    def adjust_tempo_relative(self, direction: int, strength: str = "normal") -> float:
        """Perceptual tempo control: fine near baseline, proportional at high tempo."""
        s = self.state
        self.update()
        direction = 1 if int(direction) >= 0 else -1
        strength = str(strength).lower()
        target = max(0.0, s.tempo_target_pct)
        if strength == "much":
            step = max(75.0, target * 0.75)
            ramp_seconds = 1.75
        else:
            step = max(20.0, target * 0.25)
            ramp_seconds = 2.5
        if direction < 0:
            step = max(20.0 if strength != "much" else 75.0, target * (0.20 if strength != "much" else 0.50))
        _, amplitude_cap = self._position_spec(s.active_position_preset)
        target_amplitude = amplitude_cap * self._clamp(s.intensity_target_pct / 100.0, 0.0, 1.0)
        s.tempo_max_pct = self.maximum_frequency_for(
            s.active_waveform_preset, target_amplitude, s.max_speed, s.max_acceleration
        ) * 100.0
        s.tempo_target_pct = self._clamp(target + direction * step, 0.0, s.tempo_max_pct)
        s.tempo_slew_pct_per_s = abs(s.tempo_target_pct - s.tempo_current_pct) / max(0.01, ramp_seconds)
        if s.tempo_target_pct > 0.0 and s.mode == "tempo_paused":
            centre, amplitude_cap = self._position_spec(s.active_position_preset)
            amplitude = amplitude_cap * s.intensity_current_pct / 100.0
            high = centre + amplitude
            at_high = abs(s.position - high) <= abs(s.position - (centre - amplitude))
            s.motion_phase_cycles = (0.25 if at_high else 0.75) if s.active_waveform_preset == "sine" else (0.5 if at_high else 0.0)
            s.mode = s.active_waveform_preset
            s.running = True
            s.last_update = time.perf_counter()
            s.tempo_stopped_at_endpoint = False
        label = "Much faster" if direction > 0 and strength == "much" else "Faster" if direction > 0 else "Much slower" if strength == "much" else "Slower"
        s.status_text = f"{label}: tempo target {s.tempo_target_pct:.0f}%"
        return s.tempo_target_pct

    def adjust_intensity(self, delta_pct: float) -> float:
        s = self.state
        self.update()
        s.intensity_target_pct = self._clamp(s.intensity_target_pct + float(delta_pct), 0.0, 100.0)
        _, amplitude_cap = self._position_spec(s.active_position_preset)
        target_amplitude = amplitude_cap * s.intensity_target_pct / 100.0
        s.tempo_max_pct = self.maximum_frequency_for(
            s.active_waveform_preset, target_amplitude, s.max_speed, s.max_acceleration
        ) * 100.0
        s.tempo_target_pct = min(s.tempo_target_pct, s.tempo_max_pct)
        s.intensity_slew_pct_per_s = abs(s.intensity_target_pct - s.intensity_current_pct) / max(0.01, s.control_ramp_seconds)
        s.tempo_slew_pct_per_s = abs(s.tempo_target_pct - s.tempo_current_pct) / max(0.01, s.control_ramp_seconds)
        s.status_text = f"Intensity target {s.intensity_target_pct:.0f}% — ramping smoothly"
        return s.intensity_target_pct

    def stop_tempo(self) -> None:
        self.state.tempo_target_pct = 0.0
        self.state.tempo_slew_pct_per_s = abs(self.state.tempo_current_pct) / max(0.01, self.state.control_ramp_seconds)
        self.state.status_text = "Tempo target zero — controlled stop in progress"

    @staticmethod
    def sine_requirements(amplitude: float, frequency_hz: float) -> tuple[float, float]:
        omega = 2.0 * math.pi * float(frequency_hz)
        amplitude = abs(float(amplitude))
        return amplitude * omega, amplitude * omega * omega

    @staticmethod
    def feasible_sine_amplitude(
        requested_amplitude: float,
        centre: float,
        frequency_hz: float,
        max_speed: float,
        max_acceleration: float,
    ) -> tuple[float, str]:
        requested = max(0.0, float(requested_amplitude))
        centre = float(centre)
        omega = 2.0 * math.pi * float(frequency_hz)
        candidates = {
            "requested": requested,
            "geometric range": max(0.0, min(centre, 1.0 - centre)),
            "speed": float(max_speed) / omega,
            "acceleration": float(max_acceleration) / (omega * omega),
        }
        applied = min(candidates.values())
        if applied >= requested - 1e-12:
            return requested, "none"
        # Deterministic tie order favours the most physically informative cause.
        for name in ("acceleration", "speed", "geometric range"):
            if abs(candidates[name] - applied) <= 1e-10:
                return max(0.0, applied), name
        return max(0.0, applied), "combined limits"

    @staticmethod
    def triangle_distance_capacity(
        frequency_hz: float,
        max_speed: float,
        max_acceleration: float,
    ) -> float:
        """Maximum endpoint-to-endpoint distance in one exact half-cycle."""
        half_period = 1.0 / (2.0 * float(frequency_hz))
        acceleration = float(max_acceleration)
        speed = float(max_speed)
        unconstrained_peak = acceleration * half_period / 2.0
        if speed >= unconstrained_peak:
            return acceleration * half_period * half_period / 4.0
        return max(0.0, speed * half_period - speed * speed / acceleration)

    @classmethod
    def feasible_triangle_amplitude(
        cls,
        requested_amplitude: float,
        centre: float,
        frequency_hz: float,
        max_speed: float,
        max_acceleration: float,
    ) -> tuple[float, str]:
        requested = max(0.0, float(requested_amplitude))
        geometric = max(0.0, min(float(centre), 1.0 - float(centre)))
        motion_capacity = cls.triangle_distance_capacity(
            frequency_hz, max_speed, max_acceleration
        ) / 2.0
        applied = min(requested, geometric, motion_capacity)
        if applied >= requested - 1e-12:
            return requested, "none"
        if abs(applied - geometric) <= 1e-10:
            return applied, "geometric range"
        # Determine which physical limit sets the half-cycle capacity.
        half_period = 1.0 / (2.0 * float(frequency_hz))
        if float(max_speed) < float(max_acceleration) * half_period / 2.0:
            return applied, "speed and acceleration"
        return applied, "acceleration"

    @staticmethod
    def triangle_profile_parameters(
        amplitude: float,
        frequency_hz: float,
        max_speed: float,
        max_acceleration: float,
    ) -> tuple[float, float, float]:
        """Return peak speed, acceleration time, and cruise time per half-cycle."""
        distance = 2.0 * float(amplitude)
        half_period = 1.0 / (2.0 * float(frequency_hz))
        acceleration = float(max_acceleration)
        if distance <= 1e-15:
            return 0.0, 0.0, half_period
        discriminant = max(
            0.0,
            (acceleration * half_period) ** 2 - 4.0 * acceleration * distance,
        )
        peak = (
            acceleration * half_period - math.sqrt(discriminant)
        ) / 2.0
        peak = min(float(max_speed), max(0.0, peak))
        accel_time = peak / acceleration
        cruise_time = max(0.0, half_period - 2.0 * accel_time)
        return peak, accel_time, cruise_time

    @staticmethod
    def triangle_half_position(
        time_in_half: float,
        half_period: float,
        distance: float,
        peak_speed: float,
        acceleration: float,
        accel_time: float,
        cruise_time: float,
    ) -> tuple[float, float, float]:
        """Distance, velocity, acceleration along one rounded half-cycle."""
        t = max(0.0, min(half_period, float(time_in_half)))
        if t < accel_time:
            return (
                0.5 * acceleration * t * t,
                acceleration * t,
                acceleration,
            )
        if t < accel_time + cruise_time:
            dt = t - accel_time
            travelled = 0.5 * acceleration * accel_time * accel_time
            return (
                travelled + peak_speed * dt,
                peak_speed,
                0.0,
            )
        dt = t - accel_time - cruise_time
        travelled = (
            0.5 * acceleration * accel_time * accel_time
            + peak_speed * cruise_time
        )
        value = travelled + peak_speed * dt - 0.5 * acceleration * dt * dt
        velocity = max(0.0, peak_speed - acceleration * dt)
        return min(distance, value), velocity, -acceleration

    def _validated_config(self, payload: dict) -> dict:
        s = self.state
        values = {
            "max_speed": float(payload.get("max_speed", s.max_speed)),
            "max_acceleration": float(payload.get("max_acceleration", s.max_acceleration)),
            "hold_position": float(payload.get("hold_position", s.hold_position)),
            "sweep_low": float(payload.get("sweep_low", s.sweep_low)),
            "sweep_high": float(payload.get("sweep_high", s.sweep_high)),
            "sine_centre": float(payload.get("sine_centre", s.sine_centre)),
            "sine_amplitude": float(payload.get("sine_amplitude", s.requested_sine_amplitude)),
            "sine_frequency_hz": float(payload.get("sine_frequency_hz", s.sine_frequency_hz)),
            "sine_phase_deg": float(payload.get("sine_phase_deg", s.sine_phase_deg)),
            "triangle_centre": float(payload.get("triangle_centre", s.triangle_centre)),
            "triangle_amplitude": float(payload.get("triangle_amplitude", s.requested_triangle_amplitude)),
            "triangle_frequency_hz": float(payload.get("triangle_frequency_hz", s.triangle_frequency_hz)),
            "triangle_phase_deg": float(payload.get("triangle_phase_deg", s.triangle_phase_deg)),
        }

        if not 0.01 <= values["max_speed"] <= 20.0:
            raise ValueError("Maximum speed must be between 0.01 and 20 position units/s")
        if not 0.01 <= values["max_acceleration"] <= 600.0:
            raise ValueError("Maximum acceleration must be between 0.01 and 600 position units/s²")
        if not 0.0 <= values["hold_position"] <= 1.0:
            raise ValueError("Hold position must be inside the fixed 0–1 domain")
        if not 0.0 <= values["sweep_low"] < values["sweep_high"] <= 1.0:
            raise ValueError("Sweep endpoints must be ordered inside the fixed 0–1 domain")
        if not 0.0 <= values["sine_centre"] <= 1.0:
            raise ValueError("Sine centre must be inside the fixed 0–1 domain")
        if not 0.0 <= values["sine_amplitude"] <= 0.5:
            raise ValueError("Sine amplitude must be between 0 and 0.5")
        if not 0.01 <= values["sine_frequency_hz"] <= 10.0:
            raise ValueError("Sine frequency must be between 0.01 and 10 Hz")
        if not -3600.0 <= values["sine_phase_deg"] <= 3600.0:
            raise ValueError("Sine phase must be between -3600° and 3600°")
        if not 0.0 <= values["triangle_centre"] <= 1.0:
            raise ValueError("Triangle centre must be inside the fixed 0–1 domain")
        if not 0.0 <= values["triangle_amplitude"] <= 0.5:
            raise ValueError("Triangle amplitude must be between 0 and 0.5")
        if not 0.01 <= values["triangle_frequency_hz"] <= 10.0:
            raise ValueError("Triangle frequency must be between 0.01 and 10 Hz")
        if not -3600.0 <= values["triangle_phase_deg"] <= 3600.0:
            raise ValueError("Triangle phase must be between -3600° and 3600°")
        return values

    def configure(self, payload: dict) -> None:
        values = self._validated_config(payload)
        s = self.state
        s.min_position = 0.0
        s.max_position = 1.0
        for key, value in values.items():
            setattr(s, key, value)
        s.requested_sine_amplitude = values["sine_amplitude"]
        s.position = self._clamp(s.position, 0.0, 1.0)
        s.requested_position = self._clamp(s.requested_position, 0.0, 1.0)
        s.validation_error = ""

        required_speed, required_accel = self.sine_requirements(
            s.requested_sine_amplitude, s.sine_frequency_hz
        )
        applied, limiting = self.feasible_sine_amplitude(
            s.requested_sine_amplitude,
            s.sine_centre,
            s.sine_frequency_hz,
            s.max_speed,
            s.max_acceleration,
        )
        applied_speed, applied_accel = self.sine_requirements(
            applied, s.sine_frequency_hz
        )
        s.required_peak_speed = required_speed
        s.required_peak_acceleration = required_accel
        s.applied_sine_amplitude = applied
        s.sine_amplitude = applied
        s.applied_peak_speed = applied_speed
        s.applied_peak_acceleration = applied_accel
        s.limiting_factor = limiting
        s.reshaped = applied < s.requested_sine_amplitude - 1e-12
        s.feasible = True

        s.requested_triangle_amplitude = values["triangle_amplitude"]
        triangle_applied, triangle_limiting = self.feasible_triangle_amplitude(
            s.requested_triangle_amplitude,
            s.triangle_centre,
            s.triangle_frequency_hz,
            s.max_speed,
            s.max_acceleration,
        )
        triangle_peak, triangle_accel_time, triangle_cruise_time = (
            self.triangle_profile_parameters(
                triangle_applied,
                s.triangle_frequency_hz,
                s.max_speed,
                s.max_acceleration,
            )
        )
        s.applied_triangle_amplitude = triangle_applied
        s.triangle_amplitude = triangle_applied
        s.triangle_peak_speed = triangle_peak
        s.triangle_accel_time = triangle_accel_time
        s.triangle_cruise_time = triangle_cruise_time
        if triangle_applied < s.requested_triangle_amplitude - 1e-12:
            # This becomes the active limiting status when triangle starts.
            s.feasible = True

    def reject(self, message: str) -> None:
        self.state.validation_error = str(message)
        self.state.status_text = f"Input rejected: {message}"

    def start_hold(self, payload: dict) -> None:
        self.configure(payload)
        s = self.state
        s.mode = "hold"
        s.running = True
        s.requested_position = s.hold_position
        s.last_update = time.perf_counter()
        s.status_text = f"Moving to hold position {s.hold_position:.3f}"

    def start_sweep(self, payload: dict) -> None:
        self.configure(payload)
        s = self.state
        s.mode = "sweep"
        s.running = True
        midpoint = (s.sweep_low + s.sweep_high) / 2.0
        s.sweep_direction = 1 if s.position <= midpoint else -1
        s.requested_position = s.sweep_high if s.sweep_direction > 0 else s.sweep_low
        s.last_update = time.perf_counter()
        s.status_text = (
            f"Sweeping {s.sweep_low:.3f}–{s.sweep_high:.3f} "
            f"with bounded speed and acceleration"
        )

    def start_sine(self, payload: dict) -> None:
        self.configure(payload)
        s = self.state
        now = time.perf_counter()
        s.mode = "sine"
        s.running = True
        s.sine_started_at = now
        s.motion_phase_cycles = (s.sine_phase_deg / 360.0) % 1.0
        s.last_update = now
        if s.reshaped:
            s.status_text = (
                f"Sine running at {s.sine_frequency_hz:.2f} Hz; amplitude reduced "
                f"from {s.requested_sine_amplitude:.3f} to "
                f"{s.applied_sine_amplitude:.3f} by {s.limiting_factor}"
            )
        else:
            s.status_text = (
                f"Sine running at {s.sine_frequency_hz:.2f} Hz "
                f"with amplitude {s.applied_sine_amplitude:.3f}"
            )

    def start_triangle(self, payload: dict) -> None:
        self.configure(payload)
        s = self.state
        applied, limiting = self.feasible_triangle_amplitude(
            s.requested_triangle_amplitude,
            s.triangle_centre,
            s.triangle_frequency_hz,
            s.max_speed,
            s.max_acceleration,
        )
        s.applied_triangle_amplitude = applied
        s.triangle_amplitude = applied
        (
            s.triangle_peak_speed,
            s.triangle_accel_time,
            s.triangle_cruise_time,
        ) = self.triangle_profile_parameters(
            applied,
            s.triangle_frequency_hz,
            s.max_speed,
            s.max_acceleration,
        )
        s.limiting_factor = limiting
        s.reshaped = applied < s.requested_triangle_amplitude - 1e-12
        now = time.perf_counter()
        s.mode = "triangle"
        s.running = True
        s.triangle_started_at = now
        s.motion_phase_cycles = (s.triangle_phase_deg / 360.0) % 1.0
        s.last_update = now
        if s.reshaped:
            s.status_text = (
                f"Triangle running at {s.triangle_frequency_hz:.2f} Hz; "
                f"amplitude reduced from {s.requested_triangle_amplitude:.3f} "
                f"to {s.applied_triangle_amplitude:.3f} by {s.limiting_factor}"
            )
        else:
            s.status_text = (
                f"Triangle running at {s.triangle_frequency_hz:.2f} Hz "
                f"with amplitude {s.applied_triangle_amplitude:.3f}"
            )

    @staticmethod
    def preset_parameters(
        waveform: str,
        position: str,
        intensity: str,
        tempo: str = "current",
    ) -> dict:
        waveform = str(waveform).lower()
        position = str(position).lower()
        intensity = str(intensity).lower()
        tempo = str(tempo).lower()
        if waveform not in {"sine", "triangle"}:
            raise ValueError("Waveform preset must be sine or triangle")
        positions = {
            "full": (0.50, 0.45),
            "base": (0.25, 0.22),
            "more_base": (0.125, 0.105),
            "top": (0.75, 0.22),
            "more_top": (0.875, 0.105),
        }
        intensities = {
            "gentle": (0.45, 0.50),
            "steady": (0.72, 1.00),
            "firm": (1.00, 1.80),
        }
        tempos = {
            "slower": 0.70,
            "current": 1.00,
            "faster": 1.35,
        }
        if position not in positions:
            raise ValueError("Position preset must be full, base, more_base, top, or more_top")
        if intensity not in intensities:
            raise ValueError("Intensity preset must be gentle, steady, or firm")
        if tempo not in tempos:
            raise ValueError("Tempo preset must be slower, current, or faster")
        centre, amplitude_cap = positions[position]
        amplitude_fraction, base_frequency = intensities[intensity]
        frequency = base_frequency * tempos[tempo]
        amplitude = amplitude_cap * amplitude_fraction
        full_amplitude = positions["full"][1] * amplitude_fraction
        drive_multiplier = 2.0 * math.pi if waveform == "sine" else 4.0
        motion_drive = max(1e-9, drive_multiplier * amplitude * frequency)
        full_drive = max(1e-9, drive_multiplier * full_amplitude * frequency)
        equalisation = max(0.55, min(1.85, full_drive / motion_drive))
        return {
            "waveform": waveform,
            "position": position,
            "intensity": intensity,
            "tempo": tempo,
            "centre": centre,
            "amplitude": amplitude,
            "frequency": frequency,
            "motion_drive_proxy": motion_drive,
            "full_range_drive_proxy": full_drive,
            "volume_equalisation_target": equalisation,
        }

    def _current_preset_selection(self) -> dict:
        s = self.state
        return {
            "waveform": s.active_waveform_preset,
            "position": s.active_position_preset,
            "tempo": s.active_tempo_preset,
            "intensity": s.active_intensity_preset,
        }

    def apply_preset(
        self,
        waveform: str | None = None,
        position: str | None = None,
        intensity: str | None = None,
        tempo: str | None = None,
        *,
        record_history: bool = True,
    ) -> dict:
        s = self.state
        selection = self._current_preset_selection()
        if waveform is not None:
            selection["waveform"] = str(waveform).lower()
        if position is not None:
            selection["position"] = str(position).lower()
        if intensity is not None:
            selection["intensity"] = str(intensity).lower()
        if tempo is not None:
            selection["tempo"] = str(tempo).lower()
        parameters = self.preset_parameters(**selection)

        # Step 9 continuity: changing only waveform or position must not erase
        # the live tempo/intensity that the user has already commissioned.
        if intensity is None:
            intensity_pct = s.intensity_target_pct
        else:
            intensity_pct = {"gentle": 45.0, "steady": 72.0, "firm": 100.0}[selection["intensity"]]
        if tempo is None:
            tempo_pct = s.tempo_target_pct
        else:
            tempo_pct = {"slower": 70.0, "current": 100.0, "faster": 135.0}[selection["tempo"]]
        centre, amplitude_cap = self._position_spec(selection["position"])
        amplitude = amplitude_cap * self._clamp(intensity_pct / 100.0, 0.0, 1.0)
        max_tempo = self.maximum_frequency_for(selection["waveform"], amplitude, s.max_speed, s.max_acceleration) * 100.0
        tempo_pct = self._clamp(tempo_pct, 0.0, max_tempo)
        parameters["centre"] = centre
        parameters["amplitude"] = amplitude
        parameters["frequency"] = tempo_pct / 100.0

        previous = self._current_preset_selection()
        if record_history and previous != selection:
            s.preset_history.append(previous)
            del s.preset_history[:-20]

        centre = parameters["centre"]
        amplitude = parameters["amplitude"]
        low, high = centre - amplitude, centre + amplitude
        start_at_high = abs(s.position - high) < abs(s.position - low)
        start_position = high if start_at_high else low
        phase = 90.0 if start_at_high and parameters["waveform"] == "sine" else (
            -90.0 if parameters["waveform"] == "sine" else
            180.0 if start_at_high else 0.0
        )
        parameters["phase"] = phase
        parameters["start_position"] = start_position
        s.pending_preset = parameters
        s.active_waveform_preset = selection["waveform"]
        s.active_position_preset = selection["position"]
        s.active_intensity_preset = selection["intensity"]
        s.active_tempo_preset = selection["tempo"]
        if intensity is not None:
            s.intensity_current_pct = intensity_pct
            s.intensity_target_pct = intensity_pct
        if tempo is not None:
            s.tempo_current_pct = tempo_pct
            s.tempo_target_pct = tempo_pct
        else:
            s.tempo_target_pct = tempo_pct
        s.tempo_max_pct = max_tempo
        s.motion_drive_proxy = parameters["motion_drive_proxy"]
        s.full_range_drive_proxy = parameters["full_range_drive_proxy"]
        s.volume_equalisation_target = parameters["volume_equalisation_target"]
        s.preset_status = (
            f"{selection['waveform'].title()} · "
            f"{selection['position'].title()} · "
            f"{selection['tempo'].title()} · "
            f"{selection['intensity'].title()}"
        )
        s.requested_position = start_position
        s.transition_distance = abs(start_position - s.position)
        # Step 10 transition governor: handoffs use a deliberately restrained
        # travel envelope rather than Darling's much higher waveform limits.
        # The requested motion remains capable of high tempo after arrival, but
        # moving between envelopes cannot masquerade as a high-speed stroke.
        s.transition_active_speed_limit = min(s.max_speed, max(0.05, s.transition_speed_limit))
        s.transition_active_acceleration_limit = min(
            s.max_acceleration, max(0.05, s.transition_acceleration_limit)
        )
        s.mode = "preset_transition"
        s.running = True
        s.status_text = (
            f"Governed handoff to {s.preset_status} "
            f"({s.transition_active_speed_limit:.2f} units/s limit)"
        )
        return parameters

    def _start_pending_preset(self) -> None:
        s = self.state
        p = dict(s.pending_preset)
        if not p:
            s.mode = "holding"
            s.running = False
            return
        common = {
            "max_speed": s.max_speed,
            "max_acceleration": s.max_acceleration,
            "hold_position": s.hold_position,
            "sweep_low": s.sweep_low,
            "sweep_high": s.sweep_high,
            "sine_centre": p["centre"],
            "sine_amplitude": p["amplitude"],
            "sine_frequency_hz": p["frequency"],
            "sine_phase_deg": p["phase"],
            "triangle_centre": p["centre"],
            "triangle_amplitude": p["amplitude"],
            "triangle_frequency_hz": p["frequency"],
            "triangle_phase_deg": p["phase"],
        }
        s.pending_preset = {}
        if p["waveform"] == "sine":
            self.start_sine(common)
        else:
            self.start_triangle(common)
        s.status_text = f"Preset active: {s.preset_status}"

    def capture_preset_baseline(self) -> dict:
        selection = self._current_preset_selection()
        self.state.preset_baseline = dict(selection)
        self.state.preset_baseline_captured = True
        self.state.status_text = f"Preset baseline captured: {self.state.preset_status}"
        return selection

    def restore_preset_baseline(self) -> dict:
        baseline = dict(self.state.preset_baseline)
        self.apply_preset(**baseline)
        return baseline

    def step_back_preset(self) -> dict:
        s = self.state
        if not s.preset_history:
            raise ValueError("No earlier motion preset is available")
        previous = s.preset_history.pop()
        self.apply_preset(**previous, record_history=False)
        return previous

    def repeat_preset(self) -> dict:
        selection = self._current_preset_selection()
        self.apply_preset(**selection, record_history=False)
        return selection

    def start_motion(self) -> None:
        """Start or resume the selected bounded preset from a safe state."""
        s = self.state
        if s.tempo_target_pct <= 1e-9:
            s.tempo_target_pct = min(100.0, max(1.0, s.tempo_max_pct))
            s.tempo_slew_pct_per_s = abs(s.tempo_target_pct - s.tempo_current_pct) / max(0.1, s.control_ramp_seconds)
        self.apply_preset(record_history=False)
        s.status_text = "Starting selected motion with bounded tempo and intensity"

    def smooth_stop(self) -> None:
        s = self.state
        self.update()
        if s.mode in {"sine", "triangle"}:
            s.requested_position = s.position
        s.mode = "stopping"
        s.running = True
        s.status_text = "Smooth stop in progress"

    def return_to_centre(self) -> None:
        s = self.state
        self.update()
        s.mode = "centre"
        s.running = True
        s.requested_position = 0.5
        s.last_update = time.perf_counter()
        s.status_text = "Returning to centre"

    def hard_stop(self) -> None:
        s = self.state
        self.update()
        s.mode = "idle"
        s.running = False
        s.velocity = 0.0
        s.acceleration = 0.0
        s.requested_position = s.position
        s.status_text = "Darling motion stopped — offline output only"

    def update(self, now: float | None = None) -> DarlingState:
        s = self.state
        now = time.perf_counter() if now is None else float(now)
        if s.last_update <= 0.0:
            s.last_update = now
            return s
        dt_total = max(0.0, min(0.25, now - s.last_update))
        s.last_update = now
        if dt_total <= 0.0:
            return s

        if s.running and s.mode in {"sine", "triangle"}:
            s.tempo_current_pct = self._slew(
                s.tempo_current_pct, s.tempo_target_pct, dt_total, s.tempo_slew_pct_per_s
            )
            s.intensity_current_pct = self._slew(
                s.intensity_current_pct, s.intensity_target_pct, dt_total, s.intensity_slew_pct_per_s
            )
            self._refresh_continuous_parameters()
            current_frequency = s.sine_frequency_hz if s.mode == "sine" else s.triangle_frequency_hz
            if current_frequency > 1e-9:
                s.motion_phase_cycles = (s.motion_phase_cycles + current_frequency * dt_total) % 1.0
            elif s.tempo_target_pct <= 0.0:
                centre, amplitude_cap = self._position_spec(s.active_position_preset)
                amplitude = amplitude_cap * s.intensity_current_pct / 100.0
                low, high = centre - amplitude, centre + amplitude
                s.requested_position = high if abs(s.position - high) < abs(s.position - low) else low
                s.mode = "tempo_stop_endpoint"
                s.status_text = "Tempo zero — settling at the nearest safe endpoint"

        if s.running and s.mode == "sine":
            omega = 2.0 * math.pi * s.sine_frequency_hz
            angle = 2.0 * math.pi * s.motion_phase_cycles
            s.requested_position = (
                s.sine_centre + s.requested_sine_amplitude * math.sin(angle)
            )
            s.position = s.sine_centre + s.applied_sine_amplitude * math.sin(angle)
            s.velocity = s.applied_sine_amplitude * omega * math.cos(angle)
            s.acceleration = (
                -s.applied_sine_amplitude * omega * omega * math.sin(angle)
            )
            s.position = self._clamp(s.position, 0.0, 1.0)
            s.sample_count += 1
        elif s.running and s.mode == "triangle":
            if s.triangle_frequency_hz <= 1e-9:
                s.velocity = 0.0
                s.acceleration = 0.0
                s.sample_count += 1
                cycle_time = 0.0
                period = 1e9
                half_period = period / 2.0
            else:
                period = 1.0 / s.triangle_frequency_hz
                half_period = period / 2.0
                cycle_time = s.motion_phase_cycles * period
            first_half = cycle_time < half_period
            time_in_half = cycle_time if first_half else cycle_time - half_period
            direction = 1.0 if first_half else -1.0

            requested_distance = 2.0 * s.requested_triangle_amplitude
            requested_progress = time_in_half / half_period
            if first_half:
                s.requested_position = (
                    s.triangle_centre - s.requested_triangle_amplitude
                    + requested_distance * requested_progress
                )
            else:
                s.requested_position = (
                    s.triangle_centre + s.requested_triangle_amplitude
                    - requested_distance * requested_progress
                )

            applied_distance = 2.0 * s.applied_triangle_amplitude
            travelled, velocity, acceleration = self.triangle_half_position(
                time_in_half,
                half_period,
                applied_distance,
                s.triangle_peak_speed,
                s.max_acceleration,
                s.triangle_accel_time,
                s.triangle_cruise_time,
            )
            if first_half:
                s.position = (
                    s.triangle_centre - s.applied_triangle_amplitude + travelled
                )
            else:
                s.position = (
                    s.triangle_centre + s.applied_triangle_amplitude - travelled
                )
            s.velocity = direction * velocity
            s.acceleration = direction * acceleration
            s.position = self._clamp(s.position, 0.0, 1.0)
            s.sample_count += 1
        else:
            steps = max(1, int(math.ceil(dt_total / 0.005)))
            dt = dt_total / steps
            for _ in range(steps):
                if not s.running:
                    s.acceleration = 0.0
                    s.velocity = 0.0
                    break
                if s.mode == "sweep":
                    target = s.sweep_high if s.sweep_direction > 0 else s.sweep_low
                    s.requested_position = target
                else:
                    target = s.requested_position

                error = target - s.position
                direction = 1.0 if error > 0 else -1.0 if error < 0 else 0.0
                active_max_speed = (
                    s.transition_active_speed_limit if s.mode == "preset_transition" else s.max_speed
                )
                active_max_acceleration = (
                    s.transition_active_acceleration_limit if s.mode == "preset_transition" else s.max_acceleration
                )
                stopping_distance = (s.velocity * s.velocity) / (
                    2.0 * active_max_acceleration
                )
                moving_toward = s.velocity * error > 0.0
                if abs(error) < 0.0005 and abs(s.velocity) < 0.002:
                    desired_accel = -s.velocity / max(dt, 1e-6)
                elif moving_toward and stopping_distance >= abs(error):
                    desired_accel = -math.copysign(active_max_acceleration, s.velocity)
                else:
                    desired_accel = direction * active_max_acceleration

                s.acceleration = self._clamp(
                    desired_accel, -active_max_acceleration, active_max_acceleration
                )
                s.velocity = self._clamp(
                    s.velocity + s.acceleration * dt, -active_max_speed, active_max_speed
                )
                previous = s.position
                s.position = self._clamp(s.position + s.velocity * dt, 0.0, 1.0)

                crossed = (target - previous) * (target - s.position) <= 0.0
                if crossed and abs(error) < max(0.01, abs(s.velocity) * dt * 2.0):
                    s.position = target
                    s.velocity = 0.0
                    s.acceleration = 0.0
                    if s.mode == "sweep":
                        s.sweep_direction *= -1
                        s.requested_position = (
                            s.sweep_high if s.sweep_direction > 0 else s.sweep_low
                        )
                    elif s.mode == "preset_transition":
                        self._start_pending_preset()
                    elif s.mode in {"stopping", "centre", "tempo_stop_endpoint"}:
                        prior = s.mode
                        s.running = False
                        if prior == "stopping":
                            s.mode = "idle"
                            s.status_text = "Smooth stop complete"
                        elif prior == "centre":
                            s.mode = "holding"
                            s.status_text = "Holding at centre"
                        else:
                            s.mode = "tempo_paused"
                            s.tempo_stopped_at_endpoint = True
                            s.status_text = "Tempo stopped at a safe endpoint"
                    elif s.mode == "hold":
                        s.mode = "holding"
                        s.status_text = f"Holding at {s.position:.3f}"
                s.sample_count += 1

        self._history.append(
            {
                "t": round(now, 4),
                "requested": round(s.requested_position, 6),
                "planned": round(s.position, 6),
                "velocity": round(s.velocity, 6),
                "acceleration": round(s.acceleration, 6),
            }
        )
        del self._history[:-900]
        return s

    def status(self) -> dict:
        self.update()
        data = self.state.public_dict()
        data["history"] = list(self._history[-360:])
        return data

class ConsoleReporter:
    """Emit debounced, event-driven console status plus a restrained heartbeat."""

    def __init__(
        self,
        heartbeat_seconds: float = 30.0,
        activity_confirm_seconds: float = 0.40,
        inactivity_seconds: float = 2.0,
    ) -> None:
        self.heartbeat_seconds = heartbeat_seconds
        self.activity_confirm_seconds = activity_confirm_seconds
        self.inactivity_seconds = inactivity_seconds
        self._last_message: str | None = None
        self.activity_active = False
        self._activity_candidate_since: float | None = None

    def emit(self, message: str, *, repeat: bool = False) -> None:
        if not repeat and message == self._last_message:
            return
        self._last_message = message
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] {message}", flush=True)

    def update_activity(
        self,
        *,
        now: float,
        mfp_connected: bool,
        command_count: int,
        last_received_at: float,
        neutral_latched: bool,
    ) -> None:
        """Debounce script activity so ordinary command gaps do not chatter."""
        if neutral_latched or not mfp_connected or command_count <= 0 or last_received_at <= 0:
            self._activity_candidate_since = None
            if self.activity_active and not neutral_latched:
                self.activity_active = False
                self.emit("Script input inactive. Waiting for playback...")
            elif neutral_latched:
                self.activity_active = False
            return

        age = max(0.0, now - last_received_at)
        recent = age < self.inactivity_seconds

        if recent:
            if self.activity_active:
                return
            if self._activity_candidate_since is None:
                self._activity_candidate_since = now
                return
            if now - self._activity_candidate_since >= self.activity_confirm_seconds:
                self.activity_active = True
                self._activity_candidate_since = None
                self.emit("Script input detected. Output active.")
            return

        self._activity_candidate_since = None
        if self.activity_active:
            self.activity_active = False
            self.emit("Script input inactive. Waiting for playback...")

    async def heartbeat(self, state: ControlState, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self.heartbeat_seconds)
                break
            except asyncio.TimeoutError:
                pass
            if state.neutral_latched:
                output = "Hard Neutral"
            elif self.activity_active and state.restim_connected:
                output = "Output active"
            elif state.mfp_connected:
                output = "Waiting for script input"
            else:
                output = "Waiting for MFP"
            restim = "connected" if state.restim_connected else "disconnected"
            self.emit(
                f"Running | MFP {state.mfp_commands:,} commands | ReStim {restim} | {output}",
                repeat=True,
            )


class ControlPanelServer:
    def __init__(self, state, latest, target, engine, log_queue, host, port, reporter=None, log_filename="", p0_bank=None, darling=None):
        self.state, self.latest, self.target, self.engine = state, latest, target, engine
        self.p0_bank = p0_bank
        self.log_queue, self.host, self.port = log_queue, host, port
        self.reporter = reporter
        self.log_filename = log_filename
        self.darling = darling if darling is not None else DarlingMotionEngine()
        self.runner = None

    async def start(self):
        app = web.Application()
        app.router.add_get("/", self.index)
        app.router.add_get("/gwendolyn", self.gwendolyn_control)
        app.router.add_get("/gwendolyn/live", self.gwendolyn_live)
        app.router.add_get("/darling", self.darling_page)
        app.router.add_get("/api/darling/status", self.darling_status)
        app.router.add_post("/api/darling/start/hold", self.darling_start_hold)
        app.router.add_post("/api/darling/start/sweep", self.darling_start_sweep)
        app.router.add_post("/api/darling/start/sine", self.darling_start_sine)
        app.router.add_post("/api/darling/start/triangle", self.darling_start_triangle)
        app.router.add_post("/api/darling/preset", self.darling_preset)
        app.router.add_post("/api/darling/continuous", self.darling_continuous)
        app.router.add_post("/api/darling/preset/baseline/capture", self.darling_preset_baseline_capture)
        app.router.add_post("/api/darling/preset/baseline/restore", self.darling_preset_baseline_restore)
        app.router.add_post("/api/darling/preset/step-back", self.darling_preset_step_back)
        app.router.add_post("/api/darling/preset/repeat", self.darling_preset_repeat)
        app.router.add_post("/api/darling/smooth-stop", self.darling_smooth_stop)
        app.router.add_post("/api/darling/return-centre", self.darling_return_centre)
        app.router.add_post("/api/darling/stop", self.darling_stop)
        app.router.add_post("/api/input-source", self.input_source)
        app.router.add_post("/api/darling/output-mode", self.darling_output_mode)
        app.router.add_post("/api/gwendolyn/realtime/session", self.gwendolyn_realtime_session)
        app.router.add_post("/api/gwendolyn/live-status", self.gwendolyn_live_status)
        app.router.add_post("/api/gwendolyn/texture-command", self.gwendolyn_texture_command)
        app.router.add_post("/api/gwendolyn/darling-command", self.gwendolyn_darling_command)
        app.router.add_post("/api/gwendolyn/ai/interpret", self.gwendolyn_ai_interpret)
        app.router.add_post("/api/gwendolyn/action", self.gwendolyn_action)
        app.router.add_get("/api/status", self.status)
        app.router.add_post("/api/range", self.range_update)
        app.router.add_post("/api/trim", self.trim_range)
        app.router.add_post("/api/restore-defaults", self.restore_defaults)
        app.router.add_post("/api/neutral", self.neutral)
        app.router.add_post("/api/resume", self.resume)
        app.router.add_post("/api/invert-input", self.invert_input)
        app.router.add_post("/api/logging", self.logging)
        app.router.add_post("/api/safe-exit", self.safe_exit)
        app.router.add_post("/api/live-volume", self.live_volume)
        app.router.add_post("/api/live-p0", self.live_p0)
        app.router.add_post("/api/p0-slew", self.p0_slew_rate)
        app.router.add_post("/api/c0-slew", self.c0_slew_rate)
        app.router.add_post("/api/p1-slew", self.p1_slew_rate)
        app.router.add_post("/api/p3-slew", self.p3_slew_rate)
        app.router.add_post("/api/p0-release", self.p0_release_rate)
        app.router.add_post("/api/p0-capture/start", self.p0_capture_start)
        app.router.add_post("/api/p0-capture/stop", self.p0_capture_stop)
        app.router.add_get("/api/p0-capture.csv", self.p0_capture_csv)
        app.router.add_post("/api/c0-capture/start", self.c0_capture_start)
        app.router.add_post("/api/c0-capture/stop", self.c0_capture_stop)
        app.router.add_get("/api/c0-capture.csv", self.c0_capture_csv)
        app.router.add_post("/api/p1-capture/start", self.p1_capture_start)
        app.router.add_post("/api/p1-capture/stop", self.p1_capture_stop)
        app.router.add_get("/api/p1-capture.csv", self.p1_capture_csv)
        app.router.add_post("/api/live-c0", self.live_c0)
        app.router.add_post("/api/live-p1", self.live_p1)
        app.router.add_post("/api/live-p3", self.live_p3)
        app.router.add_get("/api/companion/state", self.companion_state)
        app.router.add_post("/api/companion/interpret", self.companion_interpret)
        app.router.add_post("/api/companion/proposal/validate", self.companion_validate_proposal)
        app.router.add_get("/api/companion/ai/status", self.companion_ai_status)
        app.router.add_post("/api/companion/ai/propose", self.companion_ai_propose)
        app.router.add_post("/api/companion/ai/transcribe", self.companion_ai_transcribe)
        app.router.add_post("/api/companion/volume-target", self.companion_volume_target)
        app.router.add_post("/api/companion/hard-neutral", self.companion_hard_neutral)
        app.router.add_post("/api/texture/baseline/capture", self.texture_baseline_capture)
        app.router.add_post("/api/texture/baseline/restore", self.texture_baseline_restore)
        app.router.add_post("/api/texture/hold", self.texture_hold)
        app.router.add_post("/api/texture/scene", self.texture_scene)
        app.router.add_post("/api/volume/action", self.volume_action)
        app.router.add_post("/api/session/action", self.session_action)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        await web.TCPSite(self.runner, self.host, self.port).start()

    async def stop(self):
        if self.runner:
            await self.runner.cleanup()

    async def gwendolyn_live_status(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        active = bool(data.get("active"))
        self.state.gwendolyn_live_active = active
        self.state.gwendolyn_live_last_seen = (
            time.perf_counter() if active else 0.0
        )
        return web.json_response(
            {"ok": True, "active": self.state.gwendolyn_live_active}
        )

    async def gwendolyn_live(self, request):
        return web.Response(text=GWENDOLYN_LIVE_HTML, content_type="text/html")

    async def gwendolyn_realtime_session(self, request):
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            return web.Response(
                text="The OpenAI API credential is unavailable to Vector",
                status=503,
                content_type="text/plain",
            )
        try:
            sdp = await request.text()
        except Exception:
            return web.Response(
                text="Invalid SDP request",
                status=400,
                content_type="text/plain",
            )
        if not sdp.strip():
            return web.Response(
                text="Empty SDP request",
                status=400,
                content_type="text/plain",
            )

        session_config = {
            "type": "realtime",
            "model": (
                os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1").strip()
                or "gpt-realtime-2.1"
            ),
            "instructions": (
                "You are Gwendolyn, Steve's calm, warm live companion for "
                "ReStim Vector. Be concise and comfortable with silence. Usually "
                "reply in one short sentence; acknowledgements may be only a few "
                "words. Do not repeatedly list available controls, offer menus, "
                "or fill quiet moments. Casual remarks, praise, observations and "
                "statements about capability require no physical tool. Statements "
                "such as 'you are able to reduce the volume to zero' describe "
                "capability and must not change anything. A physical tool requires "
                "a clear present request, such as 'please reduce it' or 'can you "
                "reduce it by ten percent over twenty seconds'. Questions asking "
                "whether a feature is possible should be answered, not executed, "
                "unless they also clearly request the change now. Never claim a "
                "change occurred until a tool result confirms execution. Use "
                "propose_volume_ramp when Steve gives both a relative percentage "
                "and a duration. Use propose_vector_actions for one or two compatible "
                "existing bounded actions. Preserve their spoken order. Use two only "
                "when Steve clearly asks for two distinct changes. Never combine "
                "conflicting actions or two changes to the same control dimension. "
                "For more, again, or do that again, use "
                "repeat_current. For less, back it off, previous setting, or back "
                "one step, use step_back. Never invent raw T-Code, axis values or "
                "new actions. Ask one brief clarification when genuinely "
                "ambiguous. When Steve asks you to be quiet, stay present, let him "
                "enjoy it, or stop talking, call set_quiet_presence with enabled "
                "true. In quiet presence, do not respond to praise, observations, "
                "sighs, breathing or incidental speech. Answer a direct 'are you "
                "there?' with at most three words. Physical requests still use "
                "tools and receive only a tiny confirmation after execution. When "
                "Steve clearly asks you to talk again, call set_quiet_presence "
                "with enabled false. Never announce that you will stay quiet; "
                "simply become quiet. After proposing a physical action or pair of actions, say only "
                "that the change is ready and wait."
            ),
            "audio": {
                "input": {
                    "transcription": {"model": "gpt-4o-mini-transcribe"},
                    "turn_detection": {
                        "type": "semantic_vad",
                        "eagerness": "medium",
                        "create_response": True,
                        "interrupt_response": True,
                    },
                },
                "output": {
                    "voice": (
                        os.getenv("OPENAI_REALTIME_VOICE", "marin").strip()
                        or "marin"
                    )
                },
            },
            "tools": [
                {
                    "type": "function",
                    "name": "propose_vector_actions",
                    "description": (
                        "Propose one or two ordered, compatible bounded ReStim Vector or Darling actions. "
                        "This does not execute anything; local approval is required."
                    ),
                    "parameters": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "actions": {
                                "type": "array",
                                "minItems": 1,
                                "maxItems": 2,
                                "uniqueItems": True,
                                "items": {
                                    "type": "string",
                                    "enum": sorted(set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_DARLING_LABELS)),
                                },
                            },
                            "rationale": {
                                "type": "string",
                                "description": (
                                    "Briefly explain why this action matches "
                                    "Steve's request."
                                ),
                            },
                        },
                        "required": ["actions", "rationale"],
                    },
                },
                {
                    "type": "function",
                    "name": "propose_volume_ramp",
                    "description": (
                        "Propose a gradual relative volume-ceiling change only "
                        "when Steve clearly requests both an amount and duration."
                    ),
                    "parameters": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "direction": {
                                "type": "string",
                                "enum": ["increase", "decrease"],
                            },
                            "amount_percent": {
                                "type": "number",
                                "minimum": 0.5,
                                "maximum": 100,
                            },
                            "duration_seconds": {
                                "type": "number",
                                "minimum": 0,
                                "maximum": 300,
                            },
                            "rationale": {"type": "string"},
                        },
                        "required": [
                            "direction",
                            "amount_percent",
                            "duration_seconds",
                            "rationale",
                        ],
                    },
                },
                {
                    "type": "function",
                    "name": "set_quiet_presence",
                    "description": (
                        "Enter or leave persistent quiet-presence mode. This "
                        "changes conversation only and never changes Vector output."
                    ),
                    "parameters": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "enabled": {"type": "boolean"},
                        },
                        "required": ["enabled"],
                    },
                }
            ],
            "tool_choice": "auto",
        }

        form = FormData()
        form.add_field("sdp", sdp, content_type="application/sdp")
        form.add_field(
            "session",
            json.dumps(session_config),
            content_type="application/json",
        )
        headers = {"Authorization": f"Bearer {key}"}
        safety_id = os.getenv("OPENAI_SAFETY_IDENTIFIER", "").strip()
        if safety_id:
            headers["OpenAI-Safety-Identifier"] = safety_id

        try:
            timeout = ClientTimeout(total=35)
            async with ClientSession(timeout=timeout) as session:
                async with session.post(
                    "https://api.openai.com/v1/realtime/calls",
                    headers=headers,
                    data=form,
                ) as response:
                    body = await response.text()
                    if response.status >= 400:
                        return web.Response(
                            text=body or (
                                "OpenAI Realtime session creation failed "
                                f"with HTTP {response.status}"
                            ),
                            status=502,
                            content_type="text/plain",
                        )
                    return web.Response(
                        text=body,
                        status=200,
                        content_type="application/sdp",
                    )
        except asyncio.TimeoutError:
            return web.Response(
                text="OpenAI Realtime session creation timed out",
                status=504,
                content_type="text/plain",
            )
        except Exception as exc:
            return web.Response(
                text=f"OpenAI Realtime connection failed: {exc}",
                status=502,
                content_type="text/plain",
            )

    async def gwendolyn_control(self, request):
        return web.Response(text=GWENDOLYN_CONTROL_HTML, content_type="text/html")

    async def gwendolyn_texture_command(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response(
                {"ok": False, "executed": False, "detail": "Invalid command"},
                status=400,
            )

        result = interpret_gwendolyn_texture_command(data.get("text", ""))
        if not result.get("matched"):
            return web.json_response(
                {
                    "ok": True,
                    "executed": False,
                    "ambiguous": bool(result.get("ambiguous")),
                    "clarification": result["clarification"],
                    "state": self.state.public_dict(),
                }
            )

        try:
            label, summary = apply_gwendolyn_texture_action(
                self.state, result["action"]
            )
        except RuntimeError as exc:
            return web.json_response(
                {"ok": False, "executed": False, "detail": str(exc)},
                status=409,
            )

        source = str(data.get("source") or "text")[:16]
        await self.log_queue.put(
            {
                "type": "COMPANION",
                "event": (
                    f"GWENDOLYN {source} {result['action']}: {summary}"
                ),
                "received_at": time.perf_counter(),
            }
        )
        return web.json_response(
            {
                "ok": True,
                "executed": True,
                "action": result["action"],
                "label": label,
                "summary": summary,
                "results": locals().get("results", []),
                "state": self.state.public_dict(),
            }
        )

    async def gwendolyn_darling_command(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok":False,"executed":False,"detail":"Invalid command"}, status=400)
        result=interpret_gwendolyn_darling_command(data.get("text", ""))
        if not result.get("matched"):
            return web.json_response({"ok":True,"executed":False,"ambiguous":bool(result.get("ambiguous")),"clarification":result["clarification"],"darling":self.darling.status()})
        try:
            label,summary=apply_gwendolyn_darling_action(self,result["action"])
        except ValueError as exc:
            return web.json_response({"ok":False,"executed":False,"detail":str(exc)},status=400)
        except RuntimeError as exc:
            return web.json_response({"ok":False,"executed":False,"detail":str(exc)},status=409)
        await self.log_queue.put({"type":"COMPANION","event":f"GWENDOLYN_DARLING {result['action']}: {summary}","received_at":time.perf_counter()})
        return web.json_response({"ok":True,"executed":True,"action":result["action"],"label":label,"summary":summary,"darling":self.darling.status()})

    async def gwendolyn_action(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response(
                {"ok": False, "executed": False, "detail": "Invalid action"},
                status=400,
            )

        actions = data.get("actions")
        action = str(data.get("action") or "")
        results = []
        try:
            if actions is not None:
                results = apply_gwendolyn_action_sequence(self, actions)
                label = " → ".join(item["label"] for item in results)
                summary = "\n".join(item["summary"] for item in results)
                action = "+".join(item["action"] for item in results)
            elif action == "volume_ramp":
                if self.state.neutral_latched:
                    raise RuntimeError("Hard Neutral is latched")
                direction = str(data.get("direction") or "").strip().lower()
                if direction not in {"increase", "decrease"}:
                    raise ValueError("Volume ramp direction must be increase or decrease")
                amount = float(data.get("amount_percent"))
                duration = float(data.get("duration_seconds"))
                if not 0.5 <= amount <= 100.0:
                    raise ValueError("Volume ramp amount must be between 0.5 and 100 percent")
                if not 0.0 <= duration <= 300.0:
                    raise ValueError("Volume ramp duration must be between 0 and 300 seconds")
                now = time.perf_counter()
                current = update_companion_volume_ceiling(self.state, now)
                signed = amount if direction == "increase" else -amount
                target = max(
                    float(self.state.volume_min_pct),
                    min(float(self.state.volume_max_pct), current + signed),
                )
                push_session_history(self.state)
                set_companion_volume_target(self.state, target, duration, now)
                self.state.texture_last_scene = "volume_ramp"
                self.state.texture_last_summary = (
                    f"{direction.capitalize()} volume ceiling by {amount:g}% "
                    f"over {duration:g} seconds — target {target:.1f}%"
                )
                record_companion_action(
                    self.state,
                    f"VOLUME_RAMP {direction.upper()} {amount:g}% OVER {duration:g}s TO {target:.1f}%",
                    now,
                )
                label = (
                    f"{direction.capitalize()} volume by {amount:g}% "
                    f"over {duration:g} seconds"
                )
                summary = self.state.texture_last_summary
            elif action in GWENDOLYN_DARLING_LABELS:
                label, summary = apply_gwendolyn_darling_action(self, action)
            else:
                label, summary = apply_gwendolyn_texture_action(
                    self.state, action
                )
        except ValueError as exc:
            return web.json_response(
                {"ok": False, "executed": False, "detail": str(exc)},
                status=400,
            )
        except RuntimeError as exc:
            return web.json_response(
                {"ok": False, "executed": False, "detail": str(exc)},
                status=409,
            )

        source = str(data.get("source") or "structured")[:16]
        await self.log_queue.put(
            {
                "type": "COMPANION",
                "event": f"GWENDOLYN_ACTION {source} {action}: {summary}",
                "received_at": time.perf_counter(),
            }
        )
        return web.json_response(
            {
                "ok": True,
                "executed": True,
                "action": action,
                "label": label,
                "summary": summary,
                "results": results,
                "state": self.state.public_dict(),
                "darling": self.darling.status(),
            }
        )

    async def gwendolyn_ai_interpret(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response(
                {
                    "ok": False,
                    "error": "invalid_json",
                    "detail": "Enter a valid request",
                },
                status=400,
            )

        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            return web.json_response(
                {
                    "ok": False,
                    "error": "api_key_missing",
                    "detail": (
                        "OPENAI_API_KEY is not available to this Vector process"
                    ),
                },
                status=503,
            )

        model = (
            os.getenv("OPENAI_MODEL", "gpt-5-mini").strip()
            or "gpt-5-mini"
        )
        try:
            api_request = build_openai_texture_request(
                self.state, data.get("text", ""), model
            )
        except (TypeError, ValueError) as exc:
            return web.json_response(
                {
                    "ok": False,
                    "error": "invalid_instruction",
                    "detail": str(exc),
                },
                status=400,
            )

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        started_at = time.perf_counter()
        retry_count = 0
        payload = {}

        try:
            timeout = ClientTimeout(total=30)
            async with ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    async with session.post(
                        "https://api.openai.com/v1/responses",
                        headers=headers,
                        json=api_request,
                    ) as response:
                        raw = await response.text()
                        try:
                            payload = json.loads(raw)
                        except json.JSONDecodeError:
                            payload = {}

                        if response.status < 400:
                            break

                        detail = None
                        if isinstance(payload.get("error"), dict):
                            detail = payload["error"].get("message")
                        transient = (
                            response.status == 429
                            or response.status >= 500
                        )
                        if transient and attempt == 0:
                            retry_count = 1
                            await asyncio.sleep(1.0)
                            continue

                        return web.json_response(
                            {
                                "ok": False,
                                "error": "openai_error",
                                "detail": (
                                    detail
                                    or (
                                        "OpenAI API returned "
                                        f"HTTP {response.status}"
                                    )
                                ),
                            },
                            status=502,
                        )
        except asyncio.TimeoutError:
            return web.json_response(
                {
                    "ok": False,
                    "error": "openai_timeout",
                    "detail": (
                        "The OpenAI request timed out; no action was taken"
                    ),
                },
                status=504,
            )
        except Exception as exc:
            return web.json_response(
                {
                    "ok": False,
                    "error": "openai_unavailable",
                    "detail": f"OpenAI connection failed: {exc}",
                },
                status=502,
            )

        latency_ms = round(
            (time.perf_counter() - started_at) * 1000
        )
        try:
            proposal = parse_openai_texture_proposal(payload)
        except ValueError as exc:
            return web.json_response(
                {
                    "ok": False,
                    "error": "invalid_ai_proposal",
                    "detail": str(exc),
                },
                status=502,
            )

        if proposal["action"] == "clarify":
            return web.json_response(
                {
                    "ok": True,
                    "proposal_available": False,
                    "clarification": (
                        proposal["explanation"]
                        or "Please clarify the texture request."
                    ),
                    "model": model,
                    "latency_ms": latency_ms,
                    "retry_count": retry_count,
                }
            )

        if proposal["action"] == "no_action":
            return web.json_response(
                {
                    "ok": True,
                    "proposal_available": False,
                    "no_action": True,
                    "response": (
                        proposal["explanation"]
                        or "No control change requested."
                    ),
                    "model": model,
                    "latency_ms": latency_ms,
                    "retry_count": retry_count,
                }
            )

        action = proposal["action"]
        return web.json_response(
            {
                "ok": True,
                "proposal_available": True,
                "proposal": {
                    "action": action,
                    "label": (GWENDOLYN_TEXTURE_LABELS | GWENDOLYN_DARLING_LABELS)[action],
                    "explanation": proposal["explanation"],
                },
                "model": model,
                "latency_ms": latency_ms,
                "retry_count": retry_count,
            }
        )


    async def input_source(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid JSON"}, status=400)
        source = str(data.get("source", "")).strip().lower()
        if source not in {"mfp", "darling"}:
            return web.json_response({"ok": False, "detail": "Source must be mfp or darling"}, status=400)
        if source == "darling":
            self.darling.update()
            if self.darling.state.running:
                return web.json_response(
                    {"ok": False, "detail": "Stop Darling before selecting it as Vector input"},
                    status=409,
                )
            self.state.input_source = "darling"
            self.state.darling_selected = True
            self.state.darling_output_mode = "dry_run"
            self.state.last_event = "Darling selected in dry-run mode"
            self.engine.reset_input_history()
        else:
            self.darling.hard_stop()
            self.state.input_source = "mfp"
            self.state.darling_selected = False
            self.state.darling_output_mode = "dry_run"
            self.state.last_event = "MFP selected; Darling stopped"
            self.engine.reset_input_history()
        await self.log_queue.put({
            "type": "SETTING",
            "event": f"INPUT_SOURCE_{source.upper()}",
            "received_at": time.perf_counter(),
        })
        return web.json_response({"ok": True, "state": self.state.public_dict(), "darling": self.darling.status()})

    async def darling_output_mode(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid JSON"}, status=400)
        mode = str(data.get("mode", "")).strip().lower()
        if mode not in {"dry_run", "live"}:
            return web.json_response({"ok": False, "detail": "Mode must be dry_run or live"}, status=400)
        if self.state.input_source != "darling":
            return web.json_response({"ok": False, "detail": "Select Darling as the input source first"}, status=409)
        if mode == "live" and data.get("confirm") is not True:
            return web.json_response({"ok": False, "detail": "Live Darling output requires explicit confirmation"}, status=409)
        if self.state.neutral_latched and mode == "live":
            return web.json_response({"ok": False, "detail": "Resume Vector before enabling live Darling output"}, status=409)
        self.state.darling_output_mode = mode
        self.state.last_event = f"Darling output mode: {'live' if mode == 'live' else 'dry run'}"
        await self.log_queue.put({
            "type": "SETTING",
            "event": f"DARLING_OUTPUT_{mode.upper()}",
            "received_at": time.perf_counter(),
        })
        return web.json_response({"ok": True, "state": self.state.public_dict(), "darling": self.darling.status()})

    async def darling_page(self, request):
        return web.Response(text=DARLING_HTML, content_type="text/html")

    async def darling_status(self, request):
        data = self.darling.status()
        data.update({
            "vector_input_source": self.state.input_source,
            "vector_selected": self.state.input_source == "darling",
            "vector_output_mode": self.state.darling_output_mode,
            "vector_neutral_latched": self.state.neutral_latched,
            "vector_restim_connected": self.state.restim_connected,
            "vector_received_position": self.state.darling_received_position,
            "vector_preview_alpha": self.state.darling_preview_alpha,
            "vector_preview_beta": self.state.darling_preview_beta,
            "vector_preview_volume": self.state.darling_preview_volume,
            "vector_volume_equalisation_enabled": self.state.darling_volume_equalisation_enabled,
            "vector_volume_equalisation_target": self.state.darling_volume_equalisation_target,
            "vector_volume_equalisation_applied": self.state.darling_volume_equalisation_applied,
        })
        return web.json_response(data)

    async def darling_start_hold(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before starting Darling"},
                status=409,
            )
        try:
            data = await request.json()
            self.darling.start_hold(data)
        except (ValueError, TypeError) as exc:
            self.darling.reject(str(exc))
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_start_sweep(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before starting Darling"},
                status=409,
            )
        try:
            data = await request.json()
            self.darling.start_sweep(data)
        except (ValueError, TypeError) as exc:
            self.darling.reject(str(exc))
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_start_sine(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before starting Darling"},
                status=409,
            )
        try:
            data = await request.json()
            self.darling.start_sine(data)
        except (ValueError, TypeError) as exc:
            self.darling.reject(str(exc))
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_start_triangle(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before starting Darling"},
                status=409,
            )
        try:
            data = await request.json()
            self.darling.start_triangle(data)
        except (ValueError, TypeError) as exc:
            self.darling.reject(str(exc))
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_preset(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before applying a preset"},
                status=409,
            )
        try:
            data = await request.json()
            self.darling.apply_preset(
                waveform=data.get("waveform"),
                position=data.get("position"),
                intensity=data.get("intensity"),
                tempo=data.get("tempo"),
            )
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_continuous(self, request):
        if self.state.input_source == "darling" and self.state.neutral_latched:
            return web.json_response(
                {"ok": False, "detail": "Vector Hard Neutral is latched; Resume before changing Darling"},
                status=409,
            )
        try:
            data = await request.json()
            control = str(data.get("control", "")).lower()
            if control == "tempo" and data.get("stop"):
                self.darling.stop_tempo()
            elif control == "tempo":
                if "direction" in data and int(data.get("direction", 0)) != 0:
                    self.darling.adjust_tempo_relative(int(data.get("direction", 0)), str(data.get("strength", "normal")))
                else:
                    self.darling.adjust_tempo(float(data.get("delta", 0.0)))
            elif control == "intensity":
                self.darling.adjust_intensity(float(data.get("delta", 0.0)))
            else:
                raise ValueError("Continuous control must be tempo or intensity")
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_preset_baseline_capture(self, request):
        self.darling.capture_preset_baseline()
        return web.json_response(self.darling.status())

    async def darling_preset_baseline_restore(self, request):
        try:
            self.darling.restore_preset_baseline()
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.darling.status())

    async def darling_preset_step_back(self, request):
        try:
            self.darling.step_back_preset()
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=409)
        return web.json_response(self.darling.status())

    async def darling_preset_repeat(self, request):
        self.darling.repeat_preset()
        return web.json_response(self.darling.status())

    async def darling_smooth_stop(self, request):
        self.darling.smooth_stop()
        return web.json_response(self.darling.status())

    async def darling_return_centre(self, request):
        self.darling.return_to_centre()
        return web.json_response(self.darling.status())

    async def darling_stop(self, request):
        self.darling.hard_stop()
        return web.json_response(self.darling.status())

    async def index(self, request):
        return web.Response(text=CONTROL_PANEL_HTML, content_type="text/html")

    async def status(self, request):
        if (
            self.state.gwendolyn_live_active
            and self.state.gwendolyn_live_last_seen > 0.0
            and time.perf_counter() - self.state.gwendolyn_live_last_seen > 4.0
        ):
            self.state.gwendolyn_live_active = False
            self.state.gwendolyn_live_last_seen = 0.0
        return web.json_response(self.state.public_dict())

    async def texture_baseline_capture(self, request):
        self.state.texture_baseline = capture_texture_ranges(self.state)
        self.state.texture_baseline_captured = True
        self.state.texture_last_scene = "baseline_captured"
        self.state.texture_last_summary = "Session texture baseline captured"
        await self.log_queue.put({"type":"COMPANION","event":"TEXTURE BASELINE CAPTURED","received_at":time.perf_counter()})
        return web.json_response({"ok": True, "baseline": self.state.texture_baseline, "state": self.state.public_dict()})

    async def texture_baseline_restore(self, request):
        restored = restore_texture_baseline(self.state)
        await self.log_queue.put({"type":"COMPANION","event":"TEXTURE BASELINE RESTORED","received_at":time.perf_counter()})
        return web.json_response({"ok": True, "ranges": restored, "state": self.state.public_dict()})

    async def texture_hold(self, request):
        self.state.texture_last_scene = "hold"
        self.state.texture_last_summary = "Current texture ranges held"
        await self.log_queue.put({"type":"COMPANION","event":"TEXTURE HOLD","received_at":time.perf_counter()})
        return web.json_response({"ok": True, "ranges": capture_texture_ranges(self.state), "state": self.state.public_dict()})

    async def session_action(self, request):
        try:
            data = await request.json()
            action = str(data.get("action") or "")
            if action == "step_back":
                summary = step_back_session_history(self.state)
            elif action == "repeat_current":
                summary = repeat_current_session_action(self.state)
            else:
                raise ValueError("Unsupported session action")
        except ValueError as exc:
            return web.json_response(
                {"ok": False, "detail": str(exc)}, status=400
            )
        return web.json_response(
            {
                "ok": True,
                "action": action,
                "label": GWENDOLYN_TEXTURE_LABELS[action],
                "summary": summary,
                "history_depth": len(self.state.session_history),
                "state": self.state.public_dict(),
            }
        )

    async def volume_action(self, request):
        try:
            data = await request.json()
            action = str(data.get("action") or "")
            pair = apply_volume_window_action(self.state, action)
        except (ValueError, KeyError) as exc:
            return web.json_response(
                {"ok": False, "detail": str(exc)}, status=400
            )
        return web.json_response(
            {
                "ok": True,
                "action": action,
                "label": GWENDOLYN_TEXTURE_LABELS[action],
                "volume_range": list(pair),
                "summary": self.state.texture_last_summary,
                "state": self.state.public_dict(),
            }
        )

    async def texture_scene(self, request):
        data = await request.json()
        scene = str(data.get("scene", ""))
        if scene not in TEXTURE_SCENES:
            return web.json_response({"error": "unknown texture scene"}, status=400)
        if self.state.neutral_latched:
            return web.json_response({"error": "Hard Neutral is latched"}, status=409)
        changes = apply_texture_scene(self.state, scene)
        summary = self.state.texture_last_summary
        await self.log_queue.put({"type":"COMPANION","event":f"TEXTURE {scene}: {summary}","received_at":time.perf_counter()})
        return web.json_response({"ok": True, "scene": scene, "summary": summary, "changes": changes, "state": self.state.public_dict()})

    async def range_update(self, request):
        data = await request.json()
        channel = str(data.get("channel", ""))
        if channel not in CHANNELS:
            return web.json_response({"error": "unknown channel"}, status=400)
        minimum, maximum = set_channel_range(
            self.state, channel, data.get("minimum", 0), data.get("maximum", 100)
        )
        if channel == "pulse_frequency":
            start_p0_throughput_measurement(self.state)
        elif channel == "carrier_frequency":
            start_c0_throughput_measurement(self.state)
        elif channel == "pulse_width":
            start_p1_throughput_measurement(self.state)
        elif channel == "rise_time":
            start_p3_throughput_measurement(self.state)
        self.state.last_event = f"RANGE {channel}={minimum}-{maximum}"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def trim_range(self, request):
        data = await request.json()
        channel = str(data.get("channel", ""))
        if channel not in CHANNELS:
            return web.json_response({"error": "unknown channel"}, status=400)
        delta = max(-5, min(5, int(data.get("delta", 0))))
        new_low, new_high = shift_channel_range(self.state, channel, delta)
        if channel == "pulse_frequency":
            start_p0_throughput_measurement(self.state)
        elif channel == "carrier_frequency":
            start_c0_throughput_measurement(self.state)
        elif channel == "pulse_width":
            start_p1_throughput_measurement(self.state)
        elif channel == "rise_time":
            start_p3_throughput_measurement(self.state)
        self.state.last_event = f"TRIM {channel} {delta:+d}% -> {new_low}-{new_high}"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())


    async def c0_slew_rate(self, request):
        try:
            data = await request.json()
            rate = float(data.get("rate_pct_per_s"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return web.json_response({"error": "invalid_rate", "detail": "rate_pct_per_s must be a number"}, status=400)
        if not math.isfinite(rate) or rate < 1.0 or rate > 100.0:
            return web.json_response({"error": "invalid_rate", "detail": "C0 slew must be between 1 and 100 percentage points per second"}, status=400)
        self.state.frequency_slew_pct_per_s = rate
        self.state.c0_diag_status = f"C0 slew set to {rate:g}%/s — change the C0 range to measure"
        self.state.last_event = f"C0_SLEW {rate:g}%/s"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p1_slew_rate(self, request):
        try:
            data = await request.json()
            rate = float(data.get("rate_pct_per_s"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return web.json_response({"error": "invalid_rate", "detail": "rate_pct_per_s must be a number"}, status=400)
        if not math.isfinite(rate) or rate < 1.0 or rate > 100.0:
            return web.json_response({"error": "invalid_rate", "detail": "P1 slew must be between 1 and 100 percentage points per second"}, status=400)
        self.state.p1_slew_pct_per_s = rate
        self.state.p1_diag_status = f"P1 slew set to {rate:g}%/s — change the P1 range to measure"
        self.state.last_event = f"P1_SLEW {rate:g}%/s"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p3_slew_rate(self, request):
        try:
            data = await request.json()
            rate = float(data.get("rate_pct_per_s"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return web.json_response({"error": "invalid_rate", "detail": "rate_pct_per_s must be a number"}, status=400)
        if not math.isfinite(rate) or rate < 1.0 or rate > 100.0:
            return web.json_response({"error": "invalid_rate", "detail": "P3 slew must be between 1 and 100 percentage points per second"}, status=400)
        self.state.p3_slew_pct_per_s = rate
        self.state.p3_diag_status = f"P3 slew set to {rate:g}%/s — change the P3 range to measure"
        self.state.last_event = f"P3_SLEW {rate:g}%/s"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p0_slew_rate(self, request):
        try:
            data = await request.json()
            rate = float(data.get("rate_pct_per_s"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return web.json_response({"error": "invalid_rate", "detail": "rate_pct_per_s must be a number"}, status=400)
        if not math.isfinite(rate) or rate < 1.0 or rate > 100.0:
            return web.json_response({"error": "invalid_rate", "detail": "P0 slew must be between 1 and 100 percentage points per second"}, status=400)
        self.state.p0_slew_pct_per_s = rate
        self.state.p0_diag_status = f"P0 slew set to {rate:g}%/s — change the P0 range to measure"
        self.state.last_event = f"P0_SLEW {rate:g}%/s"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())



    async def p0_release_rate(self, request):
        try:
            data = await request.json()
            release_s = float(data.get("release_s"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return web.json_response({"error": "invalid_release", "detail": "release_s must be a number"}, status=400)
        if release_s not in {0.10, 0.30, 0.75, 1.50}:
            return web.json_response({"error": "invalid_release", "detail": "P0 release must be 0.10, 0.30, 0.75, or 1.50 seconds"}, status=400)
        if self.p0_bank is None:
            return web.json_response({"error": "unavailable", "detail": "P0 generator is unavailable"}, status=503)
        self.p0_bank.set_release(release_s, time.perf_counter())
        self.state.p0_release_s = release_s
        self.state.last_event = f"P0_RELEASE {release_s:.2f}s"
        await self.log_queue.put({"type":"SETTING","event":self.state.last_event,"received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p0_capture_start(self, request):
        reset_p0_waveform_capture(self.state)
        self.state.last_event = "P0 waveform capture started"
        await self.log_queue.put({"type":"SETTING","event":"P0_CAPTURE_STARTED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p0_capture_stop(self, request):
        stop_p0_waveform_capture(self.state, "Stopped by operator")
        self.state.last_event = "P0 waveform capture stopped"
        await self.log_queue.put({"type":"SETTING","event":"P0_CAPTURE_STOPPED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p0_capture_csv(self, request):
        # Legacy core fields remain present: raw_generated_pct,transmitted_pct,tracking_error_pct
        fields = [
            "elapsed_s", "estimated_script_time_s", "mfp_command_count", "l0",
            "normalised_speed", "p0_shaped_activity", "p0_slow_activity",
            "raw_generated_pct", "transmitted_pct", "tracking_error_pct",
        ]
        output = [",".join(fields)]
        for row in self.state.p0_capture_samples:
            output.append(",".join(str(row[name]) for name in fields))
        headers = {"Content-Disposition": 'attachment; filename="vector_p0_waveform_capture.csv"'}
        return web.Response(text="\n".join(output) + "\n", content_type="text/csv", headers=headers)


    async def c0_capture_start(self, request):
        reset_c0_waveform_capture(self.state)
        self.state.last_event = "C0 waveform capture started"
        await self.log_queue.put({"type":"SETTING","event":"C0_CAPTURE_STARTED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def c0_capture_stop(self, request):
        stop_c0_waveform_capture(self.state, "Stopped by operator")
        self.state.last_event = "C0 waveform capture stopped"
        await self.log_queue.put({"type":"SETTING","event":"C0_CAPTURE_STOPPED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def c0_capture_csv(self, request):
        fields = ["elapsed_s","estimated_script_time_s","mfp_command_count","l0","normalised_speed","c0_candidate_a_pct","c0_candidate_b_pct","c0_candidate_c_pct","raw_generated_pct","transmitted_pct","tracking_error_pct"]
        output = [",".join(fields)]
        for row in self.state.c0_capture_samples:
            output.append(",".join(str(row[name]) for name in fields))
        headers = {"Content-Disposition": 'attachment; filename="vector_c0_waveform_capture.csv"'}
        return web.Response(text="\n".join(output)+"\n", content_type="text/csv", headers=headers)


    async def p1_capture_start(self, request):
        reset_p1_waveform_capture(self.state)
        self.state.last_event = "P1 waveform capture started"
        await self.log_queue.put({"type":"SETTING","event":"P1_CAPTURE_STARTED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p1_capture_stop(self, request):
        stop_p1_waveform_capture(self.state, "Stopped by operator")
        self.state.last_event = "P1 waveform capture stopped"
        await self.log_queue.put({"type":"SETTING","event":"P1_CAPTURE_STOPPED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def p1_capture_csv(self, request):
        fields = ["elapsed_s","estimated_script_time_s","mfp_command_count","l0","normalised_speed","p1_direct_pct","p1_gated_pct","p1_smoothed_pct","raw_generated_pct","transmitted_pct","tracking_error_pct"]
        output = [",".join(fields)]
        for row in self.state.p1_capture_samples:
            output.append(",".join(str(row[name]) for name in fields))
        headers = {"Content-Disposition": 'attachment; filename="vector_p1_waveform_capture.csv"'}
        return web.Response(text="\n".join(output)+"\n", content_type="text/csv", headers=headers)

    async def restore_defaults(self, request):
        restore_default_ranges(self.state)
        self.state.last_event = "Startup ranges restored"
        await self.log_queue.put({"type":"SETTING","event":"RESTORE_DEFAULTS","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def latch_neutral(self, source: str) -> None:
        now = time.perf_counter()
        was_latched = self.state.neutral_latched
        self.state.neutral_latched = True
        self.darling.hard_stop()
        self.state.darling_running = False
        if self.state.input_source == "darling":
            self.state.darling_output_mode = "dry_run"
        self.target.set_target(0.5, 250, now)
        neutral_p0 = self.state.pulse_frequency_min_pct / 100.0
        neutral_c0 = self.state.carrier_frequency_min_pct / 100.0
        neutral_p1 = self.state.pulse_width_min_pct / 100.0
        neutral_p3 = self.state.rise_time_min_pct / 100.0
        self.latest.update(now, 0.5, 0.5, 0.0, neutral_p0, neutral_c0, neutral_p1, neutral_p3)
        self.state.alpha, self.state.beta, self.state.volume = 0.5, 0.5, 0.0
        self.state.pulse_frequency_transmitted = neutral_p0 if self.state.live_p0_enabled else 0.0
        self.state.carrier_frequency_transmitted = neutral_c0 if self.state.live_c0_enabled else 0.0
        self.state.pulse_width_transmitted = neutral_p1 if self.state.live_p1_enabled else 0.0
        self.state.rise_time_transmitted = neutral_p3 if self.state.live_p3_enabled else 0.0
        self.state.last_event = f"Hard Neutral latched from {source}"
        if self.reporter and not was_latched:
            self.reporter.emit("Hard Neutral latched.")
        await self.log_queue.put({"type":"SETTING","event":f"HARD_NEUTRAL_{source.upper()}","received_at":now})

    async def neutral(self, request):
        await self.latch_neutral("browser")
        return web.json_response(self.state.public_dict())

    async def invert_input(self, request):
        data = await request.json()
        enabled = bool(data.get("enabled", False))
        if enabled != self.state.invert_input:
            self.state.invert_input = enabled
            self.engine.reset_input_history()
            mode = "INVERTED" if enabled else "NORMAL"
            self.state.last_event = f"Input orientation: {mode.lower()}"
            await self.log_queue.put({"type":"SETTING","event":f"INPUT_ORIENTATION_{mode}","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def logging(self, request):
        data = await request.json()
        enabled = bool(data.get("enabled", True))
        self.state.logging_enabled = enabled
        self.state.last_event = f"Logging {'enabled' if enabled else 'disabled'}"
        if self.reporter:
            if enabled:
                suffix = f": {self.log_filename}" if self.log_filename else ""
                self.reporter.emit(f"Logging enabled{suffix}.")
            else:
                self.reporter.emit("Logging disabled.")
        if enabled:
            await self.log_queue.put({"type":"SETTING","event":"LOGGING_ENABLED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())

    async def safe_exit(self, request):
        await self.latch_neutral("safe_exit")
        self.state.shutdown_requested = True
        self.state.shutdown_reason = "Safe exit requested from browser"
        self.state.last_event = "Neutral sent — shutting down"
        if self.reporter:
            self.reporter.emit("Safe exit requested. Neutral sent; shutting down...")
        await self.log_queue.put({"type":"SETTING","event":"SAFE_EXIT_REQUESTED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())



    async def companion_interpret(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
        try:
            action = interpret_companion_text(self.state, data.get("text", ""))
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": "unsupported_instruction", "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "action": action, "executed": False})


    async def companion_validate_proposal(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json", "detail": "Enter valid JSON"}, status=400)
        try:
            action = validate_ai_companion_proposal(self.state, data)
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": "invalid_proposal", "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "action": action, "executed": False})

    async def companion_ai_status(self, request):
        key_available = bool(os.getenv("OPENAI_API_KEY", "").strip())
        model = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip() or "gpt-5-mini"
        return web.json_response({
            "ok": True,
            "connected": key_available,
            "model": model,
            "mode": "proposal_only",
        })

    async def companion_ai_transcribe(self, request):
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            return web.json_response({"ok": False, "error": "api_key_missing", "detail": "OPENAI_API_KEY is not available to this Vector process"}, status=503)
        model = os.getenv("OPENAI_TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe").strip() or "gpt-4o-mini-transcribe"
        try:
            reader = await request.multipart()
            field = await reader.next()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_audio", "detail": "Upload one microphone recording"}, status=400)
        if field is None or field.name != "audio":
            return web.json_response({"ok": False, "error": "audio_missing", "detail": "No microphone recording was received"}, status=400)
        content_type = str(field.headers.get("Content-Type", "audio/webm")).split(";", 1)[0]
        filename = Path(field.filename or "gwendolyn.webm").name
        chunks = []
        total = 0
        while True:
            chunk = await field.read_chunk(size=64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > 10 * 1024 * 1024:
                return web.json_response({"ok": False, "error": "audio_too_large", "detail": "Recording exceeds the 10 MB prototype limit"}, status=413)
            chunks.append(chunk)
        audio = b"".join(chunks)
        if len(audio) < 500:
            return web.json_response({"ok": False, "error": "audio_empty", "detail": "The recording contained no usable audio"}, status=400)
        form = FormData()
        form.add_field("model", model)
        form.add_field("response_format", "json")
        form.add_field("file", audio, filename=filename, content_type=content_type)
        started_at = time.perf_counter()
        try:
            timeout = ClientTimeout(total=45)
            async with ClientSession(timeout=timeout) as session:
                async with session.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {key}"},
                    data=form,
                ) as response:
                    raw = await response.text()
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        payload = {}
                    if response.status >= 400:
                        detail = payload.get("error", {}).get("message") if isinstance(payload.get("error"), dict) else None
                        return web.json_response({"ok": False, "error": "transcription_error", "detail": detail or f"OpenAI transcription returned HTTP {response.status}"}, status=502)
        except asyncio.TimeoutError:
            return web.json_response({"ok": False, "error": "transcription_timeout", "detail": "Transcription timed out; no instruction was submitted"}, status=504)
        except Exception as exc:
            return web.json_response({"ok": False, "error": "transcription_unavailable", "detail": f"Transcription connection failed: {exc}"}, status=502)
        text = str(payload.get("text") or "").strip()
        if not text:
            return web.json_response({"ok": False, "error": "empty_transcript", "detail": "No speech was recognised"}, status=422)
        latency_ms = round((time.perf_counter() - started_at) * 1000)
        record_companion_action(self.state, f"VOICE_TRANSCRIBED {latency_ms}ms")
        return web.json_response({"ok": True, "text": text[:500], "model": model, "latency_ms": latency_ms, "executed": False, "audio_saved": False})

    async def companion_ai_propose(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json", "detail": "Enter a valid request"}, status=400)
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            return web.json_response({"ok": False, "error": "api_key_missing", "detail": "OPENAI_API_KEY is not available to this Vector process"}, status=503)
        model = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip() or "gpt-5-mini"
        try:
            api_request = build_openai_companion_request(self.state, data.get("text", ""), model)
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": "invalid_instruction", "detail": str(exc)}, status=400)
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        started_at = time.perf_counter()
        retry_count = 0
        payload = {}
        try:
            timeout = ClientTimeout(total=30)
            async with ClientSession(timeout=timeout) as session:
                for attempt in range(2):
                    async with session.post("https://api.openai.com/v1/responses", headers=headers, json=api_request) as response:
                        raw = await response.text()
                        try:
                            payload = json.loads(raw)
                        except json.JSONDecodeError:
                            payload = {}
                        if response.status < 400:
                            break
                        detail = payload.get("error", {}).get("message") if isinstance(payload.get("error"), dict) else None
                        transient = response.status == 429 or response.status >= 500
                        if transient and attempt == 0:
                            retry_count = 1
                            await asyncio.sleep(1.0)
                            continue
                        latency_ms = round((time.perf_counter() - started_at) * 1000)
                        record_companion_action(self.state, f"AI_PROPOSAL_FAILED HTTP_{response.status} {latency_ms}ms RETRIES_{retry_count}")
                        return web.json_response({"ok": False, "error": "openai_error", "detail": detail or f"OpenAI API returned HTTP {response.status}; retried {retry_count} time(s)"}, status=502)
        except asyncio.TimeoutError:
            latency_ms = round((time.perf_counter() - started_at) * 1000)
            record_companion_action(self.state, f"AI_PROPOSAL_TIMEOUT {latency_ms}ms")
            return web.json_response({"ok": False, "error": "openai_timeout", "detail": "The OpenAI request timed out; no action was taken"}, status=504)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started_at) * 1000)
            record_companion_action(self.state, f"AI_PROPOSAL_UNAVAILABLE {latency_ms}ms")
            return web.json_response({"ok": False, "error": "openai_unavailable", "detail": f"OpenAI connection failed: {exc}"}, status=502)
        latency_ms = round((time.perf_counter() - started_at) * 1000)
        try:
            proposal = parse_openai_companion_proposal(payload)
            if proposal.get("action") == "clarify":
                explanation = str(proposal.get("explanation") or "Please clarify the instruction.").strip()[:240]
                record_companion_action(self.state, f"AI_CLARIFICATION {latency_ms}ms RETRIES_{retry_count}")
                return web.json_response({"ok": True, "proposal_available": False, "clarification": explanation, "model": model, "latency_ms": latency_ms, "retry_count": retry_count})
            action = validate_ai_companion_proposal(self.state, proposal)
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": "invalid_ai_proposal", "detail": str(exc)}, status=502)
        record_companion_action(self.state, f"AI_PROPOSAL_VALIDATED {action['kind'].upper()} {latency_ms}ms RETRIES_{retry_count}")
        return web.json_response({
            "ok": True,
            "proposal_available": True,
            "proposal": proposal,
            "action": action,
            "model": model,
            "latency_ms": latency_ms,
            "retry_count": retry_count,
            "executed": False,
        })

    async def companion_state(self, request):
        now = time.perf_counter()
        ceiling = update_companion_volume_ceiling(self.state, now)
        if self.state.companion_volume_transition_active and self.state.companion_volume_transition_seconds > 0:
            elapsed = max(0.0, now - self.state.companion_volume_transition_started_at)
            transition_progress = min(100.0, 100.0 * elapsed / self.state.companion_volume_transition_seconds)
        else:
            transition_progress = 100.0
        return web.json_response({
            "api_version": "g0.1",
            "vector_connected": True,
            "restim_connected": self.state.restim_connected,
            "mfp_connected": self.state.mfp_connected,
            "output_state": "hard_neutral" if self.state.neutral_latched else "running",
            "hard_neutral": self.state.neutral_latched,
            "volume": {
                "enabled": self.state.live_volume_enabled,
                "operator_min_percent": self.state.volume_min_pct,
                "operator_max_percent": self.state.volume_max_pct,
                "companion_ceiling_percent": round(ceiling, 3),
                "companion_target_percent": self.state.companion_volume_target_pct,
                "transition_seconds": self.state.companion_volume_transition_seconds,
                "transition_active": self.state.companion_volume_transition_active,
                "transition_progress_percent": round(transition_progress, 1),
                "live_percent": round(self.state.volume * 100.0, 3),
            },
            "allowed_actions": ["set_volume_target", "hard_neutral"],
            "last_companion_action": self.state.companion_last_action,
            "last_companion_action_at": self.state.companion_last_action_at,
            "companion_action_log": list(self.state.companion_action_log),
        })

    async def companion_volume_target(self, request):
        if self.state.neutral_latched:
            return web.json_response({"ok": False, "error": "hard_neutral_latched"}, status=409)
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
        now = time.perf_counter()
        try:
            set_companion_volume_target(
                self.state, data.get("target_percent"), data.get("transition_seconds", 0.0), now
            )
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": "invalid_request", "detail": str(exc)}, status=400)
        action = (
            f"VOLUME_TARGET {self.state.companion_volume_target_pct:.1f}% "
            f"OVER {self.state.companion_volume_transition_seconds:.1f}s"
        )
        record_companion_action(self.state, action, now)
        self.state.last_event = "Companion " + self.state.companion_last_action
        await self.log_queue.put({
            "type": "COMPANION", "event": self.state.companion_last_action, "received_at": now
        })
        return web.json_response({
            "ok": True,
            "accepted_target_percent": self.state.companion_volume_target_pct,
            "transition_seconds": self.state.companion_volume_transition_seconds,
            "operator_min_percent": self.state.volume_min_pct,
            "operator_max_percent": self.state.volume_max_pct,
        })

    async def companion_hard_neutral(self, request):
        now = time.perf_counter()
        await self.latch_neutral("companion")
        record_companion_action(self.state, "HARD_NEUTRAL", now)
        self.state.last_event = "Companion HARD_NEUTRAL — local Resume required"
        await self.log_queue.put({"type": "COMPANION", "event": "HARD_NEUTRAL", "received_at": now})
        return web.json_response({
            "ok": True,
            "hard_neutral": True,
            "detail": "Hard Neutral latched. Resume is available only from the local operator control.",
        })

    async def live_volume(self, request):
        data = await request.json()
        enabled = bool(data.get("enabled", False))
        if enabled != self.state.live_volume_enabled:
            self.state.live_volume_enabled = enabled
            self.latest.volume_live = enabled
            now = time.perf_counter()
            if enabled:
                self.state.last_event = "Live V0 enabled"
                event = "LIVE_V0_ENABLED"
            else:
                self.latest.volume_disable_pending = 0.0
                self.state.volume = 0.0
                self.state.last_event = "Live V0 disabled; sent zero once, then V0 removed"
                event = "LIVE_V0_DISABLED_ZERO_ONCE"
            await self.log_queue.put({"type":"SETTING","event":event,"received_at":now})
            if self.reporter:
                self.reporter.emit(self.state.last_event + ".")
        return web.json_response(self.state.public_dict())

    async def live_p0(self, request):
        data = await request.json()
        enabled = bool(data.get("enabled", False))
        if enabled != self.state.live_p0_enabled:
            self.state.live_p0_enabled = enabled
            self.latest.p0_live = enabled
            now = time.perf_counter()
            if enabled:
                self.state.last_event = "Live P0 enabled"
                event = "LIVE_P0_ENABLED"
            else:
                safe_minimum = self.state.pulse_frequency_min_pct / 100.0
                self.latest.p0_disable_pending = safe_minimum
                self.state.pulse_frequency_transmitted = safe_minimum
                self.state.last_event = f"Live P0 disabled; sent minimum {self.state.pulse_frequency_min_pct}% once"
                event = f"LIVE_P0_DISABLED_SAFE_{self.state.pulse_frequency_min_pct}"
            await self.log_queue.put({"type":"SETTING","event":event,"received_at":now})
            if self.reporter:
                self.reporter.emit(self.state.last_event + ".")
        return web.json_response(self.state.public_dict())

    async def live_c0(self, request):
        data = await request.json()
        enabled = bool(data.get("enabled", False))
        if enabled != self.state.live_c0_enabled:
            self.state.live_c0_enabled = enabled
            self.latest.c0_live = enabled
            now = time.perf_counter()
            if enabled:
                self.state.last_event = "Live C0 enabled (Hybrid B)"
                event = "LIVE_C0_ENABLED"
            else:
                safe_minimum = self.state.carrier_frequency_min_pct / 100.0
                self.latest.c0_disable_pending = safe_minimum
                self.state.carrier_frequency_transmitted = safe_minimum
                self.state.last_event = f"Live C0 disabled; sent minimum {self.state.carrier_frequency_min_pct}% once"
                event = f"LIVE_C0_DISABLED_SAFE_{self.state.carrier_frequency_min_pct}"
            await self.log_queue.put({"type":"SETTING","event":event,"received_at":now})
            if self.reporter:
                self.reporter.emit(self.state.last_event + ".")
        return web.json_response(self.state.public_dict())

    async def live_p1(self, request):
        data = await request.json(); enabled = bool(data.get("enabled", False))
        if enabled != self.state.live_p1_enabled:
            self.state.live_p1_enabled = enabled; self.latest.p1_live = enabled; now = time.perf_counter()
            if enabled: event = "LIVE_P1_ENABLED"; self.state.last_event = "Live P1 enabled"
            else:
                safe = self.state.pulse_width_min_pct / 100.0; self.latest.p1_disable_pending = safe; event = "LIVE_P1_DISABLED"; self.state.last_event = "Live P1 disabled"
            await self.log_queue.put({"type":"SETTING","event":event,"received_at":now})
            if self.reporter:
                self.reporter.emit(self.state.last_event + ".")
        return web.json_response(self.state.public_dict())

    async def live_p3(self, request):
        data = await request.json(); enabled = bool(data.get("enabled", False))
        if enabled != self.state.live_p3_enabled:
            self.state.live_p3_enabled = enabled; self.latest.p3_live = enabled; now = time.perf_counter()
            if enabled: event = "LIVE_P3_ENABLED"; self.state.last_event = "Live P3 enabled"
            else:
                safe = self.state.rise_time_min_pct / 100.0; self.latest.p3_disable_pending = safe; event = "LIVE_P3_DISABLED"; self.state.last_event = "Live P3 disabled"
            await self.log_queue.put({"type":"SETTING","event":event,"received_at":now})
            if self.reporter:
                self.reporter.emit(self.state.last_event + ".")
        return web.json_response(self.state.public_dict())

    async def resume(self, request):
        self.state.neutral_latched = False
        self.state.last_event = "Output resumed"
        if self.reporter:
            self.reporter.emit("Output resumed.")
        await self.log_queue.put({"type":"SETTING","event":"OUTPUT_RESUMED","received_at":time.perf_counter()})
        return web.json_response(self.state.public_dict())


class ButtplugServer:
    def __init__(self, target: LiveTarget, host: str, port: int, log_queue: asyncio.Queue, reporter=None):
        self.target = target
        self.reporter = reporter
        self.host = host
        self.port = port
        self.log_queue = log_queue
        self.runner = None
        self.client_count = 0

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/", self.handle_ws)
        app.router.add_get("/buttplug", self.handle_ws)
        app.router.add_route("*", "/{tail:.*}", self.handle_ws)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        site = web.TCPSite(self.runner, self.host, self.port)
        await site.start()

    async def stop(self) -> None:
        if self.runner:
            await self.runner.cleanup()

    async def handle_ws(self, request):
        ws = web.WebSocketResponse(
            protocols=("buttplug.org-v3", "buttplug-v3", "buttplug.org-v2")
        )
        await ws.prepare(request)
        self.client_count += 1
        if self.client_count == 1:
            self.target.reset_script_timeline()
        if self.reporter:
            self.reporter.emit("MFP connected.")
        await self.log_queue.put({"type": "INPUT_CLIENT", "event": "CONNECTED"})
        try:
            async for msg in ws:
                if msg.type != web.WSMsgType.TEXT:
                    continue
                try:
                    payload = json.loads(msg.data)
                except Exception:
                    continue
                replies = []
                if isinstance(payload, list):
                    for item in payload:
                        if not isinstance(item, dict) or len(item) != 1:
                            continue
                        name, body = next(iter(item.items()))
                        reply = await self.dispatch(name, body or {})
                        if reply:
                            replies.append(reply)
                if replies:
                    await ws.send_str(json.dumps(replies))
        finally:
            self.client_count = max(0, self.client_count - 1)
            if self.reporter:
                self.reporter.emit("MFP disconnected.")
            await self.log_queue.put({"type": "INPUT_CLIENT", "event": "DISCONNECTED"})
        return ws

    async def dispatch(self, name: str, body: dict):
        msg_id = body.get("Id", 0)

        if name == "RequestServerInfo":
            return {"ServerInfo": {
                "Id": msg_id,
                "ServerName": "ReStim Vector",
                "MessageVersion": 3,
                "MaxPingTime": 0,
            }}
        if name == "Ping":
            return {"Ok": {"Id": msg_id}}
        if name == "RequestDeviceList":
            return {"DeviceList": {
                "Id": msg_id,
                "Devices": [SYNTHETIC_DEVICE],
            }}
        if name in ("StartScanning", "StopScanning"):
            return {"Ok": {"Id": msg_id}}
        if name in ("StopAllDevices", "StopDeviceCmd"):
            now = time.perf_counter()
            self.target.set_target(0.5, 250, now)
            return {"Ok": {"Id": msg_id}}
        if name == "LinearCmd":
            vectors = body.get("Vectors") or []
            for vector in vectors:
                try:
                    pos = float(vector.get("Position", 0.5))
                    duration = int(vector.get("Duration", 100))
                except Exception:
                    continue
                now = time.perf_counter()
                self.target.set_target(pos, duration, now)
                await self.log_queue.put({
                    "type": "INPUT",
                    "received_at": now,
                    "position": clamp01(pos),
                    "duration_ms": max(1, duration),
                })
            return {"Ok": {"Id": msg_id}}

        if name == "ScalarCmd":
            # Advertised only to mirror Restim Companion exactly. L0 should be
            # mapped to LinearCmd/Position. Scalar input is acknowledged but is
            # not used as the motion source.
            return {"Ok": {"Id": msg_id}}

        return {"Ok": {"Id": msg_id}}



class ReStimConnectionManager:
    """Maintain a persistent ReStim connection without terminating the operator UI."""

    def __init__(self, url, state, latest, log_queue, reporter, stop_event, retry_seconds=5.0):
        self.url = url
        self.state = state
        self.latest = latest
        self.log_queue = log_queue
        self.reporter = reporter
        self.stop_event = stop_event
        self.retry_seconds = max(1.0, float(retry_seconds))
        self.websocket = None
        self._send_lock = asyncio.Lock()
        self._connected_event = asyncio.Event()

    async def run(self):
        first_attempt = True
        while not self.stop_event.is_set() and not self.state.shutdown_requested:
            if not first_attempt:
                self.reporter.emit(f"ReStim disconnected — retrying in {self.retry_seconds:.0f} seconds...")
                self.state.last_event = "ReStim disconnected — retrying"
                try:
                    await asyncio.wait_for(self.stop_event.wait(), timeout=self.retry_seconds)
                    break
                except asyncio.TimeoutError:
                    pass
            first_attempt = False
            try:
                websocket = await websockets.connect(
                    self.url,
                    open_timeout=5,
                    close_timeout=2,
                    max_queue=1,
                    ping_interval=10,
                    ping_timeout=5,
                )
            except Exception:
                self.state.restim_connected = False
                self._connected_event.clear()
                continue

            self.websocket = websocket
            self.reporter.emit("ReStim connected. Initialising output state...")
            try:
                await self._initialise_output()
                self.state.restim_connected = True
                self._connected_event.set()
                while not self.stop_event.is_set() and not self.state.shutdown_requested:
                    # A lightweight ping catches a closed peer even if no output is being sent.
                    try:
                        pong = await websocket.ping()
                        await asyncio.wait_for(pong, timeout=3.0)
                    except Exception:
                        break
                    try:
                        await asyncio.wait_for(self.stop_event.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        pass
            finally:
                if self.state.restim_connected:
                    self.reporter.emit("ReStim disconnected.")
                self.state.restim_connected = False
                self._connected_event.clear()
                self.websocket = None
                try:
                    await websocket.close()
                except Exception:
                    pass

    async def _initialise_output(self):
        startup_interval_ms = 250
        neutral_command = format_tcode(0.5, 0.5, 0.0, startup_interval_ms)
        startup_volume = self.state.volume_min_pct / 100.0
        startup_command = format_tcode(0.5, 0.5, startup_volume, startup_interval_ms)
        await self._send_raw(neutral_command)
        await self.log_queue.put({"type":"SETTING","event":"RESTIM_INITIAL_NEUTRAL","received_at":time.perf_counter()})
        await asyncio.sleep(0.10)
        self.latest.update(time.perf_counter(), 0.5, 0.5, startup_volume)
        self.state.alpha = 0.5
        self.state.beta = 0.5
        self.state.volume = startup_volume
        for _ in range(3):
            await self._send_raw(startup_command)
            await asyncio.sleep(0.04)
        await self.log_queue.put({"type":"SETTING","event":f"RESTIM_INITIAL_STATE_V0_{self.state.volume_min_pct}","received_at":time.perf_counter()})
        self.state.last_event = f"ReStim initialised at Volume {self.state.volume_min_pct}% — waiting for MFP"
        self.reporter.emit(f"ReStim initialised: neutral, then V0 {self.state.volume_min_pct}%. Waiting for MFP...")

    async def _send_raw(self, command):
        async with self._send_lock:
            if self.websocket is None:
                return False
            await self.websocket.send(command)
            return True

    async def send(self, command):
        websocket = self.websocket
        if websocket is None or not self.state.restim_connected:
            return False
        try:
            return await self._send_raw(command)
        except Exception:
            self.state.restim_connected = False
            self._connected_event.clear()
            try:
                await websocket.close()
            except Exception:
                pass
            return False

    async def send_neutral(self, repeats=5):
        p0 = self.state.pulse_frequency_min_pct / 100.0 if self.state.live_p0_enabled else None
        c0 = self.state.carrier_frequency_min_pct / 100.0 if self.state.live_c0_enabled else None
        p1 = self.state.pulse_width_min_pct / 100.0 if self.state.live_p1_enabled else None
        p3 = self.state.rise_time_min_pct / 100.0 if self.state.live_p3_enabled else None
        command = format_tcode(0.5, 0.5, 0.0, 250, p0, c0, p1, p3)
        for _ in range(repeats):
            if not await self.send(command):
                break
            await asyncio.sleep(0.04)

    async def stop(self):
        await self.send_neutral()
        websocket = self.websocket
        self.websocket = None
        self.state.restim_connected = False
        self._connected_event.clear()
        if websocket is not None:
            try:
                await websocket.close()
            except Exception:
                pass


async def sender_loop(websocket, state: LatestState, control_state: ControlState, get_rate, log_queue, stop_event):
    last_sequence = -1
    next_send = time.perf_counter()
    while not stop_event.is_set():
        rate = get_rate()
        period = 1.0 / rate
        now = time.perf_counter()
        if now < next_send:
            await asyncio.sleep(min(next_send - now, 0.005))
            continue

        sequence = state.sequence
        superseded = max(0, sequence - last_sequence - 1)
        interval_ms = max(1, int(round(1000.0 / rate)))
        if state.volume_disable_pending is not None:
            volume_to_send = state.volume_disable_pending
            state.volume_disable_pending = None
        elif state.volume_live:
            volume_to_send = state.volume
        else:
            volume_to_send = None
        if state.p0_disable_pending is not None:
            p0_to_send = state.p0_disable_pending
            state.p0_disable_pending = None
        elif state.p0_live:
            p0_to_send = state.pulse_frequency
        else:
            p0_to_send = None
        if state.c0_disable_pending is not None:
            c0_to_send = state.c0_disable_pending
            state.c0_disable_pending = None
        elif state.c0_live:
            c0_to_send = state.carrier_frequency
        else:
            c0_to_send = None
        if state.p1_disable_pending is not None:
            p1_to_send = state.p1_disable_pending; state.p1_disable_pending = None
        elif state.p1_live: p1_to_send = state.pulse_width
        else: p1_to_send = None
        if state.p3_disable_pending is not None:
            p3_to_send = state.p3_disable_pending; state.p3_disable_pending = None
        elif state.p3_live: p3_to_send = state.rise_time
        else: p3_to_send = None
        command = format_tcode(state.alpha, state.beta, volume_to_send, interval_ms, p0_to_send, c0_to_send, p1_to_send, p3_to_send)
        started = time.perf_counter()
        sent = await websocket.send(command)
        finished = time.perf_counter()
        if not sent:
            next_send = finished + period
            await asyncio.sleep(min(period, 0.05))
            continue

        update_p0_sent_diagnostic(control_state, p0_to_send, finished)

        await log_queue.put({
            "type": "SEND",
            "sequence": sequence,
            "generated_at": state.generated_at,
            "send_started": started,
            "send_finished": finished,
            "send_rate_hz": rate,
            "superseded": superseded,
            "command": command,
        })
        last_sequence = sequence
        next_send += period
        if finished - next_send > period:
            next_send = finished + period




class ConditionalCsvWriter:
    """Drop rows while runtime logging is disabled, without disturbing live processing."""
    def __init__(self, writer, enabled):
        self._writer = writer
        self._enabled = enabled

    def writeheader(self):
        return self._writer.writeheader()

    def writerow(self, row):
        if self._enabled():
            return self._writer.writerow(row)
        return None

async def run(args) -> int:
    target = LiveTarget()
    darling = DarlingMotionEngine()
    engine = PresetEngine(
        full_scale_speed=args.full_scale_speed,
        initial_preset=args.initial_preset,
    )
    latest = LatestState()
    p0_bank = P0CandidateBank()
    c0_bank = C0CandidateBank()
    p1p3_bank = P1P3CandidateBank()
    volume_response = AsymmetricResponse(
        attack_s=args.volume_attack_ms / 1000.0,
        release_s=args.volume_release_ms / 1000.0,
        initial=0.0,
    )
    log_queue: asyncio.Queue = asyncio.Queue()
    control_state = ControlState()
    reporter = ConsoleReporter(heartbeat_seconds=30.0)
    p0_slew = SlewLimiter(rate_per_second=control_state.p0_slew_pct_per_s / 100.0, initial=control_state.pulse_frequency_min_pct / 100.0)
    c0_slew = SlewLimiter(rate_per_second=control_state.frequency_slew_pct_per_s / 100.0, initial=control_state.carrier_frequency_min_pct / 100.0)
    p1_slew = SlewLimiter(rate_per_second=control_state.p1_slew_pct_per_s / 100.0, initial=control_state.pulse_width_min_pct / 100.0)
    p3_slew = SlewLimiter(rate_per_second=control_state.p3_slew_pct_per_s / 100.0, initial=control_state.rise_time_min_pct / 100.0)
    stop_event = asyncio.Event()
    send_rate = 25.0
    confirmation_text = ""
    confirmation_until = 0.0

    def get_rate():
        return send_rate

    input_server = ButtplugServer(target, args.input_host, args.input_port, log_queue, reporter=reporter)
    control_server = ControlPanelServer(
        control_state, latest, target, engine, log_queue, args.control_host, args.control_port,
        reporter=reporter, log_filename=str(Path(args.output).resolve()), p0_bank=p0_bank,
        darling=darling,
    )
    await input_server.start()
    await control_server.start()
    if args.open_browser:
        webbrowser.open(f"http://{args.control_host}:{args.control_port}")

    print()
    print("ReStim Vector 0.1.0 RC1d")
    print("----------------------------------------------")
    print(f"MFP/Buttplug input: ws://{args.input_host}:{args.input_port}")
    print(f"ReStim output:      {args.restim_url}")
    print(f"Control panel:      http://{args.control_host}:{args.control_port}")
    print("MFP should see: Handy (Restim Bridge)")
    print("Map only L0 Position to the synthetic device.")
    print()
    print("A/B/C/D = 0.25/0.50/1.00/2.00s speed windows")
    print("2/3/4/5 = full-scale speed 2/3/4/5 L0 ranges/s")
    print("Transport fixed at 25 Hz for evaluation consistency")
    print(f"Volume damping: attack {args.volume_attack_ms:.0f} ms, release {args.volume_release_ms:.0f} ms, curve {args.volume_curve:.2f}")
    print("N = hard neutral, Q = safe quit")
    print()

    if not args.live:
        print("Refusing ReStim connection without --live.")
        await input_server.stop()
        return 2

    print("Initial visual test: use ReStim volume zero or disconnect FOCStim.")
    print(f"ReStim may be started in any order; retrying every {args.restim_retry_seconds:.0f} seconds until connected.")

    fields = [
        "record_type", "elapsed_s", "event", "input_clients",
        "input_position", "input_duration_ms", "input_age_ms",
        "preset", "window_s", "full_scale_speed", "send_rate_hz", "l0",
        "raw_speed", "smoothed_speed", "normalised_speed",
        "radius", "alpha", "beta", "volume", "volume_drive_raw", "volume_drive_damped",
        "pulse_frequency_candidate", "pulse_frequency_b40_g30",
        "pulse_frequency_b42_g30", "pulse_frequency_b45_g27",
        "carrier_hybrid_a_b58_g29", "carrier_hybrid_b_b59_g28_fast_drop",
        "carrier_hybrid_c_b57_g30_slow_recovery",
        "p1_speed_alpha_direct", "p1_speed_alpha_centre", "p1_speed_alpha_limited",
        "p1_speed_alpha_beta_gated", "p1_smoothed_gated",
        "p1_cal_b03_g50", "p1_cal_b04_g519", "p1_cal_b05_g54",
        "p3_beta_folded_speed_inverted", "p3_beta_lower_mirrored",
        "p3_beta_upper_mirrored", "p3_smoothed_lower_mirrored",
        "p3_cal_b00_g35", "p3_cal_bm017_g371", "p3_cal_b00_g39",
        "live_p0_enabled", "pulse_frequency_target", "pulse_frequency_transmitted",
        "live_c0_enabled", "carrier_frequency_target", "carrier_frequency_transmitted", "frequency_slew_pct_per_s",
        "live_p1_enabled", "pulse_width_target", "pulse_width_transmitted",
        "live_p3_enabled", "rise_time_target", "rise_time_transmitted", "shape_slew_pct_per_s", "p3_slew_pct_per_s", "sequence",
        "generation_to_send_ms", "send_call_ms",
        "superseded_states", "command"
    ]

    wall_start = time.perf_counter()
    next_tick = wall_start
    output = Path(args.output)

    manager = ReStimConnectionManager(
        args.restim_url, control_state, latest, log_queue, reporter, stop_event,
        retry_seconds=args.restim_retry_seconds,
    )
    reporter.emit("ReStim disconnected — retrying...")
    control_state.last_event = "ReStim disconnected — retrying"
    heartbeat_task = asyncio.create_task(reporter.heartbeat(control_state, stop_event))
    manager_task = asyncio.create_task(manager.run())
    sender_task = asyncio.create_task(sender_loop(manager, latest, control_state, get_rate, log_queue, stop_event))

    try:
        with output.open("w", newline="", encoding="utf-8") as handle:
            raw_writer = csv.DictWriter(handle, fieldnames=fields)
            writer = ConditionalCsvWriter(raw_writer, lambda: control_state.logging_enabled)
            writer.writeheader()
            last_status = 0.0

            while True:
                now = time.perf_counter()
                key = read_key()
                if key in PRESETS:
                    if engine.set_preset(key, now - wall_start):
                        confirmation_text = (
                            f"WINDOW CHANGED: {key} = {engine.window_s:.2f} s"
                        )
                        confirmation_until = now + 2.0
                        await log_queue.put({
                            "type": "SETTING",
                            "event": f"WINDOW_{key}_{engine.window_s:.2f}s",
                            "received_at": now,
                        })
                elif key in SPEED_SCALES:
                    if engine.set_full_scale_speed(SPEED_SCALES[key], now - wall_start):
                        confirmation_text = (
                            f"SPEED SCALE CHANGED: {engine.full_scale_speed:.1f}"
                        )
                        confirmation_until = now + 2.0
                        await log_queue.put({
                            "type": "SETTING",
                            "event": f"SPEED_SCALE_{key}_{engine.full_scale_speed:.1f}",
                            "received_at": now,
                        })
                elif key == "N":
                    await control_server.latch_neutral("keyboard")
                elif key == "Q":
                    await control_server.latch_neutral("keyboard_quit")
                    control_state.shutdown_requested = True
                    control_state.shutdown_reason = "Safe quit requested from keyboard"

                if control_state.shutdown_requested:
                    break

                while not log_queue.empty():
                    record = await log_queue.get()
                    if record["type"] == "INPUT":
                        writer.writerow({
                            "record_type": "INPUT",
                            "elapsed_s": record["received_at"] - wall_start,
                            "event": "",
                            "input_clients": input_server.client_count,
                            "input_position": record["position"],
                            "input_duration_ms": record["duration_ms"],
                            "input_age_ms": 0,
                            "preset": engine.preset,
                            "window_s": engine.window_s,
                            "full_scale_speed": engine.full_scale_speed,
                            "send_rate_hz": send_rate,
                            "l0": "", "raw_speed": "", "smoothed_speed": "",
                            "normalised_speed": "", "radius": "",
                            "alpha": "", "beta": "", "volume": "", "volume_drive_raw": "", "volume_drive_damped": "",
                            "pulse_frequency_candidate": "", "pulse_frequency_b40_g30": "",
                            "pulse_frequency_b42_g30": "", "pulse_frequency_b45_g27": "",
                            "carrier_hybrid_a_b58_g29": "", "carrier_hybrid_b_b59_g28_fast_drop": "",
                            "carrier_hybrid_c_b57_g30_slow_recovery": "", "live_p0_enabled": "", "pulse_frequency_target": "", "pulse_frequency_transmitted": "", "live_c0_enabled": "", "carrier_frequency_target": "", "carrier_frequency_transmitted": "", "frequency_slew_pct_per_s": "", "sequence": "",
                            "generation_to_send_ms": "", "send_call_ms": "",
                            "superseded_states": "", "command": "",
                        })
                    elif record["type"] == "SEND":
                        writer.writerow({
                            "record_type": "SEND",
                            "elapsed_s": record["send_finished"] - wall_start,
                            "event": "",
                            "input_clients": input_server.client_count,
                            "input_position": "",
                            "input_duration_ms": "",
                            "input_age_ms": "",
                            "preset": engine.preset,
                            "window_s": engine.window_s,
                            "full_scale_speed": engine.full_scale_speed,
                            "send_rate_hz": record["send_rate_hz"],
                            "l0": "", "raw_speed": "", "smoothed_speed": "",
                            "normalised_speed": "", "radius": "",
                            "alpha": latest.alpha, "beta": latest.beta,
                            "volume": latest.volume,
                            "volume_drive_raw": control_state.volume_drive_raw,
                            "volume_drive_damped": control_state.volume_drive_damped,
                            "pulse_frequency_candidate": control_state.pulse_frequency_candidate,
                            "pulse_frequency_b40_g30": control_state.pulse_frequency_b40_g30,
                            "pulse_frequency_b42_g30": control_state.pulse_frequency_b42_g30,
                            "pulse_frequency_b45_g27": control_state.pulse_frequency_b45_g27,
                            "carrier_hybrid_a_b58_g29": control_state.carrier_hybrid_a_b58_g29,
                            "carrier_hybrid_b_b59_g28_fast_drop": control_state.carrier_hybrid_b_b59_g28_fast_drop,
                            "carrier_hybrid_c_b57_g30_slow_recovery": control_state.carrier_hybrid_c_b57_g30_slow_recovery,
                            "live_p0_enabled": control_state.live_p0_enabled,
                            "pulse_frequency_transmitted": control_state.pulse_frequency_transmitted,
                            "live_c0_enabled": control_state.live_c0_enabled,
                            "carrier_frequency_target": control_state.carrier_frequency_target,
                            "carrier_frequency_transmitted": control_state.carrier_frequency_transmitted,
                            "frequency_slew_pct_per_s": control_state.frequency_slew_pct_per_s,
                            "live_p1_enabled": control_state.live_p1_enabled,
                            "pulse_width_target": control_state.pulse_width_target,
                            "pulse_width_transmitted": control_state.pulse_width_transmitted,
                            "live_p3_enabled": control_state.live_p3_enabled,
                            "rise_time_target": control_state.rise_time_target,
                            "rise_time_transmitted": control_state.rise_time_transmitted,
                            "shape_slew_pct_per_s": control_state.shape_slew_pct_per_s,
                    "p3_slew_pct_per_s": control_state.p3_slew_pct_per_s,
                            "p3_slew_pct_per_s": control_state.p3_slew_pct_per_s,
                            "sequence": record["sequence"],
                            "generation_to_send_ms": (
                                record["send_started"] - record["generated_at"]
                            ) * 1000.0,
                            "send_call_ms": (
                                record["send_finished"] - record["send_started"]
                            ) * 1000.0,
                            "superseded_states": record["superseded"],
                            "command": record["command"],
                        })
                    else:
                        writer.writerow({
                            "record_type": "EVENT",
                            "elapsed_s": now - wall_start,
                            "event": record["event"],
                            "input_clients": input_server.client_count,
                            "input_position": "", "input_duration_ms": "",
                            "input_age_ms": "", "preset": engine.preset,
                            "window_s": engine.window_s,
                            "full_scale_speed": engine.full_scale_speed,
                            "send_rate_hz": send_rate,
                            "l0": "", "raw_speed": "", "smoothed_speed": "",
                            "normalised_speed": "", "radius": "",
                            "alpha": "", "beta": "", "volume": "", "volume_drive_raw": "", "volume_drive_damped": "",
                            "pulse_frequency_candidate": "", "pulse_frequency_b40_g30": "",
                            "pulse_frequency_b42_g30": "", "pulse_frequency_b45_g27": "",
                            "carrier_hybrid_a_b58_g29": "", "carrier_hybrid_b_b59_g28_fast_drop": "",
                            "carrier_hybrid_c_b57_g30_slow_recovery": "", "live_p0_enabled": "", "pulse_frequency_target": "", "pulse_frequency_transmitted": "", "live_c0_enabled": "", "carrier_frequency_target": "", "carrier_frequency_transmitted": "", "frequency_slew_pct_per_s": "", "sequence": "",
                            "generation_to_send_ms": "", "send_call_ms": "",
                            "superseded_states": "", "command": "",
                        })

                if now < next_tick:
                    await asyncio.sleep(min(next_tick - now, 0.005))
                    continue

                input_age = (
                    (now - target.last_received_at) * 1000.0
                    if target.last_received_at else float("inf")
                )
                if control_state.input_source == "darling":
                    darling_state = darling.update(now)
                    raw_l0 = clamp01(darling_state.position)
                    control_state.darling_connected = True
                    control_state.darling_running = darling_state.running
                    control_state.darling_position = raw_l0
                    control_state.darling_received_position = raw_l0
                    control_state.darling_sequence = darling_state.sample_count
                    control_state.darling_last_seen = now
                    control_state.darling_volume_equalisation_target = max(
                        control_state.darling_volume_equalisation_min,
                        min(
                            control_state.darling_volume_equalisation_max,
                            darling_state.volume_equalisation_target,
                        ),
                    )
                    # Slow enough to avoid a perceptible step, fast enough to
                    # settle during the preset handoff.
                    eq_rate_per_second = 0.75
                    eq_delta = (
                        control_state.darling_volume_equalisation_target
                        - control_state.darling_volume_equalisation_applied
                    )
                    eq_step = max(
                        -eq_rate_per_second / 25.0,
                        min(eq_rate_per_second / 25.0, eq_delta),
                    )
                    control_state.darling_volume_equalisation_applied += eq_step
                elif input_age > args.stale_ms:
                    raw_l0 = 0.5
                else:
                    raw_l0 = target.current_position(now)
                l0 = transform_input_l0(raw_l0, control_state.invert_input)

                sample = engine.step(now - wall_start, l0)

                # MFP-style live V0 mapping with independently adjustable
                # lower and upper bounds. Both remain within startup-approved
                # 0..1 limits, and min is never allowed above max.
                volume_min = control_state.volume_min_pct / 100.0
                companion_ceiling_pct = update_companion_volume_ceiling(control_state, now)
                volume_max = min(control_state.volume_max_pct, companion_ceiling_pct) / 100.0
                volume_drive_raw = clamp01(sample["normalised_speed"])
                # A gentle nonlinear curve suppresses low-level early motion,
                # then the asymmetric causal smoother prevents abrupt rises
                # and falls without introducing look-ahead.
                volume_target = volume_drive_raw ** args.volume_curve
                volume_drive_damped = volume_response.step(now, volume_target)
                equalised_drive = volume_drive_damped
                if (
                    control_state.input_source == "darling"
                    and control_state.darling_volume_equalisation_enabled
                ):
                    equalised_drive = clamp01(
                        volume_drive_damped
                        * control_state.darling_volume_equalisation_applied
                    )
                generated_volume = (
                    volume_min
                    + equalised_drive * (volume_max - volume_min)
                )

                p0_candidates = p0_bank.generate(
                    now, sample["alpha"], sample["beta"], sample["normalised_speed"],
                    control_state.pulse_frequency_min_pct,
                    control_state.pulse_frequency_max_pct,
                )
                generated_pulse_frequency = p0_candidates["baseline_42_gain_30"]

                c0_candidates = c0_bank.generate(
                    now, sample["l0"], sample["alpha"], sample["beta"], sample["normalised_speed"],
                    control_state.carrier_frequency_min_pct, control_state.carrier_frequency_max_pct,
                )

                generated_carrier_frequency = c0_candidates["hybrid_b_b59_g28_fast_drop"]
                p1p3_candidates = p1p3_bank.generate(
                    now, sample["alpha"], sample["beta"], sample["normalised_speed"],
                    control_state.pulse_width_min_pct, control_state.pulse_width_max_pct,
                    control_state.rise_time_min_pct, control_state.rise_time_max_pct,
                    beta_mirror_threshold=0.5,
                )
                generated_pulse_width = p1p3_candidates["p1_cal_b04_g519"]
                generated_rise_time = p1p3_candidates["p3_cal_bm017_g371"]
                control_state.pulse_frequency_target = generated_pulse_frequency
                update_p0_generated_diagnostic(control_state, generated_pulse_frequency, now)
                control_state.carrier_frequency_target = generated_carrier_frequency
                update_c0_generated_diagnostic(control_state, generated_carrier_frequency, now)
                control_state.pulse_width_target = generated_pulse_width
                update_p1_generated_diagnostic(control_state, generated_pulse_width, now)
                control_state.rise_time_target = generated_rise_time
                update_p3_generated_diagnostic(control_state, generated_rise_time, now)

                control_state.darling_preview_alpha = sample["alpha"]
                control_state.darling_preview_beta = sample["beta"]
                control_state.darling_preview_volume = generated_volume

                darling_dry_run = (
                    control_state.input_source == "darling"
                    and control_state.darling_output_mode != "live"
                )
                if control_state.neutral_latched or darling_dry_run:
                    neutral_p0 = control_state.pulse_frequency_min_pct / 100.0
                    neutral_c0 = control_state.carrier_frequency_min_pct / 100.0
                    neutral_p1 = control_state.pulse_width_min_pct / 100.0
                    neutral_p3 = control_state.rise_time_min_pct / 100.0
                    p0_out = p0_slew.reset(neutral_p0, now)
                    c0_out = c0_slew.reset(neutral_c0, now)
                    p1_out = p1_slew.reset(neutral_p1, now)
                    p3_out = p3_slew.reset(neutral_p3, now)
                    latest.update(now, 0.5, 0.5, 0.0, p0_out, c0_out, p1_out, p3_out)
                else:
                    p0_slew.rate_per_second = max(0.001, control_state.p0_slew_pct_per_s / 100.0)
                    c0_slew.rate_per_second = max(0.001, control_state.frequency_slew_pct_per_s / 100.0)
                    p0_out = p0_slew.step(now, generated_pulse_frequency)
                    c0_out = c0_slew.step(now, generated_carrier_frequency)
                    p1_slew.rate_per_second = max(0.001, control_state.p1_slew_pct_per_s / 100.0)
                    p1_out = p1_slew.step(now, generated_pulse_width)
                    p3_slew.rate_per_second = max(0.001, control_state.p3_slew_pct_per_s / 100.0)
                    p3_out = p3_slew.step(now, generated_rise_time)
                    latest.update(
                        now,
                        sample["alpha"],
                        sample["beta"],
                        generated_volume,
                        p0_out,
                        c0_out,
                        p1_out,
                        p3_out,
                    )

                control_state.mfp_connected = bool(input_server.client_count)
                control_state.mfp_commands = target.command_count
                control_state.darling_selected = control_state.input_source == "darling"
                control_state.l0 = sample["l0"]
                if control_state.input_source == "darling" and control_state.darling_output_mode == "dry_run":
                    control_state.alpha = sample["alpha"]
                    control_state.beta = sample["beta"]
                    control_state.volume = generated_volume
                else:
                    control_state.alpha = latest.alpha
                    control_state.beta = latest.beta
                    control_state.volume = latest.volume
                control_state.pulse_frequency_candidate = generated_pulse_frequency
                control_state.pulse_frequency_transmitted = latest.pulse_frequency if control_state.live_p0_enabled else 0.0
                append_p0_waveform_capture(
                    control_state, now, generated_pulse_frequency, control_state.pulse_frequency_transmitted,
                    target.estimated_script_time_s(now), target.command_count, sample["l0"],
                    sample["normalised_speed"], p0_candidates["shaped_activity"],
                    p0_candidates["slow_activity"],
                )
                control_state.carrier_frequency_transmitted = latest.carrier_frequency if control_state.live_c0_enabled else 0.0
                append_c0_waveform_capture(
                    control_state, now, generated_carrier_frequency, control_state.carrier_frequency_transmitted,
                    target.estimated_script_time_s(now), target.command_count, sample["l0"], sample["normalised_speed"],
                    c0_candidates["hybrid_a_b58_g29"], c0_candidates["hybrid_b_b59_g28_fast_drop"],
                    c0_candidates["hybrid_c_b57_g30_slow_recovery"],
                )
                update_c0_sent_diagnostic(control_state, control_state.carrier_frequency_transmitted if control_state.live_c0_enabled else None, now)
                control_state.pulse_width_transmitted = latest.pulse_width if control_state.live_p1_enabled else 0.0
                append_p1_waveform_capture(control_state, now, generated_pulse_width, control_state.pulse_width_transmitted, target.estimated_script_time_s(now), target.command_count, sample["l0"], sample["normalised_speed"], p1p3_candidates["p1_speed_alpha_direct"], p1p3_candidates["p1_speed_alpha_beta_gated"], p1p3_candidates["p1_smoothed_gated"])
                update_p1_sent_diagnostic(control_state, control_state.pulse_width_transmitted if control_state.live_p1_enabled else None, now)
                control_state.rise_time_transmitted = latest.rise_time if control_state.live_p3_enabled else 0.0
                update_p3_sent_diagnostic(control_state, control_state.rise_time_transmitted if control_state.live_p3_enabled else None, now)
                control_state.pulse_frequency_b40_g30 = p0_candidates["baseline_40_gain_30"]
                control_state.pulse_frequency_b42_g30 = p0_candidates["baseline_42_gain_30"]
                control_state.pulse_frequency_b45_g27 = p0_candidates["baseline_45_gain_27"]
                control_state.carrier_hybrid_a_b58_g29 = c0_candidates["hybrid_a_b58_g29"]
                control_state.carrier_hybrid_b_b59_g28_fast_drop = c0_candidates["hybrid_b_b59_g28_fast_drop"]
                control_state.carrier_hybrid_c_b57_g30_slow_recovery = c0_candidates["hybrid_c_b57_g30_slow_recovery"]
                control_state.p1_speed_alpha_direct = p1p3_candidates["p1_speed_alpha_direct"]
                control_state.p1_speed_alpha_centre = p1p3_candidates["p1_speed_alpha_centre"]
                control_state.p1_speed_alpha_limited = p1p3_candidates["p1_speed_alpha_limited"]
                control_state.p1_speed_alpha_beta_gated = p1p3_candidates["p1_speed_alpha_beta_gated"]
                control_state.p1_smoothed_gated = p1p3_candidates["p1_smoothed_gated"]
                control_state.p1_cal_b03_g50 = p1p3_candidates["p1_cal_b03_g50"]
                control_state.p1_cal_b04_g519 = p1p3_candidates["p1_cal_b04_g519"]
                control_state.p1_cal_b05_g54 = p1p3_candidates["p1_cal_b05_g54"]
                control_state.p3_beta_folded_speed_inverted = p1p3_candidates["p3_beta_folded_speed_inverted"]
                control_state.p3_beta_lower_mirrored = p1p3_candidates["p3_beta_lower_mirrored"]
                control_state.p3_beta_upper_mirrored = p1p3_candidates["p3_beta_upper_mirrored"]
                control_state.p3_smoothed_lower_mirrored = p1p3_candidates["p3_smoothed_lower_mirrored"]
                control_state.p3_cal_b00_g35 = p1p3_candidates["p3_cal_b00_g35"]
                control_state.p3_cal_bm017_g371 = p1p3_candidates["p3_cal_bm017_g371"]
                control_state.p3_cal_b00_g39 = p1p3_candidates["p3_cal_b00_g39"]
                control_state.volume_drive_raw = volume_drive_raw
                control_state.volume_drive_damped = volume_drive_damped

                reporter.update_activity(
                    now=now,
                    mfp_connected=control_state.mfp_connected,
                    command_count=target.command_count,
                    last_received_at=target.last_received_at,
                    neutral_latched=control_state.neutral_latched,
                )

                writer.writerow({
                    "record_type": "GENERATE",
                    "elapsed_s": now - wall_start,
                    "event": "STALE_NEUTRAL" if input_age > args.stale_ms else "",
                    "input_clients": input_server.client_count,
                    "input_position": target.target_pos,
                    "input_duration_ms": target.duration_s * 1000.0,
                    "input_age_ms": input_age,
                    "preset": sample["preset"],
                    "window_s": sample["window_s"],
                    "full_scale_speed": engine.full_scale_speed,
                    "send_rate_hz": send_rate,
                    "l0": sample["l0"],
                    "raw_speed": sample["raw_speed"],
                    "smoothed_speed": sample["smoothed_speed"],
                    "normalised_speed": sample["normalised_speed"],
                    "radius": sample["radius"],
                    "alpha": sample["alpha"],
                    "beta": sample["beta"],
                    "volume": latest.volume,
                    "volume_drive_raw": volume_drive_raw,
                    "volume_drive_damped": volume_drive_damped,
                    "pulse_frequency_candidate": generated_pulse_frequency,
                    "pulse_frequency_b40_g30": p0_candidates["baseline_40_gain_30"],
                    "pulse_frequency_b42_g30": p0_candidates["baseline_42_gain_30"],
                    "pulse_frequency_b45_g27": p0_candidates["baseline_45_gain_27"],
                    "carrier_hybrid_a_b58_g29": c0_candidates["hybrid_a_b58_g29"],
                    "carrier_hybrid_b_b59_g28_fast_drop": c0_candidates["hybrid_b_b59_g28_fast_drop"],
                    "carrier_hybrid_c_b57_g30_slow_recovery": c0_candidates["hybrid_c_b57_g30_slow_recovery"],
                    "p1_speed_alpha_direct": p1p3_candidates["p1_speed_alpha_direct"],
                    "p1_speed_alpha_centre": p1p3_candidates["p1_speed_alpha_centre"],
                    "p1_speed_alpha_limited": p1p3_candidates["p1_speed_alpha_limited"],
                    "p1_speed_alpha_beta_gated": p1p3_candidates["p1_speed_alpha_beta_gated"],
                    "p1_smoothed_gated": p1p3_candidates["p1_smoothed_gated"],
                    "p1_cal_b03_g50": p1p3_candidates["p1_cal_b03_g50"],
                    "p1_cal_b04_g519": p1p3_candidates["p1_cal_b04_g519"],
                    "p1_cal_b05_g54": p1p3_candidates["p1_cal_b05_g54"],
                    "p3_beta_folded_speed_inverted": p1p3_candidates["p3_beta_folded_speed_inverted"],
                    "p3_beta_lower_mirrored": p1p3_candidates["p3_beta_lower_mirrored"],
                    "p3_beta_upper_mirrored": p1p3_candidates["p3_beta_upper_mirrored"],
                    "p3_smoothed_lower_mirrored": p1p3_candidates["p3_smoothed_lower_mirrored"],
                    "p3_cal_b00_g35": p1p3_candidates["p3_cal_b00_g35"],
                    "p3_cal_bm017_g371": p1p3_candidates["p3_cal_bm017_g371"],
                    "p3_cal_b00_g39": p1p3_candidates["p3_cal_b00_g39"],
                    "live_p0_enabled": control_state.live_p0_enabled,
                    "pulse_frequency_target": control_state.pulse_frequency_target,
                    "pulse_frequency_transmitted": control_state.pulse_frequency_transmitted,
                    "live_c0_enabled": control_state.live_c0_enabled,
                    "carrier_frequency_target": control_state.carrier_frequency_target,
                    "carrier_frequency_transmitted": control_state.carrier_frequency_transmitted,
                    "frequency_slew_pct_per_s": control_state.frequency_slew_pct_per_s,
                    "live_p1_enabled": control_state.live_p1_enabled,
                    "pulse_width_target": control_state.pulse_width_target,
                    "pulse_width_transmitted": control_state.pulse_width_transmitted,
                    "live_p3_enabled": control_state.live_p3_enabled,
                    "rise_time_target": control_state.rise_time_target,
                    "rise_time_transmitted": control_state.rise_time_transmitted,
                    "shape_slew_pct_per_s": control_state.shape_slew_pct_per_s,
                            "p3_slew_pct_per_s": control_state.p3_slew_pct_per_s,
                    "sequence": latest.sequence,
                    "generation_to_send_ms": "",
                    "send_call_ms": "",
                    "superseded_states": "",
                    "command": "",
                })

                if now - last_status >= 1.0:
                    last_status = now

                next_tick += 1.0 / args.engine_hz
                if now - next_tick > 1.0 / args.engine_hz:
                    next_tick = now + 1.0 / args.engine_hz

        await control_server.latch_neutral("shutdown")
        reporter.emit("Safe exit requested. Neutral sent; shutting down...")
        await manager.send_neutral()
        await asyncio.sleep(0.15)
    finally:
        stop_event.set()
        await manager.stop()
        for task in (sender_task, manager_task, heartbeat_task):
            if not task.done():
                task.cancel()
        for task in (sender_task, manager_task, heartbeat_task):
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        await input_server.stop()
        await control_server.stop()

    reporter.emit("Neutral sent. ReStim Vector closed safely.")
    print("Log file: " + str(output.resolve()) if control_state.logging_enabled else "Logging was off.")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-host", default="127.0.0.1")
    parser.add_argument("--input-port", type=int, default=12345)
    parser.add_argument("--restim-url", default="ws://127.0.0.1:12346/tcode")
    parser.add_argument("--restim-retry-seconds", type=float, default=5.0)
    parser.add_argument("--control-host", default="127.0.0.1")
    parser.add_argument("--control-port", type=int, default=8765)
    parser.add_argument("--output", "--log", dest="output", default="restim_vector_0_1_0_rc1d_log.csv")
    parser.add_argument(
        "--open-browser",
        dest="open_browser", action=argparse.BooleanOptionalAction, default=None,
        help="Open the browser control panel. Packaged Windows builds default to enabled.",
    )
    parser.add_argument("--engine-hz", type=float, default=50.0)
    parser.add_argument("--send-rate", type=float, choices=[20.0, 25.0, 30.0], default=25.0)
    parser.add_argument("--full-scale-speed", type=float, default=4.0)
    parser.add_argument("--initial-preset", choices=list(PRESETS), default="A")
    parser.add_argument("--stale-ms", type=float, default=500.0)
    parser.add_argument("--volume-attack-ms", type=float, default=650.0)
    parser.add_argument("--volume-release-ms", type=float, default=1200.0)
    parser.add_argument("--volume-curve", type=float, default=1.50)
    parser.add_argument(
        "--live",
        dest="live", action=argparse.BooleanOptionalAction, default=None,
        help="Enable live ReStim output. Packaged Windows builds default to enabled.",
    )
    args = parser.parse_args(argv)
    packaged = bool(getattr(sys, "frozen", False))
    if args.live is None:
        args.live = packaged
    if args.open_browser is None:
        args.open_browser = packaged
    return args


def main():
    if msvcrt is None:
        print("This build currently requires Windows.")
        return 2
    try:
        return asyncio.run(run(parse_args()))
    except OSError as exc:
        if getattr(exc, "winerror", None) == 10048 or getattr(exc, "errno", None) in {48, 98, 10048}:
            print("ReStim Vector could not start because a required port is already in use.")
            print("Another ReStim Vector instance may still be running. Close it and try again.")
            return 3
        print(f"ReStim Vector could not start: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
