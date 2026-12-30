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
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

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
    official_id: Optional[str] = None
    policy_type: Optional[str] = None  # official document type: LCD | NCD
    official_document_number: Optional[str] = None  # e.g. L33718, 240.2
    mcd_id: Optional[int] = None
    mcd_id_kind: Optional[str] = None  # lcdid | ncdid
    title: Optional[str] = None
    official_title: Optional[str] = None
    jurisdiction: Optional[str] = None
    jurisdiction_authority: Optional[str] = None
    category: Optional[str] = None
    version: Optional[str] = None
    effective_date: Optional[str] = None
    official_source_url: Optional[str] = None
    # "cms_reference.url" | "derived_from_mcd_id" | None
    source_url_basis: Optional[str] = None
    provenance_status: Optional[str] = None
    provenance_checked_date: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_official_id(official_id: Optional[str]) -> dict[str, Any]:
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
    mcd_id: Optional[int], mcd_id_kind: Optional[str]
) -> Optional[str]:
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
    official_id: Optional[str] = None,
    policy_doc: Optional[dict[str, Any]] = None,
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
        effective_date=doc.get("effective_date") or None,
        official_source_url=source_url,
        source_url_basis=source_url_basis,
        provenance_status=cms_ref.get("provenance_status") or None,
        provenance_checked_date=cms_ref.get("checked_date") or None,
    )


class PolicyMetadataRegistry:
    """Cached loader over official_cms_ids.json + declarative policy JSONs.

    Cache invalidation is by source-file mtime, mirroring
    DeclarativePolicyEngine, so an edited policy file is picked up without
    a restart.  Paths are resolved relative to this package, never the
    process working directory.
    """

    _cache: dict[str, PolicyMetadata] = {}
    _cache_mtimes: dict[str, tuple[Optional[float], Optional[float]]] = {}

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()
        cls._cache_mtimes.clear()

    @staticmethod
    def _mtime(path: Path) -> Optional[float]:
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
    def _policy_doc_path(cls, internal_id: str) -> Optional[Path]:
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

        policy_doc: Optional[dict[str, Any]] = None
        if doc_path is not None:
            try:
                loaded = json.loads(doc_path.read_text(encoding="utf-8"))
                policy_doc = loaded if isinstance(loaded, dict) else None
            except (OSError, ValueError):
                policy_doc = None

        metadata = build_policy_metadata(
            clean_id,
            official_id=cls._load_official_ids().get(clean_id),
            policy_doc=policy_doc,
        )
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
