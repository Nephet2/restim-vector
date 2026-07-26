from __future__ import annotations

import math
import struct
from dataclasses import dataclass, asdict
from pathlib import Path
from statistics import fmean

MAGIC = b"YEAHBOI!"
FRAME_SIZE = 16
SAMPLE_RATE_HZ = 40.0


class HwlFormatError(ValueError):
    pass


@dataclass(frozen=True)
class HwlChannelStats:
    minimum: float
    maximum: float
    mean: float
    rms: float
    change_mean: float


@dataclass(frozen=True)
class HwlProfile:
    format: str
    sample_rate_hz: float
    sample_count: int
    duration_seconds: float
    amplitude_a: HwlChannelStats
    amplitude_b: HwlChannelStats
    frequency_a: HwlChannelStats
    frequency_b: HwlChannelStats
    amplitude_similarity: float
    frequency_similarity: float
    quiet_fraction: float
    high_amplitude_fraction: float
    transition_density: float
    variability: str
    balance: str
    passage_count: int
    passages: list[dict]
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _stats(values: list[float]) -> HwlChannelStats:
    if not values:
        return HwlChannelStats(0.0, 0.0, 0.0, 0.0, 0.0)
    changes = [abs(b - a) for a, b in zip(values, values[1:])]
    return HwlChannelStats(
        minimum=min(values),
        maximum=max(values),
        mean=fmean(values),
        rms=math.sqrt(fmean(v * v for v in values)),
        change_mean=fmean(changes) if changes else 0.0,
    )


def _similarity(a: list[float], b: list[float]) -> float:
    if not a:
        return 1.0
    mae = fmean(abs(x - y) for x, y in zip(a, b))
    return max(0.0, min(1.0, 1.0 - mae))


def _passage_label(avg_amp: float, slope: float, variability: float) -> str:
    if avg_amp < 0.05:
        base = "quiet"
    elif avg_amp < 0.25:
        base = "gentle"
    elif avg_amp < 0.55:
        base = "moderate"
    elif avg_amp < 0.8:
        base = "strong"
    else:
        base = "high amplitude"
    if slope > 0.06:
        motion = "rising"
    elif slope < -0.06:
        motion = "falling"
    elif variability > 0.08:
        motion = "variable"
    else:
        motion = "steady"
    return f"{base} / {motion}"


def read_hwl(path: str | Path) -> tuple[list[float], list[float], list[float], list[float]]:
    file_path = Path(path)
    data = file_path.read_bytes()
    if len(data) < len(MAGIC) or data[:8] != MAGIC:
        raise HwlFormatError("HWL header is not YEAHBOI!")
    payload = data[8:]
    if len(payload) % FRAME_SIZE:
        raise HwlFormatError("HWL payload is not a whole number of 16-byte frames")
    count = len(payload) // FRAME_SIZE
    if count == 0:
        raise HwlFormatError("HWL file contains no frames")
    values = struct.unpack(f"<{count * 4}f", payload)
    amp_a = list(values[0::4]); amp_b = list(values[1::4])
    freq_a = list(values[2::4]); freq_b = list(values[3::4])
    if not all(math.isfinite(v) for v in values):
        raise HwlFormatError("HWL file contains non-finite values")
    return amp_a, amp_b, freq_a, freq_b


def profile_hwl(path: str | Path, *, passage_seconds: float = 10.0) -> HwlProfile:
    amp_a, amp_b, freq_a, freq_b = read_hwl(path)
    count = len(amp_a)
    warnings: list[str] = []
    all_values = amp_a + amp_b + freq_a + freq_b
    if min(all_values) < -0.001 or max(all_values) > 1.001:
        warnings.append("Values extend outside the expected 0–1 range")

    amp_combined = [(a + b) / 2.0 for a, b in zip(amp_a, amp_b)]
    step = max(1, int(round(passage_seconds * SAMPLE_RATE_HZ)))
    passages: list[dict] = []
    for start in range(0, count, step):
        end = min(count, start + step)
        chunk = amp_combined[start:end]
        half = max(1, len(chunk) // 2)
        slope = fmean(chunk[half:]) - fmean(chunk[:half])
        variability = max(chunk) - min(chunk)
        avg = fmean(chunk)
        passages.append({
            "start_seconds": round(start / SAMPLE_RATE_HZ, 3),
            "end_seconds": round(end / SAMPLE_RATE_HZ, 3),
            "label": _passage_label(avg, slope, variability),
            "mean_amplitude": round(avg, 6),
            "slope": round(slope, 6),
            "range": round(variability, 6),
        })

    # Merge adjacent windows with the same factual label.
    merged: list[dict] = []
    for item in passages:
        if merged and merged[-1]["label"] == item["label"]:
            merged[-1]["end_seconds"] = item["end_seconds"]
            merged[-1]["mean_amplitude"] = round((merged[-1]["mean_amplitude"] + item["mean_amplitude"]) / 2, 6)
        else:
            merged.append(dict(item))

    amp_changes = [abs(b - a) for a, b in zip(amp_combined, amp_combined[1:])]
    transition_density = sum(v >= 0.02 for v in amp_changes) / max(1, len(amp_changes))
    overall_change = fmean(amp_changes) if amp_changes else 0.0
    variability = "low" if overall_change < 0.002 else "moderate" if overall_change < 0.008 else "high"
    amp_similarity = _similarity(amp_a, amp_b)
    balance = "closely matched" if amp_similarity >= 0.9 else "moderately asymmetric" if amp_similarity >= 0.7 else "strongly asymmetric"

    return HwlProfile(
        format="HWL YEAHBOI! / four float32 channels",
        sample_rate_hz=SAMPLE_RATE_HZ,
        sample_count=count,
        duration_seconds=count / SAMPLE_RATE_HZ,
        amplitude_a=_stats(amp_a), amplitude_b=_stats(amp_b),
        frequency_a=_stats(freq_a), frequency_b=_stats(freq_b),
        amplitude_similarity=amp_similarity,
        frequency_similarity=_similarity(freq_a, freq_b),
        quiet_fraction=sum(v < 0.05 for v in amp_combined) / count,
        high_amplitude_fraction=sum(v >= 0.8 for v in amp_combined) / count,
        transition_density=transition_density,
        variability=variability,
        balance=balance,
        passage_count=len(merged),
        passages=merged,
        warnings=warnings,
    )


def hwl_map_data(path: str | Path, *, max_points: int = 900) -> dict:
    """Return a compact, display-safe map of both HWL channels.

    The source remains local. Values are bucketed rather than copied at 40 Hz so
    long files remain responsive in a browser or remote desktop session.
    """
    amp_a, amp_b, freq_a, freq_b = read_hwl(path)
    count = len(amp_a)
    bucket = max(1, math.ceil(count / max(32, int(max_points))))
    points = []
    for start in range(0, count, bucket):
        end = min(count, start + bucket)
        points.append({
            "time_seconds": round(start / SAMPLE_RATE_HZ, 3),
            "amplitude_a": round(fmean(amp_a[start:end]), 6),
            "amplitude_b": round(fmean(amp_b[start:end]), 6),
            "frequency_a": round(fmean(freq_a[start:end]), 6),
            "frequency_b": round(fmean(freq_b[start:end]), 6),
        })
    return {
        "sample_rate_hz": SAMPLE_RATE_HZ,
        "sample_count": count,
        "duration_seconds": count / SAMPLE_RATE_HZ,
        "bucket_frames": bucket,
        "points": points,
    }
