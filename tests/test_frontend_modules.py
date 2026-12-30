"""Frontend module split, demo-identity, and terminology guards."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS_DIR = ROOT / "app" / "static" / "js"
INDEX = ROOT / "app" / "static" / "index.html"
MODULES = ["policy-ids.js", "text-utils.js", "validation-utils.js", "evidence-utils.js", "note-utils.js"]


def test_all_frontend_js_parses():
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js runtime not found on PATH.")
    for path in sorted(JS_DIR.glob("*.js")):
        res = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
        assert res.returncode == 0, f"{path.name}: {res.stderr}"


def test_modules_load_before_app_js():
    html = INDEX.read_text(encoding="utf-8")
    app_pos = html.index("/static/js/app.js")
    for name in MODULES:
        assert (JS_DIR / name).exists()
        assert html.index(f"/static/js/{name}") < app_pos


def test_no_fabricated_demo_identity_in_static():
    for path in [JS_DIR / "app.js", INDEX]:
        text = path.read_text(encoding="utf-8")
        assert "Sarah Jenkins" not in text
        assert "MetroHealth" not in text
        assert "computeDeterministicNpiClient" not in text


def test_coverage_terminology_in_static():
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    html = INDEX.read_text(encoding="utf-8")
    assert "Adjudication Decision" not in app
    assert "Adjudication Decision" not in html
    assert "Coverage Evaluation Outcome" in html
