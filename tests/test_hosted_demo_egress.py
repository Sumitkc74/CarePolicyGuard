"""Hosted synthetic-demo egress guardrails.

Remote (hosted provider) LLM calls are allowed only when
ENABLE_REMOTE_LLM_EGRESS=true, with the Bearer key sent only then.
With egress disabled (default) remote endpoints are refused before
any network call; loopback (local Ollama) is always allowed and
never receives the key.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import settings
from app.core.llm_egress import (
    RemoteEgressBlockedError,
    ensure_llm_egress_allowed,
    hosted_demo_mode,
    is_loopback_url,
    llm_request_headers,
)

REMOTE = "https://api.groq.com/openai/v1/chat/completions"
LOCAL = "http://localhost:11434/v1/chat/completions"


@pytest.fixture
def egress_on(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", True)
    monkeypatch.setattr(settings, "LLM_API_KEY", "test-key-not-real")


@pytest.fixture
def egress_off(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_REMOTE_LLM_EGRESS", False)
    monkeypatch.setattr(settings, "LLM_API_KEY", "test-key-not-real")


def test_loopback_detection():
    assert is_loopback_url(LOCAL)
    assert is_loopback_url("http://127.0.0.1:11434/v1/chat/completions")
    assert not is_loopback_url(REMOTE)


def test_remote_blocked_when_egress_disabled(egress_off):
    with pytest.raises(RemoteEgressBlockedError):
        ensure_llm_egress_allowed(REMOTE)
    # Key is never sent while egress is disabled.
    assert llm_request_headers(REMOTE) == {}
    assert hosted_demo_mode() is False


def test_remote_allowed_with_bearer_when_egress_enabled(egress_on):
    ensure_llm_egress_allowed(REMOTE)  # must not raise
    assert llm_request_headers(REMOTE) == {"Authorization": "Bearer test-key-not-real"}
    assert hosted_demo_mode() is True


def test_loopback_always_allowed_and_never_gets_key(egress_on, egress_off):
    ensure_llm_egress_allowed(LOCAL)
    assert llm_request_headers(LOCAL) == {}


def test_proposer_sends_bearer_only_when_enabled(egress_on):
    from app.agents.llm_proposer import LLMProposalAgent

    agent = LLMProposalAgent(endpoint_url=REMOTE)
    fake_resp = MagicMock(status_code=200)
    with patch("app.agents.llm_proposer.httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.post.return_value = fake_resp
        agent._execute_network_request({"model": "m", "messages": []})
        _, kwargs = client_cls.return_value.__enter__.return_value.post.call_args
    assert kwargs["headers"] == {"Authorization": "Bearer test-key-not-real"}


def test_proposer_remote_blocked_before_network_when_disabled(egress_off):
    from app.agents.llm_proposer import LLMProposalAgent

    agent = LLMProposalAgent(endpoint_url=REMOTE)
    with patch("app.agents.llm_proposer.httpx.Client") as client_cls:
        with pytest.raises(RemoteEgressBlockedError):
            agent._execute_network_request({"model": "m", "messages": []})
        client_cls.assert_not_called()


def test_judge_sends_bearer_only_when_enabled(egress_on):
    from app.core.llm_judge import ClinicalEquivalenceJudge

    judge = ClinicalEquivalenceJudge(endpoint_url=REMOTE)
    fake_resp = MagicMock(status_code=200)
    with patch("app.core.llm_judge.httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.post.return_value = fake_resp
        judge._post_json({"model": "m", "messages": []})
        _, kwargs = client_cls.return_value.__enter__.return_value.post.call_args
    assert kwargs["headers"] == {"Authorization": "Bearer test-key-not-real"}


def test_judge_remote_blocked_before_network_when_disabled(egress_off):
    from app.core.llm_judge import ClinicalEquivalenceJudge

    judge = ClinicalEquivalenceJudge(endpoint_url=REMOTE)
    with patch("app.core.llm_judge.httpx.Client") as client_cls:
        with pytest.raises(RemoteEgressBlockedError):
            judge._post_json({"model": "m", "messages": []})
        client_cls.assert_not_called()


def test_health_reports_hosted_demo_and_model(egress_on, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_LLM_MODEL", "llama-3.3-70b-versatile")
    from main import health_check

    body = health_check()
    assert body["hosted_demo"] is True
    assert body["hosted_model"] == "llama-3.3-70b-versatile"


def test_health_hosted_demo_off_by_default(egress_off):
    from main import health_check

    body = health_check()
    assert body["hosted_demo"] is False
    assert body["hosted_model"] is None


def test_banner_wording_and_model_label_in_ui():
    root = Path(__file__).resolve().parent.parent
    index = (root / "app/static/index.html").read_text()
    assert (
        "Synthetic demo — do not enter real patient data. Notes are sent to a "
        "hosted LLM provider. For real data, run CarePolicyGuard locally with "
        "Ollama (Qwen2.5-3B); real notes must never leave your machine."
    ) in index
    assert 'id="hosted-demo-banner"' in index
    assert 'id="hosted-demo-model"' in index
    app_js = (root / "app/static/js/app.js").read_text()
    assert "initHostedDemoBanner" in app_js
    assert "hosted_model" in app_js


def test_demo_rate_limit_noop_when_egress_disabled(egress_off):
    from app.core.rate_limiter import hosted_demo_adjudicate_limit

    request = MagicMock()
    request.client.host = "203.0.113.7"
    assert hosted_demo_adjudicate_limit(request) is True


def test_demo_rate_limit_per_ip_when_enabled(egress_on, monkeypatch):
    from fastapi import HTTPException

    from app.core.rate_limiter import hosted_demo_adjudicate_limit, limiter

    monkeypatch.setattr(settings, "DEMO_ADJUDICATE_RATE_PER_HOUR", 2)
    monkeypatch.setattr(settings, "DEMO_DAILY_ADJUDICATE_CAP", 100)
    limiter.reset_all()
    request = MagicMock()
    request.client.host = "203.0.113.8"
    assert hosted_demo_adjudicate_limit(request) is True
    assert hosted_demo_adjudicate_limit(request) is True
    with pytest.raises(HTTPException) as exc:
        hosted_demo_adjudicate_limit(request)
    assert exc.value.status_code == 429
    limiter.reset_all()
