from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from aiohttp import web

APP_KEYS = ("mpc_hc", "multifunplayer", "restim", "vector_launcher")
SETTING_TEXT_KEYS = ("video_player_name", "video_player_arguments")
FOLDER_KEYS = ("sessions_folder", "logs_folder")


def _app_data_dir() -> Path:
    root = os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
    if root:
        return Path(root) / "ReStimVector"
    return Path.home() / ".config" / "ReStimVector"


def _clean_path(value: Any) -> str:
    return str(value or "").strip().strip('"')


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", value).strip(" .")
    return cleaned or "Untitled Session"


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(default)
    return data if isinstance(data, dict) else dict(default)


def analyse_funscript(path_text: str) -> dict[str, Any]:
    path = Path(path_text) if path_text else None
    result: dict[str, Any] = {
        "found": bool(path and path.is_file()),
        "valid": False,
        "action_count": 0,
        "duration_seconds": None,
        "detail": "No funscript selected",
    }
    if not path or not path.is_file():
        if path_text:
            result["detail"] = "Funscript file was not found"
        return result
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        actions = payload.get("actions", []) if isinstance(payload, dict) else []
        if not isinstance(actions, list):
            raise ValueError("actions must be a list")
        times = [int(item.get("at", 0)) for item in actions if isinstance(item, dict)]
        result.update(
            valid=True,
            action_count=len(times),
            duration_seconds=(max(times) / 1000.0 if times else 0.0),
            detail=f"Valid funscript with {len(times):,} actions",
        )
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        result["detail"] = f"Unable to parse funscript: {exc}"
    return result


@dataclass
class HubSettings:
    mpc_hc: str = ""
    video_player_name: str = "Video Player"
    video_player_arguments: str = ""
    multifunplayer: str = ""
    restim: str = ""
    vector_launcher: str = ""
    sessions_folder: str = ""
    logs_folder: str = ""


@dataclass
class RelationshipProfile:
    preferred_name: str = ""
    preferred_tone: str = "warm, confident and restrained"
    initiative: str = "high when invited"
    speech_density: str = "sparse-to-balanced"
    silence_preference: str = "comfortable"
    challenge_preference: str = "encouraging with occasional testing"
    behaviours_to_avoid: list[str] = field(default_factory=lambda: [
        "constant praise", "excessive reassurance", "customer-service phrasing"
    ])


@dataclass
class ContinuityMemory:
    schema_version: int = 1
    relationship: RelationshipProfile = field(default_factory=RelationshipProfile)
    approved_acting_notes: list[str] = field(default_factory=list)
    proposed_acting_notes: list[str] = field(default_factory=list)
    recent_session_summaries: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SessionPackage:
    schema_version: int = 2
    format_name: str = "ReStim Vector Session Definition"
    name: str = "Untitled Session"
    platform: str = "vector"
    description: str = ""
    media_path: str = ""
    funscript_path: str = ""
    companion_profile: str = "Warm Encourager"
    opening_line: str = ""
    theme: str = ""
    objective: str = ""
    outcome_intent: str = "resolved"
    preferred_source: str = "Script Hub"
    fallback_source: str = "Darling"
    launch_multifunplayer: bool = False
    initial_movement: str = "Full Sweep"
    initial_texture: str = "Baseline"
    initial_direction: str = "Forward"
    volume_min: int = 20
    volume_max: int = 80
    auto_execute: bool = False
    allowed_actions: list[str] = field(default_factory=lambda: [
        "movement", "texture", "direction", "volume", "timed_texture_improvisation", "stop"
    ])
    phases: list[dict[str, Any]] = field(default_factory=list)
    closing_stop_output: bool = True
    closing_line: str = ""
    heart_rate_observational: bool = True
    notes: str = ""
    stagecraft_profile: str | None = None


def validate_session_definition(session: SessionPackage) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if session.schema_version != 2:
        warnings.append(f"Loaded schema version {session.schema_version}; current schema is version 2")
    if not session.name.strip():
        errors.append("Session name is required")
    if session.platform not in {"vector", "howl"}:
        errors.append("Session platform must be ReStim / Vector or Howl / Coyote")
    if session.outcome_intent not in {"sustained", "resolved", "open", "culminating", "user_directed"}:
        errors.append("Outcome intent is not recognised")
    if session.preferred_source not in {"Script Hub", "MFP", "Darling", "Either"}:
        errors.append("Preferred source must be Script Hub, MFP, Darling or Either")
    if session.fallback_source not in {"MFP", "Darling", "None"}:
        errors.append("Fallback source must be MFP, Darling or None")
    if session.initial_direction not in {"Forward", "Reverse"}:
        errors.append("Initial direction must be Forward or Reverse")
    if not 0 <= int(session.volume_min) <= 100 or not 0 <= int(session.volume_max) <= 100:
        errors.append("Volume limits must be between 0 and 100")
    if int(session.volume_min) > int(session.volume_max):
        errors.append("Volume minimum cannot exceed volume maximum")
    if int(session.volume_max) - int(session.volume_min) < 5:
        warnings.append("Volume range has very little operating headroom")
    if not isinstance(session.allowed_actions, list) or not all(isinstance(x, str) for x in session.allowed_actions):
        errors.append("Allowed actions must be a list of names")
    if not isinstance(session.phases, list):
        errors.append("Phases must be a list")
    else:
        for index, phase in enumerate(session.phases, start=1):
            if not isinstance(phase, dict):
                errors.append(f"Phase {index} must be an object")
                continue
            if not str(phase.get("name", "")).strip():
                errors.append(f"Phase {index} requires a name")
            duration = phase.get("duration_seconds")
            if duration is not None:
                try:
                    if int(duration) <= 0:
                        raise ValueError
                except (TypeError, ValueError):
                    errors.append(f"Phase {index} duration must be a positive number of seconds")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


