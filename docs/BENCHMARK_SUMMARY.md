# Benchmark summary — all dataset runs, in detail

This document is the single detailed record of every dataset run reported
for CarePolicyGuard: the author-written dev84 set, the frozen external
78-case PriorAuthBench subset, criteria-gym dev120 (frozen, post-hoc, and
controlled diagnostics), the TinyEHR stress test, the paired verifier
ablation, and the legacy 10-case diagnostic. Numbers below are taken from
the committed run artifacts named in each section and recomputed from their
per-case rows where those exist. Where no artifact is committed, that is
stated plainly and the number is labelled reported-but-unverified.

**No run here is clinician-validated, real-claim, or production evidence.**
Every dataset is synthetic. The dev84 set is author-written and not
held-out. External sets are synthetic with LLM-generated or LLM-adjudicated
labels. Nothing here supports a clinical accuracy or safety claim beyond
the exact denominators stated.

## How to read the metrics (denominators)

- **Concordance** = cases where the system decision equals the gold label,
  over **all** cases in the set (e.g. 2/120). A deferral is concordant only
  when the gold label itself is defer/pend. On binary-label sets
  (criteria-gym, dev84) a deferral is never concordant.
- **Coverage** = cases the system actually decided (approve or deny), over
  all cases (e.g. 4/120). The rest were deferred to a human.
- **Selective accuracy** = concordant decided cases over decided cases only
  (e.g. 2/4). It ignores deferrals, so it looks flattering when coverage is
  tiny; always read it next to coverage.
- **False approvals (FA)** = expected DENIED but system APPROVED, over the
  number of expected-denied cases (e.g. 2/60), not over all cases.
- **False denials (FD)** = expected APPROVED but system DENIED, over the
  number of expected-approved cases (e.g. 0/60).
- **Pend-approvals / pend-denials** = expected DEFERRED (pend) but system
  approved/denied, over expected-pend cases. Reported separately from FA/FD
  because approving a case that should pend is a different error from
  approving a case that should be denied.
- **Deferral reasons**: `insufficient_evidence` (mandatory criteria could
  not be proven from grounded note spans), `budget_exhausted` (the per-case
  LLM call/time budget ran out before a decision), `tau_gate` (evidence
  score below the abstention threshold tau = 0.858, provisional and
  dev-derived).
- **Latency p50/p95** are per-case wall-clock seconds from the artifact.

Unless a section says otherwise, runs used local Ollama `qwen2.5:3b` as
proposer and judge, remote LLM egress off, tau 0.858, budget 8 LLM calls /
60s per case, concept map 12 committed + 119 draft concepts, and the policy
preselected per case (policy retrieval/shortlisting is not what these runs
measure).

## Headline table

| Set | Concordant | Coverage | Selective acc. | Deferred | FA | FD |
|---|---:|---:|---:|---:|---:|---:|
| Dev84 agentic (v140) | 59/84 | 59/84 | 59/59 | 25/84 | 0/42 | 0/42 |
| External PriorAuthBench 78 (frozen) | 33/78 | 28/78 | 19/28 | 50/78 | 3/14 | 1/45 |
| criteria-gym dev120 (frozen) | 2/120 | 4/120 | 2/4 | 116/120 | 2/60 | 0/60 |
| criteria-gym dev120 (post-hoc, timeout cap) | 2/120 | 4/120 | 2/4 | 116/120 | 2/60 | 0/60 |
| criteria-gym dev120 (post-hoc, JSON flattening) | 2/120 | 4/120 | 2/4 | 116/120 | 2/60 | 0/60 |
| Verifier ON dev84 (ablation) | 60/84 | 60/84 | 60/60 | 24/84 | 0/42 | 0/42 |
| Verifier OFF dev84 (ablation) | 62/84 | 63/84 | 62/63 | 21/84 | 1/42 | 0/42 |
| TinyEHR stress (no gold labels) | n/a | 0/20 | n/a | 20/20 | n/a | n/a |
| Legacy diagnostic (10 cases) | see section | — | — | — | — | — |

