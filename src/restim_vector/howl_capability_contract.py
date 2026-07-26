from __future__ import annotations

from copy import deepcopy
from typing import Any

CONTRACT_VERSION = "18C1"


def _number(minimum: float | None = None, maximum: float | None = None, default: float | None = None) -> dict:
    value: dict[str, Any] = {"type": "number"}
    if minimum is not None:
        value["minimum"] = minimum
    if maximum is not None:
        value["maximum"] = maximum
    if default is not None:
        value["default"] = default
    return value


def _enum(values: list[str], default: str | None = None) -> dict:
    value: dict[str, Any] = {"type": "string", "enum": values}
    if default is not None:
        value["default"] = default
    return value


HOWL_COMMAND_SPECS: dict[str, dict] = {
    "howl.transport.play": {
        "title": "Play or resume",
        "description": "Start or resume the active Howl source. Active funscripts rejoin the authoritative clock when available.",
        "permission_key": "howl_playback",
        "parameters": {},
    },
    "howl.transport.pause": {
        "title": "Pause",
        "description": "Pause playback without losing the current position.",
        "permission_key": "howl_playback",
        "parameters": {},
    },
    "howl.transport.stop": {
        "title": "Stop and reset",
        "description": "Stop playback and return the Howl player to the beginning.",
        "permission_key": "howl_playback",
        "parameters": {},
    },
    "howl.transport.seek": {
        "title": "Seek",
        "description": "Move the active seekable score to a requested position in seconds.",
        "permission_key": "howl_playback",
        "parameters": {"position_seconds": _number(0.0)},
    },
    "howl.transport.mute": {
        "title": "Mute",
        "description": "Mute Howl output.",
        "permission_key": "howl_mute",
        "parameters": {},
    },
    "howl.transport.unmute": {
        "title": "Unmute",
        "description": "Unmute Howl output.",
        "permission_key": "howl_mute",
        "parameters": {},
    },
    "howl.source.load_activity": {
        "title": "Load activity",
        "description": "Load a named onboard Howl activity while preserving the requested play or paused state.",
        "permission_key": "howl_activity",
        "parameters": {"activity_name": {"type": "string", "minLength": 1, "maxLength": 80}, "play": {"type": "boolean", "default": True}},
    },
    "howl.source.next_activity": {
        "title": "Next activity",
        "description": "Switch live to the next available onboard Howl activity.",
        "permission_key": "howl_activity",
        "parameters": {},
    },
    "howl.source.load_vector_funscript": {
        "title": "Load Vector funscript",
        "description": "Load the funscript selected in Session Hub into Howl.",
        "permission_key": "howl_funscript",
        "parameters": {"play": {"type": "boolean", "default": False}, "loop": {"type": "boolean", "default": False}},
    },
    "howl.source.load_hwl": {
        "title": "Load HWL",
        "description": "Load one indexed HWL record into Howl.",
        "permission_key": "howl_activity",
        "parameters": {"record_id": {"type": "string", "minLength": 1}, "play": {"type": "boolean", "default": True}, "loop": {"type": "boolean", "default": True}},
    },
    "howl.source.return_to_score": {
        "title": "Return to score",
        "description": "Restore the remembered scored source, its position and its transport state.",
        "permission_key": "howl_activity",
        "parameters": {},
    },
    "howl.power.adjust": {
        "title": "Adjust bounded power",
        "description": "Increase or decrease channel A, channel B or both using a small or proportional large step.",
        "permission_key": "howl_power",
        "parameters": {
            "direction": _enum(["increase", "decrease"]),
            "channel": _enum(["a", "b", "both"], "both"),
            "step": _enum(["small", "large"], "small"),
        },
    },
    "howl.frequency.range.adjust_10_percent": {
        "title": "Adjust whole frequency range",
        "description": "Shift both frequency limits up or down by ten percent while preserving range width proportionally.",
        "permission_key": "howl_frequency",
        "parameters": {"direction": _enum(["increase", "decrease"])},
    },
    "howl.frequency.lower.adjust_10_percent": {
        "title": "Adjust lower frequency limit",
        "description": "Increase or decrease only the lower frequency limit by ten percent.",
        "permission_key": "howl_frequency",
        "parameters": {"direction": _enum(["increase", "decrease"])},
    },
    "howl.frequency.upper.adjust_10_percent": {
        "title": "Adjust upper frequency limit",
        "description": "Increase or decrease only the upper frequency limit by ten percent.",
        "permission_key": "howl_frequency",
        "parameters": {"direction": _enum(["increase", "decrease"])},
    },
    "howl.frequency.set_exact": {
        "title": "Set exact frequency range",
        "description": "Set exact normalised lower and upper limits.",
        "permission_key": "howl_frequency",
        "parameters": {"minimum": _number(0.0, 1.0), "maximum": _number(0.0, 1.0)},
    },
    "howl.transform.preview": {
        "title": "Preview HWL interpretation",
        "description": "Create a transparent preview of an HWL transformation recipe. This remains manual-only in Step 18C1.",
        "permission_key": "howl_activity",
        "implementation": "manual_only",
        "parameters": {"record_id": {"type": "string"}, "recipe": {"type": "object"}},
    },
    "howl.transform.apply": {
        "title": "Apply HWL interpretation",
        "description": "Load an approved transformed HWL interpretation. This remains manual-only in Step 18C1.",
        "permission_key": "howl_activity",
        "implementation": "manual_only",
        "parameters": {"record_id": {"type": "string"}, "recipe": {"type": "object"}},
    },
}


