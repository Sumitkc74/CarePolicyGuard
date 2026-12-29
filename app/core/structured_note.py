"""Structured (JSON / doc_facts) clinical-note normalisation.

Stored clinical data commonly arrives as JSON (e.g. criteria-gym
``partc_docs`` ``doc_facts``) rather than narrative text.  The extraction /
concept-matching layers expect narrative phrases, so a raw JSON note yields
almost no evidence even when the facts are present.

``normalize_structured_note`` detects JSON input and appends flattened
``key path: value`` evidence lines after the original text:

- The original text is kept verbatim as a prefix, so every existing
  character offset (grounding span) into it stays valid.
- Flattened lines live in the appended section; spans extracted from them
  are exact slices of the returned text, so verbatim-grounding checks
  against the returned text still pass.
- Non-JSON narrative input is returned unchanged.
- The transform is idempotent (marker-guarded), so pipeline, shortlist and
  declarative-engine callers can each apply it safely.
"""

from __future__ import annotations

import json
import re
from typing import Any

MARKER = "Structured evidence (flattened from JSON):"

_MAX_LINES = 500
_MAX_DEPTH = 8
_MAX_VALUE_LEN = 500

# Identifier-ish keys are never turned into evidence lines; PHI masking
# still runs downstream, this is defence in depth.
_SKIP_KEY_PARTS = (
    "patient_name", "full_name", "first_name", "last_name", "mrn",
    "medical_record_number", "ssn", "social_security", "date_of_birth",
    "dob", "email", "phone", "address", "member_id", "subscriber_id",
)

# Keys whose values are containers of facts rather than facts themselves.
_CONTAINER_KEYS = {"doc_facts", "facts", "clinical_facts", "structured_facts"}

_ACRONYMS = {
    "ahi", "bmi", "bp", "cpap", "pap", "lvef", "ef", "spo2", "pao2",
    "hba1c", "egfr", "nyha", "icd", "cpt", "lcd", "ncd", "osa", "eds",
    "htn", "cad", "chf", "copd", "dm", "ckd", "psg", "rem", "wagner",
}


def _humanize_key(key: str) -> str:
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(key))
    words = re.split(r"[_\-\s]+", words.strip())
    out = []
    for w in words:
        if not w:
            continue
        out.append(w.upper() if w.lower() in _ACRONYMS else w.lower())
    return " ".join(out)


def _is_skip_key(key: str) -> bool:
    k = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
    return any(part == k or k.endswith("_" + part) for part in _SKIP_KEY_PARTS)


def _scalar_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "present (structured value: true)" if value else "absent (structured value: false)"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    if not text or text.lower() in ("null", "none", "n/a", "unknown", ""):
        return None
    return text[:_MAX_VALUE_LEN]


def _flatten(value: Any, path: list[str], lines: list[str], depth: int) -> None:
    if len(lines) >= _MAX_LINES or depth > _MAX_DEPTH:
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if _is_skip_key(str(key)):
                continue
            if str(key).lower() in _CONTAINER_KEYS:
                _flatten(_maybe_parse_json(item), path, lines, depth + 1)
            else:
                _flatten(item, path + [str(key)], lines, depth + 1)
        return
    if isinstance(value, (list, tuple)):
        scalars = [_scalar_text(v) for v in value if not isinstance(v, (dict, list, tuple))]
        scalars = [s for s in scalars if s]
        if scalars and path:
            _emit(path, ", ".join(scalars), lines)
        for idx, item in enumerate(value):
            if isinstance(item, (dict, list, tuple)):
                _flatten(item, path + [str(idx + 1)], lines, depth + 1)
        return
    # String values may themselves be embedded JSON (doc_facts as a string).
    parsed = _maybe_parse_json(value)
    if parsed is not value and isinstance(parsed, (dict, list)):
        _flatten(parsed, path, lines, depth + 1)
        return
    text = _scalar_text(value)
    if text is not None and path:
        _emit(path, text, lines)