Coverage for dev84 agentic and external 78 is derived from the artifacts:
dev84 decided = 84 − 25 deferred, all 59 decided cases concordant;
external decided = 78 − 50 deferred = 28, of which 19 concordant
(33 concordant total includes 14 gold-pend deferrals).

## 1. Dev84 — author-written synthetic dev set (v140)

Artifact: `app/data/benchmarks/agentic_v140_three_mode_run.json`
(git head `cd0b860`, run 2026-12-17). 84 author-written vignettes, binary
labels (42 expected APPROVED, 42 expected DENIED), narrative-style notes
written for this project. **Not held-out, not independent, not clinical
validation.** The same set was used during development, so these numbers
measure fit to the dev set, not generalization. Four configurations were
run on the identical 84 cases:

| Configuration | Concordant | Deferred | FA | FD |
|---|---:|---:|---:|---:|
| Deterministic (12-concept committed map) | 41/84 | 42/84 | 0/42 | 1/42 |
| Declarative (12-concept committed map) | 37/84 | 47/84 | 0/42 | 0/42 |
| Declarative (131-concept merged map) | 47/84 | 37/84 | 0/42 | 0/42 |
| Agentic (131-concept merged map, 8 calls/60s) | 59/84 | 25/84 | 0/42 | 0/42 |

Reading: on its own dev set the agentic configuration decides 59/84 cases
and every decided case matches gold (selective accuracy 59/59), deferring
the other 25. Zero false approvals here is a dev-set observation only; it
does not extend to external data (see sections 2 and 3, where false
approvals do occur). A later post-hoc dev84 re-run
(`agentic_posthoc_dev84_run.json`, git head `2c004ed`) exists for
instrumentation checks and does not replace the v140 headline.

## 2. External PriorAuthBench 78 — frozen one-shot run

Artifact: `app/data/benchmarks/external_prior_auth_bench_run.json`;
detail in `docs/EXTERNAL_BENCH_RESULT.md`. Run 2026-12-25T04:40:11Z, git
head `51dc2d7`, frozen input/gold/dataset hashes recorded in that document.
78 synthetic cases with three-way labels (45 APPROVED, 14 DENIED, 19
DEFERRED/pend), policy preselected, no tuning before or after.

| Metric | Result |
|---|---|
| Concordant | 33/78 |
| Coverage (decided) | 28/78 |
| Selective accuracy | 19/28 |
| Deferrals | 50/78 (14 of them concordant gold pend) |
| False approvals | 3/14 expected denials |
| Pend-approvals | 5/19 expected pend |
| Pend-denials | 0/19 |
| False denials | 1/45 expected approvals |
| Exact-ID subset | 16/36 concordant, FA 3, FD 1, pend-approvals 3, deferrals 18 |
| Topic/jurisdiction-mapped subset | 17/42 concordant, FA 0, FD 0, pend-approvals 2, deferrals 32 |
| Initial stage | 26/53 concordant, FA 2, FD 1, pend-approvals 5, deferrals 33 |
| Appeal stage | 7/25 concordant, FA 1, FD 0, pend-approvals 0, deferrals 17 |

Confusion (expected → actual): APPROVED→APPROVED 19, APPROVED→DEFERRED 25,
APPROVED→DENIED 1; DENIED→DEFERRED 11, DENIED→APPROVED 3;
DEFERRED→DEFERRED 14, DEFERRED→APPROVED 5. Deferral reasons were not
recorded per case in this artifact (`not_recorded`), so the 50 deferrals
cannot be split by cause from the artifact. Caveat: 15 of the 36 "exact-ID"
cases carry a different dataset ID than the CarePolicyGuard policy ID and
are counted exact in the manifest; they are not all literal ID matches.

Reading: outside the dev set the system mostly defers (50/78), approves 3
cases it should deny, and approves 5 cases that should pend. The
"zero false approvals" dev observation does not hold externally. Appeal
cases (7/25) are much weaker than initial cases (26/53).

## 3. criteria-gym dev120 — frozen run, post-hoc re-runs, diagnostics

### What this dataset is, and why it behaves differently

