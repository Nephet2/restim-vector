from __future__ import annotations

from dataclasses import dataclass, asdict
from html.parser import HTMLParser
import re
from typing import Any
from urllib.parse import urljoin

from aiohttp import ClientSession, ClientTimeout


@dataclass
class MediaClockState:
    source: str
    endpoint: str
    media_path: str
    position_seconds: float
    duration_seconds: float
    state: str
    playback_rate: float
    confidence: str = "authoritative"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _IdTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.current_id: str | None = None
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        element_id = attrs_dict.get("id") or attrs_dict.get("name")
        self.current_id = element_id.lower() if element_id else None
        if self.current_id and "value" in attrs_dict and attrs_dict["value"] is not None:
            self.values[self.current_id] = str(attrs_dict["value"])

    def handle_endtag(self, tag: str) -> None:
        self.current_id = None

    def handle_data(self, data: str) -> None:
        if self.current_id and data.strip():
            self.values[self.current_id] = (self.values.get(self.current_id, "") + data).strip()


def _seconds(value: Any) -> float:
    if value is None:
        return 0.0
    text = str(value).strip().replace(",", ".")
    if not text:
        return 0.0
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        match = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}(?:\.\d+)?))?", text)
        if not match:
            return 0.0
        nums = [float(x) for x in match.groups() if x is not None]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] if nums else 0.0


def parse_mpc_hc_variables(text: str, endpoint: str = "") -> MediaClockState:
    parser = _IdTextParser()
    parser.feed(text)
    values = {k.lower(): v.strip() for k, v in parser.values.items()}

    # Older MPC-HC builds also expose JavaScript assignments. Keep this parser
    # deliberately tolerant so the same Vector adapter can span old and new builds.
    for key, raw in re.findall(r"(?:var\s+)?([A-Za-z_][\w-]*)\s*=\s*['\"]([^'\"]*)['\"]", text):
        values.setdefault(key.lower(), raw.strip())

    def first(*keys: str) -> str:
        for key in keys:
            value = values.get(key.lower(), "")
            if value:
                return value
        return ""

    path = first("filepath", "file", "filename", "title", "nowplaying")
    # Prefer human-formatted clocks. MPC-HC 1.7.x exposes raw numeric counters
    # in milliseconds alongside positionString/durationString.
    position_text = first("positionstring", "currentpositionstring")
    duration_text = first("durationstring", "lengthstring")
    raw_position = first("position", "currentposition", "timepos", "pos")
    raw_duration = first("duration", "length", "timedur")
    position = _seconds(position_text or raw_position)
    duration = _seconds(duration_text or raw_duration)
    if not position_text and raw_position and position > 86400:
        position /= 1000.0
    if not duration_text and raw_duration and duration > 86400:
        duration /= 1000.0
    state_raw = first("statestring", "state", "playstate", "status").lower()
    if state_raw in {"2", "playing", "play"} or "playing" in state_raw:
        state = "playing"
    elif state_raw in {"1", "paused", "pause"} or "pause" in state_raw:
        state = "paused"
    elif state_raw in {"0", "stopped", "stop", "closed"} or "stop" in state_raw:
        state = "stopped"
    else:
        state = state_raw or ("playing" if position > 0 else "unknown")
    rate_text = first("playbackrate", "rate", "speed")
    try:
        rate = float(rate_text) if rate_text else 1.0
    except ValueError:
        rate = 1.0
    if not values and not path and position == 0 and duration == 0:
        raise ValueError("MPC-HC response did not contain recognised media-clock fields")
    return MediaClockState("mpc_hc", endpoint, path, position, duration, state, rate)


async def poll_mpc_hc(endpoint: str) -> MediaClockState:
    base = endpoint.strip().rstrip("/") + "/"
    if not base.startswith(("http://", "https://")):
        raise ValueError("MPC-HC endpoint must begin with http:// or https://")
    timeout = ClientTimeout(total=1.5)
    errors: list[str] = []
    async with ClientSession(timeout=timeout) as session:
        for relative in ("variables.html", "status.html"):
            url = urljoin(base, relative)
            try:
                async with session.get(url) as response:
                    text = await response.text(errors="replace")
                    if response.status >= 400:
                        raise ValueError(f"HTTP {response.status}")
                    state = parse_mpc_hc_variables(text, base.rstrip("/"))
                    return state
            except Exception as exc:  # adapter fallback is intentional
                errors.append(f"{relative}: {exc}")
    raise ValueError("; ".join(errors) or "MPC-HC did not respond")
