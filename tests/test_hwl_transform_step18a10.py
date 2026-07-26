import struct
from pathlib import Path
from restim_vector.hwl_profiler import MAGIC, read_hwl
from restim_vector.hwl_transform import TransformRecipe, encode_hwl, transformed_map
from restim_vector.app import HOWL_ADAPTER_HTML

def make(path: Path):
    vals=[]
    for i in range(400): vals.extend((i/399,1-i/399,.2+.1*(i%5),.8-.1*(i%5)))
    path.write_bytes(MAGIC+struct.pack(f'<{len(vals)}f',*vals))

def test_transforms_preserve_duration_and_peak(tmp_path):
    p=tmp_path/'x.hwl'; make(p); orig=read_hwl(p)
    raw,meta=encode_hwl(p,TransformRecipe('wider','double',1))
    q=tmp_path/'y.hwl'; q.write_bytes(raw); out=read_hwl(q)
    assert len(out[0])==len(orig[0])
    assert max(out[0]+out[1]) <= max(orig[0]+orig[1])+1e-6
    assert meta['duration_seconds']==10.0

def test_focus_and_swap_are_distinct(tmp_path):
    p=tmp_path/'x.hwl'; make(p)
    swap,_=encode_hwl(p,TransformRecipe('swap'))
    q=tmp_path/'swap.hwl'; q.write_bytes(swap)
    aa,ab,fa,fb=read_hwl(q); oa,ob,ofa,ofb=read_hwl(p)
    assert aa==ob and ab==oa and fa==ofb and fb==ofa

def test_preview_is_downsampled_and_ui_present(tmp_path):
    p=tmp_path/'x.hwl'; make(p)
    data=transformed_map(p,TransformRecipe('smoother','half',.7),max_points=80)
    assert len(data['points'])<=80
    assert 'HWL Transformation Library' in HOWL_ADAPTER_HTML
    assert 'Load transformed paused' in HOWL_ADAPTER_HTML