criteria-gym (`hammerlabs/criteria-gym`, non-commercial research use; the
dataset itself is not committed to this repo) provides DME coverage cases
whose "notes" are **structured JSON `doc_facts`**, not narrative doctor
notes: nested key/value facts instead of prose sentences. CarePolicyGuard's
extraction layer was built for narrative EHR text — deterministic phrase
matching, a concept/synonym map, and exact-span grounding against prose.
Structured facts do not contain the narrative phrases those matchers look
for, so mandatory criteria stay unproven and the system defers rather than
deciding. That format mismatch, not the coverage logic alone, is the main
reason for the results below.

The frozen subset is a topic-mapped, stratified sample of
`partc_docs/dev`: 120 cases = 60 glucose-monitor (LCD-GLUCOSE-MONITOR,
dataset LCD L33822) + 50 PAP (NCD-240.4, dataset LCD L33718) + 10 ostomy
(LCD-OSTOMY, dataset LCD L33828), exactly 60 expected APPROVED and 60
expected DENIED. Labels are binary approve/deny — there is no gold
pend/defer class, so every deferral counts as non-concordant. Only
topic-mapped cases could be used (exact document-ID match to this catalog
was 0; 728 of 4,250 dev cases topic-mapped), so this is a mapped subset,
not the full dataset. Manifest SHA-256
`cd205f2230da1a16e684b5f3dead2d07db5573dd446fcbbcff796668a8e7885e`.

### Frozen run

Artifact: `app/data/benchmarks/criteria_gym_dev120_run.json`
(git head `2c004ed`, tau 0.858, verifier on).

| Metric | Result |
|---|---|
| Concordant | 2/120 |
| Coverage (decided) | 4/120 |
| Selective accuracy | 2/4 |
| Deferrals | 116/120 |
| False approvals | 2/60 expected denials |
| False denials | 0/60 expected approvals |
| Latency | p50 65.15s, p95 88.87s |
| LLM calls | not_measured in this artifact |

Confusion: APPROVED→DEFERRED 58, DENIED→DEFERRED 58, APPROVED→APPROVED 2,
DENIED→APPROVED 2. The system approved 4 cases total; 2 were correct and 2
were false approvals. It never denied any case.

**Why 116 of 120 deferred.** The artifact records the reason per case:
`insufficient_evidence` 58, `budget_exhausted` 55, `tau_gate` 3
(58 + 55 + 3 = 116). In plain terms: in 58 cases the mandatory criteria
could not be proven from grounded spans in the structured `doc_facts`
(extraction/mapping failure — the facts exist as JSON keys, not as the
narrative phrases the matchers and concept map expect); in 55 cases the
per-case budget (8 LLM calls / 60s) ran out while the agents were still
trying to prove criteria, so the case deferred on budget; in 3 cases the
evidence score fell below tau. Only 4 cases ever reached a decision.

Per policy (frozen run): glucose 0/60 concordant, all 60 deferred
(55 insufficient_evidence, 5 budget_exhausted); PAP 0/50 concordant, all 50
deferred on budget_exhausted; ostomy 2/10 concordant, 6 deferred
(3 insufficient_evidence, 3 tau_gate), and both false approvals are ostomy
cases (`pcd-444352-u`, `pcd-444352-au`), i.e. FA 2/5 within ostomy expected
denials. So "2/120" is not uniform failure: glucose and PAP never decided a
single case, and the only decisions came from the 10 ostomy cases.

### Post-hoc re-runs (non-frozen, labelled, no tuning claim)

Two later re-runs of the same frozen 120-case manifest, each after a
general code change, each labelled post-hoc/non-frozen in its artifact.
Neither tuned thresholds, prompts, or the concept map on these cases.

