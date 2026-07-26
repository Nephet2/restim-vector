from pathlib import Path
from restim_vector import app


def test_howl_page_preserves_key_privacy_and_status():
    html = app.HOWL_ADAPTER_HTML
    assert "Howl Adapter · Step 18A4" in html
    assert 'type="password"' in html
    assert "/api/howl/status" in html


def test_mapping_labels_are_neutral():
    html = app.CONTROL_PANEL_HTML
    assert "Dynamic Speed Radius" in html
    assert "Position Path — Fixed Radius" in html
    assert "Smooth Velocity Path" in html
    assert "preferred</option>" not in html


def test_howl_routes_and_security_contract_present():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert 'app.router.add_get("/howl", self.howl_page)' in source
    assert 'app.router.add_post("/api/howl/status", self.howl_status)' in source
    assert 'Authorization": f"Bearer {key}"' in source
    assert '"access_key": data["access_key"]' not in source
