# CarePolicyGuard v114 Delivery Report ? Source Reconciliation

- Baseline head: `e156f0c738f5a73933bd61c64041cf8f594baaa2`
- Implementation commit: `43d0e16c0d2b60432d30f2b7b1f2d8e81ef47d2a`
- Report commit: `1b981ce756cc8d4e529dcfd5ff5c47ea2d2d07d3`

## Anything That Did Not Hold

- **CRIT-CCTA-01-TECH remains blocked.** The queue record was added, and the unchanged verbatim checker returned `(False, None)` on the existing policy excerpt. The acceptance test still fails. The source passage also concerns technologist qualifications, which does not establish the encoded heart-rate or rhythm rule.
- All six original FAIL criteria remain unresolved. The available source evidence did not justify a citation patch or a proven rule diff.
- The full suite retains the TECH failure, three pre-report guard failures, and 15 failures related to Git history lookup in the elevated scratch checkout. The 15 tests passed when rerun in the regular shell. The full suite results below remain the result of the single full run.

## Baseline and Scope

Git fetch confirmed the expected local and remote head. The isolated checkout collected 649 tests in 21.65 s. The baseline queue had 182 records, all pending, with 146 PASS, 6 FAIL, 30 NO_DOCUMENT and no TECH record. The six original FAIL criteria exactly match the reviewer shortlist below.

The original workspace retained its uncommitted v110 onboarding edit and test, v111 pipeline and judge edits, v111 report and tests, Step 2 JavaScript edit, and untracked browser output. The v114 branch was prepared separately. Its checkout excluded held-out v2.

## Reviewer shortlist

All six findings were run through Agent 5 using matching committed MCD cache entries. The [structured artifact](../app/data/policy_reconciliation_v114.json) includes the exact comparison passages, encoded field values, and pending findings. Source dates are effective dates.

### CRIT-MRIB-02 ? LCD-MRI-BRAIN

Source: L34425, MCD 34425, version 46, effective 11/19/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=34425&ver=46)

Source passage

> In many instances, ordering an MRI of the brain, in addition to an MRI of the orbit, face and/or neck, may be medically necessary on the same day.

Encoded rule: Headache with progressive severity, nocturnal awakening, papilledema on fundoscopy, or worsening with Valsalva maneuver. The configured minimum score is 0.8.

Outcome: **unresolved**. The cited sinus-MRI indications do not substantiate the red-flag headache alternatives or keyword matches. The cached LCD discusses same-day imaging documentation without establishing the encoded clinical indications or a minimum score of 0.80.

### CRIT-MRIL-02 ? LCD-MRI-LUMBAR

Source: L34220, MCD 34220, version 40, effective 10/23/2025, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=34220&ver=40)

Source passage

> Typically, this will be the MRI interpretation and report that is performed simultaneously with the evaluation and management of the patient.

Encoded rule: Recent plain radiographs of the lumbar spine performed prior to or in conjunction with advanced imaging request (unless red flag). The configured minimum score is 0.75.

Outcome: **unresolved**. The passage addresses billing for MRI interpretation and reporting. It supplies neither a preceding radiograph prerequisite, a 12-month timing rule, nor a red-flag exception. No replacement rule with equivalent coverage semantics is established.

### CRIT-TAVR-01 ? NCD-20.33

Source: 20.32, MCD 355, version 3, effective 09/10/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=355&ncdver=3)

Source passage

> Asymptomatic severe AS under coverage with evidence development (CED)

Encoded rule: Aortic valve area (AVA) <= 1.0 cm2 or mean aortic gradient >= 40 mmHg or peak velocity >= 4.0 m/s on echocardiography. The configured minimum score is 0.85.

Outcome: **unresolved**. NCD 20.32 v3 distinguishes symptomatic severe AS from asymptomatic severe AS under CED. It does not establish the encoded AVA/gradient/velocity OR thresholds or six-month window. Replacing numbers alone would not implement the source's broader branching.

### CRIT-TAVR-02 ? NCD-20.33

