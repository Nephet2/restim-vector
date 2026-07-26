import re
import subprocess
import tempfile
from pathlib import Path

from restim_vector.app import GWENDOLYN_LIVE_HTML


def test_gwendolyn_live_rendered_javascript_parses():
    scripts = re.findall(r"<script>(.*?)</script>", GWENDOLYN_LIVE_HTML, flags=re.S)
    assert scripts
    for index, script in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=f"-{index}.js", encoding="utf-8", delete=False) as handle:
            handle.write(script)
            path = Path(handle.name)
        try:
            result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
            assert result.returncode == 0, result.stderr
        finally:
            path.unlink(missing_ok=True)
