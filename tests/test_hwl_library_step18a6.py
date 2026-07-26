from pathlib import Path

from restim_vector.hwl_library import HwlLibraryIndex


def test_hwl_library_scans_recursively_and_persists(tmp_path: Path):
    root = tmp_path / "library"
    nested = root / "nested"
    nested.mkdir(parents=True)
    (root / "calm.hwl").write_text("calm", encoding="utf-8")
    (nested / "challenge.HWL").write_text("challenge", encoding="utf-8")
    index_path = tmp_path / "index.json"
    library = HwlLibraryIndex(index_path)
    library.add_root(str(root))
    result = library.scan()
    assert result["present"] == 2
    snapshot = library.snapshot()
    assert {x["title"] for x in snapshot["records"]} == {"calm", "challenge"}
    assert all(len(x["sha256"]) == 64 for x in snapshot["records"])
    reloaded = HwlLibraryIndex(index_path)
    assert reloaded.snapshot()["counts"]["present"] == 2


def test_hwl_library_tracks_flags_search_and_missing_files(tmp_path: Path):
    root = tmp_path / "library"
    root.mkdir()
    path = root / "Novel Challenge.hwl"
    path.write_bytes(b"example")
    library = HwlLibraryIndex(tmp_path / "index.json")
    library.add_root(str(root))
    library.scan()
    record = library.snapshot("challenge")["records"][0]
    library.update_flags(record["record_id"], favourite=True, excluded=True)
    path.unlink()
    library.scan()
    updated = library.snapshot()["records"][0]
    assert updated["favourite"] is True
    assert updated["excluded"] is True
    assert updated["present"] is False


def test_hwl_library_rejects_missing_root(tmp_path: Path):
    library = HwlLibraryIndex(tmp_path / "index.json")
    try:
        library.add_root(str(tmp_path / "missing"))
    except ValueError as exc:
        assert "existing folder" in str(exc)
    else:
        raise AssertionError("missing root was accepted")


def test_step18a6_routes_and_ui_are_present():
    from restim_vector import app
    text = Path(app.__file__).read_text(encoding="utf-8")
    assert '/api/hwl-library/root/add' in text
    assert '/api/hwl-library/scan' in text
    assert 'Local HWL library · Step 18A7A.1' in text
    assert 'no HWL content is uploaded' in text


def test_library_index_is_schema_versioned(tmp_path: Path):
    root = tmp_path / "library"
    root.mkdir()
    (root / "one.hwl").write_text("one", encoding="utf-8")
    index_path = tmp_path / "index.json"
    library = HwlLibraryIndex(index_path)
    library.add_root(str(root))
    library.scan()
    import json
    document = json.loads(index_path.read_text(encoding="utf-8"))
    assert document["schema_version"] == 2
