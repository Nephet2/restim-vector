"""Platform-neutral active performance descriptors for Step 18A14."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCORED_SOURCE_TYPES = {"hwl", "transformed_hwl", "funscript", "darling"}
SOURCE_MODES = {"idle", "score", "generator"}


@dataclass(slots=True)
class PerformanceSource:
    source_type: str = "idle"
    title: str = ""
    identity: str = ""
    mode: str = "idle"
    position_seconds: float = 0.0
    transport_state: str = "stopped"
    clock_source: str = "none"
    clock_authoritative: bool = False
    transformation: dict[str, Any] = field(default_factory=dict)
    context_provider: str = "none"

    def normalised(self) -> "PerformanceSource":
        mode = self.mode if self.mode in SOURCE_MODES else "idle"
        transport = self.transport_state if self.transport_state in {"playing", "paused", "stopped"} else "stopped"
        return PerformanceSource(
            source_type=str(self.source_type or "idle"),
            title=str(self.title or ""),
            identity=str(self.identity or ""),
            mode=mode,
            position_seconds=max(0.0, float(self.position_seconds or 0.0)),
            transport_state=transport,
            clock_source=str(self.clock_source or "none"),
            clock_authoritative=bool(self.clock_authoritative),
            transformation=dict(self.transformation or {}),
            context_provider=str(self.context_provider or "none"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self.normalised())


@dataclass(slots=True)
class UnifiedPerformanceState:
    active: PerformanceSource = field(default_factory=PerformanceSource)
    return_target: PerformanceSource | None = None
    transition_count: int = 0
    last_transition: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active.to_dict(),
            "return_target": self.return_target.to_dict() if self.return_target else None,
            "transition_count": max(0, int(self.transition_count)),
            "last_transition": dict(self.last_transition or {}),
        }


MIXED_SOURCE_SCENARIOS = [
    {"id": "funscript-generator-return", "sequence": ["funscript", "generator", "return"], "expected": "Return to the same funscript position and transport state."},
    {"id": "hwl-generator-return", "sequence": ["hwl", "generator", "return"], "expected": "Return to the same HWL position and transport state."},
    {"id": "transformed-generator-return", "sequence": ["transformed_hwl", "generator", "return"], "expected": "Restore the exact transformation recipe and position."},
    {"id": "generator-new-hwl", "sequence": ["generator", "hwl"], "expected": "New HWL becomes active while transport state is preserved."},
    {"id": "video-clock-funscript", "sequence": ["video_clock", "funscript"], "expected": "Funscript joins the authoritative media position before handover completes."},
    {"id": "paused-preservation", "sequence": ["paused_source", "new_source"], "expected": "The new source remains paused."},
    {"id": "large-file-handover", "sequence": ["active_source", "large_hwl"], "expected": "Preparation may take time; the eventual handover has no material perceptible gap."},
]