| Re-run | Artifact | Concordant | Coverage | FA | FD | Deferrals (reasons) | Latency p50/p95 |
|---|---|---:|---:|---:|---:|---|---|
| Per-call timeout capped to remaining case budget | `criteria_gym_dev120_posthoc_run.json` | 2/120 | 4/120 | 2/60 | 0/60 | 116 (insufficient 60, budget 56) | 63.89s / 65.77s |
| Structured-JSON note flattening (`app/core/structured_note.py`) | `criteria_gym_dev120_posthoc_json.json` (git head `cf9f663`) | 2/120 | 4/120 | 2/60 | 0/60 | 116 (insufficient 60, budget 56) | 64.09s / 66.25s |

The JSON-flattening change converts structured `doc_facts` into narrative
evidence lines before extraction, and it does fix individual JSON-note
cases in the live demo, but on dev120 it changed no decision: still 2/120
concordant, 4/120 decided, same 2 false approvals, same confusion matrix.
Per policy in the JSON re-run: glucose 0/60 (54 insufficient, 6 budget),
PAP 0/50 (50 budget), ostomy 2/10 (6 insufficient). Latency improved
slightly versus frozen; decision quality did not. These re-runs are
reported as-is; the frozen 2/120 stands, and no further tuning on this set
is legitimate — a fix would need a new held-out evaluation to claim gains.

### Controlled diagnostics (post-hoc, one variable at a time)

Detail in `docs/CRITERIA_GYM_DIAGNOSTICS.md`. All on the same 120-case
manifest, tau 0.858, egress off, no code changes during the experiments.

| Experiment | Change | Concordant | Coverage | FA | FD | Deferrals (reasons) | Latency p50/p95 |
|---|---|---:|---:|---:|---:|---|---|
| Exp 1 budget only | 16 calls / 180s, qwen2.5:3b, verifier on | 2/120 | 4/120 | 2/60 | 0/60 | 116 (insufficient 113, tau 3) | 31.71s / 65.17s |
| Exp 3 verifier off | verifier off (research only), 8/60s | 2/120 | 4/120 | 2/60 | 0/60 | 116 (insufficient 58, budget 55, tau 3) | 63.72s / 64.84s |
| Exp 4 stronger model | qwen2.5:14b, verifier on, 8/60s | 2/120 | 4/120 | 2/60 | 0/60 | 116 (insufficient 60, budget 56) | 63.81s / 65.14s |

Artifacts: `criteria_gym_dev120_diag_budget16_180s.json`,
`criteria_gym_dev120_diag_verifier_off.json`,
`criteria_gym_dev120_diag_qwen14b.json`. Caveat: in Exp 1 the local Ollama
server stopped partway (connection refused on later cases), so its latency
and reason split are not clean. Exp 2 (exact-policy-only analysis of the
PriorAuthBench exact-36 subset, no re-run): 16/36 concordant, coverage
18/36, selective 16/18, FA 3/8, pend-approvals 3/8, FD 1/20, deferrals
18/36, latency p50 67.98s / p95 81.73s. Exp 5 (failure classification, no
fixes): dev120 deferrals = extraction/mapping 58, budget 55, evaluator 3;
PriorAuthBench deferrals = 14 gold pend, 36 not_recorded.

Conclusion from the diagnostics: doubling the budget, disabling the
verifier, or using a 14B model changes nothing on dev120 (always 2/120,
4/120 decided). The bottleneck is extraction/mapping on structured JSON
`doc_facts` versus the narrative-EHR deterministic/concept-map layer — and
the JSON-flattening re-run above shows generic flattening alone does not
close that gap.

## 4. TinyEHR stress test (no gold labels)

TinyEHR (`tinyehr==0.1.0`, MIMIC-IV Demo derived, 100 patients, 4,580
synthetic notes, ODbL) was used as an unlabelled stress test only: 20
notes, policy AUTO (shortlist chooses), qwen2.5:3b, egress off, tau 0.858.
**There are no gold coverage labels, so no concordance, FA, or FD number
exists or is claimed.** Reported result: deferrals 20/20
(`tau_gate` 17, `insufficient_evidence` 3), latency p50 1.02s / p95 65.97s,
LLM calls not_measured. Reading: on real-shaped narrative notes without a
preselected policy, the system abstained on every note, mostly at the tau
gate — consistent with conservative abstention, not evidence of accuracy.
**Artifact caveat:** the run output (`tinyehr_stress_run.json`) was produced
on the local Windows machine and is not committed to this repo, so these
numbers are reported-but-unverified from repo artifacts.

