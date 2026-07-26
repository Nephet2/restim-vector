from restim_vector.app import VR_PERFORMANCE_HTML


def test_texture_apply_does_not_rebuild_both_tile_libraries():
    marker = "async function startTextureLibrary(id,name)"
    start = VR_PERFORMANCE_HTML.index(marker)
    end = VR_PERFORMANCE_HTML.index("async function startTexture(id,name)", start)
    handler = VR_PERFORMANCE_HTML[start:end]
    assert "renderState()" in handler
    assert "renderLibraries()" not in handler


def test_active_movement_and_texture_are_rendered_independently():
    assert "document.querySelectorAll('[data-move]')" in VR_PERFORMANCE_HTML
    assert "document.querySelectorAll('[data-texture]')" in VR_PERFORMANCE_HTML
