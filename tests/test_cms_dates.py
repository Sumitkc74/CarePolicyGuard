"""CMS dates partial: only dates read on official cms.gov pages (2027-01-01)
are marked source-verified; every other catalog date stays flagged.

Semantics: effective_date/original_effective_date = original effective date;
revision_effective_date = current revision/version effective date.
"""
from app.core.policy_metadata import PolicyMetadataRegistry, build_policy_metadata
from app.core.policy_validation import validate_catalog

# internal_id -> (original, revision_effective, implementation, version, revision)
VERIFIED = {
    "NCD-CATARACT": ("2024-10-13", "2026-07-30", None, None, None),
    "NCD-20.33": ("2012-05-01", "2026-09-10", "2027-04-05", "3", None),
    "NCD-220.13": ("2016-02-08", None, "2016-10-03", None, "Rev. 192"),
    "LCD-L33829": ("2015-10-01", "2024-01-01", None, None, None),
    "OPD-RHINO": ("2021-07-11", "2021-07-11", None, None, None),
    "OPD-PANNI": ("2021-07-11", "2021-07-11", None, None, None),
}


def test_verified_cms_dates_exact():
    PolicyMetadataRegistry.clear_cache()
    for pid, (original, revision, implementation, version, rev) in VERIFIED.items():
        meta = PolicyMetadataRegistry.get(pid)
        assert meta.effective_date == original, pid
        assert meta.official_original_effective_date == original, pid
        assert meta.official_revision_effective_date == revision, pid
        assert meta.official_implementation_date == implementation, pid
        assert meta.official_policy_version == version, pid
        assert meta.official_revision == rev, pid
        assert meta.effective_date_basis == "source_verified_cms_official_page", pid
        assert meta.effective_date_checked_date == "2027-01-01", pid
        assert meta.effective_date_source_url.startswith("https://www.cms.gov/"), pid


def test_all_other_policies_stay_not_source_verified():
    PolicyMetadataRegistry.clear_cache()
    metas = PolicyMetadataRegistry.all()
    assert len(metas) == 60
    verified = [m for m in metas
                if m.effective_date_basis == "source_verified_cms_official_page"]
    assert {m.internal_id for m in verified} == set(VERIFIED)
    for meta in metas:
        if meta.internal_id in VERIFIED:
            continue
        if meta.effective_date:
            assert meta.effective_date_basis == "catalog_value_not_source_verified", \
                meta.internal_id
        assert meta.effective_date_source_url is None, meta.internal_id
        assert meta.official_original_effective_date is None, meta.internal_id
        assert meta.official_policy_version is None, meta.internal_id


def test_validation_flags_unverified_but_not_verified():
    result = validate_catalog()
    by_issue = {}
    for issue in result["issues"]:
        by_issue.setdefault(issue["issue"], set()).add(issue["policy_id"])
    assert not (by_issue.get("effective_date_not_source_verified", set()) & set(VERIFIED))
    assert by_issue.get("effective_date_not_source_verified"), "others still flagged"
    assert not by_issue.get("effective_date_source_incomplete")
    assert not by_issue.get("effective_date_mismatch_catalog_vs_cms_reference")
    assert not by_issue.get("original_effective_date_mismatch")


def test_bare_cms_reference_date_is_not_claimed_verified():
    meta = build_policy_metadata(
        "X", official_id="LCD L1 (MCD lcdid=1)",
        policy_doc={"effective_date": "2020-01-01",
                    "cms_reference": {"effective_date": "2019-01-01"}})
    assert meta.effective_date == "2019-01-01"  # cms_reference wins over catalog
    assert meta.effective_date_basis == "cms_reference.effective_date"
    assert meta.effective_date_basis != "source_verified_cms_official_page"
