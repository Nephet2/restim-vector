#!/usr/bin/env python3
"""Summarise a Vector P0 waveform capture CSV."""
from __future__ import annotations
import argparse, csv, math, statistics
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    with args.capture.open(newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise SystemExit("Capture contains no samples")
    times=[float(r['elapsed_s']) for r in rows]
    raw=[float(r['raw_generated_pct']) for r in rows]
    sent=[float(r['transmitted_pct']) for r in rows]
    err=[float(r['tracking_error_pct']) for r in rows]
    dts=[b-a for a,b in zip(times,times[1:]) if b>a]
    raw_slopes=[abs(b-a)/dt for a,b,dt in zip(raw,raw[1:],dts)]
    sent_slopes=[abs(b-a)/dt for a,b,dt in zip(sent,sent[1:],dts)]
    print(f"samples: {len(rows)}")
    print(f"duration_s: {times[-1]-times[0]:.3f}")
    print(f"median_frame_ms: {statistics.median(dts)*1000:.1f}" if dts else "median_frame_ms: n/a")
    print(f"raw_span_pct: {min(raw):.2f}..{max(raw):.2f}")
    print(f"sent_span_pct: {min(sent):.2f}..{max(sent):.2f}")
    print(f"max_abs_tracking_error_pct: {max(abs(v) for v in err):.2f}")
    print(f"tracking_rmse_pct: {math.sqrt(sum(v*v for v in err)/len(err)):.2f}")
    print(f"max_raw_slope_pct_per_s: {max(raw_slopes):.1f}" if raw_slopes else "max_raw_slope_pct_per_s: n/a")
    print(f"max_sent_slope_pct_per_s: {max(sent_slopes):.1f}" if sent_slopes else "max_sent_slope_pct_per_s: n/a")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
