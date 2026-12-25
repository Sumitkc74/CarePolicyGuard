# External synthetic benchmark result — frozen 78-case PriorAuthBench subset

Run Dec 24, 2026 (timestamp 2026-12-25T04:40:11Z) on a local Windows/GPU
machine, clean `core.autocrlf=false` clone, git head
`51dc2d7c8b4b01b56462c53553556e317af4835e`. Model qwen2.5:3b (local Ollama,
proposer and judge), remote LLM egress off, tau 0.858 (provisional,
dev-derived), budget 8 calls / 60s per case, concept map 12 committed +
119 drafts, policy preselected per case.

Labels are external synthetic, dual-LLM-adjudicated (PriorAuthBench teaser),
not clinician-validated and not real claims. The generator is Qwen-family,
which weakens independence from the Qwen2.5-3B system under test, and the
dataset's consensus process is not auditable from released artifacts. This
is an external synthetic check, not clinical validation.

Frozen hashes: input
`0c9b5133cb6ac287b2045a18bdcee2dd499ba49a5843575844f55a9252d0113d`,
gold `7b7e325c8d5ba68098e1177eb4a2611ec9bec237f40c22e50d56c5d972ca8faa`
(verified on disk before the run; the runner refuses hash mismatch),
dataset `a98c919aa1fcf44a53456f13e87e81e8a43b7f98e64c11fa88f4d6ca65e0a825`.

## Results (recomputed from per-case rows in the run artifact)

| Metric | Result |
|---|---|
| Concordant | 33/78 |
| Deferrals | 50/78 (14 concordant gold pend) |
| False approvals (expected DENIED → APPROVED) | 3/78, i.e. 3/14 expected denials |
| Pend-approvals (expected DEFERRED → APPROVED) | 5/19 |
| Pend-denials | 0/19 |
| False denials (expected APPROVED → DENIED) | 1/45 |
| Exact-ID subset | 16/36 concordant, FA 3, FD 1, pend-approvals 3, deferrals 18 |
| Jurisdiction/topic-mapped subset | 17/42 concordant, FA 0, FD 0, pend-approvals 2, deferrals 32 |
| Initial stage | 26/53 concordant, FA 2, FD 1, pend-approvals 5, deferrals 33 |
| Appeal stage | 7/25 concordant, FA 1, FD 0, pend-approvals 0, deferrals 17 |

Confusion (expected → actual): APPROVED→APPROVED 19,
APPROVED→DEFERRED 25, APPROVED→DENIED 1; DENIED→DEFERRED 11,
DENIED→APPROVED 3; DEFERRED→DEFERRED 14, DEFERRED→APPROVED 5.

Caveat: 15 of the 36 "exact" cases carry a different dataset ID than the
CarePolicyGuard policy ID (NCD 150.13→LCD-LUMBAR-DECOMP 6,
NCD 20.32→NCD-20.33 5, NCD 20.34→NCD-220.13 4) and are counted exact in
the manifest; they are not all literal ID matches.

## Honest reading

False approvals were observed in this 78-case synthetic run (3, all in the
exact-ID subset), so no "zero false approvals" claim extends beyond the
project-authored dev set. The dominant behaviour is deferral (50/78),
which limits both harm and usefulness: most expected approvals and denials
were deferred rather than decided. Appeal-stage concordance (7/25) is
markedly lower than initial (26/53).

## No tuning

This was a one-shot frozen run. No threshold, prompt, concept-map, policy,
or code change was made from these results, and the run was not repeated
for a better number. Any fix motivated by failures here makes the next
evaluation a new, non-frozen one and must be labelled post-hoc; this
result stands as reported.

Artifact: `app/data/benchmarks/external_prior_auth_bench_run.json`.