class SessionHub:
    def __init__(self) -> None:
        self.data_dir = _app_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self.current_session_path = self.data_dir / "current_session.json"
        self.continuity_path = self.data_dir / "gwendolyn_continuity.json"
        self.settings = HubSettings(**{
            key: _clean_path(value)
            for key, value in _read_json(self.settings_path, {}).items()
            if key in HubSettings.__dataclass_fields__
        })
        self.session = SessionPackage(**{
            key: value
            for key, value in _read_json(self.current_session_path, {}).items()
            if key in SessionPackage.__dataclass_fields__
        })
        raw_continuity = _read_json(self.continuity_path, {})
        raw_relationship = raw_continuity.get("relationship", {}) if isinstance(raw_continuity, dict) else {}
        self.continuity = ContinuityMemory(
            schema_version=int(raw_continuity.get("schema_version", 1)) if isinstance(raw_continuity, dict) else 1,
            relationship=RelationshipProfile(**{k: v for k, v in raw_relationship.items() if k in RelationshipProfile.__dataclass_fields__}),
            approved_acting_notes=list(raw_continuity.get("approved_acting_notes", [])) if isinstance(raw_continuity, dict) else [],
            proposed_acting_notes=list(raw_continuity.get("proposed_acting_notes", [])) if isinstance(raw_continuity, dict) else [],
            recent_session_summaries=list(raw_continuity.get("recent_session_summaries", [])) if isinstance(raw_continuity, dict) else [],
        )
        self.last_saved_path = ""
        self.launched_processes: dict[str, subprocess.Popen[Any]] = {}
        self.launch_messages: list[str] = []

    def _write_settings(self) -> None:
        self.settings_path.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")

    def _write_current_session(self) -> None:
        self.current_session_path.write_text(json.dumps(asdict(self.session), indent=2), encoding="utf-8")

    def _write_continuity(self) -> None:
        self.continuity_path.write_text(json.dumps(asdict(self.continuity), indent=2), encoding="utf-8")

    def update_continuity(self, data: dict[str, Any]) -> None:
        relationship = data.get("relationship", {})
        if isinstance(relationship, dict):
            for key in RelationshipProfile.__dataclass_fields__:
                if key in relationship:
                    value = relationship[key]
                    if key == "behaviours_to_avoid" and isinstance(value, str):
                        value = [x.strip() for x in value.splitlines() if x.strip()]
                    setattr(self.continuity.relationship, key, value)
        for key in ("approved_acting_notes", "proposed_acting_notes"):
            if key in data:
                value = data[key]
                if isinstance(value, str):
                    value = [x.strip() for x in value.splitlines() if x.strip()]
                setattr(self.continuity, key, list(value)[-20:])
        if "add_session_summary" in data:
            summary = data["add_session_summary"]
            if not isinstance(summary, dict) or not str(summary.get("summary", "")).strip():
                raise ValueError("A session summary requires summary text")
            clean = {
                "created_at": str(summary.get("created_at") or time.strftime("%Y-%m-%d %H:%M:%S")),
                "session_name": str(summary.get("session_name") or self.session.name),
                "summary": str(summary.get("summary", "")).strip(),
                "outcome": str(summary.get("outcome", "")).strip(),
                "follow_up": str(summary.get("follow_up", "")).strip(),
            }
            self.continuity.recent_session_summaries.append(clean)
            self.continuity.recent_session_summaries = self.continuity.recent_session_summaries[-12:]
        if data.get("clear_recent_summaries"):
            self.continuity.recent_session_summaries = []
        self._write_continuity()

    def approve_proposed_notes(self) -> None:
        for note in self.continuity.proposed_acting_notes:
            if note not in self.continuity.approved_acting_notes:
                self.continuity.approved_acting_notes.append(note)
        self.continuity.approved_acting_notes = self.continuity.approved_acting_notes[-20:]
        self.continuity.proposed_acting_notes = []
        self._write_continuity()

    def continuity_context(self) -> str:
        r = self.continuity.relationship
        summaries = self.continuity.recent_session_summaries[-3:]
        return (
            "Continuity passport: "
            f"preferred name={r.preferred_name}; tone={r.preferred_tone}; initiative={r.initiative}; "
            f"speech density={r.speech_density}; silence={r.silence_preference}; challenge={r.challenge_preference}. "
            f"Avoid={r.behaviours_to_avoid}. Approved acting notes={self.continuity.approved_acting_notes[-8:]}. "
            f"Recent session summaries={summaries}. Current session title={self.session.name}; "
            f"objective={self.session.objective}; companion profile={self.session.companion_profile}. "
            "Treat summaries as factual continuity, not permission to invent preferences or psychological conclusions. "
        )

    def update_settings(self, data: dict[str, Any]) -> None:
        for key in (*APP_KEYS, *FOLDER_KEYS, *SETTING_TEXT_KEYS):
            if key in data:
                setattr(self.settings, key, _clean_path(data[key]))
        self._write_settings()

    def update_session(self, data: dict[str, Any]) -> None:
        text_keys = (
            "name", "platform", "description", "media_path", "funscript_path", "companion_profile",
            "opening_line", "theme", "objective", "preferred_source", "fallback_source",
            "initial_movement", "initial_texture", "initial_direction", "closing_line", "notes",
        )
        for key in text_keys:
            if key in data:
                setattr(self.session, key, _clean_path(data[key]))
        for key in ("volume_min", "volume_max"):
            if key in data:
                setattr(self.session, key, int(data[key]))
        for key in ("auto_execute", "closing_stop_output", "heart_rate_observational", "launch_multifunplayer"):
            if key in data:
                setattr(self.session, key, bool(data[key]))
        for key in ("allowed_actions", "phases"):
            if key in data:
                value = data[key]
                if isinstance(value, str):
                    value = json.loads(value or "[]")
                setattr(self.session, key, value)
        validation = validate_session_definition(self.session)
        if not validation["valid"]:
            raise ValueError("; ".join(validation["errors"]))
        self._write_current_session()

    def readiness(self) -> dict[str, Any]:
        apps = {
            key: {
                "configured": bool(getattr(self.settings, key)),
                "found": Path(getattr(self.settings, key)).is_file() if getattr(self.settings, key) else False,
            }
            for key in APP_KEYS
        }
        folders = {
            key: {
                "configured": bool(getattr(self.settings, key)),
                "found": Path(getattr(self.settings, key)).is_dir() if getattr(self.settings, key) else False,
            }
            for key in FOLDER_KEYS
        }
        media_configured = bool(self.session.media_path)
        media_found = bool(media_configured and Path(self.session.media_path).is_file())
        funscript = analyse_funscript(self.session.funscript_path)
        if self.session.platform == "howl":
            # Howl is an external Android execution platform. Its live connection
            # is verified on the Howl page; Session Hub only requires the selected
            # source and, when used, the video player.
            required_apps_ready = True
            if media_configured:
                required_apps_ready = apps["mpc_hc"]["found"] and media_found
        else:
            required_apps_ready = apps["restim"]["found"]
            if media_configured:
                required_apps_ready = required_apps_ready and apps["mpc_hc"]["found"] and media_found
            if self.session.launch_multifunplayer:
                required_apps_ready = required_apps_ready and apps["multifunplayer"]["found"]
        definition = validate_session_definition(self.session)
        return {
            "definition": definition,
            "applications": apps,
            "folders": folders,
            "media": {"configured": media_configured, "found": media_found if media_configured else True, "optional": True},
            "funscript": funscript,
            "ready": bool(required_apps_ready and funscript["valid"] and definition["valid"]),
            "media_duration_seconds": None,
            "duration_comparison": ("Video-clock mode available" if media_configured else "No media selected; use Script Hub internal transport"),
        }


    def _process_status(self) -> dict[str, Any]:
        status: dict[str, Any] = {}
        for key in APP_KEYS:
            proc = self.launched_processes.get(key)
            if proc is None:
                status[key] = {"launched_by_hub": False, "running": False, "pid": None}
                continue
            running = proc.poll() is None
            status[key] = {"launched_by_hub": True, "running": running, "pid": proc.pid}
        return status

    @staticmethod
    def _launch_command(path_text: str, extra_args: list[str] | None = None) -> subprocess.Popen[Any]:
        path = Path(path_text)
        if not path.is_file():
            raise ValueError(f"Application was not found: {path}")
        args = [str(path), *(extra_args or [])]
        suffix = path.suffix.lower()
        kwargs: dict[str, Any] = {"cwd": str(path.parent)}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if suffix in {".bat", ".cmd"}:
                args = ["cmd.exe", "/c", str(path), *(extra_args or [])]
            elif suffix == ".py":
                args = [sys.executable, str(path), *(extra_args or [])]
        elif suffix == ".py":
            args = [sys.executable, str(path), *(extra_args or [])]
        return subprocess.Popen(args, **kwargs)

    def launch_application(self, key: str, *, include_media: bool = False) -> dict[str, Any]:
        if key not in APP_KEYS:
            raise ValueError("Unsupported application")
        # An explicit ReStim launch is an unambiguous request to use the
        # ReStim / Vector path.  Persist it so a previous Howl session cannot
        # leave the launch dashboard and capability firewall out of step.
        if key == "restim" and self.session.platform != "vector":
            self.session.platform = "vector"
            self._write_current_session()
        existing = self.launched_processes.get(key)
        if existing is not None and existing.poll() is None:
            return {"key": key, "launched": False, "detail": "Already running from Session Hub", "pid": existing.pid}
        path_text = getattr(self.settings, key)
        extra: list[str] = []
        if key == "mpc_hc":
            configured_args = str(self.settings.video_player_arguments or "").strip()
            if configured_args:
                import shlex
                extra.extend(shlex.split(configured_args, posix=(os.name != "nt")))
        if key == "mpc_hc" and include_media and self.session.media_path:
            media = Path(self.session.media_path)
            if not media.is_file():
                raise ValueError("Selected media file was not found")
            extra.append(str(media))
        proc = self._launch_command(path_text, extra)
        self.launched_processes[key] = proc
        display_name = self.settings.video_player_name.strip() or "Video Player" if key == "mpc_hc" else key.replace("_", " ")
        detail = f"Launched {display_name}"
        if extra:
            detail += " with selected media"
        self.launch_messages.append(f"{time.strftime('%H:%M:%S')} {detail}")
        self.launch_messages = self.launch_messages[-20:]
        return {"key": key, "launched": True, "detail": detail, "pid": proc.pid}

    async def launch_session(self) -> list[dict[str, Any]]:
        readiness = self.readiness()
        if not readiness["ready"]:
            raise ValueError("Complete the readiness checks before launching the session")
        results: list[dict[str, Any]] = []
        # Vector is already hosting Session Hub, so do not launch a duplicate.
        launch_order: list[str] = []
        if self.session.platform == "vector":
            launch_order.append("restim")
            if self.session.launch_multifunplayer:
                launch_order.append("multifunplayer")
        if self.session.media_path:
            launch_order.append("mpc_hc")
        for key in launch_order:
            result = self.launch_application(key, include_media=(key == "mpc_hc"))
            results.append(result)
            await asyncio.sleep(0.45)
        if self.session.platform == "howl":
            results.append({"key": "howl", "launched": False, "detail": "Howl / Coyote selected; use the connected Android Howl adapter", "pid": None})
            results.append({"key": "restim", "launched": False, "detail": "ReStim launch omitted for Howl platform", "pid": None})
            results.append({"key": "multifunplayer", "launched": False, "detail": "MFP is not used by the Howl platform", "pid": None})
        elif not self.session.launch_multifunplayer:
            results.append({"key": "multifunplayer", "launched": False, "detail": "Optional launch disabled", "pid": None})
        if not self.session.media_path:
            results.append({"key": "mpc_hc", "launched": False, "detail": "No media selected; Script Hub internal transport available", "pid": None})
        results.append({"key": "vector_launcher", "launched": False, "detail": "Vector is already running", "pid": os.getpid()})
        return results

    def launch_receipt(self) -> dict[str, Any]:
        processes = self._process_status()
        platform = self.session.platform
        return {
            "active_platform": "Howl / Coyote" if platform == "howl" else "ReStim / Vector",
            "platform_key": platform,
            "restim_launched_by_session_hub": bool(processes.get("restim", {}).get("launched_by_hub")),
            "multifunplayer_launched_by_session_hub": bool(processes.get("multifunplayer", {}).get("launched_by_hub")),
            "video_player_launched_by_session_hub": bool(processes.get("mpc_hc", {}).get("launched_by_hub")),
            "vector_physical_capabilities_enabled": platform == "vector",
            "howl_physical_capabilities_enabled": platform == "howl",
            "gwendolyn_capability_scope": "Howl only" if platform == "howl" else "Vector only",
        }

    def public_state(self) -> dict[str, Any]:
        return {
            "ok": True,
            "settings": asdict(self.settings),
            "session": asdict(self.session),
            "continuity": asdict(self.continuity),
            "session_passport": self.continuity_context(),
            "readiness": self.readiness(),
            "processes": self._process_status(),
            "launch_messages": list(self.launch_messages),
            "launch_receipt": self.launch_receipt(),
            "storage": {
                "settings_file": str(self.settings_path),
                "current_session_file": str(self.current_session_path),
                "continuity_file": str(self.continuity_path),
                "last_saved_session": self.last_saved_path,
            },
        }

    def save_named_session(self) -> Path:
        folder_text = self.settings.sessions_folder
        if not folder_text:
            raise ValueError("Choose a default Sessions folder first")
        folder = Path(folder_text)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{_safe_filename(self.session.name)}.session.json"
        path.write_text(json.dumps(asdict(self.session), indent=2), encoding="utf-8")
        self.last_saved_path = str(path)
        return path

    def load_session(self, path_text: str) -> Path:
        path = Path(path_text)
        payload = _read_json(path, {})
        if not payload:
            raise ValueError("The selected file is not a valid session package")
        # Version 1 packages remain loadable; missing version 2 fields receive conservative defaults.
        if int(payload.get("schema_version", 1)) == 1:
            payload = {**payload, "schema_version": 2, "format_name": "ReStim Vector Session Definition"}
        self.session = SessionPackage(**{
            key: value for key, value in payload.items() if key in SessionPackage.__dataclass_fields__
        })
        validation = validate_session_definition(self.session)
        if not validation["valid"]:
            raise ValueError("Invalid session definition: " + "; ".join(validation["errors"]))
        self.last_saved_path = str(path)
        self._write_current_session()
        return path

    @staticmethod
    def _dialog_sync(kind: str) -> str:
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError as exc:
            raise RuntimeError("Native file dialogs are unavailable in this Python installation") from exc
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            if kind in FOLDER_KEYS:
                return filedialog.askdirectory(title=f"Choose {kind.replace('_', ' ').title()}") or ""
            if kind == "media":
                types = [("Media files", "*.mp4 *.mkv *.avi *.wmv *.mov *.webm *.mp3 *.wav *.flac"), ("All files", "*.*")]
            elif kind == "funscript":
                types = [("Funscript", "*.funscript *.json"), ("All files", "*.*")]
            elif kind == "load_session":
                types = [("Session package", "*.session.json *.json"), ("All files", "*.*")]
            elif kind == "vector_launcher":
                types = [("Vector launcher", "*.bat *.cmd *.exe *.py"), ("All files", "*.*")]
            else:
                types = [("Applications", "*.exe *.bat *.cmd"), ("All files", "*.*")]
            return filedialog.askopenfilename(title=f"Choose {kind.replace('_', ' ').title()}", filetypes=types) or ""
        finally:
            root.destroy()

    async def browse(self, kind: str) -> str:
        allowed = set(APP_KEYS) | set(FOLDER_KEYS) | {"media", "funscript", "load_session"}
        if kind not in allowed:
            raise ValueError("Unsupported browse target")
        return await asyncio.to_thread(self._dialog_sync, kind)


