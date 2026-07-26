import struct
from pathlib import Path

from restim_vector.hwl_library import HwlLibraryIndex
from restim_vector.hwl_profiler import hwl_map_data
from restim_vector.app import HOWL_ADAPTER_HTML


def make_hwl(path: Path, frames: int = 400):
    payload=[]
    for i in range(frames):
        x=i/max(1,frames-1)
        payload.extend((x, 1-x, .25+.5*x, .75-.5*x))
    path.write_bytes(b'YEAHBOI!'+struct.pack(f'<{len(payload)}f', *payload))


def test_map_data_is_compact_and_dual_channel(tmp_path):
    path=tmp_path/'sample.hwl'; make_hwl(path, 4000)
    data=hwl_map_data(path,max_points=100)
    assert data['duration_seconds']==100.0
    assert len(data['points']) <= 100
    assert {'amplitude_a','amplitude_b','frequency_a','frequency_b'} <= data['points'][0].keys()


def test_library_context_reports_current_and_upcoming(tmp_path):
    root=tmp_path/'lib'; root.mkdir(); make_hwl(root/'sample.hwl', 1200)
    index=HwlLibraryIndex(tmp_path/'index.json'); index.add_root(str(root)); index.scan()
    rid=next(iter(index.records)); index.analyse(rid)
    mapped=index.map_record(rid,max_points=80)
    context=index.context_at(rid,5.0)
    assert mapped['record']['title']=='sample'
    assert context['source']=='hwl-library'
    assert context['current']['label']
    assert context['duration_seconds']==30.0


def test_howl_page_exposes_script_map_ui():
    assert 'HWL Script Map · Step 18A7B' in HOWL_ADAPTER_HTML
    assert 'data-hwl-map' in HOWL_ADAPTER_HTML
    assert '/api/hwl-library/map' in HOWL_ADAPTER_HTML
    assert '/api/hwl-library/context' in HOWL_ADAPTER_HTML
