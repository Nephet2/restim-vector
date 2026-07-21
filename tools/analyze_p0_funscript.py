#!/usr/bin/env python3
"""Summarise a P0 funscript's timing and slope demands."""
from __future__ import annotations
import argparse, json, math, statistics
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("funscript", type=Path)
    args = parser.parse_args()
    payload = json.loads(args.funscript.read_text(encoding="utf-8"))
    actions = payload.get("actions", [])
    if len(actions) < 2:
        raise SystemExit("Need at least two actions")
    times = [float(a["at"]) for a in actions]
    positions = [float(a["pos"]) for a in actions]
    dts = [(b-a)/1000.0 for a,b in zip(times, times[1:]) if b>a]
    slopes = [abs(pb-pa)/dt for pa,pb,dt in zip(positions, positions[1:], dts) if dt>0]
    duration = (times[-1]-times[0])/1000.0
    print(f"actions: {len(actions)}")
    print(f"duration_s: {duration:.3f}")
    print(f"average_actions_per_s: {(len(actions)-1)/duration:.3f}")
    print(f"median_interval_ms: {statistics.median(dts)*1000:.1f}")
    print(f"p90_interval_ms: {sorted(dts)[math.ceil(0.9*len(dts))-1]*1000:.1f}")
    print(f"max_slope_pct_per_s: {max(slopes):.1f}")
    print(f"segments_over_100_pct_per_s: {sum(v>100 for v in slopes)} / {len(slopes)}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
