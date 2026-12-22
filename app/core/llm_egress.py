"""Fail-closed guard for LLM network egress (hosted synthetic demo support).

Rules:
- Loopback endpoints (local Ollama/vLLM) are always allowed and never
  receive an Authorization header.
- Non-loopback (hosted provider) endpoints are allowed ONLY when
  ENABLE_REMOTE_LLM_EGRESS=true, which is reserved for the synthetic
  demo. Real patient notes must never leave the machine; with egress
  disabled (the default) a remote endpoint is refused before any
  network call is made.
- The Bearer key (LLM_API_KEY) is sent only to a non-loopback endpoint
  and only when egress is explicitly enabled.
"""
import logging
from urllib.parse import urlparse

from app.core.config import settings

logger = logging.getLogger(__name__)

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class RemoteEgressBlockedError(RuntimeError):
    """Raised when a remote LLM endpoint is used while egress is disabled."""


def is_loopback_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except (ValueError, AttributeError, TypeError):
        return False
    return host in _LOOPBACK_HOSTS or host.endswith(".localhost")


def hosted_demo_mode() -> bool:
    """True when the hosted synthetic demo is active (remote egress on)."""
    return bool(settings.ENABLE_REMOTE_LLM_EGRESS)


def hosted_model_name() -> str:
    """Model label shown in the UI in hosted-demo mode."""
    return settings.LOCAL_LLM_MODEL


def ensure_llm_egress_allowed(endpoint_url: str) -> None:
    """Refuse remote LLM calls unless egress is explicitly enabled."""
    if is_loopback_url(endpoint_url):
        return
    if not settings.ENABLE_REMOTE_LLM_EGRESS:
        logger.warning(
            "Remote LLM egress blocked: endpoint is not loopback and "
            "ENABLE_REMOTE_LLM_EGRESS is false (local-only safe harbor)."
        )
        raise RemoteEgressBlockedError(
            "Remote LLM egress is disabled (ENABLE_REMOTE_LLM_EGRESS=false); "
            "refusing to send clinical text to a non-loopback endpoint. "
            "Hosted egress is for the synthetic demo only."
        )


def llm_request_headers(endpoint_url: str) -> dict[str, str]:
    """Authorization header for hosted providers; empty otherwise."""
    if is_loopback_url(endpoint_url):
        return {}
    if settings.ENABLE_REMOTE_LLM_EGRESS and settings.LLM_API_KEY:
        return {"Authorization": f"Bearer {settings.LLM_API_KEY}"}
    return {}
