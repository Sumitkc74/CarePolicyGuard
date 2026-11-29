"""
Unit tests for v92 Task 2A Legal & Compliance Pages.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_v92_privacy_page_returns_200_with_sections():
    """(i) GET /privacy returns 200 and contains 'what data we collect' and 'why' sections."""
    resp = client.get("/privacy")
    assert resp.status_code == 200
    body = resp.text.lower()
    assert "what data we collect" in body
    assert "why we collect" in body
    assert "third-party services" in body


def test_v92_terms_page_returns_200_with_sections():
    """(ii) GET /terms returns 200 and contains governing law, liability, acceptable use, and termination."""
    resp = client.get("/terms")
    assert resp.status_code == 200
    body = resp.text.lower()
    assert "governing law" in body
    assert "liability" in body
    assert "acceptable use" in body
    assert "termination" in body


def test_v92_cookie_policy_page_returns_200_with_sections():
    """(iii) GET /cookies returns 200 and states the app sets no cookies of its own."""
    resp = client.get("/cookies")
    assert resp.status_code == 200
    body = resp.text.lower()
    assert "sets no cookies of its own" in body
    assert "sessionstorage" in body