## 5. Paired verifier ablation (dev84, research only)

Artifacts: `app/data/benchmarks/verifier_on_dev84_run.json`,
`app/data/benchmarks/verifier_off_dev84_run.json`; toggle design in
`docs/VERIFIER_ABLATION.md`. Same 84 dev cases, both arms, pre-registered.
Verifier OFF bypasses semantic audits and the debate loop but keeps exact-
span grounding, tau, and budget; OFF is forced back ON in production and
the hosted demo.

| Arm | Concordant | Coverage | Selective acc. | Deferred (reasons) | FA | FD | Latency p50/p95 |
|---|---:|---:|---:|---|---:|---:|---|
| Verifier ON | 60/84 | 60/84 | 60/60 | 24 (insufficient 22, budget 2) | 0/42 | 0/42 | 0.67s / 74.76s |
| Verifier OFF | 62/84 | 63/84 | 62/63 | 21 (insufficient 20, critic modality 1) | 1/42 | 0/42 | 0.69s / 68.81s |

Reading: the verifier prevented 1 false approval on dev84 at the cost of
2 concordant decisions (more deferrals). It is kept on. Note the ON arm
here (60/84) is a different run from the v140 agentic headline (59/84);
do not substitute one for the other. LLM-call counts in these artifacts
are recorded as 0.0 mean and should be read as not_measured.

## 6. Legacy 10-case diagnostic (not a primary result)

Artifact: `app/data/benchmarks/legacy_latest.json` (run 2026-12-10, 10
legacy vignettes × 4 configurations = 40 evaluations). This is an old
internal diagnostic, kept versioned and shown in the Legacy tab; simulated
or unmeasured legacy results are never saved as evidence. It is **not** a
primary result and its small n makes percentages coarse (each case = 10
points).

| Config | Accuracy | Abstention | Evidence faithfulness | ECE | Latency |
|---|---:|---:|---:|---:|---:|
| A Zero-Shot Baseline | 8/10 (0.80) | 0/10 | 0.615 | 0.11 | 20116.5ms |
| B Single-Pass RAG (ablation) | 7/10 (0.70) | 0/10 | 0.735 (25/34 spans) | 0.23 | 7.5ms |
| C Multi-Agent Extraction (no gate) | 8/10 (0.80) | 0/10 | 1.000 (37/37 spans) | 0.13 | 9.8ms |
| D CarePolicyGuard full pipeline (tau 0.85) | 10/10 (1.00) | 2/10 | 1.000 (39/39 audits) | 0.025 | 3746.0ms |

Reading: config D's 10/10 includes 2 abstentions counted under the legacy
scoring; with n=10 this demonstrates the diagnostic harness, not accuracy.
The tau here (0.85) predates the current provisional tau (0.858).

## Overall honest reading

- On its own author-written narrative dev set: 59/84 concordant, no false
  approvals, 25 deferrals. This is in-sample fit, not generalization.
- On external synthetic narrative cases (PriorAuthBench 78): 33/78
  concordant, 50/78 deferred, 3/14 false approvals, 5/19 pend-approvals.
  Safety behaviour observed on dev does not transfer unchanged.
- On external structured-JSON cases (criteria-gym dev120): 2/120
  concordant, 116/120 deferred (58 insufficient evidence, 55 budget, 3 tau
  in the frozen run), 2/60 false approvals, 0 denials ever issued. The
  dominant failure is extraction/mapping on `doc_facts` format plus budget
  exhaustion, and neither budget, verifier, model size, nor generic JSON
  flattening changed the outcome in controlled/post-hoc re-runs.
- On unlabelled narrative notes (TinyEHR): 20/20 abstentions, no accuracy
  claim possible.
- No dataset here is clinician-validated or real claims. Independent
  validation remains blocked (no reference verifier / PhysioNet access),
  and any future improvement claim needs a fresh held-out evaluation, not
  re-tuning on these frozen sets.