Source: 20.32, MCD 355, version 3, effective 09/10/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=355&ncdver=3)

Source passage

> An independent, in person evaluation by a heart team TAVR operator. This cannot be satisfied through a virtual encounter.

> Joint participation of two TAVR operators in a TAVR procedure is not required but may occur if determined appropriate by the heart team.

Encoded rule: Documented formal multidisciplinary Heart Team collaborative consultation involving cardiac surgeon and interventional cardiologist. The configured minimum score is 0.8.

Outcome: **unresolved**. The heart team must include a surgeon and interventional cardiologist, and the source separately requires an initial team evaluation and independent in-person operator evaluation. The encoded generic collaboration and keywords cannot prove both events. The cached source does not retain the old mandatory joint procedural participation language.

### CRIT-TAVR-EXCL-01 ? NCD-20.33

Source: 20.32, MCD 355, version 3, effective 09/10/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=355&ncdver=3)

Source passage

> palliative care must be evaluated based on individual clinical, anatomical, and procedural characteristics, lifetime management considerations, and estimated patient life expectancy.

Encoded rule: TAVR is excluded when intervention is futile due to active infective endocarditis, metastatic malignancy, hospice care, or severe non-cardiac comorbidity with life expectancy < 1 year. The configured minimum score is 0.9.

Outcome: **unresolved**. Life expectancy and alternatives are elements of suitability evaluation. The source does not establish the encoded categorical infection, malignancy, hospice, or less-than-one-year exclusions or their keyword/minimum-score behavior.

### CRIT-TAVR-EXCL-02 ? NCD-20.33

Source: 20.32, MCD 355, version 3, effective 09/10/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid=355&ncdver=3)

Source passage

> palliative care must be evaluated based on individual clinical, anatomical, and procedural characteristics, lifetime management considerations, and estimated patient life expectancy.

Encoded rule: TAVR is excluded when the patient has prohibitive anatomical barriers or prohibitive procedural contraindications (e.g. prohibitive aortic root anatomy, active uncontrolled sepsis/bacteremia, or severe uncorrectable bleeding diathesis). The configured minimum score is 0.85.

Outcome: **unresolved**. Assessment of anatomical and procedural suitability does not establish a categorical exclusion for the encoded anatomy, sepsis or bleeding terms. The v3 nationally non-covered section contains no such list. A replacement rule would require a supported mapping of these conditions.

## TECH queue record

Source: L33947, MCD 33947, version 26, effective 10/08/2026, cache. [CMS document](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=33947&ver=26)

Source passage

> For the technical portion , a recommended level of competence is fulfilled when the image acquisition is obtained under all of the following conditions: The service is performed by a radiology technologist who is credentialed by a nationally recognized credentialing body (American Registry of Radiologic Technologists or equivalent) and meets state licensure requirements where applicable.

Unchanged excerpt checked

> For the technical portion, a recommended level of competence is fulfilled when the image acquisition is obtained under all of the following conditions: The service is performed by a radiology technologist who is credentialed by a nationally recognized credentialing body (American Registry of Radiologic Technologists or equivalent)

Encoded rule: Sinus rhythm and target heart rate < 65 bpm achievable for high image quality.

Outcome: **FAIL**, pending review with null reviewer decision, reviewer, review time, and notes. The existing checker returned `(False, None)`. The cached text contains a space before the comma after ?technical portion.? The existing queue gate blocks approval while the record is FAIL.

Final queue: **183 total, 146 PASS, 7 FAIL, 30 NO_DOCUMENT**, all pending.

## Decision proof

No citation patches were applied. **No rule diffs** were prepared or applied. The six affected-policy synthetic dev decisions matched the pre-change deterministic snapshot at `e156f0c738f5a73933bd61c64041cf8f594baaa2`. The snapshot contains case IDs and decisions only. No live judge measurement or human decision was recorded.

## Behavior tests

