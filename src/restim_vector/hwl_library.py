from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

from .hwl_profiler import HwlFormatError, hwl_map_data, profile_hwl
from .hwl_curation import HwlCurationRequest, select_candidates


@dataclass(frozen=True)
class HwlRecord:
    record_id: str
    root: str
    relative_path: str
    absolute_path: str
    title: str
    size_bytes: int
    modified_ns: int
    sha256: str
    present: bool = True
    favourite: bool = False
    excluded: bool = False
    analysis_status: str = "not analysed"
    playback_status: str = "indexed"
    profile: dict | None = None
    analysis_error: str = ""


class HwlLibraryIndex:
    """Local-first index for one or more user-owned HWL folders.

    Files remain in place. Gwendolyn stores only paths, fingerprints and user
    curation flags. The index is deliberately format-agnostic in Step 18A6;
    structural HWL parsing belongs to Step 18A7.
    """

    def __init__(self, config_path: Path):
        self.config_path = Path(config_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.roots: list[str] = []
        self.records: dict[str, dict] = {}
        self.curation_history: list[dict] = []
        self.load()

    @staticmethod
    def _canonical(path: str | os.PathLike[str]) -> Path:
        return Path(path).expanduser().resolve()

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _record_id(path: Path) -> str:
        return hashlib.sha256(str(path).casefold().encode("utf-8")).hexdigest()[:24]

    def load(self) -> None:
        if not self.config_path.exists():
            return
        try:
            document = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return
        roots = document.get("roots", []) if isinstance(document, dict) else []
        records = document.get("records", {}) if isinstance(document, dict) else {}
        self.roots = [str(x) for x in roots if isinstance(x, str)]
        self.records = {str(k): dict(v) for k, v in records.items() if isinstance(v, dict)}
        history = document.get("curation_history", []) if isinstance(document, dict) else []
        self.curation_history = [dict(x) for x in history if isinstance(x, dict)][-100:]

    def save(self) -> None:
        temp = self.config_path.with_suffix(".tmp")
        temp.write_text(
            json.dumps({"schema_version": 2, "roots": self.roots, "records": self.records, "curation_history": self.curation_history[-100:]}, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temp.replace(self.config_path)

    def add_root(self, raw_path: str) -> str:
        path = self._canonical(raw_path)
        if not path.exists() or not path.is_dir():
            raise ValueError("Choose an existing folder containing HWL files")
        value = str(path)
        if value not in self.roots:
            self.roots.append(value)
            self.roots.sort(key=str.casefold)
            self.save()
        return value

    def remove_root(self, raw_path: str) -> None:
        path = str(self._canonical(raw_path))
        self.roots = [root for root in self.roots if root != path]
        self.save()

    def scan(self) -> dict:
        seen: set[str] = set()
        scanned = 0
        errors: list[str] = []
        for root_text in list(self.roots):
            root = Path(root_text)
            if not root.exists() or not root.is_dir():
                errors.append(f"Missing folder: {root_text}")
                continue
            try:
                candidates: Iterable[Path] = (p for p in root.rglob("*") if p.suffix.casefold() == ".hwl")
                for path in candidates:
                    if not path.is_file():
                        continue
                    absolute = path.resolve()
                    record_id = self._record_id(absolute)
                    seen.add(record_id)
                    old = self.records.get(record_id, {})
                    stat = absolute.stat()
                    unchanged = (
                        old.get("size_bytes") == stat.st_size
                        and old.get("modified_ns") == stat.st_mtime_ns
                        and bool(old.get("sha256"))
                    )
                    fingerprint = str(old.get("sha256")) if unchanged else self._hash_file(absolute)
                    record = HwlRecord(
                        record_id=record_id,
                        root=str(root),
                        relative_path=str(absolute.relative_to(root)),
                        absolute_path=str(absolute),
                        title=absolute.stem,
                        size_bytes=stat.st_size,
                        modified_ns=stat.st_mtime_ns,
                        sha256=fingerprint,
                        present=True,
                        favourite=bool(old.get("favourite", False)),
                        excluded=bool(old.get("excluded", False)),
                        analysis_status=str(old.get("analysis_status", "not analysed")),
                        playback_status=str(old.get("playback_status", "indexed")),
                        profile=old.get("profile") if unchanged else None,
                        analysis_error=str(old.get("analysis_error", "")) if unchanged else "",
                    )
                    self.records[record_id] = asdict(record)
                    scanned += 1
            except OSError as exc:
                errors.append(f"Could not scan {root_text}: {type(exc).__name__}")
        for record_id, record in self.records.items():
            record["present"] = record_id in seen
        self.save()
        return {"scanned": scanned, "present": sum(bool(x.get("present")) for x in self.records.values()), "errors": errors}


    def analyse(self, record_id: str) -> dict:
        if record_id not in self.records:
            raise ValueError("Unknown HWL library record")
        record = self.records[record_id]
        if not record.get("present"):
            raise ValueError("The HWL file is missing")
        try:
            profile = profile_hwl(str(record.get("absolute_path", ""))).to_dict()
        except (OSError, HwlFormatError, ValueError) as exc:
            record["analysis_status"] = "failed"
            record["analysis_error"] = str(exc)
            record["profile"] = None
            self.save()
            raise ValueError(str(exc)) from exc
        record["analysis_status"] = "analysed"
        record["analysis_error"] = ""
        record["profile"] = profile
        self.save()
        return dict(record)

    def map_record(self, record_id: str, *, max_points: int = 900) -> dict:
        if record_id not in self.records:
            raise ValueError("Unknown HWL library record")
        record = self.records[record_id]
        if not record.get("present"):
            raise ValueError("The HWL file is missing")
        if record.get("analysis_status") != "analysed" or not record.get("profile"):
            raise ValueError("Analyse the HWL file before opening its Script Map")
        return {
            "record": dict(record),
            "map": hwl_map_data(str(record.get("absolute_path", "")), max_points=max_points),
        }

    def context_at(self, record_id: str, position_seconds: float) -> dict:
        if record_id not in self.records:
            raise ValueError("Unknown HWL library record")
        record = self.records[record_id]
        profile = record.get("profile") or {}
        passages = profile.get("passages") or []
        duration = float(profile.get("duration_seconds", 0.0) or 0.0)
        position = max(0.0, min(float(position_seconds), duration))
        current_index = next((i for i, item in enumerate(passages) if float(item.get("start_seconds", 0)) <= position < float(item.get("end_seconds", 0))), max(0, len(passages)-1)) if passages else -1
        current = passages[current_index] if current_index >= 0 else {}
        upcoming = passages[current_index + 1] if current_index + 1 < len(passages) else {}
        return {
            "source": "hwl-library",
            "record_id": record_id,
            "title": record.get("title", ""),
            "position_seconds": position,
            "duration_seconds": duration,
            "current": current,
            "upcoming": upcoming,
            "seconds_to_upcoming": max(0.0, float(upcoming.get("start_seconds", position)) - position) if upcoming else None,
            "variability": profile.get("variability", "unknown"),
            "balance": profile.get("balance", "unknown"),
        }

    def analyse_present(self) -> dict:
        analysed = 0
        failed = 0
        errors: list[str] = []
        for record_id, record in self.records.items():
            if not record.get("present"):
                continue
            try:
                self.analyse(record_id)
                analysed += 1
            except ValueError as exc:
                failed += 1
                errors.append(f"{record.get('title', record_id)}: {exc}")
        return {"analysed": analysed, "failed": failed, "errors": errors}


    def curate(self, preferences: dict, *, limit: int = 5) -> dict:
        request = HwlCurationRequest(
            min_duration_minutes=float(preferences.get("min_duration_minutes", 0.0) or 0.0),
            max_duration_minutes=float(preferences.get("max_duration_minutes", 9999.0) or 9999.0),
            challenge=str(preferences.get("challenge", "balanced") or "balanced").lower(),
            novelty=str(preferences.get("novelty", "balanced") or "balanced").lower(),
            favourite_bias=bool(preferences.get("favourite_bias", True)),
        )
        if request.challenge not in {"gentle", "balanced", "demanding"}:
            raise ValueError("Challenge must be gentle, balanced or demanding")
        if request.novelty not in {"familiar", "balanced", "novel"}:
            raise ValueError("Novelty must be familiar, balanced or novel")
        if request.max_duration_minutes < request.min_duration_minutes:
            raise ValueError("Maximum duration must not be less than minimum duration")
        candidates = select_candidates(self.records.values(), request, limit=limit)
        return {"preferences": {
            "min_duration_minutes": request.min_duration_minutes,
            "max_duration_minutes": request.max_duration_minutes,
            "challenge": request.challenge,
            "novelty": request.novelty,
            "favourite_bias": request.favourite_bias,
        }, "candidates": [x.to_dict() for x in candidates]}

    def mark_curated_selection(self, record_id: str, preferences: dict | None = None) -> dict:
        if record_id not in self.records:
            raise ValueError("Unknown HWL library record")
        record = self.records[record_id]
        if not record.get("present") or record.get("excluded") or record.get("analysis_status") != "analysed":
            raise ValueError("Curated selection must be present, analysed and not excluded")
        record["curation_selected_count"] = int(record.get("curation_selected_count", 0) or 0) + 1
        entry = {"record_id": record_id, "title": record.get("title", ""), "preferences": dict(preferences or {})}
        self.curation_history.append(entry)
        self.curation_history = self.curation_history[-100:]
        self.save()
        return dict(record)

    def update_flags(self, record_id: str, *, favourite: bool | None = None, excluded: bool | None = None) -> dict:
        if record_id not in self.records:
            raise ValueError("Unknown HWL library record")
        record = self.records[record_id]
        if favourite is not None:
            record["favourite"] = bool(favourite)
        if excluded is not None:
            record["excluded"] = bool(excluded)
        self.save()
        return dict(record)

    def snapshot(self, query: str = "") -> dict:
        needle = query.strip().casefold()
        values = list(self.records.values())
        if needle:
            values = [x for x in values if needle in str(x.get("title", "")).casefold() or needle in str(x.get("relative_path", "")).casefold()]
        values.sort(key=lambda x: (not bool(x.get("present")), str(x.get("title", "")).casefold()))
        return {
            "schema_version": 2,
            "roots": list(self.roots),
            "records": values,
            "counts": {
                "total": len(self.records),
                "present": sum(bool(x.get("present")) for x in self.records.values()),
                "favourites": sum(bool(x.get("favourite")) for x in self.records.values()),
                "excluded": sum(bool(x.get("excluded")) for x in self.records.values()),
                "analysed": sum(str(x.get("analysis_status")) == "analysed" for x in self.records.values()),
            },
        }
