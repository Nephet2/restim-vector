from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable


@dataclass(frozen=True)
class HwlCurationRequest:
    min_duration_minutes: float = 0.0
    max_duration_minutes: float = 9999.0
    challenge: str = "balanced"  # gentle, balanced, demanding
    novelty: str = "balanced"  # familiar, balanced, novel
    favourite_bias: bool = True


@dataclass(frozen=True)
class HwlCurationCandidate:
    record_id: str
    title: str
    duration_seconds: float
    challenge_score: float
    novelty_score: float
    favourite: bool
    score: float
    reasons: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def challenge_score(profile: dict) -> float:
    """Return a transparent factual challenge estimate from HWL profile data."""
    variability = {"low": 0.2, "moderate": 0.55, "high": 0.9}.get(str(profile.get("variability", "")).lower(), 0.5)
    high = _clamp(profile.get("high_amplitude_fraction", 0.0) or 0.0)
    transitions = _clamp((profile.get("transition_density", 0.0) or 0.0) * 12.0)
    amp_a = ((profile.get("amplitude_a") or {}).get("mean", 0.0) or 0.0)
    amp_b = ((profile.get("amplitude_b") or {}).get("mean", 0.0) or 0.0)
    mean_amp = _clamp((float(amp_a) + float(amp_b)) / 2.0)
    return round(_clamp(0.35 * variability + 0.30 * high + 0.20 * transitions + 0.15 * mean_amp), 6)


def _challenge_target(name: str) -> float:
    return {"gentle": 0.25, "balanced": 0.55, "demanding": 0.82}.get(str(name).lower(), 0.55)


def select_candidates(records: Iterable[dict], request: HwlCurationRequest, *, limit: int = 5) -> list[HwlCurationCandidate]:
    min_seconds = max(0.0, request.min_duration_minutes * 60.0)
    max_seconds = max(min_seconds, request.max_duration_minutes * 60.0)
    target = _challenge_target(request.challenge)
    candidates: list[HwlCurationCandidate] = []
    for record in records:
        profile = record.get("profile") or {}
        if not record.get("present") or record.get("excluded"):
            continue
        if record.get("analysis_status") != "analysed" or not profile:
            continue
        duration = float(profile.get("duration_seconds", 0.0) or 0.0)
        if duration < min_seconds or duration > max_seconds:
            continue
        challenge = challenge_score(profile)
        times_selected = int(record.get("curation_selected_count", 0) or 0)
        novelty = 1.0 / (1.0 + times_selected)
        novelty_target = {"familiar": 0.15, "balanced": 0.55, "novel": 0.95}.get(request.novelty, 0.55)
        challenge_fit = 1.0 - abs(challenge - target)
        novelty_fit = 1.0 - abs(novelty - novelty_target)
        favourite_bonus = 0.12 if request.favourite_bias and record.get("favourite") else 0.0
        score = 0.62 * challenge_fit + 0.28 * novelty_fit + favourite_bonus
        reasons = [
            f"{duration / 60.0:.0f} min within requested range",
            f"challenge estimate {challenge:.2f} near {request.challenge} target",
            "not selected before" if times_selected == 0 else f"selected {times_selected} time{'s' if times_selected != 1 else ''} before",
        ]
        if record.get("favourite"):
            reasons.append("marked favourite")
        candidates.append(HwlCurationCandidate(
            record_id=str(record.get("record_id", "")),
            title=str(record.get("title", "")),
            duration_seconds=duration,
            challenge_score=challenge,
            novelty_score=novelty,
            favourite=bool(record.get("favourite")),
            score=round(score, 6),
            reasons=reasons,
        ))
    candidates.sort(key=lambda item: (-item.score, item.title.casefold()))
    return candidates[: max(1, int(limit))]
