# Verifier on/off toggle — paired ablation (research only)

Purpose: measure whether Agent 3 verification changes decisions, or only
adds latency/deferrals, in a paired comparison (same cases, both arms).
Pre-registration, metrics and stopping rules: research-run prompt §5.

## Toggle

- `ENABLE_VERIFIER=true` (default): current behaviour exactly.
- `ENABLE_VERIFIER=false`: verifier-off arm. Local research only.
- Runner: `python scripts/run_external_prior_auth_bench.py --verifier on|off`
  (default `on`). The arm is recorded in output `metadata.verifier` with
  the bypass/keep lists; default output filenames differ per arm and an
  existing output is never overwritten. The runner refuses to start if the
  effective arm does not match the requested arm.

## Exactly what OFF bypasses

Implemented in `app/agents/adversarial_verifier.py`
(`verifier_enabled()`, `_audit_gate_a_only`, debate short-circuit), so every
caller (pipeline modes, LLM proposer, agentic guardrails, state machine)
respects it:

1. `SemanticSupportChecker.audit_assessment_semantics` — subject / timing /
   modality / negation / value-range checks — and its disqualification of
   semantically unsupported spans.
2. `audit_negative_omissions` (unverified-omission flag).
3. `audit_discordance` (contradictory-measurement flag).
4. The whole Agent 3 debate loop: challenge/defense/concede rounds and
   offset-drift healing. `debate_rounds` is empty in the off arm.
5. Confidence recalibration no longer penalises the bypassed checks
   (they are recorded as not-run, e.g. `semantic_audit_notes` says so;
   `semantic_support_passed` stays `true` meaning "not disqualified",
   not "checked and passed" — read it with the arm metadata).

## Exactly what stays in both arms

- **Gate A exact-span grounding** (`verify_spans_programmatic`): character-
  level slice checks; an ungrounded/hallucinated MET (non-exclusion) is
  downgraded to `INSUFFICIENT_EVIDENCE` and the fabricated span removed.
  Fabricated quotes never count as evidence in either arm.
- Everything else: policy retrieval, concept map, LLM proposer/judge and
  their gates, abstention gate and tau (0.858), budget, case order.

## Safety: OFF cannot run deployed

`ENABLE_VERIFIER=false` is forced back ON when `ENVIRONMENT=production`
or hosted-demo mode is active (`ENABLE_REMOTE_LLM_EGRESS=true`), both in
the Settings validator and again in `verifier_enabled()` (so runtime
mutation cannot disable it either). Rationale: the verifier is a safety
component; an ablation switch must never silently weaken a deployed or
public demo system. The off arm exists only for a local, synthetic-data,
pre-registered comparison.

## Reading results

Report per arm: false approvals, pend-approvals (separately), false
denials, concordance, deferrals, paired discordant cases. A verifier-off
run is a new, non-frozen evaluation; it never replaces or re-labels the
frozen 78-case verifier-on result.
