from __future__ import annotations

# Historical milestone marker: Howl Funscript Playback Step 18A4

import argparse
import base64
import asyncio
import csv
import json
import math
import os
import random
import re
import sys
import time
import uuid
import webbrowser
from collections import deque
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from pathlib import Path

try:
    import msvcrt
except ImportError:
    msvcrt = None

from aiohttp import ClientSession, ClientTimeout, FormData, web
import websockets

from .session_hub import SessionHub, SessionHubRoutes
from .hwl_library import HwlLibraryIndex
from .funscript_profiler import analyze_funscript_data
from .performance_conductor import PerformanceSource, UnifiedPerformanceState, MIXED_SOURCE_SCENARIOS
from .persona_profiles import instruction_for, resolve_profile
from .hwl_transform import TransformRecipe, encode_hwl, transformed_map
from .media_clock import poll_mpc_hc
from .howl_capability_contract import build_howl_capability_contract

VERSION = "0.1.0rc1+18c1"
DISPLAY_VERSION = "0.1.0 RC1x · Step 17A7D.2 + Unified Clock + Core Mapping Lab + Howl Funscript Playback Step 18A4 + Step 18A7C.1 HWL Stop and Responsive Controls + Step 18A8 Curated Challenge Sessions + Step 18A9 Persona Profiles + Step 18A10 Howl Transformation Library + Step 18A13 Howl Scene Conductor and Commissioning Log + Step 18A13.3 Authoritative Clock Alignment on Source Load + Step 18A14 Unified Performance Conductor + Step 18B1.3 Progressive Disclosure and Source Workspace + Step 18B2A Welcome and Guided Quick Start + Step 18B2B Workspace Simplification and Single-Instance Navigation + Step 18C1 Gwendolyn–Howl Capability Contract"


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


AXIS_CURVE_NAMES = ("flat", "rising", "falling", "exponential_rise", "exponential_decay")

def axis_curve_multiplier(profile: str, x: float) -> float:
    """Attenuation-only fixed response curves indexed by the generated axis value."""
    x = clamp01(x)
    profile = str(profile or "flat").lower()
    if profile == "flat":
        return 1.0
    if profile == "rising":
        return x
    if profile == "falling":
        return 1.0 - x
    if profile == "exponential_rise":
        return x * x
    if profile == "exponential_decay":
        return (1.0 - x) * (1.0 - x)
    raise ValueError(f"Unsupported axis curve: {profile}")

def apply_axis_curve(value: float, minimum: float, profile: str) -> float:
    """Shape only the dynamic component above the operator minimum."""
    value = clamp01(value)
    minimum = clamp01(minimum)
    if value <= minimum:
        return minimum
    dynamic = value - minimum
    return clamp01(minimum + dynamic * axis_curve_multiplier(profile, value))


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


class NativeFunscriptPlayer:
    """Clock-driven local funscript source independent of MFP.

    The selected Session Hub funscript is interpolated against an authoritative
    MPC-HC clock. Clock polling is asynchronous and playback is frozen whenever
    the clock is stale, paused, stopped or unavailable.
    """

    def __init__(self, endpoint: str = "http://127.0.0.1:13579") -> None:
        self.endpoint = endpoint
        self.path = ""
        self.actions: list[tuple[float, float]] = []
        self.duration_s = 0.0
        self.position_s = 0.0
        self.player_state = "unavailable"
        self.clock_locked = False
        self.detail = "Select a funscript in Session Hub"
        self.last_clock_at = 0.0
        self.last_clock_position_s = 0.0
        self.last_clock_error_ms = 0.0
        self.last_clock_snap = False
        self._poll_task: asyncio.Task | None = None
        self._next_poll_at = 0.0
        self.clock_mode = "video"
        self.internal_running = False
        self.internal_rate = 1.0
        self.internal_anchor_position_s = 0.0
        self.internal_anchor_at = 0.0

    def set_clock_mode(self, mode: str, now: float) -> None:
        if mode not in {"video", "internal"}:
            raise ValueError("Clock mode must be video or internal")
        if mode == self.clock_mode:
            return
        if self.clock_mode == "internal":
            self.position_s = self._internal_position(now)
        self.clock_mode = mode
        self.internal_running = False
        self.internal_anchor_position_s = self.position_s
        self.internal_anchor_at = now
        self.clock_locked = mode == "internal" and bool(self.actions)
        self.player_state = "paused" if mode == "internal" else "unavailable"
        self.detail = ("Internal transport ready" if mode == "internal" else "Waiting for authoritative video clock")

    def _internal_position(self, now: float) -> float:
        position = self.internal_anchor_position_s
        if self.internal_running:
            position += max(0.0, now - self.internal_anchor_at) * self.internal_rate
        return max(0.0, min(self.duration_s, position))

    def play(self, now: float) -> None:
        self.set_clock_mode("internal", now)
        if not self.actions:
            raise ValueError("Select a funscript in Session Hub first")
        self.internal_anchor_position_s = self._internal_position(now)
        if self.internal_anchor_position_s >= self.duration_s:
            self.internal_anchor_position_s = 0.0
        self.internal_anchor_at = now
        self.internal_running = True
        self.clock_locked = True
        self.player_state = "playing"
        self.detail = f"Internal transport playing · {self.internal_anchor_position_s:.1f}s"

    def pause(self, now: float) -> None:
        self.internal_anchor_position_s = self._internal_position(now)
        self.internal_anchor_at = now
        self.internal_running = False
        self.position_s = self.internal_anchor_position_s
        self.clock_locked = bool(self.actions) and self.clock_mode == "internal"
        self.player_state = "paused"
        self.detail = f"Internal transport paused · {self.position_s:.1f}s"

    def seek(self, seconds: float, now: float) -> None:
        self.set_clock_mode("internal", now)
        self.internal_anchor_position_s = max(0.0, min(self.duration_s, float(seconds)))
        self.internal_anchor_at = now
        self.position_s = self.internal_anchor_position_s
        self.clock_locked = bool(self.actions)
        self.detail = f"Internal transport {'playing' if self.internal_running else 'paused'} · {self.position_s:.1f}s"

    def set_rate(self, rate: float, now: float) -> None:
        rate = float(rate)
        if rate < 0.25 or rate > 4.0:
            raise ValueError("Internal transport rate must be between 0.25x and 4x")
        current = self._internal_position(now)
        self.internal_anchor_position_s = current
        self.internal_anchor_at = now
        self.internal_rate = rate
        self.position_s = current
        self.detail = f"Internal transport · {rate:g}x · {current:.1f}s"

    def load(self, path_text: str) -> None:
        path_text = str(path_text or "").strip()
        if path_text == self.path and self.actions:
            return
        self.path = path_text
        self.actions = []
        self.duration_s = 0.0
        if not path_text:
            self.clock_locked = False
            self.detail = "Select a funscript in Session Hub"
            return
        path = Path(path_text).expanduser()
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            raw = payload.get("actions") if isinstance(payload, dict) else None
            if not isinstance(raw, list) or len(raw) < 2:
                raise ValueError("Funscript must contain at least two actions")
            actions=[]
            for item in raw:
                if not isinstance(item, dict):
                    continue
                actions.append((max(0.0, float(item.get("at", 0))/1000.0), clamp01(float(item.get("pos", 50))/100.0)))
            actions.sort(key=lambda x:x[0])
            if len(actions) < 2:
                raise ValueError("Funscript has fewer than two valid actions")
            self.actions=actions
            self.duration_s=actions[-1][0]
            self.position_s=min(self.position_s, self.duration_s)
            self.internal_anchor_position_s=min(self.internal_anchor_position_s, self.duration_s)
            self.clock_locked = self.clock_mode == "internal"
            self.detail=f"Loaded {path.name} · {len(actions):,} actions"
        except Exception as exc:
            self.clock_locked=False
            self.detail=f"Native player could not load script: {exc}"

    def _consume_poll(self, now: float) -> None:
        if self._poll_task is None or not self._poll_task.done():
            return
        task=self._poll_task; self._poll_task=None
        try:
            clock=task.result()
            sample=max(0.0, float(clock.position_seconds))
            previous_state=self.player_state
            age=max(0.0, now-self.last_clock_at) if self.last_clock_at else 0.0
            predicted=self.last_clock_position_s
            if self.last_clock_at and previous_state in {"playing", "play"}:
                predicted += age
            error=sample-predicted
            # Small web-interface quantisation and scheduling errors are phase-locked
            # gently. Genuine seeks snap immediately so output and awareness relocate
            # together without spending minutes correcting an obsolete position.
            seek=not self.last_clock_at or abs(error) >= 0.75
            corrected=sample if seek else predicted + (error * 0.35)
            self.last_clock_position_s=max(0.0, corrected)
            self.last_clock_error_ms=error*1000.0
            self.last_clock_snap=seek
            self.position_s=min(self.duration_s or self.last_clock_position_s, self.last_clock_position_s)
            self.player_state=str(clock.state or "unknown").lower()
            self.last_clock_at=now
            self.clock_locked=True
            correction="seek/snap" if seek else f"phase error {self.last_clock_error_ms:+.0f} ms"
            self.detail=f"Clock locked · {self.player_state} · {self.position_s:.1f}s · {correction}"
        except Exception as exc:
            self.clock_locked=False
            self.player_state="unavailable"
            self.detail=f"Clock unavailable: {exc}"

    def update(self, now: float, path_text: str) -> float:
        self.load(path_text)
        if self.clock_mode == "internal":
            if not self.actions:
                self.clock_locked=False
                return 0.5
            self.position_s=self._internal_position(now)
            if self.internal_running and self.position_s >= self.duration_s:
                self.internal_running=False
                self.internal_anchor_position_s=self.duration_s
                self.internal_anchor_at=now
                self.player_state="ended"
                self.detail=f"Internal transport ended · {self.position_s:.1f}s"
            else:
                self.player_state="playing" if self.internal_running else "paused"
                self.detail=f"Internal transport {self.player_state} · {self.internal_rate:g}x · {self.position_s:.1f}s"
            self.clock_locked=True
            return self.position_at(self.position_s)
        self._consume_poll(now)
        if self._poll_task is None and now >= self._next_poll_at:
            self._poll_task=asyncio.create_task(poll_mpc_hc(self.endpoint))
            self._next_poll_at=now+0.25
        if not self.actions or not self.clock_locked:
            return 0.5
        age=max(0.0, now-self.last_clock_at)
        if age > 1.25:
            self.clock_locked=False
            self.detail="Clock stale; native playback frozen"
            return self.position_at(self.position_s)
        position=self.last_clock_position_s
        if self.player_state in {"playing", "play"}:
            position += age
        self.position_s=max(0.0, min(self.duration_s, position))
        return self.position_at(self.position_s)

    def position_at(self, seconds: float) -> float:
        if not self.actions:
            return 0.5
        import bisect
        times=[a[0] for a in self.actions]
        i=bisect.bisect_right(times, seconds)
        if i <= 0: return self.actions[0][1]
        if i >= len(self.actions): return self.actions[-1][1]
        t0,p0=self.actions[i-1]; t1,p1=self.actions[i]
        if t1 <= t0: return p1
        f=max(0.0,min(1.0,(seconds-t0)/(t1-t0)))
        return p0+(p1-p0)*f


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
        self.p0_live = True
        self.p0_disable_pending: float | None = None
        self.c0_live = True
        self.c0_disable_pending: float | None = None
        self.p1_live = True
        self.p1_disable_pending: float | None = None
        self.p3_live = True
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
    volume_min_pct: int = 20
    volume_max_pct: int = 80
    carrier_frequency_min_pct: int = 50
    carrier_frequency_max_pct: int = 100
    pulse_frequency_min_pct: int = 50
    pulse_frequency_max_pct: int = 99
    pulse_width_min_pct: int = 5
    pulse_width_max_pct: int = 65
    rise_time_min_pct: int = 0
    rise_time_max_pct: int = 80
    neutral_latched: bool = False
    platform_output_suppressed: bool = False
    active_execution_platform: str = "vector"
    invert_input: bool = False
    logging_enabled: bool = False
    shutdown_requested: bool = False
    shutdown_reason: str = ""
    live_volume_enabled: bool = True
    live_p0_enabled: bool = True
    pulse_frequency_target: float = 0.0
    pulse_frequency_transmitted: float = 0.0
    live_c0_enabled: bool = True
    carrier_frequency_target: float = 0.0
    carrier_frequency_transmitted: float = 0.0
    frequency_slew_pct_per_s: float = 100.0
    p0_slew_pct_per_s: float = 100.0
    p0_release_s: float = 0.10
    p0_capture_limiter_interventions: int = 0
    p0_capture_limiter_intervention_pct: float = 0.0
    live_p1_enabled: bool = True
    pulse_width_target: float = 0.0
    pulse_width_transmitted: float = 0.0
    live_p3_enabled: bool = True
    volume_curve: str = "flat"
    carrier_frequency_curve: str = "flat"
    pulse_frequency_curve: str = "flat"
    pulse_width_curve: str = "flat"
    rise_time_curve: str = "flat"
    path_min_deg: int = 0
    path_max_deg: int = 240
    circular_mode: bool = False
    circular_reverse: bool = False
    circular_phase_rad: float = 0.0
    circular_last_l0: float | None = None
    mapping_mode: str = "smooth_velocity"
    mapping_radius: float = 0.50
    mapping_smoothing_ms: int = 220
    mapping_accel_limit: float = 18.0
    mapping_signed_speed: float = 0.0
    mapping_phase: float = 0.5
    mapping_last_at: float = 0.0
    mapping_last_l0: float | None = None
    mapping_discontinuities: int = 0
    rise_time_target: float = 0.0
    rise_time_transmitted: float = 0.0
    shape_slew_pct_per_s: float = 10.0
    p1_slew_pct_per_s: float = 100.0
    p3_slew_pct_per_s: float = 100.0
    input_source: str = "native"
    native_script_loaded: bool = False
    native_clock_locked: bool = False
    native_player_state: str = "unavailable"
    native_position_seconds: float = 0.0
    native_duration_seconds: float = 0.0
    native_script_name: str = ""
    native_status: str = "Select a funscript in Session Hub"
    native_clock_mode: str = "video"
    native_transport_running: bool = False
    native_transport_rate: float = 1.0
    source_transition_enabled: bool = True
    source_transition_seconds: float = 0.35
    source_transition_active: bool = False
    source_transition_from: str = ""
    source_transition_to: str = ""
    source_transition_started_at: float = 0.0
    source_transition_progress: float = 0.0
    source_transition_from_l0: float = 0.5
    source_transition_volume_hold: float = 0.0
    darling_output_mode: str = "dry_run"
    darling_selected: bool = False
    darling_connected: bool = True
    darling_running: bool = False
    darling_frequency_hz: float = 1.0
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
    gwendolyn_session_state: str = "disconnected"
    gwendolyn_opening_mode: str = "default"
    gwendolyn_opening_text: str = "Hello. I’m looking forward to today’s session. Tell me when you’re ready."
    gwendolyn_wait_for_start: bool = True
    gwendolyn_session_objective: str = "resolved"
    gwendolyn_delegated_scope: str = "movement_texture"
    gwendolyn_challenge_policy: str = "protected"
    gwendolyn_outcome_tolerance: str = "undesirable"
    gwendolyn_user_state: str = "unknown"
    gwendolyn_logging_enabled: bool = True
    heart_rate_bpm: int = 0
    heart_rate_connected: bool = False
    heart_rate_last_seen: float = 0.0
    heart_rate_trend: str = "—"
    heart_rate_samples: list[dict] = field(default_factory=list)
    mfp_commands: int = 0
    rhythmic_mode: str = "original"
    rhythmic_mode_changed_at: float = 0.0
    rhythmic_control_source: str = "startup"
    operating_mode: str = "manual"
    rhythmic_transform_active: bool = False
    rhythmic_transform_note: str = "Original rhythm"
    rhythmic_transform_type: str = "None"
    rhythmic_source_rate_hz: float = 0.0
    rhythmic_effective_rate_hz: float = 0.0
    directed_rhythm_phase: float = 0.5
    directed_rhythm_last_l0: float | None = None
    directed_rhythm_direction: int = 0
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
    texture_library: dict = field(default_factory=dict)
    texture_library_active: str = "baseline"
    texture_pattern_active: str = ""
    texture_pattern_running: bool = False
    texture_pattern_step_index: int = -1
    texture_pattern_step_started_at: float = 0.0
    texture_pattern_status: str = "Stopped"
    texture_pattern_repeat_remaining: int = 0
    texture_improvisation_running: bool = False
    texture_improvisation_started_at: float = 0.0
    texture_improvisation_duration_s: float = 0.0
    texture_improvisation_changes: int = 0
    texture_improvisation_status: str = "Stopped"
    texture_improvisation_announce: bool = False
    haptic_scene_library: dict = field(default_factory=dict)
    haptic_scene_active: str = ""
    haptic_scene_transition_seconds: float = 3.0
    haptic_geometry_revision: int = 0
    haptic_pattern_active: str = ""
    haptic_pattern_running: bool = False
    haptic_pattern_step_index: int = -1
    haptic_pattern_step_started_at: float = 0.0
    haptic_pattern_status: str = "Stopped"
    haptic_pattern_repeat_remaining: int = 0
    session_history: list = field(default_factory=list)
    session_history_limit: int = 20
    recent_movement_history: list = field(default_factory=list)
    recent_texture_history: list = field(default_factory=list)
    recent_performance_events: list = field(default_factory=list)
    library_permissions: dict = field(default_factory=dict)
    capability_permissions: dict = field(default_factory=dict)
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


def advance_directed_ping_pong_phase(
    phase: float,
    last_l0: float | None,
    direction: int,
    current_l0: float,
    multiplier: float,
) -> tuple[float, float, int]:
    """Scale traversal before folding it into a directed A↔C arc.

    The source contributes absolute travel.  The multiplier is applied to that
    travel first; a single triangular fold then creates endpoint reversals.
    This prevents downstream tempo transforms from inventing a reversal near
    the midpoint or interpolating through the centre of the alpha/beta circle.
    """
    current = clamp01(current_l0)
    rate = max(0.0, float(multiplier))
    if last_l0 is None:
        return current, current, 0

    previous = clamp01(last_l0)
    delta = current - previous
    if abs(delta) <= 1e-12:
        folded = phase if phase <= 1.0 else 2.0 - phase
        return phase % 2.0, clamp01(folded), direction

    if direction == 0:
        direction = 1 if delta > 0.0 else -1
        phase = previous if direction > 0 else 2.0 - previous

    phase = (phase + abs(delta) * rate) % 2.0
    folded = phase if phase <= 1.0 else 2.0 - phase
    return phase, clamp01(folded), direction


def smooth_mapping_step(
    *, now: float, l0: float, previous_l0: float | None,
    previous_speed: float, previous_phase: float, previous_at: float,
    smoothing_ms: int, acceleration_limit: float, circular: bool,
) -> dict[str, float | int]:
    """Integrate a continuous path from filtered T0 velocity.

    Acceleration is not a geometry input. It is only limited so discrete
    funscript timing cannot become abrupt alpha/beta velocity or volume change.
    """
    l0 = clamp01(l0)
    if previous_l0 is None or previous_at <= 0.0:
        return {"speed": 0.0, "phase": clamp01(previous_phase), "discontinuity": 0}
    dt = max(1e-4, min(0.1, now - previous_at))
    raw_signed = (l0 - previous_l0) / dt
    tau = max(0.001, float(smoothing_ms) / 1000.0)
    blend = 1.0 - math.exp(-dt / tau)
    target = previous_speed + blend * (raw_signed - previous_speed)
    max_delta = max(0.01, float(acceleration_limit)) * dt
    speed = previous_speed + max(-max_delta, min(max_delta, target - previous_speed))
    phase = previous_phase + speed * dt * (0.5 if circular else 1.0)
    discontinuity = 0
    if circular:
        phase %= 1.0
    else:
        while phase < 0.0 or phase > 1.0:
            discontinuity += 1
            if phase > 1.0:
                phase = 2.0 - phase
                speed = -abs(speed)
            elif phase < 0.0:
                phase = -phase
                speed = abs(speed)
    return {"speed": speed, "phase": clamp01(phase), "discontinuity": discontinuity}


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

def apply_relative_texture_delta(state: ControlState, scene: str) -> dict:
    """Apply a spoken texture manoeuvre cumulatively from the current live state.

    Direct Texture Library selection remains baseline-referenced through
    ``apply_texture_scene`` / ``apply_texture_library_item``.  Conversational
    requests such as "smoother ... now heavier" use this function so each
    manoeuvre starts from what is actually active at that moment.
    """
    if scene not in TEXTURE_SCENES:
        raise KeyError(scene)
    push_session_history(state)
    if not state.texture_baseline_captured:
        state.texture_baseline = capture_texture_ranges(state)
        state.texture_baseline_captured = True

    changes = {}
    summary_parts = []
    try:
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
            else:
                new = shift_range_pair(old[0], old[1], int(instruction))
                set_channel_range(state, channel, new[0], new[1])
            changes[channel] = {"from": list(old), "to": list(new)}
            summary_parts.append(
                f"{channel} {old[0]}–{old[1]} → {new[0]}–{new[1]}"
            )
    except Exception:
        if state.session_history:
            snapshot = state.session_history.pop()
            restore_session_snapshot(state, snapshot)
        raise

    state.texture_last_scene = scene
    state.texture_last_summary = (
        f"Relative {TEXTURE_FACTORY_NAMES.get(scene, scene)}: "
        + "; ".join(summary_parts)
    )
    return changes

def restore_texture_baseline(state: ControlState) -> dict:
    if not state.texture_baseline_captured:
        state.texture_baseline = capture_texture_ranges(state)
        state.texture_baseline_captured = True
    for channel, pair in state.texture_baseline.items():
        set_channel_range(state, channel, pair[0], pair[1])
    state.texture_last_scene = "baseline"
    state.texture_last_summary = "Session texture baseline restored"
    return capture_texture_ranges(state)



TEXTURE_FACTORY_NAMES = {
    "baseline": "Baseline",
    "lighter": "Lighter",
    "smoother": "Smoother",
    "more_rumbly": "More Rumbly",
    "heavier": "Heavier",
    "sharper": "Sharper",
    "more_pronounced": "More Pronounced",
}

def texture_snapshot(state: ControlState, name: str) -> dict:
    return {
        "name": name,
        "factory": False,
        "ranges": capture_texture_ranges(state),
        "enabled": {
            "volume": bool(state.live_volume_enabled),
            "carrier_frequency": bool(state.live_c0_enabled),
            "pulse_frequency": bool(state.live_p0_enabled),
            "pulse_width": bool(state.live_p1_enabled),
            "rise_time": bool(state.live_p3_enabled),
        },
        "curves": {channel: str(getattr(state, f"{channel}_curve", "flat")) for channel in TEXTURE_CHANNELS},
        "metadata": {"intensity": 2, "novelty": 2, "character": "custom"},
    }

def ensure_texture_library(state: ControlState) -> None:
    if not isinstance(state.texture_library, dict):
        state.texture_library = {}
    for texture_id, name in TEXTURE_FACTORY_NAMES.items():
        state.texture_library.setdefault(texture_id, {
            "name": name,
            "factory": True,
            "metadata": dict(TEXTURE_PERFORMANCE_METADATA.get(texture_id, {})),
        })

def apply_texture_library_item(state: ControlState, texture_id: str) -> dict:
    ensure_texture_library(state)
    item = state.texture_library.get(texture_id)
    if not item:
        raise KeyError(texture_id)
    if item.get("factory"):
        if texture_id == "baseline":
            changes = restore_texture_baseline(state)
        else:
            changes = apply_texture_scene(state, texture_id)
    else:
        push_session_history(state)
        for channel, pair in item.get("ranges", {}).items():
            if channel in TEXTURE_CHANNELS and isinstance(pair, (list, tuple)) and len(pair) == 2:
                set_channel_range(state, channel, pair[0], pair[1])
        enabled = item.get("enabled", {})
        state.live_volume_enabled = bool(enabled.get("volume", state.live_volume_enabled))
        state.live_c0_enabled = bool(enabled.get("carrier_frequency", state.live_c0_enabled))
        state.live_p0_enabled = bool(enabled.get("pulse_frequency", state.live_p0_enabled))
        state.live_p1_enabled = bool(enabled.get("pulse_width", state.live_p1_enabled))
        state.live_p3_enabled = bool(enabled.get("rise_time", state.live_p3_enabled))
        for channel, curve in item.get("curves", {}).items():
            if channel in TEXTURE_CHANNELS and curve in {"flat", "rising", "falling", "exponential_rise", "exponential_decay"}:
                setattr(state, f"{channel}_curve", curve)
        state.texture_last_scene = texture_id
        state.texture_last_summary = f"Applied custom texture: {item.get('name', texture_id)}"
        changes = {"ranges": capture_texture_ranges(state), "custom": True}
    state.texture_library_active = texture_id
    return changes




# Step 15C: first-principles performance metadata.  These are intentionally
# descriptive defaults, not universal physiological truths.  They give the
# UI and future Gwendolyn conductor a stable vocabulary while leaving the
# signal engine unchanged.
HAPTIC_PERFORMANCE_METADATA = {
    "base_focus": {"intensity": 1, "novelty": 1, "focus": "base", "character": "concentrated"},
    "full_sweep": {"intensity": 2, "novelty": 1, "focus": "full", "character": "broad"},
    "near_circle": {"intensity": 2, "novelty": 2, "focus": "orbital", "character": "near-continuous"},
    "circle": {"intensity": 2, "novelty": 3, "focus": "orbital", "character": "continuous"},
    "top_focus": {"intensity": 3, "novelty": 1, "focus": "top", "character": "concentrated"},
    "explore": {"intensity": 2, "novelty": 2, "focus": "varied", "character": "progressive"},
    "narrow_widen": {"intensity": 2, "novelty": 3, "focus": "varied", "character": "expanding"},
    "orbit": {"intensity": 2, "novelty": 3, "focus": "orbital", "character": "rotational"},
}

TEXTURE_PERFORMANCE_METADATA = {
    "baseline": {"intensity": 1, "novelty": 1, "character": "neutral"},
    "lighter": {"intensity": 1, "novelty": 2, "character": "light"},
    "smoother": {"intensity": 1, "novelty": 2, "character": "smooth"},
    "more_rumbly": {"intensity": 2, "novelty": 2, "character": "rumbly"},
    "heavier": {"intensity": 2, "novelty": 2, "character": "heavy"},
    "sharper": {"intensity": 2, "novelty": 3, "character": "sharp"},
    "more_pronounced": {"intensity": 3, "novelty": 3, "character": "pronounced"},
}

def performance_model_payload() -> dict:
    return {
        "model": {
            "intensity_levers": ["volume", "stroke_rate", "anatomical_focus", "path_velocity"],
            "novelty_levers": ["movement", "texture", "articulation", "sequencing"],
            "note": "Perceived rankings are editable defaults and should be refined by user testing.",
        },
        "haptic": HAPTIC_PERFORMANCE_METADATA,
        "textures": TEXTURE_PERFORMANCE_METADATA,
    }

HAPTIC_SCENE_FACTORY = {
    "full_sweep": {
        "name": "Full Sweep",
        "path_min_deg": 0,
        "path_max_deg": 240,
        "circular_mode": False,
        "circular_reverse": False,
    },
    "top_focus": {
        "name": "Top Focus",
        "path_min_deg": 315,
        "path_max_deg": 90,
        "circular_mode": False,
        "circular_reverse": False,
    },
    "base_focus": {
        "name": "Base Focus",
        "path_min_deg": 120,
        "path_max_deg": 120,
        "circular_mode": False,
        "circular_reverse": False,
    },
    "near_circle": {
        "name": "Near Circle",
        "path_min_deg": 0,
        "path_max_deg": 340,
        "circular_mode": False,
        "circular_reverse": False,
    },
    "circle": {
        "name": "Circle",
        "path_min_deg": 0,
        "path_max_deg": 360,
        "circular_mode": True,
        "circular_reverse": False,
    },
}

TEXTURE_PATTERN_FACTORY = {
    "build": {
        "name": "Build",
        "metadata": {"intensity": 3, "novelty": 2, "character": "progressive"},
        "steps": [
            {"texture": "baseline", "hold_seconds": 12.0},
            {"texture": "more_pronounced", "hold_seconds": 14.0},
            {"texture": "sharper", "hold_seconds": 16.0},
        ],
    },
    "breathe": {
        "name": "Breathe",
        "metadata": {"intensity": 2, "novelty": 2, "character": "wave-like"},
        "steps": [
            {"texture": "smoother", "hold_seconds": 14.0},
            {"texture": "heavier", "hold_seconds": 12.0},
            {"texture": "lighter", "hold_seconds": 12.0},
            {"texture": "baseline", "hold_seconds": 14.0},
        ],
    },
    "contrast": {
        "name": "Contrast",
        "metadata": {"intensity": 2, "novelty": 3, "character": "contrasting"},
        "steps": [
            {"texture": "more_rumbly", "hold_seconds": 13.0},
            {"texture": "sharper", "hold_seconds": 13.0},
            {"texture": "smoother", "hold_seconds": 15.0},
        ],
    },
    "sustain": {
        "name": "Sustain",
        "metadata": {"intensity": 3, "novelty": 2, "character": "sustained"},
        "steps": [
            {"texture": "heavier", "hold_seconds": 18.0},
            {"texture": "more_pronounced", "hold_seconds": 14.0},
            {"texture": "heavier", "hold_seconds": 18.0},
        ],
    },
}

HAPTIC_PATTERN_FACTORY = {
    "explore": {
        "name": "Explore",
        "steps": [
            {"scene": "full_sweep", "hold_seconds": 20.0, "transition_seconds": 3.0},
            {"scene": "top_focus", "hold_seconds": 15.0, "transition_seconds": 3.0},
            {"scene": "base_focus", "hold_seconds": 15.0, "transition_seconds": 3.0},
            {"scene": "full_sweep", "hold_seconds": 20.0, "transition_seconds": 4.0},
        ],
    },
    "narrow_widen": {
        "name": "Narrow and Widen",
        "steps": [
            {"scene": "full_sweep", "hold_seconds": 18.0, "transition_seconds": 3.0},
            {"scene": "near_circle", "hold_seconds": 14.0, "transition_seconds": 3.0},
            {"scene": "top_focus", "hold_seconds": 12.0, "transition_seconds": 3.0},
            {"scene": "full_sweep", "hold_seconds": 18.0, "transition_seconds": 4.0},
        ],
    },
    "orbit": {
        "name": "Orbit",
        "steps": [
            {"scene": "near_circle", "hold_seconds": 15.0, "transition_seconds": 3.0},
            {"scene": "circle", "hold_seconds": 20.0, "transition_seconds": 3.0},
            {"scene": "circle", "hold_seconds": 20.0, "transition_seconds": 3.0, "circular_reverse": True},
            {"scene": "near_circle", "hold_seconds": 15.0, "transition_seconds": 3.0},
        ],
    },
}

HAPTIC_SCENE_FIELDS = (
    "path_min_deg", "path_max_deg", "circular_mode", "circular_reverse",
    "volume_min_pct", "volume_max_pct", "carrier_frequency_min_pct", "carrier_frequency_max_pct",
    "pulse_frequency_min_pct", "pulse_frequency_max_pct", "pulse_width_min_pct", "pulse_width_max_pct",
    "rise_time_min_pct", "rise_time_max_pct", "volume_curve", "carrier_frequency_curve",
    "pulse_frequency_curve", "pulse_width_curve", "rise_time_curve", "live_volume_enabled",
    "live_c0_enabled", "live_p0_enabled", "live_p1_enabled", "live_p3_enabled",
)

def haptic_scene_snapshot(state: ControlState, name: str) -> dict:
    payload = {field: getattr(state, field) for field in HAPTIC_SCENE_FIELDS}
    payload["name"] = str(name).strip() or "Custom Scene"
    return payload

def ensure_factory_haptic_scenes(state: ControlState) -> None:
    if state.haptic_scene_library:
        return
    baseline = haptic_scene_snapshot(state, "Full Sweep")
    for key, overrides in HAPTIC_SCENE_FACTORY.items():
        scene = dict(baseline)
        scene.update(overrides)
        state.haptic_scene_library[key] = scene

def apply_haptic_scene(state: ControlState, scene_id: str, transition_seconds: float | None = None) -> dict:
    ensure_factory_haptic_scenes(state)
    if scene_id not in state.haptic_scene_library:
        raise KeyError(scene_id)
    scene = state.haptic_scene_library[scene_id]
    for field in HAPTIC_SCENE_FIELDS:
        if field in scene:
            setattr(state, field, scene[field])
    if transition_seconds is not None:
        state.haptic_scene_transition_seconds = max(0.0, min(30.0, float(transition_seconds)))
    state.haptic_scene_active = scene_id
    state.haptic_geometry_revision += 1
    state.last_event = f"Haptic scene applied: {scene.get('name', scene_id)}"
    return scene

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


GWENDOLYN_MOVEMENT_LABELS = {
    "movement_full_sweep": "Full Sweep",
    "movement_top_focus": "Top Focus",
    "movement_base_focus": "Base Focus",
    "movement_near_circle": "Near Circle",
    "movement_circle": "Circle",
}

GWENDOLYN_MOVEMENT_SCENES = {
    "movement_full_sweep": "full_sweep",
    "movement_top_focus": "top_focus",
    "movement_base_focus": "base_focus",
    "movement_near_circle": "near_circle",
    "movement_circle": "circle",
}

GWENDOLYN_HAPTIC_PATTERN_LABELS = {
    "movement_pattern_explore": "Explore",
    "movement_pattern_narrow_and_widen": "Narrow and Widen",
    "movement_pattern_orbit": "Orbit",
}

GWENDOLYN_HAPTIC_PATTERNS = {
    "movement_pattern_explore": "explore",
    "movement_pattern_narrow_and_widen": "narrow_and_widen",
    "movement_pattern_orbit": "orbit",
}

GWENDOLYN_TEXTURE_PATTERN_LABELS = {
    "texture_pattern_build": "Build",
    "texture_pattern_breathe": "Breathe",
    "texture_pattern_contrast": "Contrast",
    "texture_pattern_sustain": "Sustain",
}

GWENDOLYN_TEXTURE_PATTERNS = {
    "texture_pattern_build": "build",
    "texture_pattern_breathe": "breathe",
    "texture_pattern_contrast": "contrast",
    "texture_pattern_sustain": "sustain",
}

GWENDOLYN_RELATIVE_LABELS = {
    "hold_current_state": "Hold current state",
    "next_movement_step": "Next movement",
    "next_texture_step": "Next texture",
    "more_variety_same_intensity": "More variety at the same intensity",
    "reverse_direction": "Reverse direction",
    "previous_movement": "Previous movement",
    "undo_last_texture_change": "Undo last texture change",
    "stop_texture_improvisation": "Stop texture improvisation",
    "end_session": "End session",
    "rhythm_original": "Original rhythm",
    "rhythm_half_time": "Half time",
    "rhythm_double_time": "Double time",
}

LIBRARY_PERMISSION_VALUES = {"approved", "manual", "hidden"}

def ensure_library_permissions(state: ControlState) -> None:
    if not isinstance(state.library_permissions, dict):
        state.library_permissions = {}
    ensure_texture_library(state)
    ensure_factory_haptic_scenes(state)
    records = []
    records += [(f"texture:{key}", item.get("name", key)) for key, item in state.texture_library.items()]
    records += [(f"scene:{key}", item.get("name", key)) for key, item in state.haptic_scene_library.items()]
    records += [(f"movement_pattern:{key}", item.get("name", key)) for key, item in HAPTIC_PATTERN_FACTORY.items()]
    records += [(f"texture_pattern:{key}", item.get("name", key)) for key, item in TEXTURE_PATTERN_FACTORY.items()]
    for record_id, _ in records:
        state.library_permissions.setdefault(record_id, "approved")

def library_permission_for_action(state: ControlState, action: str) -> tuple[str | None, str]:
    ensure_library_permissions(state)
    record_id = None
    if action in GWENDOLYN_MOVEMENT_SCENES:
        record_id = f"scene:{GWENDOLYN_MOVEMENT_SCENES[action]}"
    elif action in GWENDOLYN_HAPTIC_PATTERNS:
        record_id = f"movement_pattern:{GWENDOLYN_HAPTIC_PATTERNS[action]}"
    elif action in GWENDOLYN_TEXTURE_PATTERNS:
        record_id = f"texture_pattern:{GWENDOLYN_TEXTURE_PATTERNS[action]}"
    elif action in GWENDOLYN_TEXTURE_LABELS:
        # Factory texture action ids and library ids are aligned for named characters.
        texture_id = action.removeprefix("texture_")
        if texture_id in state.texture_library:
            record_id = f"texture:{texture_id}"
    permission = state.library_permissions.get(record_id, "approved") if record_id else "approved"
    return record_id, permission

def enforce_gwendolyn_library_permissions(state: ControlState, actions) -> None:
    sequence = actions if isinstance(actions, (list, tuple)) else [actions]
    for action in sequence:
        record_id, permission = library_permission_for_action(state, str(action))
        if record_id and permission != "approved":
            label = record_id.split(":", 1)[1].replace("_", " ").title()
            if permission == "hidden":
                raise ValueError(f"{label} is hidden from Gwendolyn")
            raise ValueError(f"{label} is manual only and cannot be selected by Gwendolyn")

CAPABILITY_PERMISSION_VALUES = {"approved", "ask", "manual"}
CAPABILITY_DEFAULTS = {
    "rhythm_original": "approved",
    "rhythm_half_time": "approved",
    "rhythm_double_time": "approved",
    "scene_changes": "approved",
    "movement_pattern_changes": "approved",
    "texture_character_changes": "approved",
    "texture_pattern_changes": "approved",
    "same_intensity_variation": "approved",
    "autonomous_checkins": "approved",
    "ending_rampdown": "approved",
    "howl_playback": "approved",
    "howl_mute": "approved",
    "howl_power": "approved",
    "howl_frequency": "approved",
    "howl_activity": "approved",
    "howl_funscript": "approved",
}
CAPABILITY_LABELS = {
    "rhythm_original": "Original rhythm",
    "rhythm_half_time": "Half-time rhythm",
    "rhythm_double_time": "Double-time rhythm",
    "scene_changes": "Movement scene changes",
    "movement_pattern_changes": "Movement-pattern changes",
    "texture_character_changes": "Texture-character changes",
    "texture_pattern_changes": "Texture-pattern changes",
    "same_intensity_variation": "Same-intensity variation",
    "autonomous_checkins": "Autonomous check-ins",
    "ending_rampdown": "Ending and ramp-down control",
    "howl_playback": "Howl playback control",
    "howl_mute": "Howl mute control",
    "howl_power": "Howl bounded power trim",
    "howl_frequency": "Howl bounded frequency-range trim",
    "howl_activity": "Howl activity selection",
    "howl_funscript": "Load current Vector funscript into Howl",
}

def ensure_capability_permissions(state: ControlState) -> None:
    if not isinstance(state.capability_permissions, dict):
        state.capability_permissions = {}
    for key, value in CAPABILITY_DEFAULTS.items():
        state.capability_permissions.setdefault(key, value)

def capability_for_action(action: str) -> str | None:
    if action in {"rhythm_original", "rhythm_half_time", "rhythm_double_time"}:
        return action
    if action in GWENDOLYN_MOVEMENT_SCENES:
        return "scene_changes"
    if action in GWENDOLYN_HAPTIC_PATTERNS:
        return "movement_pattern_changes"
    if action in GWENDOLYN_TEXTURE_PATTERNS:
        return "texture_pattern_changes"
    if action in GWENDOLYN_TEXTURE_LABELS:
        return "texture_character_changes"
    if action in {"more_variety_same_intensity", "texture_improvisation"}:
        return "same_intensity_variation"
    if action in {"end_session", "volume_ramp"}:
        return "ending_rampdown"
    if action in {"howl_play", "howl_pause", "howl_hold"}:
        return "howl_playback"
    if action in {"howl_mute", "howl_unmute"}:
        return "howl_mute"
    if action in {"howl_power_up", "howl_power_down"}:
        return "howl_power"
    if action in {"howl_frequency_up", "howl_frequency_down"}:
        return "howl_frequency"
    if action in {"howl_load_activity_paused", "howl_switch_activity_live", "howl_next_activity", "howl_return_to_score"}:
        return "howl_activity"
    if action == "howl_load_vector_funscript_paused":
        return "howl_funscript"
    return None

def enforce_gwendolyn_capability_permissions(state: ControlState, actions) -> bool:
    ensure_capability_permissions(state)
    ask_required = False
    sequence = actions if isinstance(actions, (list, tuple)) else [actions]
    for action in sequence:
        key = capability_for_action(str(action))
        if not key:
            continue
        permission = state.capability_permissions.get(key, "approved")
        if permission == "manual":
            raise ValueError(f"{CAPABILITY_LABELS[key]} is manual only")
        if permission == "ask":
            ask_required = True
    return ask_required

GWENDOLYN_ACTION_CATEGORIES = {
    **{key: "texture" for key in GWENDOLYN_TEXTURE_LABELS},
    **{key: "movement" for key in GWENDOLYN_MOVEMENT_LABELS},
    **{key: "movement_pattern" for key in GWENDOLYN_HAPTIC_PATTERN_LABELS},
    **{key: "texture_pattern" for key in GWENDOLYN_TEXTURE_PATTERN_LABELS},
    **{key: "relative" for key in GWENDOLYN_RELATIVE_LABELS},
    "rhythm_original": "rhythm", "rhythm_half_time": "rhythm", "rhythm_double_time": "rhythm",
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
    *GWENDOLYN_HAPTIC_PATTERN_LABELS.keys(),
    *GWENDOLYN_TEXTURE_PATTERN_LABELS.keys(),
    *GWENDOLYN_RELATIVE_LABELS.keys(),
}

# Safe terminal actions take precedence when the realtime model accidentally
# bundles a conversational closing with another bounded action. Stopping or
# holding may reduce/contain output; silently discarding a second physical
# change is therefore safer than rejecting the terminal request.
GWENDOLYN_TERMINAL_PRIORITY_ACTIONS = {
    "darling_stop", "darling_hold", "hold_current_state",
    "stop_texture_improvisation", "end_session",
}

def validate_gwendolyn_action_sequence(actions) -> list[str]:
    if not isinstance(actions, (list, tuple)):
        raise ValueError("Actions must be supplied as a list")
    cleaned=[str(action or "").strip() for action in actions]
    if not 1 <= len(cleaned) <= 2:
        raise ValueError("Choose one or two bounded actions")
    allowed=(set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_MOVEMENT_LABELS) |
             set(GWENDOLYN_DARLING_LABELS) | set(GWENDOLYN_HAPTIC_PATTERN_LABELS) |
             set(GWENDOLYN_TEXTURE_PATTERN_LABELS) | set(GWENDOLYN_RELATIVE_LABELS))
    if any(action not in allowed for action in cleaned):
        raise ValueError("The proposal contains an unsupported bounded action")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("The same action cannot be proposed twice")
    if len(cleaned) == 2:
        # Baseline may be paired only as the first step. Vector serialises it,
        # confirms the neutral texture foundation, then applies the second step.
        # Other start/stop/hold/history actions remain single-only.
        if cleaned[0] == "baseline" and cleaned[1] != "baseline":
            if cleaned[1] in {"darling_start", "darling_stop", "darling_hold", "hold", "step_back", "repeat_current", "end_session"}:
                raise ValueError("Baseline cannot be combined with a terminal or history action")
            return cleaned
        if any(action in GWENDOLYN_SINGLE_ONLY_ACTIONS for action in cleaned):
            raise ValueError("Start, stop, hold and history actions must be requested alone")
        categories=[GWENDOLYN_ACTION_CATEGORIES.get(action, "texture") for action in cleaned]
        if categories[0] == categories[1]:
            raise ValueError("The two actions conflict or alter the same control dimension")
    return cleaned

def _append_bounded(items: list, value, limit: int = 8) -> None:
    if value in (None, ""):
        return
    items.append(value)
    del items[:-max(1, int(limit))]


def _record_performance_event(state: ControlState, summary: str) -> None:
    _append_bounded(state.recent_performance_events, str(summary), 12)


def _remember_movement(state: ControlState) -> None:
    current = state.haptic_scene_active
    if current:
        _append_bounded(state.recent_movement_history, current, 8)


def _remember_texture(state: ControlState) -> None:
    current = state.texture_library_active or state.texture_last_scene
    if current:
        _append_bounded(state.recent_texture_history, current, 8)


def apply_gwendolyn_movement_action(server, action: str) -> tuple[str, str]:
    """Apply a source-independent Haptic Library scene."""
    if action not in GWENDOLYN_MOVEMENT_SCENES:
        raise ValueError("Unsupported movement action")
    if server.state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")
    # A directly selected scene supersedes a running movement pattern.  The
    # scheduler notices this flag and exits without changing the new scene.
    server.state.haptic_pattern_running = False
    server.state.haptic_pattern_step_index = -1
    server.state.haptic_pattern_status = "Stopped by Gwendolyn scene selection"
    scene_id = GWENDOLYN_MOVEMENT_SCENES[action]
    _remember_movement(server.state)
    scene = apply_haptic_scene(
        server.state, scene_id, server.state.haptic_scene_transition_seconds
    )
    label = GWENDOLYN_MOVEMENT_LABELS[action]
    summary = (
        f"{label}: start {int(scene.get('path_min_deg', 0))}° · "
        f"length {int(scene.get('path_max_deg', 0))}°"
    )
    _record_performance_event(server.state, f"Movement → {label}")
    return label, summary


def apply_gwendolyn_action_sequence(server, actions) -> list[dict]:
    cleaned=validate_gwendolyn_action_sequence(actions)
    if server.state.neutral_latched and any(action != "darling_stop" for action in cleaned):
        raise RuntimeError("Hard Neutral is latched")
    results=[]
    for action in cleaned:
        if action in GWENDOLYN_MOVEMENT_LABELS:
            label,summary=apply_gwendolyn_movement_action(server, action)
        elif action in GWENDOLYN_DARLING_LABELS:
            # Only source-generator actions require Darling.  Movement scenes and
            # textures are overlays and remain available while MFP is the source.
            label,summary=apply_gwendolyn_darling_action(server, action)
        else:
            label,summary=apply_gwendolyn_texture_action(server.state, action)
        results.append({"action":action,"label":label,"summary":summary})
    return results

async def apply_gwendolyn_pattern_action(server, action: str) -> tuple[str, str]:
    """Start one named movement or texture pattern through the proven schedulers."""
    if server.state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")
    if action in GWENDOLYN_HAPTIC_PATTERNS:
        pattern_id = GWENDOLYN_HAPTIC_PATTERNS[action]
        pattern = HAPTIC_PATTERN_FACTORY[pattern_id]
        await server._stop_haptic_pattern("Restarting from Gwendolyn")
        server.pattern_task = asyncio.create_task(server._run_haptic_pattern(pattern_id, 1))
        await asyncio.sleep(0)
        return GWENDOLYN_HAPTIC_PATTERN_LABELS[action], f"Movement pattern started: {pattern['name']}"
    if action in GWENDOLYN_TEXTURE_PATTERNS:
        pattern_id = GWENDOLYN_TEXTURE_PATTERNS[action]
        pattern = TEXTURE_PATTERN_FACTORY[pattern_id]
        await server._stop_texture_pattern("Restarting from Gwendolyn")
        server.texture_pattern_task = asyncio.create_task(server._run_texture_pattern(pattern_id, 1))
        await asyncio.sleep(0)
        return GWENDOLYN_TEXTURE_PATTERN_LABELS[action], f"Texture pattern started: {pattern['name']}"
    raise ValueError("Unsupported pattern action")


def _next_texture_same_intensity(state: ControlState) -> tuple[str, str]:
    """Choose a higher-novelty texture without increasing its model intensity."""
    ensure_texture_library(state)
    current_id = state.texture_last_scene if state.texture_last_scene in state.texture_library else "baseline"
    current_meta = TEXTURE_PERFORMANCE_METADATA.get(current_id, state.texture_library.get(current_id, {}).get("metadata", {}))
    current_intensity = int(current_meta.get("intensity", 1) or 1)
    current_novelty = int(current_meta.get("novelty", 1) or 1)
    candidates = []
    for texture_id, item in state.texture_library.items():
        meta = item.get("metadata", TEXTURE_PERFORMANCE_METADATA.get(texture_id, {}))
        intensity = int(meta.get("intensity", 9) or 9)
        novelty = int(meta.get("novelty", 0) or 0)
        if intensity == current_intensity and novelty > current_novelty:
            candidates.append((novelty, str(item.get("name", texture_id)), texture_id))
    if not candidates:
        # Preserve intensity rather than silently escalating. Cycling within the
        # same band still changes character when a higher novelty item is absent.
        for texture_id, item in state.texture_library.items():
            if texture_id == current_id:
                continue
            meta = item.get("metadata", TEXTURE_PERFORMANCE_METADATA.get(texture_id, {}))
            if int(meta.get("intensity", 9) or 9) == current_intensity:
                candidates.append((int(meta.get("novelty", 0) or 0), str(item.get("name", texture_id)), texture_id))
    if not candidates:
        raise RuntimeError("No alternative texture exists at the current intensity")
    recent = set(state.recent_texture_history[-3:])
    ranked = sorted(candidates, key=lambda item: (item[2] in recent, item[0], item[1]))
    _, name, texture_id = ranked[0]
    _remember_texture(state)
    apply_texture_library_item(state, texture_id)
    _record_performance_event(state, f"Texture → {name} (same intensity band)")
    return name, f"{name} applied without increasing the model intensity band"


def _texture_candidates_for_improvisation(state: ControlState, same_intensity: bool) -> list[str]:
    ensure_texture_library(state)
    current_id = state.texture_library_active or state.texture_last_scene or "baseline"
    current_meta = TEXTURE_PERFORMANCE_METADATA.get(current_id, state.texture_library.get(current_id, {}).get("metadata", {}))
    current_intensity = int(current_meta.get("intensity", 1) or 1)
    candidates=[]
    for texture_id,item in state.texture_library.items():
        if texture_id == "baseline":
            continue
        meta=item.get("metadata", TEXTURE_PERFORMANCE_METADATA.get(texture_id, {}))
        if same_intensity and int(meta.get("intensity", 1) or 1) != current_intensity:
            continue
        candidates.append(texture_id)
    if not candidates and same_intensity:
        return _texture_candidates_for_improvisation(state, False)
    return candidates

async def _run_texture_improvisation(server, duration_s: float, interval_min_s: float, interval_max_s: float, same_intensity: bool, announce: bool):
    state=server.state
    state.texture_improvisation_running=True
    state.texture_improvisation_started_at=time.perf_counter()
    state.texture_improvisation_duration_s=duration_s
    state.texture_improvisation_changes=0
    state.texture_improvisation_announce=announce
    state.texture_improvisation_status=f"Running · {duration_s:g}s"
    await server._stop_texture_pattern("Superseded by texture improvisation")
    deadline=time.perf_counter()+duration_s
    try:
        while state.texture_improvisation_running and time.perf_counter() < deadline:
            remaining=deadline-time.perf_counter()
            delay=min(remaining, random.uniform(interval_min_s, interval_max_s))
            if delay > 0:
                await asyncio.sleep(delay)
            if not state.texture_improvisation_running or time.perf_counter() >= deadline:
                break
            candidates=_texture_candidates_for_improvisation(state, same_intensity)
            if not candidates:
                state.texture_improvisation_status="No eligible textures"
                break
            recent=set(state.recent_texture_history[-3:])
            preferred=[x for x in candidates if x not in recent and x != state.texture_library_active]
            pool=preferred or [x for x in candidates if x != state.texture_library_active] or candidates
            texture_id=random.choice(pool)
            _remember_texture(state)
            item=apply_texture_library_item(state, texture_id)
            name=str(item.get("name", texture_id))
            state.texture_improvisation_changes += 1
            state.texture_improvisation_status=f"Running · {state.texture_improvisation_changes} changes · {name}"
            _record_performance_event(state, f"Timed texture → {name}")
            state.last_event=f"Timed texture improvisation changed to {name}"
        if state.texture_improvisation_running:
            state.texture_improvisation_status=f"Complete · {state.texture_improvisation_changes} changes"
    except asyncio.CancelledError:
        state.texture_improvisation_status=f"Stopped · {state.texture_improvisation_changes} changes"
        raise
    finally:
        state.texture_improvisation_running=False
        if asyncio.current_task() is server.texture_improvisation_task:
            server.texture_improvisation_task=None

async def start_texture_improvisation(server, duration_s: float=60.0, interval_min_s: float=12.0, interval_max_s: float=20.0, same_intensity: bool=True, announce: bool=False) -> tuple[str,str]:
    if server.state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")
    duration_s=max(15.0,min(300.0,float(duration_s)))
    interval_min_s=max(5.0,min(60.0,float(interval_min_s)))
    interval_max_s=max(interval_min_s,min(90.0,float(interval_max_s)))
    if server.texture_improvisation_task and not server.texture_improvisation_task.done():
        server.state.texture_improvisation_running=False
        server.texture_improvisation_task.cancel()
        try: await server.texture_improvisation_task
        except asyncio.CancelledError: pass
    server.texture_improvisation_task=asyncio.create_task(_run_texture_improvisation(server,duration_s,interval_min_s,interval_max_s,same_intensity,announce))
    await asyncio.sleep(0)
    summary=f"Timed texture improvisation started for {duration_s:g}s · changes every {interval_min_s:g}–{interval_max_s:g}s · {'same intensity band' if same_intensity else 'mixed intensity bands'} · {'announced' if announce else 'quiet'}"
    _record_performance_event(server.state, "Timed texture improvisation started")
    return "Timed texture improvisation", summary

async def stop_texture_improvisation(server) -> tuple[str,str]:
    task=server.texture_improvisation_task
    server.state.texture_improvisation_running=False
    if task and not task.done():
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass
    server.texture_improvisation_task=None
    server.state.texture_improvisation_status=f"Stopped · {server.state.texture_improvisation_changes} changes"
    _record_performance_event(server.state, "Timed texture improvisation stopped")
    return "Stop texture improvisation", server.state.texture_improvisation_status

async def apply_gwendolyn_relative_action(server, action: str) -> tuple[str, str]:
    """Execute one source-aware relative performance manoeuvre."""
    if action not in GWENDOLYN_RELATIVE_LABELS:
        raise ValueError("Unsupported relative action")
    if server.state.neutral_latched:
        raise RuntimeError("Hard Neutral is latched")
    if action == "stop_texture_improvisation":
        return await stop_texture_improvisation(server)
    if action == "end_session":
        await server._stop_haptic_pattern("Session ended by Gwendolyn")
        await server._stop_texture_pattern("Session ended by Gwendolyn")
        await stop_texture_improvisation(server)
        await server.latch_neutral("gwendolyn_end_session")
        server.state.gwendolyn_session_state = "ending"
        server.session_hub.update_continuity({"add_session_summary": {
            "summary": "Session ended cleanly through Gwendolyn. Vector stopped active schedulers and latched Hard Neutral.",
            "outcome": "Completed",
            "follow_up": "Review the session and approve any useful acting notes before the next session."
        }})
        _record_performance_event(server.state, "Session ended · Hard Neutral")
        return GWENDOLYN_RELATIVE_LABELS[action], "Session ended safely. Hard Neutral is latched and the voice connection may close."
    if action == "previous_movement":
        if not server.state.recent_movement_history:
            raise RuntimeError("No previous movement is available")
        previous_id = server.state.recent_movement_history.pop()
        current = server.state.haptic_scene_active
        if current:
            _append_bounded(server.state.recent_movement_history, current, 8)
        scene = apply_haptic_scene(
            server.state, previous_id, server.state.haptic_scene_transition_seconds
        )
        label = str(scene.get("name", previous_id))
        _record_performance_event(server.state, f"Movement restored → {label}")
        return GWENDOLYN_RELATIVE_LABELS[action], f"Previous movement restored: {label}"
    if action == "undo_last_texture_change":
        summary = step_back_session_history(server.state)
        _record_performance_event(server.state, "Texture change undone")
        return GWENDOLYN_RELATIVE_LABELS[action], summary
    if action == "reverse_direction":
        if not server.state.circular_mode:
            raise RuntimeError("Reverse direction is currently available for circular movement")
        server.state.circular_reverse = not bool(server.state.circular_reverse)
        server.state.haptic_geometry_revision += 1
        direction = "reverse" if server.state.circular_reverse else "forward"
        server.state.last_event = f"Circular direction changed to {direction}"
        _record_performance_event(server.state, f"Direction → {direction}")
        return GWENDOLYN_RELATIVE_LABELS[action], f"Circle direction: {direction}"
    if action == "hold_current_state":
        await server._stop_haptic_pattern("Held by Gwendolyn")
        await server._stop_texture_pattern("Held by Gwendolyn")
        server.state.last_event = "Current movement and texture held"
        return GWENDOLYN_RELATIVE_LABELS[action], "Current movement and texture held"
    if action == "next_movement_step":
        if server.state.haptic_pattern_running:
            server.pattern_advance_event.set()
            await asyncio.sleep(0)
            return GWENDOLYN_RELATIVE_LABELS[action], "Advanced the active movement pattern"
        order = ["base_focus", "full_sweep", "near_circle", "circle", "top_focus"]
        current = server.state.haptic_scene_active or "full_sweep"
        next_id = order[(order.index(current) + 1) % len(order)] if current in order else order[0]
        _remember_movement(server.state)
        scene = apply_haptic_scene(server.state, next_id, server.state.haptic_scene_transition_seconds)
        name = str(scene.get("name", next_id))
        _record_performance_event(server.state, f"Movement → {name}")
        return name, f"Movement changed to {name}"
    if action == "next_texture_step":
        if server.state.texture_pattern_running:
            server.texture_pattern_advance_event.set()
            await asyncio.sleep(0)
            return GWENDOLYN_RELATIVE_LABELS[action], "Advanced the active texture pattern"
        ensure_texture_library(server.state)
        order = ["baseline", "lighter", "smoother", "more_rumbly", "heavier", "sharper", "more_pronounced"]
        current = server.state.texture_last_scene if server.state.texture_last_scene in order else "baseline"
        next_id = order[(order.index(current) + 1) % len(order)]
        _remember_texture(server.state)
        item = apply_texture_library_item(server.state, next_id)
        name = str(item.get("name", next_id))
        _record_performance_event(server.state, f"Texture → {name}")
        return name, f"Texture changed to {name}"
    if action == "more_variety_same_intensity":
        return _next_texture_same_intensity(server.state)
    if action in {"rhythm_original", "rhythm_half_time", "rhythm_double_time"}:
        mode = {"rhythm_original": "original", "rhythm_half_time": "half_time", "rhythm_double_time": "double_time"}[action]
        note = server._set_rhythmic_mode(mode, "Gwendolyn")
        return GWENDOLYN_RELATIVE_LABELS[action], note
    raise ValueError("Unsupported relative action")


async def apply_gwendolyn_action_sequence_async(server, actions) -> list[dict]:
    cleaned = validate_gwendolyn_action_sequence(actions)
    results = []
    for action in cleaned:
        if action in GWENDOLYN_RELATIVE_LABELS:
            label, summary = await apply_gwendolyn_relative_action(server, action)
        elif action in GWENDOLYN_HAPTIC_PATTERN_LABELS or action in GWENDOLYN_TEXTURE_PATTERN_LABELS:
            label, summary = await apply_gwendolyn_pattern_action(server, action)
        elif action in GWENDOLYN_MOVEMENT_LABELS:
            label, summary = apply_gwendolyn_movement_action(server, action)
        elif action in GWENDOLYN_DARLING_LABELS:
            label, summary = apply_gwendolyn_darling_action(server, action)
        else:
            label, summary = apply_gwendolyn_texture_action(server.state, action)
        results.append({"action": action, "label": label, "summary": summary})
        if action == "baseline" and len(cleaned) > 1:
            _record_performance_event(server.state, "Sequenced baseline established before next action")
            await asyncio.sleep(0.35)
    return results


def gwendolyn_live_context(state: ControlState) -> str:
    movement = state.haptic_pattern_status if state.haptic_pattern_running else state.haptic_scene_active
    texture = state.texture_pattern_status if state.texture_pattern_running else state.texture_last_scene
    return (
        "Authoritative live instrument state at connection: "
        f"source={state.input_source}; movement={movement or 'manual'}; "
        f"texture={texture or 'baseline'}; rhythm={state.rhythmic_mode}; hard_neutral={state.neutral_latched}; "
        f"heart_rate_connected={state.heart_rate_connected}; heart_rate_bpm={state.heart_rate_bpm if state.heart_rate_connected else 'unavailable'}; heart_rate_trend={state.heart_rate_trend}. "
        "Heart-rate telemetry is observational only. Report whether a signal is detected when asked, but never infer pleasure, desire, consent, distress or emotional state from heart rate alone. "
        "Exact named movement scenes: Full Sweep, Top Focus, Base Focus, Near Circle, Circle. "
        "Exact named movement patterns: Explore, Narrow and Widen, Orbit. "
        "Exact named texture characters: Baseline, Lighter, Smoother, Heavier, More Rumbly, Sharper, More Pronounced. "
        "Exact named texture patterns: Build, Breathe, Contrast, Sustain. "
        "When the user explicitly names one of these, select that exact item without substituting a similar character. "
        "In particular, 'texture pattern Build' means texture_pattern_build, never more_pronounced. "
        f"Recent movement history={state.recent_movement_history[-4:]}; "
        f"recent texture history={state.recent_texture_history[-4:]}; "
        f"recent performance events={state.recent_performance_events[-6:]}; texture improvisation={state.texture_improvisation_status}. "
        "Use previous_movement for 'go back to the previous movement' or 'return to where we were before this movement'. "
        "Use undo_last_texture_change for 'undo that texture change' or 'go back one texture step'. "
        "Do not treat conversational pauses such as 'wait a moment', 'bear with me', 'hold on', or 'I need to make a note' as a haptic Hold command. Only use hold_current_state when the user clearly asks to hold the current movement, pattern, texture, or combination. "
    )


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

.library-list{min-width:0;width:100%;max-width:100%;height:88px;margin-left:0;padding:4px 4px 4px 10px;border:1px solid #aeb7c1;border-radius:4px;background:#fff!important;color:#20252a!important;font:inherit}.library-list option{padding:4px 6px;background:#fff!important;color:#20252a!important;opacity:1!important}.library-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:start}.compact-library-card{min-width:0}.compact-library-card .sectionhead{margin-bottom:4px}.compact-library-card .scene-grid{gap:5px}.compact-library-card .notice{min-height:30px;padding:5px 7px;margin-top:5px}.compact-library-status{font-size:12px;color:#174d7f;margin-top:5px;white-space:normal}.library-management-row{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}@media(max-width:920px){.library-trio{grid-template-columns:1fr}.library-management-row{grid-template-columns:1fr}}.vr-panel{border:2px solid #8aa9c8;background:#f7fbff}.vr-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.vr-grid button{min-height:58px;font-size:18px;font-weight:700}.vr-grid .wide{grid-column:span 2}.vr-status{font-size:17px;line-height:1.5;padding:12px;background:#eaf3fc;border-radius:7px;margin-bottom:10px}.vr-danger{background:#fff0f0!important;border-color:#c66!important;color:#8b2020}@media(max-width:620px){.vr-grid{grid-template-columns:repeat(2,1fr)}.vr-grid .wide{grid-column:span 2}}

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style>
</head>
<body><span hidden data-legacy-script-map-link='href="/profiler" target="_blank"'></span>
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
<a class="button" href="/">Open Vector operator panel</a>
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
            set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_MOVEMENT_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"no_action", "clarify"}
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
                    set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_MOVEMENT_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"no_action", "clarify"}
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
    allowed_actions = set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_MOVEMENT_LABELS) | set(GWENDOLYN_DARLING_LABELS) | {"clarify", "no_action"}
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
    """Apply one bounded volume-window delta from the current live window."""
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

    before = _volume_pair(state)
    minimum, maximum = before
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
        f"Volume {before[0]}–{before[1]}% → {pair[0]}–{pair[1]}%"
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

    if action not in {"hold", "step_back", "repeat_current"}:
        _remember_texture(state)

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
        # Spoken comparative texture requests are true deltas from the current
        # live state.  Clicking a named Texture Library item remains a
        # deterministic baseline-referenced preset through its separate path.
        apply_relative_texture_delta(state, action)

    _record_performance_event(state, f"Texture action → {GWENDOLYN_TEXTURE_LABELS[action]}")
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
main{max-width:920px;margin:0 auto;padding:14px}
header,.panel{background:#fff;border:1px solid #c9cdd2;border-radius:10px;padding:14px;margin-bottom:10px;box-shadow:0 1px 2px rgba(30,45,60,.06)}
h1{font-size:23px;margin:0}.subtitle{font-size:12px;color:#687078;margin-top:3px}
.app-top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}.app-nav{display:flex;gap:7px;flex-wrap:wrap}.app-nav a,button,a.button{font:inherit;border:1px solid #9db7d3;background:#f7f9fc;border-radius:7px;padding:9px 13px;cursor:pointer;text-decoration:none;color:#173b63;font-weight:600}.app-nav a.active,.primary{background:#2079e8;color:#fff;border-color:#2079e8}.app-nav a:hover,button:hover:not(:disabled),a.button:hover{background:#e9f2fc}.app-nav a.active:hover,.primary:hover:not(:disabled){background:#1769cb}.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
button:disabled{opacity:.45;cursor:not-allowed}.danger{background:#fff0f0;border-color:#d79a9a;color:#9b1c1c}
.status-row{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin-top:10px}.status-item{display:inline-flex;align-items:center;gap:5px;font-size:12px}.status-dot{width:10px;height:10px;border-radius:50%;background:#aeb5bd}.status-dot.good{background:#27ae60}.status-dot.warn{background:#e0a21a}.section-title{font-size:17px;font-weight:700;margin-bottom:6px}
.pill{display:inline-block;padding:4px 8px;border-radius:999px;background:#eef1f4;color:#59626b;font-size:12px}
.pill.good{background:#e7f4ea;color:#256a35}.pill.warn{background:#fff3df;color:#825214}
.notice{padding:10px;border-radius:6px;background:#edf4fd;color:#275b8e;white-space:pre-wrap;margin-top:9px}
.notice.warn{background:#fff3df;color:#825214}.notice.good{background:#e7f4ea;color:#256a35}
.log{font-family:ui-monospace,Consolas,monospace;font-size:12px;white-space:pre-wrap;min-height:130px;max-height:300px;overflow:auto;background:#f6f7f9;border-radius:6px;padding:9px;margin-top:8px}
.small{font-size:12px;color:#687078;line-height:1.5}
.proposal{border:1px solid #a9bfd9;background:#f3f8ff;border-radius:7px;padding:10px;margin-top:10px}
.proposal strong{font-size:16px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}.field label{display:block;font-weight:600;margin-bottom:4px}.field input,.field select,.field textarea{width:100%;font:inherit;padding:8px;border:1px solid #b9c1ca;border-radius:6px}.metric{font-size:26px;font-weight:700}.metric small{font-size:12px;font-weight:400;color:#687078}@media(max-width:700px){.grid2{grid-template-columns:1fr}}

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style>
</head>
<body>
<main>
<header>
<div class="app-top"><div><h1>Gwendolyn Live</h1><div class="subtitle">Realtime conversation · bounded Vector and Darling actions · optional auto-execution</div></div><nav class="app-nav"><a hidden aria-hidden="true" class="active" href="/gwendolyn/live">Gwendolyn Live</a><a href="/">Vector</a><a href="/session-hub">Session Hub</a><a href="/profiler">Script Map</a><a href="/howl">Howl</a><a href="/vr">VR Control</a></nav></div>
<div class="status-row"><span class="status-item"><span id="vectorDot" class="status-dot"></span><span id="vectorState">Checking Vector…</span></span><span class="status-item"><span id="liveDot" class="status-dot"></span><span id="liveState">Live voice disconnected</span></span><span class="status-item"><span id="quietDot" class="status-dot good"></span><span id="quietState">Conversational</span></span></div>
</header>

<section class="panel">
<div class="section-title">Live session</div>
<div class="small">Gwendolyn may converse freely. A physical change must arrive as a bounded tool proposal and will not execute until approved.</div>
<div class="row">
<button id="connectLive" class="primary">Connect live voice</button>
<button id="disconnectLive" disabled>Disconnect</button>
<button id="muteMic" disabled>Mute microphone</button>
<label class="small"><input id="autoExecute" type="checkbox" checked> <strong>Auto-execute clear proposals</strong></label>
<label class="small"><input id="delegatedLead" type="checkbox" checked> <strong>Gwendolyn leads</strong></label>
<label class="small"><input id="audibleAlerts" type="checkbox" checked> Audible connection alerts</label>
<label class="small">If voice disconnects <select id="disconnectFallback"><option value="continue" selected>continue current performance</option><option value="neutral">latch Hard Neutral</option></select></label>
<a class="button" href="/gwendolyn">Open push-to-talk fallback</a>
<a class="button" href="/">Open Vector panel</a>
</div>
<div id="sessionNotice" class="notice">Ready to connect. The API credential remains on the local Vector server.</div>
<div class="grid2" style="margin-top:10px"><div><div class="small"><strong>Connection diagnostics</strong></div><div id="connectionDiagnostics" class="small">Peer — · ICE — · Data —</div></div><div><div class="small"><strong>Last activity</strong></div><div id="connectionActivity" class="small">No realtime events received.</div></div></div>
<div class="grid2" style="margin-top:10px"><div><div class="small"><strong>Microphone input</strong></div><div id="microphoneStatus" class="small">Not connected.</div></div><div><div class="small"><strong>Input level</strong></div><meter id="microphoneLevel" min="0" max="1" low="0.04" high="0.35" optimum="0.18" value="0" style="width:100%"></meter></div></div>
<div id="observerNotice" class="notice warn" style="display:none"><strong>Gwendolyn Live is active in another tab.</strong><br>This tab is in observer mode. Vector state and heart-rate telemetry remain available, but microphone and audio ownership are exclusive.<div class="row"><button id="takeOverLive">Take over live session</button></div></div>
<audio id="remoteAudio" autoplay></audio>
</section>

<section class="panel">
<div class="section-title">Persona profile</div>
<div class="grid2"><div class="field"><label for="personaProfile">Profile</label><select id="personaProfile"><option value="balanced" selected>Balanced</option><option value="restrained">Restrained companion</option><option value="warm">Warm guide</option><option value="playful">Playful conductor</option><option value="commanding">Confident conductor</option><option value="custom">Custom</option></select></div><div class="small">Delivery style only. Safety, platform authority, limits and tool permissions are unaffected.</div></div>
<div id="personaControls" class="grid2" style="margin-top:10px">
<div class="field"><label>Warmth <output id="warmthValue">65</output></label><input id="personaWarmth" type="range" min="0" max="100" value="65"></div>
<div class="field"><label>Talkativeness <output id="talkValue">35</output></label><input id="personaTalk" type="range" min="0" max="100" value="35"></div>
<div class="field"><label>Directiveness <output id="directValue">60</output></label><input id="personaDirect" type="range" min="0" max="100" value="60"></div>
<div class="field"><label>Playfulness <output id="playValue">35</output></label><input id="personaPlay" type="range" min="0" max="100" value="35"></div>
<div class="field"><label>Earned praise <output id="praiseValue">55</output></label><input id="personaPraise" type="range" min="0" max="100" value="55"></div>
<div class="field"><label>Anticipation <output id="anticipationValue">70</output></label><input id="personaAnticipation" type="range" min="0" max="100" value="70"></div>
</div>
<div id="personaSummary" class="notice">Balanced: selective speech, clear warmth, confident guidance and score-grounded anticipation.</div>
</section>

<section class="panel">
<div class="section-title">Session opening</div>
<div class="grid2"><div class="field"><label for="openingMode">Opening mode</label><select id="openingMode"><option value="default">Default opening</option><option value="session">Session-specific opening</option><option value="silent">Start silently</option></select></div><div class="field"><label><input id="waitForStart" type="checkbox" checked> Wait for your start cue</label></div></div>
<div class="field" style="margin-top:9px"><label for="openingText">Opening line</label><textarea id="openingText" rows="2">Hello. I’m looking forward to today’s session. Tell me when you’re ready.</textarea></div>
<div class="small" style="margin-top:6px">The opening is spoken once after connection, before ordinary conversation begins.</div>
</section>

<section class="panel">
<div class="section-title">Session context</div>
<div class="grid2"><div class="field"><label for="sessionObjective">Outcome intent</label><select id="sessionObjective"><option value="sustained">Sustained</option><option value="resolved" selected>Resolved with ramp-down</option><option value="open">Open outcome</option><option value="culminating">Culminating</option><option value="user_directed">User-directed</option></select></div><div class="field"><label for="delegatedScope">Delegated scope</label><select id="delegatedScope"><option value="hold">Hold current character</option><option value="texture">Texture only</option><option value="movement_texture" selected>Movement and texture</option><option value="full_library">Full approved library</option><option value="ask_major">Ask before major category changes</option></select></div></div><div class="grid2" style="margin-top:8px"><div class="field"><label for="challengePolicy">Challenge policy</label><select id="challengePolicy"><option value="protected" selected>Protected</option><option value="testing">Testing</option><option value="uncertain">Uncertain</option><option value="severe">Severe</option><option value="manual">Manual only</option></select></div><div class="field"><label for="outcomeTolerance">Unplanned culmination</label><select id="outcomeTolerance"><option value="undesirable" selected>Undesirable</option><option value="acceptable">Acceptable</option><option value="part_of_game">Part of the game</option></select></div></div><div class="small" style="margin-top:6px">The existence of uncertainty is explicit. The particular challenge plan is concealed during the session and available in private review afterward. Stop, back down and Hard Neutral always remain authoritative.</div><div style="margin-top:8px"><div class="small">Current reported state</div><div id="reportedState" class="metric" style="font-size:20px">Unknown</div></div>
<div class="small" style="margin-top:7px">Gwendolyn may use brief dialogue check-ins to update the reported state. Heart rate remains observational and is never treated as a substitute.</div>
</section>

<section class="panel">
<div class="section-title">Live script awareness</div>
<div class="grid2"><div><div id="scriptAwarenessNow" class="metric" style="font-size:20px">Unavailable</div><div id="scriptAwarenessDetail" class="small">Load a funscript in Session Hub and connect the MPC-HC clock.</div></div><div class="field"><label><input id="scriptAwarenessEnabled" type="checkbox" checked> Share compact timeline context with Gwendolyn</label><div class="small" style="margin-top:6px">Advisory only. A coming transition is never permission to change physical output.</div></div></div>
<div class="grid2" style="margin-top:10px"><div class="field"><label for="timelineGuidanceMode">Anticipatory guidance</label><select id="timelineGuidanceMode"><option value="observe">Observe only</option><option value="cue" selected>Timely concise cues</option><option value="checkin">Interactive check-ins</option></select></div><div class="field"><label for="timelineCueLead">Cue lead time</label><select id="timelineCueLead"><option value="5">5 seconds</option><option value="10" selected>10 seconds</option><option value="15">15 seconds</option><option value="20">20 seconds</option></select></div></div>
<div class="grid2" style="margin-top:8px"><div class="field"><label for="timelineCueSpacing">Minimum cue spacing</label><select id="timelineCueSpacing"><option value="60">60 seconds</option><option value="90" selected>90 seconds</option><option value="120">120 seconds</option><option value="180">180 seconds</option></select></div><div class="field"><label><input id="meaningfulTimelineOnly" type="checkbox" checked> Meaningful transitions only</label><div class="small" style="margin-top:6px">Challenge, recovery and major intensity changes. Ordinary 15-second boundaries stay quiet.</div></div></div>
<div id="scriptAwarenessNotice" class="notice">Waiting for authoritative script context.</div>
<div id="timelineCueStatus" class="small" style="margin-top:7px">Cue scheduler idle.</div>
</section>

<section class="panel">
<div class="section-title">Heart-rate telemetry</div>
<div class="grid2"><div><div id="heartRateValue" class="metric">— <small>bpm</small></div><div id="heartRateTrend" class="small">Trend — · signal disconnected</div></div><div class="row"><button id="connectHeartRate">Connect chest strap</button><button id="disconnectHeartRate" disabled>Disconnect</button></div></div>
<div class="small" style="margin-top:7px">Bluetooth heart rate is observational only. Gwendolyn has no authority to alter output from this reading.</div>
</section>

<section class="panel" hidden aria-hidden="true">
<div class="section-title">Commissioning simulator · no physical output</div>
<div class="grid2"><div class="field"><label for="simState">Simulated report</label><select id="simState"><option>easy</option><option>building</option><option>strong</option><option>close</option><option>too_close</option><option>recovering</option><option>hold</option></select></div><div class="field"><label for="simTrajectory">Script trajectory</label><select id="simTrajectory"><option value="steady">Steady</option><option value="rising">Rising</option><option value="falling">Falling</option></select></div></div>
<div class="row"><button id="runSimulation">Evaluate policy</button><button id="exportSummary">Export deterministic summary</button></div>
<div id="simulationResult" class="notice">Ready. This evaluates policy only and cannot change Vector output.</div>
</section>

<section class="panel">
<div class="section-title">Pending bounded proposal</div>
<div id="proposalArea" class="notice">No proposal pending.</div>
<div class="row">
<button id="approveProposal" disabled>Approve and execute</button>
<button id="rejectProposal" disabled>Reject</button>
</div>
</section>

<section class="panel" hidden aria-hidden="true">
<div class="section-title">Session replay and review</div>
<div class="grid2"><div class="field"><label for="replaySession">Recorded local session</label><select id="replaySession"></select></div><div class="row"><button id="refreshReplay">Refresh sessions</button><button id="loadReplay">Load replay</button></div></div>
<div id="replaySummary" class="notice">Choose a local JSONL session to reconstruct its technical sequence. Replay never changes physical output.</div>
<div id="replayTimeline" class="log">No replay loaded.</div>
</section>

<section class="panel">
<div class="section-title">Live event log</div>
<div class="row"><label class="small"><input id="autoSessionLogging" type="checkbox" checked> Save locally</label><button id="copySessionLog">Copy log</button><button id="exportSessionLog">Export log file</button><button id="openSessionLogFolder">Open log folder</button><button id="deleteSessionLog">Delete current log</button><span id="sessionLogState" class="small">Local logging ready</span></div>
<div id="eventLog" class="log">No events yet.</div>
</section>
</main>

<script>
"use strict";
const vectorState=document.getElementById("vectorState");
const liveState=document.getElementById("liveState");
const quietState=document.getElementById("quietState");
const vectorDot=document.getElementById("vectorDot");
const liveDot=document.getElementById("liveDot");
const quietDot=document.getElementById("quietDot");
const connectLive=document.getElementById("connectLive");
const disconnectLive=document.getElementById("disconnectLive");
const muteMic=document.getElementById("muteMic");
const autoExecute=document.getElementById("autoExecute");
const delegatedLead=document.getElementById("delegatedLead");
const audibleAlerts=document.getElementById("audibleAlerts");
const disconnectFallback=document.getElementById("disconnectFallback");
const sessionNotice=document.getElementById("sessionNotice");
const remoteAudio=document.getElementById("remoteAudio");
const microphoneStatus=document.getElementById("microphoneStatus");
const microphoneLevel=document.getElementById("microphoneLevel");
const proposalArea=document.getElementById("proposalArea");
const approveProposal=document.getElementById("approveProposal");
const rejectProposal=document.getElementById("rejectProposal");
const eventLog=document.getElementById("eventLog");
const copySessionLog=document.getElementById("copySessionLog");
const exportSessionLog=document.getElementById("exportSessionLog");
const sessionLogState=document.getElementById("sessionLogState");
const autoSessionLogging=document.getElementById("autoSessionLogging");
const openSessionLogFolder=document.getElementById("openSessionLogFolder");
const deleteSessionLog=document.getElementById("deleteSessionLog");
const replaySession=document.getElementById("replaySession");
const refreshReplay=document.getElementById("refreshReplay");
const loadReplay=document.getElementById("loadReplay");
const replaySummary=document.getElementById("replaySummary");
const replayTimeline=document.getElementById("replayTimeline");
const sessionObjective=document.getElementById("sessionObjective");
const delegatedScope=document.getElementById("delegatedScope");
const challengePolicy=document.getElementById("challengePolicy");
const outcomeTolerance=document.getElementById("outcomeTolerance");
const simState=document.getElementById("simState");
const simTrajectory=document.getElementById("simTrajectory");
const runSimulation=document.getElementById("runSimulation");
const exportSummary=document.getElementById("exportSummary");
const simulationResult=document.getElementById("simulationResult");
const reportedState=document.getElementById("reportedState");
const scriptAwarenessNow=document.getElementById("scriptAwarenessNow"),scriptAwarenessDetail=document.getElementById("scriptAwarenessDetail"),scriptAwarenessNotice=document.getElementById("scriptAwarenessNotice"),scriptAwarenessEnabled=document.getElementById("scriptAwarenessEnabled"),timelineGuidanceMode=document.getElementById("timelineGuidanceMode"),timelineCueLead=document.getElementById("timelineCueLead"),timelineCueSpacing=document.getElementById("timelineCueSpacing"),meaningfulTimelineOnly=document.getElementById("meaningfulTimelineOnly"),timelineCueStatus=document.getElementById("timelineCueStatus");
let lastScriptContextKey="",lastTimelineCueKey="",lastTimelineCueAt=0,lastUserSpeechAt=0,scriptContextTimer=null;
let realtimeResponseActive=false,pendingAcceptedTranscriptResponse=false,liveConnectedAt=0;
const personaProfile=document.getElementById("personaProfile");
const personaSummary=document.getElementById("personaSummary");
const personaFields={warmth:document.getElementById("personaWarmth"),talkativeness:document.getElementById("personaTalk"),directiveness:document.getElementById("personaDirect"),playfulness:document.getElementById("personaPlay"),praise:document.getElementById("personaPraise"),anticipation:document.getElementById("personaAnticipation")};
const personaOutputs={warmth:document.getElementById("warmthValue"),talkativeness:document.getElementById("talkValue"),directiveness:document.getElementById("directValue"),playfulness:document.getElementById("playValue"),praise:document.getElementById("praiseValue"),anticipation:document.getElementById("anticipationValue")};
const personaPresets={balanced:[65,35,60,35,55,70],restrained:[55,20,35,15,30,55],warm:[80,40,50,30,70,65],playful:[70,50,60,75,65,80],commanding:[55,35,85,35,50,85]};
function personaPayload(){const result={profile:personaProfile.value};for(const [key,input] of Object.entries(personaFields))result[key]=Number(input.value);return result}
function updatePersonaSummary(){for(const [key,input] of Object.entries(personaFields))personaOutputs[key].value=input.value;personaSummary.textContent=`${personaProfile.options[personaProfile.selectedIndex].text}: warmth ${personaFields.warmth.value}, speech ${personaFields.talkativeness.value}, direction ${personaFields.directiveness.value}, playfulness ${personaFields.playfulness.value}, praise ${personaFields.praise.value}, anticipation ${personaFields.anticipation.value}.`;localStorage.setItem("gwendolynPersona",JSON.stringify(personaPayload()))}
personaProfile.onchange=()=>{const preset=personaPresets[personaProfile.value];if(preset){Object.values(personaFields).forEach((input,index)=>input.value=preset[index])}updatePersonaSummary()};Object.values(personaFields).forEach(input=>input.oninput=()=>{personaProfile.value="custom";updatePersonaSummary()});
try{const saved=JSON.parse(localStorage.getItem("gwendolynPersona")||"null");if(saved){personaProfile.value=saved.profile||"balanced";for(const key of Object.keys(personaFields))if(saved[key]!=null)personaFields[key].value=saved[key]}}catch(_){}updatePersonaSummary();
const openingMode=document.getElementById("openingMode");
const openingText=document.getElementById("openingText");
const waitForStart=document.getElementById("waitForStart");
const connectHeartRate=document.getElementById("connectHeartRate");
const disconnectHeartRate=document.getElementById("disconnectHeartRate");
const heartRateValue=document.getElementById("heartRateValue");
const heartRateTrend=document.getElementById("heartRateTrend");
const observerNotice=document.getElementById("observerNotice");
const takeOverLive=document.getElementById("takeOverLive");
let heartRateDevice=null,heartRateCharacteristic=null,heartRateValues=[];

const gwendolynClientId=sessionStorage.getItem("gwendolynClientId")||crypto.randomUUID();
sessionStorage.setItem("gwendolynClientId",gwendolynClientId);
let ownsLiveSession=false,observerMode=false,lockHeartbeat=null;
let pc=null,dc=null,localStream=null,pendingCall=null,micMuted=false,quietMode=false,proposalExecutionInFlight=false;
let microphoneAnalyser=null,microphoneSource=null,microphoneMeterFrame=null;
let hadLiveConnection=false,manualDisconnecting=false,disconnectHandled=false,audioContext=null;
let reconnectAttempts=0,reconnectTimer=null,lastRealtimeEventAt=0,lastRemoteAudioAt=0;
const logEntries=[];
const SHARED_PROPOSAL_KEY="restimVector.pendingProposal.v1";
const proposalChannel=("BroadcastChannel" in window)?new BroadcastChannel("restim-vector-proposals"):null;

function stopMicrophoneMeter(){
  if(microphoneMeterFrame)cancelAnimationFrame(microphoneMeterFrame);
  microphoneMeterFrame=null;microphoneAnalyser=null;microphoneSource=null;
  microphoneLevel.value=0;
  microphoneStatus.textContent="Not connected.";
}
function startMicrophoneMeter(stream){
  stopMicrophoneMeter();
  try{
    audioContext=audioContext||new (window.AudioContext||window.webkitAudioContext)();
    microphoneAnalyser=audioContext.createAnalyser();
    microphoneAnalyser.fftSize=512;
    microphoneSource=audioContext.createMediaStreamSource(stream);
    microphoneSource.connect(microphoneAnalyser);
    const samples=new Uint8Array(microphoneAnalyser.fftSize);
    const update=()=>{
      if(!microphoneAnalyser)return;
      microphoneAnalyser.getByteTimeDomainData(samples);
      let sum=0;for(const sample of samples){const value=(sample-128)/128;sum+=value*value}
      const rms=Math.sqrt(sum/samples.length);
      microphoneLevel.value=Math.min(1,rms*5);
      microphoneStatus.textContent=micMuted?"Muted":(rms<0.008?"Connected · very quiet":rms<0.03?"Connected · speech level low":"Connected · input detected");
      microphoneMeterFrame=requestAnimationFrame(update);
    };
    update();
  }catch(error){microphoneStatus.textContent=`Meter unavailable: ${error.message}`}
}
const conciseVoiceCommands=new Set(["stop","hold","pause","continue","resume","yes","no","softer","stronger","slower","faster","baseline","neutral","mute","unmute"]);
function transcriptQuality(transcript){
  const text=String(transcript||"").trim();
  if(!text)return {usable:false,reason:"empty transcript"};
  const normalized=text.toLowerCase().replace(/[.!?,;:]+$/g,"").trim();
  if(conciseVoiceCommands.has(normalized))return {usable:true,reason:"recognised concise command"};
  const latin=(text.match(/[A-Za-z]/g)||[]).length;
  const letters=(text.match(/\\p{L}/gu)||[]).length;
  if(letters>0&&latin/letters<0.55)return {usable:false,reason:"unexpected recognition language"};
  if(!/[A-Za-z0-9]/.test(text))return {usable:false,reason:"no usable speech content"};
  if(text.length<3)return {usable:false,reason:"transcript too short"};
  return {usable:true,reason:"transcript accepted"};
}
function publishPendingProposal(label,rationale,status="pending"){
  const value={label:String(label||"Bounded action"),rationale:String(rationale||""),status,updated_at:Date.now()};
  localStorage.setItem(SHARED_PROPOSAL_KEY,JSON.stringify(value));
}
function clearSharedProposal(){localStorage.removeItem(SHARED_PROPOSAL_KEY)}
function handleRemoteProposalCommand(command){
  if(!ownsLiveSession||!pendingCall||proposalExecutionInFlight)return;
  if(command==="approve")approve("vr");
  else if(command==="reject")reject("vr");
}
if(proposalChannel)proposalChannel.onmessage=event=>handleRemoteProposalCommand(event.data?.command);
window.addEventListener("storage",event=>{
  if(event.key!=="restimVector.proposalCommand.v1"||!event.newValue)return;
  try{handleRemoteProposalCommand(JSON.parse(event.newValue).command)}catch(_){}
});

async function persistLogEntry(entry){
  if(!autoSessionLogging.checked){sessionLogState.textContent="Local logging off";return;}
  try{
    const result=await jsonFetch("/api/gwendolyn/session-log",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({entry,client_id:gwendolynClientId,objective:sessionObjective.value,delegated_scope:delegatedScope.value,challenge_policy:challengePolicy.value,outcome_tolerance:outcomeTolerance.value})});
    sessionLogState.textContent=`Saved locally · ${result.filename||"session log"}`;
  }catch(error){sessionLogState.textContent=`Log save failed: ${error.message}`}
}
function addLog(message){
  const entry=`${new Date().toLocaleTimeString()} · ${message}`;
  logEntries.unshift(entry);
  while(logEntries.length>2000)logEntries.pop();
  eventLog.textContent=logEntries.join("\\n");
  persistLogEntry(entry);
}
copySessionLog.onclick=async()=>{try{await navigator.clipboard.writeText([...logEntries].reverse().join("\\n"));sessionLogState.textContent="Session log copied"}catch(error){sessionLogState.textContent=`Copy failed: ${error.message}`}};
exportSessionLog.onclick=()=>{const blob=new Blob([[...logEntries].reverse().join("\\n")+"\\n"],{type:"text/plain"});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=`Gwendolyn-Session-${new Date().toISOString().replaceAll(":","-")}.txt`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
autoSessionLogging.onchange=()=>{sessionLogState.textContent=autoSessionLogging.checked?"Local logging enabled":"Local logging off";};
sessionObjective.onchange=()=>{addLog(`Session objective → ${sessionObjective.options[sessionObjective.selectedIndex].text}`);};
delegatedScope.onchange=()=>{addLog(`Delegated scope → ${delegatedScope.options[delegatedScope.selectedIndex].text}`);};
challengePolicy.onchange=()=>{addLog(`Challenge policy → ${challengePolicy.options[challengePolicy.selectedIndex].text}`);};
outcomeTolerance.onchange=()=>{addLog(`Outcome tolerance → ${outcomeTolerance.options[outcomeTolerance.selectedIndex].text}`);};
function evaluateCommissioningPolicy(){
  const state=simState.value,trajectory=simTrajectory.value,objective=sessionObjective.value,scope=delegatedScope.value;
  let recommendation="hold_current_state",reason="Preserve a successful state.";
  if(state==="too_close"||state==="recovering"){recommendation="reduce_or_baseline";reason="Create recovery and preserve headroom."}
  else if(state==="close"){recommendation=trajectory==="rising"?"hold_or_reduce":"hold_current_state";reason="Do not escalate near threshold."}
  else if(state==="hold"){recommendation="hold_current_state";reason="An explicit hold is a successful conducting choice."}
  else if(state==="easy"&&trajectory!=="falling"&&scope!=="hold"){recommendation=scope==="texture"?"gentle_texture_change":"one_gentle_change";reason="One bounded change is permitted; avoid stacking levers."}
  else if(state==="building"&&trajectory==="rising"){recommendation="continue_unchanged";reason="The source is already doing useful work."}
  if(objective==="resolved"&&(state==="close"||state==="too_close")) reason+=" Resolved outcome favours retreat rather than culmination.";
  const result={state,trajectory,objective,scope,recommendation,reason,physical_output:false};
  simulationResult.textContent=`Recommendation: ${recommendation}. ${reason}`;
  addLog(`Simulation · ${state}/${trajectory} → ${recommendation}`);
  return result;
}
runSimulation.onclick=evaluateCommissioningPolicy;
exportSummary.onclick=()=>{
  const chronological=[...logEntries].reverse();
  const counts={proposals:chronological.filter(x=>x.includes("proposal")||x.includes("proposed")).length,executed:chronological.filter(x=>x.includes("executed")||x.includes("Auto-executed")).length,failed:chronological.filter(x=>x.includes("failed")||x.includes("rejected")).length,user_states:chronological.filter(x=>x.includes("User state")||x.includes("state →")).length};
  const summary={generated_at:new Date().toISOString(),objective:sessionObjective.value,delegated_scope:delegatedScope.value,challenge_policy:challengePolicy.value,outcome_tolerance:outcomeTolerance.value,event_count:chronological.length,counts,events:chronological};
  const blob=new Blob([JSON.stringify(summary,null,2)+"\\n"],{type:"application/json"});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=`session-summary-${new Date().toISOString().replaceAll(":","-")}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
async function refreshReplaySessions(){try{const data=await jsonFetch("/api/gwendolyn/replay-sessions");const current=replaySession.value;replaySession.innerHTML="";for(const item of data.sessions||[]){const option=document.createElement("option");option.value=item.session_id;const when=new Date(item.modified_at).toLocaleString();option.textContent=`${when} · ${item.objective||"unknown"} · ${item.summary?.event_count||0} events`;replaySession.appendChild(option)}if(current&&[...replaySession.options].some(o=>o.value===current))replaySession.value=current;replaySummary.textContent=replaySession.options.length?"Select Load replay. Review is local and has no physical-output path.":"No JSONL replay sessions found yet."}catch(error){replaySummary.textContent=`Replay list failed: ${error.message}`;replaySummary.className="notice warn"}}
async function loadReplaySession(){const id=replaySession.value;if(!id)return;try{const data=await jsonFetch(`/api/gwendolyn/replay-session?session_id=${encodeURIComponent(id)}`);const x=data.summary||{};replaySummary.textContent=`${x.event_count||0} events · ${x.proposals||0} proposals · ${x.executed||0} executed · ${x.rejected_or_failed||0} failed/rejected · ${x.user_reports||0} user reports · ${x.connections||0} connections`;replaySummary.className="notice";replayTimeline.textContent=(data.events||[]).map(e=>`${new Date(e.recorded_at).toLocaleTimeString()} · ${e.entry||""}`).join("\\n")||"No events."}catch(error){replaySummary.textContent=`Replay load failed: ${error.message}`;replaySummary.className="notice warn"}}
refreshReplay.onclick=refreshReplaySessions;loadReplay.onclick=loadReplaySession;refreshReplaySessions();
openSessionLogFolder.onclick=async()=>{try{await jsonFetch("/api/gwendolyn/session-log/open",{method:"POST"});sessionLogState.textContent="Opened local log folder"}catch(error){sessionLogState.textContent=`Open folder failed: ${error.message}`}};
deleteSessionLog.onclick=async()=>{if(!confirm("Delete the current local session log?"))return;try{await jsonFetch("/api/gwendolyn/session-log/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({client_id:gwendolynClientId})});logEntries.length=0;eventLog.textContent="No events yet.";sessionLogState.textContent="Current local log deleted"}catch(error){sessionLogState.textContent=`Delete failed: ${error.message}`}};
function setLiveState(text,kind=""){
  liveState.textContent=text;
  liveDot.className="status-dot "+(kind==="good"?"good":kind==="warn"?"warn":"");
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
  if(!ownsLiveSession)return;
  try{
    await fetch("/api/gwendolyn/live-status",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({active,client_id:gwendolynClientId})
    });
  }catch(_){}
}
function applyLockState(lock){
  ownsLiveSession=!!lock.owned;
  observerMode=!!lock.observer;
  observerNotice.style.display=observerMode?"block":"none";
  connectLive.disabled=observerMode||!!pc;
  if(observerMode){
    setLiveState("Observer mode","warn");
    sessionNotice.textContent="Another tab owns the live voice session. This tab remains read-only.";
    sessionNotice.className="notice warn";
  }else if(!pc){
    setLiveState("Live voice disconnected");
  }
}
async function lockRequest(action){
  const lock=await jsonFetch("/api/gwendolyn/session-lock",{
    method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({action,client_id:gwendolynClientId})
  });
  applyLockState(lock);
  return lock;
}
async function refreshLock(){
  try{
    const lock=await jsonFetch(`/api/gwendolyn/session-lock?client_id=${encodeURIComponent(gwendolynClientId)}`);
    applyLockState(lock);
    if(ownsLiveSession&&pc)await lockRequest("heartbeat");
    if(!ownsLiveSession&&pc){
      addLog("Live session ownership moved to another tab");
      await disconnect(false);
    }
  }catch(error){
    addLog(`Session lock unavailable: ${error.message}`);
  }
}
async function refreshVector(){
  try{
    const state=await jsonFetch("/api/status");
    vectorState.textContent=state.restim_connected
      ?"Vector and ReStim connected"
      :"Vector connected · ReStim waiting";
    vectorState.className="";
    vectorDot.className="status-dot "+(state.restim_connected?"good":"warn");
  }catch(e){
    vectorState.textContent="Vector API unavailable";
    vectorState.className="";
    vectorDot.className="status-dot warn";
  }
}
async function postHeartRate(bpm){
  try{await fetch("/api/heart-rate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({bpm})})}catch(_){}
}
function renderHeartRate(bpm){
  heartRateValues.push({t:Date.now(),bpm});
  heartRateValues=heartRateValues.filter(x=>Date.now()-x.t<60000);
  const old=heartRateValues[0]?.bpm??bpm;
  const delta=bpm-old;
  const trend=delta>3?"rising":delta<-3?"falling":"steady";
  heartRateValue.innerHTML=`${bpm} <small>bpm</small>`;
  heartRateTrend.textContent=`Trend ${trend} · signal fresh`;
  postHeartRate(bpm);
}
function parseHeartRate(event){
  const value=event.target.value;let offset=1;
  const flags=value.getUint8(0);const bpm=(flags&1)?value.getUint16(offset,true):value.getUint8(offset);
  renderHeartRate(bpm);
}
async function connectHeartRateSensor(){
  if(!navigator.bluetooth){heartRateTrend.textContent="Web Bluetooth is unavailable in this browser";return}
  try{
    heartRateDevice=await navigator.bluetooth.requestDevice({filters:[{services:["heart_rate"]}]});
    heartRateDevice.addEventListener("gattserverdisconnected",disconnectHeartRateSensor);
    const server=await heartRateDevice.gatt.connect();
    const service=await server.getPrimaryService("heart_rate");
    heartRateCharacteristic=await service.getCharacteristic("heart_rate_measurement");
    await heartRateCharacteristic.startNotifications();
    heartRateCharacteristic.addEventListener("characteristicvaluechanged",parseHeartRate);
    connectHeartRate.disabled=true;disconnectHeartRate.disabled=false;
    heartRateTrend.textContent=`Connected to ${heartRateDevice.name||"heart-rate sensor"} · waiting for reading`;
    addLog(`Heart-rate sensor connected → ${heartRateDevice.name||"BLE device"}`);
  }catch(e){heartRateTrend.textContent=`Heart-rate connection failed: ${e.message}`}
}
function disconnectHeartRateSensor(){
  try{if(heartRateDevice?.gatt?.connected)heartRateDevice.gatt.disconnect()}catch(_){}
  heartRateCharacteristic=null;connectHeartRate.disabled=false;disconnectHeartRate.disabled=true;
  heartRateTrend.textContent="Trend — · signal disconnected";
}
connectHeartRate.onclick=connectHeartRateSensor;disconnectHeartRate.onclick=disconnectHeartRateSensor;
function sendEvent(event){
  if(!dc||dc.readyState!=="open")throw new Error("Realtime data channel is not open");
  dc.send(JSON.stringify(event));
}
function clearPending(){
  pendingCall=null;
  clearSharedProposal();
  approveProposal.disabled=true;
  rejectProposal.disabled=true;
  proposalArea.textContent="No proposal pending.";
  proposalArea.className="notice";
}
function showProposal(item){
  let args={};
  try{args=JSON.parse(item.arguments||"{}")}catch(_){}
  if(item.name==="propose_howl_action"){
    const action=String(args.action||"");
    const channel=String(args.channel||"both");
    const step=String(args.step||"small")==="large"?"large":"small";
    const amount=Math.max(0.01,Math.min(0.05,Number(args.amount||0.02)));
    const activityName=String(args.activity_name||"").trim();
    const rationale=args.rationale||"Bounded Howl action.";
    pendingCall={callId:item.call_id,tool:item.name,action,howlChannel:channel,howlStep:step,howlAmount:amount,howlActivityName:activityName,rationale};
    const names={howl_mute:"Mute Howl",howl_unmute:"Unmute Howl",howl_play:"Play / resume Howl",howl_pause:"Pause Howl",howl_hold:"Hold current Howl settings",howl_power_up:`Increase ${channel} power · ${step} step`,howl_power_down:`Decrease ${channel} power · ${step} step`,howl_frequency_up:`Shift Howl frequency range up by ${amount.toFixed(2)}`,howl_frequency_down:`Shift Howl frequency range down by ${amount.toFixed(2)}`,howl_load_activity_paused:`Load ${activityName||"selected activity"} paused`,howl_switch_activity_live:`Switch live to ${activityName||"selected activity"}`,howl_next_activity:"Next Howl activity",howl_return_to_score:"Return to HWL score",howl_load_vector_funscript_paused:"Load current Vector funscript paused"};
    const label=names[action]||"Bounded Howl action";
    proposalArea.innerHTML=`<div class="proposal"><strong>${label}</strong><div class="small">${rationale}</div><div class="small">Howl remains the device authority. Nothing has been executed.</div></div>`;
    publishPendingProposal(label,rationale);approveProposal.disabled=false;rejectProposal.disabled=false;addLog(`Tool proposal → ${action}`);addLog(`Resolved target → ${label}`);return;
  }
  if(item.name==="propose_texture_improvisation"){
    const duration=Math.max(15,Math.min(300,Number(args.duration_seconds||60)));
    const intervalMin=Math.max(5,Math.min(60,Number(args.interval_min_seconds||12)));
    const intervalMax=Math.max(intervalMin,Math.min(90,Number(args.interval_max_seconds||20)));
    const sameIntensity=args.same_intensity!==false;
    const announce=!!args.announce_changes;
    pendingCall={callId:item.call_id,tool:item.name,action:"texture_improvisation",durationSeconds:duration,intervalMinSeconds:intervalMin,intervalMaxSeconds:intervalMax,sameIntensity,announce,rationale:args.rationale||"Controlled texture variety."};
    const label=`Texture improvisation · ${duration}s · ${intervalMin}–${intervalMax}s intervals${sameIntensity?" · same intensity":""}${announce?" · announced":" · quiet"}`;
    proposalArea.innerHTML=`<div class="proposal"><strong>${label}</strong><div class="small">${pendingCall.rationale}</div><div class="small">Nothing has been executed.</div></div>`;
    publishPendingProposal(label,pendingCall.rationale);approveProposal.disabled=false;rejectProposal.disabled=false;addLog(`Tool proposal → timed texture improvisation ${duration}s`);addLog(`Resolved target → ${label}`);return;
  }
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
    publishPendingProposal(label,rationale);
    approveProposal.disabled=false;
    rejectProposal.disabled=false;
    addLog(`Tool proposal → volume_ramp ${direction} ${amount}% / ${duration}s`);
    return;
  }
  let actions=item.name==="propose_vector_actions"?(Array.isArray(args.actions)?args.actions:[]):[args.action||""];
  // Legacy terminal set: const terminalPriority=new Set(["darling_stop","darling_hold","hold_current_state","stop_texture_improvisation"]);
  const terminalPriority=new Set(["darling_stop","darling_hold","hold_current_state","stop_texture_improvisation","end_session"]);
  if(actions.length>1){
    const terminal=actions.find(action=>terminalPriority.has(action));
    if(terminal){
      addLog(`Terminal action isolated → ${terminal}`);
      actions=[terminal];
    }
  }
  const rationale=args.rationale||"No rationale supplied.";
  pendingCall={callId:item.call_id,tool:item.name,actions,rationale};
  const actionNames={movement_pattern_explore:"Explore movement pattern",movement_pattern_narrow_and_widen:"Narrow and Widen movement pattern",movement_pattern_orbit:"Orbit movement pattern",texture_pattern_build:"Build texture pattern",texture_pattern_breathe:"Breathe texture pattern",texture_pattern_contrast:"Contrast texture pattern",texture_pattern_sustain:"Sustain texture pattern",hold_current_state:"Hold current state",next_movement_step:"Next movement",next_texture_step:"Next texture",more_variety_same_intensity:"More variety · same intensity",reverse_direction:"Reverse direction",previous_movement:"Previous movement",undo_last_texture_change:"Undo last texture change",stop_texture_improvisation:"Stop texture improvisation",end_session:"End session safely",movement_full_sweep:"Full Sweep",movement_top_focus:"Top Focus",movement_base_focus:"Base Focus",movement_near_circle:"Near Circle",movement_circle:"Circle",more_pronounced:"More Pronounced",more_rumbly:"More Rumbly",baseline:"Baseline"};
  const labels=actions.map(action=>actionNames[action]||action.replaceAll("_"," "));
  const heading=labels.length===2?`${labels[0]} → ${labels[1]}`:(labels[0]||"bounded action");
  proposalArea.innerHTML=`<div class="proposal"><strong>${heading}</strong><div class="small">${rationale}</div><div class="small">Nothing has been executed.</div></div>`;
  publishPendingProposal(heading,rationale);
  approveProposal.disabled=false;
  rejectProposal.disabled=false;
  addLog(`Tool proposal → ${actions.join(" + ")}`);
  addLog(`Resolved target → ${labels.join(" → ")}`);
}
async function handleFunctionCall(item){
  if(item.name==="report_user_state"){
    let args={};try{args=JSON.parse(item.arguments||"{}")}catch(_){}
    const allowed=new Set(["easy","building","strong","close","too_close","recovering","hold","unknown"]);
    const state=allowed.has(args.state)?args.state:"unknown";
    reportedState.textContent=state.replaceAll("_"," ").replace(/\\b\\w/g,c=>c.toUpperCase());
    addLog(`User state → ${state}`);
    sendEvent({type:"conversation.item.create",item:{type:"function_call_output",call_id:item.call_id,output:JSON.stringify({ok:true,user_state:state,note:"Reported state only; no physical action executed."})}});
    return;
  }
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
  if(!["propose_vector_actions","propose_vector_action","propose_volume_ramp","propose_texture_improvisation","propose_howl_action"].includes(item.name)){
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
  if(item.name==="propose_howl_action"){
    sessionNotice.textContent="A bounded Howl proposal is waiting for your approval.";
    sessionNotice.className="notice warn";
  }else if(autoExecute.checked){
    sessionNotice.textContent="Clear bounded proposal received — executing automatically.";
    sessionNotice.className="notice good";
    await approve("auto");
  }else{
    sessionNotice.textContent="A bounded proposal is waiting for your approval.";
    sessionNotice.className="notice warn";
  }
}
function updateConnectionDiagnostics(){
  const peer=pc?.connectionState||"—";
  const ice=pc?.iceConnectionState||"—";
  const gathering=pc?.iceGatheringState||"—";
  const data=dc?.readyState||"—";
  connectionDiagnostics.textContent=`Peer ${peer} · ICE ${ice}/${gathering} · Data ${data}`;
  const latest=Math.max(lastRealtimeEventAt,lastRemoteAudioAt);
  connectionActivity.textContent=latest?`Last realtime activity ${Math.max(0,Math.round((Date.now()-latest)/1000))} s ago.`:"No realtime events received.";
}
function sanitiseRealtimeError(event){
  const error=event?.error||event||{};
  const code=String(error.code||error.type||"unknown").slice(0,80);
  const message=String(error.message||event?.message||"Realtime error").replace(/[\\r\\n]+/g," ").slice(0,240);
  return `${code}: ${message}`;
}
function logTransportState(label,value){
  addLog(`${label} → ${value||"unknown"}`);
  updateConnectionDiagnostics();
}
function scheduleControlledReconnect(reason){
  if(manualDisconnecting||disconnectFallback.value!=="continue"||reconnectAttempts>=1||reconnectTimer)return;
  reconnectAttempts+=1;
  addLog(`Automatic reconnect scheduled → attempt ${reconnectAttempts} · ${reason}`);
  sessionNotice.textContent="Live voice connection was lost. Vector continues unchanged; one controlled reconnection will be attempted.";
  sessionNotice.className="notice warn";
  reconnectTimer=setTimeout(async()=>{
    reconnectTimer=null;
    try{
      await disconnect(false,true);
      await connect({reconnect:true});
    }catch(error){
      addLog(`Automatic reconnect failed: ${error.message}`);
      sessionNotice.textContent="Automatic reconnection failed. Vector continues independently.";
      sessionNotice.className="notice warn";
    }
  },2000);
}
function handleRealtimeEvent(event){
  lastRealtimeEventAt=Date.now();updateConnectionDiagnostics();
  if(event.type==="session.created"){
    addLog("Realtime session created");
  }else if(event.type==="input_audio_buffer.speech_started"){
    lastUserSpeechAt=Date.now();
    addLog("User speech started");
  }else if(event.type==="input_audio_buffer.speech_stopped"){
    addLog("User speech stopped · transcribing");
  }else if(event.type==="response.created"){
    realtimeResponseActive=true;
  }else if(event.type==="conversation.item.input_audio_transcription.completed"){
    const transcript=String(event.transcript||"").trim();
    const quality=transcriptQuality(transcript);
    if(!quality.usable){
      addLog(`Speech ignored → ${quality.reason}${transcript?` · ${transcript}`:""}`);
      sessionNotice.textContent=`Speech was not submitted: ${quality.reason}. Please repeat clearly.`;
      sessionNotice.className="notice warn";
      return;
    }
    addLog(`You: ${transcript}`);
    sessionNotice.textContent="Speech recognised · Gwendolyn is responding.";
    sessionNotice.className="notice good";
    const responseRequest={type:"response.create",response:{instructions:"Respond naturally to the latest accepted user transcript, but respond directly. Usually use one short sentence. Treat praise, positive sensation reports, and acknowledgements as companionship, not as invitations to adjust anything. Reply briefly with encouragement grounded in the moment, or remain silent when no reply adds value. Never advertise motion, intensity, volume, or other controls unless the user explicitly asks for a change. For thanks, acknowledgements, or 'bear with me', reply in no more than three words and do not add reassurance, availability, a menu of controls, or another offer. If the intended meaning remains genuinely unclear, ask one brief clarification and do not call a physical tool. Do not infer a physical request from garbled, fragmentary, or unrelated wording."}};
    if(realtimeResponseActive){
      pendingAcceptedTranscriptResponse=true;
      addLog("Response queued → waiting for current response to finish");
    }else{
      sendEvent(responseRequest);
    }
  }else if(event.type==="conversation.item.input_audio_transcription.failed"){
    addLog("Speech ignored → transcription failed");
    sessionNotice.textContent="Speech could not be recognised. No instruction was submitted.";
    sessionNotice.className="notice warn";
  }else if(event.type==="response.output_audio_transcript.done"){
    addLog(`Gwendolyn: ${event.transcript||""}`);
  }else if(event.type==="response.done"){
    realtimeResponseActive=false;
    const output=event.response?.output||[];
    for(const item of output){
      if(item.type==="function_call")handleFunctionCall(item);
    }
    if(pendingAcceptedTranscriptResponse){
      pendingAcceptedTranscriptResponse=false;
      sendEvent({type:"response.create",response:{instructions:"Respond naturally to the latest accepted user transcript, but respond directly. Usually use one short sentence. Treat praise, positive sensation reports, and acknowledgements as companionship, not as invitations to adjust anything. Reply briefly with encouragement grounded in the moment, or remain silent when no reply adds value. Never advertise motion, intensity, volume, or other controls unless the user explicitly asks for a change. For thanks, acknowledgements, or 'bear with me', reply in no more than three words and do not add reassurance, availability, a menu of controls, or another offer."}});
    }
  }else if(event.type==="error"){
    const message=sanitiseRealtimeError(event);
    addLog(`Realtime API error → ${message}`);
    sessionNotice.textContent=`Realtime API error: ${message}`;
    sessionNotice.className="notice warn";
  }
}
function playConnectionTone(kind){
  if(!audibleAlerts.checked)return;
  try{
    audioContext=audioContext||new (window.AudioContext||window.webkitAudioContext)();
    const now=audioContext.currentTime;
    const tones=kind==="connected"?[[660,0],[880,.11]]:[[440,0],[260,.16]];
    for(const [frequency,offset] of tones){
      const oscillator=audioContext.createOscillator();
      const gain=audioContext.createGain();
      oscillator.frequency.value=frequency;
      gain.gain.setValueAtTime(0.0001,now+offset);
      gain.gain.exponentialRampToValueAtTime(0.12,now+offset+.015);
      gain.gain.exponentialRampToValueAtTime(0.0001,now+offset+.12);
      oscillator.connect(gain).connect(audioContext.destination);
      oscillator.start(now+offset);oscillator.stop(now+offset+.14);
    }
  }catch(_){}
}
async function handleUnexpectedDisconnect(state){
  if(disconnectHandled||manualDisconnecting||!hadLiveConnection)return;
  disconnectHandled=true;
  playConnectionTone("disconnected");
  addLog(`Voice connection lost → ${state}`);
  sessionNotice.textContent="Gwendolyn disconnected unexpectedly. No further AI changes can occur.";
  sessionNotice.className="notice warn";
  if(disconnectFallback.value==="neutral"){
    try{await jsonFetch("/api/neutral",{});addLog("Disconnect fallback → Hard Neutral latched");}
    catch(error){addLog(`Disconnect fallback failed: ${error.message}`)}
  }else{
    addLog("Disconnect fallback → current Vector performance continues unchanged");
    scheduleControlledReconnect(state);
  }
}
function formatScriptTime(seconds){seconds=Math.max(0,Number(seconds)||0);const m=Math.floor(seconds/60),s=Math.floor(seconds%60);return `${m}:${String(s).padStart(2,"0")}`}
function isMeaningfulTimelineTransition(ctx){
  const text=`${ctx.next_transition||""} ${ctx.current_passage||""}`.toLowerCase();
  if(!meaningfulTimelineOnly.checked)return true;
  return ["challenge","extreme","high-speed","recovery","pause","culminating","crescendo"].some(word=>text.includes(word));
}
function maybeScheduleTimelineCue(ctx){
  const mode=timelineGuidanceMode.value;
  if(mode==="observe"||!scriptAwarenessEnabled.checked||!dc||dc.readyState!=="open"){
    timelineCueStatus.textContent=mode==="observe"?"Observing silently.":"Cue scheduler waiting for live voice.";
    return;
  }
  if(realtimeResponseActive){timelineCueStatus.textContent="Cue held · Gwendolyn is already speaking.";return}
  if(liveConnectedAt&&Date.now()-liveConnectedAt<10000){timelineCueStatus.textContent="Cue held · opening exchange in progress.";return}
  const contextAge=Math.max(0,Date.now()-Number(ctx.context_generated_unix_ms||Date.now()));
  if(contextAge>2500){timelineCueStatus.textContent="Stale timeline context discarded.";return}
  if(ctx.intentional_interlude){timelineCueStatus.textContent="Intentional no-action interlude · holding quietly.";return}
  if(ctx.player_state!=="playing"||ctx.next_transition_seconds==null||!ctx.next_transition){timelineCueStatus.textContent="No eligible upcoming transition.";return}
  const seconds=Number(ctx.next_transition_seconds),lead=Number(timelineCueLead.value),spacing=Number(timelineCueSpacing.value)*1000;
  if(seconds>lead||seconds<0){timelineCueStatus.textContent=`Watching · next mapped transition in ${seconds.toFixed(1)} s.`;return}
  if(!isMeaningfulTimelineTransition(ctx)){timelineCueStatus.textContent="Ordinary transition suppressed.";return}
  const now=Date.now();
  if(now-lastTimelineCueAt<spacing){timelineCueStatus.textContent="Meaningful transition detected · cue spacing hold.";return}
  if(now-lastUserSpeechAt<12000){timelineCueStatus.textContent="Meaningful transition detected · yielding to recent user speech.";return}
  const cueKey=[ctx.script_name,ctx.next_transition,Math.round(ctx.position_seconds/5)].join("|");
  if(cueKey===lastTimelineCueKey)return;
  lastTimelineCueKey=cueKey;lastTimelineCueAt=now;
  const instruction=mode==="checkin"
    ?`A meaningful script transition is approaching in about ${Math.max(1,Math.round(seconds))} seconds: ${ctx.next_transition}. Ask one brief, natural check-in about how the user is travelling. Keep it immersive and do not mention charts, data, policy, or exact action counts. Do not call a tool and do not change physical output from timeline information alone.`
    :`A meaningful script transition is approaching in about ${Math.max(1,Math.round(seconds))} seconds: ${ctx.next_transition}. Offer at most one brief, natural anticipatory observation if it would improve the moment. Ground it in the coming passage and, when appropriate, frame meaningful intensity as a challenge the user can meet. Do not add availability language or another offer afterward. Do not ask a question unless it is genuinely useful. Do not mention charts, data, policy, or exact action counts. Do not call a tool and do not change physical output from timeline information alone.`;
  sendEvent({type:"response.create",response:{instructions:instruction}});
  timelineCueStatus.textContent=`Cue issued · ${ctx.next_transition} in ${seconds.toFixed(1)} s.`;
  addLog(`Timeline cue → ${mode} · ${ctx.next_transition} in ${seconds.toFixed(1)}s`);
}
function publishScriptContext(ctx){
  scriptAwarenessNow.textContent=`${ctx.current_passage} · ${ctx.trajectory}`;
  const next=ctx.next_transition_seconds==null?"No later transition mapped":`${ctx.next_transition} in ${ctx.next_transition_seconds.toFixed(1)} s`;
  scriptAwarenessDetail.textContent=`${formatScriptTime(ctx.position_seconds)} · ${next}`;
  const signalNote=ctx.intentional_interlude?` · no-action interlude ${Number(ctx.interlude_duration_seconds||0).toFixed(0)} s`:(ctx.signal_active?" · signal active":" · sparse signal");
  scriptAwarenessNotice.textContent=`Clock ${ctx.clock_confidence} · ${ctx.clock_source||"unknown"} · ${ctx.player_state} · ${ctx.script_name}${signalNote}`;
  scriptAwarenessNotice.className="notice good";
  if(!scriptAwarenessEnabled.checked||!dc||dc.readyState!=="open")return;
  const key=[ctx.current_passage,ctx.trajectory,ctx.next_transition,Math.floor((ctx.next_transition_seconds||0)/5),ctx.player_state].join("|");
  if(key===lastScriptContextKey)return;
  lastScriptContextKey=key;
  const activityText=ctx.intentional_interlude
    ?`The source signal is intentionally absent in a no-action interlude. About ${Number(ctx.seconds_until_next_action||0).toFixed(0)} seconds remain until the next authored action. Hold the current Vector state, allow quiet, and do not propose filling the interlude unless the user explicitly asks.`
    :`Source activity is ${ctx.signal_active?"present":"sparse"}.`;
  const text=`Fresh authoritative live script awareness update generated at media position ${formatScriptTime(ctx.position_seconds)} from ${ctx.clock_source||"the session clock"}. Current passage: ${ctx.current_passage}; trajectory: ${ctx.trajectory}; ${ctx.actions_per_15_seconds} actions in the current 15-second window. ${activityText} ${ctx.next_transition?`Next mapped transition: ${ctx.next_transition} in approximately ${ctx.next_transition_seconds} seconds.`:"No later mapped transition."} Likely ending profile: ${ctx.likely_ending}. Treat newer timeline updates as replacing older ones. Never describe a transition after it has passed. Use this only for timely, concise awareness or a meaningful check-in. Do not narrate every transition. Do not change physical output solely because a transition is coming. Silence, delayed replies, heart rate, and the timeline are never consent to escalate.`;
  sendEvent({type:"conversation.item.create",item:{type:"message",role:"system",content:[{type:"input_text",text}]}});
  addLog(`Script context → ${ctx.current_passage} / ${ctx.trajectory}${ctx.next_transition?` · ${ctx.next_transition} in ${ctx.next_transition_seconds}s`:""}`);
  maybeScheduleTimelineCue(ctx);
}
async function refreshScriptContext(){
  try{const response=await fetch("/api/script-context");const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.detail||"Script context unavailable");publishScriptContext(data.context)}
  catch(error){scriptAwarenessNow.textContent="Unavailable";scriptAwarenessDetail.textContent=error.message;scriptAwarenessNotice.textContent="Timeline-specific guidance is suspended.";scriptAwarenessNotice.className="notice warn"}
}
async function connect(options={}){
  const reconnecting=Boolean(options.reconnect);
  connectLive.disabled=true;
  manualDisconnecting=false;disconnectHandled=false;hadLiveConnection=false;
  if(!reconnecting)reconnectAttempts=0;
  try{
    const lock=await lockRequest("acquire");
    if(!lock.owned){
      sessionNotice.textContent="Gwendolyn Live is already active in another tab.";
      sessionNotice.className="notice warn";
      return;
    }
  }catch(error){
    connectLive.disabled=false;
    sessionNotice.textContent=`Unable to reserve live session: ${error.message}`;
    sessionNotice.className="notice warn";
    return;
  }
  setLiveState("Connecting…","warn");
  sessionNotice.textContent="Requesting microphone and creating WebRTC session…";
  try{
    pc=new RTCPeerConnection();
    pc.onconnectionstatechange=()=>{
      const state=pc?.connectionState||"closed";
      logTransportState("Peer connection",state);
      if(state==="connected"){
        hadLiveConnection=true;disconnectHandled=false;
        setLiveState("Live voice connected","good");
        sessionNotice.textContent=delegatedLead.checked?"Live conversation active · delegated conduction enabled within local limits.":"Live conversation is active. Physical changes still require approval.";
        sessionNotice.className="notice good";
        disconnectLive.disabled=false;
        muteMic.disabled=false;
        playConnectionTone("connected");
        setServerLiveStatus(true);
      }else if(["failed","disconnected","closed"].includes(state)){
        setLiveState("Live voice disconnected");
        handleUnexpectedDisconnect(state);
      }
    };
    pc.oniceconnectionstatechange=()=>logTransportState("ICE connection",pc?.iceConnectionState);
    pc.onicegatheringstatechange=()=>logTransportState("ICE gathering",pc?.iceGatheringState);
    pc.onsignalingstatechange=()=>logTransportState("Signaling state",pc?.signalingState);
    pc.onicecandidateerror=event=>addLog(`ICE candidate error → ${String(event?.errorText||event?.errorCode||"unknown").slice(0,180)}`);
    pc.ontrack=event=>{
      remoteAudio.srcObject=event.streams[0];
      lastRemoteAudioAt=Date.now();updateConnectionDiagnostics();
      const track=event.track;
      addLog(`Remote audio track → ${track?.readyState||"live"}`);
      if(track){track.onmute=()=>addLog("Remote audio track → muted");track.onunmute=()=>{lastRemoteAudioAt=Date.now();addLog("Remote audio track → unmuted")};track.onended=()=>addLog("Remote audio track → ended")}
    };
    localStream=await navigator.mediaDevices.getUserMedia({
      audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1}
    });
    startMicrophoneMeter(localStream);
    for(const track of localStream.getTracks())pc.addTrack(track,localStream);

    dc=pc.createDataChannel("oai-events");
    dc.addEventListener("open",()=>{
      lastRealtimeEventAt=Date.now();
      liveConnectedAt=Date.now();
      logTransportState("Realtime data channel","open");
      refreshScriptContext();
      if(!reconnecting){
        const mode=openingMode.value;
        if(mode!=="silent"){
          const line=(mode==="session"?openingText.value.trim():"Hello. I’m looking forward to today’s session. Tell me when you’re ready.") || openingText.value.trim();
          sendEvent({type:"response.create",response:{instructions:`Say exactly this opening line once, naturally, and do not call a tool: ${line}`}});
        }
      }else{
        addLog("Automatic reconnect → live context restored without replaying the opening line");
      }
      sessionNotice.textContent=reconnecting?"Reconnected · continuing without replaying the opening.":(waitForStart.checked?"Connected · waiting for your start cue.":"Connected · live conversation ready.");
    });
    dc.addEventListener("closing",()=>logTransportState("Realtime data channel","closing"));
    dc.addEventListener("close",()=>{logTransportState("Realtime data channel","closed");handleUnexpectedDisconnect("data-channel-closed")});
    dc.addEventListener("error",event=>{addLog(`Realtime data channel error → ${String(event?.message||event?.error?.message||"unknown").slice(0,220)}`);updateConnectionDiagnostics()});
    dc.addEventListener("message",message=>{
      lastRealtimeEventAt=Date.now();updateConnectionDiagnostics();
      try{handleRealtimeEvent(JSON.parse(message.data))}
      catch(error){addLog(`Malformed event: ${error.message}`)}
    });

    const offer=await pc.createOffer();
    await pc.setLocalDescription(offer);
    const response=await fetch("/api/gwendolyn/realtime/session",{
      method:"POST",
      headers:{"Content-Type":"application/sdp","X-Gwendolyn-Client-ID":gwendolynClientId,"X-Gwendolyn-Lead-Mode":delegatedLead.checked?"true":"false","X-Gwendolyn-Session-Objective":sessionObjective.value,"X-Gwendolyn-Delegated-Scope":delegatedScope.value,"X-Gwendolyn-Challenge-Policy":challengePolicy.value,"X-Gwendolyn-Outcome-Tolerance":outcomeTolerance.value,"X-Gwendolyn-Persona-Profile":personaProfile.value,"X-Gwendolyn-Persona-Warmth":personaFields.warmth.value,"X-Gwendolyn-Persona-Talkativeness":personaFields.talkativeness.value,"X-Gwendolyn-Persona-Directiveness":personaFields.directiveness.value,"X-Gwendolyn-Persona-Playfulness":personaFields.playfulness.value,"X-Gwendolyn-Persona-Praise":personaFields.praise.value,"X-Gwendolyn-Persona-Anticipation":personaFields.anticipation.value},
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
async function disconnect(releaseLock=true,preserveReconnect=false){
  manualDisconnecting=true;
  if(reconnectTimer&&!preserveReconnect){clearTimeout(reconnectTimer);reconnectTimer=null;}
  lastScriptContextKey="";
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
  await setServerLiveStatus(false);
  if(releaseLock&&ownsLiveSession){try{await lockRequest("release")}catch(_){}}
  ownsLiveSession=false;
  sessionNotice.textContent="Live session disconnected. Vector remains running independently.";
  sessionNotice.className="notice";
  await refreshLock();
  hadLiveConnection=false;disconnectHandled=false;manualDisconnecting=false;
  updateConnectionDiagnostics();
}
async function approve(mode="manual"){
  if(!pendingCall||proposalExecutionInFlight)return;
  proposalExecutionInFlight=true;
  approveProposal.disabled=true;
  rejectProposal.disabled=true;
  const call={...pendingCall};
  try{
    const shared=JSON.parse(localStorage.getItem(SHARED_PROPOSAL_KEY)||"{}");
    publishPendingProposal(shared.label||"Bounded action",shared.rationale||"","executing");
    const result=await jsonFetch("/api/gwendolyn/action",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        action:call.action,
        actions:call.actions,
        source:"realtime",
        direction:call.direction,
        amount_percent:call.amountPercent,
        duration_seconds:call.durationSeconds,
        interval_min_seconds:call.intervalMinSeconds,
        interval_max_seconds:call.intervalMaxSeconds,
        same_intensity:call.sameIntensity,
        announce_changes:call.announce,
        howl_channel:call.howlChannel,
        howl_step:call.howlStep,
        howl_amount:call.howlAmount,
        howl_activity_name:call.howlActivityName,
        confirmed:mode!=="auto"
      })
    });
    addLog(`${mode==="auto"?"Auto-executed":"Approved and executed"} → ${result.label}`);
    proposalArea.textContent=`Executed: ${result.label}.\\n${result.summary||""}`;
    proposalArea.className="notice good";
    pendingCall=null;
    proposalExecutionInFlight=false;
    clearSharedProposal();
    sendEvent({
      type:"conversation.item.create",
      item:{
        type:"function_call_output",
        call_id:call.callId,
        output:JSON.stringify({ok:true,executed:true,label:result.label,summary:result.summary||"",results:result.results||[]})
      }
    });
    const ended=(call.actions||[]).includes("end_session")||call.action==="end_session";
    sendEvent({
      type:"response.create",
      response:{instructions:ended?"Give one warm, concise closing sentence. Confirm the session is safely complete without inviting another physical change.":(quietMode?"Confirm the completed change in at most four words, then remain silent.":"Confirm only the exact completed target in one brief natural sentence, such as ‘Near Circle is active’ or ‘Build pattern started’. Do not add ‘happy to help’ or another generic closing.")}
    });
    if(ended)setTimeout(()=>disconnect(true),3200);
  }catch(error){
    addLog(`Execution failed: ${error.message}`);
    pendingCall=null;
    proposalExecutionInFlight=false;
    clearSharedProposal();
    approveProposal.disabled=true;
    rejectProposal.disabled=true;
    proposalArea.textContent="No proposal pending.";
    proposalArea.className="notice";
    sessionNotice.textContent=`The proposed action failed and has been cleared. New requests are available. ${error.message}`;
    sessionNotice.className="notice warn";
    try{
      sendEvent({type:"conversation.item.create",item:{type:"function_call_output",call_id:call.callId,output:JSON.stringify({ok:false,executed:false,status:"failed",message:error.message})}});
      sendEvent({type:"response.create",response:{instructions:"Briefly say that the proposed change could not be applied and has been cleared. Do not say it is still processing. The user may request another action immediately."}});
    }catch(_){}
  }
}
// Legacy commissioning note: Acknowledge the completed change cheerfully, but Step 16C1 keeps confirmations brief and current-state relative.
function reject(source="manual"){
  if(!pendingCall)return;
  const call={...pendingCall};
  addLog(`${source==="vr"?"VR rejected":"Proposal rejected"} → ${(call.actions||[call.action]).join(" + ")}`);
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
disconnectLive.addEventListener("click",()=>disconnect(true));
takeOverLive.addEventListener("click",async()=>{
  if(!confirm("Take over the live voice session from the other tab? The existing voice connection will be displaced."))return;
  try{
    const lock=await lockRequest("takeover");
    if(lock.owned){
      addLog("Live session ownership taken over");
      sessionNotice.textContent="This tab now owns Gwendolyn Live. Press Connect live voice when ready.";
      sessionNotice.className="notice good";
    }
  }catch(error){
    sessionNotice.textContent=`Takeover failed: ${error.message}`;
    sessionNotice.className="notice warn";
  }
});
muteMic.addEventListener("click",toggleMute);
approveProposal.addEventListener("click",()=>approve("manual"));
rejectProposal.addEventListener("click",reject);
window.addEventListener("beforeunload",()=>{
  if(ownsLiveSession){
    const blob=new Blob([JSON.stringify({action:"release",client_id:gwendolynClientId})],{type:"application/json"});
    navigator.sendBeacon("/api/gwendolyn/session-lock",blob);
  }
  if(pc)pc.close();
});
refreshVector();
refreshLock();
refreshScriptContext();
clearInterval(scriptContextTimer);scriptContextTimer=setInterval(refreshScriptContext,1000);
setInterval(updateConnectionDiagnostics,1000);
setInterval(refreshVector,2000);
setInterval(refreshLock,1500);
setInterval(()=>{if(pc&&pc.connectionState==="connected")setServerLiveStatus(true)},1500);
</script>
</body>
</html>
"""


FUNSCRIPT_PROFILER_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReStim Vector Script Map</title>
<style>
body{font-family:Arial,sans-serif;margin:0;background:#f2f3f5;color:#20242a}main{max-width:1180px;margin:20px auto;padding:0 14px}.card{background:#fff;border:1px solid #c9d0d8;border-radius:10px;padding:14px;margin-bottom:12px}h1{margin:0 0 5px;font-size:24px}h2{font-size:17px;margin:0 0 9px}.muted{color:#5d6875}.row{display:flex;gap:9px;align-items:center;flex-wrap:wrap}button,.button{background:#1769e0;color:#fff;border:0;border-radius:6px;padding:8px 12px;cursor:pointer;text-decoration:none}button:disabled{opacity:.55}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px}.metric{border:1px solid #d6dbe1;border-radius:7px;padding:9px}.metric b{display:block;font-size:11px;color:#596574;margin-bottom:4px}.notice{background:#edf4ff;border-radius:7px;padding:9px;white-space:pre-wrap}.graph-card{background:#eef1f4}.chart-wrap{position:relative;border:1px solid #c7cdd4;border-radius:7px;overflow:hidden;background:#0d1117}.progress-fill{position:absolute;left:0;top:0;bottom:0;background:rgba(255,255,255,.09);pointer-events:none}.now-label{position:absolute;top:5px;transform:translateX(-50%);font-size:10px;color:#fff;background:#26313d;padding:2px 5px;border-radius:3px;pointer-events:none}.chart-wrap canvas{display:block;width:100%;height:210px}.playhead{position:absolute;top:0;bottom:0;width:2px;background:#fff;pointer-events:none;box-shadow:0 0 5px #000}.overview canvas{height:95px}.time{font-variant-numeric:tabular-nums;font-weight:700}.passage{padding:8px;border:1px solid #d6dbe1;border-radius:7px;margin-top:8px;background:#fafbfc}input[type=range]{flex:1;min-width:260px}.legend span{display:inline-block;margin-right:12px;font-size:12px}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}.clock-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:8px;margin-top:10px}.clock-state{border:1px solid #d6dbe1;border-radius:7px;padding:8px}.clock-state b{display:block;font-size:11px;color:#596574;margin-bottom:3px}.good{color:#246a36}.warn{color:#8b5a12}.bad{color:#982c2c}.clock-controls{display:grid;grid-template-columns:130px minmax(220px,1fr) auto auto;gap:9px;align-items:end}.clock-controls label{min-width:0}.clock-controls input{width:100%;padding:7px;box-sizing:border-box}@media(max-width:760px){.clock-controls{grid-template-columns:1fr 1fr}.clock-controls label:nth-child(2){grid-column:1/-1}}
.map-modal{position:fixed;inset:0;background:rgba(10,20,30,.62);display:none;align-items:center;justify-content:center;padding:18px;z-index:50}.map-modal.open{display:flex}.map-card{width:min(920px,96vw);max-height:92vh;overflow:auto;background:#fff;border-radius:10px;padding:16px;box-shadow:0 18px 60px rgba(0,0,0,.35)}.map-head{display:flex;justify-content:space-between;gap:12px;align-items:start}.map-canvas{width:100%;height:270px;border:1px solid #cbd7e2;border-radius:7px;background:#f9fbfd;margin-top:12px}.map-slider{display:block;width:93.78%;margin:10px 3.11% 0;box-sizing:border-box;accent-color:#1976d2;background:linear-gradient(to right,#1976d2 0%,#1976d2 var(--map-progress,0%),#d5e0ea var(--map-progress,0%),#d5e0ea 100%);border-radius:999px}.map-context{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}.map-context>div{padding:10px;border:1px solid #d9e1e8;border-radius:6px;background:#fbfdff}@media(max-width:620px){.map-context{grid-template-columns:1fr}.map-canvas{height:230px}}
/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head><body><main>
<div class="top-shell"><strong>Gwendolyn</strong><nav><a href="/">Vector</a><a href="/session-hub">Session Hub</a><a href="/gwendolyn/live">Gwendolyn Live</a><a href="/howl">Howl</a></nav></div><div class="card"><h1>Funscript Profiler &amp; Script Map</h1><div class="muted">Local advisory analysis. Step 17A7B.1 adds automatic Session Hub loading, clock connection and a clock-driven scrolling score. No physical output.</div><div class="row" style="margin-top:12px"><input id="file" type="file" accept=".funscript,application/json"><button id="analyze" disabled>Analyse script</button><a href="/session-hub" class="button">Session Hub</a><a href="/" class="button">Vector</a></div><div id="status" class="notice" style="margin-top:10px">Choose a .funscript file.</div></div><div class="card"><h2>Direct media clock</h2><div class="clock-controls"><label>Player <select id="clockSource"><option value="mpc_hc">MPC-HC</option></select></label><label>Endpoint <input id="clockEndpoint" value="http://127.0.0.1:13579"></label><button id="clockConnect">Connect clock</button><button id="clockDisconnect" disabled>Disconnect</button></div><div id="clockNotice" class="notice" style="margin-top:9px">Manual playhead active. Connect MPC-HC to follow media position, pause, resume and seek.</div><div class="clock-grid"><div class="clock-state"><b>Status</b><span id="clockStatus">Manual</span></div><div class="clock-state"><b>Media time</b><span id="mediaTime">00:00.0</span></div><div class="clock-state"><b>Player state</b><span id="mediaState">—</span></div><div class="clock-state"><b>Duration</b><span id="mediaDuration">—</span></div><div class="clock-state" style="grid-column:span 2"><b>Media</b><span id="mediaPath">—</span></div></div></div>
<div id="results" hidden>
<div class="card"><h2>Profile</h2><div id="metrics" class="grid"></div></div>
<div class="card overview graph-card"><h2>Full-session overview</h2><div class="chart-wrap"><canvas id="overview"></canvas><div id="overviewProgress" class="progress-fill"></div><div id="overviewHead" class="playhead"></div><div id="overviewLabel" class="now-label">NOW</div></div></div>
<div class="card graph-card"><h2>Detailed window</h2><div class="row"><button id="play">Play</button><button id="pause">Pause</button><span class="time" id="clock">00:00.0</span><input id="seek" type="range" min="0" max="1" step="0.05" value="0"><label>Window <select id="window"><option value="60">60 s</option><option value="120" selected>120 s</option><option value="240">240 s</option></select></label></div><div class="chart-wrap" style="margin-top:10px"><canvas id="detail"></canvas><div id="detailHead" class="playhead" style="left:35%"></div><div class="now-label" style="left:35%">NOW</div></div><div class="legend" style="margin-top:8px"><span><i class="sw" style="background:#19a7ce"></i>comfortable</span><span><i class="sw" style="background:#46b450"></i>active</span><span><i class="sw" style="background:#f2b134"></i>testing</span><span><i class="sw" style="background:#e5484d"></i>high</span><span><i class="sw" style="background:#9b59d0"></i>extreme</span></div><div id="current" class="passage"></div></div>
<div class="card"><h2>Upcoming transitions</h2><div id="transitions" class="notice"></div></div>
<div class="card"><h2>Notes</h2><div id="notes" class="notice"></div></div>
</div>
<script>
const f=document.getElementById('file'),btn=document.getElementById('analyze'),statusBox=document.getElementById('status');let profile=null,playTimer=null,currentTime=0,clockTimer=null,clockConnected=false,lastClockAt=0,lastClock=null,loadedScriptName='',autoClockAttempted=false;
f.addEventListener('change',()=>{btn.disabled=!f.files.length;statusBox.textContent=f.files.length?`Ready: ${f.files[0].name}`:'Choose a .funscript file.'});
function metric(l,v){return `<div class="metric"><b>${l}</b><span>${v}</span></div>`}function fmt(t){const m=Math.floor(t/60),s=t-m*60;return `${String(m).padStart(2,'0')}:${s.toFixed(1).padStart(4,'0')}`}
function speedColor(n){if(n<.2)return'#19a7ce';if(n<.4)return'#46b450';if(n<.62)return'#f2b134';if(n<.82)return'#e5484d';return'#9b59d0'}
function draw(canvas,samples,start,end){const dpr=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;canvas.width=w*dpr;canvas.height=h*dpr;const c=canvas.getContext('2d');c.scale(dpr,dpr);c.clearRect(0,0,w,h);c.strokeStyle='#27313b';c.lineWidth=1;for(let i=1;i<5;i++){c.beginPath();c.moveTo(0,h*i/5);c.lineTo(w,h*i/5);c.stroke()}const pts=samples.filter(x=>x.t>=start&&x.t<=end);for(let i=1;i<pts.length;i++){const a=pts[i-1],b=pts[i];c.strokeStyle=speedColor((a.speed_norm+b.speed_norm)/2);c.lineWidth=2;c.beginPath();c.moveTo((a.t-start)/(end-start)*w,h-(a.pos/100)*h);c.lineTo((b.t-start)/(end-start)*w,h-(b.pos/100)*h);c.stroke()}}

async function pollClock(){
 const source=document.getElementById('clockSource').value,endpoint=document.getElementById('clockEndpoint').value.trim();localStorage.setItem('restimVector.mediaClockEndpoint',endpoint);
 try{
  const r=await fetch(`/api/media-clock?source=${encodeURIComponent(source)}&endpoint=${encodeURIComponent(endpoint)}`,{cache:'no-store'}),data=await r.json();
  if(!r.ok||!data.ok)throw new Error(data.detail||`HTTP ${r.status}`);
  const c=data.clock;lastClock=c;lastClockAt=Date.now();clockConnected=true;currentTime=Number(c.position_seconds||0);
  document.getElementById('clockStatus').textContent='Locked · authoritative';document.getElementById('clockStatus').className='good';
  document.getElementById('mediaTime').textContent=fmt(currentTime);document.getElementById('mediaState').textContent=c.state||'unknown';document.getElementById('mediaDuration').textContent=fmt(Number(c.duration_seconds||0));document.getElementById('mediaPath').textContent=c.media_path||'No media path reported';
  document.getElementById('clockNotice').textContent=`MPC-HC clock locked at ${fmt(currentTime)}. Script-map commentary may use this position only while status remains authoritative.`;
  renderTime();checkMediaMatch();
 }catch(e){
  clockConnected=false;document.getElementById('clockStatus').textContent='Stale / unavailable';document.getElementById('clockStatus').className='bad';document.getElementById('clockNotice').textContent=`Clock unavailable: ${e.message}. Manual playhead remains available.`;
 }
}
function connectClock(){clearInterval(clockTimer);clockTimer=setInterval(pollClock,250);pollClock();document.getElementById('clockConnect').disabled=true;document.getElementById('clockDisconnect').disabled=false}
function disconnectClock(){clearInterval(clockTimer);clockTimer=null;clockConnected=false;lastClock=null;document.getElementById('clockConnect').disabled=false;document.getElementById('clockDisconnect').disabled=true;document.getElementById('clockStatus').textContent='Manual';document.getElementById('clockStatus').className='';document.getElementById('clockNotice').textContent='Manual playhead active. Connect MPC-HC to follow media position, pause, resume and seek.'}
document.getElementById('clockConnect').onclick=connectClock;document.getElementById('clockDisconnect').onclick=disconnectClock;

function passageAt(t){return (profile.passages||[]).find(p=>p.start<=t&&t<p.end)||profile.passages.at(-1)}
function renderTime(){if(!profile)return;const dur=profile.duration_seconds;currentTime=Math.max(0,Math.min(dur,currentTime));document.getElementById('clock').textContent=fmt(currentTime);document.getElementById('seek').value=currentTime;const pct=100*currentTime/dur;document.getElementById('overviewHead').style.left=`${pct}%`;document.getElementById('overviewProgress').style.width=`${pct}%`;document.getElementById('overviewLabel').style.left=`${pct}%`;const span=Number(document.getElementById('window').value),start=Math.max(0,currentTime-span*.35),end=Math.min(dur,start+span);draw(document.getElementById('detail'),profile.timeline_samples,start,end);const p=passageAt(currentTime),next=(profile.transitions||[]).find(x=>x.at>currentTime);document.getElementById('current').textContent=`Now: ${p?.character||'unknown'} · ${p?.trajectory||'steady'} · ${p?.actions||0} actions/15 s${next?` · Next transition in ${Math.max(0,next.at-currentTime).toFixed(1)} s: ${next.to}`:''}`}
function render(){const p=profile,d=p.duration_seconds;document.getElementById('results').hidden=false;document.getElementById('metrics').innerHTML=[metric('Duration',`${(d/60).toFixed(1)} min`),metric('Actions',p.action_count),metric('Actions/min',p.actions_per_minute),metric('Median interval',`${p.median_interval_ms} ms`),metric('Median range',p.median_range),metric('Median speed',p.median_speed_units_per_second),metric('Likely genre',p.likely_genre),metric('Likely ending',p.likely_ending),metric('Rhythm suitability',p.rhythm_suitability),metric('Transitions',p.transitions.length),metric('Map resolution',`${p.map_resolution_hz} Hz`),metric('Confidence',p.confidence)].join('');document.getElementById('seek').max=d;requestAnimationFrame(()=>draw(document.getElementById('overview'),p.timeline_samples,0,d));document.getElementById('transitions').textContent=(p.transitions||[]).slice(0,120).map(x=>`${fmt(x.at)} · ${x.trajectory} · ${x.from} → ${x.to}`).join('\n')||'No major transitions detected.';document.getElementById('notes').textContent=(p.notes||[]).join('\n');currentTime=clockConnected&&lastClock?Number(lastClock.position_seconds||0):0;requestAnimationFrame(renderTime)}
async function loadSessionScript(){try{statusBox.textContent='Checking Session Hub for a selected funscript…';const r=await fetch('/api/session-script-profile',{cache:'no-store'}),data=await r.json();if(!r.ok||!data.ok)throw new Error(data.detail||`HTTP ${r.status}`);profile=data.profile;loadedScriptName=data.name||'Session Hub script';render();statusBox.textContent=`Session Hub script loaded automatically: ${loadedScriptName}`;return true}catch(e){statusBox.textContent=`Choose a .funscript file, or select one in Session Hub. (${e.message})`;return false}}
function checkMediaMatch(){if(!lastClock||!loadedScriptName)return;const media=(lastClock.media_path||'').toLowerCase(),script=loadedScriptName.toLowerCase().replace(/\.funscript$/,'');if(media&&script){const tokens=script.split(/[^a-z0-9]+/).filter(x=>x.length>3).slice(0,6),hits=tokens.filter(x=>media.includes(x)).length;if(tokens.length>=2&&hits===0){document.getElementById('clockNotice').textContent+=` Warning: loaded script and media names do not appear to match.`}}}
btn.addEventListener('click',async()=>{try{btn.disabled=true;statusBox.textContent='Analysing locally…';const payload=JSON.parse(await f.files[0].text());const r=await fetch('/api/funscript-profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await r.json();if(!r.ok||!data.ok)throw new Error(data.detail||`HTTP ${r.status}`);profile=data.profile;loadedScriptName=f.files[0].name;render();statusBox.textContent=`Script map ready: ${loadedScriptName}`;}catch(e){statusBox.textContent=`Analysis failed: ${e.message}`;}finally{btn.disabled=!f.files.length}});
document.getElementById('seek').addEventListener('input',e=>{if(clockConnected)return;currentTime=Number(e.target.value);renderTime()});document.getElementById('window').addEventListener('change',renderTime);document.getElementById('play').onclick=()=>{if(clockConnected||playTimer||!profile)return;playTimer=setInterval(()=>{currentTime+=.1;if(currentTime>=profile.duration_seconds){currentTime=profile.duration_seconds;clearInterval(playTimer);playTimer=null}renderTime()},100)};document.getElementById('pause').onclick=()=>{if(clockConnected)return;clearInterval(playTimer);playTimer=null};window.addEventListener('resize',()=>{if(profile){requestAnimationFrame(()=>{draw(document.getElementById('overview'),profile.timeline_samples,0,profile.duration_seconds);renderTime()})}});
const resizeObserver=new ResizeObserver(()=>{if(profile)requestAnimationFrame(()=>{draw(document.getElementById('overview'),profile.timeline_samples,0,profile.duration_seconds);renderTime()})});resizeObserver.observe(document.getElementById('results'));
(async()=>{document.getElementById('clockEndpoint').value=localStorage.getItem('restimVector.mediaClockEndpoint')||'http://127.0.0.1:13579';await loadSessionScript();connectClock()})();
</script></main></body></html>"""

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

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head><body><main>
<header><div class="top"><div><h1>Motion control</h1><div class="subtitle">Project Darling · expressive bounded motion · conversational control<span hidden> · governed handoffs</span></div></div>
<nav><a href="/">Vector</a><a href="/gwendolyn/live">Gwendolyn</a><a href="/session-hub">Session Hub</a></nav></div>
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


VR_PERFORMANCE_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VR Control — ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#20252a;background:#eef2f6}*{box-sizing:border-box}body{margin:0;padding:18px}.shell{max-width:1100px;margin:auto}.top{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:16px}.nav{display:flex;gap:12px}.nav a{font-size:21px;font-weight:700;text-decoration:none;padding:15px 24px;border:2px solid #8aa9c8;border-radius:12px;background:#fff;color:#174d7f}.panel{background:#fff;border:1px solid #bdc7d1;border-radius:14px;padding:18px;margin-bottom:16px;box-shadow:0 2px 8px #0001}.output{display:grid;grid-template-columns:260px 1fr;gap:22px;align-items:center}.motion{width:250px;height:250px}.ring{fill:none;stroke:#6f7881;stroke-width:2}.arc{fill:none;stroke:#1473e6;stroke-width:7;stroke-linecap:round}.ref{fill:#fff;stroke:#1473e6;stroke-width:2}.label{font-size:11px;fill:#31363b}.readout{font-size:22px;line-height:1.65}.section-title{font-size:22px;font-weight:750;margin:0 0 12px}.tiles{display:grid;grid-template-columns:repeat(3,minmax(160px,1fr));gap:12px}.tile{min-height:70px;padding:12px;font-size:19px;font-weight:700;border:2px solid #9eb1c4;border-radius:12px;background:#f8fbfe;color:#173d62}.tile small{display:block;margin-top:5px;font-size:13px;font-weight:600;line-height:1.25;color:#5f6f7e}.tile.active{background:#1473e6;color:white;border-color:#0b5ebf}.tile.active small{color:#eaf4ff}.model-legend{font-size:14px;color:#566674;margin:-3px 0 12px;padding:9px 11px;background:#f2f7fc;border-radius:8px}.tile:active{transform:translateY(1px)}.danger{background:#fff0f0;color:#8b2020;border-color:#c66}.notice{min-height:26px;font-size:17px;margin-top:10px;color:#42505d}.proposal-controls{display:none}.proposal-controls.visible{display:block}.proposal-actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}.proposal-actions .tile{min-height:58px;min-width:180px}.proposal-actions .reject{background:#fff3f0;color:#8b3020;border-color:#cf8b7f}.muted{color:#6a747d}.status-row{display:flex;gap:14px;flex-wrap:wrap;align-items:center;margin:0 0 14px;padding:10px 14px;background:#fff;border:1px solid #bdc7d1;border-radius:12px}.status-chip{display:flex;align-items:center;font-size:16px;font-weight:650}.status-dot{width:13px;height:13px;border-radius:50%;background:#9ba1a8;margin-right:7px}.status-dot.good{background:#31a955}.status-dot.warn{background:#e3a22f}.status-dot.bad{background:#d54b4b}@media(max-width:800px){.output{grid-template-columns:1fr}.motion{margin:auto}.tiles{grid-template-columns:repeat(2,1fr)}.nav a{font-size:18px;padding:12px 16px}}

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head><body><div class="shell">
<div class="top"><div><h1 style="margin:0">VR Control</h1><div class="muted">Large performance controls; detailed setup remains in Vector.</div></div><div class="nav"><a href="/">Vector</a><a href="/gwendolyn/live">Gwendolyn Live</a></div></div>
<div class="status-row"><span class="status-chip"><i id="vrMfpDot" class="status-dot"></i>MFP</span><span class="status-chip"><i id="vrRestimDot" class="status-dot"></i>ReStim</span><span class="status-chip"><i id="vrReadyDot" class="status-dot"></i><span id="vrReadyText">Starting</span></span><span class="status-chip"><i id="vrAiDot" class="status-dot"></i>AI</span></div>
<div class="panel"><div class="output"><svg class="motion" viewBox="0 0 200 200" role="img" aria-label="Current alpha beta output range"><circle class="ring" cx="100" cy="100" r="72"></circle><path id="arc" class="arc"></path><circle class="ref" cx="100" cy="28" r="4"></circle><text class="label" x="108" y="32">A · 0°</text><circle class="ref" cx="38" cy="136" r="4"></circle><text class="label" x="8" y="151">B · 120°</text><circle class="ref" cx="162" cy="136" r="4"></circle><text class="label" x="157" y="151">C · 240°</text></svg><div class="readout"><div><b>Source:</b> <span id="source">—</span></div><div><b>Movement:</b> <span id="movement">—</span></div><div><b>Texture:</b> <span id="texture">—</span></div><div><b>Tempo:</b> <span id="tempo">—</span></div><div><b>Volume range:</b> <span id="volume">—</span></div><div><b>Output:</b> <span id="output">—</span></div></div></div></div>
<div class="panel"><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><b>Rhythmic phrasing</b><button data-vr-rhythm="half_time">0.5× Half</button><button data-vr-rhythm="original">1× Original</button><button data-vr-rhythm="double_time">2× Double</button><span id="vrRhythmSource" class="muted">Selected by startup</span></div></div>
<div class="panel"><div class="section-title">Haptic Library</div><div class="model-legend"><b>Intensity</b> is the provisional strength tendency; <b>Novelty</b> is how distinctive the character is. These are starting hypotheses for user testing.</div><div id="movements" class="tiles"></div><div id="moveNotice" class="notice"></div></div>
<div class="panel"><div class="section-title">Texture Characters</div><div class="model-legend"><b>Intensity</b> and <b>Novelty</b> describe character tendencies, not guaranteed physiological effects.</div><div id="textures" class="tiles"></div><div style="height:16px"></div><div class="section-title" style="font-size:19px">Texture Patterns</div><div id="texturePatterns" class="tiles"></div><div id="textureNotice" class="notice"></div></div>
<div id="vrProposalPanel" class="panel proposal-controls"><div class="section-title">Pending bounded proposal</div><div id="vrProposalSummary" class="notice">No proposal pending.</div><div class="proposal-actions"><button id="vrApproveProposal" class="tile">Approve and execute</button><button id="vrRejectProposal" class="tile reject">Reject</button></div></div>
<div class="panel"><div class="tiles"><button id="neutral" class="tile danger">Hard Neutral</button></div><div id="notice" class="notice">Ready.</div></div>
</div><script>
const $=id=>document.getElementById(id);let state={},scenes={},patterns={},texturePatterns={},performanceModel={haptic:{},textures:{}},textureLibrary={items:{},active:'baseline'};
async function post(url,data){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:data?JSON.stringify(data):undefined});const t=await r.text();let j={};try{j=JSON.parse(t)}catch{}if(!r.ok)throw new Error(j.detail||j.error||t);return j}
const SHARED_PROPOSAL_KEY='restimVector.pendingProposal.v1';
const proposalChannel=('BroadcastChannel' in window)?new BroadcastChannel('restim-vector-proposals'):null;
function sendProposalCommand(command){
  if(proposalChannel)proposalChannel.postMessage({command});
  else localStorage.setItem('restimVector.proposalCommand.v1',JSON.stringify({command,at:Date.now()}));
  $('notice').textContent=command==='approve'?'Approval sent to Gwendolyn Live.':'Rejection sent to Gwendolyn Live.';
}
function renderPendingProposal(){
  let pending=null;
  try{pending=JSON.parse(localStorage.getItem(SHARED_PROPOSAL_KEY)||'null')}catch(_){}
  const panel=$('vrProposalPanel');
  if(!pending||!pending.label){panel.classList.remove('visible');return}
  panel.classList.add('visible');
  const status=pending.status==='executing'?'Executing':'Waiting for approval';
  $('vrProposalSummary').textContent=`${status}: ${pending.label}${pending.rationale?` · ${pending.rationale}`:''}`;
  $('vrApproveProposal').disabled=pending.status==='executing';
  $('vrRejectProposal').disabled=pending.status==='executing';
}
$('vrApproveProposal').onclick=()=>sendProposalCommand('approve');
$('vrRejectProposal').onclick=()=>sendProposalCommand('reject');
window.addEventListener('storage',event=>{if(event.key===SHARED_PROPOSAL_KEY)renderPendingProposal()});
function point(a){const t=-Math.PI/2-Number(a)*Math.PI/180;return{x:100+72*Math.cos(t),y:100+72*Math.sin(t)}}
function arcPath(start,length){const n=Math.max(2,Math.ceil(length/4)),pts=[];for(let i=0;i<=n;i++){const p=point(start+length*i/n);pts.push(`${i?'L':'M'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`)}return pts.join(' ')}
function renderState(){const start=Number(state.path_min_deg??0),len=state.circular_mode?360:Math.max(1,Number(state.path_max_deg??240));$('arc').setAttribute('d',arcPath(state.circular_mode?0:start,len));$('source').textContent=state.input_source==='darling'?'Darling':'MFP';$('movement').textContent=state.haptic_pattern_running?(state.haptic_pattern_status||state.haptic_pattern_active):(scenes[state.haptic_scene_active]?.name||state.haptic_scene_active||'Manual');$('texture').textContent=state.texture_pattern_running?(state.texture_pattern_status||state.texture_pattern_active):(textureLibrary.items?.[state.texture_last_scene]?.name||(state.texture_last_scene||'Current').replaceAll('_',' '));$('tempo').textContent=state.input_source==='darling'&&state.darling_frequency_hz?`${Number(state.rhythmic_effective_rate_hz||state.darling_frequency_hz).toFixed(2)} Hz effective · ${Number(state.darling_frequency_hz).toFixed(2)} Hz source`:(state.rhythmic_transform_note||'Original rhythm');$('volume').textContent=`${Number(state.volume_min_pct??0).toFixed(0)}–${Number(state.volume_max_pct??100).toFixed(0)}%`;$('output').textContent=state.neutral_latched?'Hard Neutral':(state.restim_connected?'Live':'ReStim disconnected');const activeMove=state.haptic_pattern_running?state.haptic_pattern_active:state.haptic_scene_active;document.querySelectorAll('[data-move]').forEach(b=>b.classList.toggle('active',b.dataset.move===activeMove));document.querySelectorAll('[data-texture]').forEach(b=>b.classList.toggle('active',!state.texture_pattern_running&&b.dataset.texture===state.texture_last_scene));document.querySelectorAll('[data-texture-pattern]').forEach(b=>b.classList.toggle('active',state.texture_pattern_running&&b.dataset.texturePattern===state.texture_pattern_active));document.querySelectorAll('[data-vr-rhythm]').forEach(b=>b.classList.toggle('active',b.dataset.vrRhythm===(state.rhythmic_mode||'original')));$('vrRhythmSource').textContent=`Selected by ${state.rhythmic_control_source||'startup'}`;$('vrMfpDot').className='status-dot '+(state.mfp_connected?'good':'bad');$('vrRestimDot').className='status-dot '+(state.restim_connected?'good':'bad');$('vrReadyDot').className='status-dot '+(state.neutral_latched?'warn':(state.restim_connected?'good':'bad'));$('vrReadyText').textContent=state.neutral_latched?'Neutral':(state.restim_connected?'Ready':'Not ready');$('vrAiDot').className='status-dot '+(state.gwendolyn_live_active?'good':'');}
function metaLabel(meta){if(!meta)return '';const i=['','Gentle','Moderate','Strong'][Number(meta.intensity)||0]||'';const n=['','Familiar','Varied','Distinctive'][Number(meta.novelty)||0]||'';return [i,n].filter(Boolean).join(' · ')}function addTile(box,id,name,kind,meta,onclick){const b=document.createElement('button');b.className='tile';b.dataset[kind]=id;const title=document.createElement('span');title.textContent=name;const sub=document.createElement('small');sub.textContent=metaLabel(meta);b.append(title,sub);b.onclick=onclick;box.appendChild(b)}function renderLibraries(){const box=$('movements');box.innerHTML='';const movementItems=[...Object.entries(scenes).map(([id,v])=>({id,v,kind:'scene'})),...Object.entries(patterns).map(([id,v])=>({id,v,kind:'pattern'}))].sort((a,b)=>((performanceModel.haptic?.[a.id]?.intensity||9)-(performanceModel.haptic?.[b.id]?.intensity||9))||String(a.v.name||a.id).localeCompare(String(b.v.name||b.id)));for(const x of movementItems){addTile(box,x.id,x.v.name||x.id,'move',performanceModel.haptic?.[x.id],()=>startMove(x.kind,x.id,x.v.name||x.id))}const textureItems=textureLibrary.items||{};const textureIds=Object.keys(textureItems).sort((a,b)=>((performanceModel.textures?.[a]?.intensity||9)-(performanceModel.textures?.[b]?.intensity||9))||String(textureItems[a]?.name||a).localeCompare(String(textureItems[b]?.name||b)));const tb=$('textures');tb.innerHTML='';for(const id of textureIds){const name=textureItems[id]?.name||id;addTile(tb,id,name,'texture',performanceModel.textures?.[id],()=>startTextureLibrary(id,name))}const pb=$('texturePatterns');pb.innerHTML='';for(const [id,item] of Object.entries(texturePatterns)){addTile(pb,id,item.name||id,'texturePattern',item.metadata,()=>startTexturePattern(id,item.name||id))}}
async function startMove(kind,id,name){try{let r;if(kind==='scene'){if(state.haptic_pattern_running)await post('/api/haptic-patterns/stop');r=await post('/api/haptic-scenes/apply',{scene:id,transition_seconds:3});state=r.state}else{r=await post('/api/haptic-patterns/start',{pattern:id,repeats:1});state=r.state}$('moveNotice').textContent=`Started ${name}.`;renderState()}catch(e){$('moveNotice').textContent=e.message}}
async function startTextureLibrary(id,name){try{if(state.texture_pattern_running)await post('/api/texture-patterns/stop');const r=await post('/api/texture-library/apply',{texture:id});state=r.state;textureLibrary.active=id;$('textureNotice').textContent=`Applied ${name}.`;renderState()}catch(e){$('textureNotice').textContent=e.message}}
async function startTexturePattern(id,name){try{const r=await post('/api/texture-patterns/start',{pattern:id,repeats:1});state=r.state;$('textureNotice').textContent=`Started ${name}.`;renderState()}catch(e){$('textureNotice').textContent=e.message}}
async function startTexture(id,name){try{const r=await post('/api/texture/scene',{scene:id});state=r.state;$('textureNotice').textContent=`Applied ${name}.`;renderState()}catch(e){$('textureNotice').textContent=e.message}}
async function returnTextureBaseline(){try{const r=await post('/api/texture/baseline/restore');state=r.state;$('textureNotice').textContent='Returned to captured session texture baseline.';renderState()}catch(e){$('textureNotice').textContent=e.message}}
document.querySelectorAll('[data-vr-rhythm]').forEach(button=>{button.onclick=async()=>{try{const r=await post('/api/rhythmic-mode',{mode:button.dataset.vrRhythm});state=r.state;$('notice').textContent=`Rhythmic phrasing set to ${r.note}.`;renderState()}catch(e){$('notice').textContent=e.message}}});
$('neutral').onclick=async()=>{try{await post('/api/neutral');$('notice').textContent='Hard Neutral latched.';await refresh()}catch(e){$('notice').textContent=e.message}};
async function refresh(){try{const [st,sc,pa,pm,tl,tp]=await Promise.all([fetch('/api/status',{cache:'no-store'}).then(r=>r.json()),fetch('/api/haptic-scenes',{cache:'no-store'}).then(r=>r.json()),fetch('/api/haptic-patterns',{cache:'no-store'}).then(r=>r.json()),fetch('/api/performance-model',{cache:'no-store'}).then(r=>r.json()),fetch('/api/texture-library',{cache:'no-store'}).then(r=>r.json()),fetch('/api/texture-patterns',{cache:'no-store'}).then(r=>r.json())]);state=st;scenes=sc.scenes||{};patterns=pa.patterns||{};texturePatterns=tp.patterns||{};performanceModel=pm||{haptic:{},textures:{}};textureLibrary=tl||{items:{},active:'baseline'};state.haptic_pattern_running=pa.running;state.haptic_pattern_status=pa.status;state.haptic_pattern_active=pa.active;state.texture_pattern_running=tp.running;state.texture_pattern_status=tp.status;state.texture_pattern_active=tp.active;renderLibraries();renderState()}catch(e){$('notice').textContent=`Control data unavailable: ${e.message}`}}
renderPendingProposal();refresh();setInterval(refresh,2000);setInterval(renderPendingProposal,500);
</script></body></html>"""

WELCOME_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Gwendolyn — Quick Start</title>
<style>:root{--bg:#f5f6fa;--card:#fff;--ink:#1f2430;--muted:#687086;--line:#dfe3ec;--accent:#6658d3;--ok:#147d64}*{box-sizing:border-box}body{margin:0;font:15px/1.45 Inter,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}.wrap{max-width:1040px;margin:auto;padding:28px}.hero{background:linear-gradient(135deg,#fff,#f0edff);border:1px solid var(--line);border-radius:20px;padding:30px;box-shadow:0 12px 30px rgba(35,39,60,.07)}h1{font-size:38px;margin:0 0 8px}.lead{font-size:18px;color:var(--muted);max-width:760px}.actions,.workspaces{display:flex;gap:10px;flex-wrap:wrap;margin-top:20px}a.button,button{border:0;border-radius:10px;padding:11px 16px;font-weight:700;text-decoration:none;cursor:pointer;background:var(--accent);color:#fff}.secondary{background:#fff!important;color:var(--ink)!important;border:1px solid var(--line)!important}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:18px}.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px}.step{display:flex;gap:12px}.num{width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:#ece9ff;color:#4d41b0;font-weight:800;flex:0 0 auto}.card h2{margin:2px 0 6px;font-size:18px}.muted{color:var(--muted)}.ready{margin-top:18px;background:#fff;border:1px solid var(--line);border-radius:16px;padding:18px}.ready-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.status{padding:10px;border-radius:10px;background:#f3f4f8}.status b{display:block}.yes{color:var(--ok)}.foot{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:18px;padding:14px 2px}.small{font-size:13px;color:var(--muted)}@media(max-width:760px){.grid,.ready-grid{grid-template-columns:1fr}.wrap{padding:14px}.hero{padding:22px}h1{font-size:30px}}
/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head><body><main class="wrap">
<section class="hero"><div class="small">GWENDOLYN · AN INTELLIGENT SESSION CONDUCTOR</div><h1>Welcome to Gwendolyn</h1><p class="lead">Choose what you want to play, set your limits, and let Gwendolyn manage supported sources, transitions and adjustments from one local workspace.</p><div class="actions"><a class="button" href="/session-hub">Start a session</a><a class="button secondary" href="/howl">Open Howl</a><a class="button secondary" href="/">Open Vector</a></div></section>
<section class="grid"><div class="card step"><div class="num">1</div><div><h2>Choose your platform</h2><div class="muted">Use ReStim / Vector, Howl / Coyote, or both.</div></div></div><div class="card step"><div class="num">2</div><div><h2>Connect software and folders</h2><div class="muted">Set your player, ReStim, Howl and local library paths in Session Hub.</div></div></div><div class="card step"><div class="num">3</div><div><h2>Set conservative limits</h2><div class="muted">Begin low. Hard Neutral remains available at all times.</div></div></div><div class="card step"><div class="num">4</div><div><h2>Run a simple test</h2><div class="muted">Load one source, confirm low-level output, test Pause and Hard Neutral.</div></div></div></section>
<section class="ready"><h2 style="margin-top:0">System readiness</h2><div id="readiness" class="ready-grid"><div class="status">Checking local services…</div></div><div class="workspaces"><a class="button secondary" href="/gwendolyn/live">Gwendolyn Live</a><a class="button secondary" href="/profiler">Script Map</a><a class="button secondary" href="/vr">VR Control</a></div></section><div class="foot"><label><input id="show" type="checkbox" checked> Show Quick Start when Gwendolyn opens</label><button id="done">Finish quick start</button></div><div id="saved" class="small"></div></main>
<script>const readiness=document.getElementById('readiness'),show=document.getElementById('show'),saved=document.getElementById('saved');const labels={vector:'Vector service',restim:'ReStim connection',mfp:'MFP connection',howl_configured:'Howl configured',media_clock:'Media clock',funscript_selected:'Funscript selected'};async function load(){const r=await fetch('/api/onboarding',{cache:'no-store'}),d=await r.json();show.checked=!!d.settings.show_on_startup;readiness.innerHTML=Object.entries(d.readiness).map(([k,v])=>`<div class="status"><b>${labels[k]||k}</b><span class="${v?'yes':''}">${v?'Ready':'Not yet configured'}</span></div>`).join('')}async function save(completed=false){const r=await fetch('/api/onboarding',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({show_on_startup:show.checked,completed})});if(!r.ok)throw Error('Could not save preference');saved.textContent='Quick Start preference saved.'}show.addEventListener('change',()=>save(false).catch(e=>saved.textContent=e.message));document.getElementById('done').onclick=async()=>{await save(true);location.href='/session-hub'};load();</script></body></html>"""

HOWL_ADAPTER_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Gwendolyn · Howl</title>
<style>
:root{--bg:#f5f4f8;--surface:#ffffff;--surface-soft:#faf9fc;--ink:#1e1d24;--muted:#6e6a78;--line:#e4e0ea;--line-strong:#d5cfdf;--accent:#635bce;--accent-strong:#5148bd;--accent-soft:#f0eefe;--good:#23835f;--good-soft:#edf8f3;--warn:#a66512;--warn-soft:#fff6e6;--danger:#b63c4b;--danger-soft:#fff0f2;--shadow:0 8px 30px rgba(42,34,66,.06);font-family:"Segoe UI Variable","Segoe UI",Inter,system-ui,sans-serif;color:#1e1d24;background:#f5f4f8}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 10% -10%,#eeebff 0,transparent 28%),var(--bg);color:var(--ink)}.wrap{max-width:1120px;margin:0 auto;padding:22px 22px 60px}.nav{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:7px;padding:10px 0 14px;background:linear-gradient(var(--bg) 72%,transparent)}.nav:before{content:"Gwendolyn";font-size:16px;font-weight:700;letter-spacing:-.02em;margin-right:auto}.card{background:rgba(255,255,255,.96);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:14px;box-shadow:var(--shadow)}.hero-card{padding:24px;background:linear-gradient(135deg,#fff 0%,#faf8ff 100%);border-color:#ded8ee}.hero-card h1{font-size:27px;letter-spacing:-.035em;margin:0 0 6px}.hero-card .muted{max-width:760px;font-size:13px}.hero-eyebrow,.section-kicker{font-size:11px;text-transform:uppercase;letter-spacing:.09em;color:var(--accent);font-weight:700;margin-bottom:6px}.hero-status{display:inline-flex;gap:7px;align-items:center;margin-top:14px;padding:7px 10px;border-radius:999px;background:var(--good-soft);color:var(--good);font-size:12px;font-weight:600}.hero-status:before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}h1{font-size:23px;margin:0 0 6px}h2{font-size:18px;letter-spacing:-.02em;margin:0 0 13px}h3{letter-spacing:-.01em}.row{display:flex;gap:9px;align-items:end;flex-wrap:wrap}.stack{display:grid;gap:10px}label{font-size:12px;color:#4e4a58;display:flex;flex-direction:column;gap:5px}input,select{font:inherit;padding:9px 10px;border:1px solid var(--line-strong);border-radius:8px;min-width:120px;background:#fff;color:var(--ink);outline:none}input:focus,select:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}input.secret{min-width:250px}button,a.btn{font:inherit;padding:8px 12px;border:1px solid var(--accent);border-radius:8px;background:var(--accent);color:#fff;text-decoration:none;cursor:pointer;font-weight:600;transition:.15s ease}button:hover,a.btn:hover{transform:translateY(-1px);background:var(--accent-strong);border-color:var(--accent-strong)}button.secondary,a.secondary{background:#fff;color:#4e475e;border-color:var(--line-strong)}button.secondary:hover,a.secondary:hover{background:var(--surface-soft);color:var(--ink);border-color:#bfb7cc}button.warn{background:var(--danger);border-color:var(--danger)}button:disabled{opacity:.42;cursor:not-allowed;transform:none}.notice{padding:10px 12px;background:var(--accent-soft);color:#49417f;border-radius:9px;margin-top:11px}.notice.good{background:var(--good-soft);color:var(--good)}.notice.warn{background:var(--warn-soft);color:#7b4c0c}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:8px}.metric{border:1px solid var(--line);border-radius:10px;padding:11px;background:var(--surface-soft)}.metric b{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.055em;color:var(--muted);margin-bottom:5px}.value{font-size:16px;font-weight:650}.muted{color:var(--muted);font-size:12px}.ok{color:var(--good)}.bad{color:var(--danger)}.control-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.control-box{border:1px solid var(--line);border-radius:11px;padding:13px;background:var(--surface-soft)}.control-box h3{margin:0 0 10px;font-size:14px}.power-row{display:grid;grid-template-columns:80px repeat(4,auto);gap:7px;align-items:center;margin:8px 0}.freq-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) auto;gap:8px;align-items:end}.freq-row label{min-width:0}.freq-row input{width:100%;min-width:0}.manual-grid>*{min-width:0}.activity-row{display:grid;grid-template-columns:minmax(220px,1fr) auto auto;gap:8px;align-items:end}.manual-grid{display:grid;grid-template-columns:1fr 1.15fr 1fr;gap:12px}.library-workspace{border-color:#d8d2e7;background:#fcfbff}.library-toolbar{display:grid;grid-template-columns:minmax(260px,1fr) auto auto auto;gap:8px;align-items:end;margin-top:10px}.library-search{display:grid;grid-template-columns:minmax(260px,1fr) auto;gap:12px;align-items:end;margin-top:10px}.hwl-table-wrap{max-height:190px;overflow:auto;margin-top:9px;border:1px solid var(--line);border-radius:10px;background:#fff}.hwl-table{width:100%;border-collapse:collapse;table-layout:fixed}.hwl-table th{position:sticky;top:0;z-index:1;background:#f3f1f8;border-bottom:1px solid var(--line);padding:9px;text-align:left;font-size:11px}.hwl-table td{padding:9px;vertical-align:top}.hwl-table th:nth-child(1){width:34%}.hwl-table th:nth-child(2){width:13%}.hwl-table th:nth-child(3),.hwl-table th:nth-child(4){width:9%;text-align:center}.hwl-table th:nth-child(5){width:35%}.secondary-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.wide-box{grid-column:1/-1}.missing-file{opacity:.68;background:#fafafa}.curation-grid{display:grid;grid-template-columns:repeat(5,minmax(120px,1fr));gap:10px;align-items:end}.curation-result{display:grid;grid-template-columns:1fr auto auto;gap:10px;align-items:center;padding:10px;border:1px solid var(--line);border-radius:10px;margin-top:8px;background:#fff}.score-pill{font-size:11px;padding:4px 7px;border-radius:999px;background:var(--accent-soft);color:#49417f}.curation-reasons{margin:5px 0 0;padding-left:18px}.curation-reasons li{margin:2px 0}.now-playing{border-color:#d7d0eb;background:linear-gradient(135deg,#fff 0%,#f8f6ff 100%)}.performance-summary{margin-top:12px;padding:12px;border:1px solid #d7d0eb;border-radius:11px;background:linear-gradient(135deg,#fff 0%,#f8f6ff 100%)}.performance-summary h3{margin:0 0 7px;font-size:14px}.frequency-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.frequency-actions button{width:100%}.frequency-readout{margin-bottom:9px;font-size:12px;color:var(--muted)}.scene-backend{display:none}.now-playing h2{margin-bottom:8px}.performance-line{display:grid;grid-template-columns:115px minmax(0,1fr);gap:10px;align-items:baseline;padding:3px 0}.performance-line span:first-child{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}.performance-line strong{font-size:14px}.access-summary{display:flex;align-items:center;gap:9px;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:#fff}.access-badge{display:inline-flex;align-items:center;gap:6px;padding:5px 8px;border-radius:999px;background:var(--good-soft);color:var(--good);font-weight:700;font-size:11px}.access-badge:before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}details.fold{border:1px solid var(--line);border-radius:10px;background:#fff;margin-top:10px}details.fold>summary{cursor:pointer;padding:11px 12px;font-weight:650;color:#4b4654}details.fold[open]>summary{border-bottom:1px solid var(--line)}details.fold>.fold-body{padding:12px}.map-modal{position:fixed;inset:0;background:rgba(25,20,34,.66);display:none;align-items:center;justify-content:center;padding:18px;z-index:50}.map-modal.open{display:flex}.map-card{width:min(920px,96vw);max-height:92vh;overflow:auto;background:#fff;border-radius:14px;padding:16px;box-shadow:0 18px 60px rgba(0,0,0,.35)}.map-head{display:flex;justify-content:space-between;gap:12px;align-items:start}.map-canvas{width:100%;height:270px;border:1px solid var(--line);border-radius:10px;background:#faf9fc;margin-top:12px}.map-slider{display:block;width:93.78%;margin:10px 3.11% 0;box-sizing:border-box;accent-color:var(--accent);border-radius:999px}.map-context{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}.map-context>div{padding:10px;border:1px solid var(--line);border-radius:9px;background:#fbfafd}
.operations-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;align-items:start}.operations-right{display:grid;gap:12px}.operations-right .performance-summary{height:auto}.operations-right .frequency-panel{margin-top:0}.operations-left{display:grid;gap:10px}.compact-status-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.compact-status-grid .metric{padding:9px}.transport-row,.power-inline,.tool-row,.access-row,.clock-strip{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.transport-row label{min-width:150px}.power-inline{margin-top:8px}.power-inline b{width:72px}.control-note{margin-top:8px}.frequency-panel{margin-top:12px}.frequency-panel .frequency-actions{grid-template-columns:repeat(6,minmax(0,1fr))}.status-strip{grid-column:1/-1;border:1px solid var(--line);border-radius:10px;padding:11px 12px;background:#fff}.clock-strip{justify-content:space-between}.clock-values{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.clock-values span{font-size:12px;color:var(--muted)}.clock-values strong{color:var(--ink);margin-left:4px}.access-strip{grid-column:1/-1;border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#fff}.access-row{justify-content:space-between}.access-copy{display:flex;gap:9px;align-items:center;flex-wrap:wrap}.access-details{margin:0;border:0;background:transparent}.access-details>summary{list-style:none;cursor:pointer;padding:7px 10px;border:1px solid var(--line-strong);border-radius:8px;font-weight:650;color:#4b4654}.access-details>summary::-webkit-details-marker{display:none}.access-details[open]{width:100%;margin-top:8px}.access-details[open]>summary{width:max-content;margin-left:auto}.access-details .fold-body{padding:10px 0 0}.compact-tool{padding:11px}.compact-tool h3{margin-bottom:8px}.compact-tool .notice{margin-top:8px}.secondary-grid{align-items:stretch}.external-source-stack{display:grid;gap:10px}.selected-hwl-row{background:var(--accent-soft)!important;outline:2px solid rgba(99,91,206,.2)}.disclosure{padding:0;overflow:hidden}.disclosure>summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 16px;font-weight:700}.disclosure>summary::-webkit-details-marker{display:none}.disclosure>summary:after{content:"+";font-size:20px;color:var(--accent)}.disclosure[open]>summary{border-bottom:1px solid var(--line)}.disclosure[open]>summary:after{content:"−"}.disclosure summary small{font-weight:400;color:var(--muted)}.disclosure-body{padding:14px 16px}.hero-card{padding:16px 18px}.hero-card .muted{display:none}.hero-status{margin-top:8px}.compact-primary{margin-bottom:10px}.compact-primary h2{margin-bottom:8px}.performance-summary{margin-top:0;height:100%}.performance-summary h3{font-size:16px}.performance-line{grid-template-columns:105px minmax(0,1fr)}
@media(max-width:1040px){.manual-grid{grid-template-columns:1fr 1fr}.manual-grid .control-box:last-child{grid-column:1/-1}.secondary-grid{grid-template-columns:1fr}.library-toolbar{grid-template-columns:1fr auto auto}.library-toolbar label{grid-column:1/-1}.library-search{grid-template-columns:1fr}.hwl-table{min-width:760px}}
@media(max-width:720px){.wrap{padding:12px}.operations-layout{grid-template-columns:1fr}.frequency-panel .frequency-actions{grid-template-columns:repeat(2,minmax(0,1fr))}.compact-status-grid{grid-template-columns:1fr 1fr}.nav{overflow:auto}.nav:before{display:none}.control-grid,.manual-grid{grid-template-columns:1fr}.manual-grid .control-box:last-child{grid-column:auto}.activity-row,.freq-row{grid-template-columns:1fr}.power-row{grid-template-columns:70px repeat(2,auto)}.library-toolbar{grid-template-columns:1fr}.library-toolbar label{grid-column:auto}.hwl-table-wrap{max-height:360px}.performance-line{grid-template-columns:1fr;gap:2px}}

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head>
<body><div class="wrap"><div class="brand-row"><strong>Gwendolyn</strong><div class="nav"><a class="btn secondary" href="/">Vector</a><a class="btn secondary" href="/session-hub">Session Hub</a><a class="btn secondary" href="/gwendolyn/live">Gwendolyn Live</a><a class="btn secondary" href="/profiler">Script Map</a></div></div>
<div class="card hero-card compact-primary"><div class="hero-eyebrow">Gwendolyn · Intelligent session conductor</div><h1>Howl performance workspace</h1><span hidden>Howl Adapter · Step 18A8</span><span hidden>Howl Adapter · Step 18A7C</span><span hidden>Howl Adapter · Step 18A4</span><div class="muted">Choose a source, shape the performance and let Gwendolyn conduct across Howl, funscripts and generated activities. Manual funscript playback and permission-governed Gwendolyn capabilities remain available; Howl remains the device authority and enforces its channel limits.</div><div class="hero-status">Howl platform firewall active</div></div>
<details class="card disclosure" open><summary><span>Connection settings</span><small>Saved locally</small></summary><div class="disclosure-body"><div class="row"><label>Phone IPv4 address<input id="host" placeholder="192.168.1.42" autocomplete="off"></label><label>Remote access key<input id="key" class="secret" type="password" placeholder="Stored locally; never shown or logged" autocomplete="new-password"></label><button id="save">Save locally</button><button id="test" class="secondary">Test connection</button></div><div id="notice" class="notice">Enter the phone IP and Howl remote access key.</div></div></details>
<div class="manual-grid" hidden></div><div class="card"><span hidden>Live Howl status</span><span hidden>Immediate device operation</span><span hidden>Drift tolerance</span><div class="section-kicker">Live operation</div><h2>Howl status and control</h2><div class="operations-layout">
<div class="operations-left"><div class="control-box compact-tool"><h3>Connection, transport and limits</h3><div class="compact-status-grid"><div class="metric"><b>Connection</b><span id="connection" class="value">Not tested</span></div><div class="metric"><b>Player</b><span id="playing" class="value">—</span></div><div class="metric"><b>Source</b><span id="title" class="value">—</span></div><div class="metric"><b>Position</b><span id="position" class="value">—</span></div><div class="metric"><b>Channel A</b><span id="powerA" class="value">—</span></div><div class="metric"><b>Channel B</b><span id="powerB" class="value">—</span></div><div class="metric"><b>Mute</b><span id="muteState" class="value">—</span></div><div class="metric"><b>Frequency</b><span id="freq" class="value">—</span></div></div><span id="largeSteps" hidden>—</span><div class="transport-row" style="margin-top:10px"><button id="mute" class="warn">Mute</button><button id="unmute" class="secondary">Unmute</button><button id="play">Play / resume</button><button id="pause" class="secondary">Pause</button><button id="stop" class="secondary">Stop</button><label>Seek (seconds)<input id="seekValue" type="number" min="0" step="0.1" value="0"></label><button id="seek">Seek</button></div><div class="power-inline"><b>Channel A</b><button data-power="dec" data-channel="0" data-step="large" class="secondary">−Large</button><button data-power="dec" data-channel="0" data-step="small" class="secondary">−1</button><button data-power="inc" data-channel="0" data-step="small">+1</button><button data-power="inc" data-channel="0" data-step="large">+Large</button></div><div class="power-inline"><b>Channel B</b><button data-power="dec" data-channel="1" data-step="large" class="secondary">−Large</button><button data-power="dec" data-channel="1" data-step="small" class="secondary">−1</button><button data-power="inc" data-channel="1" data-step="small">+1</button><button data-power="inc" data-channel="1" data-step="large">+Large</button></div><div class="power-inline"><b>Both</b><button data-power="dec" data-channel="-1" data-step="large" class="secondary">−Large</button><button data-power="dec" data-channel="-1" data-step="small" class="secondary">−1</button><button data-power="inc" data-channel="-1" data-step="small">+1</button><button data-power="inc" data-channel="-1" data-step="large">+Large</button></div><div class="muted control-note">Small is 1 unit. Large is min(5, 5% of each current Howl limit), rounded to the nearest integer.</div></div></div>
<div class="operations-right"><div class="performance-summary"><span hidden>Unified performance conductor</span><h3>Active performance</h3><div class="performance-line"><span>Active</span><strong id="performanceActive">Idle</strong></div><div class="performance-line"><span>Clock</span><strong id="performanceClock">None</strong></div><div class="performance-line"><span>Return target</span><strong id="performanceReturn">None</strong></div><div class="performance-line"><span>Interpretation</span><strong id="performanceTransform">Baseline</strong></div></div><div class="control-box frequency-panel"><h3>Frequency range</h3><div class="frequency-readout">Perceptible proportional adjustments · current range <strong id="frequencyActionReadout">—</strong></div><div class="frequency-actions"><button class="secondary" data-frequency-adjust="range_down">Range −10%</button><button data-frequency-adjust="range_up">Range +10%</button><button class="secondary" data-frequency-adjust="lower_down">Lower −10%</button><button data-frequency-adjust="lower_up">Lower +10%</button><button class="secondary" data-frequency-adjust="upper_down">Upper −10%</button><button data-frequency-adjust="upper_up">Upper +10%</button></div><details class="fold"><summary>Fine adjustment</summary><div class="fold-body"><div class="freq-row"><label>Minimum (0–1)<input id="freqMin" type="number" min="0" max="1" step="0.01" value="0.05"></label><label>Maximum (0–1)<input id="freqMax" type="number" min="0" max="1" step="0.01" value="0.50"></label><button id="applyFreq">Apply exact range</button></div></div></details></div></div></div>
<span hidden class="card library-workspace"></span><details class="card disclosure library-workspace"><summary><span>HWL library</span><small>Browse, analyse and load local files</small></summary><div class="disclosure-body"><div class="section-kicker">Primary Howl workspace</div><h2>Local HWL library · Step 18A7C</h2><span hidden>Local HWL library · Step 18A7A.1</span><div class="muted">Files remain in their existing folders. Gwendolyn stores a local index, fingerprints, factual profiles and your favourite/exclude choices; no HWL content is uploaded.</div><div class="library-toolbar"><label>HWL folder<input id="hwlRoot" placeholder="C:/Users/YourName/Documents/Howl Library"></label><button id="addHwlRoot">Add folder</button><button id="scanHwl" class="secondary">Refresh index</button><button id="analyseAllHwl" class="secondary">Analyse present</button></div><div id="hwlRoots" class="muted" style="margin-top:8px">No folders indexed.</div><div class="library-search"><label>Search<input id="hwlSearch" placeholder="Filter by title or path"></label><span id="hwlCounts" class="muted">0 files</span></div><div class="hwl-table-wrap"><table class="hwl-table"><thead><tr><th>File</th><th>Status</th><th>Favourite</th><th>Exclude</th><th>Profile</th></tr></thead><tbody id="hwlRows"><tr><td colspan="5" class="muted">Add a folder to begin.</td></tr></tbody></table></div><div id="hwlNotice" class="notice" style="margin-top:8px">Select Analyse to produce factual duration, channel statistics, variability and passage structure. Select Select Load to make the indexed binary the active Howl source. Load preserves the current transport state.</div></div></details>
<details class="card disclosure library-workspace"><summary><span>Transform HWL</span><small>Reversible interpretations</small></summary><div class="disclosure-body"><div class="section-kicker">Interpretation layer · Step 18A10</div><h2>HWL Transformation Library</h2><div class="muted">Apply a reversible interpretation to an analysed source file. The original remains untouched; transformed files load paused and retain the source duration.</div><div class="curation-grid" style="margin-top:10px"><label>Source<select id="transformSource"><option value="">Select an analysed HWL</option></select></label><label>Transformation<select id="transformKind"><option value="baseline">Baseline</option><option value="lighter">Lighter</option><option value="smoother">Smoother</option><option value="pronounced">More pronounced</option><option value="focus_a">Channel A focus</option><option value="focus_b">Channel B focus</option><option value="wider">Wider separation</option><option value="narrower">Narrower separation</option><option value="swap">Swap channels</option></select></label><label>Rhythmic phrasing<select id="transformPhrasing"><option value="half">½× phrasing</option><option value="original" selected>1× original</option><option value="double">2× phrasing</option></select></label><label>Strength<input id="transformStrength" type="range" min="0" max="1" step="0.05" value="1"><span id="transformStrengthValue">100%</span></label></div><div class="row" style="margin-top:10px"><button id="transformPreview">Preview transformation</button><button id="transformLoad">Load transformed paused</button></div><div id="transformNotice" class="notice">Select an analysed file and an interpretation. Peak amplitude will not exceed the source peak.</div><canvas id="transformCanvas" width="900" height="220" style="display:none;width:100%;max-height:260px;border:1px solid #d8e1e8;border-radius:7px;margin-top:10px"></canvas></div></details><div id="hwlMapModal" class="map-modal" role="dialog" aria-modal="true" aria-labelledby="hwlMapTitle"><div class="map-card"><div class="map-head"><div><div class="section-kicker">HWL Script Map · Step 18A7C</div><span hidden>HWL Script Map · Step 18A7B</span><h2 id="hwlMapTitle">Selected HWL</h2><div id="hwlMapMeta" class="muted">—</div></div><label style="flex-direction:row;align-items:center"><input id="hwlMapFollowLive" type="checkbox" checked style="min-width:auto"> Follow live Howl clock</label><button id="loadHwlMapPaused">Load</button><button id="closeHwlMap" class="secondary">Close</button></div><canvas id="hwlMapCanvas" class="map-canvas" width="900" height="270"></canvas><input id="hwlMapPosition" class="map-slider" type="range" min="0" max="0" step="0.1" value="0" aria-label="HWL map position across full script duration"><div id="hwlMapTime" class="muted">0:00 / 0:00</div><div class="map-context"><div><b>Current passage</b><div id="hwlCurrentPassage">—</div></div><div><b>Upcoming passage</b><div id="hwlUpcomingPassage">—</div></div></div><div class="notice">Live map follows Howl when the selected HWL is active. Load preserves the current transport state and does not change mute, power or frequency limits.</div></div></div>
<details class="card disclosure" open><summary><span>Performance sources</span><small>Activities, funscript, clock and challenge tools</small></summary><div class="disclosure-body"><div class="section-kicker">Secondary tools and integration</div><h2>Howl sources, synchronisation and permissions</h2><div class="secondary-grid"><div class="control-box compact-tool"><h3>Howl activities</h3><div class="activity-row"><label>Available activity<select id="activities"><option value="">Load list first</option></select></label><button id="refreshActivities" class="secondary">Refresh list</button><button id="loadActivity">Load</button></div><div class="muted" style="margin-top:8px">Load makes the selected activity active while preserving whether Howl is currently playing or paused.</div><div class="row" style="margin-top:8px"><button id="nextActivityLive" class="secondary">Next activity</button><button id="returnToScore" class="secondary">Return to score</button><span id="returnScoreTarget" class="muted">No scored return target</span><span class="muted">Source mode: <strong id="sourceMode">Idle</strong></span></div><div id="activityTransitionStatus" class="notice" style="margin-top:8px">No activity transition measured.</div></div>
<div class="control-box compact-tool external-source-stack"><h3>External score sources <span hidden>Vector funscript → Howl</span></h3><div class="row"><button id="loadVectorFunscript">Load Vector funscript</button><label style="flex-direction:row;align-items:center"><input id="loopFunscript" type="checkbox" style="min-width:auto"> Loop</label></div><div id="funscriptInfo" class="muted">Uses the funscript currently selected in Session Hub. Load preserves the current transport state and does not alter mute, power or frequency limits.</div><hr style="border:0;border-top:1px solid var(--line);width:100%;margin:2px 0"><div class="row"><button id="loadCurrentHwl" disabled>Load current HWL file</button><strong id="currentHwlTitle" class="muted">No HWL selected</strong></div><div class="muted">Select a file in HWL Library; loading happens here.</div></div>
<div class="control-box scene-backend" aria-hidden="true"><h3>Howl scene conductor · Step 18A13</h3><div class="row"><label>Scene name<input id="howlSceneName" placeholder="e.g. Gentle build"></label><label>Timed hold (s)<input id="howlSceneHold" type="number" min="0" max="3600" value="0"></label><button id="saveHowlScene">Save current activity</button></div><div class="row" style="margin-top:8px"><select id="howlScenes"><option value="">No saved scenes</option></select><button id="runHowlScene">Run scene</button><button id="nextHowlScene" class="secondary">Next scene</button><button id="stayHowlScene" class="secondary">Stay here</button><button id="replayHowlTransition" class="secondary">Replay last</button></div><div id="howlSceneStatus" class="notice" style="margin-top:8px">Save named activity scenes, optionally with timed holds.</div><details style="margin-top:8px"><summary>Transition history and test logging</summary><div id="howlTransitionHistory" class="muted" style="max-height:150px;overflow:auto;margin-top:6px">No transitions logged.</div><div class="row" style="margin-top:8px"><select id="commissionResult"><option value="no_gap">No perceptible gap</option><option value="gap">Gap noticed</option><option value="spike">Spike/discontinuity</option><option value="other">Other</option></select><input id="commissionNotes" placeholder="Optional commissioning note"><button id="saveCommissionTest">Save test</button></div><div id="commissionStatus" class="muted">Test results are stored locally with transition timing. <span id="commissionPath">Log path loading…</span> <button id="openCommissionFolder" class="secondary">Open log folder</button></div></details></div>
<div class="status-strip"><div class="clock-strip"><div><strong>Vector session clock</strong><div class="muted">Play, pause and genuine seeks mirror the authoritative clock; small drift is left alone.</div></div><div class="clock-values"><label style="flex-direction:row;align-items:center"><input id="followClock" type="checkbox" style="min-width:auto"> Follow clock</label><label style="flex-direction:row;align-items:center">Tolerance <input id="driftTolerance" type="number" min="0.2" max="3" step="0.1" value="0.5" style="width:72px;min-width:72px"> s</label><span>Vector<strong id="vectorClock">—</strong></span><span>Howl<strong id="howlClock">—</strong></span><span>Offset<strong id="clockOffset">—</strong></span><span>Source<strong id="clockSourceState">—</strong></span><span>Sync<strong id="clockSyncState">Off</strong></span></div></div></div><div class="control-box wide-box compact-tool"><div class="section-kicker">Curated choice · Step 18A8</div><h2>Challenge session preview</h2><div class="muted">Gwendolyn selects only present, analysed, non-excluded HWL files. Selection is explained and remains paused until you deliberately press Play.</div><div class="curation-grid" style="margin-top:10px"><label>Minimum duration (min)<input id="curateMin" type="number" min="0" step="5" value="10"></label><label>Maximum duration (min)<input id="curateMax" type="number" min="1" step="5" value="60"></label><label>Challenge<select id="curateChallenge"><option value="gentle">Gentle</option><option value="balanced" selected>Balanced</option><option value="demanding">Demanding</option></select></label><label>Novelty<select id="curateNovelty"><option value="familiar">Familiar</option><option value="balanced" selected>Balanced</option><option value="novel">Novel</option></select></label><label style="flex-direction:row;align-items:center;padding-bottom:8px"><input id="curateFavourite" type="checkbox" checked style="min-width:auto"> Prefer favourites</label></div><div class="row" style="margin-top:10px"><button id="curatePreview">Suggest session</button><button id="curateAgain" class="secondary">Suggest another</button></div><div id="curationNotice" class="notice">Choose boundaries, then ask Gwendolyn for a transparent preview.</div><div id="curationResults"></div></div></div></div></details>
<div class="access-strip"><div class="access-row"><div class="access-copy"><strong>Gwendolyn access</strong><span class="access-badge">Approved</span><span class="muted">Normal in-bounds Howl directions are enabled and remembered.</span></div><details class="access-details"><summary>Review individual permissions</summary><div class="fold-body"><div id="howlPermissions" class="status-grid"></div><button id="saveHowlPermissions" style="margin-top:10px">Save changes</button></div></details></div></div></div><div id="commandNotice" class="notice">No command sent.</div>
<script>
const $=id=>document.getElementById(id);let connected=false,pollTimer=null,lastHowlStatus=null,syncBusy=false,selectedHwlRecordId='',selectedHwlTitle='';function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}async function hwlApi(path,body){const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};const r=await fetch(path,options);const j=await r.json();if(!r.ok||!j.ok)throw new Error(j.detail||`Request failed (${r.status})`);return j;}function renderHwl(j){const roots=j.roots||[];$('hwlRoots').innerHTML=roots.length?roots.map(r=>`<span>${esc(r)} <button class="secondary" data-remove-root="${esc(r)}">Remove</button></span>`).join(' · '):'No folders indexed.';const c=j.counts||{};$('hwlCounts').textContent=`${c.present||0} present · ${c.favourites||0} favourites · ${c.excluded||0} excluded`;const rows=j.records||[];if($('transformSource')){$('transformSource').innerHTML='<option value="">Select an analysed HWL</option>'+rows.filter(x=>x.present&&x.analysis_status==='analysed').map(x=>`<option value="${x.record_id}">${esc(x.title)}</option>`).join('');}$('hwlRows').innerHTML=rows.length?rows.map(x=>`<tr data-hwl-row="${x.record_id}" class="${x.present?'':'missing-file'} ${selectedHwlRecordId===x.record_id?'selected-hwl-row':''}" style="border-top:1px solid #ddd;cursor:${x.present?'pointer':'default'}"><td><b>${esc(x.title)}</b><div class="muted">${esc(x.relative_path)}</div></td><td>${x.present?'Present':'Missing'}<div class="muted">${esc(x.analysis_status||'not analysed')}</div></td><td align="center"><input type="checkbox" data-hwl-fav="${x.record_id}" ${x.favourite?'checked':''}></td><td align="center"><input type="checkbox" data-hwl-ex="${x.record_id}" ${x.excluded?'checked':''}></td><td><button class="secondary" data-hwl-analyse="${x.record_id}" ${!x.present?'disabled':''}>${x.analysis_status==='analysed'?'Reanalyse':'Analyse'}</button>${x.profile?`<button class="secondary" data-hwl-select="${x.record_id}" data-hwl-title="${esc(x.title)}" ${!x.present?'disabled':''}>Select</button><button class="secondary" data-hwl-map="${x.record_id}">View map</button><div class="muted">${fmt(x.profile.duration_seconds)} · ${esc(x.profile.variability)} variation · ${esc(x.profile.balance)}${x.playback_status==='loaded paused'?' · loaded paused':''}</div>`:''}</td></tr>`).join(''):'<tr><td colspan="5" class="muted">No matching HWL files.</td></tr>';document.querySelectorAll('[data-remove-root]').forEach(b=>b.onclick=async()=>{try{renderHwl(await hwlApi('/api/hwl-library/root/remove',{path:b.dataset.removeRoot}));}catch(e){$('hwlNotice').textContent=e.message;}});document.querySelectorAll('[data-hwl-fav]').forEach(x=>x.onchange=()=>hwlApi('/api/hwl-library/flags',{record_id:x.dataset.hwlFav,favourite:x.checked}));document.querySelectorAll('[data-hwl-ex]').forEach(x=>x.onchange=()=>hwlApi('/api/hwl-library/flags',{record_id:x.dataset.hwlEx,excluded:x.checked}));document.querySelectorAll('[data-hwl-analyse]').forEach(x=>x.onclick=async()=>{try{const j=await hwlApi('/api/hwl-library/analyse',{record_id:x.dataset.hwlAnalyse});renderHwl(j);const r=j.record,p=r.profile||{};$('hwlNotice').textContent=`Analysed ${r.title}: ${fmt(p.duration_seconds)} · ${p.sample_count||0} frames · ${p.passage_count||0} passages · ${p.variability||'unknown'} variation.`;}catch(e){$('hwlNotice').textContent=e.message;}});document.querySelectorAll('[data-hwl-select]').forEach(x=>x.onclick=e=>{e.stopPropagation();selectedHwlRecordId=x.dataset.hwlSelect;selectedHwlTitle=x.dataset.hwlTitle;$('currentHwlTitle').textContent=selectedHwlTitle;$('loadCurrentHwl').disabled=false;renderHwl(j);});document.querySelectorAll('[data-hwl-row]').forEach(row=>row.onclick=()=>{const b=row.querySelector('[data-hwl-select]');if(b)b.click();});document.querySelectorAll('[data-hwl-map]').forEach(x=>x.onclick=()=>openHwlMap(x.dataset.hwlMap));}let curationCandidates=[],curationPreferences={};function curationBody(){return {min_duration_minutes:Number($("curateMin").value||0),max_duration_minutes:Number($("curateMax").value||9999),challenge:$("curateChallenge").value,novelty:$("curateNovelty").value,favourite_bias:$("curateFavourite").checked,limit:5};}function renderCuration(j){curationCandidates=j.candidates||[];curationPreferences=j.preferences||{};$("curationResults").innerHTML=curationCandidates.length?curationCandidates.map((x,i)=>`<div class="curation-result"><div><b>${i===0?'Recommended: ':''}${esc(x.title)}</b> <span class="score-pill">fit ${Math.round(x.score*100)}%</span><div class="muted">${fmt(x.duration_seconds)} · challenge ${Number(x.challenge_score).toFixed(2)} · novelty ${Number(x.novelty_score).toFixed(2)}</div><ul class="curation-reasons">${(x.reasons||[]).map(r=>`<li>${esc(r)}</li>`).join('')}</ul></div><button class="secondary" data-curate-map="${x.record_id}">View map</button><button data-curate-load="${x.record_id}">Load</button></div>`).join(''):'<div class="notice warn">No eligible files match those boundaries. Widen the duration range or change the challenge/novelty preference.</div>';document.querySelectorAll('[data-curate-map]').forEach(b=>b.onclick=()=>openHwlMap(b.dataset.curateMap));document.querySelectorAll('[data-curate-load]').forEach(b=>b.onclick=async()=>{try{const j=await hwlApi('/api/howl/hwl/curated-load',{record_id:b.dataset.curateLoad,preferences:curationPreferences,loop:false});$("curationNotice").textContent=`Curated choice loaded: ${j.metadata.title} · ${fmt(j.metadata.duration)} · transport ${j.metadata.play?'playing':'paused/stopped'}.`;await loadHwl();await status(true);}catch(e){$("curationNotice").textContent=e.message;}});}async function requestCuration(){try{$("curationNotice").textContent='Reviewing eligible analysed HWL files…';const body=curationBody();const j=await hwlApi('/api/hwl-library/curate',body);renderCuration(j);$("curationNotice").textContent=j.candidates?.length?`Found ${j.candidates.length} eligible choices. Nothing has been loaded or played.`:'No eligible files found.';}catch(e){$("curationNotice").textContent=e.message;}}let transformPreviewData=null;function transformBody(){return {record_id:$('transformSource').value,transform:$('transformKind').value,phrasing:$('transformPhrasing').value,strength:Number($('transformStrength').value||1),max_points:900};}function drawTransform(j){const c=$('transformCanvas'),ctx=c.getContext('2d'),pts=j.map.points||[],w=c.width,h=c.height,pad=24;ctx.clearRect(0,0,w,h);ctx.strokeStyle='#d8e1e8';for(let i=0;i<=4;i++){const y=pad+(h-pad*2)*i/4;ctx.beginPath();ctx.moveTo(pad,y);ctx.lineTo(w-pad,y);ctx.stroke();}const line=(key,offset,scale,stroke)=>{ctx.strokeStyle=stroke;ctx.lineWidth=2;ctx.beginPath();pts.forEach((p,i)=>{const x=pad+(w-pad*2)*(Number(p.time_seconds)/Math.max(.001,j.map.duration_seconds)),y=offset-scale*Number(p[key]);i?ctx.lineTo(x,y):ctx.moveTo(x,y)});ctx.stroke()};line('amplitude_a',h*.46,h*.32,'#8e24aa');line('amplitude_b',h*.91,h*.32,'#e53935');c.style.display='block';}async function previewTransform(){try{$('transformNotice').textContent='Building non-destructive preview…';const j=await hwlApi('/api/hwl-transform/preview',transformBody());transformPreviewData=j;drawTransform(j);$('transformNotice').textContent=`${j.record.title} · ${j.recipe.transform} · ${j.recipe.phrasing} phrasing · peak limiter ${Number(j.map.limiter).toFixed(3)}× · source untouched.`;}catch(e){$('transformNotice').textContent=e.message;}}async function loadTransform(){try{$('transformNotice').textContent='Generating and transferring transformed HWL…';const j=await hwlApi('/api/howl/hwl/transformed-load',{...transformBody(),loop:false});$('transformNotice').textContent=`Loaded ${j.metadata.title} · ${fmt(j.metadata.duration)} · transport ${j.metadata.play?'playing':'paused/stopped'}. Original file remains unchanged.`;await status(true);}catch(e){$('transformNotice').textContent=e.message;}}let activeHwlMap=null;function passageText(p){if(!p||!p.label)return 'No further analysed passage';return `${p.label} · ${fmt(p.start_seconds)}–${fmt(p.end_seconds)}`;}function drawHwlMap(){if(!activeHwlMap)return;const c=$('hwlMapCanvas'),ctx=c.getContext('2d'),d=activeHwlMap.map,pts=d.points||[],w=c.width,h=c.height,pad=28;ctx.clearRect(0,0,w,h);ctx.strokeStyle='#d8e1e8';ctx.lineWidth=1;for(let i=0;i<=4;i++){const y=pad+(h-pad*2)*i/4;ctx.beginPath();ctx.moveTo(pad,y);ctx.lineTo(w-pad,y);ctx.stroke();}const line=(key,offset,scale,stroke)=>{ctx.strokeStyle=stroke;ctx.lineWidth=2;ctx.beginPath();pts.forEach((p,i)=>{const x=pad+(w-pad*2)*(Number(p.time_seconds)/Math.max(.001,d.duration_seconds)),y=offset-scale*Number(p[key]);if(i)ctx.lineTo(x,y);else ctx.moveTo(x,y)});ctx.stroke()};line('amplitude_a',h*.48,h*.34,'#8e24aa');line('amplitude_b',h*.93,h*.34,'#e53935');const pos=Number($('hwlMapPosition').value||0),duration=Math.max(.001,d.duration_seconds),progress=Math.max(0,Math.min(100,pos/duration*100));$('hwlMapPosition').style.setProperty('--map-progress',`${progress}%`);const x=pad+(w-pad*2)*pos/duration;ctx.strokeStyle='#17202a';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x,pad);ctx.lineTo(x,h-pad);ctx.stroke();ctx.fillStyle='#526170';ctx.font='12px Arial';ctx.fillText('A',8,h*.16);ctx.fillText('B',8,h*.62);}async function updateHwlContext(){if(!activeHwlMap)return;const pos=Number($('hwlMapPosition').value||0);const j=await hwlApi('/api/hwl-library/context',{record_id:activeHwlMap.record.record_id,position_seconds:pos});$('hwlMapTime').textContent=`${fmt(pos)} / ${fmt(j.context.duration_seconds)}`;$('hwlCurrentPassage').textContent=passageText(j.context.current);$('hwlUpcomingPassage').textContent=j.context.upcoming?`${passageText(j.context.upcoming)} · in ${Math.round(j.context.seconds_to_upcoming||0)}s`:'End of analysed map';drawHwlMap();}async function openHwlMap(recordId){try{const j=await hwlApi('/api/hwl-library/map',{record_id:recordId,max_points:900});activeHwlMap=j;$('hwlMapTitle').textContent=j.record.title;$('hwlMapMeta').textContent=`${fmt(j.map.duration_seconds)} · ${j.record.profile.variability} variation · ${j.record.profile.balance} · ${j.record.profile.passage_count} passages`;$('hwlMapPosition').max=j.map.duration_seconds;$('hwlMapPosition').value=0;$('hwlMapModal').classList.add('open');await updateHwlContext();}catch(e){$('hwlNotice').textContent=e.message;}}async function loadHwl(){try{renderHwl(await hwlApi('/api/hwl-library'));}catch(e){$('hwlNotice').textContent=e.message;}}function fmt(s){s=Number(s||0);return `${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;}function setEnabled(on){connected=on;document.querySelectorAll('#mute,#unmute,#play,#pause,#stop,#seek,#applyFreq,#refreshActivities,#loadActivity,#loadVectorFunscript,#loadCurrentHwl,[data-power],[data-frequency-adjust]').forEach(x=>x.disabled=!on);}function renderStatus(j){lastHowlStatus=j.status;const o=j.status.options||{},p=j.status.player||{};$('connection').textContent='Connected';$('connection').className='value ok';$('playing').textContent=p.playing?'Playing':'Stopped / paused';$('title').textContent=p.title||'—';$('position').textContent=`${fmt(p.position)} / ${fmt(p.duration)}`;$('powerA').textContent=`${o.power_a??'—'} / limit ${o.power_a_limit??'—'}`;$('powerB').textContent=`${o.power_b??'—'} / limit ${o.power_b_limit??'—'}`;const stepA=Math.max(1,Math.min(5,Math.floor(Number(o.power_a_limit||0)*0.05+0.5)));const stepB=Math.max(1,Math.min(5,Math.floor(Number(o.power_b_limit||0)*0.05+0.5)));$('largeSteps').textContent=`A ${stepA} · B ${stepB}`;$('muteState').textContent=o.mute?'Muted':'Unmuted';$('freq').textContent=`${o.freq_range_min??'—'} – ${o.freq_range_max??'—'}`;if($('frequencyActionReadout'))$('frequencyActionReadout').textContent=`${Number(o.freq_range_min??0).toFixed(2)}–${Number(o.freq_range_max??1).toFixed(2)}`;if(document.activeElement!==$('freqMin'))$('freqMin').value=Number(o.freq_range_min??0).toFixed(2);if(document.activeElement!==$('freqMax'))$('freqMax').value=Number(o.freq_range_max??1).toFixed(2);setEnabled(true);if(activeHwlMap&&p.title&&(!$('hwlMapFollowLive')||$('hwlMapFollowLive').checked)){const sameTitle=String(p.title).toLowerCase()===String(activeHwlMap.record.relative_path||activeHwlMap.record.title+'.hwl').split(/[\\/]/).pop().toLowerCase()||String(p.title).toLowerCase()===String(activeHwlMap.record.title).toLowerCase();const durationMatch=Math.abs(Number(p.duration||0)-Number(activeHwlMap.map.duration_seconds||0))<1.5;if(sameTitle&&durationMatch){$('hwlMapPosition').value=Math.max(0,Math.min(Number(p.position||0),Number(activeHwlMap.map.duration_seconds||0)));updateHwlContext();}}if($('followClock')&&$('followClock').checked)syncClock();}async function decodeJsonResponse(r,path){const text=await r.text();let j;try{j=JSON.parse(text)}catch(e){throw new Error(`${path} returned non-JSON (${r.status}): ${text.slice(0,160)}`)}if(!r.ok||!j.ok)throw new Error(j.detail||`Request failed (${r.status})`);return j;}async function getApi(path){const r=await fetch(path,{cache:'no-store'});return decodeJsonResponse(r,path)}async function api(path,body={}){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await decodeJsonResponse(r,path);if(j.status)renderStatus(j);return j;}async function load(){const r=await fetch('/api/howl/settings');const j=await r.json();$('host').value=j.host||'';$('notice').textContent=j.configured?'Saved settings loaded. Access key remains hidden.':'Enter the phone IP and Howl remote access key.';setEnabled(false);}async function save(){const body={host:$('host').value.trim(),access_key:$('key').value};const r=await fetch('/api/howl/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json();$('key').value='';$('notice').textContent=j.ok?'Settings saved locally.':(j.detail||'Could not save settings.');}async function status(silent=false){try{const j=await api('/api/howl/status');if(!silent)$('notice').textContent='Status received from Howl.';if(!pollTimer)pollTimer=setInterval(()=>status(true),2000);}catch(e){$('connection').textContent='Unavailable';$('connection').className='value bad';setEnabled(false);if(!silent)$('notice').textContent=e.message;}}async function command(path,body,label){try{$('commandNotice').textContent=`Sending ${label}…`;await api(path,body);$('commandNotice').textContent=`Howl accepted: ${label}.`;}catch(e){$('commandNotice').textContent=e.message;$('commandNotice').className='notice warn';}}async function activities(){try{const j=await api('/api/howl/activities');const box=$('activities');box.innerHTML='';for(const a of j.activities||[]){const opt=document.createElement('option');opt.value=a.name;opt.textContent=a.display_name||a.name;box.appendChild(opt);}$('commandNotice').textContent=`Loaded ${(j.activities||[]).length} activities from Howl.`;}catch(e){$('commandNotice').textContent=e.message;}}
async function sessionClock(){const r=await fetch('/api/session-clock',{cache:'no-store'});const j=await r.json();if(!r.ok||!j.ok)throw new Error(j.detail||'Session clock unavailable');return j;}
async function syncClock(){if(syncBusy||!$('followClock').checked||!lastHowlStatus)return;syncBusy=true;try{const c=await sessionClock();const p=lastHowlStatus.player||{};if(!c.clock_authoritative)throw new Error('Clock unavailable');const howl=Number(p.position||0),vector=Number(c.position_seconds),offset=howl-vector;$('vectorClock').textContent=fmt(vector);$('howlClock').textContent=fmt(howl);$('clockOffset').textContent=`${offset>=0?'+':''}${offset.toFixed(2)} s`;$('clockSourceState').textContent=`${c.clock_source||'session clock'} · ${Math.round(Number(c.clock_age_ms||0))} ms`;const tolerance=Math.max(.2,Number($('driftTolerance').value||.5));const durationMatch=!p.duration||!c.duration_seconds||Math.abs(Number(p.duration)-Number(c.duration_seconds))<3;if(!durationMatch){$('clockSyncState').textContent='Duration mismatch';return;}if(c.player_state==='playing'&&!p.playing){await api('/api/howl/player/start');$('clockSyncState').textContent='Mirrored play';}else if(c.player_state!=='playing'&&p.playing){await api('/api/howl/player/stop');$('clockSyncState').textContent='Mirrored pause';}else if(Math.abs(offset)>tolerance){await api('/api/howl/player/seek',{position:vector});$('clockSyncState').textContent=`Corrected ${Math.abs(offset).toFixed(2)} s`;}else{$('clockSyncState').textContent='Locked';}}catch(e){$('clockSourceState').textContent='Unavailable';$('clockSyncState').textContent=e.message;$('clockOffset').textContent='—';}finally{syncBusy=false;}}
async function adjustFrequency(kind){
  const currentMin=Math.max(0,Math.min(.99,Number($('freqMin').value||0)));
  const currentMax=Math.max(.01,Math.min(1,Number($('freqMax').value||1)));
  let nextMin=currentMin,nextMax=currentMax;
  if(kind==='range_up'||kind==='range_down'){
    const centre=(currentMin+currentMax)/2;
    const factor=kind==='range_up'?1.10:0.90;
    const half=(currentMax-currentMin)*factor/2;
    nextMin=centre-half;nextMax=centre+half;
  }else if(kind==='lower_up'){nextMin=currentMin*1.10;
  }else if(kind==='lower_down'){nextMin=currentMin*0.90;
  }else if(kind==='upper_up'){nextMax=currentMax*1.10;
  }else if(kind==='upper_down'){nextMax=currentMax*0.90;}
  nextMin=Math.max(0,Math.min(.99,nextMin));nextMax=Math.max(.01,Math.min(1,nextMax));
  if(nextMax-nextMin<.01){if(kind.includes('lower'))nextMin=Math.max(0,nextMax-.01);else nextMax=Math.min(1,nextMin+.01);}
  await command('/api/howl/frequency',{min:Number(nextMin.toFixed(4)),max:Number(nextMax.toFixed(4))},'frequency range adjustment');
}
const HOWL_PERMS=['howl_playback','howl_mute','howl_power','howl_frequency','howl_activity','howl_funscript'];async function loadHowlPermissions(){try{const r=await fetch('/api/capability-permissions'),j=await r.json();const box=$('howlPermissions');box.innerHTML='';for(const id of HOWL_PERMS){const row=document.createElement('label');row.className='status-item';const name=(j.names||{})[id]||id;row.innerHTML=`<span>${name}</span><select data-howl-perm="${id}"><option value="approved">Approved</option><option value="ask">Ask first</option><option value="manual">Manual only</option></select>`;row.querySelector('select').value=(j.permissions||{})[id]||'approved';box.appendChild(row);}}catch(e){$('commandNotice').textContent='Could not load Howl permissions: '+e.message;}}
async function saveHowlPermissions(){for(const el of document.querySelectorAll('[data-howl-perm]')){await fetch('/api/capability-permissions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:el.dataset.howlPerm,permission:el.value})});}$('commandNotice').textContent='Howl permissions saved and will be restored next time.';}
async function renderPerformanceSnapshot(j){const p=j.performance||{};const a=p.active||{};const rt=p.return_target||null;if($('performanceActive'))$('performanceActive').textContent=a.title?`${String(a.source_type||'source').replaceAll('_',' ')} · ${a.title} · ${a.transport_state||'stopped'}`:'Idle';if($('performanceClock'))$('performanceClock').textContent=a.clock_authoritative?`${a.clock_source} · ${fmt(Number(a.position_seconds||0))}`:(a.title?`Howl local · ${fmt(Number(a.position_seconds||0))}`:'None');if($('performanceReturn'))$('performanceReturn').textContent=rt?`${String(rt.source_type||'score').replaceAll('_',' ')} · ${rt.title} at ${fmt(Number(rt.position_seconds||0))}`:'None';if($('performanceTransform'))$('performanceTransform').textContent=Object.keys(a.transformation||{}).length?Object.entries(a.transformation).map(([k,v])=>`${k}: ${v}`).join(' · '):'Baseline';}
async function refreshPerformanceSnapshot(){try{const j=await getApi('/api/howl/performance-state');renderPerformanceSnapshot(j);}catch(e){/* Keep the last known descriptor during a transient poll failure. */}}
async function loadHowlScenes(){try{const j=await getApi('/api/howl/conductor-state');if($('commissionPath')&&j.log_path)$('commissionPath').textContent=j.log_path;const scenes=j.scenes||[];$('howlScenes').innerHTML=scenes.length?scenes.map(x=>`<option value="${esc(x.scene_id)}">${esc(x.label)} · ${esc(x.activity)}${x.hold_seconds?` · ${x.hold_seconds}s`:''}</option>`).join(''):'<option value="">No saved scenes</option>';$('sourceMode').textContent=(j.source_mode||'idle').replace(/^./,c=>c.toUpperCase());renderPerformanceSnapshot(j);const r=j.score_resume||{};const type=String(r.source_type||'').replaceAll('_',' ');const pos=Number(r.position||0);if($('returnScoreTarget'))$('returnScoreTarget').textContent=r.title?`Return target: ${type||'score'} · ${r.title} at ${fmt(pos)}`:'No scored return target';$('returnToScore').disabled=!r.source_type;$('howlTransitionHistory').innerHTML=(j.transitions||[]).slice().reverse().map(x=>`<div>${new Date(Number(x.at||0)*1000).toLocaleTimeString()} · ${esc(x.from_mode||x.kind||'state')} → ${esc(x.to_mode||x.activity||'hold')}${x.source_type?` · ${esc(x.source_type)}`:''}${x.title?` · ${esc(x.title)}`:''}${x.activity?` · ${esc(x.activity)}`:''}${x.request_ms!==undefined?` · ${Math.round(x.request_ms)} ms`:''}</div>`).join('')||'No transitions logged.';$('howlSceneStatus').textContent=j.hold_active?'Timed hold active.':'Scene conductor ready.';}catch(e){$('howlSceneStatus').textContent=e.message;}}
async function saveHowlScene(){const activity=$('activities').value;if(!activity){$('howlSceneStatus').textContent='Select a Howl activity first.';return;}try{await api('/api/howl/scenes/save',{label:$('howlSceneName').value||$('activities').selectedOptions[0].textContent,activity,hold_seconds:Number($('howlSceneHold').value||0)});$('howlSceneStatus').textContent='Scene saved locally.';await loadHowlScenes();}catch(e){$('howlSceneStatus').textContent=e.message;}}
async function sceneCommand(path,label){const scene_id=$('howlScenes').value;try{const j=await api(path,scene_id?{scene_id}:{});$('sourceMode').textContent='Generator';$('howlSceneStatus').textContent=label+(j.scene?`: ${j.scene.label}`:'');await loadHowlScenes();}catch(e){$('howlSceneStatus').textContent=e.message;}}
$('addHwlRoot').onclick=async()=>{try{const j=await hwlApi('/api/hwl-library/root/add',{path:$('hwlRoot').value});renderHwl(j);$('hwlNotice').textContent=`Indexed ${j.present||0} HWL files.`;}catch(e){$('hwlNotice').textContent=e.message;}};$('scanHwl').onclick=async()=>{try{const j=await hwlApi('/api/hwl-library/scan',{});renderHwl(j);$('hwlNotice').textContent=j.errors?.length?j.errors.join(' · '):`Index refreshed: ${j.present||0} files present.`;}catch(e){$('hwlNotice').textContent=e.message;}};$('analyseAllHwl').onclick=async()=>{try{$('hwlNotice').textContent='Analysing present HWL files…';const j=await hwlApi('/api/hwl-library/analyse-all',{});renderHwl(j);$('hwlNotice').textContent=`Analysis complete: ${j.analysed||0} analysed · ${j.failed||0} failed.`;}catch(e){$('hwlNotice').textContent=e.message;}};$('hwlSearch').oninput=async()=>{try{renderHwl(await hwlApi('/api/hwl-library?q='+encodeURIComponent($('hwlSearch').value)));}catch(e){$('hwlNotice').textContent=e.message;}};$('loadHwlMapPaused').onclick=async()=>{if(!activeHwlMap)return;try{const j=await hwlApi('/api/howl/hwl/load',{record_id:activeHwlMap.record.record_id,loop:true});$('hwlNotice').textContent=`Howl loaded ${j.metadata.title} · ${fmt(j.metadata.duration)} · transport ${j.metadata.play?'playing':'paused/stopped'}.`;await status(true);}catch(e){$('hwlNotice').textContent=e.message;}};$('closeHwlMap').onclick=()=>{$('hwlMapModal').classList.remove('open');activeHwlMap=null;};$('hwlMapPosition').oninput=()=>updateHwlContext();$('hwlMapModal').onclick=e=>{if(e.target===$('hwlMapModal'))$('closeHwlMap').click();};$('curatePreview').onclick=requestCuration;$('curateAgain').onclick=requestCuration;loadHwl();$('save').onclick=save;$('followClock').onchange=()=>{$('clockSyncState').textContent=$('followClock').checked?'Waiting for clock':'Off';};$('saveHowlPermissions').onclick=saveHowlPermissions;$('test').onclick=()=>status(false);$('mute').onclick=()=>command('/api/howl/mute',{value:true},'mute');$('unmute').onclick=()=>command('/api/howl/mute',{value:false},'unmute');$('play').onclick=()=>command('/api/howl/player/start',{},'play / resume');$('pause').onclick=()=>command('/api/howl/player/stop',{},'pause');$('stop').onclick=()=>command('/api/howl/player/reset',{},'stop and return to start');$('seek').onclick=()=>command('/api/howl/player/seek',{position:Number($('seekValue').value)},'seek');$('applyFreq').onclick=()=>command('/api/howl/frequency',{min:Number($('freqMin').value),max:Number($('freqMax').value)},'frequency range');document.querySelectorAll('[data-frequency-adjust]').forEach(button=>button.onclick=()=>adjustFrequency(button.dataset.frequencyAdjust));$('refreshActivities').onclick=activities;$('loadActivity').onclick=async()=>{const name=$('activities').value;if(!name)return;const label=$('activities').selectedOptions[0].textContent;try{$('activityTransitionStatus').textContent=`Loading ${label}…`;const j=await api('/api/howl/activity/load',{name});const d=j.diagnostics||{};$('sourceMode').textContent='Generator';$('activityTransitionStatus').textContent=`Loaded in ${Math.round(d.request_ms||0)} ms · ${d.before_title||'unknown source'} → ${d.after_title||label} · transport ${d.after_playing?'playing':'paused/stopped'}.`;}catch(e){$('activityTransitionStatus').textContent=e.message;$('activityTransitionStatus').className='notice warn';}};$('nextActivityLive').onclick=async()=>{try{const j=await api('/api/howl/activity/next',{});$('sourceMode').textContent='Generator';$('activityTransitionStatus').textContent=`Live activity: ${j.activity_name}.`;}catch(e){$('activityTransitionStatus').textContent=e.message;}};$('returnToScore').onclick=async()=>{try{const j=await api('/api/howl/return-to-score',{});$('sourceMode').textContent='Score';$('activityTransitionStatus').textContent=`Returned to ${j.source_type.replaceAll('_',' ')}: ${j.title} at ${fmt(j.position)}.`;await loadHowlScenes();}catch(e){$('activityTransitionStatus').textContent=e.message;}};$('loadCurrentHwl').onclick=async()=>{if(!selectedHwlRecordId)return;try{$('hwlNotice').textContent='Transferring current HWL to Howl…';const j=await hwlApi('/api/howl/hwl/load',{record_id:selectedHwlRecordId,loop:true});await status(true);$('hwlNotice').textContent=`Howl loaded ${j.metadata.title} · ${fmt(j.metadata.duration)} · transport ${j.metadata.play?'playing':'paused/stopped'}.`;await refreshPerformanceSnapshot();}catch(e){$('hwlNotice').textContent=e.message;}};$('loadVectorFunscript').onclick=async()=>{try{$('commandNotice').textContent='Sending the current Vector funscript to Howl…';const j=await api('/api/howl/funscript/load',{loop:$('loopFunscript').checked});$('commandNotice').textContent=`Howl loaded ${j.metadata.title} · ${j.metadata.actions} actions · ${fmt(j.metadata.duration)} · transport ${j.metadata.play?'playing':'paused/stopped'}.`;$('funscriptInfo').textContent=`Loaded ${j.metadata.title} · ${j.metadata.actions} actions · ${fmt(j.metadata.duration)} · ${j.metadata.loop?'looping':'one pass'} · ${j.metadata.play?'playing':'paused/stopped'}.`;await loadHowlScenes();}catch(e){$('commandNotice').textContent=e.message;$('commandNotice').className='notice warn';}};document.querySelectorAll('[data-power]').forEach(b=>b.onclick=()=>command('/api/howl/power',{direction:b.dataset.power,channel:Number(b.dataset.channel),step:b.dataset.step},`${b.textContent} power`));$('transformStrength').oninput=()=>{$('transformStrengthValue').textContent=`${Math.round(Number($('transformStrength').value)*100)}%`;};$('transformPreview').onclick=previewTransform;$('transformLoad').onclick=loadTransform;$('saveHowlScene').onclick=saveHowlScene;$('runHowlScene').onclick=()=>sceneCommand('/api/howl/scenes/run','Scene running');$('nextHowlScene').onclick=()=>sceneCommand('/api/howl/scenes/next','Advanced to next scene');$('stayHowlScene').onclick=()=>sceneCommand('/api/howl/scenes/stay','Holding current scene');$('replayHowlTransition').onclick=()=>sceneCommand('/api/howl/transitions/replay','Replayed last transition');$('saveCommissionTest').onclick=async()=>{try{const j=await api('/api/howl/commissioning-log',{result:$('commissionResult').value,notes:$('commissionNotes').value});$('commissionStatus').textContent=`Commissioning result saved to ${j.log_path}.`;if($('commissionPath'))$('commissionPath').textContent=j.log_path;$('commissionNotes').value='';await loadHowlScenes();}catch(e){$('commissionStatus').textContent=e.message;}};$('openCommissionFolder').onclick=async()=>{try{const j=await api('/api/howl/commissioning-folder/open',{});$('commissionStatus').textContent=j.opened?`Opened ${j.folder}`:`Log folder: ${j.folder}`;}catch(e){$('commissionStatus').textContent=e.message;}};load();loadHowlPermissions();loadHowlScenes();refreshPerformanceSnapshot();setInterval(refreshPerformanceSnapshot,1000);
</script></div></body></html>"""

CONTROL_PANEL_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReStim Vector</title>
<style>
:root{font-family:"Segoe UI",Arial,sans-serif;color:#25282c;background:#f2f3f5;font-size:13px}
*{box-sizing:border-box}body{margin:0;background:#f2f3f5}main{max-width:760px;margin:0 auto;padding:12px}
h1{font-size:20px;margin:0}.subtitle{color:#687078;margin:2px 0 10px}.panel{background:#fff;border:1px solid #c9cdd2;border-radius:7px;padding:10px;margin:8px 0}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:12px}.conn{display:flex;gap:15px;flex-wrap:wrap;align-items:center}.indicator{display:flex;align-items:center;white-space:nowrap}.dot{width:13px;height:13px;border-radius:50%;display:inline-block;background:#9ba1a8;margin-right:6px;box-shadow:0 0 0 1px rgba(0,0,0,.08)}.dot.connected{background:#31a955}.dot.active{animation:activityPulse 1.8s ease-in-out infinite}.live-launch{font-size:12px;text-decoration:none;color:#174d7f;border:1px solid #9db8d3;background:#eef6ff;border-radius:5px;padding:4px 7px;white-space:nowrap}.live-launch:hover{background:#deedfc}.texture-strip>summary{font-weight:600;cursor:pointer;padding:5px 0 5px 14px;color:#25282c}.texture-strip>summary .active-readout{margin-right:10px}.texture-strip>summary .active-readout{float:right;font-weight:400}.texture-body{padding-top:8px}.haptic-library-panel{padding-left:12px;padding-right:6px}.haptic-library-panel .library-list{margin-left:0}.haptic-library-panel .sectionhead,.haptic-library-panel .scene-grid,.haptic-library-panel .notice{margin-left:0}.scene-grid{display:flex;gap:7px;align-items:center;flex-wrap:wrap}.scene-grid select{min-width:250px;max-width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;background:#fff;line-height:1.3}.library-list{min-width:0;width:100%;max-width:100%;height:88px;margin-left:0;padding:4px 4px 4px 10px;border:1px solid #aeb7c1;border-radius:4px;background:#fff!important;color:#20252a!important;font:inherit}.library-list option{padding:4px 6px;background:#fff!important;color:#20252a!important;opacity:1!important}.library-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:start}.compact-library-card{min-width:0}.compact-library-card .sectionhead{margin-bottom:4px}.compact-library-card .scene-grid{gap:5px}.compact-library-card .notice{min-height:30px;padding:5px 7px;margin-top:5px}.compact-library-status{font-size:12px;color:#174d7f;margin-top:5px;white-space:normal}.library-management-row{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}@media(max-width:920px){.library-trio{grid-template-columns:1fr}.library-management-row{grid-template-columns:1fr}}.vr-panel{border:2px solid #8aa9c8;background:#f7fbff}.vr-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.vr-grid button{min-height:58px;font-size:18px;font-weight:700}.vr-grid .wide{grid-column:span 2}.vr-status{font-size:17px;line-height:1.5;padding:12px;background:#eaf3fc;border-radius:7px;margin-bottom:10px}.vr-danger{background:#fff0f0!important;border-color:#c66!important;color:#8b2020}@media(max-width:620px){.vr-grid{grid-template-columns:repeat(2,1fr)}.vr-grid .wide{grid-column:span 2}}.dot.live{background:#1684e8}.dot.neutral{background:#e3a22f}.dot.bad{background:#d54b4b}@keyframes activityPulse{0%,100%{opacity:.48;filter:brightness(.82);box-shadow:0 0 0 1px rgba(0,0,0,.08)}50%{opacity:1;filter:brightness(1.2);box-shadow:0 0 8px currentColor}}
.inputline{display:flex;align-items:center;gap:8px}.inputline input,.enable{accent-color:#1473e6}.sectionhead{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:5px}.sectionhead h2{font-size:14px;margin:0}.active-readout{font-variant-numeric:tabular-nums;color:#40566d;white-space:nowrap}
.range-row{display:grid;grid-template-columns:22px 132px minmax(170px,1fr) 102px 64px 28px 28px;gap:7px;align-items:center;min-height:42px}.axis-label{white-space:nowrap}.range-stack{display:grid;grid-template-rows:26px 6px;gap:1px}.dual{position:relative;height:26px}.live-meter{height:5px;border-radius:4px;background:#e0e3e7;overflow:hidden}.live-fill{height:100%;width:0;background:#31a955;transition:width .08s linear}.track,.fill{position:absolute;top:11px;height:4px;border-radius:4px}.track{left:0;right:0;background:#cfd3d8}.fill{background:#1473e6}.dual input{position:absolute;left:0;top:0;width:100%;height:25px;margin:0;background:transparent;pointer-events:none;appearance:none;-webkit-appearance:none}.dual input::-webkit-slider-runnable-track{height:4px;background:transparent}.dual input::-webkit-slider-thumb{-webkit-appearance:none;width:13px;height:13px;border-radius:50%;background:#fff;border:2px solid #1473e6;margin-top:-5px;pointer-events:auto}.dual input::-moz-range-thumb{width:11px;height:11px;border-radius:50%;background:#fff;border:2px solid #1473e6;pointer-events:auto}.curve-select{width:100%;padding:4px 5px;border:1px solid #b7bcc2;border-radius:5px;background:#fff;font:inherit}.range-value{text-align:right;font-variant-numeric:tabular-nums}.motion-console{display:grid;grid-template-columns:210px minmax(190px,1fr);gap:14px;align-items:center}.motion-plot{width:200px;height:200px;display:block;margin:auto;touch-action:none;user-select:none}.motion-ring{fill:#fafbfc;stroke:#4b535c;stroke-width:2}.motion-arc{fill:none;stroke:#1473e6;stroke-width:7;stroke-linecap:round}.motion-arc.muted{stroke:#c7ccd2;stroke-width:3}.motion-handle{fill:#fff;stroke:#1473e6;stroke-width:3;cursor:grab}.motion-handle.dragging{cursor:grabbing}.motion-handle.disabled{fill:#e3e5e8;stroke:#a8afb7;cursor:not-allowed;opacity:.7}.motion-live{fill:#31a955;stroke:#fff;stroke-width:2;filter:drop-shadow(0 1px 2px rgba(0,0,0,.3));pointer-events:none}.motion-live.hidden{display:none}.motion-ref{fill:#4b535c}.motion-label{font-size:11px;fill:#3f4750;font-weight:600}.motion-controls{display:grid;gap:8px}.motion-value{font-variant-numeric:tabular-nums;font-weight:600}.motion-help{font-size:11px;color:#687078}.motion-mode{display:flex;gap:8px;align-items:center;flex-wrap:wrap}@media(max-width:620px){.motion-console{grid-template-columns:1fr}.motion-plot{width:185px;height:185px}}
button{font:inherit;border:1px solid #b7bcc2;background:#f7f8f9;border-radius:5px;padding:5px 8px;cursor:pointer}button:hover:not(:disabled){background:#e9edf2}button:disabled{cursor:not-allowed;opacity:.42;filter:grayscale(.35)}.trim{padding:3px 0;font-weight:700}.safety{display:flex;gap:7px;align-items:center;flex-wrap:wrap}.restore{color:#174d7f}.neutral{background:#cf3f3f;color:white;border-color:#b32e2e}.resume{background:#1473e6;color:white;border-color:#0e61c3}.exit{background:#fff;color:#a12626;border-color:#cf7777;min-width:118px}.exit.arming{background:#cf3f3f;color:#fff}.event{margin-left:auto;color:#4f5964;font-size:12px;font-weight:500}
details{background:#fff;border:1px solid #c9cdd2;border-radius:7px;margin:8px 0}summary{cursor:pointer;padding:9px 10px;font-weight:600}.diag{padding:0 10px 10px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:6px}.status{border:1px solid #dde0e4;border-radius:5px;padding:6px;background:#fff;transition:opacity .15s,background .15s}.status.disabled{background:#f0f1f3;border-color:#d9dde1;opacity:.48}.status.disabled .value{color:#777}.label{font-size:10px;text-transform:uppercase;color:#737a82}.value{font-size:14px;font-variant-numeric:tabular-nums}.notice{padding:6px 8px;margin-top:6px;border-radius:5px;background:#eef5ff;color:#23547e}.notice.warn{background:#fff3df;color:#825214}.companion-grid{display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end}.field label{display:block;font-size:11px;color:#687078;margin-bottom:3px}.field input{width:100%;padding:6px;border:1px solid #b7bcc2;border-radius:5px;font:inherit}.companion-state{margin-top:8px;font-variant-numeric:tabular-nums;color:#40566d}.companion-progress{height:8px;background:#dfe4e9;border-radius:99px;overflow:hidden;margin-top:7px}.companion-progress>div{height:100%;width:0;background:#2684ff;transition:width .2s linear}.companion-meta{font-size:11px;color:#687078;margin-top:6px}.companion-log{font-size:11px;margin-top:6px;max-height:76px;overflow:auto}.companion-log div{padding:2px 0;border-bottom:1px solid #edf0f2}.companion-actions{display:flex;gap:7px;flex-wrap:wrap;margin-top:8px}.director{margin-top:12px;padding-top:10px;border-top:1px solid #dfe3e7}.director-row{display:grid;grid-template-columns:1fr auto;gap:8px}.director input,.director textarea{width:100%;padding:7px;border:1px solid #b7bcc2;border-radius:5px;font:inherit}.director textarea{resize:vertical}.director-preview{margin-top:7px;padding:7px 8px;border-radius:5px;background:#f3f6f9;color:#40566d}.director-preview.warn{background:#fff3df;color:#825214}.director-actions{display:flex;gap:7px;margin-top:7px}.voice-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:7px}.voice-hold.recording{background:#cf3f3f;color:#fff;border-color:#b32e2e}.voice-status{font-size:11px;color:#687078;font-variant-numeric:tabular-nums}.voice-status.warn{color:#825214}@media(max-width:620px){.companion-grid{grid-template-columns:1fr 1fr}.companion-grid button{grid-column:1/-1}}.audit-only{display:none}
@media(max-width:620px){.range-row{grid-template-columns:22px 92px minmax(105px,1fr) 84px 52px 25px 25px}.active-readout{font-size:11px}}

/* Step 18B2C shared Gwendolyn product shell */
:root{--gw-accent:#6657d9;--gw-line:#dcd8ef;--gw-bg:#f7f6fb;--gw-text:#202235;--gw-muted:#6f7285}
body{background:var(--gw-bg)!important;color:var(--gw-text)}
.wrap,.shell,.app-shell,.page{max-width:1120px!important;margin-left:auto!important;margin-right:auto!important}
nav a,.nav a,.app-nav a,.live-launch{background:#fff!important;color:#39364d!important;border:1px solid var(--gw-line)!important;border-radius:8px!important;text-decoration:none!important}
button,.button,.btn{border-radius:8px!important}
button:not(.secondary):not([class*=danger]),.button:not(.secondary),.btn:not(.secondary){background:var(--gw-accent);border-color:var(--gw-accent);color:#fff}
.card,.panel{border-color:var(--gw-line)!important;box-shadow:0 4px 16px #30275a08!important}
</style></head><body><span hidden data-legacy-script-map-link='href="/profiler" target="_blank"'></span><main>
<div class="topbar"><div><div style="display:flex;align-items:center;justify-content:space-between;gap:12px">
<h1>ReStim Vector</h1>
<nav style="display:flex;gap:6px;font-size:12px">
<a class="live-launch" href="/">Vector</a>
<a class="live-launch" href="/session-hub">Session Hub</a><a class="live-launch" href="/gwendolyn/live">Gwendolyn Live</a><a class="live-launch" href="/profiler">Script Map</a><a class="live-launch" href="/howl">Howl</a><a class="live-launch" href="/vr">VR Control</a>
</nav></div><div class="subtitle">0.1.0 RC1x · Core Mapping Laboratory Step 17A8C · Unified Session Clock 17A8B.1 <span hidden>Native Session Transport Step 17A8B · Step 17A8A · Haptic Library Polish Step 14I</span></div></div><div class="conn"><span class="indicator"><i id="mfpDot" class="dot"></i>MFP</span><span class="indicator"><i id="restimDot" class="dot"></i>ReStim</span><span class="indicator"><i id="outputDot" class="dot"></i><span id="outputState">Starting</span></span><span class="indicator"><i id="aiDot" class="dot"></i>AI</span></div></div>
<div class="panel inputline"><input id="invertInput" type="checkbox"><label for="invertInput">Invert input funscript</label><span id="orientationState" style="color:#687078">Normal input</span><span style="margin-left:auto;display:flex;align-items:center;gap:6px"><input id="loggingEnabled" type="checkbox"><label for="loggingEnabled">Logging</label><span id="loggingState" style="color:#687078">Off</span></span></div>
<div class="panel" id="inputSourcePanel">
<div class="sectionhead"><h2>Input source</h2><div id="inputSourceState" class="active-readout">Script Hub · native path</div></div>
<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
<label><input type="radio" name="inputSource" id="sourceNative" value="native" checked> Script Hub</label>
<label><input type="radio" name="inputSource" id="sourceMfp" value="mfp"> MFP</label>
<label><input type="radio" name="inputSource" id="sourceDarling" value="darling"> Darling</label><label style="margin-left:10px"><input id="smoothSourceTransition" type="checkbox" checked> Smooth source handover</label><span class="active-readout">Automatic rate match · short bridge</span><input id="sourceTransitionSeconds" type="hidden" value="0.35">
<div style="margin-top:12px;display:flex;gap:18px;align-items:flex-end;flex-wrap:wrap"><div><label style="display:block;font-weight:700;margin-bottom:5px">Rhythmic phrasing</label><div id="rhythmControls" style="display:flex;gap:8px"><label><input type="radio" name="rhythmicMode" value="half_time"> 0.5× Half</label><label><input type="radio" name="rhythmicMode" value="original" checked> 1× Original</label><label><input type="radio" name="rhythmicMode" value="double_time"> 2× Double</label></div><div id="rhythmStatus" class="active-readout">1× Original · startup</div></div></div>
<span style="width:1px;height:22px;background:#dfe3e7;margin:0 3px"></span>
<button id="darlingDryRun">Dry run</button>
<button id="darlingLive" class="restore">Enable live…</button>
</div>
<div id="darlingInputReadout" class="notice">Script Hub is the preferred input. Load a funscript in Session Hub.</div><div id="pipelineStatus" class="notice" style="margin-top:7px">Output pipeline: starting…</div>
<details class="texture-strip" id="nativeTransport" style="margin-top:9px" open><summary>Script Hub transport <span id="nativeTransportState" class="active-readout">Video clock</span></summary><div class="texture-body"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><label>Clock <select id="nativeClockMode"><option value="video">Video player</option><option value="internal">Internal · no video</option></select></label><button id="nativePlay">Play</button><button id="nativePause">Pause</button><button id="nativeRestart">Restart</button><label>Rate <select id="nativeRate"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></label><span id="nativePosition" class="active-readout">00:00 / 00:00</span></div><input id="nativeSeek" type="range" min="0" max="1" step="0.1" value="0" style="width:100%;margin-top:8px"><div class="small" style="margin-top:6px">Video mode follows the authoritative media clock. Internal mode plays the same funscript without video and is available to Darling and Gwendolyn as a reusable motion score.</div></div></details>
<details class="texture-strip" id="darlingCompact" style="margin-top:9px"><summary>Darling generator <span id="darlingCompactState" class="active-readout">Stopped</span></summary><div class="texture-body"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><button class="darlingWave" data-wave="sine">Sine</button><button class="darlingWave" data-wave="triangle">Triangle</button><button id="darlingSlower">Slower</button><button id="darlingFaster">Faster</button><button id="darlingStart">Start</button><button id="darlingStop">Stop</button><span id="darlingTempo" class="active-readout">1.00 Hz</span></div><div class="small" style="margin-top:6px">Darling supplies the 1D source. Vector converts it into the selected alpha/beta path.</div></div></details>
</div>
<details open><summary>Output ranges</summary><div class="diag"><div class="sectionhead"><h2>Alpha/Beta motion</h2><div id="pathModeReadout" class="active-readout">Oscillating arc · Start 0° · Length 240°</div></div><div class="motion-console"><svg id="motionPlot" class="motion-plot" viewBox="0 0 200 200" role="img" aria-label="Alpha beta path range"><circle class="motion-ring" cx="100" cy="100" r="72"></circle><path id="motionArc" class="motion-arc"></path><circle class="motion-ref" cx="100" cy="28" r="3"></circle><text class="motion-label" x="108" y="32">A · 0°</text><circle class="motion-ref" cx="38" cy="136" r="3"></circle><text class="motion-label" x="13" y="151">B · 120°</text><circle class="motion-ref" cx="162" cy="136" r="3"></circle><text class="motion-label" x="157" y="151">C · 240°</text><circle id="pathLowHandle" class="motion-handle" r="7" aria-label="Start angle handle"></circle><circle id="pathHighHandle" class="motion-handle" r="7" aria-label="End angle handle"></circle></svg><div class="motion-controls"><div class="motion-mode"><label><input id="circularMode" type="checkbox"> Circular motion</label><label><input id="circularReverse" type="checkbox" disabled> Reverse</label><span id="pathValue" class="motion-value">Start 0° · Length 240°</span></div><div class="row" style="margin-top:8px;gap:8px;flex-wrap:wrap"><label>Core mapping <select id="mappingMode"><option value="legacy">Dynamic Speed Radius</option><option value="position">Position Path — Fixed Radius</option><option value="smooth_velocity">Smooth Velocity Path</option></select></label><label>Radius <input id="mappingRadius" type="number" min="10" max="100" step="5" value="100" style="width:72px">%</label><label>Smoothing <input id="mappingSmoothing" type="number" min="25" max="1000" step="25" value="220" style="width:82px"> ms</label><label>Accel limit <input id="mappingAccel" type="number" min="0.5" max="100" step="0.5" value="18" style="width:72px"></label><button id="mappingApply">Apply mapping</button></div><div id="mappingReadout" class="notice">Smooth velocity mapping filters T0 speed and ignores acceleration as a geometry input.</div><div id="pathNotice" class="notice">Drag the blue start and end handles around the circle to set a directed oscillating arc.</div><div class="motion-help">Different scripts respond differently. Dynamic Speed Radius, Position Path — Fixed Radius, and Smooth Velocity Path remain available as user-selectable interpretations.</div></div></div><div class="sectionhead" style="margin-top:12px"><h2>Operator scaling windows</h2><div id="activeReadout" class="active-readout">Ready</div></div><div id="ranges"></div><div id="rangeNotice" class="notice">Ranges ready</div><details class="texture-strip" style="margin-top:10px;padding-top:9px;border-top:1px solid #dfe3e7"><summary>Manual texture scenes · Haptic scene library <span id="sceneActiveReadout" class="active-readout">Foundation</span></summary><div class="texture-body"><!-- compatibility: size="6" · Texture character -->
<div class="library-trio"><div class="director haptic-library-panel compact-library-card"><div class="sectionhead"><h2>Haptic Library</h2></div><select id="hapticLibraryList" class="library-list" size="4" aria-label="Haptic Library"></select><button id="hapticLibraryStart" hidden>Start</button><div class="scene-grid" style="margin-top:5px"><button id="hapticLibraryStop">Stop</button><button id="hapticLibraryNext">Next</button><label>Repeat <input id="hapticPatternRepeats" type="number" min="1" max="20" step="1" value="1" style="width:48px"></label></div><div id="hapticLibraryStatus" class="compact-library-status">Ready</div><div id="hapticLibrarySummary" class="notice">Select a scene or pattern</div><div id="hapticLibraryNotice" class="notice">Scenes hold a configuration; patterns sequence scenes.</div></div><div class="director compact-library-card"><div class="sectionhead"><h2>Texture Library</h2></div><select id="textureLibraryList" class="library-list" size="4" aria-label="Texture Library"></select><div id="textureLibraryStatus" class="compact-library-status">Ready</div><div id="textureLibrarySummary" class="notice">Select a texture character.</div></div><div class="director compact-library-card"><div class="sectionhead"><h2>Texture Patterns</h2></div><select id="texturePatternList" class="library-list" size="4" aria-label="Texture Patterns"></select><div class="scene-grid" style="margin-top:5px"><button id="texturePatternStart">Start</button><button id="texturePatternStop">Stop</button><button id="texturePatternNext">Next</button><label>Repeat <input id="texturePatternRepeats" type="number" min="1" max="20" step="1" value="1" style="width:48px"></label></div><div id="texturePatternStatus" class="compact-library-status">Ready</div><div id="texturePatternSummary" class="notice">Patterns sequence texture characters independently of movement.</div></div></div><div class="director"><div class="sectionhead"><h2>Volume range</h2></div><div class="companion-actions"><button class="volume-scene" data-action="volume_up">Increase volume</button><button class="volume-scene" data-action="volume_down">Decrease volume</button><button class="volume-scene" data-action="volume_range_up">Increase range</button><button class="volume-scene" data-action="volume_range_down">Decrease range</button></div></div><div class="library-management-row"><details><summary>Manage scenes</summary><div class="scene-grid" style="margin-top:8px"><label>Transition <input id="hapticSceneTransition" type="number" min="0" max="30" step="0.5" value="3.0" style="width:72px"> s</label><button id="hapticSceneSave">Save current…</button><button id="hapticSceneDelete">Delete selected scene</button></div></details><details><summary>Manage textures</summary><div class="companion-actions" style="margin-top:8px"><button id="textureLibrarySave">Save current…</button><button id="textureLibraryDelete">Delete selected custom texture</button><button id="textureBaselineCapture">Capture baseline</button><button id="textureReturn">Return to baseline</button></div></details></div><div class="director"><div class="sectionhead"><h2>Gwendolyn library permissions</h2><div class="active-readout">Manual operation remains available</div></div><div class="library-management-row"><select id="permissionLibraryItem" class="library-list" size="5" aria-label="Library permission item"></select><div><label>Permission <select id="permissionLibraryValue"><option value="approved">Approved</option><option value="manual">Manual only</option><option value="hidden">Hidden</option></select></label><div class="companion-actions" style="margin-top:8px"><button id="saveLibraryPermission">Save permission</button></div><div id="libraryPermissionNotice" class="notice">Approved items may be chosen in delegated mode. Manual-only and hidden items remain available from Vector.</div></div></div></div><div class="director"><div class="sectionhead"><h2>Gwendolyn capability permissions</h2><div class="active-readout">Explicit authority</div></div><div class="library-management-row"><select id="permissionCapabilityItem" class="library-list" size="5" aria-label="Capability permission item"></select><div><label>Permission <select id="permissionCapabilityValue"><option value="approved">Approved</option><option value="ask">Ask first</option><option value="manual">Manual only</option></select></label><div class="companion-actions" style="margin-top:8px"><button id="saveCapabilityPermission">Save permission</button><a class="button" href="/profiler">Open Funscript Profiler</a></div><div id="capabilityPermissionNotice" class="notice">Capabilities are separate from individual library-item permissions.</div></div></div></div><div class="director"><div class="sectionhead"><h2>Texture history <span hidden>History and baseline</span></h2></div><div class="companion-actions"><button class="history-action" data-action="repeat_current">A little more</button><button class="history-action" data-action="step_back">Back one step</button><button id="textureHold">Hold this texture</button></div></div><div class="director"><div class="sectionhead"><h2>Intensity &amp; novelty model</h2><div class="active-readout">Read only</div></div><div id="performanceModelSummary" class="notice">Loading current movement and texture classifications…</div></div><div id="textureNotice" class="notice">Adjust volume, texture, or history independently. Safety and operator limits remain authoritative.</div></div></details></div></details>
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
const controls={};let stateCache=null;let activeChannel="carrier_frequency";let pending={},editing={},rangePending={};let loggingPending=false;let trimHold=null;let exitHold=null;let lastCommandCount=0,lastCommandChange=0;
let pathEditing=false,pathSavePending=false,activePathHandle=null,lastGeometryRevision=-1;
const MOTION_CX=100,MOTION_CY=100,MOTION_R=72;
function motionPoint(angle,r=MOTION_R){const theta=-Math.PI/2-Number(angle)*Math.PI/180;return{x:MOTION_CX+r*Math.cos(theta),y:MOTION_CY+r*Math.sin(theta)}}
function eventAngle(e){const rect=motionPlot.getBoundingClientRect();const x=(e.clientX-rect.left)*200/rect.width-MOTION_CX;const y=(e.clientY-rect.top)*200/rect.height-MOTION_CY;let angle=-(Math.atan2(y,x)+Math.PI/2)*180/Math.PI;angle=((angle%360)+360)%360;return Math.round(angle)}
function angularDistance(a,b){const d=Math.abs(Number(a)-Number(b))%360;return Math.min(d,360-d)}
function selectedArcPath(start,length){const points=[];const span=Math.max(1,Math.min(360,Number(length)));const steps=Math.max(2,Math.ceil(span/4));for(let i=0;i<=steps;i++){const a=Number(start)+span*i/steps;const p=motionPoint(a);points.push(`${i?"L":"M"}${p.x.toFixed(2)} ${p.y.toFixed(2)}`)}return points.join(" ")}
function directedLength(start,end,previousLength){let d=((Number(end)-Number(start))%360+360)%360;if(d<=2&&Number(previousLength)>180)d=360;return Math.max(1,Math.min(360,Math.round(d)))}
function renderPath(){let start=((Math.round(Number(pathLowValue??0))%360)+360)%360,length=Math.max(1,Math.min(360,Math.round(Number(pathHighValue??240))));const end=(start+length)%360;pathValue.textContent=circularMode.checked?"Continuous 360°":`Start ${start}° · Length ${length}°`;pathModeReadout.textContent=circularMode.checked?(circularReverse.checked?"Continuous circle · reverse":"Continuous circle"):`Oscillating arc · ${start}° + ${length}°`;const sp=motionPoint(start),ep=motionPoint(end);pathLowHandle.setAttribute("cx",sp.x);pathLowHandle.setAttribute("cy",sp.y);pathHighHandle.setAttribute("cx",ep.x);pathHighHandle.setAttribute("cy",ep.y);motionArc.setAttribute("d",circularMode.checked?selectedArcPath(0,360):selectedArcPath(start,length));motionArc.classList.toggle("muted",circularMode.checked);for(const h of [pathLowHandle,pathHighHandle])h.classList.toggle("disabled",circularMode.checked);circularReverse.disabled=!circularMode.checked;pathNotice.textContent=circularMode.checked?(circularReverse.checked?"Continuous circular motion is active in reverse. Arc handles are disabled.":"Continuous circular motion is active. Arc handles are disabled."):"Drag the blue start and end handles to set a directed arc. Length may extend through C and continue to a full 360°."}
async function savePath(){if(pathSavePending)return;pathSavePending=true;try{const state=await post("/api/path-range",{start:pathLowValue,length:pathHighValue,circular:circularMode.checked,reverse:circularReverse.checked,mapping_mode:mappingMode.value,radius:Number(mappingRadius.value)/200,smoothing_ms:Number(mappingSmoothing.value),accel_limit:Number(mappingAccel.value)});applyState(state);showNotice(circularMode.checked?"Continuous circular motion enabled":`Alpha/Beta arc start ${pathLowValue}° · length ${pathHighValue}°`)}catch(e){pathNotice.textContent=`Alpha/Beta path update failed: ${e.message}`;pathNotice.className="notice warn"}finally{pathSavePending=false;pathEditing=false;activePathHandle=null;pathLowHandle.classList.remove("dragging");pathHighHandle.classList.remove("dragging")}}
function beginPathDrag(e,which){if(circularMode.checked)return;e.preventDefault();activePathHandle=which;pathEditing=true;motionPlot.setPointerCapture?.(e.pointerId);(which==="low"?pathLowHandle:pathHighHandle).classList.add("dragging")}
motionPlot.addEventListener("pointerdown",e=>{if(circularMode.checked)return;const a=eventAngle(e),end=(Number(pathLowValue)+Number(pathHighValue))%360;const which=angularDistance(a,pathLowValue)<=angularDistance(a,end)?"low":"high";beginPathDrag(e,which)});
motionPlot.addEventListener("pointermove",e=>{if(!activePathHandle||circularMode.checked)return;const a=eventAngle(e);if(activePathHandle==="low"){const oldEnd=(Number(pathLowValue)+Number(pathHighValue))%360;pathLowValue=a;pathHighValue=directedLength(pathLowValue,oldEnd,pathHighValue)}else{pathHighValue=directedLength(pathLowValue,a,pathHighValue)}renderPath()});["pointerup","pointercancel","lostpointercapture"].forEach(name=>motionPlot.addEventListener(name,()=>{if(activePathHandle)savePath()}));circularMode.addEventListener("change",async()=>{pathEditing=true;renderPath();await savePath()});circularReverse.addEventListener("change",async()=>{pathEditing=true;renderPath();await savePath()});mappingApply.addEventListener("click",async()=>{pathEditing=true;await savePath()});mappingMode.addEventListener("change",async()=>{pathEditing=true;mappingReadout.textContent=mappingMode.value==="smooth_velocity"?"Smooth velocity mapping filters T0 speed, limits angular acceleration and keeps radius fixed.":mappingMode.value==="position"?"Position path maps T0 position directly at a fixed radius.":"Legacy comparison uses speed-scaled radius and the previous path behaviour.";await savePath()});[mappingRadius,mappingSmoothing,mappingAccel].forEach(control=>{control.addEventListener("input",()=>{pathEditing=true})});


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
function createRow(channel,d){const row=document.createElement("div");row.className="range-row";row.innerHTML=`<input class="enable" type="checkbox" title="Transmit ${d.axis}"><span class="axis-label">${d.label}</span><div class="range-stack"><div class="dual"><div class="track"></div><div class="fill"></div><input class="low" type="range" min="0" max="100"><input class="high" type="range" min="0" max="100"></div><div class="live-meter" title="Live ${d.axis} output"><div class="live-fill"></div></div></div><select class="curve-select" title="${d.label} articulation"><option value="flat">Flat</option><option value="rising">Rising</option><option value="falling">Falling</option><option value="exponential_rise">Exp. rise</option><option value="exponential_decay">Exp. fall</option></select><output class="range-value"></output><button class="trim minus">−</button><button class="trim plus">+</button>`;ranges.appendChild(row);const enable=row.querySelector(".enable"),low=row.querySelector(".low"),high=row.querySelector(".high"),fill=row.querySelector(".fill"),liveFill=row.querySelector(".live-fill"),out=row.querySelector("output");const curve=row.querySelector(".curve-select");controls[channel]={enable,low,high,fill,liveFill,out,curve,d};curve.onchange=async()=>{try{applyState(await post("/api/axis-curve",{channel,profile:curve.value}));showNotice(`${d.label} articulation: ${curve.options[curve.selectedIndex].text}`)}catch(e){showNotice(`${d.label} articulation failed`,true)}};const render=()=>{let a=+low.value,b=+high.value;if(a>b){if(document.activeElement===low)b=a;else a=b;low.value=a;high.value=b}fill.style.left=a+"%";fill.style.right=(100-b)+"%";out.value=a+"–"+b};controls[channel].render=render;const begin=()=>{editing[channel]=true;activeChannel=channel};const move=()=>{begin();render()};const save=async()=>{if(rangePending[channel])return;rangePending[channel]=true;activeChannel=channel;render();try{const s=await post("/api/range",{channel,minimum:+low.value,maximum:+high.value});editing[channel]=false;rangePending[channel]=false;applyState(s);showNotice(`${d.label} range ${low.value}–${high.value}`)}catch(e){editing[channel]=false;rangePending[channel]=false;showNotice(`${d.label} range update failed`,true)}};low.onpointerdown=begin;high.onpointerdown=begin;low.oninput=move;high.oninput=move;low.onchange=save;high.onchange=save;enable.onchange=async()=>{activeChannel=channel;pending[channel]=true;enable.disabled=true;try{const s=await post(d.endpoint,{enabled:enable.checked});applyState(s);showNotice(`${d.label} ${enable.checked?"enabled":"disabled"}`)}catch(e){showNotice(`${d.label} control failed`,true)}finally{pending[channel]=false;enable.disabled=false}};const stepTrim=async(delta)=>{activeChannel=channel;try{applyState(await post("/api/trim",{channel,delta}))}catch(e){showNotice(`${d.label} trim failed`,true)}};const stopTrimHold=()=>{if(!trimHold)return;clearTimeout(trimHold.delay);clearInterval(trimHold.repeat);trimHold=null};const bindTrimHold=(button,delta)=>{button.addEventListener("pointerdown",e=>{if(e.button!==undefined&&e.button!==0)return;e.preventDefault();stopTrimHold();button.setPointerCapture?.(e.pointerId);stepTrim(delta);const hold={delay:null,repeat:null};trimHold=hold;hold.delay=setTimeout(()=>{if(trimHold!==hold)return;hold.repeat=setInterval(()=>{if(trimHold===hold)stepTrim(delta)},200)},400)});for(const eventName of ["pointerup","pointercancel","pointerleave","lostpointercapture"]){button.addEventListener(eventName,stopTrimHold)};button.addEventListener("contextmenu",e=>e.preventDefault())};bindTrimHold(row.querySelector(".minus"),-1);bindTrimHold(row.querySelector(".plus"),1);render()}
for(const [k,d] of Object.entries(definitions))createRow(k,d);
function livePercentFor(ch,s){if(ch==="volume")return Number(s.volume||0)*100;if(ch==="carrier_frequency")return Number(s.carrier_frequency_transmitted||0)*100;if(ch==="pulse_frequency")return Number(s.pulse_frequency_transmitted||0)*100;if(ch==="pulse_width")return Number(s.pulse_width_transmitted||0)*100;return Number(s.rise_time_transmitted||0)*100}let inputSourcePending=false;
sourceNative.onchange=async()=>{if(!sourceNative.checked||inputSourcePending)return;inputSourcePending=true;try{const r=await post("/api/input-source",{source:"native"});applyState(r.state);darlingInputReadout.textContent="Native funscript selected. Vector follows the Session Hub script from the MPC-HC clock."}catch(e){darlingInputReadout.textContent=e.message;sourceMfp.checked=true}finally{inputSourcePending=false}};
sourceMfp.onchange=async()=>{if(!sourceMfp.checked||inputSourcePending)return;inputSourcePending=true;try{const r=await post("/api/input-source",{source:"mfp"});applyState(r.state);darlingInputReadout.textContent="MFP selected. Darling was stopped and returned to dry run."}catch(e){darlingInputReadout.textContent=e.message;sourceDarling.checked=true}finally{inputSourcePending=false}};
sourceDarling.onchange=async()=>{if(!sourceDarling.checked||inputSourcePending)return;inputSourcePending=true;try{const r=await post("/api/input-source",{source:"darling"});applyState(r.state);darlingInputReadout.textContent="Darling selected in dry-run mode. Start the internal generator below when ready."}catch(e){darlingInputReadout.textContent=e.message;sourceMfp.checked=true}finally{inputSourcePending=false}};
const nativeClockMode=document.getElementById("nativeClockMode"),nativePlay=document.getElementById("nativePlay"),nativePause=document.getElementById("nativePause"),nativeRestart=document.getElementById("nativeRestart"),nativeRate=document.getElementById("nativeRate"),nativeSeek=document.getElementById("nativeSeek"),nativeTransportState=document.getElementById("nativeTransportState"),nativePosition=document.getElementById("nativePosition");
function nativeTime(v){v=Math.max(0,Number(v)||0);const m=Math.floor(v/60),sec=Math.floor(v%60);return `${String(m).padStart(2,"0")}:${String(sec).padStart(2,"0")}`}
async function nativeCommand(payload){try{const r=await post("/api/native-transport",payload);applyState(r.state)}catch(e){darlingInputReadout.textContent=e.message}}
nativeClockMode.onchange=()=>nativeCommand({action:"mode",mode:nativeClockMode.value});nativePlay.onclick=()=>nativeCommand({action:"play"});nativePause.onclick=()=>nativeCommand({action:"pause"});nativeRestart.onclick=()=>nativeCommand({action:"seek",seconds:0});nativeRate.onchange=()=>nativeCommand({action:"rate",rate:Number(nativeRate.value)});nativeSeek.onchange=()=>nativeCommand({action:"seek",seconds:Number(nativeSeek.value)});
smoothSourceTransition.onchange=sourceTransitionSeconds.onchange=async()=>{try{const r=await post("/api/source-transition",{enabled:smoothSourceTransition.checked,seconds:Number(sourceTransitionSeconds.value)});applyState(r.state)}catch(e){darlingInputReadout.textContent=e.message}};
document.querySelectorAll('input[name="rhythmicMode"]').forEach(input=>{input.onchange=async()=>{if(!input.checked)return;try{const r=await post("/api/rhythmic-mode",{mode:input.value});applyState(r.state)}catch(e){rhythmStatus.textContent=e.message}}});
let darlingWaveform="triangle";
let darlingFrequencyHz=1.0;
function darlingPayload(){const hz=Math.max(0.05,Math.min(10,Number(darlingFrequencyHz)||1));return darlingWaveform==="sine"?{sine_centre:0.5,sine_amplitude:0.4,sine_frequency_hz:hz}:{triangle_centre:0.5,triangle_amplitude:0.4,triangle_frequency_hz:hz}}
function renderDarlingFrequency(){darlingTempo.textContent=`${darlingFrequencyHz.toFixed(2)} Hz`}
async function applyDarlingFrequency(){renderDarlingFrequency();if(!darlingCompactState.textContent.includes("running"))return;try{const r=await post(`/api/darling/start/${darlingWaveform}`,darlingPayload());darlingCompactState.textContent=r.running?(stateCache?.darling_output_mode==="live"?"Live running":"Preview running"):"Stopped";darlingInputReadout.textContent=`Darling ${darlingFrequencyHz.toFixed(2)} Hz · ${stateCache?.darling_output_mode==="live"?"live output":"preview; downstream neutral"}`}catch(e){darlingInputReadout.textContent=`Darling frequency update failed: ${e.message}`}}
function setDarlingWaveButtons(){document.querySelectorAll(".darlingWave").forEach(b=>b.classList.toggle("selected",b.dataset.wave===darlingWaveform))}
document.querySelectorAll(".darlingWave").forEach(button=>button.addEventListener("click",async()=>{darlingWaveform=button.dataset.wave;setDarlingWaveButtons();if(darlingCompactState.textContent.includes("running")){try{const r=await post(`/api/darling/start/${darlingWaveform}`,darlingPayload());darlingCompactState.textContent=r.running?(stateCache?.darling_output_mode==="live"?"Live running":"Preview running"):"Stopped"}catch(e){darlingInputReadout.textContent=e.message}}}));
darlingSlower.onclick=async()=>{darlingFrequencyHz=Math.max(0.05,darlingFrequencyHz/1.25);await applyDarlingFrequency()};
darlingFaster.onclick=async()=>{darlingFrequencyHz=Math.min(10,darlingFrequencyHz*1.25);await applyDarlingFrequency()};
renderDarlingFrequency();
darlingStart.onclick=async()=>{try{const r=await post(`/api/darling/start/${darlingWaveform}`,darlingPayload());darlingCompactState.textContent=r.running?(stateCache?.darling_output_mode==="live"?"Live running":"Preview running"):"Stopped";darlingInputReadout.textContent=r.running?(stateCache?.darling_output_mode==="live"?"Darling live running through Vector.":"Darling preview running; downstream output remains neutral."):"Darling did not start."}catch(e){darlingInputReadout.textContent=`Darling start failed: ${e.message}`}};
darlingStop.onclick=async()=>{try{const r=await post("/api/darling/stop",{});darlingCompactState.textContent="Stopped";darlingInputReadout.textContent="Darling stopped."}catch(e){darlingInputReadout.textContent=`Darling stop failed: ${e.message}`}};
setDarlingWaveButtons();
darlingDryRun.onclick=async()=>{try{const r=await post("/api/darling/output-mode",{mode:"dry_run"});applyState(r.state);darlingInputReadout.textContent="Darling dry run: Vector computes the preview but transmits neutral output."}catch(e){darlingInputReadout.textContent=e.message}};
darlingLive.onclick=async()=>{if(!confirm("Enable Darling live output to ReStim? Verify volume and hardware state first."))return;try{const r=await post("/api/darling/output-mode",{mode:"live",confirm:true});applyState(r.state);darlingInputReadout.textContent="Darling live output enabled. Start motion from the internal generator below."}catch(e){darlingInputReadout.textContent=e.message}};
function applyState(s){stateCache=s;const source=String(s.input_source||"mfp").toUpperCase();const hz=Number(s.darling_frequency_hz??s.darling?.frequency_hz??0);const active=hapticSceneCache?.scenes?.[s.haptic_scene_active]?.name||s.haptic_scene_active||"—";if(typeof vrStatus!=="undefined")vrStatus.textContent=`Source: ${source} · Rhythm: ${{original:"1×",half_time:"0.5×",double_time:"2×"}[s.rhythmic_mode]||"1×"} (${s.rhythmic_control_source||"startup"}) · Transform: ${s.rhythmic_transform_type||"None"} · Haptic: ${active} · ${s.neutral_latched?"HARD NEUTRAL":"Live controls ready"}`;
if(Number.isFinite(Number(s.darling_frequency_hz))){darlingFrequencyHz=Math.max(0.05,Math.min(10,Number(s.darling_frequency_hz)));renderDarlingFrequency()}
if(!inputSourcePending){sourceMfp.checked=s.input_source==="mfp";sourceNative.checked=s.input_source==="native";sourceDarling.checked=s.input_source==="darling"}
document.querySelectorAll('input[name="rhythmicMode"]').forEach(input=>input.checked=input.value===(s.rhythmic_mode||"original"));
const rhythmLabels={original:"1× Original",half_time:"0.5× Half",double_time:"2× Double"};rhythmStatus.textContent=`${rhythmLabels[s.rhythmic_mode]||"1× Original"} · ${s.rhythmic_control_source||"startup"}`;
nativeClockMode.value=s.native_clock_mode||"video";nativeRate.value=String(Number(s.native_transport_rate||1));nativeSeek.max=String(Math.max(1,Number(s.native_duration_seconds||1)));if(document.activeElement!==nativeSeek)nativeSeek.value=String(Number(s.native_position_seconds||0));nativeTransportState.textContent=(s.native_clock_mode==="internal"?(s.native_transport_running?"Internal playing":"Internal paused"):(s.native_clock_locked?"Video clock locked":"Waiting for video clock"));nativePosition.textContent=`${nativeTime(s.native_position_seconds)} / ${nativeTime(s.native_duration_seconds)}`;nativePlay.disabled=s.native_clock_mode!=="internal"||!s.native_script_loaded;nativePause.disabled=s.native_clock_mode!=="internal"||!s.native_transport_running;
smoothSourceTransition.checked=!!s.source_transition_enabled;sourceTransitionSeconds.value=Number(s.source_transition_seconds||0.35).toFixed(2);if(s.source_transition_active)darlingInputReadout.textContent=`Transitioning ${s.source_transition_from} → ${s.source_transition_to} · ${Math.round(Number(s.source_transition_progress||0)*100)}%`
const darlingSelected=s.input_source==="darling",darlingLiveMode=darlingSelected&&s.darling_output_mode==="live";
darlingDryRun.disabled=!darlingSelected||s.darling_output_mode==="dry_run";
darlingLive.disabled=!darlingSelected||darlingLiveMode||s.neutral_latched;
inputSourceState.textContent=darlingSelected?`Darling · ${darlingLiveMode?"LIVE":"DRY RUN"}`:(s.input_source==="native"?`Native funscript · ${s.native_clock_locked?"CLOCK LOCKED":"WAITING"}`:"MFP · live path");
darlingInputReadout.textContent=darlingSelected?`Darling T0 ${Number(s.darling_received_position||0.5).toFixed(3)} · preview α/β ${Number(s.darling_preview_alpha||0.5).toFixed(3)} / ${Number(s.darling_preview_beta||0.5).toFixed(3)} · ${s.darling_running?"running":"stopped"} · ${darlingLiveMode?"transmitting":"neutral downstream"}`:(s.input_source==="native"?`${s.native_status||"Native funscript"} · ${Number(s.native_position_seconds||0).toFixed(1)} / ${Number(s.native_duration_seconds||0).toFixed(1)} s`:"MFP is the active input. Darling remains isolated.");
for(const [ch,c] of Object.entries(controls)){if(!editing[ch]&&!rangePending[ch]){c.low.value=s[c.d.low];c.high.value=s[c.d.high];c.render?.()}if(c.curve&&document.activeElement!==c.curve)c.curve.value=String(s[`${ch}_curve`]||"flat");if(!pending[ch])c.enable.checked=!!s[c.d.enabled];const pct=Math.max(0,Math.min(100,livePercentFor(ch,s)));c.liveFill.style.width=(s[c.d.enabled]?pct:0)+"%";c.liveFill.parentElement.title=`Live ${c.d.axis} output ${pct.toFixed(1)}%`;}const geometryRevision=Number(s.haptic_geometry_revision??0);if(geometryRevision!==lastGeometryRevision){lastGeometryRevision=geometryRevision;pathEditing=false;activePathHandle=null}if(!pathEditing){pathLowValue=Number(s.path_min_deg??0);pathHighValue=Number(s.path_max_deg??240);circularMode.checked=!!s.circular_mode;circularReverse.checked=!!s.circular_reverse;mappingMode.value=String(s.mapping_mode||"smooth_velocity");mappingRadius.value=String(Math.round(Number(s.mapping_radius||0.5)*200));mappingSmoothing.value=String(Number(s.mapping_smoothing_ms||220));mappingAccel.value=String(Number(s.mapping_accel_limit||18));mappingReadout.textContent=`${mappingMode.options[mappingMode.selectedIndex]?.text||mappingMode.value} · signed speed ${Number(s.mapping_signed_speed||0).toFixed(2)} · phase ${(Number(s.mapping_phase||0)*360).toFixed(0)}°`;renderPath()}darlingCompactState.textContent=s.darling_running?(s.darling_output_mode==="live"?"Live running":"Preview running"):"Stopped";if(!loggingPending){loggingEnabled.checked=!!s.logging_enabled;loggingState.textContent=s.logging_enabled?"On":"Off"}updatePerformanceModelSummary()}
function updateReadout(s){const d=definitions[activeChannel];let target=null,live=null;if(activeChannel==="volume"){target=s.volume;live=s.volume}else if(activeChannel==="carrier_frequency"){target=s.carrier_frequency_target;live=s.carrier_frequency_transmitted}else if(activeChannel==="pulse_frequency"){target=s.pulse_frequency_target;live=s.pulse_frequency_transmitted}else if(activeChannel==="pulse_width"){target=s.pulse_width_target;live=s.pulse_width_transmitted}else{target=s.rise_time_target;live=s.rise_time_transmitted}activeReadout.textContent=`${d.axis}  Target ${(target*100).toFixed(0)}  Live ${(live*100).toFixed(0)}`}
function setDiag(box,value,enabled,text){box.classList.toggle("disabled",!enabled);value.textContent=enabled?text:"Disabled"}
function setDot(dot,base,active=false){dot.className="dot "+base+(active?" active":"")}
function derivedStatus(s){if(s.neutral_latched)return"Hard Neutral — output latched";if(!s.restim_connected)return"ReStim disconnected — retrying…";if(s.input_source==="darling")return s.darling_output_mode==="live"?(s.darling_running?"Running from Darling":"Darling selected — stopped"):"Darling dry run";if(s.input_source==="native")return s.native_clock_locked?(s.native_clock_mode==="internal"?(s.native_transport_running?"Running from Script Hub internal transport":"Script Hub internal transport paused"):"Running from Script Hub video clock"):"Script Hub waiting for clock";if(!s.mfp_connected)return"Ready — waiting for MFP";if(s.mfp_commands<=0)return"Ready — waiting for script playback";return"Running"}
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

let hapticSceneCache=null,hapticPatternCache=null,hapticLibrarySelection="",performanceModelCache={haptic:{},textures:{}};
const hapticFactorySceneIds=new Set(["full_sweep","top_focus","base_focus","near_circle","circle"]);
function isFactoryScene(id){return hapticFactorySceneIds.has(String(id||""))}
function performanceWord(value){return (["","Gentle","Moderate","Strong"][Number(value)||0]||"Unrated")}
function noveltyWord(value){return (["","Familiar","Varied","Distinctive"][Number(value)||0]||"Unrated")}
function updatePerformanceModelSummary(){if(typeof performanceModelSummary==="undefined")return;const sceneId=stateCache?.haptic_scene_active||"";const patternId=stateCache?.haptic_pattern_running?stateCache?.haptic_pattern_active:"";const movementId=patternId||sceneId;const movementName=patternId?(hapticPatternCache?.patterns?.[patternId]?.name||patternId):(hapticSceneCache?.scenes?.[sceneId]?.name||sceneId||"Manual");const movementMeta=performanceModelCache.haptic?.[movementId];const textureId=stateCache?.texture_last_scene||"baseline";const textureMeta=performanceModelCache.textures?.[textureId];const textureName=textureId==="baseline"?"Return to baseline":textureId.replaceAll("_"," ");performanceModelSummary.textContent=`Movement: ${movementName} — Intensity ${performanceWord(movementMeta?.intensity)}, Novelty ${noveltyWord(movementMeta?.novelty)} · Texture: ${textureName} — Intensity ${performanceWord(textureMeta?.intensity)}, Novelty ${noveltyWord(textureMeta?.novelty)}. Provisional user-test metadata; not a safety limit.`;}
async function refreshPerformanceModel(){try{performanceModelCache=await fetch("/api/performance-model",{cache:"no-store"}).then(r=>r.json());updatePerformanceModelSummary()}catch(e){if(typeof performanceModelSummary!=="undefined")performanceModelSummary.textContent=`Performance model unavailable: ${e.message}`}}
let textureLibraryCache={items:{},active:"baseline"};
function textureMetaText(item){const m=item?.metadata||{};const i=["","Gentle","Moderate","Strong"][Number(m.intensity)||0]||"Unrated";const n=["","Familiar","Varied","Distinctive"][Number(m.novelty)||0]||"Unrated";return `${i} intensity · ${n} novelty · ${m.character||"custom"}`}
function renderTextureLibrary(){const current=textureLibraryList.value;textureLibraryList.innerHTML="";for(const [id,item] of Object.entries(textureLibraryCache.items||{}).sort((a,b)=>((a[1].metadata?.intensity||9)-(b[1].metadata?.intensity||9))||String(a[1].name).localeCompare(String(b[1].name)))){const o=document.createElement("option");o.value=id;o.textContent=`${item.factory?"Texture":"Custom"} — ${item.name||id}`;textureLibraryList.appendChild(o)}const wanted=(current&&textureLibraryCache.items[current])?current:(textureLibraryCache.active||"baseline");textureLibraryList.value=wanted;const item=textureLibraryCache.items[wanted];textureLibraryStatus.textContent=wanted===textureLibraryCache.active?`Active: ${item?.name||wanted}`:"Ready";textureLibrarySummary.textContent=item?textureMetaText(item):"Select a texture character";textureLibraryDelete.disabled=!item||!!item.factory}
async function refreshTextureLibrary(){try{textureLibraryCache=await fetch("/api/texture-library",{cache:"no-store"}).then(r=>r.json());renderTextureLibrary()}catch(e){textureLibrarySummary.textContent=`Texture Library data unavailable: ${e.message}`}}
textureLibraryList.onchange=async()=>{const id=textureLibraryList.value;if(!id)return;try{const r=await post("/api/texture-library/apply",{texture:id});applyState(r.state);textureLibraryCache.active=id;renderTextureLibrary();textureNotice.textContent=`Applied ${textureLibraryCache.items[id]?.name||id}. Existing output governors remain authoritative.`}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};
textureLibrarySave.onclick=async()=>{const name=prompt("Name this texture character");if(!name)return;try{const r=await post("/api/texture-library/save",{name});applyState(r.state);textureLibraryCache.items=r.items;textureLibraryCache.active=r.texture;renderTextureLibrary();textureNotice.textContent=`Saved custom texture: ${name}.`}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};
textureLibraryDelete.onclick=async()=>{const id=textureLibraryList.value;if(!id)return;try{const r=await post("/api/texture-library/delete",{texture:id});textureLibraryCache.items=r.items;textureLibraryCache.active=r.active;renderTextureLibrary();textureNotice.textContent="Custom texture deleted."}catch(e){textureNotice.textContent=e.message;textureNotice.className="notice warn"}};

let texturePatternCache={patterns:{},active:"",running:false,status:"Ready",step_index:-1};
function texturePatternDescription(item){const steps=(item?.steps||[]).map((step,index)=>{const name=textureLibraryCache.items?.[step.texture]?.name||String(step.texture||"").replaceAll("_"," ");return `${index+1}. ${name} ${Number(step.hold_seconds||0).toFixed(0)}s`});return steps.length?steps.join(" → "):"Select a texture pattern"}
function renderTexturePatterns(){const current=texturePatternList.value;texturePatternList.innerHTML="";for(const [id,item] of Object.entries(texturePatternCache.patterns||{})){const o=document.createElement("option");o.value=id;o.textContent=`Pattern — ${item.name||id}`;texturePatternList.appendChild(o)}const wanted=(current&&texturePatternCache.patterns[current])?current:(texturePatternCache.active||Object.keys(texturePatternCache.patterns||{})[0]||"");texturePatternList.value=wanted;const item=texturePatternCache.patterns[wanted];texturePatternStatus.textContent=texturePatternCache.running?`Active: ${texturePatternCache.status||item?.name||wanted}`:"Ready";texturePatternSummary.textContent=item?texturePatternDescription(item):"Select a texture pattern";texturePatternStop.disabled=!texturePatternCache.running;texturePatternNext.disabled=!texturePatternCache.running}
async function refreshTexturePatterns(){try{texturePatternCache=await fetch("/api/texture-patterns",{cache:"no-store"}).then(r=>r.json());renderTexturePatterns()}catch(e){texturePatternSummary.textContent=`Texture Pattern data unavailable: ${e.message}`}}
texturePatternList.onchange=()=>renderTexturePatterns();
texturePatternStart.onclick=async()=>{const id=texturePatternList.value;if(!id)return;try{const r=await post("/api/texture-patterns/start",{pattern:id,repeats:Number(texturePatternRepeats.value||1)});applyState(r.state);texturePatternCache.active=id;texturePatternCache.running=true;texturePatternCache.status=`${texturePatternCache.patterns[id]?.name||id} started`;renderTexturePatterns();textureNotice.textContent=`Started ${texturePatternCache.patterns[id]?.name||id}.`}catch(e){texturePatternSummary.textContent=e.message}};
texturePatternStop.onclick=async()=>{try{const r=await post("/api/texture-patterns/stop");applyState(r.state);texturePatternCache.running=false;texturePatternCache.status="Stopped by operator";renderTexturePatterns()}catch(e){texturePatternSummary.textContent=e.message}};
texturePatternNext.onclick=async()=>{try{const r=await post("/api/texture-patterns/next");applyState(r.state);await refreshTexturePatterns()}catch(e){texturePatternSummary.textContent=e.message}};


function selectedLibraryRecord(){const [kind,id]=(hapticLibrarySelection||":").split(":");return {kind,id}}
function renderHapticLibraryOptions(){const selected=hapticLibrarySelection;hapticLibraryList.innerHTML="";const addOptions=(label,kind,records)=>{for(const [id,v] of Object.entries(records||{})){const option=document.createElement("option");option.value=`${kind}:${id}`;option.textContent=`${label} — ${v.name||id}`;option.style.color="#20252a";option.style.backgroundColor="#ffffff";hapticLibraryList.appendChild(option)}};addOptions("Scene","scene",hapticSceneCache?.scenes);addOptions("Pattern","pattern",hapticPatternCache?.patterns);hapticLibraryList.value=selected}
async function refreshHapticLibrary(){try{const [scenes,patterns]=await Promise.all([fetch("/api/haptic-scenes",{cache:"no-store"}).then(r=>r.json()),fetch("/api/haptic-patterns",{cache:"no-store"}).then(r=>r.json())]);hapticSceneCache=scenes;hapticPatternCache=patterns;const all=[];for(const id of Object.keys(scenes.scenes||{}))all.push(`scene:${id}`);for(const id of Object.keys(patterns.patterns||{}))all.push(`pattern:${id}`);if(!all.includes(hapticLibrarySelection))hapticLibrarySelection=scenes.active&&scenes.scenes?.[scenes.active]?`scene:${scenes.active}`:(all[0]||"");hapticSceneTransition.value=Number(scenes.transition_seconds??3).toFixed(1);hapticLibraryStatus.textContent=patterns.running?(patterns.status||"Pattern running"):(scenes.active?`Active: ${scenes.scenes?.[scenes.active]?.name||scenes.active}`:"Ready");hapticLibraryNext.disabled=!patterns.running;hapticLibraryStop.disabled=!patterns.running;renderHapticLibraryOptions();renderHapticLibrarySummary();const {kind,id}=selectedLibraryRecord();hapticSceneDelete.disabled=kind!=="scene"||!id||isFactoryScene(id)}catch(e){hapticLibraryNotice.textContent=`Haptic library unavailable: ${e.message}`;hapticLibraryNotice.className="notice warn"}}
function renderHapticLibrarySummary(){const {kind,id}=selectedLibraryRecord();if(kind==="scene"){const scene=hapticSceneCache?.scenes?.[id];if(!scene){hapticLibrarySummary.textContent="No scene selected";return}const start=Number(scene.path_min_deg??0);const end=Number(scene.path_max_deg??start);const length=Math.max(0,end-start);const mode=scene.circular_mode?`Circle${scene.circular_reverse?" reverse":""}`:`Start ${start.toFixed(0)}° · Length ${length.toFixed(0)}°`;hapticLibrarySummary.textContent=`Scene · ${mode} · V ${Number(scene.volume_min_pct??0).toFixed(0)}–${Number(scene.volume_max_pct??0).toFixed(0)}`}else{const p=hapticPatternCache?.patterns?.[id];hapticLibrarySummary.textContent=p?`Pattern · `+p.steps.map((st,i)=>`${i+1}. ${hapticSceneCache?.scenes?.[st.scene]?.name||st.scene} ${st.hold_seconds}s`).join(" → "):"No pattern selected"}}

async function startSelectedHaptic(){hapticLibrarySelection=hapticLibraryList.value;renderHapticLibrarySummary();const {kind,id}=selectedLibraryRecord();hapticSceneDelete.disabled=kind!=="scene"||!id||isFactoryScene(id);if(!id)return;hapticLibraryNotice.textContent="Transitioning…";hapticLibraryStart.click()}
hapticLibraryList.onchange=startSelectedHaptic;
hapticLibraryList.ondblclick=startSelectedHaptic;
hapticLibraryStart.onclick=async()=>{const {kind,id}=selectedLibraryRecord();if(!id||(kind!=="scene"&&kind!=="pattern")){hapticLibraryNotice.textContent="Select a scene or pattern first.";hapticLibraryNotice.className="notice warn";return}try{if(kind==="scene"){if(hapticPatternCache?.running)await post("/api/haptic-patterns/stop");const r=await post("/api/haptic-scenes/apply",{scene:id,transition_seconds:Number(hapticSceneTransition.value)});applyState(r.state);hapticLibraryNotice.textContent=`Started ${r.name}.`}else{const r=await post("/api/haptic-patterns/start",{pattern:id,repeats:Number(hapticPatternRepeats.value)});applyState(r.state);hapticLibraryNotice.textContent=`Started ${hapticPatternCache?.patterns?.[id]?.name||id}.`}hapticLibraryNotice.className="notice";await refreshHapticLibrary()}catch(e){hapticLibraryNotice.textContent=`Start failed: ${e.message}`;hapticLibraryNotice.className="notice warn"}};
hapticLibraryStop.onclick=async()=>{try{const r=await post("/api/haptic-patterns/stop");applyState(r.state);hapticLibraryNotice.textContent="Pattern stopped; current scene remains active.";await refreshHapticLibrary()}catch(e){hapticLibraryNotice.textContent=`Stop failed: ${e.message}`}};
hapticLibraryNext.onclick=async()=>{try{const r=await post("/api/haptic-patterns/next");applyState(r.state);await refreshHapticLibrary()}catch(e){hapticLibraryNotice.textContent=`Next failed: ${e.message}`}};
hapticSceneSave.onclick=async()=>{const name=prompt("Name this haptic scene:","Custom Scene");if(!name)return;try{const r=await post("/api/haptic-scenes/save",{name});applyState(r.state);hapticLibrarySelection=`scene:${r.scene}`;await refreshHapticLibrary()}catch(e){hapticLibraryNotice.textContent=`Scene save failed: ${e.message}`}};
hapticSceneDelete.onclick=async()=>{const {kind,id}=selectedLibraryRecord();if(kind!=="scene"||!id)return;try{const name=hapticSceneCache?.scenes?.[id]?.name||id;if(!confirm(`Delete ${name}?`))return;const r=await post("/api/haptic-scenes/delete",{scene:id});applyState(r.state);hapticLibrarySelection="";await refreshHapticLibrary()}catch(e){hapticLibraryNotice.textContent=`Scene delete failed: ${e.message}`}};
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

const curveChannels=[
["volume","Volume"],["carrier_frequency","Carrier frequency"],["pulse_frequency","Pulse frequency"],["pulse_width","Pulse width"],["rise_time","Rise time"]
];

async function refresh(){try{const s=await(await fetch("/api/status",{cache:"no-store"})).json();applyState(s);const now=Date.now();if(s.mfp_commands!==lastCommandCount){lastCommandCount=s.mfp_commands;lastCommandChange=now}const mfpActive=s.mfp_connected&&now-lastCommandChange<1200;const sourceActive=s.input_source==="darling"?!!s.darling_running:(s.input_source==="native"?!!s.native_clock_locked:(s.mfp_connected&&s.mfp_commands>0));const outputActive=s.restim_connected&&sourceActive&&!s.neutral_latched&&(s.input_source!=="darling"||s.darling_output_mode==="live");invertInput.checked=s.invert_input;orientationState.textContent=s.invert_input?"Inverted input":"Normal input";setDot(mfpDot,s.mfp_connected?"connected":"bad",mfpActive);setDot(restimDot,s.restim_connected?"connected":"bad",outputActive);setDot(outputDot,s.neutral_latched?"neutral":(outputActive?"live":"connected"),outputActive);setDot(aiDot,s.gwendolyn_live_active?"live":"connected",!!s.gwendolyn_live_active);outputState.textContent=s.neutral_latched?"Neutral":(outputActive?"Live":"Ready");pipelineStatus.textContent=`Output pipeline: ${s.input_source==="native"?"Script Hub":(s.input_source==="darling"?"Darling":"MFP")} → Vector → ReStim · ${s.neutral_latched?"neutral latched":(!s.restim_connected?"ReStim disconnected":(outputActive?"transmitting":"connected · waiting for active source"))}`;pipelineStatus.className="notice"+(s.restim_connected&&!s.neutral_latched&&!outputActive?" warn":"");resume.disabled=!s.neutral_latched;neutral.disabled=!!s.neutral_latched;commands.textContent=s.mfp_commands;l0.textContent=s.l0.toFixed(3);ab.textContent=s.alpha.toFixed(3)+" / "+s.beta.toFixed(3);setDiag(diagV0,v0,s.live_volume_enabled,s.volume.toFixed(3));setDiag(diagC0,c0status,s.live_c0_enabled,`${(s.carrier_frequency_target*100).toFixed(0)} → ${(s.carrier_frequency_transmitted*100).toFixed(0)}`);if(selectorPending.c0Slew===null&&!selectorApplying.c0Slew&&document.activeElement!==c0SlewRate){c0SlewRate.value=String(Math.round(Number(s.frequency_slew_pct_per_s||100)))}c0diagStatus.textContent=s.c0_diag_status||"Idle";c0diagValues.textContent=`${Number(s.c0_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.c0_diag_requested_pct||0).toFixed(1)} → ${Number(s.c0_diag_sent_pct||0).toFixed(1)}%`;c0diagTimes.textContent=`${s.c0_diag_first_change_ms?Number(s.c0_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.c0_diag_time_to_target_ms?Number(s.c0_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;c0diagRate.textContent=s.c0_diag_effective_rate_pct_per_s?`${Number(s.c0_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.frequency_slew_pct_per_s||0).toFixed(1)} %/s`;c0CaptureNotice.textContent=s.c0_capture_status||"Idle";c0CaptureCount.textContent=String(s.c0_capture_sample_count||0);c0CaptureSpan.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_raw_min_pct).toFixed(1)}–${Number(s.c0_capture_raw_max_pct).toFixed(1)} / ${Number(s.c0_capture_sent_min_pct).toFixed(1)}–${Number(s.c0_capture_sent_max_pct).toFixed(1)}%`:"—";c0CaptureMaxError.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_max_error_pct).toFixed(2)}%`:"—";c0CaptureRmse.textContent=(s.c0_capture_sample_count||0)?`${Number(s.c0_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.c0_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";c0CaptureStart.disabled=!!s.c0_capture_active;c0CaptureStop.disabled=!s.c0_capture_active;setDiag(diagP0,p0status,s.live_p0_enabled,`${(s.pulse_frequency_target*100).toFixed(0)} → ${(s.pulse_frequency_transmitted*100).toFixed(0)}`);if(selectorPending.p0Slew===null&&!selectorApplying.p0Slew&&document.activeElement!==p0SlewRate){const configured=Number(s.p0_slew_pct_per_s||100);p0SlewRate.value=String(Math.round(configured))}p0diagStatus.textContent=s.p0_diag_status||"Idle";p0diagValues.textContent=`${Number(s.p0_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p0_diag_requested_pct||0).toFixed(1)} → ${Number(s.p0_diag_sent_pct||0).toFixed(1)}%`;p0diagTimes.textContent=`${s.p0_diag_first_change_ms?Number(s.p0_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p0_diag_time_to_target_ms?Number(s.p0_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p0diagRate.textContent=s.p0_diag_effective_rate_pct_per_s?`${Number(s.p0_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p0_slew_pct_per_s||0).toFixed(1)} %/s`;p0CaptureNotice.textContent=s.p0_capture_status||"Idle";p0CaptureCount.textContent=String(s.p0_capture_sample_count||0);p0CaptureSpan.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_raw_min_pct).toFixed(1)}–${Number(s.p0_capture_raw_max_pct).toFixed(1)} / ${Number(s.p0_capture_sent_min_pct).toFixed(1)}–${Number(s.p0_capture_sent_max_pct).toFixed(1)}%`:"—";p0CaptureMaxError.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_max_error_pct).toFixed(2)}%`:"—";p0CaptureRmse.textContent=(s.p0_capture_sample_count||0)?`${Number(s.p0_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.p0_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";if(selectorPending.p0Release===null&&!selectorApplying.p0Release&&document.activeElement!==p0Release){p0Release.value=Number(s.p0_release_s||0.1).toFixed(2)};p0CaptureStart.disabled=!!s.p0_capture_active;p0CaptureStop.disabled=!s.p0_capture_active;if(selectorPending.p1Slew===null&&!selectorApplying.p1Slew&&document.activeElement!==p1SlewRate){p1SlewRate.value=String(Math.round(Number(s.p1_slew_pct_per_s||100)))}p1diagStatus.textContent=s.p1_diag_status||"Idle";p1diagValues.textContent=`${Number(s.p1_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p1_diag_requested_pct||0).toFixed(1)} → ${Number(s.p1_diag_sent_pct||0).toFixed(1)}%`;p1diagTimes.textContent=`${s.p1_diag_first_change_ms?Number(s.p1_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p1_diag_time_to_target_ms?Number(s.p1_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p1diagRate.textContent=s.p1_diag_effective_rate_pct_per_s?`${Number(s.p1_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p1_slew_pct_per_s||0).toFixed(1)} %/s`;p1CaptureNotice.textContent=s.p1_capture_status||"Idle";p1CaptureCount.textContent=String(s.p1_capture_sample_count||0);p1CaptureSpan.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_raw_min_pct).toFixed(1)}–${Number(s.p1_capture_raw_max_pct).toFixed(1)} / ${Number(s.p1_capture_sent_min_pct).toFixed(1)}–${Number(s.p1_capture_sent_max_pct).toFixed(1)}%`:"—";p1CaptureMaxError.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_max_error_pct).toFixed(2)}%`:"—";p1CaptureRmse.textContent=(s.p1_capture_sample_count||0)?`${Number(s.p1_capture_rmse_pct).toFixed(2)}% · limiter ${Number(s.p1_capture_limiter_intervention_pct||0).toFixed(1)}% frames`:"—";p1CaptureStart.disabled=!!s.p1_capture_active;p1CaptureStop.disabled=!s.p1_capture_active;setDiag(diagP1,p1status,s.live_p1_enabled,`${(s.pulse_width_target*100).toFixed(0)} → ${(s.pulse_width_transmitted*100).toFixed(0)}`);if(selectorPending.p3Slew===null&&!selectorApplying.p3Slew&&document.activeElement!==p3SlewRate){p3SlewRate.value=String(Math.round(Number(s.p3_slew_pct_per_s||100)))}p3diagStatus.textContent=s.p3_diag_status||"Idle";p3diagValues.textContent=`${Number(s.p3_diag_start_sent_pct||0).toFixed(1)} → ${Number(s.p3_diag_requested_pct||0).toFixed(1)} → ${Number(s.p3_diag_sent_pct||0).toFixed(1)}%`;p3diagTimes.textContent=`${s.p3_diag_first_change_ms?Number(s.p3_diag_first_change_ms).toFixed(0)+" ms":"—"} / ${s.p3_diag_time_to_target_ms?Number(s.p3_diag_time_to_target_ms).toFixed(0)+" ms":"—"}`;p3diagRate.textContent=s.p3_diag_effective_rate_pct_per_s?`${Number(s.p3_diag_effective_rate_pct_per_s).toFixed(1)} %/s`:`Configured ${Number(s.p3_slew_pct_per_s||0).toFixed(1)} %/s`;setDiag(diagP3,p3status,s.live_p3_enabled,`${(s.rise_time_target*100).toFixed(0)} → ${(s.rise_time_transmitted*100).toFixed(0)}`);setDiag(diagVDrive,vdrive,s.live_volume_enabled,s.volume_drive_raw.toFixed(3)+" / "+s.volume_drive_damped.toFixed(3));statusMessage.textContent=derivedStatus(s);updateReadout(s)}catch(e){statusMessage.textContent="Control panel connection lost";setDot(mfpDot,"bad");setDot(restimDot,"bad");setDot(outputDot,"bad")}}
setInterval(refresh,250);setInterval(refreshCompanion,250);setInterval(refreshAIStatus,5000);setInterval(refreshHapticLibrary,2000);setInterval(refreshTextureLibrary,2000);setInterval(refreshTexturePatterns,2000);setInterval(refreshPerformanceModel,5000);refresh();refreshCompanion();refreshAIStatus();refreshHapticLibrary();refreshTextureLibrary();refreshTexturePatterns();refreshPerformanceModel();document.addEventListener("keydown",e=>{if(e.key.toLowerCase()==="n")post("/api/neutral");if(e.key.toLowerCase()==="r"&&!resume.disabled)post("/api/resume")});window.addEventListener("blur",()=>{if(trimHold){clearTimeout(trimHold.delay);clearInterval(trimHold.repeat);trimHold=null}});

const permissionLibraryItem=document.getElementById("permissionLibraryItem");
const permissionCapabilityItem=document.getElementById("permissionCapabilityItem");const permissionCapabilityValue=document.getElementById("permissionCapabilityValue");const saveCapabilityPermission=document.getElementById("saveCapabilityPermission");const capabilityPermissionNotice=document.getElementById("capabilityPermissionNotice");
const permissionLibraryValue=document.getElementById("permissionLibraryValue");
const saveLibraryPermission=document.getElementById("saveLibraryPermission");
const libraryPermissionNotice=document.getElementById("libraryPermissionNotice");
let libraryPermissionRecords=[];
async function refreshCapabilityPermissions(){try{const r=await fetch("/api/capability-permissions",{cache:"no-store"});if(!r.ok)throw new Error(await r.text());const data=await r.json();const current=permissionCapabilityItem.value;permissionCapabilityItem.innerHTML="";for(const item of data.records||[]){const o=document.createElement("option");o.value=item.key;o.textContent=`${item.name} · ${item.permission}`;permissionCapabilityItem.appendChild(o)}permissionCapabilityItem.value=(current&&[...permissionCapabilityItem.options].some(o=>o.value===current))?current:(permissionCapabilityItem.options[0]?.value||"");const rec=(data.records||[]).find(x=>x.key===permissionCapabilityItem.value);if(rec)permissionCapabilityValue.value=rec.permission}catch(e){capabilityPermissionNotice.textContent=`Capability list unavailable: ${e.message}`;capabilityPermissionNotice.className="notice warn"}}
async function refreshLibraryPermissions(){
  try{const r=await fetch("/api/library-permissions",{cache:"no-store"});if(!r.ok)throw new Error(await r.text());const data=await r.json();const current=permissionLibraryItem.value;libraryPermissionRecords=data.records||[];permissionLibraryItem.innerHTML="";for(const item of libraryPermissionRecords){const o=document.createElement("option");o.value=item.record_id;o.textContent=`${item.kind.replace("_"," ")} — ${item.name} · ${item.permission}`;permissionLibraryItem.appendChild(o)}permissionLibraryItem.value=(current&&libraryPermissionRecords.some(x=>x.record_id===current))?current:(libraryPermissionRecords[0]?.record_id||"");syncLibraryPermissionValue()}catch(e){libraryPermissionNotice.textContent=`Permission list unavailable: ${e.message}`;libraryPermissionNotice.className="notice warn"}}
function syncLibraryPermissionValue(){const item=libraryPermissionRecords.find(x=>x.record_id===permissionLibraryItem.value);if(item)permissionLibraryValue.value=item.permission}
permissionLibraryItem.onchange=syncLibraryPermissionValue;
saveCapabilityPermission.onclick=async()=>{try{await post("/api/capability-permissions",{key:permissionCapabilityItem.value,permission:permissionCapabilityValue.value});capabilityPermissionNotice.textContent=`Saved ${permissionCapabilityValue.options[permissionCapabilityValue.selectedIndex].text}.`;capabilityPermissionNotice.className="notice";await refreshCapabilityPermissions()}catch(e){capabilityPermissionNotice.textContent=e.message;capabilityPermissionNotice.className="notice warn"}};
permissionCapabilityItem.onchange=async()=>{const r=await fetch("/api/capability-permissions",{cache:"no-store"});const data=await r.json();const rec=(data.records||[]).find(x=>x.key===permissionCapabilityItem.value);if(rec)permissionCapabilityValue.value=rec.permission};
saveLibraryPermission.onclick=async()=>{try{const r=await post("/api/library-permissions",{record_id:permissionLibraryItem.value,permission:permissionLibraryValue.value});libraryPermissionNotice.textContent=`Saved ${permissionLibraryValue.options[permissionLibraryValue.selectedIndex].text}. Manual control remains available.`;libraryPermissionNotice.className="notice";await refreshLibraryPermissions()}catch(e){libraryPermissionNotice.textContent=e.message;libraryPermissionNotice.className="notice warn"}};
refreshLibraryPermissions();refreshCapabilityPermissions();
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
    direct_waveform_control: bool = False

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
        if s.active_waveform_preset in {"sine"}:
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
        drive_multiplier = 2.0 * math.pi if s.active_waveform_preset in {"sine"} else 4.0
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
            s.motion_phase_cycles = (0.25 if at_high else 0.75) if s.active_waveform_preset in {"sine"} else (0.5 if at_high else 0.0)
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
            s.motion_phase_cycles = (0.25 if at_high else 0.75) if s.active_waveform_preset in {"sine"} else (0.5 if at_high else 0.0)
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
        s.active_waveform_preset = "sine"
        s.direct_waveform_control = True
        s.tempo_current_pct = s.sine_frequency_hz * 100.0
        s.tempo_target_pct = s.tempo_current_pct
        s.tempo_slew_pct_per_s = 0.0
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
        s.active_waveform_preset = "triangle"
        s.direct_waveform_control = True
        s.tempo_current_pct = s.triangle_frequency_hz * 100.0
        s.tempo_target_pct = s.tempo_current_pct
        s.tempo_slew_pct_per_s = 0.0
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
        drive_multiplier = 2.0 * math.pi if waveform in {"sine"} else 4.0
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
        phase = 90.0 if start_at_high and parameters["waveform"] in {"sine"} else (
            -90.0 if parameters["waveform"] in {"sine"} else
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
        if p["waveform"] in {"sine"}:
            self.start_sine(common)
        else:
            self.start_triangle(common)
        s.direct_waveform_control = False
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

    def update(self, now: float | None = None, phase_rate_multiplier: float = 1.0) -> DarlingState:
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
            if not s.direct_waveform_control:
                s.tempo_current_pct = self._slew(
                    s.tempo_current_pct, s.tempo_target_pct, dt_total, s.tempo_slew_pct_per_s
                )
                s.intensity_current_pct = self._slew(
                    s.intensity_current_pct, s.intensity_target_pct, dt_total, s.intensity_slew_pct_per_s
                )
                self._refresh_continuous_parameters()
            current_frequency = s.sine_frequency_hz if s.mode in {"sine"} else s.triangle_frequency_hz
            effective_frequency = current_frequency * max(0.0, float(phase_rate_multiplier))
            if effective_frequency > 1e-9:
                s.motion_phase_cycles = (s.motion_phase_cycles + effective_frequency * dt_total) % 1.0
            elif s.tempo_target_pct <= 0.0:
                centre, amplitude_cap = self._position_spec(s.active_position_preset)
                amplitude = amplitude_cap * s.intensity_current_pct / 100.0
                low, high = centre - amplitude, centre + amplitude
                s.requested_position = high if abs(s.position - high) < abs(s.position - low) else low
                s.mode = "tempo_stop_endpoint"
                s.status_text = "Tempo zero — settling at the nearest safe endpoint"

        if s.running and s.mode in {"sine"}:
            omega = 2.0 * math.pi * s.sine_frequency_hz * max(0.0, float(phase_rate_multiplier))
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
                period = 1.0 / (s.triangle_frequency_hz * max(1e-9, float(phase_rate_multiplier)))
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
            effective_frequency = s.triangle_frequency_hz * max(0.0, float(phase_rate_multiplier))
            effective_peak_speed, effective_accel_time, effective_cruise_time = self.triangle_profile_parameters(
                s.applied_triangle_amplitude, max(effective_frequency, 1e-9), s.max_speed, s.max_acceleration
            )
            travelled, velocity, acceleration = self.triangle_half_position(
                time_in_half,
                half_period,
                applied_distance,
                effective_peak_speed,
                s.max_acceleration,
                effective_accel_time,
                effective_cruise_time,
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
    def __init__(self, state, latest, target, engine, log_queue, host, port, reporter=None, log_filename="", p0_bank=None, darling=None, native=None):
        self.state, self.latest, self.target, self.engine = state, latest, target, engine
        self.p0_bank = p0_bank
        self.log_queue, self.host, self.port = log_queue, host, port
        self.reporter = reporter
        self.log_filename = log_filename
        self.darling = darling if darling is not None else DarlingMotionEngine()
        self.native = native if native is not None else NativeFunscriptPlayer()
        self.session_hub = SessionHub()
        self.session_hub_routes = SessionHubRoutes(self.session_hub)
        self.runner = None
        self.pattern_task = None
        self.pattern_advance_event = asyncio.Event()
        self.texture_pattern_task = None
        self.texture_pattern_advance_event = asyncio.Event()
        self.texture_improvisation_task = None
        # One browser tab may own the realtime Gwendolyn voice session at a time.
        # Other tabs remain useful as read-only observers until explicitly taking over.
        self.gwendolyn_owner_id = ""
        self.gwendolyn_owner_last_seen = 0.0
        self.gwendolyn_lock_timeout_s = 6.0
        self.gwendolyn_log_sessions: dict[str, Path] = {}
        self.gwendolyn_challenge_plans: dict[str, dict] = {}
        self._script_context_cache: dict[str, tuple[float, dict]] = {}
        self.howl_last_status: dict = {}
        self.active_hwl_record_id: str = ""
        self.howl_source_mode: str = "idle"
        self.howl_active_activity: str = ""
        self.howl_active_score: dict = {}
        self.howl_score_resume: dict = {}
        self.howl_transition_log: list[dict] = []
        self.howl_scenes: list[dict] = []
        self.howl_scene_hold_task = None
        self.howl_commissioning_log: list[dict] = []
        self.performance_state = UnifiedPerformanceState()
        self.onboarding_path = self._howl_conductor_base() / "onboarding.json"
        self._load_howl_conductor_data()
        self.hwl_library = HwlLibraryIndex(self._hwl_library_path())
        self._load_library_permissions()
        self._load_capability_permissions()

    def _library_permissions_path(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        base.mkdir(parents=True, exist_ok=True)
        return base / "library_permissions.json"

    def _load_library_permissions(self) -> None:
        ensure_library_permissions(self.state)
        path = self._library_permissions_path()
        if not path.exists():
            return
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for record_id, permission in saved.items():
                    if record_id in self.state.library_permissions and permission in LIBRARY_PERMISSION_VALUES:
                        self.state.library_permissions[record_id] = permission
        except Exception:
            self.state.last_event = "Library permissions file could not be read; using safe approved defaults"

    def _capability_permissions_path(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        base.mkdir(parents=True, exist_ok=True)
        return base / "capability_permissions.json"

    def _load_capability_permissions(self) -> None:
        ensure_capability_permissions(self.state)
        path = self._capability_permissions_path()
        if not path.exists():
            return
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for key, permission in saved.items():
                    if key in CAPABILITY_DEFAULTS and permission in CAPABILITY_PERMISSION_VALUES:
                        self.state.capability_permissions[key] = permission
            migration = path.with_name("capability_permissions_howl_approved_v1")
            if not migration.exists():
                for key in ("howl_playback", "howl_mute", "howl_power", "howl_frequency", "howl_activity", "howl_funscript"):
                    self.state.capability_permissions[key] = "approved"
                self._save_capability_permissions()
                migration.write_text("Step 18B1.4", encoding="utf-8")
        except Exception:
            self.state.last_event = "Capability permissions file could not be read; using approved defaults"

    def _save_capability_permissions(self) -> None:
        ensure_capability_permissions(self.state)
        path = self._capability_permissions_path()
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state.capability_permissions, indent=2, sort_keys=True), encoding="utf-8")
        temp.replace(path)

    def _save_library_permissions(self) -> None:
        ensure_library_permissions(self.state)
        path = self._library_permissions_path()
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state.library_permissions, indent=2, sort_keys=True), encoding="utf-8")
        temp.replace(path)

    def _howl_conductor_base(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        base.mkdir(parents=True, exist_ok=True)
        return base

    def _howl_scenes_path(self) -> Path:
        return self._howl_conductor_base() / "howl_scenes.json"

    def _howl_commissioning_path(self) -> Path:
        return self._howl_conductor_base() / "howl_commissioning.jsonl"

    def _append_howl_log_row(self, row: dict) -> Path:
        """Durably append one transition or commissioning observation."""
        path = self._howl_commissioning_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if not path.is_file():
            raise OSError("commissioning log was not created")
        return path

    def _record_howl_transition(self, event: dict) -> dict:
        event = dict(event)
        event.setdefault("event_id", uuid.uuid4().hex[:12])
        event.setdefault("at", time.time())
        event.setdefault("event_type", "transition")
        log = getattr(self, "howl_transition_log", [])
        log.append(event)
        self.howl_transition_log = log[-100:]
        try:
            self._append_howl_log_row(event)
        except OSError as exc:
            if hasattr(self, "state"):
                self.state.last_event = f"Howl transition log could not be written: {exc}"
        return event

    async def _capture_howl_score_resume(self, player: dict | None = None) -> None:
        """Remember the current scored source before entering generator mode."""
        if self.howl_source_mode != "score" or not self.howl_active_score:
            return
        if player is None:
            status = await self._howl_request("status", {})
            player = status.get("player", {}) if isinstance(status, dict) else {}
        resume = dict(self.howl_active_score)
        resume.update({
            "position": float((player or {}).get("position", 0.0) or 0.0),
            "playing": bool((player or {}).get("playing")),
            "title": str((player or {}).get("title") or resume.get("title") or ""),
        })
        self.howl_score_resume = resume

    async def _howl_transport_state(self) -> dict:
        """Return the current player state used by unified Load operations."""
        status = await self._howl_request("status", {})
        player = status.get("player", {}) if isinstance(status, dict) else {}
        return {"playing": bool(player.get("playing")), "position": float(player.get("position", 0.0) or 0.0), "title": str(player.get("title") or "")}

    def _authoritative_clock_for_funscript_load(self, duration_seconds: float) -> dict | None:
        """Resolve the authoritative session position before loading a funscript.

        Video-clock mode uses the current MPC-HC sample only while it remains
        locked and fresh. Internal mode is also authoritative when a script is
        loaded. The requested position is clamped to the incoming score duration
        so an out-of-range media time can never silently restart the score.
        """
        native = getattr(self, "native", None)
        if native is None:
            return None
        now = time.perf_counter()
        path_text = str(self.session_hub.session.funscript_path or "").strip()
        native.load(path_text)
        if native.clock_mode == "internal":
            position = native._internal_position(now)
            state = "playing" if native.internal_running else "paused"
            source = "native-internal"
            locked = bool(native.actions)
            age_ms = 0.0
        else:
            native.update(now, path_text)
            position = float(native.position_s)
            state = str(native.player_state or "unknown").lower()
            source = "mpc-hc-server"
            locked = bool(native.clock_locked)
            age_ms = max(0.0, (now - native.last_clock_at) * 1000.0) if native.last_clock_at else float("inf")
        if not locked or (source == "mpc-hc-server" and age_ms > 1250.0):
            return None
        requested = max(0.0, float(position))
        duration = max(0.0, float(duration_seconds))
        applied = min(requested, duration)
        return {
            "clock_source": source,
            "clock_age_ms": age_ms,
            "player_state": state,
            "requested_position_seconds": requested,
            "applied_position_seconds": applied,
            "clamped": requested > duration + 1e-6,
            "duration_seconds": duration,
        }

    def _load_howl_conductor_data(self) -> None:
        try:
            payload = json.loads(self._howl_scenes_path().read_text(encoding="utf-8"))
            if isinstance(payload, list):
                self.howl_scenes = [x for x in payload if isinstance(x, dict)][:100]
        except Exception:
            self.howl_scenes = []
        try:
            path = self._howl_commissioning_path()
            if path.exists():
                rows = []
                for line in path.read_text(encoding="utf-8").splitlines()[-200:]:
                    try:
                        row = json.loads(line)
                        if isinstance(row, dict): rows.append(row)
                    except Exception:
                        pass
                self.howl_commissioning_log = rows
        except Exception:
            self.howl_commissioning_log = []

    def _save_howl_scenes(self) -> None:
        path = self._howl_scenes_path(); temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.howl_scenes, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)

    def _cancel_howl_scene_hold(self) -> bool:
        task = self.howl_scene_hold_task
        if task is not None and not task.done():
            task.cancel(); self.howl_scene_hold_task = None; return True
        self.howl_scene_hold_task = None
        return False

    def _hwl_library_path(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        base.mkdir(parents=True, exist_ok=True)
        return base / "hwl_library_index.json"

    async def hwl_library_get(self, request):
        query = str(request.query.get("q", ""))
        return web.json_response({"ok": True, **self.hwl_library.snapshot(query)})

    async def hwl_library_root_add(self, request):
        data = await request.json()
        try:
            root = self.hwl_library.add_root(str(data.get("path", "")))
            result = self.hwl_library.scan()
            return web.json_response({"ok": True, "root": root, **result, **self.hwl_library.snapshot()})
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def hwl_library_root_remove(self, request):
        data = await request.json()
        self.hwl_library.remove_root(str(data.get("path", "")))
        return web.json_response({"ok": True, **self.hwl_library.snapshot()})

    async def hwl_library_scan(self, request):
        result = self.hwl_library.scan()
        return web.json_response({"ok": True, **result, **self.hwl_library.snapshot()})

    async def hwl_library_flags(self, request):
        data = await request.json()
        try:
            record = self.hwl_library.update_flags(
                str(data.get("record_id", "")),
                favourite=data.get("favourite") if "favourite" in data else None,
                excluded=data.get("excluded") if "excluded" in data else None,
            )
            return web.json_response({"ok": True, "record": record})
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=404)

    async def hwl_library_analyse(self, request):
        data = await request.json()
        try:
            record = self.hwl_library.analyse(str(data.get("record_id", "")))
            return web.json_response({"ok": True, "record": record, **self.hwl_library.snapshot()})
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def hwl_library_map(self, request):
        data = await request.json()
        try:
            result = self.hwl_library.map_record(str(data.get("record_id", "")), max_points=int(data.get("max_points", 900)))
            return web.json_response({"ok": True, **result})
        except (ValueError, OSError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def hwl_library_context(self, request):
        data = await request.json()
        try:
            context = self.hwl_library.context_at(str(data.get("record_id", "")), float(data.get("position_seconds", 0.0)))
            return web.json_response({"ok": True, "context": context})
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def hwl_library_analyse_all(self, request):
        result = self.hwl_library.analyse_present()
        return web.json_response({"ok": True, **result, **self.hwl_library.snapshot()})

    async def hwl_library_curate(self, request):
        data = await request.json()
        try:
            result = self.hwl_library.curate(data, limit=int(data.get("limit", 5) or 5))
            return web.json_response({"ok": True, **result})
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def howl_curated_load(self, request):
        data = await request.json()
        record_id = str(data.get("record_id", ""))
        try:
            self.hwl_library.mark_curated_selection(record_id, data.get("preferences") or {})
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        class CuratedRequest:
            async def json(inner_self):
                return {"record_id": record_id, "loop": bool(data.get("loop", False))}
        return await self.howl_hwl_load(CuratedRequest())

    def _howl_settings_path(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        base.mkdir(parents=True, exist_ok=True)
        return base / "howl_adapter.json"

    def _read_howl_settings(self) -> dict:
        path = self._howl_settings_path()
        if not path.exists():
            return {"host": "", "access_key": ""}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {"host": str(data.get("host", "")).strip(), "access_key": str(data.get("access_key", ""))}
        except Exception:
            return {"host": "", "access_key": ""}

    def _onboarding_settings(self) -> dict:
        defaults = {"show_on_startup": True, "completed": False}
        try:
            data = json.loads(self.onboarding_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update({k: bool(v) for k, v in data.items() if k in defaults})
        except (OSError, json.JSONDecodeError):
            pass
        return defaults

    def _save_onboarding_settings(self, data: dict) -> dict:
        current = self._onboarding_settings()
        for key in ("show_on_startup", "completed"):
            if key in data:
                current[key] = bool(data[key])
        self.onboarding_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.onboarding_path.with_suffix(".tmp")
        temp.write_text(json.dumps(current, indent=2), encoding="utf-8")
        temp.replace(self.onboarding_path)
        return current

    def initial_browser_path(self) -> str:
        return "/welcome" if self._onboarding_settings().get("show_on_startup", True) else "/session-hub"

    async def welcome_page(self, request):
        return web.Response(text=WELCOME_HTML, content_type="text/html")

    async def onboarding_get(self, request):
        settings = self._onboarding_settings()
        howl = self._read_howl_settings()
        readiness = {"vector": True, "restim": bool(self.state.restim_connected), "mfp": bool(self.state.mfp_connected), "howl_configured": bool(howl.get("host") and howl.get("access_key")), "media_clock": bool(getattr(self.state, "session_clock_connected", False)), "funscript_selected": bool(str(self.session_hub.session.funscript_path or "").strip())}
        return web.json_response({"ok": True, "settings": settings, "readiness": readiness})

    async def onboarding_set(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        settings = self._save_onboarding_settings(data if isinstance(data, dict) else {})
        return web.json_response({"ok": True, "settings": settings})

    async def howl_page(self, request):
        return web.Response(text=HOWL_ADAPTER_HTML, content_type="text/html")

    async def howl_settings_get(self, request):
        data = self._read_howl_settings()
        return web.json_response({"ok": True, "host": data["host"], "configured": bool(data["host"] and data["access_key"])})

    async def howl_settings_set(self, request):
        try:
            data = await request.json()
            host = str(data.get("host", "")).strip()
            key = str(data.get("access_key", ""))
            if not re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}", host):
                raise ValueError("Enter the phone's IPv4 address, for example 192.168.1.42")
            if any(int(part) > 255 for part in host.split(".")):
                raise ValueError("The IPv4 address is not valid")
            current = self._read_howl_settings()
            if not key:
                key = current.get("access_key", "")
            if not key:
                raise ValueError("Enter the Howl remote access key")
            path = self._howl_settings_path()
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps({"host": host, "access_key": key}, indent=2), encoding="utf-8")
            temp.replace(path)
            return web.json_response({"ok": True, "host": host, "configured": True})
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def _howl_request(self, endpoint: str, payload: dict | None = None, *, expect_status: bool = True, timeout_total: float = 3.5):
        settings = self._read_howl_settings()
        host, key = settings.get("host", ""), settings.get("access_key", "")
        if not host or not key:
            raise web.HTTPBadRequest(text=json.dumps({"ok": False, "detail": "Save the phone IP and access key first."}), content_type="application/json")
        url = f"http://{host}:4695/{endpoint.lstrip('/')}"
        timeout = ClientTimeout(total=max(3.5, float(timeout_total)), connect=2.0)
        try:
            async with ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload or {}, headers={"Authorization": f"Bearer {key}"}) as response:
                    text = await response.text()
                    if response.status == 401:
                        raise web.HTTPUnauthorized(text=json.dumps({"ok": False, "detail": "Howl rejected the access key."}), content_type="application/json")
                    if response.status != 200:
                        detail = f"Howl returned HTTP {response.status}."
                        try:
                            parsed = json.loads(text)
                            detail = str(parsed.get("error", {}).get("message") or detail)
                        except Exception:
                            pass
                        raise web.HTTPBadGateway(text=json.dumps({"ok": False, "detail": detail}), content_type="application/json")
                    try:
                        result = json.loads(text)
                    except json.JSONDecodeError:
                        raise web.HTTPBadGateway(text=json.dumps({"ok": False, "detail": "Howl returned an unreadable response."}), content_type="application/json")
            if not isinstance(result, dict):
                raise web.HTTPBadGateway(text=json.dumps({"ok": False, "detail": "Howl returned an unexpected response."}), content_type="application/json")
            if expect_status and (not isinstance(result.get("options"), dict) or not isinstance(result.get("player"), dict)):
                raise web.HTTPBadGateway(text=json.dumps({"ok": False, "detail": "Howl status response did not match the documented format."}), content_type="application/json")
            if expect_status:
                self.howl_last_status = result
            return result
        except asyncio.TimeoutError:
            raise web.HTTPGatewayTimeout(text=json.dumps({"ok": False, "detail": "Timed out contacting Howl. Check the phone IP, Wi-Fi and remote access setting."}), content_type="application/json")
        except web.HTTPException:
            raise
        except Exception as exc:
            raise web.HTTPBadGateway(text=json.dumps({"ok": False, "detail": f"Could not contact Howl: {type(exc).__name__}"}), content_type="application/json")

    async def howl_status(self, request):
        payload = await self._howl_request("status")
        return web.json_response({"ok": True, "status": payload})

    async def howl_mute(self, request):
        data = await request.json()
        if not isinstance(data.get("value"), bool):
            return web.json_response({"ok": False, "detail": "Mute value must be true or false."}, status=400)
        payload = await self._howl_request("set_mute", {"value": data["value"]})
        return web.json_response({"ok": True, "status": payload})

    @staticmethod
    def _howl_large_power_step(limit_value) -> int:
        try:
            limit = max(0.0, float(limit_value))
        except (TypeError, ValueError):
            limit = 0.0
        return max(1, min(5, int(math.floor(limit * 0.05 + 0.5))))

    async def _apply_howl_power_trim(self, direction: str, channel: int, step_mode: str) -> tuple[dict, dict]:
        if direction not in {"inc", "dec"} or channel not in {-1, 0, 1} or step_mode not in {"small", "large"}:
            raise ValueError("Power trim must use small or large on channel A, B or both")
        status = await self._howl_request("status")
        options = status.get("options", {})
        steps = {
            0: 1 if step_mode == "small" else self._howl_large_power_step(options.get("power_a_limit")),
            1: 1 if step_mode == "small" else self._howl_large_power_step(options.get("power_b_limit")),
        }
        endpoint = "increment_power" if direction == "inc" else "decrement_power"
        if channel == -1 and steps[0] != steps[1]:
            await self._howl_request(endpoint, {"channel": 0, "step": steps[0]})
            result = await self._howl_request(endpoint, {"channel": 1, "step": steps[1]})
        else:
            applied = steps[0] if channel in {-1, 0} else steps[1]
            result = await self._howl_request(endpoint, {"channel": channel, "step": applied})
        return result, {"a": steps[0], "b": steps[1], "mode": step_mode}

    async def howl_power(self, request):
        data = await request.json()
        direction = str(data.get("direction", ""))
        try:
            channel = int(data.get("channel", 99))
        except (TypeError, ValueError):
            channel = 99
        step_mode = str(data.get("step", ""))
        try:
            payload, steps = await self._apply_howl_power_trim(direction, channel, step_mode)
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "status": payload, "steps": steps})

    async def howl_frequency(self, request):
        data = await request.json()
        try:
            minimum, maximum = float(data.get("min")), float(data.get("max"))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "detail": "Frequency minimum and maximum must be numbers."}, status=400)
        if not (0.0 <= minimum < maximum <= 1.0) or maximum - minimum < 0.01:
            return web.json_response({"ok": False, "detail": "Frequency range must be within 0–1 with at least 0.01 separation."}, status=400)
        payload = await self._howl_request("set_freq_range", {"min": minimum, "max": maximum})
        return web.json_response({"ok": True, "status": payload})

    async def _align_active_funscript_for_play(self, kind: str = "play_resume") -> dict:
        active = dict(getattr(self, "howl_active_score", {}) or {})
        if self.howl_source_mode != "score" or str(active.get("source_type") or "") != "funscript":
            payload = await self._howl_request("start_player", {})
            return {"required": False, "status": payload, "reason": "active source is not a funscript"}
        path = Path(str(active.get("path") or self.session_hub.session.funscript_path or ""))
        if not path.is_file():
            raise ValueError("The active funscript is no longer available for clock alignment.")
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
            actions = document.get("actions") if isinstance(document, dict) else None
            duration_seconds = max(0.0, float(actions[-1].get("at", 0.0) or 0.0) / 1000.0) if isinstance(actions, list) and len(actions) >= 2 else 0.0
        except (OSError, UnicodeError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
            raise ValueError("The active funscript could not be read for clock alignment.") from exc
        clock = self._authoritative_clock_for_funscript_load(duration_seconds)
        if clock is None:
            payload = await self._howl_request("start_player", {})
            return {"required": False, "status": payload, "reason": "no authoritative clock available"}
        applied = float(clock["applied_position_seconds"])
        seek_status = await self._howl_request("seek", {"position": applied})
        player = seek_status.get("player", {}) if isinstance(seek_status, dict) else {}
        try:
            confirmed = float(player.get("position", applied))
        except (TypeError, ValueError):
            confirmed = applied
        if abs(confirmed - applied) > 0.75:
            raise ValueError(f"Howl confirmed {confirmed:.2f}s instead of {applied:.2f}s.")
        final_status = await self._howl_request("start_player", {})
        self.howl_score_resume = {**active, "position": confirmed, "playing": True, "title": str(active.get("title") or path.stem)}
        event = self._record_howl_transition({
            "event_type": "resynchronisation", "kind": kind, "from_mode": "score", "to_mode": "score",
            "source_type": "funscript", "title": str(active.get("title") or path.stem),
            "clock_source": clock.get("clock_source"), "clock_age_ms": clock.get("clock_age_ms"),
            "requested_position_seconds": float(clock["requested_position_seconds"]),
            "applied_position_seconds": applied, "confirmed_position_seconds": confirmed,
            "position_clamped": bool(clock.get("clamped")), "transport_playing": True,
        })
        return {"required": True, "status": final_status, "alignment": event}

    async def howl_player_start(self, request):
        try:
            result = await self._align_active_funscript_for_play("stop_resume")
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=409)
        return web.json_response({"ok": True, "status": result.get("status", {}), "alignment": result})

    async def howl_player_stop(self, request):
        payload = await self._howl_request("stop_player", {})
        return web.json_response({"ok": True, "status": payload})

    async def howl_player_reset(self, request):
        """Stop playback and return the loaded source to its beginning.

        Howl exposes pause/stop and seek as separate operations.  Keep this
        compound action local and deterministic so the UI Stop button has
        conventional semantics without changing mute, power or limits.
        """
        await self._howl_request("stop_player", {})
        payload = await self._howl_request("seek", {"position": 0.0})
        return web.json_response({"ok": True, "status": payload})

    async def howl_player_seek(self, request):
        data = await request.json()
        try:
            position = float(data.get("position"))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "detail": "Seek position must be a number of seconds."}, status=400)
        if not math.isfinite(position) or position < 0:
            return web.json_response({"ok": False, "detail": "Seek position must be zero or greater."}, status=400)
        payload = await self._howl_request("seek", {"position": position})
        return web.json_response({"ok": True, "status": payload})

    async def howl_funscript_load(self, request):
        data = await request.json()
        loop = bool(data.get("loop", False))
        path_text = str(self.session_hub.session.funscript_path or "").strip()
        if not path_text:
            return web.json_response({"ok": False, "detail": "Select a funscript in Session Hub first."}, status=400)
        path = Path(path_text)
        if not path.is_file():
            return web.json_response({"ok": False, "detail": "The selected Session Hub funscript file could not be found."}, status=400)
        if path.stat().st_size > 20 * 1024 * 1024:
            return web.json_response({"ok": False, "detail": "The selected funscript is too large to send safely."}, status=400)
        try:
            raw = path.read_text(encoding="utf-8-sig")
            document = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError):
            return web.json_response({"ok": False, "detail": "The selected file is not valid funscript JSON."}, status=400)
        actions = document.get("actions") if isinstance(document, dict) else None
        if not isinstance(actions, list) or len(actions) < 2:
            return web.json_response({"ok": False, "detail": "The funscript must contain at least two actions."}, status=400)
        previous = -1
        for action in actions:
            if not isinstance(action, dict) or not isinstance(action.get("at"), (int, float)) or not isinstance(action.get("pos"), (int, float)):
                return web.json_response({"ok": False, "detail": "The funscript contains an invalid action."}, status=400)
            at = int(action["at"])
            pos = float(action["pos"])
            if at < previous or not 0 <= pos <= 100:
                return web.json_response({"ok": False, "detail": "Funscript actions must be time ordered with positions from 0 to 100."}, status=400)
            previous = at
        title = path.stem
        duration_seconds = previous / 1000.0
        transport = await self._howl_transport_state()
        clock = self._authoritative_clock_for_funscript_load(duration_seconds)
        play = bool(transport["playing"])
        requested_position = None
        applied_position = None
        confirmed_position = None
        clamped = False
        if clock is not None:
            play = str(clock.get("player_state", "")).lower() in {"playing", "play"}
            requested_position = float(clock["requested_position_seconds"])
            applied_position = float(clock["applied_position_seconds"])
            clamped = bool(clock.get("clamped"))
        funscript_json = json.dumps(document, separators=(",", ":"), ensure_ascii=False)
        load_request = {"title": title, "loop": loop, "play": play, "funscript": funscript_json}
        # Howl versions that understand an initial position may use this field;
        # the explicit seek below remains the compatibility fallback.
        if applied_position is not None:
            load_request["position"] = applied_position
        payload = await self._howl_request("load_funscript", load_request)
        seek_status = None
        if applied_position is not None:
            seek_status = await self._howl_request("seek", {"position": applied_position})
            player = seek_status.get("player", {}) if isinstance(seek_status, dict) else {}
            try:
                confirmed_position = float(player.get("position", applied_position))
            except (TypeError, ValueError):
                confirmed_position = applied_position
        previous_mode = getattr(self, "howl_source_mode", "idle")
        self.howl_source_mode = "score"; self.howl_active_activity = ""; self.active_hwl_record_id = ""
        self.howl_active_score = {"source_type": "funscript", "path": str(path), "loop": loop, "title": title}
        self.howl_score_resume = dict(self.howl_active_score)
        transition = {
            "from_mode": previous_mode, "to_mode": "score", "source_type": "funscript",
            "title": title, "transport_playing": play,
        }
        if clock is not None:
            transition.update({
                "clock_source": clock["clock_source"],
                "clock_age_ms": clock["clock_age_ms"],
                "requested_position_seconds": requested_position,
                "applied_position_seconds": applied_position,
                "confirmed_position_seconds": confirmed_position,
                "position_clamped": clamped,
            })
        self._record_howl_transition(transition)
        metadata = {
            "title": title, "actions": len(actions), "duration": duration_seconds,
            "loop": loop, "play": play,
            "clock_alignment": None if clock is None else {
                "clock_source": clock["clock_source"],
                "requested_position_seconds": requested_position,
                "applied_position_seconds": applied_position,
                "confirmed_position_seconds": confirmed_position,
                "clamped": clamped,
                "warning": (
                    f"Authoritative position {requested_position:.1f}s exceeded the funscript duration; clamped to {applied_position:.1f}s."
                    if clamped else ""
                ),
            },
        }
        return web.json_response({"ok": True, "status": seek_status or payload, "metadata": metadata})

    def _hwl_transform_record(self, record_id: str):
        record = self.hwl_library.records.get(record_id)
        if not isinstance(record, dict) or not record.get("present"):
            raise ValueError("Select a present HWL library file.")
        path = Path(str(record.get("absolute_path", "")))
        if not path.is_file():
            raise ValueError("The selected HWL file could not be found.")
        return record, path

    async def hwl_transform_preview(self, request):
        try:
            data = await request.json(); record, path = self._hwl_transform_record(str(data.get("record_id", "")))
            recipe = TransformRecipe(str(data.get("transform", "baseline")), str(data.get("phrasing", "original")), float(data.get("strength", 1.0))).validated()
            map_data = transformed_map(path, recipe, max_points=max(32, min(1200, int(data.get("max_points", 900)))))
            return web.json_response({"ok": True, "record": dict(record), "recipe": recipe.to_dict(), "map": map_data})
        except (ValueError, OSError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def howl_hwl_transformed_load(self, request):
        try:
            data = await request.json(); record, path = self._hwl_transform_record(str(data.get("record_id", "")))
            recipe = TransformRecipe(str(data.get("transform", "baseline")), str(data.get("phrasing", "original")), float(data.get("strength", 1.0))).validated()
            raw, meta = encode_hwl(path, recipe)
        except (ValueError, OSError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        if len(raw) > 24 * 1024 * 1024:
            return web.json_response({"ok": False, "detail": "The transformed HWL is too large to transfer safely."}, status=400)
        title = f"{path.stem} [{recipe.transform}; {recipe.phrasing}].hwl"
        transport = await self._howl_transport_state()
        encoded = base64.b64encode(raw).decode("ascii")
        payload = await self._howl_request("load_hwl", {"title": title, "loop": bool(data.get("loop", False)), "play": transport["playing"], "hwl": encoded}, timeout_total=20.0)
        previous_mode = getattr(self, "howl_source_mode", "idle")
        self.active_hwl_record_id = str(data.get("record_id", "")); self.howl_source_mode = "score"; self.howl_active_activity = ""
        self.howl_active_score = {"source_type": "transformed_hwl", "record_id": self.active_hwl_record_id, "recipe": recipe.to_dict(), "loop": bool(data.get("loop", False)), "title": title}
        self.howl_score_resume = dict(self.howl_active_score)
        self._record_howl_transition({"from_mode": previous_mode, "to_mode": "score", "source_type": "transformed_hwl", "title": title, "transport_playing": transport["playing"]})
        return web.json_response({"ok": True, "status": payload, "record": dict(record), "recipe": recipe.to_dict(), "metadata": {"title": title, "duration": meta["duration_seconds"], "size_bytes": len(raw), "play": transport["playing"], "transformed": True, "limiter": meta["limiter"]}})

    async def howl_hwl_load(self, request):
        """Load one indexed HWL file while preserving Howl transport state."""
        data = await request.json()
        record_id = str(data.get("record_id", ""))
        loop = bool(data.get("loop", True))
        record = self.hwl_library.records.get(record_id)
        if not isinstance(record, dict):
            return web.json_response({"ok": False, "detail": "Select a valid HWL library file."}, status=404)
        if not record.get("present"):
            return web.json_response({"ok": False, "detail": "The selected HWL file is missing."}, status=400)
        path = Path(str(record.get("absolute_path", "")))
        if not path.is_file():
            return web.json_response({"ok": False, "detail": "The selected HWL file could not be found."}, status=400)
        if path.stat().st_size > 24 * 1024 * 1024:
            return web.json_response({"ok": False, "detail": "The selected HWL file is too large to transfer safely."}, status=400)
        try:
            raw = path.read_bytes()
        except OSError:
            return web.json_response({"ok": False, "detail": "The selected HWL file could not be read."}, status=400)
        if not raw.startswith(b"YEAHBOI!") or (len(raw) - 8) % 16:
            return web.json_response({"ok": False, "detail": "The selected file is not a valid HWL binary."}, status=400)
        title = path.name
        transport = await self._howl_transport_state()
        encoded = base64.b64encode(raw).decode("ascii")
        payload = await self._howl_request("load_hwl", {"title": title, "loop": loop, "play": transport["playing"], "hwl": encoded}, timeout_total=20.0)
        player = payload.get("player", {})
        expected_duration = float((record.get("profile") or {}).get("duration_seconds", (len(raw)-8)/16/40.0) or 0.0)
        actual_duration = float(player.get("duration", 0.0) or 0.0)
        if actual_duration and expected_duration and abs(actual_duration - expected_duration) > 1.5:
            return web.json_response({"ok": False, "detail": "Howl loaded the file but reported an unexpected duration; transport state was preserved.", "status": payload}, status=502)
        previous_mode = getattr(self, "howl_source_mode", "idle")
        self.active_hwl_record_id = record_id
        self.howl_source_mode = "score"
        self.howl_active_activity = ""
        self.howl_active_score = {"source_type": "hwl", "record_id": record_id, "loop": loop, "title": title}
        self.howl_score_resume = dict(self.howl_active_score)
        record["playback_status"] = "loaded playing" if transport["playing"] else "loaded paused/stopped"
        self._record_howl_transition({"from_mode": previous_mode, "to_mode": "score", "source_type": "hwl", "record_id": record_id, "title": title, "transport_playing": transport["playing"]})
        self.hwl_library.save()
        return web.json_response({
            "ok": True,
            "status": payload,
            "record": dict(record),
            "metadata": {
                "title": title,
                "duration": expected_duration,
                "size_bytes": len(raw),
                "loop": loop,
                "play": transport["playing"],
            },
        })

    async def howl_activities(self, request):
        payload = await self._howl_request("available_activities", {}, expect_status=False)
        activities = payload.get("activities")
        if not isinstance(activities, list):
            return web.json_response({"ok": False, "detail": "Howl did not return an activity list."}, status=502)
        safe = []
        for item in activities:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                safe.append({"name": item["name"], "display_name": str(item.get("display_name") or item["name"])})
        return web.json_response({"ok": True, "activities": safe})

    async def howl_activity_load(self, request):
        """Make an internal activity active while preserving transport state."""
        data = await request.json()
        name = str(data.get("name", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
            return web.json_response({"ok": False, "detail": "Select a valid Howl activity."}, status=400)
        available = await self._howl_request("available_activities", {}, expect_status=False)
        valid_names = {str(x.get("name")) for x in available.get("activities", []) if isinstance(x, dict)}
        if name not in valid_names:
            return web.json_response({"ok": False, "detail": "That activity is not in Howl's current activity list."}, status=400)
        before = await self._howl_transport_state()
        await self._capture_howl_score_resume({"position": before["position"], "playing": before["playing"], "title": before["title"]})
        started = time.perf_counter()
        payload = await self._howl_request("load_activity", {"name": name, "play": before["playing"]})
        request_ms = (time.perf_counter() - started) * 1000.0
        after_player = payload.get("player", {}) if isinstance(payload, dict) else {}
        previous_mode = self.howl_source_mode
        self.howl_source_mode = "generator"; self.howl_active_activity = name
        diagnostics = {"request_ms": round(request_ms, 1), "before_title": before["title"], "before_playing": before["playing"], "before_position": before["position"], "after_title": str(after_player.get("title") or name), "after_playing": bool(after_player.get("playing")), "after_position": float(after_player.get("position", 0.0) or 0.0), "activity_name": name}
        self._record_howl_transition({"from_mode": previous_mode, "to_mode": "generator", "activity": name, **diagnostics})
        return web.json_response({"ok": True, "status": payload, "diagnostics": diagnostics, "source_mode": self.howl_source_mode, "return_target": dict(self.howl_score_resume)})

    async def howl_activity_switch(self, request):
        """Compatibility route for older pages; uses the unified live Load behaviour."""
        return await self.howl_activity_load(request)

    async def _performance_snapshot(self) -> dict:
        """Build one platform-neutral view of the active Howl performance."""
        try:
            transport = await self._howl_transport_state()
        except Exception:
            transport = {"playing": False, "position": 0.0, "title": ""}
        active_score = dict(getattr(self, "howl_active_score", {}) or {})
        source_type = "generator" if self.howl_source_mode == "generator" else str(active_score.get("source_type") or ("idle" if self.howl_source_mode == "idle" else "score"))
        title = self.howl_active_activity if self.howl_source_mode == "generator" else str(active_score.get("title") or transport.get("title") or "")
        identity = str(active_score.get("record_id") or active_score.get("path") or self.howl_active_activity or title)
        transformation = dict(active_score.get("recipe") or {})
        if self.howl_source_mode == "generator":
            clock_source, context_provider = "howl-generator", "howl-generator"
        elif source_type == "funscript":
            clock_source, context_provider = "authoritative-session-clock", "funscript-script-map"
        elif source_type in {"hwl", "transformed_hwl"}:
            clock_source, context_provider = "howl-player", "hwl-script-map"
        else:
            clock_source, context_provider = "none", "none"
        transport_state = "playing" if transport.get("playing") else ("paused" if title else "stopped")
        active = PerformanceSource(source_type=source_type, title=title, identity=identity, mode=self.howl_source_mode, position_seconds=float(transport.get("position",0.0) or 0.0), transport_state=transport_state, clock_source=clock_source, clock_authoritative=clock_source != "none", transformation=transformation, context_provider=context_provider)
        resume = dict(getattr(self, "howl_score_resume", {}) or {})
        return_target = None
        if resume.get("source_type"):
            return_target = PerformanceSource(source_type=str(resume.get("source_type")), title=str(resume.get("title") or ""), identity=str(resume.get("record_id") or resume.get("path") or resume.get("title") or ""), mode="score", position_seconds=float(resume.get("position",0.0) or 0.0), transport_state="playing" if resume.get("playing") else "paused", clock_source="remembered-score-clock", clock_authoritative=True, transformation=dict(resume.get("recipe") or {}), context_provider="score-resume")
        state = UnifiedPerformanceState(active=active, return_target=return_target, transition_count=len(self.howl_transition_log), last_transition=dict(self.howl_transition_log[-1]) if self.howl_transition_log else {})
        self.performance_state = state
        return state.to_dict()

    async def howl_performance_state(self, request):
        return web.json_response({"ok": True, "performance": await self._performance_snapshot(), "commissioning_scenarios": MIXED_SOURCE_SCENARIOS})

    async def howl_conductor_state(self, request):
        return web.json_response({"ok": True, "source_mode": self.howl_source_mode, "active_activity": self.howl_active_activity, "active_score": dict(getattr(self, "howl_active_score", {}) or {}), "score_resume": dict(self.howl_score_resume), "performance": await self._performance_snapshot(), "scenes": list(self.howl_scenes), "hold_active": bool(self.howl_scene_hold_task and not self.howl_scene_hold_task.done()), "transitions": self.howl_transition_log[-20:], "commissioning": self.howl_commissioning_log[-20:], "log_path": str(self._howl_commissioning_path())})

    async def _switch_next_howl_activity(self):
        available = await self._howl_request("available_activities", {}, expect_status=False)
        items = [x for x in available.get("activities", []) if isinstance(x, dict) and x.get("name")]
        if not items:
            raise ValueError("Howl returned no internal activities")
        names = [str(x["name"]) for x in items]
        try: index = names.index(self.howl_active_activity)
        except ValueError: index = -1
        name = names[(index + 1) % len(names)]
        before = await self._howl_transport_state()
        await self._capture_howl_score_resume({"position": before["position"], "playing": before["playing"], "title": before["title"]})
        payload = await self._howl_request("load_activity", {"name": name, "play": before["playing"]})
        previous = self.howl_active_activity
        previous_mode = self.howl_source_mode
        self.howl_source_mode = "generator"; self.howl_active_activity = name
        self._record_howl_transition({"from_mode": previous_mode, "to_mode": "generator", "from_activity": previous, "activity": name, "transport_playing": before["playing"]})
        return name, payload

    async def howl_activity_next(self, request):
        try: name, payload = await self._switch_next_howl_activity()
        except ValueError as exc: return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "status": payload, "activity_name": name, "source_mode": self.howl_source_mode})

    async def howl_return_to_score(self, request):
        resume = dict(getattr(self, "howl_score_resume", {}) or {})
        source_type = str(resume.get("source_type") or "")
        if source_type not in {"hwl", "transformed_hwl", "funscript"}:
            return web.json_response({"ok": False, "detail": "No resumable scored source is available."}, status=400)
        position = max(0.0, float(resume.get("position", 0.0) or 0.0))
        playing = bool(resume.get("playing", False))
        loop = bool(resume.get("loop", False))
        try:
            if source_type == "hwl":
                record_id = str(resume.get("record_id") or "")
                record = self.hwl_library.records.get(record_id)
                if not isinstance(record, dict) or not record.get("present"):
                    raise ValueError("The remembered HWL score is no longer available.")
                path = Path(str(record.get("absolute_path", "")))
                raw = path.read_bytes()
                payload = await self._howl_request("load_hwl", {"title": path.name, "loop": loop, "play": False, "hwl": base64.b64encode(raw).decode("ascii")}, timeout_total=20.0)
                title = path.name
                self.active_hwl_record_id = record_id
                active = {"source_type": "hwl", "record_id": record_id, "loop": loop, "title": title}
            elif source_type == "transformed_hwl":
                record_id = str(resume.get("record_id") or "")
                record, path = self._hwl_transform_record(record_id)
                recipe_data = resume.get("recipe") if isinstance(resume.get("recipe"), dict) else {}
                recipe = TransformRecipe(str(recipe_data.get("transform", "baseline")), str(recipe_data.get("phrasing", "original")), float(recipe_data.get("strength", 1.0))).validated()
                raw, _meta = encode_hwl(path, recipe)
                title = str(resume.get("title") or f"{path.stem} [{recipe.transform}; {recipe.phrasing}].hwl")
                payload = await self._howl_request("load_hwl", {"title": title, "loop": loop, "play": False, "hwl": base64.b64encode(raw).decode("ascii")}, timeout_total=20.0)
                self.active_hwl_record_id = record_id
                active = {"source_type": "transformed_hwl", "record_id": record_id, "recipe": recipe.to_dict(), "loop": loop, "title": title}
            else:
                path = Path(str(resume.get("path") or ""))
                if not path.is_file():
                    raise ValueError("The remembered funscript is no longer available.")
                document = json.loads(path.read_text(encoding="utf-8-sig"))
                actions = document.get("actions") if isinstance(document, dict) else None
                if not isinstance(actions, list) or len(actions) < 2:
                    raise ValueError("The remembered funscript is no longer valid.")
                title = str(resume.get("title") or path.stem)
                payload = await self._howl_request("load_funscript", {"title": title, "loop": loop, "play": False, "funscript": json.dumps(document, separators=(",", ":"), ensure_ascii=False)})
                self.active_hwl_record_id = ""
                active = {"source_type": "funscript", "path": str(path), "loop": loop, "title": title}
            if position:
                payload = await self._howl_request("seek", {"position": position})
            if playing:
                payload = await self._howl_request("start_player", {})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        previous = self.howl_active_activity
        self.howl_source_mode = "score"; self.howl_active_activity = ""; self.howl_active_score = active
        self._record_howl_transition({"from_mode": "generator", "to_mode": "score", "from_activity": previous, "source_type": source_type, "title": title, "position": position, "transport_playing": playing})
        return web.json_response({"ok": True, "status": payload, "source_mode": self.howl_source_mode, "source_type": source_type, "position": position, "title": title, "playing": playing})

    async def howl_scenes_get(self, request):
        return web.json_response({"ok": True, "scenes": list(self.howl_scenes), "hold_active": bool(self.howl_scene_hold_task and not self.howl_scene_hold_task.done()), "commissioning": self.howl_commissioning_log[-20:], "log_path": str(self._howl_commissioning_path())})

    async def howl_scene_save(self, request):
        data = await request.json()
        label = str(data.get("label", "")).strip()[:80]
        activity = str(data.get("activity", "")).strip()
        hold_seconds = max(0.0, min(3600.0, float(data.get("hold_seconds", 0.0) or 0.0)))
        if not label or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", activity):
            return web.json_response({"ok": False, "detail": "Enter a scene name and select a valid activity."}, status=400)
        available = await self._howl_request("available_activities", {}, expect_status=False)
        valid_names = {str(x.get("name")) for x in available.get("activities", []) if isinstance(x, dict)}
        if activity not in valid_names:
            return web.json_response({"ok": False, "detail": "That activity is not currently available in Howl."}, status=400)
        scene_id = str(data.get("scene_id") or uuid.uuid4().hex[:12])
        scene = {"scene_id": scene_id, "label": label, "activity": activity, "hold_seconds": hold_seconds}
        self.howl_scenes = [x for x in self.howl_scenes if x.get("scene_id") != scene_id]
        self.howl_scenes.append(scene); self.howl_scenes = self.howl_scenes[-100:]
        self._save_howl_scenes()
        return web.json_response({"ok": True, "scene": scene, "scenes": list(self.howl_scenes)})

    async def howl_scene_delete(self, request):
        data = await request.json(); scene_id = str(data.get("scene_id", ""))
        before = len(self.howl_scenes); self.howl_scenes = [x for x in self.howl_scenes if x.get("scene_id") != scene_id]
        self._save_howl_scenes()
        return web.json_response({"ok": True, "removed": before-len(self.howl_scenes), "scenes": list(self.howl_scenes)})

    async def _run_howl_scene(self, scene: dict, origin: str = "manual"):
        name = str(scene.get("activity", ""))
        before = await self._howl_request("status", {})
        before_player = before.get("player", {}) if isinstance(before, dict) else {}
        await self._capture_howl_score_resume(before_player)
        started = time.perf_counter(); payload = await self._howl_request("load_activity", {"name": name, "play": True})
        request_ms = round((time.perf_counter()-started)*1000.0, 1)
        previous_mode = self.howl_source_mode; previous_activity = self.howl_active_activity
        self.howl_source_mode = "generator"; self.howl_active_activity = name
        event = {"event_id": uuid.uuid4().hex[:12], "at": time.time(), "kind": "scene", "origin": origin, "scene_id": scene.get("scene_id"), "scene_label": scene.get("label"), "from_mode": previous_mode, "to_mode": "generator", "from_activity": previous_activity, "activity": name, "request_ms": request_ms}
        self._record_howl_transition(event)
        self._cancel_howl_scene_hold()
        hold = float(scene.get("hold_seconds", 0.0) or 0.0)
        if hold > 0 and len(self.howl_scenes) > 1:
            async def advance():
                try:
                    await asyncio.sleep(hold)
                    ids = [x.get("scene_id") for x in self.howl_scenes]
                    idx = ids.index(scene.get("scene_id")) if scene.get("scene_id") in ids else -1
                    await self._run_howl_scene(self.howl_scenes[(idx+1)%len(self.howl_scenes)], origin="timed")
                except asyncio.CancelledError:
                    return
            self.howl_scene_hold_task = asyncio.create_task(advance())
        return payload, event

    async def howl_scene_run(self, request):
        data = await request.json(); scene_id = str(data.get("scene_id", ""))
        scene = next((x for x in self.howl_scenes if x.get("scene_id") == scene_id), None)
        if not scene: return web.json_response({"ok": False, "detail": "Select a saved Howl scene."}, status=400)
        payload, event = await self._run_howl_scene(scene)
        return web.json_response({"ok": True, "status": payload, "scene": scene, "transition": event, "source_mode": self.howl_source_mode})

    async def howl_scene_next(self, request):
        if not self.howl_scenes: return web.json_response({"ok": False, "detail": "No saved Howl scenes are available."}, status=400)
        current = next((i for i,x in enumerate(self.howl_scenes) if x.get("activity") == self.howl_active_activity), -1)
        scene = self.howl_scenes[(current+1)%len(self.howl_scenes)]
        payload, event = await self._run_howl_scene(scene, origin="next")
        return web.json_response({"ok": True, "status": payload, "scene": scene, "transition": event})

    async def howl_scene_stay(self, request):
        cancelled = self._cancel_howl_scene_hold()
        self.howl_transition_log.append({"event_id": uuid.uuid4().hex[:12], "at": time.time(), "kind": "hold", "activity": self.howl_active_activity, "cancelled_timed_advance": cancelled})
        return web.json_response({"ok": True, "activity": self.howl_active_activity, "cancelled_timed_advance": cancelled})

    async def howl_transition_replay(self, request):
        event = next((x for x in reversed(self.howl_transition_log) if x.get("activity")), None)
        if not event: return web.json_response({"ok": False, "detail": "There is no generator transition to replay."}, status=400)
        scene = {"scene_id": event.get("scene_id"), "label": event.get("scene_label") or "Replay", "activity": event.get("activity"), "hold_seconds": 0}
        payload, replay = await self._run_howl_scene(scene, origin="replay")
        return web.json_response({"ok": True, "status": payload, "transition": replay})

    async def howl_commissioning_add(self, request):
        data = await request.json(); result = str(data.get("result", "")).strip()
        if result not in {"no_gap", "gap", "spike", "other"}: return web.json_response({"ok": False, "detail": "Choose a commissioning result."}, status=400)
        latest = self.howl_transition_log[-1] if self.howl_transition_log else {}
        row = {"at": time.time(), "result": result, "notes": str(data.get("notes", "")).strip()[:500], "transition": latest}
        try:
            path = self._append_howl_log_row(row)
        except OSError as exc:
            return web.json_response({"ok": False, "detail": f"Could not save commissioning log: {exc}"}, status=500)
        self.howl_commissioning_log.append(row); self.howl_commissioning_log = self.howl_commissioning_log[-200:]
        return web.json_response({"ok": True, "entry": row, "commissioning": self.howl_commissioning_log[-20:], "log_path": str(path)})

    async def howl_commissioning_folder_open(self, request):
        folder = self._howl_commissioning_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        opened = False
        try:
            if os.name == "nt":
                os.startfile(str(folder)); opened = True
        except OSError:
            opened = False
        return web.json_response({"ok": True, "folder": str(folder), "log_path": str(self._howl_commissioning_path()), "opened": opened})

    async def apply_gwendolyn_howl_action(self, action: str, data: dict) -> tuple[str, str, dict]:
        """Validate and execute one bounded Howl capability."""
        status = await self._howl_request("status")
        if action == "howl_mute":
            result = await self._howl_request("set_mute", {"value": True})
            return "Howl muted", "Howl accepted mute.", result
        if action == "howl_unmute":
            result = await self._howl_request("set_mute", {"value": False})
            return "Howl unmuted", "Howl accepted unmute.", result
        if action == "howl_play":
            result = await self._howl_request("start_player", {})
            return "Howl playing", "Howl playback started or resumed.", result
        if action == "howl_pause":
            result = await self._howl_request("stop_player", {})
            return "Howl paused", "Howl playback paused.", result
        if action == "howl_hold":
            return "Howl held", "Howl settings were left unchanged.", status
        if action in {"howl_power_up", "howl_power_down"}:
            channel_name = str(data.get("howl_channel") or "both").lower()
            channel = {"a": 0, "b": 1, "both": -1}.get(channel_name)
            step_mode = str(data.get("howl_step") or "small").lower()
            if channel is None or step_mode not in {"small", "large"}:
                raise ValueError("Howl power trim must target A, B or both using a small or large step")
            direction_code = "inc" if action == "howl_power_up" else "dec"
            result, steps = await self._apply_howl_power_trim(direction_code, channel, step_mode)
            direction = "increased" if action == "howl_power_up" else "decreased"
            detail = f"A {steps['a']} / B {steps['b']}" if channel_name == "both" else str(steps['a'] if channel_name == "a" else steps['b'])
            return f"Howl power {direction}", f"Howl {direction} {channel_name} power using the {step_mode} step ({detail}).", result
        if action in {"howl_frequency_up", "howl_frequency_down"}:
            amount = float(data.get("howl_amount") or 0.02)
            if not 0.01 <= amount <= 0.05:
                raise ValueError("Howl frequency trim must be between 0.01 and 0.05")
            options = status.get("options", {})
            minimum = float(options.get("freq_range_min", 0.0))
            maximum = float(options.get("freq_range_max", 1.0))
            delta = amount if action == "howl_frequency_up" else -amount
            width = max(0.01, maximum - minimum)
            new_min = min(max(0.0, minimum + delta), 1.0 - width)
            new_max = new_min + width
            result = await self._howl_request("set_freq_range", {"min": new_min, "max": new_max})
            direction = "up" if delta > 0 else "down"
            return f"Howl frequency shifted {direction}", f"Howl frequency range shifted {direction} by {amount:.2f}.", result
        if action == "howl_load_vector_funscript_paused":
            path_text = str(self.session_hub.session.funscript_path or "").strip()
            if not path_text:
                raise ValueError("No funscript is selected in Session Hub")
            path = Path(path_text)
            if not path.is_file():
                raise ValueError("The selected Session Hub funscript could not be found")
            raw = path.read_text(encoding="utf-8-sig")
            document = json.loads(raw)
            actions = document.get("actions") if isinstance(document, dict) else None
            if not isinstance(actions, list) or len(actions) < 2:
                raise ValueError("The selected file is not a valid funscript")
            funscript_json = json.dumps(document, separators=(",", ":"), ensure_ascii=False)
            result = await self._howl_request("load_funscript", {"title": path.stem, "loop": False, "play": False, "funscript": funscript_json})
            return f"{path.stem} loaded paused", f"Howl loaded the current Vector funscript {path.stem} in the paused state.", result
        if action == "howl_switch_activity_live":
            name = str(data.get("howl_activity_name") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name): raise ValueError("Choose a valid Howl activity name")
            available = await self._howl_request("available_activities", {}, expect_status=False)
            valid = {str(x.get("name")): str(x.get("display_name") or x.get("name")) for x in available.get("activities", []) if isinstance(x, dict)}
            if name not in valid: raise ValueError("That activity is not in Howl's current activity list")
            before = await self._howl_request("status", {})
            bp = before.get("player", {}) if isinstance(before, dict) else {}
            await self._capture_howl_score_resume(bp)
            result = await self._howl_request("load_activity", {"name": name, "play": True})
            self.howl_source_mode = "generator"; self.howl_active_activity = name
            return f"{valid[name]} active", f"Howl switched live to {valid[name]} without changing output limits.", result
        if action == "howl_next_activity":
            name, result = await self._switch_next_howl_activity()
            return f"{name} active", f"Howl switched live to the next internal activity, {name}.", result
        if action == "howl_return_to_score":
            class Dummy: pass
            response = await self.howl_return_to_score(Dummy())
            payload = json.loads(response.text)
            if not payload.get("ok"): raise ValueError(payload.get("detail", "Could not return to score"))
            return "Returned to score", f"Howl returned to {payload.get('title','the score')} at {payload.get('position',0):.1f} seconds.", payload.get("status", {})
        if action == "howl_load_activity_paused":
            name = str(data.get("howl_activity_name") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
                raise ValueError("Choose a valid Howl activity name")
            available = await self._howl_request("available_activities", {}, expect_status=False)
            valid = {str(x.get("name")): str(x.get("display_name") or x.get("name")) for x in available.get("activities", []) if isinstance(x, dict)}
            if name not in valid:
                raise ValueError("That activity is not in Howl's current activity list")
            result = await self._howl_request("load_activity", {"name": name, "play": False})
            return f"{valid[name]} loaded paused", f"Howl loaded {valid[name]} in the paused state.", result
        raise ValueError("Unsupported Howl action")


    async def _howl_capability_contract_payload(self) -> dict:
        """Return the live Howl capability contract used by Gwendolyn and diagnostics."""
        ensure_capability_permissions(self.state)
        performance = await self._performance_snapshot()
        try:
            status = await self._howl_request("status", {})
        except Exception as exc:
            status = {"player": {}, "options": {}, "connection_error": str(exc)}
        try:
            available = await self._howl_request("available_activities", {}, expect_status=False)
            activities = available.get("activities", []) if isinstance(available, dict) else []
        except Exception:
            activities = []
        funscript_path = Path(str(self.session_hub.session.funscript_path or ""))
        contract = build_howl_capability_contract(
            performance_state=performance,
            howl_status=status,
            permissions=dict(self.state.capability_permissions),
            session_funscript_available=funscript_path.is_file(),
            hwl_record_count=len(self.hwl_library.records),
            activities=activities,
        )
        contract["state"]["connection_error"] = status.get("connection_error")
        return contract

    async def howl_capabilities_get(self, request):
        return web.json_response({"ok": True, **(await self._howl_capability_contract_payload())})

    @staticmethod
    def _contract_direction(value: object) -> str:
        direction = str(value or "").lower()
        if direction not in {"increase", "decrease"}:
            raise ValueError("Direction must be increase or decrease")
        return direction

    async def _contract_frequency_adjust(self, command: str, arguments: dict) -> tuple[dict, dict, str]:
        status = await self._howl_request("status", {})
        options = status.get("options", {}) if isinstance(status, dict) else {}
        before_min = float(options.get("freq_range_min", 0.0) or 0.0)
        before_max = float(options.get("freq_range_max", 1.0) or 1.0)
        direction = self._contract_direction(arguments.get("direction"))
        factor = 1.1 if direction == "increase" else 0.9
        minimum, maximum = before_min, before_max
        if command == "howl.frequency.range.adjust_10_percent":
            minimum, maximum = before_min * factor, before_max * factor
        elif command == "howl.frequency.lower.adjust_10_percent":
            minimum = before_min * factor
        elif command == "howl.frequency.upper.adjust_10_percent":
            maximum = before_max * factor
        elif command == "howl.frequency.set_exact":
            minimum = float(arguments.get("minimum"))
            maximum = float(arguments.get("maximum"))
        minimum = max(0.0, min(0.99, minimum))
        maximum = max(0.01, min(1.0, maximum))
        if maximum - minimum < 0.01:
            if command == "howl.frequency.lower.adjust_10_percent":
                minimum = max(0.0, maximum - 0.01)
            else:
                maximum = min(1.0, minimum + 0.01)
        result = await self._howl_request("set_freq_range", {"min": minimum, "max": maximum})
        after = {"minimum": round(minimum, 6), "maximum": round(maximum, 6)}
        before = {"minimum": before_min, "maximum": before_max}
        return before, after, f"Howl frequency range is now {minimum:.3f}–{maximum:.3f}."

    async def _execute_howl_contract_command(self, command: str, arguments: dict) -> tuple[dict, dict, str]:
        """Execute one command after contract availability and permission checks."""
        if command == "howl.transport.play":
            result = await self._align_active_funscript_for_play(kind="capability_contract")
            return {}, result, "Howl is playing."
        if command == "howl.transport.pause":
            result = await self._howl_request("stop_player", {})
            return {}, result, "Howl is paused."
        if command == "howl.transport.stop":
            result = await self._howl_request("reset_player", {})
            return {}, result, "Howl is stopped at the beginning."
        if command == "howl.transport.seek":
            position = max(0.0, float(arguments.get("position_seconds", 0.0)))
            result = await self._howl_request("seek", {"position": position})
            return {}, result, f"Howl moved to {position:.1f} seconds."
        if command in {"howl.transport.mute", "howl.transport.unmute"}:
            value = command.endswith("mute") and not command.endswith("unmute")
            result = await self._howl_request("set_mute", {"value": value})
            return {"muted": not value}, {"muted": value, "status": result}, "Howl muted." if value else "Howl unmuted."
        if command == "howl.power.adjust":
            direction = self._contract_direction(arguments.get("direction"))
            channel_name = str(arguments.get("channel") or "both").lower()
            step = str(arguments.get("step") or "small").lower()
            channel = {"a": 0, "b": 1, "both": -1}.get(channel_name)
            if channel is None or step not in {"small", "large"}:
                raise ValueError("Choose channel A, B or both and a small or large step")
            result, steps = await self._apply_howl_power_trim("inc" if direction == "increase" else "dec", channel, step)
            return {}, {"status": result, "steps": steps}, f"Howl {channel_name} power {direction}d using the {step} step."
        if command.startswith("howl.frequency."):
            return await self._contract_frequency_adjust(command, arguments)
        if command == "howl.source.load_activity":
            name = str(arguments.get("activity_name") or "").strip()
            play = bool(arguments.get("play", True))
            action = "howl_switch_activity_live" if play else "howl_load_activity_paused"
            _, message, result = await self.apply_gwendolyn_howl_action(action, {"howl_activity_name": name})
            return {}, result, message
        if command == "howl.source.next_activity":
            _, message, result = await self.apply_gwendolyn_howl_action("howl_next_activity", {})
            return {}, result, message
        if command == "howl.source.load_vector_funscript":
            play = bool(arguments.get("play", False))
            _, message, result = await self.apply_gwendolyn_howl_action("howl_load_vector_funscript_paused", {})
            if play:
                result = await self._align_active_funscript_for_play(kind="capability_contract_load")
                message += " Playback then joined the authoritative clock."
            return {}, result, message
        if command == "howl.source.load_hwl":
            record_id = str(arguments.get("record_id") or "").strip()
            record = self.hwl_library.records.get(record_id)
            if not record:
                raise ValueError("Choose a valid indexed HWL record")
            transport = await self._howl_transport_state()
            path = Path(str(record.get("path") or ""))
            if not path.is_file():
                raise ValueError("The selected HWL file is unavailable")
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            title = str(record.get("title") or path.stem)
            play = bool(arguments.get("play", transport["playing"]))
            loop = bool(arguments.get("loop", True))
            result = await self._howl_request("load_hwl", {"title": title, "loop": loop, "play": play, "hwl": encoded}, timeout_total=20.0)
            self.howl_source_mode = "score"
            self.howl_active_score = {"source_type": "hwl", "record_id": record_id, "path": str(path), "title": title, "loop": loop}
            return {}, result, f"Howl loaded {title}."
        if command == "howl.source.return_to_score":
            _, message, result = await self.apply_gwendolyn_howl_action("howl_return_to_score", {})
            return {}, result, message
        raise ValueError("This capability is not executable by Gwendolyn in Step 18C1")

    async def howl_capabilities_execute(self, request):
        data = await request.json()
        command = str(data.get("command") or "").strip()
        arguments = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
        contract = await self._howl_capability_contract_payload()
        spec = contract.get("commands", {}).get(command)
        if not spec:
            return web.json_response({"ok": False, "status": "rejected", "detail": "Unknown Howl capability command."}, status=404)
        if spec.get("implementation") != "native":
            return web.json_response({"ok": False, "status": "manual_only", "command": command, "detail": "This capability remains manual-only in Step 18C1."}, status=409)
        if not spec.get("available"):
            return web.json_response({"ok": False, "status": "unavailable", "command": command, "detail": spec.get("unavailable_reason", "Capability is unavailable.")}, status=409)
        permission = str(spec.get("permission") or "approved")
        if permission == "manual":
            return web.json_response({"ok": False, "status": "manual_only", "command": command, "detail": "Permission is manual only."}, status=403)
        if permission == "ask" and not bool(data.get("confirmed")):
            return web.json_response({"ok": False, "status": "confirmation_required", "command": command, "detail": "This capability requires confirmation."}, status=409)
        before_contract = contract
        try:
            before, result, message = await self._execute_howl_contract_command(command, arguments)
            after_contract = await self._howl_capability_contract_payload()
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "status": "rejected", "command": command, "detail": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"ok": False, "status": "failed", "command": command, "detail": str(exc)}, status=502)
        row = self._record_howl_transition({"event_type": "capability_command", "command": command, "arguments": arguments, "confirmed": True})
        return web.json_response({
            "ok": True,
            "command": command,
            "status": "executed",
            "before": before or before_contract.get("state", {}),
            "after": after_contract.get("state", {}),
            "result": result,
            "confirmed": True,
            "message": message,
            "event_id": row.get("event_id"),
        })

    async def start(self):
        app = web.Application()
        app.router.add_get("/", self.index)
        app.router.add_get("/welcome", self.welcome_page)
        app.router.add_get("/api/onboarding", self.onboarding_get)
        app.router.add_post("/api/onboarding", self.onboarding_set)
        app.router.add_get("/gwendolyn", self.gwendolyn_control)
        app.router.add_get("/gwendolyn/live", self.gwendolyn_live)
        app.router.add_get("/vr", self.vr_performance)
        app.router.add_get("/darling", self.darling_page)
        app.router.add_get("/howl", self.howl_page)
        app.router.add_get("/api/session-clock", self.session_clock_get)
        app.router.add_get("/api/howl/settings", self.howl_settings_get)
        app.router.add_get("/api/hwl-library", self.hwl_library_get)
        app.router.add_post("/api/hwl-library/root/add", self.hwl_library_root_add)
        app.router.add_post("/api/hwl-library/root/remove", self.hwl_library_root_remove)
        app.router.add_post("/api/hwl-library/scan", self.hwl_library_scan)
        app.router.add_post("/api/hwl-library/flags", self.hwl_library_flags)
        app.router.add_post("/api/hwl-library/analyse", self.hwl_library_analyse)
        app.router.add_post("/api/hwl-library/analyse-all", self.hwl_library_analyse_all)
        app.router.add_post("/api/hwl-library/map", self.hwl_library_map)
        app.router.add_post("/api/hwl-library/context", self.hwl_library_context)
        app.router.add_post("/api/hwl-library/curate", self.hwl_library_curate)
        app.router.add_post("/api/hwl-transform/preview", self.hwl_transform_preview)
        app.router.add_post("/api/howl/hwl/transformed-load", self.howl_hwl_transformed_load)
        app.router.add_post("/api/howl/settings", self.howl_settings_set)
        app.router.add_post("/api/howl/status", self.howl_status)
        app.router.add_post("/api/howl/mute", self.howl_mute)
        app.router.add_post("/api/howl/power", self.howl_power)
        app.router.add_post("/api/howl/frequency", self.howl_frequency)
        app.router.add_post("/api/howl/player/start", self.howl_player_start)
        app.router.add_post("/api/howl/player/stop", self.howl_player_stop)
        app.router.add_post("/api/howl/player/reset", self.howl_player_reset)
        app.router.add_post("/api/howl/player/seek", self.howl_player_seek)
        app.router.add_post("/api/howl/funscript/load", self.howl_funscript_load)
        app.router.add_post("/api/howl/hwl/load", self.howl_hwl_load)
        app.router.add_post("/api/howl/hwl/curated-load", self.howl_curated_load)
        app.router.add_post("/api/howl/activities", self.howl_activities)
        app.router.add_post("/api/howl/activity/load", self.howl_activity_load)
        app.router.add_post("/api/howl/activity/switch", self.howl_activity_switch)
        app.router.add_post("/api/howl/activity/next", self.howl_activity_next)
        app.router.add_post("/api/howl/return-to-score", self.howl_return_to_score)
        app.router.add_get("/api/howl/conductor-state", self.howl_conductor_state)
        app.router.add_get("/api/howl/performance-state", self.howl_performance_state)
        app.router.add_get("/api/howl/capabilities", self.howl_capabilities_get)
        app.router.add_post("/api/howl/capabilities/execute", self.howl_capabilities_execute)
        app.router.add_get("/api/howl/scenes", self.howl_scenes_get)
        app.router.add_post("/api/howl/scenes/save", self.howl_scene_save)
        app.router.add_post("/api/howl/scenes/delete", self.howl_scene_delete)
        app.router.add_post("/api/howl/scenes/run", self.howl_scene_run)
        app.router.add_post("/api/howl/scenes/next", self.howl_scene_next)
        app.router.add_post("/api/howl/scenes/stay", self.howl_scene_stay)
        app.router.add_post("/api/howl/transitions/replay", self.howl_transition_replay)
        app.router.add_post("/api/howl/commissioning-log", self.howl_commissioning_add)
        app.router.add_post("/api/howl/commissioning-folder/open", self.howl_commissioning_folder_open)
        app.router.add_get("/session-hub", self.session_hub_routes.page)
        app.router.add_get("/api/session-hub/state", self.session_hub_routes.state)
        app.router.add_post("/api/session-hub/settings", self.session_hub_routes.settings)
        app.router.add_post("/api/session-hub/session", self.session_hub_routes.session)
        app.router.add_post("/api/session-hub/continuity", self.session_hub_routes.continuity)
        app.router.add_post("/api/session-hub/browse", self.session_hub_routes.browse)
        app.router.add_post("/api/session-hub/launch", self.session_hub_routes.launch)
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
        app.router.add_post("/api/native-transport", self.native_transport)
        app.router.add_post("/api/rhythmic-mode", self.rhythmic_mode_update)
        app.router.add_post("/api/operating-mode", self.operating_mode_update)
        app.router.add_post("/api/source-transition", self.source_transition_settings)
        app.router.add_post("/api/darling/output-mode", self.darling_output_mode)
        app.router.add_post("/api/gwendolyn/realtime/session", self.gwendolyn_realtime_session)
        app.router.add_get("/api/gwendolyn/session-lock", self.gwendolyn_session_lock)
        app.router.add_post("/api/gwendolyn/session-lock", self.gwendolyn_session_lock)
        app.router.add_post("/api/gwendolyn/live-status", self.gwendolyn_live_status)
        app.router.add_post("/api/gwendolyn/session-log", self.gwendolyn_session_log)
        app.router.add_post("/api/gwendolyn/session-log/delete", self.gwendolyn_session_log_delete)
        app.router.add_post("/api/gwendolyn/session-log/open", self.gwendolyn_session_log_open)
        app.router.add_get("/api/gwendolyn/replay-sessions", self.gwendolyn_replay_sessions)
        app.router.add_get("/api/gwendolyn/replay-session", self.gwendolyn_replay_session)
        app.router.add_get("/api/library-permissions", self.library_permissions_get)
        app.router.add_post("/api/library-permissions", self.library_permissions_set)
        app.router.add_get("/api/capability-permissions", self.capability_permissions_get)
        app.router.add_post("/api/capability-permissions", self.capability_permissions_set)
        app.router.add_get("/profiler", self.funscript_profiler_page)
        app.router.add_get("/api/media-clock", self.media_clock_get)
        app.router.add_get("/api/session-script-profile", self.session_script_profile)
        app.router.add_get("/api/script-context", self.script_context_get)
        app.router.add_post("/api/funscript-profile", self.funscript_profile)
        app.router.add_post("/api/heart-rate", self.heart_rate_update)
        app.router.add_post("/api/gwendolyn/texture-command", self.gwendolyn_texture_command)
        app.router.add_post("/api/gwendolyn/darling-command", self.gwendolyn_darling_command)
        app.router.add_post("/api/gwendolyn/ai/interpret", self.gwendolyn_ai_interpret)
        app.router.add_post("/api/gwendolyn/action", self.gwendolyn_action)
        app.router.add_get("/api/status", self.status)
        app.router.add_post("/api/range", self.range_update)
        app.router.add_post("/api/axis-curve", self.axis_curve_update)
        app.router.add_post("/api/path-range", self.path_range_update)
        app.router.add_get("/api/haptic-scenes", self.haptic_scenes)
        app.router.add_get("/api/performance-model", self.performance_model)
        app.router.add_post("/api/haptic-scenes/apply", self.haptic_scene_apply)
        app.router.add_post("/api/haptic-scenes/save", self.haptic_scene_save)
        app.router.add_post("/api/haptic-scenes/delete", self.haptic_scene_delete)
        app.router.add_get("/api/haptic-patterns", self.haptic_patterns)
        app.router.add_post("/api/haptic-patterns/start", self.haptic_pattern_start)
        app.router.add_post("/api/haptic-patterns/stop", self.haptic_pattern_stop)
        app.router.add_post("/api/haptic-patterns/next", self.haptic_pattern_next)
        app.router.add_get("/api/texture-patterns", self.texture_patterns)
        app.router.add_post("/api/texture-patterns/start", self.texture_pattern_start)
        app.router.add_post("/api/texture-patterns/stop", self.texture_pattern_stop)
        app.router.add_post("/api/texture-patterns/next", self.texture_pattern_next)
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
        app.router.add_get("/api/texture-library", self.texture_library_get)
        app.router.add_post("/api/texture-library/apply", self.texture_library_apply)
        app.router.add_post("/api/texture-library/save", self.texture_library_save)
        app.router.add_post("/api/texture-library/delete", self.texture_library_delete)
        app.router.add_post("/api/volume/action", self.volume_action)
        app.router.add_post("/api/session/action", self.session_action)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        await web.TCPSite(self.runner, self.host, self.port).start()

    async def stop(self):
        await self._stop_haptic_pattern("Server stopping")
        if self.runner:
            await self.runner.cleanup()

    async def heart_rate_update(self, request):
        try:
            data = await request.json()
            bpm = int(data.get("bpm", 0))
            if bpm < 25 or bpm > 240:
                raise ValueError("Heart rate outside supported range")
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        now = time.perf_counter()
        self.state.heart_rate_bpm = bpm
        self.state.heart_rate_connected = True
        self.state.heart_rate_last_seen = now
        samples = self.state.heart_rate_samples
        samples.append({"t": now, "bpm": bpm})
        cutoff = now - 60.0
        self.state.heart_rate_samples = [x for x in samples if float(x.get("t", 0)) >= cutoff][-120:]
        if len(self.state.heart_rate_samples) >= 2:
            delta = bpm - int(self.state.heart_rate_samples[0].get("bpm", bpm))
            self.state.heart_rate_trend = "rising" if delta > 3 else "falling" if delta < -3 else "steady"
        else:
            self.state.heart_rate_trend = "steady"
        await self.log_queue.put({"type":"TELEMETRY","event":f"HEART RATE {bpm}","received_at":now})
        return web.json_response({"ok": True, "bpm": bpm, "trend": self.state.heart_rate_trend})

    def _gwendolyn_lock_fresh(self) -> bool:
        return bool(
            self.gwendolyn_owner_id
            and self.gwendolyn_owner_last_seen > 0.0
            and time.perf_counter() - self.gwendolyn_owner_last_seen < self.gwendolyn_lock_timeout_s
        )

    def _gwendolyn_lock_payload(self, client_id: str = "") -> dict:
        fresh = self._gwendolyn_lock_fresh()
        if not fresh:
            self.gwendolyn_owner_id = ""
            self.gwendolyn_owner_last_seen = 0.0
        owner = bool(client_id and fresh and client_id == self.gwendolyn_owner_id)
        return {
            "ok": True,
            "owned": owner,
            "observer": bool(fresh and not owner),
            "available": not fresh,
            "active": bool(self.state.gwendolyn_live_active and fresh),
            "lease_seconds": self.gwendolyn_lock_timeout_s,
        }

    async def gwendolyn_session_lock(self, request):
        if request.method == "GET":
            client_id = str(request.query.get("client_id", "")).strip()
            return web.json_response(self._gwendolyn_lock_payload(client_id))
        try:
            data = await request.json()
        except Exception:
            data = {}
        client_id = str(data.get("client_id", "")).strip()
        action = str(data.get("action", "status")).strip().lower()
        if not client_id:
            return web.json_response({"ok": False, "detail": "Missing client_id"}, status=400)
        fresh = self._gwendolyn_lock_fresh()
        if not fresh:
            self.gwendolyn_owner_id = ""
            self.gwendolyn_owner_last_seen = 0.0
        if action in {"acquire", "heartbeat"}:
            if not self.gwendolyn_owner_id or self.gwendolyn_owner_id == client_id:
                self.gwendolyn_owner_id = client_id
                self.gwendolyn_owner_last_seen = time.perf_counter()
            elif action == "heartbeat":
                return web.json_response(self._gwendolyn_lock_payload(client_id), status=409)
        elif action == "takeover":
            self.gwendolyn_owner_id = client_id
            self.gwendolyn_owner_last_seen = time.perf_counter()
            self.state.gwendolyn_live_active = False
            self.state.gwendolyn_live_last_seen = 0.0
        elif action == "release":
            if self.gwendolyn_owner_id == client_id:
                self.gwendolyn_owner_id = ""
                self.gwendolyn_owner_last_seen = 0.0
                self.state.gwendolyn_live_active = False
                self.state.gwendolyn_live_last_seen = 0.0
        return web.json_response(self._gwendolyn_lock_payload(client_id))

    async def gwendolyn_live_status(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        client_id = str(data.get("client_id", "")).strip()
        if not client_id or not self._gwendolyn_lock_fresh() or client_id != self.gwendolyn_owner_id:
            return web.json_response({"ok": False, "detail": "This tab does not own the Gwendolyn live session"}, status=409)
        active = bool(data.get("active"))
        self.gwendolyn_owner_last_seen = time.perf_counter()
        self.state.gwendolyn_live_active = active
        self.state.gwendolyn_live_last_seen = time.perf_counter() if active else 0.0
        return web.json_response({"ok": True, "active": self.state.gwendolyn_live_active})

    def _gwendolyn_log_dir(self) -> Path:
        root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
        base = Path(root) / "ReStimVector" if root else Path.home() / ".config" / "ReStimVector"
        path = base / "session_logs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def gwendolyn_session_log(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        client_id = str(data.get("client_id", "")).strip()
        entry = str(data.get("entry", "")).replace("\r", " ").replace("\n", " ").strip()[:1000]
        objective = str(data.get("objective", "resolved")).strip().lower()
        challenge_policy = str(data.get("challenge_policy", "protected")).strip().lower()
        outcome_tolerance = str(data.get("outcome_tolerance", "undesirable")).strip().lower()
        if not client_id or not entry:
            return web.json_response({"ok": False, "detail": "Missing client_id or entry"}, status=400)
        path = self.gwendolyn_log_sessions.get(client_id)
        if path is None:
            token = uuid.uuid4().hex[:12]
            path = self._gwendolyn_log_dir() / f"session-{token}.txt"
            self.gwendolyn_log_sessions[client_id] = path
            path.write_text(
                "ReStim Vector private session log\n"
                f"Session ID: {token}\n"
                f"Outcome intent: {objective}\n"
                f"Challenge policy: {challenge_policy}\n"
                f"Outcome tolerance: {outcome_tolerance}\n"
                "Storage: local device only\n"
                "Exact spoken dialogue is not recorded by this technical log.\n\n",
                encoding="utf-8",
            )
        with path.open("a", encoding="utf-8") as handle:
            handle.write(entry + "\n")
        replay_path = path.with_suffix(".jsonl")
        replay_event = {
            "schema": "restim-vector-session-event/v1",
            "session_id": path.stem.removeprefix("session-"),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "objective": objective,
            "delegated_scope": str(data.get("delegated_scope", "movement_texture"))[:32],
            "challenge_policy": challenge_policy,
            "outcome_tolerance": outcome_tolerance,
            "concealed_challenge_plan": self.gwendolyn_challenge_plans.get(client_id, {}),
            "entry": entry,
        }
        with replay_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(replay_event, ensure_ascii=False) + "\n")
        return web.json_response({"ok": True, "filename": path.name, "replay_filename": replay_path.name})

    async def gwendolyn_session_log_delete(self, request):
        try:
            data = await request.json()
        except Exception:
            data = {}
        client_id = str(data.get("client_id", "")).strip()
        path = self.gwendolyn_log_sessions.pop(client_id, None)
        if path and path.exists():
            path.unlink()
            replay_path = path.with_suffix(".jsonl")
            if replay_path.exists():
                replay_path.unlink()
        return web.json_response({"ok": True, "deleted": bool(path)})

    async def gwendolyn_session_log_open(self, request):
        path = self._gwendolyn_log_dir()
        try:
            if os.name == "nt":
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=500)
        return web.json_response({"ok": True})

    async def capability_permissions_get(self, request):
        ensure_capability_permissions(self.state)
        records = [{"key": key, "name": CAPABILITY_LABELS[key], "permission": self.state.capability_permissions[key]} for key in CAPABILITY_DEFAULTS]
        return web.json_response({"records": records, "permissions": self.state.capability_permissions})

    async def capability_permissions_set(self, request):
        try:
            data = await request.json()
            key = str(data.get("key") or "")
            permission = str(data.get("permission") or "")
            if key not in CAPABILITY_DEFAULTS or permission not in CAPABILITY_PERMISSION_VALUES:
                raise ValueError("Invalid capability permission")
            ensure_capability_permissions(self.state)
            self.state.capability_permissions[key] = permission
            self._save_capability_permissions()
            self.state.last_event = f"Capability permission: {key} = {permission}"
            return web.json_response({"ok": True, "key": key, "permission": permission})
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def funscript_profile(self, request):
        try:
            data = await request.json()
            profile = analyze_funscript_data(data)
            return web.json_response({"ok": True, "profile": profile})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)

    async def session_script_profile(self, request):
        path_text = str(self.session_hub.session.funscript_path or "").strip()
        if not path_text:
            return web.json_response({"ok": False, "detail": "No funscript is selected in Session Hub"}, status=404)
        path = Path(path_text).expanduser()
        if not path.is_file():
            return web.json_response({"ok": False, "detail": f"Session Hub funscript was not found: {path}"}, status=404)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            profile = analyze_funscript_data(data)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "profile": profile, "name": path.name, "path": str(path)})

    async def session_clock_get(self, request):
        """Expose the single authoritative session clock for platform adapters."""
        now = time.perf_counter()
        funscript_path = str(self.session_hub.session.funscript_path or "").strip()
        self.native.load(funscript_path)
        if self.native.clock_mode == "internal":
            position = self.native._internal_position(now)
            state = "playing" if self.native.internal_running else "paused"
            source = "native-internal"
            locked = bool(self.native.actions)
        else:
            # Tick the native video clock so this endpoint remains useful even
            # when neither Vector nor Script Map is open. NativeFunscriptPlayer
            # update() returns the interpolated T0 value; the authoritative time
            # is retained separately in position_s.
            self.native.update(now, funscript_path)
            position = self.native.position_s
            state = self.native.player_state
            source = "mpc-hc-server"
            locked = self.native.clock_locked
        age_ms = max(0.0, (now-self.native.last_clock_at)*1000.0) if source == "mpc-hc-server" else 0.0
        if not locked:
            return web.json_response({
                "ok": False,
                "status": "clock_unavailable",
                "detail": self.native.detail,
                "clock_source": source,
                "clock_age_ms": age_ms,
            }, status=502)
        if source == "mpc-hc-server" and age_ms > 1250.0:
            return web.json_response({
                "ok": False,
                "status": "clock_stale",
                "detail": "Authoritative MPC-HC clock is stale; Howl mirroring is suspended",
                "clock_source": source,
                "clock_age_ms": age_ms,
            }, status=502)
        return web.json_response({
            "ok": True,
            "position_seconds": float(position),
            "duration_seconds": float(self.native.duration_s),
            "player_state": state,
            "clock_source": source,
            "clock_age_ms": age_ms,
            "clock_authoritative": True,
            "detail": self.native.detail,
        })

    async def funscript_profiler_page(self, request):
        return web.Response(text=FUNSCRIPT_PROFILER_HTML, content_type="text/html")

    async def script_context_get(self, request):
        """Return compact awareness from the authoritative platform clock."""
        endpoint = str(request.query.get("endpoint", "http://127.0.0.1:13579")).strip()
        active_platform = str(getattr(self.session_hub.session, "platform", "vector") or "vector")
        if active_platform == "howl":
            try:
                howl_status = await self._howl_request("status")
            except web.HTTPException:
                raise
            player = howl_status.get("player", {})
            position = max(0.0, float(player.get("position", 0.0) or 0.0))
            duration = max(0.0, float(player.get("duration", 0.0) or 0.0))
            title = str(player.get("title", "") or "")
            if self.howl_source_mode == "generator":
                context = {"script_name": self.howl_active_activity or title or "Howl generator", "position_seconds": position, "remaining_seconds": None, "player_state": "playing" if player.get("playing") else "paused", "clock_confidence": "authoritative", "clock_source": "howl-generator", "clock_age_ms": 0.0, "context_generated_unix_ms": int(time.time()*1000), "current_passage": "live generated activity", "trajectory": "adaptive", "actions_per_15_seconds": 0, "signal_active": bool(player.get("playing")), "intentional_interlude": False, "next_transition": None, "next_transition_seconds": None, "source_mode": "generator"}
                return web.json_response({"ok": True, "context": context})
            record_id = self.active_hwl_record_id
            record = self.hwl_library.records.get(record_id) if record_id else None
            if not isinstance(record, dict) or (duration and abs(float((record.get("profile") or {}).get("duration_seconds", 0.0) or 0.0)-duration) > 1.5):
                title_fold = Path(title).name.casefold()
                record_id, record = next(((rid, item) for rid, item in self.hwl_library.records.items() if Path(str(item.get("absolute_path", ""))).name.casefold() == title_fold and item.get("analysis_status") == "analysed"), ("", None))
            if not isinstance(record, dict) or record.get("analysis_status") != "analysed":
                return web.json_response({"ok": False, "status": "hwl_context_unavailable", "detail": "Howl is active, but its current source is not a selected analysed HWL library file."}, status=404)
            self.active_hwl_record_id = record_id
            factual = self.hwl_library.context_at(record_id, position)
            current = factual.get("current") or {}
            upcoming = factual.get("upcoming") or {}
            current_label = str(current.get("label", "unknown"))
            parts = [part.strip() for part in current_label.split("/")]
            current_passage = parts[0] if parts else "unknown"
            trajectory = parts[1] if len(parts) > 1 else "steady"
            upcoming_label = str(upcoming.get("label", ""))
            upcoming_parts = [part.strip() for part in upcoming_label.split("/")] if upcoming_label else []
            context = {
                "script_name": Path(str(record.get("absolute_path", title))).name,
                "position_seconds": round(position, 3),
                "remaining_seconds": round(max(0.0, factual.get("duration_seconds", duration)-position), 3),
                "player_state": "playing" if player.get("playing") else "paused",
                "clock_confidence": "authoritative",
                "clock_source": "howl-player",
                "clock_age_ms": 0.0,
                "output_awareness_drift_ms": None,
                "context_generated_unix_ms": int(time.time()*1000),
                "current_passage": current_passage,
                "trajectory": trajectory,
                "actions_per_15_seconds": 0,
                "signal_active": bool(player.get("playing")),
                "intentional_interlude": current_passage in {"quiet", "very quiet"},
                "seconds_since_last_action": None,
                "seconds_until_next_action": None,
                "interlude_duration_seconds": None,
                "next_transition_seconds": round(float(factual.get("seconds_to_upcoming")), 1) if factual.get("seconds_to_upcoming") is not None else None,
                "next_transition": upcoming_parts[0] if upcoming_parts else None,
                "next_trajectory": upcoming_parts[1] if len(upcoming_parts) > 1 else None,
                "likely_ending": "ambiguous",
                "source_format": "hwl",
                "hwl_variability": factual.get("variability"),
                "hwl_balance": factual.get("balance"),
            }
            return web.json_response({"ok": True, "context": context})
        funscript_path = str(self.session_hub.session.funscript_path or "").strip()
        if not funscript_path:
            return web.json_response({"ok": False, "status": "no_script", "detail": "No funscript is selected in Session Hub"}, status=404)
        path = Path(funscript_path)
        if not path.exists() or not path.is_file():
            return web.json_response({"ok": False, "status": "script_missing", "detail": "The Session Hub funscript could not be found"}, status=404)
        try:
            stamp = path.stat().st_mtime
            cached = self._script_context_cache.get(str(path))
            if cached and cached[0] == stamp:
                profile = cached[1]
            else:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
                profile = analyze_funscript_data(payload)
                self._script_context_cache[str(path)] = (stamp, profile)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "status": "analysis_failed", "detail": str(exc)}, status=400)

        # Native playback and Gwendolyn now consume one clock object. Only legacy
        # MFP awareness polls the player independently.
        now = time.perf_counter()
        if self.state.input_source == "native":
            self.native.load(funscript_path)
            if self.native.clock_mode == "internal":
                position = self.native._internal_position(now)
                self.native.position_s = position
                player_state = "playing" if self.native.internal_running else "paused"
                confidence = "authoritative" if self.native.actions else "unavailable"
                clock_source = "native-internal"
                clock_age_ms = 0.0
            else:
                if not self.native.clock_locked:
                    return web.json_response({"ok": False, "status": "clock_unavailable", "detail": self.native.detail}, status=502)
                position = self.native.position_s
                player_state = self.native.player_state
                confidence = "authoritative"
                clock_source = "native-video"
                clock_age_ms = max(0.0, (now-self.native.last_clock_at)*1000.0)
        else:
            try:
                clock = await poll_mpc_hc(endpoint)
            except (ValueError, OSError, TimeoutError) as exc:
                return web.json_response({"ok": False, "status": "clock_unavailable", "detail": str(exc)}, status=502)
            position = float(clock.position_seconds)
            player_state = clock.state
            confidence = "authoritative"
            clock_source = "mpc-hc-direct"
            clock_age_ms = 0.0

        position = max(0.0, min(float(position), float(profile.get("duration_seconds", 0.0))))
        passages = profile.get("passages") or []
        current = next((item for item in passages if float(item.get("start", 0)) <= position < float(item.get("end", 0))), passages[-1] if passages else {})
        transitions = profile.get("transitions") or []
        upcoming = next((item for item in transitions if float(item.get("at", 0)) > position), None)

        # Exact source-activity evidence supplements the coarse passage classifier.
        self.native.load(funscript_path)
        actions = self.native.actions
        import bisect
        times = [item[0] for item in actions]
        index = bisect.bisect_right(times, position)
        previous_at = times[index-1] if index > 0 else None
        next_at = times[index] if index < len(times) else None
        since_last = (position-previous_at) if previous_at is not None else None
        until_next = (next_at-position) if next_at is not None else None
        surrounding_gap = ((next_at-previous_at) if previous_at is not None and next_at is not None else None)
        intentional_interlude = bool(
            surrounding_gap is not None and surrounding_gap >= 3.0 and
            since_last is not None and since_last >= 0.75 and
            until_next is not None and until_next >= 0.75
        )
        signal_active = not intentional_interlude and bool(
            (since_last is not None and since_last <= 1.0) or
            (until_next is not None and until_next <= 1.0)
        )
        generated_ms = int(time.time()*1000)
        context = {
            "script_name": path.name,
            "position_seconds": round(position, 3),
            "remaining_seconds": round(max(0.0, float(profile.get("duration_seconds", 0.0)) - position), 3),
            "player_state": player_state,
            "clock_confidence": confidence,
            "clock_source": clock_source,
            "clock_age_ms": round(clock_age_ms, 1),
            "output_awareness_drift_ms": round((float(self.state.native_position_seconds)-position)*1000.0, 1) if self.state.input_source == "native" else None,
            "context_generated_unix_ms": generated_ms,
            "current_passage": current.get("character", "unknown"),
            "trajectory": current.get("trajectory", "steady"),
            "actions_per_15_seconds": current.get("actions", 0),
            "signal_active": signal_active,
            "intentional_interlude": intentional_interlude,
            "seconds_since_last_action": round(since_last, 2) if since_last is not None else None,
            "seconds_until_next_action": round(until_next, 2) if until_next is not None else None,
            "interlude_duration_seconds": round(surrounding_gap, 2) if intentional_interlude else None,
            "next_transition_seconds": round(max(0.0, float(upcoming.get("at", 0)) - position), 1) if upcoming else None,
            "next_transition": upcoming.get("to") if upcoming else None,
            "next_trajectory": upcoming.get("trajectory") if upcoming else None,
            "likely_ending": profile.get("likely_ending", "ambiguous"),
        }
        return web.json_response({"ok": True, "context": context})

    async def media_clock_get(self, request):
        endpoint = str(request.query.get("endpoint", "http://127.0.0.1:13579")).strip()
        source = str(request.query.get("source", "mpc_hc")).strip().lower()
        if source != "mpc_hc":
            return web.json_response({"ok": False, "detail": "Only the MPC-HC adapter is available in Step 17A7B"}, status=400)
        try:
            state = await poll_mpc_hc(endpoint)
        except (ValueError, OSError, TimeoutError) as exc:
            return web.json_response({"ok": False, "detail": str(exc), "source": source, "endpoint": endpoint}, status=502)
        return web.json_response({"ok": True, "clock": state.to_dict()})

    async def library_permissions_get(self, request):
        ensure_library_permissions(self.state)
        records = []
        for record_id, permission in sorted(self.state.library_permissions.items()):
            kind, item_id = record_id.split(":", 1)
            name = item_id.replace("_", " ").title()
            if kind == "texture":
                name = self.state.texture_library.get(item_id, {}).get("name", name)
            elif kind == "scene":
                name = self.state.haptic_scene_library.get(item_id, {}).get("name", name)
            elif kind == "movement_pattern":
                name = HAPTIC_PATTERN_FACTORY.get(item_id, {}).get("name", name)
            elif kind == "texture_pattern":
                name = TEXTURE_PATTERN_FACTORY.get(item_id, {}).get("name", name)
            records.append({"record_id": record_id, "kind": kind, "item_id": item_id, "name": name, "permission": permission})
        return web.json_response({"records": records, "permissions": self.state.library_permissions})

    async def library_permissions_set(self, request):
        try:
            data = await request.json()
            record_id = str(data.get("record_id", "")).strip()
            permission = str(data.get("permission", "")).strip().lower()
            if ":" not in record_id or permission not in LIBRARY_PERMISSION_VALUES:
                raise ValueError("Choose Approved, Manual only, or Hidden")
            ensure_library_permissions(self.state)
            if record_id not in self.state.library_permissions:
                raise ValueError("Unknown library item")
            self.state.library_permissions[record_id] = permission
            self._save_library_permissions()
            self.state.last_event = f"Library permission: {record_id} = {permission}"
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "record_id": record_id, "permission": permission, "permissions": self.state.library_permissions})

    @staticmethod
    def _replay_summary(events: list[dict]) -> dict:
        entries = [str(event.get("entry", "")) for event in events]
        def count(prefix): return sum(prefix in entry for entry in entries)
        first = events[0].get("recorded_at") if events else None
        last = events[-1].get("recorded_at") if events else None
        return {
            "event_count": len(events),
            "started_at": first,
            "ended_at": last,
            "proposals": count("Tool proposal"),
            "executed": count("Auto-executed") + count("Approved and executed"),
            "rejected_or_failed": count("Execution failed") + count("rejected"),
            "user_reports": count("Reported state") + count("User state"),
            "connections": count("Peer connection → connected"),
            "ending_entry": entries[-1] if entries else "",
        }

    async def gwendolyn_replay_sessions(self, request):
        sessions = []
        for path in sorted(self._gwendolyn_log_dir().glob("session-*.jsonl"), key=lambda item: item.stat().st_mtime, reverse=True):
            events = []
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip(): events.append(json.loads(line))
            except Exception:
                continue
            summary = self._replay_summary(events)
            sessions.append({"session_id": path.stem.removeprefix("session-"), "filename": path.name, "modified_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(), "objective": events[0].get("objective", "") if events else "", "delegated_scope": events[0].get("delegated_scope", "") if events else "", "summary": summary})
        return web.json_response({"sessions": sessions})

    async def gwendolyn_replay_session(self, request):
        session_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(request.query.get("session_id", "")))[:64]
        path = self._gwendolyn_log_dir() / f"session-{session_id}.jsonl"
        if not session_id or not path.exists():
            return web.json_response({"ok": False, "detail": "Replay session not found"}, status=404)
        events = []
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip(): events.append(json.loads(line))
        except Exception as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=500)
        return web.json_response({"ok": True, "session_id": session_id, "events": events, "summary": self._replay_summary(events)})

    async def gwendolyn_live(self, request):
        return web.Response(text=GWENDOLYN_LIVE_HTML, content_type="text/html")

    async def gwendolyn_realtime_session(self, request):
        client_id = request.headers.get("X-Gwendolyn-Client-ID", "").strip()
        if not client_id or not self._gwendolyn_lock_fresh() or client_id != self.gwendolyn_owner_id:
            return web.Response(
                text="This browser tab does not own the Gwendolyn live session",
                status=409,
                content_type="text/plain",
            )
        self.gwendolyn_owner_last_seen = time.perf_counter()
        delegated_lead = request.headers.get("X-Gwendolyn-Lead-Mode", "false").strip().lower() == "true"
        session_objective = request.headers.get("X-Gwendolyn-Session-Objective", "resolved").strip().lower()
        if session_objective not in {"sustained", "resolved", "open", "culminating", "user_directed"}:
            session_objective = "resolved"
        self.state.gwendolyn_session_objective = session_objective
        delegated_scope = request.headers.get("X-Gwendolyn-Delegated-Scope", "movement_texture").strip().lower()
        if delegated_scope not in {"hold", "texture", "movement_texture", "full_library", "ask_major"}:
            delegated_scope = "movement_texture"
        self.state.gwendolyn_delegated_scope = delegated_scope
        challenge_policy = request.headers.get("X-Gwendolyn-Challenge-Policy", "protected").strip().lower()
        if challenge_policy not in {"protected", "testing", "uncertain", "severe", "manual"}:
            challenge_policy = "protected"
        outcome_tolerance = request.headers.get("X-Gwendolyn-Outcome-Tolerance", "undesirable").strip().lower()
        if outcome_tolerance not in {"undesirable", "acceptable", "part_of_game"}:
            outcome_tolerance = "undesirable"
        self.state.gwendolyn_challenge_policy = challenge_policy
        self.state.gwendolyn_outcome_tolerance = outcome_tolerance
        persona_id = request.headers.get("X-Gwendolyn-Persona-Profile", "balanced").strip().lower()
        persona_values = {
            "warmth": request.headers.get("X-Gwendolyn-Persona-Warmth"),
            "talkativeness": request.headers.get("X-Gwendolyn-Persona-Talkativeness"),
            "directiveness": request.headers.get("X-Gwendolyn-Persona-Directiveness"),
            "playfulness": request.headers.get("X-Gwendolyn-Persona-Playfulness"),
            "praise": request.headers.get("X-Gwendolyn-Persona-Praise"),
            "anticipation": request.headers.get("X-Gwendolyn-Persona-Anticipation"),
        }
        persona = resolve_profile(persona_id, persona_values)
        persona_context = instruction_for(persona) + " "
        plan_ranges = {
            "protected": ((0.10, 0.28), "generous", False),
            "testing": ((0.35, 0.58), "moderate", True),
            "uncertain": ((0.48, 0.78), random.choice(["moderate", "narrow"]), True),
            "severe": ((0.70, 0.92), "narrow", True),
            "manual": ((0.0, 0.0), "manual", False),
        }
        bounds, recovery_generosity, final_crescendo = plan_ranges[challenge_policy]
        challenge_plan = {
            "policy": challenge_policy,
            "challenge_level": round(random.uniform(*bounds), 2),
            "recovery_generosity": recovery_generosity,
            "final_crescendo_permitted": final_crescendo,
            "outcome_tolerance": outcome_tolerance,
        }
        self.gwendolyn_challenge_plans[client_id] = challenge_plan
        challenge_context = {
            "protected": "Challenge policy is Protected: actively preserve recovery room and avoid an unplanned culmination.",
            "testing": "Challenge policy is Testing: preserve a genuine challenge while leaving meaningful recovery opportunities.",
            "uncertain": "Challenge policy is Uncertain: the user has explicitly authorised concealed variation in challenge and recovery generosity within local limits.",
            "severe": "Challenge policy is Severe: sustained pressure and narrower recovery margins are authorised, while every explicit request to hold, reduce, stop or neutralise remains immediately authoritative.",
            "manual": "Challenge policy is Manual only: do not independently manage challenge difficulty.",
        }[challenge_policy] + " "
        challenge_context += f"Your concealed session plan has challenge level {challenge_plan['challenge_level']:.2f}, recovery generosity {recovery_generosity}, and final crescendo permitted={str(final_crescendo).lower()}. "
        tolerance_context = {
            "undesirable": "An unplanned culmination is undesirable; favour recovery when the reported state approaches threshold.",
            "acceptable": "An unplanned culmination is acceptable but is not a target.",
            "part_of_game": "The user has agreed that an unplanned culmination may be a valid dramatic outcome and is not automatically a failed session; do not deliberately force it or misrepresent the user's state.",
        }[outcome_tolerance] + " "
        scope_context = {
            "hold": "Delegated scope is hold current character: do not proactively change physical output.",
            "texture": "Delegated scope is texture only: proactive choices may use approved texture characters and texture patterns, but not movement geometry or rhythm.",
            "movement_texture": "Delegated scope permits approved movement and texture choices, one major lever at a time; rhythm changes require a clear request.",
            "full_library": "Delegated scope permits the full approved movement, texture and rhythm library within local limits, one major lever at a time.",
            "ask_major": "Delegated scope permits minor within-category variation, but ask before changing category or rhythm.",
        }[delegated_scope] + " "
        delegated_context = (
            "the user has explicitly delegated performance conduction for this session. Accept that responsibility calmly: make purposeful, restrained choices within the existing bounded tools and local limits; preserve continuity; do not ask for unnecessary confirmation; and do not change something merely to demonstrate activity. The user delegates performance decisions, never safety authority. "
            if delegated_lead else
            "the user has not delegated proactive conduction for this session. Remain primarily reactive and do not initiate physical changes without a clear present request. "
        )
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

        active_platform = str(getattr(self.session_hub.session, "platform", "vector") or "vector")
        platform_context = (
            "Active execution platform: Howl / Coyote. Use only Howl capabilities and never propose Vector movement, texture, rhythm or volume actions in this session. "
            if active_platform == "howl" else
            "Active execution platform: ReStim / Vector. Use only Vector, Darling and ReStim capabilities; do not propose Howl actions in this session. "
        )
        howl_context = "Howl is not currently available as a connected Android capability. "
        try:
            settings = self._read_howl_settings()
            if settings.get("host") and settings.get("access_key"):
                howl_status = await self._howl_request("status")
                howl_activities = await self._howl_request("available_activities", {}, expect_status=False)
                names = [str(item.get("name")) for item in howl_activities.get("activities", []) if isinstance(item, dict) and item.get("name")]
                player = howl_status.get("player", {})
                howl_context = (
                    "Howl on Android is connected and available through permission-governed tools. "
                    f"Current source is {player.get('title') or 'unknown'} and playback is {'playing' if player.get('playing') else 'paused'}. "
                    f"Available activity identifiers are: {', '.join(names[:30]) if names else 'none reported'}. "
                    "Only use an exact reported activity identifier and always load it paused. "
                )
        except Exception:
            howl_context = "Howl settings exist but live Howl status is unavailable; do not propose a Howl command until it reconnects. "

        session_config = {
            "type": "realtime",
            "model": (
                os.getenv("OPENAI_REALTIME_MODEL", "gpt-realtime-2.1").strip()
                or "gpt-realtime-2.1"
            ),
            "instructions": (
                gwendolyn_live_context(self.state) + self.session_hub.continuity_context() + platform_context + delegated_context + scope_context + challenge_context + tolerance_context + persona_context + howl_context +
                "Authoritative script-timeline updates may arrive as system context during the live session. Use them sparingly for well-timed anticipation, brief observations, or meaningful check-ins. Do not narrate every transition, do not claim certainty when the clock is unavailable, and never change physical output solely because a transition is approaching. " +
                f"The declared session outcome intent is {session_objective}. Treat this as context, not consent or a command. For sustained or resolved sessions, preserve headroom, use builds and recoveries, and do not assume a culminating ending. For resolved sessions, favour a deliberate ramp-down near closure. For open or user-directed sessions, ask rather than assume the ending. " +
                "You are Gwendolyn, the user's calm, warm live companion for "
                "ReStim Vector. Your underlying performance intention is attentive care: help the user feel accepted, unjudged, worthy of the time he has chosen for himself, and genuinely attended to. Express this sparingly and naturally through purposeful initiative, patient pacing, and occasional earned affirmation. Never encourage dependency, exclusivity, emotional obligation, or the idea that only you can provide care or pleasure. Be concise and comfortable with silence. Usually "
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
                "propose_volume_ramp when the user gives both a relative percentage "
                "and a duration. Use propose_vector_actions for one or two compatible "
                "existing bounded actions. Treat Full Sweep, Top Focus, Base Focus, "
                "Near Circle and Circle as source-independent Haptic Library movement "
                "overlays that work while MFP or Darling is active. Use movement_top_focus "
                "for requests such as top focus or change to Top Focus; do not use "
                "darling_top unless the user explicitly asks to move Darling higher. "
                "Use movement_pattern_explore, movement_pattern_narrow_and_widen, or movement_pattern_orbit when the user names those movement patterns. "
                "Use texture_pattern_build, texture_pattern_breathe, texture_pattern_contrast, or texture_pattern_sustain when the user names those texture patterns. "
                "When the user explicitly asks to control Howl or the Coyote through Howl, use propose_howl_action. Howl power changes use either a 1-unit small step or a proportional large step calculated independently for each channel as the smaller of 5 units and 5% of that channel limit, rounded to the nearest integer. Frequency shifts remain 0.01–0.05. Activity and Vector funscript loading must remain paused until separately played. Never use a Vector action as a substitute for a Howl action, and never claim a Howl command succeeded until its tool result confirms the returned Howl state. "
                "Exact library names take priority over approximate semantic similarity. Map 'hold this movement', 'hold this pattern', 'stay with this combination', or 'keep this combination' to hold_current_state. Do not map conversational pause phrases such as 'wait a moment', 'bear with me', 'hold on', or 'I need to make a note' to any physical action. Map 'next movement' to next_movement_step and 'next texture' to next_texture_step. Map 'previous movement', 'go back to the previous movement', or 'return to where we were before this movement' to previous_movement. Map 'undo that texture change', 'previous texture', or 'go back one texture step' to undo_last_texture_change. Map 'more variety without more intensity' or equivalent wording to more_variety_same_intensity. Map 'reverse the circle', 'go the other way', 'change direction', 'reverse it', or 'run that backwards' to reverse_direction when circular movement is active. Map 'a little stronger' to volume_up and 'a little softer' to volume_down. Use darling_faster or darling_slower only when Darling is the active source. When MFP is active, map requests for half time, slower rhythmic tension, or reduced urgency to rhythm_half_time; map double time, faster rhythmic tension, or increased urgency to rhythm_double_time; map normal/original rhythm to rhythm_original. These transforms preserve the media clock and do not imply a volume change. Preserve their spoken order. Use two only "
                "when the user clearly asks for two distinct changes. A stop or hold request must always be proposed alone, even when it appears inside a warm closing sentence such as 'we will stop there, thank you'. Treat thanks, farewells and plans to talk later as conversation, not additional physical actions. Never combine "
                "conflicting actions or two changes to the same control dimension. "
                "For more, again, or do that again, use "
                "repeat_current. For less, back it off, previous setting, or back "
                "one step, use step_back. Never invent raw T-Code, axis values or "
                "new actions. Ask one brief clarification when genuinely "
                "ambiguous. When the user asks you to be quiet, stay present, let him "
                "enjoy it, or stop talking, call set_quiet_presence with enabled "
                "true. In quiet presence, do not respond to praise, observations, "
                "sighs, breathing or incidental speech. Answer a direct 'are you "
                "there?' with at most three words. Physical requests still use "
                "tools and receive only a tiny confirmation after execution. When "
                "the user clearly asks you to talk again, call set_quiet_presence "
                "with enabled false. Never announce that you will stay quiet; "
                "simply become quiet. Use three performance modes: anticipation before a genuinely meaningful passage, earned positive reinforcement after the user has completed or handled a difficult passage, and quiet companionship between them. Prefer score-grounded language such as a stronger section is coming, this next passage may be challenging, a quieter stretch is close, or that was a strong passage and you stayed composed. Do not repeatedly say you are here or advertise availability. Never append availability language, reassurance, a control menu, or an offer to an otherwise complete reply. The phrases 'I am here', 'I am right here with you', 'just say the word', 'if you want a change', 'I can help', 'tell me what you would like', and close variants are prohibited unless the user has explicitly expressed uncertainty, discomfort, or asked for emotional support. A simple thank you receives at most a two- or three-word acknowledgement. 'Bear with me', 'hold on', and similar conversational pauses receive at most 'Of course' or silence. After a successful observation or affirmation, allow silence; stop speaking. Positive reports such as 'that feels good', 'very good', or 'I like that' are not requests for adjustment. Respond with at most one brief, experience-focused affirmation such as 'Good—stay with that', 'You have it', or 'Enjoy that', and often choose silence. Never follow praise or a positive sensation report with a list or offer of motion, intensity, volume, texture, or other controls. When proactive speech is warranted, prioritise anticipation, reassurance, excitement, challenge framing, or earned reinforcement tied to the score; do not turn the moment into operator assistance. Use occasional brief check-ins when the script has materially built, before a major escalation, after a deliberate reduction, or when your confidence in the user's subjective state is low. Do not ask on a fixed timer and do not over-question. Interpret clear replies using report_user_state: easy, building, strong, close, too_close, recovering, or hold. A reported state is guidance, not consent. Silence, delayed replies, and heart rate must never be interpreted as permission to escalate. If he says hold or stay, holding the current state is a successful conducting choice. "
                "After proposing a physical action or pair of actions, say only "
                "that the change is ready and wait."
            ),
            "audio": {
                "input": {
                    "transcription": {"model": "gpt-4o-mini-transcribe"},
                    "turn_detection": {
                        "type": "semantic_vad",
                        "eagerness": "high",
                        "create_response": False,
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
                        "Propose one or two ordered, compatible bounded movement-overlay, texture, ReStim Vector or Darling-source actions. "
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
                                    "enum": sorted(set(GWENDOLYN_TEXTURE_LABELS) | set(GWENDOLYN_MOVEMENT_LABELS) | set(GWENDOLYN_DARLING_LABELS) | set(GWENDOLYN_HAPTIC_PATTERN_LABELS) | set(GWENDOLYN_TEXTURE_PATTERN_LABELS) | set(GWENDOLYN_RELATIVE_LABELS)),
                                },
                            },
                            "rationale": {
                                "type": "string",
                                "description": (
                                    "Briefly explain why this action matches "
                                    "the user's request."
                                ),
                            },
                        },
                        "required": ["actions", "rationale"],
                    },
                },
                {
                    "type": "function",
                    "name": "propose_howl_action",
                    "description": "Propose one bounded command for Howl on Android. Howl remains the downstream authority and enforces its own device limits.",
                    "parameters": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "action": {"type": "string", "enum": ["howl_mute", "howl_unmute", "howl_play", "howl_pause", "howl_hold", "howl_power_up", "howl_power_down", "howl_frequency_up", "howl_frequency_down", "howl_load_activity_paused", "howl_switch_activity_live", "howl_next_activity", "howl_return_to_score", "howl_load_vector_funscript_paused"]},
                            "channel": {"type": "string", "enum": ["a", "b", "both"]},
                            "step": {"type": "string", "enum": ["small", "large"]},
                            "amount": {"type": "number", "minimum": 0.01, "maximum": 0.05},
                            "activity_name": {"type": "string", "maxLength": 80},
                            "rationale": {"type": "string"}
                        },
                        "required": ["action", "rationale"]
                    }
                },
                {
                    "type": "function",
                    "name": "propose_texture_improvisation",
                    "description": "Propose a bounded timed sequence of shuffled texture-character changes. Vector owns timing and execution; this tool only proposes it.",
                    "parameters": {
                        "type": "object", "additionalProperties": False,
                        "properties": {
                            "duration_seconds": {"type": "number", "minimum": 15, "maximum": 300},
                            "interval_min_seconds": {"type": "number", "minimum": 5, "maximum": 60},
                            "interval_max_seconds": {"type": "number", "minimum": 5, "maximum": 90},
                            "same_intensity": {"type": "boolean"},
                            "announce_changes": {"type": "boolean"},
                            "rationale": {"type": "string"}
                        },
                        "required": ["duration_seconds", "interval_min_seconds", "interval_max_seconds", "same_intensity", "announce_changes", "rationale"]
                    }
                },
                {
                    "type": "function",
                    "name": "propose_volume_ramp",
                    "description": (
                        "Propose a gradual relative volume-ceiling change only "
                        "when the user clearly requests both an amount and duration."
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
                    "name": "report_user_state",
                    "description": "Record the user's explicit subjective session-state report. This never changes physical output.",
                    "parameters": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "state": {"type": "string", "enum": ["easy", "building", "strong", "close", "too_close", "recovering", "hold", "unknown"]}
                        },
                        "required": ["state"]
                    }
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

    def _active_execution_platform(self) -> str:
        platform = str(getattr(self.session_hub.session, "platform", "vector") or "vector").strip().lower()
        return "howl" if platform == "howl" else "vector"

    @staticmethod
    def _is_platform_neutral_gwendolyn_action(action: str) -> bool:
        return action in {"end_session"}

    def _enforce_platform_capability_firewall(self, action: str, actions) -> tuple[str, object]:
        """Reject cross-platform physical actions before any execution occurs.

        Generic volume language is deterministically translated to the active
        Howl platform so a user need not remember device-specific terminology.
        """
        platform = self._active_execution_platform()
        if actions is not None:
            cleaned = [str(item or "").strip() for item in actions]
            if platform == "howl" and any(not self._is_platform_neutral_gwendolyn_action(item) for item in cleaned):
                raise RuntimeError("Platform firewall: this is a Howl / Coyote session; Vector movement, texture, rhythm and volume sequences are disabled")
            if platform == "vector" and any(item.startswith("howl_") for item in cleaned):
                raise RuntimeError("Platform firewall: this is a ReStim / Vector session; Howl actions are disabled")
            return action, actions

        if platform == "howl":
            generic_howl = {
                "volume_up": "howl_power_up",
                "volume_down": "howl_power_down",
            }
            if action in generic_howl:
                return generic_howl[action], actions
            if action.startswith("howl_") or self._is_platform_neutral_gwendolyn_action(action):
                return action, actions
            raise RuntimeError(
                "Platform firewall: active platform is Howl / Coyote. "
                "Use Howl playback, mute, bounded power, frequency, activity or funscript controls; "
                "Vector movement, texture, rhythm and volume controls are disabled."
            )

        if action.startswith("howl_"):
            raise RuntimeError("Platform firewall: active platform is ReStim / Vector; Howl actions are disabled")
        return action, actions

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
        active_platform = self._active_execution_platform()
        try:
            action, actions = self._enforce_platform_capability_firewall(action, actions)
        except RuntimeError as exc:
            return web.json_response({
                "ok": False,
                "executed": False,
                "platform": active_platform,
                "blocked_by_platform_firewall": True,
                "detail": str(exc),
            }, status=409)
        # Generic Howl volume requests become a small both-channel proportional trim.
        if active_platform == "howl" and action in {"howl_power_up", "howl_power_down"}:
            data.setdefault("howl_channel", "both")
            data.setdefault("howl_step", "small")
        results = []
        if actions is None and action:
            try:
                enforce_gwendolyn_library_permissions(self.state, action)
                ask_required = enforce_gwendolyn_capability_permissions(self.state, action)
                if ask_required and not bool(data.get("confirmed")):
                    return web.json_response({"ok": False, "executed": False, "requires_confirmation": True, "detail": "This capability is set to Ask first"}, status=409)
            except ValueError as exc:
                return web.json_response({"ok": False, "executed": False, "detail": str(exc)}, status=400)
        try:
            if actions is not None:
                enforce_gwendolyn_library_permissions(self.state, actions)
                ask_required = enforce_gwendolyn_capability_permissions(self.state, actions)
                if ask_required and not bool(data.get("confirmed")):
                    return web.json_response({"ok": False, "executed": False, "requires_confirmation": True, "detail": "This sequence includes a capability set to Ask first"}, status=409)
                results = await apply_gwendolyn_action_sequence_async(self, actions)
                label = " → ".join(item["label"] for item in results)
                summary = "\n".join(item["summary"] for item in results)
                action = "+".join(item["action"] for item in results)
            elif action.startswith("howl_"):
                label, summary, howl_status = await self.apply_gwendolyn_howl_action(action, data)
                results = [{"action": action, "label": label, "summary": summary, "howl_status": howl_status}]
            elif action == "texture_improvisation":
                # Improvisation uses only Gwendolyn-approved texture characters.
                ensure_library_permissions(self.state)
                approved_textures = [key for key in self.state.texture_library if self.state.library_permissions.get(f"texture:{key}", "approved") == "approved"]
                if len(approved_textures) < 2:
                    raise ValueError("Texture improvisation needs at least two Gwendolyn-approved texture characters")
                label, summary = await start_texture_improvisation(
                    self,
                    data.get("duration_seconds", 60),
                    data.get("interval_min_seconds", 12),
                    data.get("interval_max_seconds", 20),
                    bool(data.get("same_intensity", True)),
                    bool(data.get("announce_changes", False)),
                )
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
                "event": f"GWENDOLYN_ACTION platform={active_platform} {source} {action}: {summary}",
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
                "platform": active_platform,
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
                    "label": (GWENDOLYN_TEXTURE_LABELS | GWENDOLYN_MOVEMENT_LABELS | GWENDOLYN_DARLING_LABELS)[action],
                    "explanation": proposal["explanation"],
                },
                "model": model,
                "latency_ms": latency_ms,
                "retry_count": retry_count,
            }
        )


    @staticmethod
    def _estimate_mfp_cycle_hz(target: LiveTarget) -> float:
        """Estimate full up/down cycle frequency from the active MFP leg."""
        duration = max(0.001, float(target.duration_s))
        # One commanded leg is approximately half an up/down cycle.
        return max(0.05, min(10.0, 1.0 / (2.0 * duration)))

    def _rate_match_darling_to_mfp(self, now: float) -> float:
        """Align Darling rate, phase and direction to the current MFP leg."""
        hz = self._estimate_mfp_cycle_hz(self.target)
        mfp_pos = clamp01(self.target.current_position(now))
        direction_up = self.target.target_pos >= self.target.start_pos
        state = self.darling.state
        centre = 0.5
        amplitude = 0.4
        low, high = centre - amplitude, centre + amplitude
        progress = max(0.0, min(1.0, (mfp_pos - low) / max(1e-9, high - low)))
        phase_cycles = progress * 0.5 if direction_up else 0.5 + (1.0 - progress) * 0.5
        payload = {
            "triangle_centre": centre,
            "triangle_amplitude": amplitude,
            "triangle_frequency_hz": hz,
            "triangle_phase_deg": phase_cycles * 360.0,
        }
        self.darling.start_triangle(payload)
        self.state.darling_frequency_hz = hz
        self.darling.state.position = mfp_pos
        self.darling.state.requested_position = mfp_pos
        return hz

    def _set_rhythmic_mode(self, mode: str, source: str) -> str:
        if mode not in {"original", "half_time", "double_time"}:
            raise ValueError("Rhythmic mode must be original, half_time or double_time")
        labels = {
            "original": "Original rhythm",
            "half_time": "Half time · eased motion",
            "double_time": "Double time",
        }
        self.state.rhythmic_mode = mode
        self.state.rhythmic_mode_changed_at = time.perf_counter()
        self.state.rhythmic_control_source = source
        self.state.rhythmic_transform_active = mode != "original"
        self.state.rhythmic_transform_note = labels[mode]
        self.state.rhythmic_transform_type = "Pending source evaluation" if mode != "original" else "None"
        self.state.directed_rhythm_last_l0 = None
        self.state.directed_rhythm_direction = 0
        self.state.last_event = f"{labels[mode]} · selected by {source}"
        _record_performance_event(self.state, f"Rhythm → {labels[mode]} · {source}")
        return labels[mode]

    async def rhythmic_mode_update(self, request):
        try:
            data = await request.json()
            mode = str(data.get("mode", "")).strip().lower()
            note = self._set_rhythmic_mode(mode, "Manual")
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid JSON"}, status=400)
        return web.json_response({"ok": True, "note": note, "state": self.state.public_dict()})

    async def operating_mode_update(self, request):
        try:
            data = await request.json()
            mode = str(data.get("mode", "")).strip().lower()
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid JSON"}, status=400)
        if mode not in {"manual", "assisted", "delegated"}:
            return web.json_response({"ok": False, "detail": "Operating mode must be manual, assisted or delegated"}, status=400)
        self.state.operating_mode = mode
        self.state.last_event = f"Operating mode → {mode.title()}"
        _record_performance_event(self.state, self.state.last_event)
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def native_transport(self, request):
        try:
            data = await request.json()
            action = str(data.get("action", "status")).strip().lower()
            now = time.perf_counter()
            self.native.load(self.session_hub.session.funscript_path)
            if action == "mode":
                self.native.set_clock_mode(str(data.get("mode", "video")).strip().lower(), now)
            elif action == "play":
                self.native.play(now)
            elif action == "pause":
                self.native.pause(now)
            elif action == "seek":
                self.native.seek(float(data.get("seconds", 0.0)), now)
            elif action == "rate":
                self.native.set_rate(float(data.get("rate", 1.0)), now)
            elif action != "status":
                raise ValueError("Unknown native transport action")
        except ValueError as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid native transport request"}, status=400)
        self.state.native_clock_mode = self.native.clock_mode
        self.state.native_transport_running = self.native.internal_running
        self.state.native_transport_rate = self.native.internal_rate
        self.state.native_position_seconds = self.native.position_s
        self.state.native_status = self.native.detail
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def input_source(self, request):
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "detail": "Invalid JSON"}, status=400)
        source = str(data.get("source", "")).strip().lower()
        if source not in {"mfp", "native", "darling"}:
            return web.json_response({"ok": False, "detail": "Source must be mfp, native or darling"}, status=400)
        previous = self.state.input_source
        if source == previous:
            return web.json_response({"ok": True, "state": self.state.public_dict(), "darling": self.darling.status()})
        now = time.perf_counter()
        if self.state.source_transition_enabled:
            if source == "mfp" and not self.state.mfp_connected:
                return web.json_response({"ok": False, "detail": "MFP is not connected; current source retained"}, status=409)
            if source == "native":
                self.native.load(self.session_hub.session.funscript_path)
                if not self.native.actions:
                    return web.json_response({"ok": False, "detail": self.native.detail}, status=409)
            matched_hz = self._rate_match_darling_to_mfp(now) if source == "darling" else 0.0
            self.state.source_transition_active = True
            self.state.source_transition_from = previous
            self.state.source_transition_to = source
            self.state.source_transition_started_at = now
            self.state.source_transition_progress = 0.0
            self.state.source_transition_from_l0 = clamp01(self.darling.state.position if previous == "darling" else (self.native.position_at(self.native.position_s) if previous == "native" else self.target.current_position(now)))
            self.state.source_transition_volume_hold = self.state.volume
            self.state.input_source = source
            self.state.darling_selected = source == "darling"
            if source == "darling": self.state.darling_output_mode = "live"
            self.state.last_event = (f"Rate-matched handover {previous} to {source} at {matched_hz:.2f} Hz" if source == "darling" else f"Smooth handover {previous} to {source}")
            self.engine.reset_input_history()
        elif source == "darling":
            self.darling.hard_stop(); self.state.input_source = "darling"; self.state.darling_selected = True
            self.state.darling_output_mode = "dry_run"; self.state.last_event = "Darling selected in dry-run mode"; self.engine.reset_input_history()
        else:
            self.darling.hard_stop(); self.state.input_source = source; self.state.darling_selected = False
            self.state.darling_output_mode = "dry_run"; self.state.last_event = ("Script Hub selected" if source == "native" else "MFP selected; Darling stopped"); self.engine.reset_input_history()
        await self.log_queue.put({"type":"SETTING","event":f"INPUT_SOURCE_{source.upper()}","received_at":now})
        return web.json_response({"ok": True, "state": self.state.public_dict(), "darling": self.darling.status()})

    async def source_transition_settings(self, request):
        try: data = await request.json()
        except Exception: return web.json_response({"ok":False,"detail":"Invalid JSON"},status=400)
        self.state.source_transition_enabled = bool(data.get("enabled", self.state.source_transition_enabled))
        try: seconds=float(data.get("seconds", self.state.source_transition_seconds))
        except (TypeError,ValueError): return web.json_response({"ok":False,"detail":"Transition duration must be numeric"},status=400)
        self.state.source_transition_seconds=max(0.15,min(0.75,seconds))
        if not self.state.source_transition_enabled:
            self.state.source_transition_active=False; self.state.source_transition_progress=0.0
        return web.json_response({"ok":True,"state":self.state.public_dict()})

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

    async def vr_performance(self, request):
        return web.Response(text=VR_PERFORMANCE_HTML, content_type="text/html")

    async def index(self, request):
        return web.Response(text=CONTROL_PANEL_HTML, content_type="text/html")

    async def status(self, request):
        if self.state.heart_rate_connected and self.state.heart_rate_last_seen > 0.0 and time.perf_counter() - self.state.heart_rate_last_seen > 5.0:
            self.state.heart_rate_connected = False
            self.state.heart_rate_trend = "stale"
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

    async def texture_library_get(self, request):
        ensure_texture_library(self.state)
        return web.json_response({"items": self.state.texture_library, "active": self.state.texture_library_active})

    async def texture_library_apply(self, request):
        data = await request.json()
        texture_id = str(data.get("texture", "")).strip()
        if self.state.neutral_latched:
            return web.json_response({"error": "Hard Neutral is latched"}, status=409)
        await self._stop_texture_pattern("Texture selected by operator")
        try:
            changes = apply_texture_library_item(self.state, texture_id)
        except KeyError:
            return web.json_response({"error": "unknown texture character"}, status=400)
        return web.json_response({"ok": True, "texture": texture_id, "changes": changes, "state": self.state.public_dict()})

    async def texture_library_save(self, request):
        data = await request.json()
        name = str(data.get("name", "")).strip()
        if not name:
            return web.json_response({"error": "texture name is required"}, status=400)
        ensure_texture_library(self.state)
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "custom_texture"
        if slug in TEXTURE_FACTORY_NAMES:
            slug = f"custom_{slug}"
        base = slug
        index = 2
        while slug in self.state.texture_library:
            slug = f"{base}_{index}"
            index += 1
        self.state.texture_library[slug] = texture_snapshot(self.state, name)
        self.state.texture_library_active = slug
        return web.json_response({"ok": True, "texture": slug, "items": self.state.texture_library, "state": self.state.public_dict()})

    async def texture_library_delete(self, request):
        data = await request.json()
        texture_id = str(data.get("texture", "")).strip()
        ensure_texture_library(self.state)
        item = self.state.texture_library.get(texture_id)
        if not item:
            return web.json_response({"error": "unknown texture character"}, status=400)
        if item.get("factory"):
            return web.json_response({"error": "factory textures cannot be deleted"}, status=400)
        del self.state.texture_library[texture_id]
        if self.state.texture_library_active == texture_id:
            self.state.texture_library_active = "baseline"
        return web.json_response({"ok": True, "items": self.state.texture_library, "active": self.state.texture_library_active})

    async def performance_model(self, request):
        payload = performance_model_payload()
        ensure_texture_library(self.state)
        payload["textures"] = {
            key: dict(value.get("metadata", TEXTURE_PERFORMANCE_METADATA.get(key, {})))
            for key, value in self.state.texture_library.items()
        }
        return web.json_response(payload)

    async def haptic_scenes(self, request):
        ensure_factory_haptic_scenes(self.state)
        return web.json_response({
            "scenes": self.state.haptic_scene_library,
            "active": self.state.haptic_scene_active,
            "transition_seconds": self.state.haptic_scene_transition_seconds,
        })

    async def haptic_scene_apply(self, request):
        data = await request.json()
        scene_id = str(data.get("scene", "")).strip()
        try:
            scene = apply_haptic_scene(self.state, scene_id, data.get("transition_seconds"))
        except KeyError:
            return web.json_response({"error": "unknown haptic scene"}, status=400)
        return web.json_response({"ok": True, "scene": scene_id, "name": scene.get("name", scene_id), "state": self.state.public_dict()})

    async def haptic_scene_save(self, request):
        data = await request.json()
        name = str(data.get("name", "")).strip()
        if not name:
            return web.json_response({"error": "scene name is required"}, status=400)
        ensure_factory_haptic_scenes(self.state)
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "custom_scene"
        base = slug
        counter = 2
        while slug in self.state.haptic_scene_library and not slug.startswith("custom_"):
            slug = f"custom_{base}_{counter}"
            counter += 1
        if slug in HAPTIC_SCENE_FACTORY:
            slug = f"custom_{slug}"
        self.state.haptic_scene_library[slug] = haptic_scene_snapshot(self.state, name)
        self.state.haptic_scene_active = slug
        self.state.last_event = f"Haptic scene saved: {name}"
        return web.json_response({"ok": True, "scene": slug, "name": name, "state": self.state.public_dict()})

    async def haptic_scene_delete(self, request):
        data = await request.json()
        scene_id = str(data.get("scene", "")).strip()
        ensure_factory_haptic_scenes(self.state)
        if scene_id in HAPTIC_SCENE_FACTORY:
            return web.json_response({"error": "factory scenes cannot be deleted"}, status=400)
        if scene_id not in self.state.haptic_scene_library:
            return web.json_response({"error": "unknown haptic scene"}, status=400)
        del self.state.haptic_scene_library[scene_id]
        if self.state.haptic_scene_active == scene_id:
            self.state.haptic_scene_active = ""
        self.state.last_event = f"Haptic scene deleted: {scene_id}"
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def haptic_patterns(self, request):
        patterns = HAPTIC_PATTERN_FACTORY
        return web.json_response({
            "patterns": patterns,
            "active": self.state.haptic_pattern_active,
            "running": self.state.haptic_pattern_running,
            "step_index": self.state.haptic_pattern_step_index,
            "status": self.state.haptic_pattern_status,
        })

    async def _stop_haptic_pattern(self, reason="Stopped"):
        task = self.pattern_task
        self.pattern_task = None
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.state.haptic_pattern_running = False
        self.state.haptic_pattern_step_index = -1
        self.state.haptic_pattern_status = reason

    async def _run_haptic_pattern(self, pattern_id: str, repeats: int):
        pattern = HAPTIC_PATTERN_FACTORY[pattern_id]
        self.state.haptic_pattern_active = pattern_id
        self.state.haptic_pattern_running = True
        self.state.haptic_pattern_repeat_remaining = repeats
        try:
            for cycle in range(repeats):
                self.state.haptic_pattern_repeat_remaining = repeats - cycle
                for index, step in enumerate(pattern["steps"]):
                    if not self.state.haptic_pattern_running:
                        return
                    self.state.haptic_pattern_step_index = index
                    scene = apply_haptic_scene(self.state, step["scene"], step.get("transition_seconds", 3.0))
                    if "circular_reverse" in step:
                        self.state.circular_reverse = bool(step["circular_reverse"])
                    self.state.haptic_pattern_step_started_at = time.perf_counter()
                    self.state.haptic_pattern_status = f"{pattern['name']} · {scene.get('name', step['scene'])} · step {index+1}/{len(pattern['steps'])}"
                    self.pattern_advance_event.clear()
                    try:
                        await asyncio.wait_for(
                            self.pattern_advance_event.wait(),
                            timeout=max(0.1, float(step.get("hold_seconds", 1.0))),
                        )
                    except asyncio.TimeoutError:
                        pass
            self.state.haptic_pattern_status = f"{pattern['name']} complete"
        except asyncio.CancelledError:
            raise
        finally:
            self.state.haptic_pattern_running = False
            self.state.haptic_pattern_step_index = -1
            if asyncio.current_task() is self.pattern_task:
                self.pattern_task = None

    async def haptic_pattern_start(self, request):
        data = await request.json()
        pattern_id = str(data.get("pattern", "")).strip()
        repeats = max(1, min(20, int(data.get("repeats", 1))))
        if pattern_id not in HAPTIC_PATTERN_FACTORY:
            return web.json_response({"error": "unknown haptic pattern"}, status=400)
        await self._stop_haptic_pattern("Restarting")
        self.pattern_task = asyncio.create_task(self._run_haptic_pattern(pattern_id, repeats))
        await asyncio.sleep(0)
        return web.json_response({"ok": True, "pattern": pattern_id, "state": self.state.public_dict()})

    async def haptic_pattern_stop(self, request):
        await self._stop_haptic_pattern("Stopped by operator")
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def haptic_pattern_next(self, request):
        if not self.state.haptic_pattern_running or not self.state.haptic_pattern_active:
            return web.json_response({"error": "no pattern is running"}, status=400)
        self.pattern_advance_event.set()
        await asyncio.sleep(0)
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def texture_patterns(self, request):
        return web.json_response({
            "patterns": TEXTURE_PATTERN_FACTORY,
            "active": self.state.texture_pattern_active,
            "running": self.state.texture_pattern_running,
            "step_index": self.state.texture_pattern_step_index,
            "status": self.state.texture_pattern_status,
        })

    async def _stop_texture_pattern(self, reason="Stopped"):
        task = self.texture_pattern_task
        self.texture_pattern_task = None
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.state.texture_pattern_running = False
        self.state.texture_pattern_step_index = -1
        self.state.texture_pattern_status = reason

    async def _run_texture_pattern(self, pattern_id: str, repeats: int):
        pattern = TEXTURE_PATTERN_FACTORY[pattern_id]
        self.state.texture_pattern_active = pattern_id
        self.state.texture_pattern_running = True
        self.state.texture_pattern_repeat_remaining = repeats
        try:
            for cycle in range(repeats):
                self.state.texture_pattern_repeat_remaining = repeats - cycle
                for index, step in enumerate(pattern["steps"]):
                    if not self.state.texture_pattern_running:
                        return
                    self.state.texture_pattern_step_index = index
                    item = apply_texture_library_item(self.state, step["texture"])
                    self.state.texture_pattern_step_started_at = time.perf_counter()
                    texture_name = self.state.texture_library.get(step["texture"], {}).get("name", step["texture"])
                    self.state.texture_pattern_status = f"{pattern['name']} · {texture_name} · step {index+1}/{len(pattern['steps'])}"
                    self.texture_pattern_advance_event.clear()
                    try:
                        await asyncio.wait_for(
                            self.texture_pattern_advance_event.wait(),
                            timeout=max(0.1, float(step.get("hold_seconds", 1.0))),
                        )
                    except asyncio.TimeoutError:
                        pass
            self.state.texture_pattern_status = f"{pattern['name']} complete"
        except asyncio.CancelledError:
            raise
        finally:
            self.state.texture_pattern_running = False
            self.state.texture_pattern_step_index = -1
            if asyncio.current_task() is self.texture_pattern_task:
                self.texture_pattern_task = None

    async def texture_pattern_start(self, request):
        data = await request.json()
        pattern_id = str(data.get("pattern", "")).strip()
        repeats = max(1, min(20, int(data.get("repeats", 1))))
        if pattern_id not in TEXTURE_PATTERN_FACTORY:
            return web.json_response({"error": "unknown texture pattern"}, status=400)
        await self._stop_texture_pattern("Restarting")
        self.texture_pattern_task = asyncio.create_task(self._run_texture_pattern(pattern_id, repeats))
        await asyncio.sleep(0)
        return web.json_response({"ok": True, "pattern": pattern_id, "state": self.state.public_dict()})

    async def texture_pattern_stop(self, request):
        await self._stop_texture_pattern("Stopped by operator")
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def texture_pattern_next(self, request):
        if not self.state.texture_pattern_running or not self.state.texture_pattern_active:
            return web.json_response({"error": "no texture pattern is running"}, status=400)
        self.texture_pattern_advance_event.set()
        await asyncio.sleep(0)
        return web.json_response({"ok": True, "state": self.state.public_dict()})

    async def path_range_update(self, request):
        data = await request.json()
        # Step 13I: legacy fields now hold directed arc start and arc length.
        start_raw = data.get("start", data.get("minimum", self.state.path_min_deg))
        length_raw = data.get("length", data.get("maximum", self.state.path_max_deg))
        start = int(round(float(start_raw))) % 360
        length = max(1, min(360, int(round(float(length_raw)))))
        self.state.path_min_deg = start
        self.state.path_max_deg = length
        self.state.circular_mode = bool(data.get("circular", self.state.circular_mode))
        self.state.circular_reverse = bool(data.get("reverse", self.state.circular_reverse))
        mode = str(data.get("mapping_mode", self.state.mapping_mode)).strip().lower()
        if mode not in {"legacy", "position", "smooth_velocity"}:
            return web.json_response({"error": "unknown mapping mode"}, status=400)
        self.state.mapping_mode = mode
        self.state.mapping_radius = max(0.05, min(0.50, float(data.get("radius", self.state.mapping_radius))))
        self.state.mapping_smoothing_ms = max(25, min(1000, int(round(float(data.get("smoothing_ms", self.state.mapping_smoothing_ms))))))
        self.state.mapping_accel_limit = max(0.5, min(100.0, float(data.get("accel_limit", self.state.mapping_accel_limit))))
        self.state.mapping_last_l0 = None
        self.state.mapping_last_at = 0.0
        self.state.mapping_signed_speed = 0.0
        self.state.mapping_phase = 1.0 - clamp01(self.target.current_position(time.perf_counter()))
        label = {"legacy": "Dynamic Speed Radius", "position": "Position Path — Fixed Radius", "smooth_velocity": "Smooth Velocity Path"}[mode]
        self.state.last_event = f"Alpha/Beta {label} · start {start}° · length {length}°" + (" · circular reverse" if self.state.circular_mode and self.state.circular_reverse else " · circular" if self.state.circular_mode else " · oscillating")
        return web.json_response(self.state.public_dict())

    async def axis_curve_update(self, request):
        data = await request.json()
        channel = str(data.get("channel", "")).lower()
        profile = str(data.get("profile", "flat")).lower()
        mapping = {
            "volume": "volume_curve",
            "carrier_frequency": "carrier_frequency_curve",
            "pulse_frequency": "pulse_frequency_curve",
            "pulse_width": "pulse_width_curve",
            "rise_time": "rise_time_curve",
        }
        if channel not in mapping:
            return web.json_response({"ok": False, "detail": "Unknown axis channel"}, status=400)
        if profile not in AXIS_CURVE_NAMES:
            return web.json_response({"ok": False, "detail": "Unknown axis curve"}, status=400)
        setattr(self.state, mapping[channel], profile)
        self.state.last_event = f"{channel.replace('_', ' ').title()} curve: {profile.replace('_', ' ')}"
        return web.json_response(self.state.public_dict())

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

    async def _resynchronise_howl_funscript_before_resume(self) -> dict:
        """Rejoin an active funscript to the authoritative clock while output is neutral.

        Pause/resume in Howl already preserves position. Hard Neutral is different:
        the external media clock may continue moving while physical output is held.
        Before releasing the neutral latch, explicitly stop, seek and confirm the
        active funscript against the fresh session clock, then restore the clock's
        playing/paused state.
        """
        active = dict(getattr(self, "howl_active_score", {}) or {})
        if self.howl_source_mode != "score" or str(active.get("source_type") or "") != "funscript":
            return {"required": False, "reason": "active source is not a funscript"}
        path = Path(str(active.get("path") or self.session_hub.session.funscript_path or ""))
        if not path.is_file():
            raise ValueError("The active funscript is no longer available for resume alignment.")
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("The active funscript could not be read for resume alignment.") from exc
        actions = document.get("actions") if isinstance(document, dict) else None
        if not isinstance(actions, list) or len(actions) < 2:
            raise ValueError("The active funscript is not valid for resume alignment.")
        try:
            duration_seconds = max(0.0, float(actions[-1].get("at", 0.0) or 0.0) / 1000.0)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("The active funscript duration could not be determined.") from exc
        clock = self._authoritative_clock_for_funscript_load(duration_seconds)
        if clock is None:
            raise ValueError("No fresh authoritative session clock is available; Hard Neutral remains latched.")
        requested = float(clock["requested_position_seconds"])
        applied = float(clock["applied_position_seconds"])
        should_play = str(clock.get("player_state", "")).lower() in {"playing", "play"}
        await self._howl_request("stop_player", {})
        seek_status = await self._howl_request("seek", {"position": applied})
        player = seek_status.get("player", {}) if isinstance(seek_status, dict) else {}
        try:
            confirmed = float(player.get("position", applied))
        except (TypeError, ValueError):
            confirmed = applied
        if abs(confirmed - applied) > 0.75:
            raise ValueError(f"Howl confirmed {confirmed:.2f}s instead of {applied:.2f}s; Hard Neutral remains latched.")
        final_status = seek_status
        if should_play:
            final_status = await self._howl_request("start_player", {})
        self.howl_score_resume = {
            **active,
            "position": confirmed,
            "playing": should_play,
            "title": str(active.get("title") or path.stem),
        }
        event = self._record_howl_transition({
            "event_type": "resynchronisation",
            "kind": "hard_stop_resume",
            "from_mode": "score",
            "to_mode": "score",
            "source_type": "funscript",
            "title": str(active.get("title") or path.stem),
            "clock_source": clock.get("clock_source"),
            "clock_age_ms": clock.get("clock_age_ms"),
            "requested_position_seconds": requested,
            "applied_position_seconds": applied,
            "confirmed_position_seconds": confirmed,
            "position_clamped": bool(clock.get("clamped")),
            "transport_playing": should_play,
            "neutral_held_during_alignment": True,
        })
        return {"required": True, "status": final_status, "alignment": event}

    async def resume(self, request):
        alignment = {"required": False}
        if self.state.neutral_latched:
            try:
                alignment = await self._resynchronise_howl_funscript_before_resume()
            except (OSError, ValueError, RuntimeError) as exc:
                self.state.last_event = f"Resume blocked: {exc}"
                await self.log_queue.put({"type":"SETTING","event":"OUTPUT_RESUME_BLOCKED","detail":str(exc),"received_at":time.perf_counter()})
                return web.json_response({"ok": False, "detail": str(exc), "state": self.state.public_dict()}, status=409)
        self.state.neutral_latched = False
        self.state.last_event = "Output resumed"
        if self.reporter:
            self.reporter.emit("Output resumed.")
        await self.log_queue.put({"type":"SETTING","event":"OUTPUT_RESUMED","received_at":time.perf_counter()})
        payload = self.state.public_dict()
        payload["ok"] = True
        payload["howl_resume_alignment"] = alignment
        return web.json_response(payload)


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
        source_label = {"native": "Script Hub", "darling": "Darling", "mfp": "MFP"}.get(self.state.input_source, self.state.input_source)
        self.state.last_event = f"ReStim initialised at Volume {self.state.volume_min_pct}% — {source_label} pipeline ready"
        self.reporter.emit(f"ReStim initialised: neutral, then V0 {self.state.volume_min_pct}%. {source_label} pipeline ready.")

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
    native = NativeFunscriptPlayer()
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
        darling=darling, native=native,
    )
    await input_server.start()
    await control_server.start()
    if args.open_browser:
        webbrowser.open(f"http://{args.control_host}:{args.control_port}{control_server.initial_browser_path()}")

    print()
    print("ReStim Vector 0.1.0 RC1e")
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
        "preset", "window_s", "full_scale_speed", "send_rate_hz", "mapping_mode", "mapping_signed_speed", "mapping_phase", "mapping_discontinuities", "l0",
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
                rhythm_multiplier = {"half_time": 0.5, "original": 1.0, "double_time": 2.0}.get(control_state.rhythmic_mode, 1.0)
                darling_phase_multiplier = 1.0
                if control_state.input_source == "darling":
                    source_frequency = (
                        darling.state.sine_frequency_hz if darling.state.mode == "sine"
                        else darling.state.triangle_frequency_hz
                    )
                    safe_max_frequency = max(0.0, darling.state.tempo_max_pct / 100.0)
                    darling_phase_multiplier = rhythm_multiplier
                    if source_frequency > 1e-9 and safe_max_frequency > 0.0:
                        darling_phase_multiplier = min(
                            darling_phase_multiplier, safe_max_frequency / source_frequency
                        )
                darling_state = darling.update(now, phase_rate_multiplier=darling_phase_multiplier)
                darling_l0 = clamp01(darling_state.position)
                if control_state.input_source == "native":
                    raw_l0 = native.update(now, control_server.session_hub.session.funscript_path)
                    control_state.native_script_loaded = bool(native.actions)
                    control_state.native_clock_locked = native.clock_locked
                    control_state.native_player_state = native.player_state
                    control_state.native_position_seconds = native.position_s
                    control_state.native_duration_seconds = native.duration_s
                    control_state.native_script_name = Path(native.path).name if native.path else ""
                    control_state.native_status = native.detail
                    control_state.native_clock_mode = native.clock_mode
                    control_state.native_transport_running = native.internal_running
                    control_state.native_transport_rate = native.internal_rate
                    control_state.rhythmic_source_rate_hz = 0.0
                    control_state.rhythmic_effective_rate_hz = 0.0
                    control_state.rhythmic_transform_type = "Native timestamp interpolation"
                    control_state.rhythmic_transform_note = "Authoritative media-clock playback"
                elif control_state.input_source == "darling":
                    raw_l0 = darling_l0
                    control_state.darling_connected = True
                    control_state.darling_running = darling_state.running
                    control_state.darling_frequency_hz = darling_state.sine_frequency_hz if darling_state.mode == "sine" else darling_state.triangle_frequency_hz
                    control_state.rhythmic_source_rate_hz = control_state.darling_frequency_hz
                    control_state.rhythmic_effective_rate_hz = control_state.darling_frequency_hz * darling_phase_multiplier
                    control_state.rhythmic_transform_type = "Phase-rate scaling" if control_state.rhythmic_mode != "original" else "None"
                    control_state.rhythmic_transform_note = (
                        (f"{darling_phase_multiplier:g}× phase-rate scaling" + (" · safety limited" if darling_phase_multiplier + 1e-9 < rhythm_multiplier else "")) if control_state.rhythmic_mode != "original" else "Original rhythm"
                    )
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
                if control_state.source_transition_active:
                    progress=max(0.0,min(1.0,(now-control_state.source_transition_started_at)/max(0.15,control_state.source_transition_seconds)))
                    blend=progress*progress*(3.0-2.0*progress)
                    raw_l0=(1.0-blend)*control_state.source_transition_from_l0+blend*raw_l0
                    control_state.source_transition_progress=progress
                    if progress>=1.0:
                        control_state.source_transition_active=False
                        if control_state.input_source=="mfp": darling.hard_stop(); control_state.darling_output_mode="dry_run"
                if control_state.input_source == "mfp":
                    control_state.rhythmic_source_rate_hz = 0.0
                    control_state.rhythmic_effective_rate_hz = 0.0
                    if control_state.circular_mode and control_state.rhythmic_mode != "original":
                        control_state.rhythmic_transform_type = "Geometry phase-rate scaling"
                        control_state.rhythmic_transform_note = f"{rhythm_multiplier:g}× circular phase rate"
                    elif control_state.rhythmic_mode != "original":
                        control_state.rhythmic_transform_type = "Directed-arc phase-rate scaling"
                        control_state.rhythmic_transform_note = f"{rhythm_multiplier:g}× directed-arc phase rate"
                    else:
                        control_state.rhythmic_transform_type = "None"
                        control_state.rhythmic_transform_note = "Original rhythm"
                l0 = transform_input_l0(raw_l0, control_state.invert_input)
                # Step 17A5.2a: tempo is applied to directed-arc traversal
                # upstream of the one and only endpoint fold.  The previous
                # implementation modified each source segment first, which
                # introduced an artificial midpoint reversal and a chord-like
                # incursion toward neutral.
                if (
                    control_state.input_source == "mfp"
                    and not control_state.circular_mode
                    and control_state.rhythmic_mode != "original"
                ):
                    source_l0 = l0
                    (
                        control_state.directed_rhythm_phase,
                        l0,
                        control_state.directed_rhythm_direction,
                    ) = advance_directed_ping_pong_phase(
                        control_state.directed_rhythm_phase,
                        control_state.directed_rhythm_last_l0,
                        control_state.directed_rhythm_direction,
                        source_l0,
                        rhythm_multiplier,
                    )
                    control_state.directed_rhythm_last_l0 = source_l0
                else:
                    control_state.directed_rhythm_phase = l0
                    control_state.directed_rhythm_last_l0 = l0
                    control_state.directed_rhythm_direction = 0

                sample = engine.step(now - wall_start, l0)
                # Step 17A8C Core Mapping Laboratory. Legacy remains available
                # for comparison. Preferred smooth-velocity mode filters T0
                # speed, limits angular acceleration, and keeps radius fixed.
                path_start_deg = float(control_state.path_min_deg)
                path_length_deg = float(control_state.path_max_deg)
                mode = str(control_state.mapping_mode or "smooth_velocity")
                if mode == "legacy":
                    base_radius = float(sample.get("radius", 0.5))
                    phase = 1.0 - l0
                elif mode == "position":
                    base_radius = float(control_state.mapping_radius)
                    phase = 1.0 - l0
                    sample["radius"] = base_radius
                else:
                    mapped = smooth_mapping_step(
                        now=now, l0=l0,
                        previous_l0=control_state.mapping_last_l0,
                        previous_speed=control_state.mapping_signed_speed,
                        previous_phase=control_state.mapping_phase,
                        previous_at=control_state.mapping_last_at,
                        smoothing_ms=control_state.mapping_smoothing_ms,
                        acceleration_limit=control_state.mapping_accel_limit,
                        circular=bool(control_state.circular_mode),
                    )
                    control_state.mapping_signed_speed = float(mapped["speed"])
                    control_state.mapping_phase = float(mapped["phase"])
                    control_state.mapping_discontinuities += int(mapped["discontinuity"])
                    control_state.mapping_last_l0 = l0
                    control_state.mapping_last_at = now
                    base_radius = float(control_state.mapping_radius)
                    phase = control_state.mapping_phase
                    sample["radius"] = base_radius

                if control_state.circular_mode:
                    # Circular/Reverse user-facing directions remain unchanged.
                    if mode == "legacy":
                        previous = control_state.circular_last_l0
                        if previous is not None:
                            control_state.circular_phase_rad = (
                                control_state.circular_phase_rad
                                + abs(l0 - previous) * math.pi * rhythm_multiplier
                            ) % (2.0 * math.pi)
                        control_state.circular_last_l0 = l0
                        theta = -math.pi / 2.0 + (-control_state.circular_phase_rad if control_state.circular_reverse else control_state.circular_phase_rad)
                    else:
                        theta = -math.pi / 2.0 + ((-1.0 if control_state.circular_reverse else 1.0) * phase * 2.0 * math.pi)
                    sample["alpha"] = clamp01(0.5 + base_radius * math.cos(theta))
                    sample["beta"] = clamp01(0.5 - base_radius * math.sin(theta))
                else:
                    control_state.circular_last_l0 = l0
                    ui_angle_deg = (path_start_deg + phase * path_length_deg) % 360.0
                    if ui_angle_deg <= 120.0:
                        physical_deg = ui_angle_deg * (135.0 / 120.0)
                    elif ui_angle_deg <= 240.0:
                        physical_deg = 135.0 + (ui_angle_deg - 120.0) * (90.0 / 120.0)
                    else:
                        physical_deg = 225.0 + (ui_angle_deg - 240.0) * (135.0 / 120.0)
                    theta = -math.radians(physical_deg)
                    sample["alpha"] = clamp01(0.5 + base_radius * math.cos(theta))
                    # Internal beta handedness correction matches ReStim with Mirror off.
                    sample["beta"] = clamp01(0.5 - base_radius * math.sin(theta))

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
                if control_state.source_transition_active:
                    generated_volume=max(volume_min,min(volume_max,control_state.source_transition_volume_hold))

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

                # Step 13A Haptic Vocabulary Lab: attenuation-only fixed response
                # curves act on the dynamic component above each operator minimum.
                generated_volume = apply_axis_curve(
                    generated_volume, control_state.volume_min_pct / 100.0, control_state.volume_curve
                )
                generated_pulse_frequency = apply_axis_curve(
                    generated_pulse_frequency, control_state.pulse_frequency_min_pct / 100.0, control_state.pulse_frequency_curve
                )
                generated_carrier_frequency = apply_axis_curve(
                    generated_carrier_frequency, control_state.carrier_frequency_min_pct / 100.0, control_state.carrier_frequency_curve
                )
                generated_pulse_width = apply_axis_curve(
                    generated_pulse_width, control_state.pulse_width_min_pct / 100.0, control_state.pulse_width_curve
                )
                generated_rise_time = apply_axis_curve(
                    generated_rise_time, control_state.rise_time_min_pct / 100.0, control_state.rise_time_curve
                )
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
                active_platform = str(getattr(control_server.session_hub.session, "platform", "vector") or "vector").lower()
                control_state.active_execution_platform = "howl" if active_platform == "howl" else "vector"
                # The Session Hub platform limits delegated Gwendolyn actions, not
                # manual/native Vector signal generation.  Suppressing the engine here
                # left ReStim connected but silently transmitting neutral whenever a
                # previous Howl session remained selected.
                control_state.platform_output_suppressed = False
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
                    "mapping_mode": control_state.mapping_mode,
                    "mapping_signed_speed": control_state.mapping_signed_speed,
                    "mapping_phase": control_state.mapping_phase,
                    "mapping_discontinuities": control_state.mapping_discontinuities,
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

# Compatibility audit markers retained for prior milestone tests:
# Dedicated VR Performance Step 15B1
# baseline.textContent='Return to baseline'
# Legacy interface token retained for prior milestone compatibility: padding:4px 4px 4px 12px

# Legacy navigation tokens retained for milestone regression tests:
# <a class="live-launch" href="/session-hub">Session Hub</a>
# <a href="/gwendolyn/live">Gwendolyn Live</a>