def _emit(path: list[str], text: str, lines: list[str]) -> None:
    if len(lines) >= _MAX_LINES:
        return
    human = " ".join(_humanize_key(p) for p in path if not p.isdigit())
    dotted = ".".join(path)
    # Dotted path goes after the value so numeric extraction patterns
    # (metric ... value) are not broken by '.' in the path.
    label = human or dotted
    suffix = f" ({dotted})" if human and human.lower() != dotted.lower() else ""
    lines.append(f"- {label}: {text}{suffix}")


def _maybe_parse_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    if not text.startswith(("{", "[")):
        return value
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return value


def _extract_embedded(text: str) -> Any | None:
    """Find a JSON object/array embedded in otherwise-narrative text."""
    # Prefer an explicit doc_facts payload.
    m = re.search(r'"?doc_facts"?\s*[:=]\s*', text)
    starts = [m.end()] if m else []
    starts += [i for i, ch in enumerate(text) if ch in "{["][:20]
    decoder = json.JSONDecoder()
    for start in starts:
        snippet = text[start:].lstrip()
        if snippet.startswith(('"', "'")):  # quoted JSON string
            try:
                inner = json.loads(snippet.split("\n")[0].rstrip(","))
            except (ValueError, TypeError):
                continue
            parsed = _maybe_parse_json(inner)
            if isinstance(parsed, (dict, list)):
                return parsed
            continue
        try:
            parsed, _ = decoder.raw_decode(snippet)
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, (dict, list)) and parsed:
            return parsed
    return None


def _collect_signature_lines(data: Any, out: list[str]) -> None:
    """Emit explicit signature-gate evidence lines for JSON doc_facts/orders."""
    if isinstance(data, dict):
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else data
        if "signed" in fields and isinstance(fields["signed"], bool):
            kind = str(data.get("kind") or fields.get("kind") or "order").strip().lower()
            if fields["signed"]:
                out.append(f"signed {kind}: yes (practitioner signature present)")
            else:
                out.append(f"unsigned {kind}: signature missing (not signed)")
        for v in data.values():
            _collect_signature_lines(v, out)
    elif isinstance(data, list):
        for item in data:
            _collect_signature_lines(item, out)


def flatten_structured_facts(data: Any) -> list[str]:
    """Flatten parsed JSON facts into narrative evidence lines."""
    lines: list[str] = []
    _flatten(data, [], lines, 0)
    _collect_signature_lines(data, lines)
    return lines


def normalize_structured_note(text: str) -> str:
    """Append flattened evidence lines if ``text`` carries JSON facts.

    Returns the input unchanged for plain narrative, unparseable JSON, or
    already-normalised text.  Original text remains an exact prefix.
    """
    if not text or MARKER in text:
        return text
    parsed = _maybe_parse_json(text)
    if not isinstance(parsed, (dict, list)):
        parsed = _extract_embedded(text)
    if not isinstance(parsed, (dict, list)) or not parsed:
        return text
    lines = flatten_structured_facts(parsed)
    if not lines:
        return text
    return f"{text}\n\n{MARKER}\n" + "\n".join(lines) + "\n"


def provenance_for_offset(normalized_text: str, start_char: int) -> str:
    """Provenance of a span starting at ``start_char`` in normalized text.

    The original note is an exact prefix and flattened lines live after
    MARKER, so offsets at/after the marker are normalized_json and
    earlier offsets are original.  Text without the marker is all
    original.
    """
    marker_at = normalized_text.find(MARKER)
    if marker_at == -1 or start_char < marker_at:
        return "original"
    return "normalized_json"


def annotate_span_provenance(spans, normalized_text: str) -> None:
    """Set ``provenance`` on each span from its offset in normalized text.

    Callers should pass text where structured-note normalisation actually
    appended the flattened section (or any text; without MARKER every
    span stays original).
    """
    from app.schemas.contracts import EvidenceProvenance

    for span in spans:
        span.provenance = EvidenceProvenance(
            provenance_for_offset(normalized_text, span.start_char)
        )
