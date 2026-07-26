from restim_vector.app import HOWL_ADAPTER_HTML


def test_howl_page_uses_gwendolyn_visual_identity():
    assert '<title>Gwendolyn · Howl</title>' in HOWL_ADAPTER_HTML
    assert 'Howl performance workspace' in HOWL_ADAPTER_HTML
    assert 'Live Howl status' in HOWL_ADAPTER_HTML
    assert 'Active performance' in HOWL_ADAPTER_HTML
    assert 'class="performance-summary"' in HOWL_ADAPTER_HTML
    assert '--accent:#635bce' in HOWL_ADAPTER_HTML


def test_howl_permissions_default_to_approved_and_save_correct_key():
    assert "||'approved'" in HOWL_ADAPTER_HTML
    assert "JSON.stringify({key:el.dataset.howlPerm,permission:el.value})" in HOWL_ADAPTER_HTML
    assert "JSON.stringify({capability:el.dataset.howlPerm" not in HOWL_ADAPTER_HTML


def test_howl_permissions_are_progressively_disclosed():
    assert 'Gwendolyn access' in HOWL_ADAPTER_HTML
    assert 'Review individual permissions' in HOWL_ADAPTER_HTML
    assert 'Normal in-bounds Howl directions are enabled and remembered.' in HOWL_ADAPTER_HTML
