"""
Grounded RAG Prompting & Citation Validation Utilities (v131).

Provides:
- Deterministic chunk hashing & manifest hashing for vector-store integrity.
- Labelled chunk-context prompt formatting for proposer and judge models.
- Fail-closed citation validation: policy claims must cite known chunk_ids, and
  clinical evidence spans must match verbatim note text.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


def compute_chunk_content_hash(content: str) -> str:
    """Computes deterministic SHA-256 hex digest of a policy chunk's content."""
    return hashlib.sha256((content or "").encode("utf-8")).hexdigest()


def compute_manifest_sha256(
    model_name: str,
    dimension: int,
    chunks: list[dict[str, Any]],
) -> str:
    """Computes deterministic manifest SHA-256 across model, dimension, and ordered chunks."""
    entries = []
    for chunk in chunks:
        chunk_id = chunk.get("chunk_id") or f"{chunk.get('policy_id', '')}::{chunk.get('section', '')}"
        content_hash = chunk.get("content_sha256") or compute_chunk_content_hash(chunk.get("content", ""))
        entries.append({"chunk_id": chunk_id, "content_sha256": content_hash})
    payload = json.dumps(
        {
            "model_name": model_name,
            "dimension": int(dimension),
            "chunk_count": len(entries),
            "chunks": entries,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def format_retrieved_chunks_for_prompt(chunks: list[dict[str, Any]]) -> str:
    """Formats top-N retrieved policy chunks, each labelled by its exact chunk_id."""
    if not chunks:
        return ""
    lines = ["RETRIEVED POLICY CHUNKS (cite chunk_id for every policy claim; DB criteria remain authoritative):"]
    for idx, ch in enumerate(chunks, 1):
        chunk_id = ch.get("chunk_id") or f"{ch.get('policy_id', '')}::{ch.get('section', '')}"
        policy_id = ch.get("policy_id", "")
        section = ch.get("section", "")
        score = ch.get("rerank_score", ch.get("rrf_score", ch.get("dense_score", ch.get("bm25_score", 0.0))))
        content = (ch.get("content") or ch.get("matched_content") or "").strip()
        lines.append(f"{idx}. [{chunk_id}] (policy={policy_id}, section={section}, score={score:.4f}): {content}")
    return "\n".join(lines)


@dataclass
class CitationValidationResult:
    """Result of fail-closed grounded-RAG citation and verbatim-span validation."""

    valid: bool
    reason: str | None = None
    failure_code: str | None = None
    cited_chunk_ids: list[str] = field(default_factory=list)
    unknown_chunk_ids: list[str] = field(default_factory=list)
    note_span_grounded: bool = True


def validate_grounded_citations(
    cited_chunk_ids: list[str] | None,
    allowed_chunk_ids: set[str] | list[str] | tuple[str, ...],
    claimed_text: str | None = None,
    note_text: str | None = None,
) -> CitationValidationResult:
    """
    Validates that an LLM response cites at least one known retrieved chunk_id
    and (when note_text & claimed_text are provided) cites a verbatim note span.
    Uncited or unknown chunk IDs fail closed.
    """
    allowed_set = {str(cid).strip() for cid in (allowed_chunk_ids or []) if str(cid).strip()}
    cleaned_cited = [str(cid).strip() for cid in (cited_chunk_ids or []) if str(cid).strip()]

    if not allowed_set:
        return CitationValidationResult(
            valid=False,
            reason="Fail-closed: no retrieved chunk IDs available for citation verification.",
            failure_code="NO_RETRIEVED_CHUNKS",
            cited_chunk_ids=cleaned_cited,
            unknown_chunk_ids=cleaned_cited,
            note_span_grounded=False,
        )

    if not cleaned_cited:
        return CitationValidationResult(
            valid=False,
            reason="Fail-closed: LLM response omitted required chunk_id citations.",
            failure_code="UNCITED_POLICY_CLAIM",
            cited_chunk_ids=[],
            unknown_chunk_ids=[],
            note_span_grounded=True,
        )

    unknown = [cid for cid in cleaned_cited if cid not in allowed_set]
    if unknown:
        return CitationValidationResult(
            valid=False,
            reason=f"Fail-closed: LLM response cited unknown chunk_id(s): {unknown}.",
            failure_code="UNKNOWN_CHUNK_ID",
            cited_chunk_ids=cleaned_cited,
            unknown_chunk_ids=unknown,
            note_span_grounded=True,
        )

    if claimed_text is not None and note_text is not None and (not claimed_text or claimed_text not in note_text):
        return CitationValidationResult(
                valid=False,
                reason="Fail-closed: claimed clinical evidence is not a verbatim span in the note.",
            failure_code="UNGROUNDED_NOTE_SPAN",
            cited_chunk_ids=cleaned_cited,
            unknown_chunk_ids=[],
            note_span_grounded=False,
        )

    return CitationValidationResult(
        valid=True,
        reason=None,
        failure_code=None,
        cited_chunk_ids=cleaned_cited,
        unknown_chunk_ids=[],
        note_span_grounded=True,
    )
