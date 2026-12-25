"""Frozen external synthetic benchmark: PriorAuthBench teaser subset (78 cases).

One agentic run, policy preselected, tau 0.858, budget 8 calls/60s, qwen2.5:3b.
Labels are dual-LLM-adjudicated synthetic, NOT clinician-validated.
Refuses to run if frozen input/gold hashes differ from the manifest.
--smoke runs ONE case deterministic/no-LLM for wiring only; not a result.
"""
from __future__ import annotations
import argparse, hashlib, json, os, subprocess, sys, time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BENCH = ROOT / "app" / "data" / "benchmarks"
INPUT = BENCH / "external_prior_auth_bench_frozen_input.json"
GOLD = BENCH / "external_prior_auth_bench_gold.json"
MANIFEST = BENCH / "external_prior_auth_bench_manifest.json"

def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def load_frozen():
    manifest = json.loads(MANIFEST.read_text())
    for path, key in ((INPUT, "input_sha256"), (GOLD, "gold_sha256")):
        if sha(path) != manifest[key]:
            raise SystemExit(f"FROZEN HASH MISMATCH: {path.name} changed since freeze; refusing to run.")
    inputs = json.loads(INPUT.read_text())["cases"]
    gold = {g["case_id"]: g for g in json.loads(GOLD.read_text())["cases"]}
    assert len(inputs) == 78 and set(gold) == {c["case_id"] for c in inputs}
    return manifest, inputs, gold

def metrics(cases):
    n = len(cases)
    fa = sum(c["expected_decision"] == "DENIED" and c["actual_decision"] == "APPROVED" for c in cases)
    fd = sum(c["expected_decision"] == "APPROVED" and c["actual_decision"] == "DENIED" for c in cases)
    conc = sum(c["actual_decision"] == c["expected_decision"] for c in cases)
    defer = sum(c["actual_decision"] == "DEFERRED_TO_HUMAN" for c in cases)
    # Pend cases (expected DEFERRED) decided either way are their own
    # error category, never folded into FA/FD.
    pend_approval = sum(c["expected_decision"] == "DEFERRED_TO_HUMAN" and c["actual_decision"] == "APPROVED" for c in cases)
    pend_denial = sum(c["expected_decision"] == "DEFERRED_TO_HUMAN" and c["actual_decision"] == "DENIED" for c in cases)
    return {"n": n, "false_approvals": fa, "false_denials": fd,
            "pend_approvals": pend_approval, "pend_denials": pend_denial,
            "concordant": conc, "concordance": f"{conc}/{n}", "deferrals": defer}