SESSION_HUB_HTML = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReStim Vector — Session Hub</title>
<style>
:root{font-family:Inter,Segoe UI,sans-serif;color:#202235;background:#f7f6fb;--accent:#6657d9;--line:#dcd8ef;--muted:#6f7285;--panel:#fff;--soft:#f8f7fd}*{box-sizing:border-box}body{margin:0;background:#f7f6fb}.shell{max-width:1120px;margin:auto;padding:14px 18px 28px}.top{display:flex;justify-content:space-between;align-items:center;gap:18px;min-height:44px}.top>strong{font-size:14px}.nav{display:flex;gap:7px;flex-wrap:wrap}.nav a{color:#39364d;text-decoration:none;border:1px solid var(--line);background:white;padding:7px 12px;border-radius:8px;font-size:13px}.nav a:hover{border-color:#b9b0e8;background:#fbfaff}.hero{margin:8px 0 12px;padding:18px;border:1px solid var(--line);border-radius:14px;background:white;color:#202235;box-shadow:0 5px 20px #3d34640a}.hero:before{content:'GWENDOLYN · INTELLIGENT SESSION CONDUCTOR';display:block;color:var(--accent);font-size:10px;font-weight:800;letter-spacing:.08em;margin-bottom:7px}.hero h1{margin:0 0 5px;font-size:25px}.hero p{margin:0;color:var(--muted);font-size:13px;line-height:1.45}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.card{background:var(--panel);border:1px solid var(--line);border-radius:13px;padding:15px;box-shadow:0 4px 16px #30275a08}.card h2{margin:0 0 4px;font-size:17px}.muted{color:var(--muted);font-size:12px;margin:0 0 12px}.field{display:grid;grid-template-columns:145px 1fr auto;gap:8px;align-items:center;margin:8px 0}.field label{font-size:12px;font-weight:700}.field input,.field select,.field textarea{width:100%;border:1px solid #d5d1e7;border-radius:8px;padding:8px;background:#fff}.field textarea{min-height:70px;resize:vertical}.button{border:1px solid var(--accent);border-radius:8px;padding:8px 12px;background:var(--accent);color:white;font-weight:700;cursor:pointer}.button.secondary{background:white;color:#39364d;border-color:var(--line)}.button.good{background:var(--accent);border-color:var(--accent)}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.readiness{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}.check{border:1px solid var(--line);border-radius:9px;padding:9px;display:flex;justify-content:space-between;gap:10px}.ok{color:#16805c;font-weight:750}.bad{color:#ad3341;font-weight:750}.note{margin-top:10px;padding:10px;border-radius:9px;background:var(--soft);color:#55566b;font-size:12px}.preflight{display:grid;gap:8px;margin-top:10px}.preflight label{display:flex;align-items:flex-start;gap:8px;padding:9px;border:1px solid var(--line);border-radius:9px;background:#fff;font-size:12px}.preflight input{margin-top:2px;transform:scale(1.1)}.status{min-height:20px;margin-top:10px;font-size:12px;color:#55566b}.ready-banner{font-size:19px;font-weight:800;padding:12px;border-radius:10px;background:var(--soft)}.ready-banner.yes{background:#eaf8f2;color:#087a55}.wide{grid-column:1/-1}@media(max-width:850px){.grid{grid-template-columns:1fr}.field{grid-template-columns:1fr}.wide{grid-column:auto}.shell{padding:10px}}
</style></head><body><div class="shell">
<div class="top"><strong>Gwendolyn</strong><nav class="nav"><a hidden aria-hidden="true" href="/session-hub">Session Hub</a><a href="/">Vector</a><a href="/gwendolyn/live">Gwendolyn Live</a><a href="/profiler">Script Map</a><a href="/howl">Howl</a></nav></div>
<section class="hero"><h1>Session Hub</h1><p>Choose the execution platform, media and score for the session. Gwendolyn personality, direction and continuity are configured in Gwendolyn Live; Vector remains the authority for output limits and texture.</p></section>
<div class="grid">
<div hidden aria-hidden="true"><span>Pre-session safety and calibration</span><span>Hard Neutral is visible and immediately accessible.</span><input class="preflight-check"><input class="preflight-check"><input class="preflight-check"><input class="preflight-check"></div>
<section class="card wide"><h2>Session platform and pre-flight</h2><p class="muted">Choose one execution platform. Gwendolyn receives only that platform’s capabilities for the session.</p><div class="field"><label>Session platform</label><select id="platform"><option value="vector">ReStim / Vector</option><option value="howl">Howl / Coyote</option></select><span></span></div><div class="note"><strong>Universal rule:</strong> configure the device and its physical limits before delegated control. Keep the physical stop, mute or neutral action immediately accessible.</div><div id="universalChecks" class="preflight"><label><input class="preflight-check universal" type="checkbox">Device connection and selected source have been confirmed.</label><label><input class="preflight-check universal" type="checkbox">Output begins conservatively and the user-defined limits have been checked.</label><label><input class="preflight-check universal" type="checkbox">The physical stop, mute or neutral control is immediately accessible.</label></div><div id="vectorChecks" class="preflight"><label><input class="preflight-check vector-only" type="checkbox">ReStim path calibration and electrode contact have been checked.</label><label><input class="preflight-check vector-only" type="checkbox">Vector ranges and Hard Neutral have been tested conservatively.</label></div><div id="howlChecks" class="preflight" style="display:none"><label><input class="preflight-check howl-only" type="checkbox">Howl is connected and the intended activity or funscript is loaded.</label><label><input class="preflight-check howl-only" type="checkbox">Howl channel limits, mute state and preferred onboard interpretation settings have been confirmed.</label></div><div id="preflightStatus" class="status">Complete the checks for the selected platform to enable Launch session.</div></section>
<section class="card"><h2>Environment setup</h2><p class="muted">These machine-specific paths are saved privately under your Windows user profile.</p>
<div id="apps"></div><div class="actions"><button class="button good" onclick="saveSettings()">Save environment</button></div><div class="status" id="settingsStatus"></div></section>
<section class="card"><h2>Session package</h2><p class="muted">A portable description of this experience. API keys and application paths are never included.</p>
<div class="field"><label>Session name</label><input id="name"><span></span></div>
<div class="field"><label>Description</label><input id="description"><span></span></div>
<div class="field"><label>Media</label><input id="media_path"><button class="button secondary" onclick="browse('media','media_path')">Browse</button></div>
<div class="field"><label>Funscript</label><input id="funscript_path"><button class="button secondary" onclick="browse('funscript','funscript_path')">Browse</button></div><div class="field"><label>Script awareness</label><div><a class="button secondary" href="/profiler">Open high-resolution script map</a><div class="muted" style="margin-top:6px">Script Hub can follow the authoritative video clock or use its internal no-video transport.</div></div><span></span></div>
<div hidden aria-hidden="true"><div class="field" hidden aria-hidden="true"><label>Companion profile</label><input id="companion_profile"></div><div class="field" hidden aria-hidden="true"><label>Opening line</label><textarea id="opening_line"></textarea></div><div class="field" hidden aria-hidden="true"><label>Session objective</label><textarea id="objective"></textarea></div><div class="field" hidden aria-hidden="true"><label>Outcome intent</label><input id="outcome_intent"></div></div>
<div class="field"><label>Session control</label><select id="preferred_source"><option selected>Script Hub</option><option>MFP compatibility</option><option>Darling generator</option></select><span class="muted">Script Hub is the normal orchestration source.</span></div>
<div class="field"><label>MultiFunPlayer</label><label style="font-weight:400"><input id="launch_multifunplayer" type="checkbox"> Launch with session</label><span class="muted">Optional compatibility path; off by default.</span></div>
<div class="field"><label>Fallback source</label><select id="fallback_source"><option>Darling</option><option>MFP</option><option>None</option></select><span></span></div>
<div class="actions"><button class="button" onclick="saveSession(false)">Update current</button><button class="button good" onclick="saveSession(true)">Save reusable session</button><button class="button secondary" onclick="loadSession()">Load session</button></div><div class="status" id="sessionStatus"></div></section>
<section class="card wide"><h2>Launch dashboard</h2><p class="muted">Vector is already running. Launch Session starts ReStim and, when media is selected, the configured Video Player. MultiFunPlayer launches only when its compatibility checkbox is enabled.</p><div class="actions"><button id="launchSession" class="button good" onclick="launchSession()" disabled>Launch session</button><button class="button secondary" onclick="launchOne('restim')">Launch ReStim</button><button class="button secondary" onclick="launchOne('multifunplayer')">Launch MultiFunPlayer</button><button class="button secondary" onclick="launchOne('mpc_hc')">Launch Video Player + media</button><button class="button secondary" onclick="launchOne('vector_launcher')">Launch another Vector</button></div><div class="status" id="launchStatus"></div><div class="readiness" id="processes"></div></section><section class="card wide"><h2>Readiness</h2><p class="muted">Paths and session files are validated before launch.</p><div class="note"><strong>ReStim pre-flight:</strong> calibrate ReStim for even perceived intensity across the full path before the session begins. Uneven calibration can make a scene change feel like an unintended volume change.</div><div id="readyBanner" class="ready-banner">Checking…</div><div class="readiness" id="readiness"></div><div class="note" id="analysis"></div></section>
</div></div>
<script>
const fields={mpc_hc:'Video Player executable',multifunplayer:'MultiFunPlayer',restim:'ReStim',vector_launcher:'Vector launcher',sessions_folder:'Default Sessions folder',logs_folder:'Optional Logs folder'};
function fieldHtml(k,label){return `<div class="field"><label>${label}</label><input id="${k}"><button class="button secondary" onclick="browse('${k}','${k}')">Browse</button></div>`}
document.getElementById('apps').innerHTML=Object.entries(fields).map(([k,v])=>fieldHtml(k,v)).join('')+`<div class="field"><label>Video Player name</label><input id="video_player_name" placeholder="HereSphere, MPC-HC, MPV, VLC…"><span></span></div><div class="field"><label>Launch arguments</label><input id="video_player_arguments" placeholder="Optional player-specific arguments"><span></span></div>`;
async function api(url,body){const r=await fetch(url,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});const d=await r.json();if(!r.ok||d.ok===false)throw new Error(d.detail||'Request failed');return d}
async function refresh(){try{const d=await api('/api/session-hub/state');for(const k of Object.keys(fields)){const el=document.getElementById(k);if(el)el.value=d.settings[k]||''}for(const k of ['video_player_name','video_player_arguments']){const el=document.getElementById(k);if(el)el.value=d.settings[k]||''}for(const k of ['name','platform','description','media_path','funscript_path','preferred_source','fallback_source']){const el=document.getElementById(k);if(el)el.value=d.session[k]||el.value||''}const mfp=document.getElementById('launch_multifunplayer');if(mfp)mfp.checked=!!d.session.launch_multifunplayer;render(d.readiness,d.storage,d.processes)}catch(e){document.getElementById('analysis').textContent=e.message}}
function mark(label,obj){const good=obj.found||obj.valid;return `<div class="check"><span>${label}</span><span class="${good?'ok':'bad'}">${good?'Ready':'Not ready'}</span></div>`}
function processMark(label,obj){const good=obj&&obj.running;return `<div class="check"><span>${label}</span><span class="${good?'ok':'bad'}">${good?'Running':'Not launched by Hub'}</span></div>`}
function render(r,storage,processes){document.getElementById('readyBanner').className='ready-banner '+(r.ready?'yes':'');document.getElementById('readyBanner').textContent=r.ready?'Session package is ready for the next integration step':'Configuration is incomplete';const a=r.applications;const def=r.definition||{valid:true,errors:[],warnings:[]};const platform=(document.getElementById('platform')||{}).value||'vector';document.getElementById('readiness').innerHTML=`<div class="check"><span>Session definition v2</span><span class="${def.valid?'ok':'bad'}">${def.valid?'Valid':'Invalid'}</span></div>`+mark('Video Player',a.mpc_hc)+(platform==='vector'?mark('MultiFunPlayer',a.multifunplayer)+mark('ReStim',a.restim)+mark('Vector',{found:true,configured:true,detail:'Already running'}):`<div class="check"><span>Howl / Coyote</span><span class="ok">Verify on Howl page</span></div>`)+mark('Media',r.media)+mark('Funscript',r.funscript);const dur=r.funscript.duration_seconds==null?'unknown':`${r.funscript.duration_seconds.toFixed(1)} seconds`;document.getElementById('analysis').textContent=`${def.errors.join(' · ')}${def.warnings.length?' Warnings: '+def.warnings.join(' · '):''} ${r.funscript.detail}. Script duration: ${dur}. ${r.duration_comparison}. Settings remain local at ${storage.settings_file}.`;const p=processes||{};document.getElementById('processes').innerHTML=processMark('Video Player',p.mpc_hc)+processMark('MultiFunPlayer',p.multifunplayer)+processMark('ReStim',p.restim)+processMark('Vector', {running:true})}
async function browse(kind,id){try{const d=await api('/api/session-hub/browse',{kind});if(d.path)document.getElementById(id).value=d.path;if(kind==='load_session'){await refresh()}else if(kind==='media'||kind==='funscript'){await saveSession(false)}document.getElementById('sessionStatus').textContent=d.path?'Selected.':'Selection cancelled.'}catch(e){document.getElementById('sessionStatus').textContent=e.message}}
async function saveSettings(){const body={};for(const k of Object.keys(fields))body[k]=document.getElementById(k).value;for(const k of ['video_player_name','video_player_arguments'])body[k]=document.getElementById(k).value;try{const d=await api('/api/session-hub/settings',body);document.getElementById('settingsStatus').textContent='Environment saved locally.';render(d.readiness,d.storage,d.processes)}catch(e){document.getElementById('settingsStatus').textContent=e.message}}
function sessionBody(){const b={};for(const k of ['name','platform','description','media_path','funscript_path','preferred_source','fallback_source']){const el=document.getElementById(k);if(el)b[k]=el.value}b.launch_multifunplayer=!!document.getElementById('launch_multifunplayer')?.checked;return b}
async function saveSession(named){try{const d=await api('/api/session-hub/session',{...sessionBody(),save_named:named});document.getElementById('sessionStatus').textContent=named?`Saved: ${d.saved_path}`:'Current session updated.';render(d.readiness,d.storage,d.processes)}catch(e){document.getElementById('sessionStatus').textContent=e.message}}
async function loadSession(){await browse('load_session','name')}
function updatePlatformUI(){const platform=document.getElementById('platform').value;document.getElementById('vectorChecks').style.display=platform==='vector'?'grid':'none';document.getElementById('howlChecks').style.display=platform==='howl'?'grid':'none';updatePreflight();}
function updatePreflight(){const platform=document.getElementById('platform').value;const checks=[...document.querySelectorAll('.preflight-check.universal'),...document.querySelectorAll(platform==='howl'?'.preflight-check.howl-only':'.preflight-check.vector-only')];const ready=checks.length>0&&checks.every(x=>x.checked);const button=document.getElementById('launchSession');button.disabled=!ready;document.getElementById('preflightStatus').textContent=ready?'Pre-flight confirmed for this session.':'Complete the four checks to enable Launch session.'}
document.querySelectorAll('.preflight-check').forEach(x=>x.addEventListener('change',updatePreflight));document.getElementById('platform').addEventListener('change',updatePlatformUI);updatePlatformUI();
async function launchSession(){const button=document.getElementById('launchSession');button.disabled=true;document.getElementById('launchStatus').textContent='Starting configured applications…';try{const d=await api('/api/session-hub/launch',{target:'session'});document.getElementById('launchStatus').textContent=d.results.map(x=>x.detail).join(' · ');render(d.readiness,d.storage,d.processes)}catch(e){document.getElementById('launchStatus').textContent=e.message}finally{button.disabled=false}}
async function launchOne(target){try{const d=await api('/api/session-hub/launch',{target,include_media:target==='mpc_hc'});document.getElementById('launchStatus').textContent=d.results.map(x=>x.detail).join(' · ');render(d.readiness,d.storage,d.processes)}catch(e){document.getElementById('launchStatus').textContent=e.message}}
refresh();
</script></body></html>'''


class SessionHubRoutes:
    def __init__(self, hub: SessionHub) -> None:
        self.hub = hub

    async def page(self, request: web.Request) -> web.Response:
        return web.Response(text=SESSION_HUB_HTML, content_type="text/html")

    async def state(self, request: web.Request) -> web.Response:
        return web.json_response(self.hub.public_state())

    async def settings(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Settings payload must be an object")
            self.hub.update_settings(data)
        except (ValueError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.hub.public_state())

    async def session(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Session payload must be an object")
            self.hub.update_session(data)
            saved_path = str(self.hub.save_named_session()) if data.get("save_named") else ""
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        response = self.hub.public_state()
        response["saved_path"] = saved_path
        return web.json_response(response)


    async def continuity(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Continuity payload must be an object")
            self.hub.update_continuity(data)
            if data.get("approve_proposed"):
                self.hub.approve_proposed_notes()
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response(self.hub.public_state())

    async def launch(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            target = str(data.get("target", "session"))
            if target == "session":
                results = await self.hub.launch_session()
            else:
                results = [self.hub.launch_application(target, include_media=bool(data.get("include_media")))]
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        response = self.hub.public_state()
        response["results"] = results
        return web.json_response(response)

    async def browse(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            kind = str(data.get("kind", ""))
            path = await self.hub.browse(kind)
            if path and kind == "load_session":
                self.hub.load_session(path)
        except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
            return web.json_response({"ok": False, "detail": str(exc)}, status=400)
        return web.json_response({"ok": True, "path": path, **self.hub.public_state()})
