from __future__ import annotations

import math
import struct
from dataclasses import dataclass, asdict
from pathlib import Path
from statistics import fmean

from .hwl_profiler import MAGIC, SAMPLE_RATE_HZ, read_hwl

TRANSFORMS = ("baseline", "lighter", "smoother", "pronounced", "focus_a", "focus_b", "wider", "narrower", "swap")
PHRASING = ("half", "original", "double")

@dataclass(frozen=True)
class TransformRecipe:
    transform: str = "baseline"
    phrasing: str = "original"
    strength: float = 1.0

    def validated(self) -> "TransformRecipe":
        if self.transform not in TRANSFORMS:
            raise ValueError("Unknown HWL transformation")
        if self.phrasing not in PHRASING:
            raise ValueError("Unknown rhythmic phrasing")
        return TransformRecipe(self.transform, self.phrasing, max(0.0, min(1.0, float(self.strength))))

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def _smooth(values: list[float], radius: int = 4) -> list[float]:
    if radius <= 0:
        return list(values)
    out=[]; prefix=[0.0]
    for v in values: prefix.append(prefix[-1]+v)
    for i in range(len(values)):
        lo=max(0,i-radius); hi=min(len(values),i+radius+1)
        out.append((prefix[hi]-prefix[lo])/(hi-lo))
    return out


def _phrase(values: list[float], mode: str, block_seconds: float = 10.0) -> list[float]:
    if mode == "original" or not values:
        return list(values)
    factor = 0.5 if mode == "half" else 2.0
    block=max(2, int(round(block_seconds*SAMPLE_RATE_HZ)))
    out=[0.0]*len(values)
    for start in range(0,len(values),block):
        end=min(len(values),start+block); n=end-start
        for j in range(n):
            phase=(j/max(1,n-1))*factor
            phase=phase%1.0 if factor>1 else min(1.0,phase)
            pos=phase*max(0,n-1); lo=int(math.floor(pos)); hi=min(n-1,lo+1); t=pos-lo
            out[start+j]=values[start+lo]*(1-t)+values[start+hi]*t
    return out


def transform_streams(path: str | Path, recipe: TransformRecipe) -> tuple[list[float],list[float],list[float],list[float],dict]:
    r=recipe.validated()
    aa,ab,fa,fb=read_hwl(path)
    original_peak=max(max(aa),max(ab),1e-9)
    s=r.strength
    if r.transform == "lighter":
        scale=1.0-0.35*s; aa=[v*scale for v in aa]; ab=[v*scale for v in ab]
    elif r.transform == "smoother":
        radius=max(1,round(2+8*s)); aa=_smooth(aa,radius); ab=_smooth(ab,radius); fa=_smooth(fa,radius); fb=_smooth(fb,radius)
    elif r.transform == "pronounced":
        mean=fmean(aa+ab); gain=1.0+0.45*s; aa=[mean+(v-mean)*gain for v in aa]; ab=[mean+(v-mean)*gain for v in ab]
    elif r.transform in {"focus_a","focus_b"}:
        atten=1.0-0.5*s
        if r.transform=="focus_a": ab=[v*atten for v in ab]
        else: aa=[v*atten for v in aa]
    elif r.transform in {"wider","narrower"}:
        factor=(1.0+0.45*s) if r.transform=="wider" else (1.0-0.55*s)
        pairs=[]
        for a,b in zip(aa,ab):
            m=(a+b)/2; pairs.append((m+(a-m)*factor,m+(b-m)*factor))
        aa=[p[0] for p in pairs]; ab=[p[1] for p in pairs]
    elif r.transform == "swap":
        aa,ab=ab,aa; fa,fb=fb,fa
    aa=_phrase(aa,r.phrasing); ab=_phrase(ab,r.phrasing); fa=_phrase(fa,r.phrasing); fb=_phrase(fb,r.phrasing)
    peak=max(max(aa),max(ab),1e-9)
    limiter=min(1.0, original_peak/peak)
    aa=[_clamp(v*limiter) for v in aa]; ab=[_clamp(v*limiter) for v in ab]
    fa=[_clamp(v) for v in fa]; fb=[_clamp(v) for v in fb]
    return aa,ab,fa,fb,{"recipe":r.to_dict(),"original_peak":original_peak,"transformed_peak":max(max(aa),max(ab)),"limiter":limiter,"duration_seconds":len(aa)/SAMPLE_RATE_HZ}


def encode_hwl(path: str | Path, recipe: TransformRecipe) -> tuple[bytes,dict]:
    aa,ab,fa,fb,meta=transform_streams(path,recipe)
    values=[]
    for row in zip(aa,ab,fa,fb): values.extend(row)
    return MAGIC+struct.pack(f"<{len(values)}f",*values),meta


def transformed_map(path: str | Path, recipe: TransformRecipe, max_points: int=900) -> dict:
    aa,ab,fa,fb,meta=transform_streams(path,recipe)
    count=len(aa); bucket=max(1,math.ceil(count/max(32,int(max_points)))); points=[]
    for start in range(0,count,bucket):
        end=min(count,start+bucket)
        points.append({"time_seconds":round(start/SAMPLE_RATE_HZ,3),"amplitude_a":round(fmean(aa[start:end]),6),"amplitude_b":round(fmean(ab[start:end]),6),"frequency_a":round(fmean(fa[start:end]),6),"frequency_b":round(fmean(fb[start:end]),6)})
    return {**meta,"sample_count":count,"sample_rate_hz":SAMPLE_RATE_HZ,"bucket_frames":bucket,"points":points}
