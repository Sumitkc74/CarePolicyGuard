"""
v131 Retrieval-Only Ablation Runner on 84 Dev Vignettes (Policy Not Given).

Compares:
1. BM25-only
2. SapBERT-only (persisted NPZ vector store + offline SapBERT query embedding)
3. BM25 + SapBERT + RRF
4. BM25 + SapBERT + RRF + criteria-coverage rerank (PolicyShortlistService)

Reports top-1 / top-3 / top-5, per-case rank deltas, and latency, and saves
artifacts to app/data/benchmarks/rag_v131_ablation.json.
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

import app.services.hybrid_retriever as hr_module
from app.services.hybrid_retriever import HybridPolicyRetriever, validate_vector_store
from app.services.policy_shortlist_service import PolicyShortlistService

VIGNETTES_PATH = PROJECT_ROOT / "app" / "data" / "policies_extended" / "dev_vignettes_extended.json"
OUTPUT_PATH = PROJECT_ROOT / "app" / "data" / "benchmarks" / "rag_v131_ablation.json"


def _rank_policies_from_chunks(scored_chunks: list[tuple[dict[str, Any], float]]) -> list[str]:
    seen: set[str] = set()
    ranked: list[str] = []
    for doc, _ in scored_chunks:
        pid = doc["policy_id"]
        if pid not in seen:
            seen.add(pid)
            ranked.append(pid)
    return ranked


def run_ablation() -> dict[str, Any]:
    vignettes = json.loads(VIGNETTES_PATH.read_text(encoding="utf-8"))
    hr_module._STORE_LOADED = False
    retriever = HybridPolicyRetriever(use_declarative_only=False)
    store_status = validate_vector_store(expected_chunks=retriever.chunks)

    modes = ("bm25_only", "sapbert_only", "bm25_sapbert_rrf", "rrf_plus_rerank")
    summary: dict[str, Any] = {}
    per_case_ranks: dict[str, dict[str, int | None]] = {
        v.get("vignette_id", f"VIG-{i:03d}"): {} for i, v in enumerate(vignettes)
    }

    for mode in modes:
        top1 = top3 = top5 = 0
        latencies: list[float] = []
        for idx, vig in enumerate(vignettes):
            vid = vig.get("vignette_id", f"VIG-{idx:03d}")
            gold_pid = vig["policy_id"]
            narrative = vig["ehr_narrative"]

            t0 = time.perf_counter()
            if mode == "bm25_only":
                ranked_pids = _rank_policies_from_chunks(
                    retriever.bm25.search(narrative, top_k=len(retriever.chunks))
                )[:5]
            elif mode == "sapbert_only":
                ranked_pids = _rank_policies_from_chunks(
                    retriever.dense.search(narrative, retriever.chunks, top_k=len(retriever.chunks))
                )[:5]
            elif mode == "bm25_sapbert_rrf":
                ranked_pids = [r["policy_id"] for r in retriever.retrieve_hybrid(narrative, top_k=5)]
            else:
                res = PolicyShortlistService.compute_shortlist(narrative, top_k=5)
                ranked_pids = [c["policy_id"] for c in res.get("shortlist", [])]
            latencies.append((time.perf_counter() - t0) * 1000.0)

            rank = ranked_pids.index(gold_pid) + 1 if gold_pid in ranked_pids else None
            per_case_ranks[vid][mode] = rank
            if rank == 1:
                top1 += 1
            if rank is not None and rank <= 3:
                top3 += 1
            if rank is not None and rank <= 5:
                top5 += 1

        n = len(vignettes)
        summary[mode] = {
            "total": n,
            "top1": top1,
            "top1_rate": round(top1 / n, 4),
            "top3": top3,
            "top3_rate": round(top3 / n, 4),
            "top5": top5,
            "top5_rate": round(top5 / n, 4),
            "mean_latency_ms": round(sum(latencies) / n, 2),
            "p95_latency_ms": round(sorted(latencies)[int(0.95 * (n - 1))], 2),
        }

    # Per-case deltas: rrf_plus_rerank vs bm25_sapbert_rrf and vs sapbert_only
    deltas = []
    for idx, vig in enumerate(vignettes):
        vid = vig.get("vignette_id", f"VIG-{idx:03d}")
        r_bm25 = per_case_ranks[vid]["bm25_only"]
        r_sap = per_case_ranks[vid]["sapbert_only"]
        r_rrf = per_case_ranks[vid]["bm25_sapbert_rrf"]
        r_rerank = per_case_ranks[vid]["rrf_plus_rerank"]
        if len({r_bm25, r_sap, r_rrf, r_rerank}) > 1:
            deltas.append({
                "vignette_id": vid,
                "gold_policy_id": vig["policy_id"],
                "bm25_only": r_bm25,
                "sapbert_only": r_sap,
                "bm25_sapbert_rrf": r_rrf,
                "rrf_plus_rerank": r_rerank,
            })

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset": "dev_vignettes_extended.json (84 synthetic dev vignettes, policy not given)",
        "baseline_reference": {"top1": 68, "top3": 82, "total": 84},
        "store_validation": store_status,
        "modes": summary,
        "per_case_deltas_count": len(deltas),
        "per_case_deltas": deltas,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_ablation()
    print("Store validation:", res["store_validation"]["status"], "chunks:", res["store_validation"]["chunk_count"])
    for m, stats in res["modes"].items():
        print(
            f"{m:<18} | top1={stats['top1']}/84 ({stats['top1_rate']*100:.1f}%) "
            f"| top3={stats['top3']}/84 ({stats['top3_rate']*100:.1f}%) "
            f"| top5={stats['top5']}/84 ({stats['top5_rate']*100:.1f}%) "
            f"| mean={stats['mean_latency_ms']:.1f}ms"
        )
    print("Per-case deltas:", res["per_case_deltas_count"])
