"""Centralized policy metadata: the single backend source for policy identity.

Merges, per internal policy id:
- ``app/data/official_cms_ids.json`` (internal id -> official CMS citation,
  e.g. ``"LCD-L33829" -> "LCD L33718 (MCD lcdid=33718)"``), and
- the declarative policy JSON (``app/data/policies/`` then
  ``app/data/policies_extended/``): title, jurisdiction, effective date,
  policy version, and ``cms_reference`` (real CMS id, document title,
  authority, provenance status, official URL).

Honesty rules: a field with no source data is None, never invented or
defaulted.  ``official_source_url`` prefers the stored ``cms_reference.url``;
only when that is absent is it derived from the MCD id, using the pattern
verified against every stored URL in the catalog
(``https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=<id>``
/ ``.../view/ncd.aspx?ncdid=<id>``), and ``source_url_basis`` says which.
``policy_type`` is the *official* document type (LCD/NCD), which can differ
from the internal id prefix (e.g. internal ``NCD-CATARACT`` is officially
``LCD L39905``; internal ``LCD-LUMBAR-DECOMP`` is officially ``NCD 150.13``).

Date semantics: ``cms_reference.effective_date`` is the official document's
*original* effective date, recorded only when read on an official cms.gov
page (``effective_date_basis="source_verified_cms_official_page"`` plus
``effective_date_source_url``/``effective_date_checked_date``).  The current
revision/version effective date is kept separately as
``revision_effective_date``; it is not the original date.  Policies without
that record keep ``effective_date_basis=
"catalog_value_not_source_verified"`` -- their catalog date is not presented
as verified.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, ClassVar

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_OFFICIAL_IDS_PATH = _DATA_DIR / "official_cms_ids.json"
_POLICY_DIRS = (_DATA_DIR / "policies", _DATA_DIR / "policies_extended")

# "LCD L33718 (MCD lcdid=33718)" / "NCD 240.2 (MCD ncdid=169)"
_OFFICIAL_ID_RE = re.compile(
    r"^(LCD|NCD)\s+(\S+)\s+\(MCD\s+(lcdid|ncdid)=(\d+)\)$"
)

_MCD_URL_TEMPLATE = (
    "https://www.cms.gov/medicare-coverage-database/view/{kind}.aspx?{param}={mcd_id}"
)


@dataclass(frozen=True)
class PolicyMetadata:
    internal_id: str
    official_id: str | None = None
    policy_type: str | None = None  # official document type: LCD | NCD
    official_document_number: str | None = None  # e.g. L33718, 240.2
    mcd_id: int | None = None
    mcd_id_kind: str | None = None  # lcdid | ncdid
    title: str | None = None
    official_title: str | None = None
    jurisdiction: str | None = None
    jurisdiction_authority: str | None = None
    category: str | None = None
    version: str | None = None
    effective_date: str | None = None
    official_source_url: str | None = None
    # "cms_reference.url" | "derived_from_mcd_id" | None
    source_url_basis: str | None = None
    provenance_status: str | None = None
    provenance_checked_date: str | None = None
    # Internal rule-set version is NOT the official CMS document version.
    internal_rule_set_version: str | None = None
    official_policy_version: str | None = None
    # e.g. "Rev. 192" (transmittal revision), distinct from MCD version.
    official_revision: str | None = None
    # "source_verified_cms_official_page" only where cms_reference carries
    # the date + source URL + checked date; otherwise catalog flag below.
    effective_date_basis: str | None = None
    effective_date_source_url: str | None = None
    effective_date_checked_date: str | None = None
    official_original_effective_date: str | None = None
    official_revision_effective_date: str | None = None
    official_implementation_date: str | None = None
    is_shared_source_document: bool = False
    shared_source_rule_set_count: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_official_id(official_id: str | None) -> dict[str, Any]:
    """Parse an official CMS citation; unparseable/missing -> all None."""
    parsed: dict[str, Any] = {
        "policy_type": None,
        "official_document_number": None,
        "mcd_id": None,
        "mcd_id_kind": None,
    }
    if not official_id:
        return parsed
    match = _OFFICIAL_ID_RE.match(official_id.strip())
    if not match:
        return parsed
    doc_type, number, kind, mcd_id = match.groups()
    # The MCD id kind must agree with the document type; if the citation is
    # internally inconsistent, expose none of the derived parts.
    if (doc_type == "LCD") != (kind == "lcdid"):
        return parsed
    parsed.update(
        policy_type=doc_type,
        official_document_number=number,
        mcd_id=int(mcd_id),
        mcd_id_kind=kind,
    )
    return parsed


def derive_official_source_url(
    mcd_id: int | None, mcd_id_kind: str | None
) -> str | None:
    """Derive the MCD document URL from an MCD id (verified catalog pattern)."""
    if mcd_id is None or mcd_id_kind not in ("lcdid", "ncdid"):
        return None
    return _MCD_URL_TEMPLATE.format(
        kind="lcd" if mcd_id_kind == "lcdid" else "ncd",
        param=mcd_id_kind,
        mcd_id=mcd_id,
    )


def build_policy_metadata(
    internal_id: str,
    official_id: str | None = None,
    policy_doc: dict[str, Any] | None = None,
) -> PolicyMetadata:
    """Build metadata from already-loaded sources (pure; unit-testable)."""
    doc = policy_doc or {}
    cms_ref = doc.get("cms_reference") or {}
    # official_cms_ids.json is the registry; the policy doc's real_cms_id is
    # the fallback.  In the current catalog the two agree for all 60 policies.
    resolved_official_id = official_id or cms_ref.get("real_cms_id")
    if resolved_official_id == "NONE":
        resolved_official_id = None
    parsed = parse_official_id(resolved_official_id)

    stored_url = cms_ref.get("url") or None
    if stored_url:
        source_url, source_url_basis = stored_url, "cms_reference.url"
    else:
        source_url = derive_official_source_url(parsed["mcd_id"], parsed["mcd_id_kind"])
        source_url_basis = "derived_from_mcd_id" if source_url else None

    return PolicyMetadata(
        internal_id=internal_id,
        official_id=resolved_official_id,
        policy_type=parsed["policy_type"],
        official_document_number=parsed["official_document_number"],
        mcd_id=parsed["mcd_id"],
        mcd_id_kind=parsed["mcd_id_kind"],
        title=doc.get("title") or None,
        official_title=cms_ref.get("document_title") or None,
        jurisdiction=doc.get("jurisdiction") or None,
        jurisdiction_authority=cms_ref.get("authority") or None,
        category=doc.get("category") or None,
        version=doc.get("policy_version") or None,
        # Source-verified cms_reference date wins over the catalog copy;
        # validation flags any catalog/cms_reference mismatch.
        effective_date=cms_ref.get("effective_date") or doc.get("effective_date") or None,
        official_source_url=source_url,
        source_url_basis=source_url_basis,
        provenance_status=cms_ref.get("provenance_status") or None,
        provenance_checked_date=cms_ref.get("checked_date") or None,
        internal_rule_set_version=doc.get("policy_version") or None,
        official_policy_version=cms_ref.get("official_version") or None,
        official_revision=cms_ref.get("official_revision") or None,
        effective_date_basis=(
            cms_ref.get("effective_date_basis")
            if cms_ref.get("effective_date") and cms_ref.get("effective_date_basis")
            else "cms_reference.effective_date" if cms_ref.get("effective_date")
            else "catalog_value_not_source_verified"
            if doc.get("effective_date") else None
        ),
        effective_date_source_url=cms_ref.get("effective_date_source_url") or None,
        effective_date_checked_date=cms_ref.get("effective_date_checked_date") or None,
        official_original_effective_date=cms_ref.get("original_effective_date") or None,
        official_revision_effective_date=cms_ref.get("revision_effective_date") or None,
        official_implementation_date=cms_ref.get("implementation_date") or None,
    )


class PolicyMetadataRegistry:
    """Cached loader over official_cms_ids.json + declarative policy JSONs.

    Cache invalidation is by source-file mtime, mirroring
    DeclarativePolicyEngine, so an edited policy file is picked up without
    a restart.  Paths are resolved relative to this package, never the
    process working directory.
    """

    _cache: ClassVar[dict[str, PolicyMetadata]] = {}
    _cache_mtimes: ClassVar[dict[str, tuple[float | None, float | None]]] = {}

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()
        cls._cache_mtimes.clear()

    @staticmethod
    def _mtime(path: Path) -> float | None:
        try:
            return path.stat().st_mtime
        except OSError:
            return None

    @classmethod
    def _load_official_ids(cls) -> dict[str, str]:
        try:
            data = json.loads(_OFFICIAL_IDS_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    @classmethod
    def _policy_doc_path(cls, internal_id: str) -> Path | None:
        for directory in _POLICY_DIRS:
            candidate = directory / f"{internal_id}.json"
            if candidate.exists():
                return candidate
        return None

    @classmethod
    def get(cls, internal_id: str) -> PolicyMetadata:
        """Metadata for one internal id; unknown ids get internal_id only."""
        clean_id = (internal_id or "").strip()
        doc_path = cls._policy_doc_path(clean_id)
        mtimes = (
            cls._mtime(_OFFICIAL_IDS_PATH),
            cls._mtime(doc_path) if doc_path else None,
        )
        if clean_id in cls._cache and cls._cache_mtimes.get(clean_id) == mtimes:
            return cls._cache[clean_id]

        policy_doc: dict[str, Any] | None = None
        if doc_path is not None:
            try:
                loaded = json.loads(doc_path.read_text(encoding="utf-8"))
                policy_doc = loaded if isinstance(loaded, dict) else None
            except (OSError, ValueError):
                policy_doc = None

        official_ids = cls._load_official_ids()
        metadata = build_policy_metadata(
            clean_id,
            official_id=official_ids.get(clean_id),
            policy_doc=policy_doc,
        )
        if metadata.official_id:
            count = sum(1 for v in official_ids.values() if v == metadata.official_id)
            object.__setattr__(metadata, "shared_source_rule_set_count", count)
            object.__setattr__(metadata, "is_shared_source_document", count > 1)
        cls._cache[clean_id] = metadata
        cls._cache_mtimes[clean_id] = mtimes
        return metadata

    @classmethod
    def all_internal_ids(cls) -> list[str]:
        ids = set(cls._load_official_ids())
        for directory in _POLICY_DIRS:
            if directory.exists():
                ids.update(
                    p.stem
                    for p in directory.glob("*.json")
                    if p.stem.startswith(("LCD-", "NCD-", "OPD-"))
                )
        return sorted(ids)

    @classmethod
    def all(cls) -> list[PolicyMetadata]:
        return [cls.get(internal_id) for internal_id in cls.all_internal_ids()]
