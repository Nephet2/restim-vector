import struct
from pathlib import Path

import pytest

from restim_vector.hwl_profiler import HwlFormatError, profile_hwl, read_hwl
from restim_vector.hwl_library import HwlLibraryIndex


def make_hwl(path: Path, frames):
    payload = b''.join(struct.pack('<ffff', *frame) for frame in frames)
    path.write_bytes(b'YEAHBOI!' + payload)


def test_reader_and_profile(tmp_path):
    path = tmp_path / 'sample.hwl'
    frames = [(i / 99, i / 99, 0.5, 0.6) for i in range(100)]
    make_hwl(path, frames)
    a, b, fa, fb = read_hwl(path)
    assert len(a) == 100
    assert fa[0] == pytest.approx(0.5)
    profile = profile_hwl(path)
    assert profile.sample_count == 100
    assert profile.duration_seconds == pytest.approx(2.5)
    assert profile.amplitude_similarity == pytest.approx(1.0)
    assert profile.passage_count >= 1


def test_invalid_header_rejected(tmp_path):
    path = tmp_path / 'bad.hwl'
    path.write_bytes(b'NOTHWL!!' + b'\0' * 16)
    with pytest.raises(HwlFormatError):
        read_hwl(path)


def test_library_analysis_persists(tmp_path):
    root = tmp_path / 'library'; root.mkdir()
    make_hwl(root / 'one.hwl', [(0.2, 0.4, 0.5, 0.7)] * 80)
    index = HwlLibraryIndex(tmp_path / 'index.json')
    index.add_root(str(root)); index.scan()
    record_id = next(iter(index.records))
    record = index.analyse(record_id)
    assert record['analysis_status'] == 'analysed'
    assert record['profile']['duration_seconds'] == pytest.approx(2.0)
    reopened = HwlLibraryIndex(tmp_path / 'index.json')
    assert reopened.records[record_id]['profile']['sample_count'] == 80
