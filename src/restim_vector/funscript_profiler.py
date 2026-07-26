from __future__ import annotations

from dataclasses import dataclass, asdict
from statistics import mean, median
from typing import Any
import math


@dataclass
class FunscriptProfile:
    duration_seconds: float
    action_count: int
    actions_per_minute: float
    median_interval_ms: float
    median_range: float
    median_speed_units_per_second: float
    late_density_ratio: float
    late_range_ratio: float
    ending_slope: float
    recovery_cycle_count: int
    likely_genre: str
    likely_ending: str
    rhythm_suitability: str
    confidence: str
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _window(values: list[tuple[float, float]], start: float, end: float) -> list[float]:
    return [v for t, v in values if start <= t <= end]


def analyze_funscript_data(payload: dict[str, Any]) -> dict[str, Any]:
    raw = payload.get("actions")
    if not isinstance(raw, list) or len(raw) < 3:
        raise ValueError("Funscript must contain at least three actions")
    actions: list[tuple[float, float]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            at = float(item["at"]) / 1000.0
            pos = max(0.0, min(100.0, float(item["pos"])))
        except (KeyError, TypeError, ValueError):
            continue
        actions.append((at, pos))
    actions.sort(key=lambda x: x[0])
    if len(actions) < 3:
        raise ValueError("Funscript contains too few valid actions")
    duration = max(actions[-1][0], 0.001)
    intervals = [max(actions[i][0] - actions[i-1][0], 0.001) for i in range(1, len(actions))]
    ranges = [abs(actions[i][1] - actions[i-1][1]) for i in range(1, len(actions))]
    speeds = [ranges[i] / intervals[i] for i in range(len(intervals))]

    bins = 30
    density = [0] * bins
    amplitude = [[] for _ in range(bins)]
    for i, (t, _pos) in enumerate(actions[1:], start=1):
        idx = min(bins - 1, int((t / duration) * bins))
        density[idx] += 1
        amplitude[idx].append(ranges[i-1])
    amp_mean = [mean(x) if x else 0.0 for x in amplitude]
    early_density = mean(density[:6]) or 0.001
    late_density = mean(density[-6:])
    early_amp = mean(amp_mean[:6]) or 0.001
    late_amp = mean(amp_mean[-6:])
    late_density_ratio = late_density / early_density
    late_range_ratio = late_amp / early_amp

    # Linear trend over final 20% using normalised density + amplitude.
    tail = []
    for i in range(int(bins * 0.8), bins):
        tail.append(density[i] + amp_mean[i] / 10.0)
    xbar = mean(range(len(tail)))
    ybar = mean(tail)
    denom = sum((x - xbar) ** 2 for x in range(len(tail))) or 1.0
    ending_slope = sum((x - xbar) * (y - ybar) for x, y in enumerate(tail)) / denom

    # Count broad build/recovery cycles in smoothed density.
    smooth = []
    for i in range(bins):
        lo, hi = max(0, i-1), min(bins, i+2)
        smooth.append(mean(density[lo:hi]))
    cycles = 0
    for i in range(1, bins-1):
        if smooth[i] > smooth[i-1] and smooth[i] >= smooth[i+1] and smooth[i] > mean(smooth) * 1.15:
            cycles += 1

    apm = len(actions) / (duration / 60.0)
    med_interval_ms = median(intervals) * 1000.0
    med_range = median(ranges)
    med_speed = median(speeds)

    # Conservative heuristics; these are advisory, not claims about author intent.
    if duration >= 45 * 60 and cycles >= 3:
        genre = "experience-oriented"
    elif apm > 180 and med_interval_ms < 400 and med_range > 35:
        genre = "likely action-synchronised"
    elif cycles >= 3 or duration >= 30 * 60:
        genre = "probably experience-oriented"
    else:
        genre = "ambiguous"

    if ending_slope > 1.5 and late_density_ratio > 1.35:
        ending = "probably culminating"
    elif ending_slope < -1.0 and late_density_ratio < 0.85:
        ending = "probably resolved/ramp-down"
    elif late_density_ratio > 1.25 and late_range_ratio > 1.15:
        ending = "late escalation"
    elif late_density_ratio < 0.8:
        ending = "late reduction"
    else:
        ending = "ambiguous"

    interval_mean = mean(intervals)
    rhythm_cv = (math.sqrt(mean([(x - interval_mean) ** 2 for x in intervals])) / interval_mean) if interval_mean else 9.0
    if rhythm_cv < 0.45 and med_range >= 20:
        suitability = "good candidate"
    elif rhythm_cv < 0.8:
        suitability = "possible with commissioning"
    else:
        suitability = "poor/uncertain candidate"

    confidence = "moderate" if len(actions) >= 500 else "low"
    notes = [
        "Profile is computed locally from movement timing and position only.",
        "Genre and ending labels are advisory heuristics, not a statement of author intent.",
    ]
    profile = FunscriptProfile(
        duration_seconds=round(duration, 3),
        action_count=len(actions),
        actions_per_minute=round(apm, 2),
        median_interval_ms=round(med_interval_ms, 2),
        median_range=round(med_range, 2),
        median_speed_units_per_second=round(med_speed, 2),
        late_density_ratio=round(late_density_ratio, 3),
        late_range_ratio=round(late_range_ratio, 3),
        ending_slope=round(ending_slope, 3),
        recovery_cycle_count=cycles,
        likely_genre=genre,
        likely_ending=ending,
        rhythm_suitability=suitability,
        confidence=confidence,
        notes=notes,
    )
    result = profile.to_dict()
    result["density_bins"] = density
    result["range_bins"] = [round(x, 2) for x in amp_mean]

    # Step 17A7A: produce a high-resolution, local script map.  The map is
    # deliberately deterministic and contains no user data.
    sample_count = min(1800, max(240, int(duration * 2)))
    sampled = []
    action_index = 0
    max_speed = max(speeds) if speeds else 1.0
    for index in range(sample_count):
        t = duration * index / max(1, sample_count - 1)
        while action_index + 1 < len(actions) and actions[action_index + 1][0] <= t:
            action_index += 1
        if action_index + 1 < len(actions):
            t0, p0 = actions[action_index]
            t1, p1 = actions[action_index + 1]
            frac = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            pos = p0 + (p1 - p0) * max(0.0, min(1.0, frac))
            speed = abs(p1 - p0) / max(0.001, t1 - t0)
        else:
            pos = actions[-1][1]
            speed = 0.0
        sampled.append({"t": round(t, 3), "pos": round(pos, 2), "speed": round(speed, 2), "speed_norm": round(min(1.0, speed / max_speed), 4)})

    # Passage map uses 15-second windows and detects meaningful changes in
    # action density and median speed.  Labels are descriptive, not claims
    # about author intent.
    window_seconds = 15.0
    window_count = max(1, int(math.ceil(duration / window_seconds)))
    passages = []
    previous_score = None
    for wi in range(window_count):
        start = wi * window_seconds
        end = min(duration, start + window_seconds)
        local_speeds = []
        local_actions = 0
        for i in range(1, len(actions)):
            if start <= actions[i][0] < end:
                local_actions += 1
                local_speeds.append(speeds[i-1])
        med = median(local_speeds) if local_speeds else 0.0
        score = local_actions + med / 20.0
        if previous_score is None:
            trajectory = "steady"
        elif score > previous_score * 1.25 + 1:
            trajectory = "rising"
        elif score < previous_score * 0.75 - 1:
            trajectory = "falling"
        else:
            trajectory = "steady"
        if local_actions == 0:
            character = "pause/recovery"
        elif med >= 500:
            character = "very high-speed passage"
        elif med >= 300:
            character = "high-speed challenge"
        elif med >= 160:
            character = "moderate rhythmic passage"
        else:
            character = "gentle passage"
        passages.append({"start": round(start, 3), "end": round(end, 3), "actions": local_actions, "median_speed": round(med, 2), "trajectory": trajectory, "character": character})
        previous_score = score

    transitions = []
    for i in range(1, len(passages)):
        prev, cur = passages[i-1], passages[i]
        if cur["trajectory"] != "steady" or cur["character"] != prev["character"]:
            transitions.append({"at": cur["start"], "from": prev["character"], "to": cur["character"], "trajectory": cur["trajectory"]})

    result["timeline_samples"] = sampled
    result["passages"] = passages
    result["transitions"] = transitions
    result["map_resolution_hz"] = round(sample_count / duration, 3)
    return result