| Exact test in `tests/test_v114_policy_reconciliation.py` | Baseline | Implementation |
| --- | --- | --- |
| `test_citation_patch_moves_fail_to_pass` | Failed, artifact missing | Passed, no citation patches |
| `test_rule_diff_synthetic_case_shows_difference` | Failed, artifact missing | Passed, no rule diffs |
| `test_reconciliation_changes_no_unrelated_decision` | Failed, artifact missing | Passed, deterministic snapshot matched |
| `test_ambiguous_match_stays_blocked` | Failed, artifact missing | Passed, evidence reproduced and CLI rejected all six approval attempts against the scratch copy |
| `test_tech_queue_record_exists_with_pass` | Failed, zero TECH records | Failed, existing checker returned false for the new record |
| `test_every_fail_criterion_accounted_for` | Failed, artifact missing | Passed, six unique findings |

## Guard tests and full suite

Before this report existed, `test_v114_report_states_reconciliation`, `test_v114_report_cites_report_commit`, and `test_v114_report_states_suite_outcome` each failed with ?Missing v114 delivery report.?

The full suite used a distinct scratch SQLite database, generated test secret, unset proxy variables, disabled remote model egress, and offline model assets. The command was:

```powershell
python -m pytest tests/ -v --tb=line --show-capture=no -p no:cacheprovider --basetemp $t
```

**658 collected, 638 passed, 19 failed, 1 skipped, 0 errors.** Wall time: 281.55 s. All five BENCH and nine v1 held-out regression tests passed. The local Ollama smoke test skipped because the runtime or model was unavailable. Node `--check app/static/js/app.js` passed. Ruff reported ?All checks passed!? on the onboarding agent, source-reconciliation module, behavior test file, and report guard file, with zero errors per file.

### Failing and erroring tests

- FAILED tests/test_v100_report_corrections.py::test_v100_report_cites_report_commit
- FAILED tests/test_v101_report_corrections.py::test_v101_report_cites_report_commit
- FAILED tests/test_v102_report_corrections.py::test_v102_report_cites_report_commit
- FAILED tests/test_v103_report_corrections.py::test_v103_report_cites_report_commit
- FAILED tests/test_v104_report_corrections.py::test_v104_report_cites_report_commit
- FAILED tests/test_v106_report_corrections.py::test_v106_report_cites_report_commit
- FAILED tests/test_v107_report_corrections.py::test_v107_report_cites_report_commit
- FAILED tests/test_v108_report_corrections.py::test_v108_report_cites_report_commit
- FAILED tests/test_v109_report_corrections.py::test_v109_report_cites_report_commit
- FAILED tests/test_v113_report_corrections.py::test_v113_report_cites_report_commit
- FAILED tests/test_v114_policy_reconciliation.py::test_tech_queue_record_exists_with_pass
- FAILED tests/test_v114_report_corrections.py::test_v114_report_states_reconciliation
- FAILED tests/test_v114_report_corrections.py::test_v114_report_cites_report_commit
- FAILED tests/test_v114_report_corrections.py::test_v114_report_states_suite_outcome
- FAILED tests/test_v73_safe_optimizations.py::test_baseline_reuse_validation_mechanism
- FAILED tests/test_v90_report_corrections.py::test_v90_v88_report_telemetry_and_file_counts
- FAILED tests/test_v97_report_corrections.py::test_v97_report_cites_report_commit
- FAILED tests/test_v98_report_corrections.py::test_v98_report_cites_report_commit
- FAILED tests/test_v99_report_corrections.py::test_v99_report_cites_report_commit

### Guard pass-after

All three v114 report guards passed after recording the report citation and CI evidence.

## Final CI

- Baseline `e156f0c738f5a73933bd61c64041cf8f594baaa2` Run 46844054957 CarePolicyGuard Enterprise CI/CD completed success
- Implementation `43d0e16c0d2b60432d30f2b7b1f2d8e81ef47d2a` No runs.
- Report `1b981ce756cc8d4e529dcfd5ff5c47ea2d2d07d3` No runs.
