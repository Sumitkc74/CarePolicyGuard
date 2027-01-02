# Policy provenance and validation

- 60 internal rule sets map to 59 unique official CMS source documents
  (see OFFICIAL_CMS_IDS.md; L38914 has two rule sets).
- Internal rule-set version (`internal_rule_set_version`) is maintained by
  this project and is NOT the official CMS document version
  (`official_policy_version`, null until recorded from CMS).

## CMS effective dates: source-verified subset (checked 2027-01-01)

Date semantics: `cms_reference.effective_date` /
`original_effective_date` is the official document's **original** effective
date. The current revision/version effective date is recorded separately as
`revision_effective_date`, and `implementation_date` separately again; the
three are not interchangeable. A date is marked
`effective_date_basis=source_verified_cms_official_page` only where the
official cms.gov page below was actually read on 2027-01-01, with
`effective_date_source_url` and `effective_date_checked_date` stored in
`cms_reference`. Recording a newer revision date/version does **not** claim
the rule-set criteria were re-verified against that revision.

| Internal key | Official ID | Original effective | Revision/version effective | Version/revision shown | Source read |
|---|---|---|---|---|---|
| NCD-CATARACT | LCD L39905 | 2024-10-13 | 2026-07-30 | not shown in page text | https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?LCDId=39905 |
| NCD-20.33 | NCD 20.32 (TAVR) | 2012-05-01 (v1) | 2026-09-10 (v3; implementation 2027-04-05) | version 3 | https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=355&ncdver=3 |
| NCD-220.13 | NCD 20.34 (LAAC) | 2016-02-08 | — (implementation 2016-10-03) | Rev. 192 | https://www.cms.gov/Regulations-and-Guidance/Guidance/Transmittals/downloads/R192NCD.pdf |
| LCD-L33829 | LCD L33718 (PAP) | 2015-10-01 | 2024-01-01 | not shown in page text | https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=33718&ver=52&keywordtype=starts&keyword=Positive+Airway+Pressure&bc=0 |
| OPD-RHINO, OPD-PANNI | LCD L38914 | 2021-07-11 | 2021-07-11 | not shown in page text | https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdId=38914 |

Notes: the LAAC MCD page
(https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=367)
was read, but its extracted text did not carry the header dates, so the
LAAC dates above are sourced to the official CMS transmittal PDF instead.
Catalog dates corrected to the verified original date where they conflicted:
cataract 2020-01-01 → 2024-10-13, TAVR 2019-06-21 (the v2 effective date)
→ 2012-05-01 original (v3 revision 2026-09-10 recorded separately),
LAAC 2024-01-01 → 2016-02-08, L38914 rule sets 2020-07-01 → 2021-07-11;
PAP 2015-10-01 already matched.

- All other 54 rule sets (53 other unique documents): catalog
  `effective_date` values still carry
  `effective_date_basis=catalog_value_not_source_verified`; do not present
  them as verified official dates, and do not invent dates for them.
  `official_policy_version` likewise remains null except TAVR (version 3,
  shown in the MCD version table); LCD version numbers were not shown in
  the page text read, so none were recorded for the LCDs above.
- `app/core/policy_validation.py::validate_catalog()` checks registry vs
  cms_reference IDs, jurisdiction type vs official type, duplicate source
  documents, provenance presence, effective-date basis (including that a
  source-verified claim carries basis + cms.gov source URL + checked date,
  and that catalog and cms_reference dates agree), and per-criterion
  source section/excerpt presence. It invents no external facts.
- Criteria distinguish mandatory/alternative/exclusion/documentation roles
  only where recorded; most criteria have no explicit role yet (partial).

---

## Detailed material moved from README

Wording below was moved verbatim from README.md (only relative links were
adjusted for this file's location), so the README can stay a 2-minute
summary without losing detail or honesty caveats.

## Data & Benchmark Provenance

### 1. CMS Medicare Coverage Database (MCD)
All coverage criteria, statutory rules, diagnostic cutoffs, and exclusion definitions are imported directly from official CMS policy documents:
* **CMS NCD 20.4**: *Implantable Automatic Defibrillators (ICDs)* (Effective 2018-02-15) — Mandates $\text{LVEF} \le 35\%$, NYHA Class II/III, $\ge 90$ days GDMT, post-event waiting periods ($> 40$ days post-MI, $> 90$ days post-CABG/PCI), and absence of cardiogenic shock.
* **CMS LCD L33718**: *Positive Airway Pressure (PAP) Devices for Sleep Apnea* (Noridian, CGS, Palmetto, Novitas DME MACs) — Mandates $\text{AHI} \ge 15$ events/hr or $\text{AHI } 5\text{--}14$ with documented hypertension, stroke, or excessive daytime sleepiness.
* **CMS NCD 20.32**: *Transcatheter Aortic Valve Replacement (TAVR)* — Requires severe symptomatic aortic stenosis ($\text{AVA} \le 1.0\text{ cm}^2$, mean gradient $\ge 40\text{ mmHg}$, peak velocity $\ge 4.0\text{ m/s}$) with multidisciplinary Heart Team consultation.
* **CMS NCD 20.34**: *Percutaneous Left Atrial Appendage Closure (LAAC / Watchman)* — Requires non-valvular atrial fibrillation with high thromboembolic risk ($\text{CHA}_2\text{DS}_2\text{-VASc} \ge 2$) and high bleeding risk ($\text{HAS-BLED} \ge 3$ or contraindication to oral anticoagulation).
* **CMS NCD 20.29**: *Hyperbaric Oxygen Therapy (HBOT) for Diabetic Wounds* — Mandates Wagner Grade III or deeper tissue involvement failing $\ge 30$ days of standard conservative wound therapy.
* **CMS NCD 240.2**: *Home Use of Oxygen* — Severe arterial hypoxia ($\text{PaO}_2 \le 55\text{ mmHg}$ or $\text{SpO}_2 \le 88\%$).
