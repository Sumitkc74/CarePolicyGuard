"""Browser-level E2E + accessibility checks (Dec 31 review partial).

Renders the real frontend in headless Chromium (when a binary is
available) against a local static server and asserts the workflow
landmarks, plain-English status legend, and basic a11y invariants on
the rendered DOM. Skips cleanly where no Chromium exists (e.g. CI
without a browser install) -- tests/e2e/*.spec.js is the Playwright
equivalent for environments that install it.
"""
from __future__ import annotations

import glob
import http.server
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def _chromium():
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    for pattern in (
        "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
        "~/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ):
        hits = sorted(glob.glob(os.path.expanduser(pattern)))
        if hits:
            return hits[-1]
    return None


@pytest.fixture(scope="module")
def rendered_dom():
    chromium = _chromium()
    if not chromium:
        pytest.skip("No Chromium binary available for browser E2E")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            clean = path.split("?")[0].split("#")[0]
            if clean in ("/", "/index.html"):
                return str(STATIC / "index.html")
            if clean.startswith("/static/"):
                return str(STATIC / clean[len("/static/"):])
            return str(STATIC / clean.lstrip("/"))

        def log_message(self, *args):  # quiet
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        res = subprocess.run(
            [chromium, "--headless", "--no-sandbox", "--disable-gpu",
             "--virtual-time-budget=8000", "--dump-dom", url],
            capture_output=True, text=True, timeout=60,
        )
        assert res.returncode == 0, res.stderr[-2000:]
        assert "<html" in res.stdout
        return res.stdout
    finally:
        server.shutdown()


def test_browser_renders_login_and_status_legend(rendered_dom):
    dom = rendered_dom
    # App shell + sign-in workflow landmark rendered by real JS/CSS load.
    assert "CarePolicyGuard" in dom
    assert re.search(r"demo account", dom, re.I)
    # Plain-English status simplification is in the rendered DOM.
    for label in ("Needs clinician review", "Draft", "Reviewed (simulated demo)",
                  "Final", "waiting for sign-off"):
        assert label in dom, label
    assert 'id="case-status-detail"' in dom
    assert 'id="historical-policy-line"' in dom


def test_browser_a11y_invariants(rendered_dom):
    dom = rendered_dom
    assert re.search(r'<html[^>]+lang="[a-z-]+', dom), "html lang missing"
    assert "<title>" in dom and "</title>" in dom
    # Every rendered <img> carries alt text (may be empty for decorative).
    for img in re.findall(r"<img\b[^>]*>", dom):
        assert "alt=" in img, img
    # Interactive elements are real buttons/links or carry a role+label;
    # no clickable divs without keyboard affordance in the shell.
    for tag in re.findall(r"<div\b[^>]*onclick=[^>]*>", dom):
        if "modal-overlay" in tag:
            continue  # backdrop click-to-close; dialog has its own close control
        assert "tabindex" in tag and "role=" in tag, tag
    # Form inputs in the shell are labelled (label/for, aria-label, or placeholder+id pair is not enough).
    labelled = set(re.findall(r'<label[^>]+for="([^"]+)"', dom))
    for block in re.findall(r"<label\b[^>]*>(.*?)</label>", dom, re.S):
        labelled.update(re.findall(r'<input[^>]+id="([^"]+)"', block))
    for inp in re.findall(r"<input\b[^>]*>", dom):
        if 'type="hidden"' in inp:
            continue
        id_match = re.search(r'id="([^"]+)"', inp)
        assert "aria-label" in inp or (id_match and id_match.group(1) in labelled), inp
    # Status region is announced politely to assistive tech.
    assert 'id="determination-stage-badge" role="status"' in dom