def build_howl_capability_contract(
    *,
    performance_state: dict,
    howl_status: dict,
    permissions: dict,
    session_funscript_available: bool,
    hwl_record_count: int,
    activities: list[dict] | None = None,
) -> dict:
    """Build the live, machine-readable Howl capability contract."""
    commands = deepcopy(HOWL_COMMAND_SPECS)
    player = howl_status.get("player", {}) if isinstance(howl_status, dict) else {}
    options = howl_status.get("options", {}) if isinstance(howl_status, dict) else {}
    active = performance_state.get("active", {}) if isinstance(performance_state, dict) else {}
    return_target = performance_state.get("return_target") if isinstance(performance_state, dict) else None
    duration = float(player.get("duration", 0.0) or 0.0)
    source_type = str(active.get("source_type") or "idle")

    activities = [a for a in (activities or []) if isinstance(a, dict)]
    activity_names = [str(a.get("name")) for a in activities if a.get("name")]

    commands["howl.transport.seek"]["parameters"]["position_seconds"]["maximum"] = duration if duration > 0 else None
    commands["howl.transport.seek"]["available"] = source_type in {"hwl", "transformed_hwl", "funscript"} and duration > 0
    commands["howl.source.return_to_score"]["available"] = bool(return_target)
    commands["howl.source.load_vector_funscript"]["available"] = bool(session_funscript_available)
    commands["howl.source.load_hwl"]["available"] = hwl_record_count > 0
    commands["howl.source.load_activity"]["available"] = bool(activity_names)
    commands["howl.source.next_activity"]["available"] = bool(activity_names)
    if activity_names:
        commands["howl.source.load_activity"]["parameters"]["activity_name"]["enum"] = activity_names

    for command, spec in commands.items():
        spec.setdefault("implementation", "native")
        spec.setdefault("available", True)
        permission = str(permissions.get(spec["permission_key"], "approved"))
        spec["permission"] = permission
        spec["executable_by_gwendolyn"] = spec["implementation"] == "native" and spec["available"] and permission == "approved"
        if permission == "manual":
            spec["unavailable_reason"] = "Permission is manual only."
        elif permission == "ask":
            spec["requires_confirmation"] = True
        if not spec["available"] and "unavailable_reason" not in spec:
            if command == "howl.source.return_to_score":
                spec["unavailable_reason"] = "No scored return target is remembered."
            elif command == "howl.source.load_vector_funscript":
                spec["unavailable_reason"] = "No Session Hub funscript is available."
            elif command == "howl.source.load_hwl":
                spec["unavailable_reason"] = "The HWL library is empty."
            elif command.startswith("howl.source.load_activity") or command.endswith("next_activity"):
                spec["unavailable_reason"] = "Howl has not reported any onboard activities."
            elif command == "howl.transport.seek":
                spec["unavailable_reason"] = "The active source is not currently seekable."

    return {
        "contract": "gwendolyn.howl",
        "contract_version": CONTRACT_VERSION,
        "state": {
            "active_source": active,
            "transport": performance_state.get("transport_state") or ("playing" if player.get("playing") else "paused"),
            "position_seconds": float(player.get("position", active.get("position_seconds", 0.0)) or 0.0),
            "duration_seconds": duration,
            "clock": performance_state.get("clock", {}),
            "frequency": {
                "minimum": float(options.get("freq_range_min", 0.0) or 0.0),
                "maximum": float(options.get("freq_range_max", 1.0) or 1.0),
            },
            "limits": {
                "channel_a": int(options.get("power_a_limit", 0) or 0),
                "channel_b": int(options.get("power_b_limit", 0) or 0),
            },
            "muted": bool(options.get("mute", False)),
            "return_target": return_target,
            "permissions_summary": performance_state.get("permissions_summary", "approved"),
        },
        "commands": commands,
    }
