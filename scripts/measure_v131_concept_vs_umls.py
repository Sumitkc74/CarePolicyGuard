"""
v131 Concept Map vs UMLS CUI Measurement Runner.

Measures resolution breakdown on dev clinical term pairs across the ordered chain:
  1. exact (deterministic token/phrase match)
  2. committed_concept_map (offline attested ConceptMap)
  3. umls_cui (UMLSClient term-only lookup; never sends note text, never prints API key)
  4. judge / unproven

Saves measurement artifact to app/data/benchmarks/concept_vs_umls_v131.json.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.concept_map import get_concept_map
from app.core.config import resolve_umls_api_key
from app.services.umls_client import UMLSClient

QUEUE_PATH = PROJECT_ROOT / "app" / "data" / "agent_review_v115.json"
CONCEPT_MAP_PATH = PROJECT_ROOT / "app" / "core" / "concept_map.py"
OUTPUT_PATH = PROJECT_ROOT / "app" / "data" / "benchmarks" / "concept_vs_umls_v131.json"


def _build_dev_term_pairs() -> list[dict[str, str]]:
    """Collects bounded clinical term pairs from committed ConceptMap & dev queue (terms only, no notes)."""
    pairs: list[dict[str, str]] = []
    cmap = get_concept_map()
    # Sample attested concept-map pairs + exact self-matches
    for concept in list(cmap._concepts.values())[:20]:
        if concept.accepted_terms:
            pairs.append({
                "source_term": concept.canonical_name,
                "candidate_term": concept.canonical_name,
                "expected_layer": "exact",
                "domain": concept.domain,
            })
            pairs.append({
                "source_term": concept.canonical_name,
                "candidate_term": concept.accepted_terms[0],
                "expected_layer": "committed_concept_map",
                "domain": concept.domain,
            })

    # Add unattested / pending concept-review terms from concept_review_queue.json (read-only)
    cq_path = PROJECT_ROOT / "app" / "data" / "concept_review_queue.json"
    if cq_path.is_file():
        cq = json.loads(cq_path.read_text(encoding="utf-8"))
        for item in cq[:20]:
            src = (item.get("canonical_name") or item.get("criterion_term") or "").strip()[:80]
            cand = (item.get("proposed_term") or "").strip()[:80]
            if src and cand and "\n" not in src and "\n" not in cand:
                pairs.append({
                    "source_term": src,
                    "candidate_term": cand,
                    "expected_layer": "umls_or_judge",
                    "domain": item.get("domain", "general"),
                })
    return pairs


def measure_concept_vs_umls() -> dict[str, Any]:
    api_key, key_source = resolve_umls_api_key()
    cmap = get_concept_map()
    pairs = _build_dev_term_pairs()

    counts = {
        "exact": 0,
        "committed_concept_map": 0,
        "umls_cui": 0,
        "judge_candidate": 0,
        "unproven": 0,
    }
    latencies_ms: dict[str, list[float]] = {k: [] for k in counts}
    failure_modes: list[str] = []

    with UMLSClient(api_key=api_key) as umls:
        for pair in pairs:
            src = pair["source_term"]
            cand = pair["candidate_term"]
            t0 = time.perf_counter()

            # 1. Exact
            if src.strip().lower() == cand.strip().lower():
                counts["exact"] += 1
                latencies_ms["exact"].append((time.perf_counter() - t0) * 1000.0)
                continue

            # 2. Committed Concept Map (offline, policy-attested)
            is_eq, eq_reason = cmap.verify_equivalence(src, cand)
            if is_eq and "UMLS" not in eq_reason:
                counts["committed_concept_map"] += 1
                latencies_ms["committed_concept_map"].append((time.perf_counter() - t0) * 1000.0)
                continue

            # 3. UMLS CUI (terms only, never note text)
            try:
                if umls.is_configured or umls._memory_cache:
                    is_umls_eq, _cui = umls.are_equivalent(src, cand)
                    if is_umls_eq:
                        counts["umls_cui"] += 1
                        latencies_ms["umls_cui"].append((time.perf_counter() - t0) * 1000.0)
                        continue
            except Exception as exc:
                failure_modes.append(type(exc).__name__)

            # 4. Judge / Unproven (without live LLM call in offline measurement, classify as unproven/queue)
            counts["unproven"] += 1
            latencies_ms["unproven"].append((time.perf_counter() - t0) * 1000.0)

        umls_telemetry = dict(umls.telemetry)

    mean_lat = {
        k: round(sum(v) / len(v), 3) if v else 0.0
        for k, v in latencies_ms.items()
    }

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_pairs": len(pairs),
        "order": ["exact", "committed_concept_map", "umls_cui", "judge", "unproven"],
        "counts": counts,
        "mean_latency_ms": mean_lat,
        "umls_configured": bool(api_key),
        "umls_key_source": key_source,
        "umls_telemetry": umls_telemetry,
        "failure_modes_observed": sorted(set(failure_modes)),
        "concept_map_entries_count": cmap.total_concepts,
        "concept_map_terms_count": cmap.total_terms,
        "shrinking_assessment": (
            "Committed ConceptMap cannot shrink to UMLS cache alone without losing "
            "determinism, offline reproducibility, and policy-specific attestation: "
            "UMLS CUI equivalence is lexical/ontological evidence only and cannot "
            "auto-attest Medicare policy equivalence (new equivalences must route to human queue)."
        ),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = measure_concept_vs_umls()
    print("Total pairs:", res["total_pairs"], "Counts:", res["counts"])
    print("Mean latency (ms):", res["mean_latency_ms"])
    print("UMLS configured:", res["umls_configured"], "source:", res["umls_key_source"], "telemetry:", res["umls_telemetry"])
