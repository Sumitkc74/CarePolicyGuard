"""Provenance labels for stored values that may be legacy defaults.

Old rows were written while policy_version defaulted to "2024.1" and
effective_date to "2024-01-01".  A stored value equal to a legacy default
cannot be told apart from a genuinely recorded identical value, so rows
are never rewritten: they are labelled by comparing the stored value
against the value recorded in the current catalog/registry.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

LEGACY_POLICY_VERSION_DEFAULT = "2024.1"
LEGACY_EFFECTIVE_DATE_DEFAULT = "2024-01-01"


def classify_stored_value(stored: str | None, recorded: str | None, legacy_default: str) -> str:
    if stored is None or stored == "":
        return "not_recorded"
    if stored == legacy_default:
        if recorded == legacy_default:
            return "indistinguishable_legacy_or_recorded"
        return "legacy_default_suspect"
    if recorded is None:
        return "stored_unverified_no_catalog"
    if stored == recorded:
        return "recorded_matches_catalog"
    return "stored_differs_from_catalog"


def policy_version_provenance(stored: str | None, recorded: str | None) -> str:
    return classify_stored_value(stored, recorded, LEGACY_POLICY_VERSION_DEFAULT)


def effective_date_provenance(stored: str | None, recorded: str | None) -> str:
    return classify_stored_value(stored, recorded, LEGACY_EFFECTIVE_DATE_DEFAULT)


def audit_legacy_rows(rows: Iterable[Mapping[str, Any]]) -> dict[str, Counter]:
    """Count provenance labels for rows; read-only, never mutates rows.

    Each row may carry stored/recorded policy_version and effective_date
    under keys: policy_version, recorded_policy_version, effective_date,
    recorded_effective_date.
    """
    versions: Counter = Counter()
    dates: Counter = Counter()
    for row in rows:
        if "policy_version" in row or "recorded_policy_version" in row:
            versions[policy_version_provenance(row.get("policy_version"), row.get("recorded_policy_version"))] += 1
        if "effective_date" in row or "recorded_effective_date" in row:
            dates[effective_date_provenance(row.get("effective_date"), row.get("recorded_effective_date"))] += 1
    return {"policy_version": versions, "effective_date": dates}