def snapshot_hashes():
    """Hash policy catalog + concept-map files actually present at run time."""
    pol_dir = ROOT / "app" / "data" / "policies_extended"
    h = hashlib.sha256()
    for p in sorted(pol_dir.glob("*.json")):
        h.update(p.name.encode()); h.update(p.read_bytes())
    cm = {}
    for name in ("draft_concept_entries.json", "draft_attested_concept_entries.json", "accepted_concept_terms.json"):
        p = ROOT / "app" / "data" / "concept_map" / name
        cm[name] = sha(p) if p.exists() else None
    return {"policy_catalog_sha256": h.hexdigest(), "concept_map_file_sha256": cm}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=None,
                    help="default: external_prior_auth_bench_run.json (verifier on) or "
                         "external_prior_auth_bench_verifier_off_run.json (verifier off)")
    ap.add_argument("--smoke", action="store_true", help="1 case, deterministic, no LLM; wiring only")
    ap.add_argument("--verifier", choices=("on", "off"), default="on",
                    help="paired ablation arm; off bypasses Agent 3 audit/debate + semantic "
                         "support, Gate A exact-span grounding stays (docs/VERIFIER_ABLATION.md)")
    args = ap.parse_args()
    if args.output is None:
        name = ("external_prior_auth_bench_run.json" if args.verifier == "on"
                else "external_prior_auth_bench_verifier_off_run.json")
        args.output = str(BENCH / name)
    if not args.smoke and Path(args.output).exists():
        raise SystemExit(f"REFUSING TO OVERWRITE existing run output: {args.output}")
    manifest, inputs, gold = load_frozen()

    # Set the arm before any adjudication; effective state is re-checked
    # below (production/hosted mode forces the verifier ON).
    os.environ["ENABLE_VERIFIER"] = "true" if args.verifier == "on" else "false"
    from app.core.config import settings
    settings.ENABLE_VERIFIER = args.verifier == "on"
    from app.agents.adversarial_verifier import verifier_enabled
    if verifier_enabled() != (args.verifier == "on"):
        raise SystemExit("Verifier arm could not be set (production/hosted mode forces ON); refusing to run a mislabelled arm.")

    import app.core.concept_map as cm_mod
    from app.agents.pipeline import MultiAgentVerificationPipeline
    from app.db.session import SessionLocal
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_agentic_v59_three_mode_measurement import build_merged_in_memory_map

    merged, comm, drafts = build_merged_in_memory_map()
    cm_mod._GLOBAL_CONCEPT_MAP = merged
    db = SessionLocal()
    pipeline = MultiAgentVerificationPipeline(db=db)
    if args.smoke:
        pipeline.llm_proposer.enabled = False
        inputs = inputs[:1]
    else:
        pipeline.llm_proposer.enabled = True
        pipeline.llm_proposer.model_name = os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b")
        pipeline.llm_proposer.timeout_seconds = 30.0

    cases = []
    for i, c in enumerate(inputs, 1):
        t0 = time.time()
        res = pipeline.adjudicate_sync(
            patient_id=f"PT-EXT-{i:03d}", policy_id=c["policy_id"],
            ehr_narrative=c["ehr_narrative"], custom_tau=0.858,
            execution_mode="deterministic" if args.smoke else "agentic",
            save_record=False)
        g = gold[c["case_id"]]
        from app.core.explainability import build_case_explainability
        expl = build_case_explainability(res)
        cases.append({
            "case_id": c["case_id"],
            "policy_id": c["policy_id"],
            "expected_decision": g["expected_decision"],
            "expected_verdict": g["expected_verdict"],
            "actual_decision": res.adjudication_decision.value,
            "exact_cms_document": g["exact_cms_document"],
            "submission_stage": g["submission_stage"],
            "raw_aggregate_confidence": getattr(res, "raw_aggregate_confidence", None),
            "wall_time_seconds": round(time.time() - t0, 2),
            **expl,
        })
        print(i, c["case_id"], c["policy_id"], cases[-1]["actual_decision"], flush=True)

    if args.smoke:
        print("SMOKE ONLY (deterministic, no LLM, 1 case) - not a benchmark result:", cases)
        return
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()
    except Exception:
        head = "unknown"
    from app.core.explainability import compute_run_aggregates
    out = {"metadata": {"benchmark": "PriorAuthBench teaser frozen 78-case subset",
        "label": "external synthetic, dual-LLM-adjudicated, not clinician-validated, not real claims",
        "git_head": head, "tau": 0.858, "budget": "8 calls / 60s per case",
        "verifier": args.verifier,
        "verifier_bypasses": ([] if args.verifier == "on" else [
            "SemanticSupportChecker.audit_assessment_semantics + span disqualification",
            "audit_negative_omissions", "audit_discordance",
            "Agent 3 debate loop (challenge/defense/concede, offset healing)"]),
        "verifier_keeps": ["Gate A exact-span grounding (verify_spans_programmatic)",
                           "abstention gate/tau, concept map, retrieval, proposer/judge"],
        "model": os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b") + " (local Ollama)",
        "judge_model": os.getenv("LOCAL_LLM_JUDGE_MODEL", os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b")),
        "llm_endpoint": os.getenv("LOCAL_LLM_URL", "http://localhost:11434/v1/chat/completions"),
        "snapshot_hashes": snapshot_hashes(),
        "exact_id_subset_n": 36, "jurisdiction_mapped_n": 42,
        "concept_map": f"{comm} committed + {drafts} drafts",
        "dataset_sha256": manifest["dataset_sha256"], "input_sha256": manifest["input_sha256"],
        "timestamp": datetime.now(UTC).isoformat()},
        "metrics_primary_78": metrics(cases),
        "metrics_exact_id_subset": metrics([c for c in cases if c["exact_cms_document"]]),
        "metrics_jurisdiction_mapped": metrics([c for c in cases if not c["exact_cms_document"]]),
        "metrics_initial": metrics([c for c in cases if c["submission_stage"] == "initial_request"]),
        "metrics_appeal": metrics([c for c in cases if c["submission_stage"] != "initial_request"]),
        "aggregates": compute_run_aggregates(cases),
        "confusion": dict(Counter(f"{c['expected_decision']}->{c['actual_decision']}" for c in cases)),
        "cases": cases}
    Path(args.output).write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in out if k.startswith("metrics")}, indent=2))

if __name__ == "__main__":
    main()
