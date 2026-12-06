"""
Minimal Review Mechanism for ConceptMap Candidate Entries (Task 2).
Provides an auditable CLI for human clinicians to inspect pending entries,
verify policy grounding and governing-rule flags, and record ACCEPT / REJECT decisions.

Enforces strict separation:
- Agents can draft candidate entries into PENDING status.
- Only human reviewers can record approvals. Automated agents are blocked from self-approving.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
QUEUE_FILE = ROOT_DIR / "app" / "data" / "concept_map" / "draft_concept_entries.json"

FORBIDDEN_AGENT_KEYWORDS = ["agent", "llm", "antigravity", "bot", "assistant", "system", "auto"]

def load_queue(queue_path: Path | None = None):
    target = Path(queue_path) if queue_path is not None else QUEUE_FILE
    if not target.exists():
        print(f"Queue file {target} does not exist.")
        return []
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as err:
        raise ValueError(f"Malformed concept queue JSON in {target}") from err
    if not isinstance(data, list):
        raise TypeError(f"Malformed concept queue JSON in {target}: expected list")
    return data

def save_queue(items, queue_path: Path | None = None):
    target = Path(queue_path) if queue_path is not None else QUEUE_FILE
    payload = json.dumps(items, indent=2)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False,
            prefix=f".{target.name}.", suffix=".tmp",
        ) as f:
            tmp_path = Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

def list_entries(policy_id=None, status_filter=None, show_flag=None):
    items = load_queue()
    filtered = items
    if policy_id:
        filtered = [x for x in filtered if x.get("policy_id") == policy_id]
    if status_filter:
        filtered = [x for x in filtered if x.get("status") == status_filter]
    if show_flag:
        filtered = [x for x in filtered if x.get("governing_rule_check") == show_flag]

    print("\n" + "=" * 80)
    print(f"CONCEPT MAP REVIEW QUEUE: {len(filtered)} matching entries (Total in Queue: {len(items)})")
    print("=" * 80)

    for item in filtered:
        print(f"\n[Entry ID]:         {item.get('entry_id')}")
        print(f" Policy:            {item.get('policy_id')} | Criterion: {item.get('criterion_code')}")
        print(f" Canonical Name:    {item.get('canonical_name')}")
        print(f" Status:            {item.get('status')}")
        print(f" Governing Flag:    {item.get('governing_rule_check')}")
        if item.get("review_priority"):
            print(f" Review Priority:   {item.get('review_priority')}")
        if isinstance(item.get("umls_evidence"), dict):
            ev_sum = item["umls_evidence"].get("summary", {})
            print(
                f" UMLS Evidence:     {ev_sum.get('terms_confirmed', 0)}/{ev_sum.get('terms_checked', 0)} terms confirmed"
            )
        print(f" Grounding Quote:   \"{item.get('grounding_quote')}\"")
        if item.get("attested_note_phrasing"):
            print(f" Attested Phrasing: \"{item.get('attested_note_phrasing')}\"")
        print(f" Accepted Terms:    {', '.join(item.get('accepted_terms', []))}")
        print(f" Near Misses:       {', '.join(item.get('prohibited_near_misses', []))}")
        print(f" Rule Rationale:    {item.get('governing_rule_rationale')}")
        if item.get("reviewer_decision"):
            print(f" Reviewer Decision: {item.get('reviewer_decision')} by {item.get('reviewed_by')} at {item.get('reviewed_at')}")
            print(f" Reviewer Notes:    {item.get('reviewer_notes')}")
        print("-" * 80)

def record_review(entry_id, decision, reviewer, notes, overwrite=False, queue_path: Path | None = None, exit_on_error: bool = True):
    def fail(msg: str):
        print(msg)
        if exit_on_error:
            sys.exit(1)
        return False, msg

    decision_clean = decision.strip().upper()
    if decision_clean == "APPROVE":
        decision_clean = "ACCEPT"
    if decision_clean not in ["ACCEPT", "REJECT"]:
        return fail(f"Error: Decision must be 'ACCEPT' or 'REJECT', got '{decision}'")

    if not notes or not notes.strip():
        return fail("Error: Reviewer notes are required; an empty note is refused.")

    reviewer_clean = reviewer.strip().lower()
    if any(k in reviewer_clean for k in FORBIDDEN_AGENT_KEYWORDS):
        msg = (
            f"SECURITY & GOVERNANCE VIOLATION: Agent self-approval is strictly prohibited. "
            f"Reviewer '{reviewer}' appears to be an automated agent."
        )
        return fail(msg)

    items = load_queue(queue_path)
    found = False
    for item in items:
        if item.get("entry_id") == entry_id:
            found = True
            already_reviewed = item.get("status") in ("ACCEPTED", "REJECTED") or item.get("reviewer_decision") is not None
            if already_reviewed and not overwrite:
                return fail(
                    f"Error: Entry '{entry_id}' already has review status '{item.get('status')}'. "
                    "Overwriting an existing decision requires --overwrite."
                )
            if decision_clean == "ACCEPT":
                flag = str(item.get("verification_flag", "")).strip().upper()
                if flag in ("FAIL", "NO_DOCUMENT"):
                    return fail(
                        f"Error: Cannot ACCEPT entry '{entry_id}' with verification_flag='{flag}'. "
                        "FAIL and NO_DOCUMENT items cannot be approved."
                    )
            item["status"] = "ACCEPTED" if decision_clean == "ACCEPT" else "REJECTED"
            item["reviewer_decision"] = decision_clean
            item["reviewed_by"] = reviewer.strip()
            item["reviewer_notes"] = notes.strip()
            item["reviewed_at"] = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
            msg = f"Successfully recorded {decision_clean} decision for {entry_id} by {reviewer}."
            print(f"\n[+] {msg}")
            break

    if not found:
        return fail(f"Error: Entry ID '{entry_id}' not found in queue.")

    save_queue(items, queue_path)
    return True, msg

def print_summary():
    items = load_queue()
    total = len(items)
    pending = sum(1 for x in items if x.get("status") == "PENDING_HUMAN_REVIEW")
    accepted = sum(1 for x in items if x.get("status") == "ACCEPTED")
    rejected = sum(1 for x in items if x.get("status") == "REJECTED")

    pass_equiv = sum(1 for x in items if x.get("governing_rule_check") == "PASS_EQUIVALENCE")
    needs_human = sum(1 for x in items if x.get("governing_rule_check") == "NEEDS_HUMAN_JUDGMENT")
    no_grounding = sum(1 for x in items if x.get("governing_rule_check") == "REJECTED_NO_GROUNDING")

    print("\n" + "=" * 60)
    print("CONCEPT REVIEW QUEUE SUMMARY")
    print("=" * 60)
    print(f"Total Entries:                  {total}")
    print(f"  - Pending Human Review:       {pending}")
    print(f"  - Human Accepted:             {accepted}")
    print(f"  - Human Rejected:             {rejected}")
    print("\nGoverning Rule Pre-Audit Flags:")
    print(f"  - PASS_EQUIVALENCE:           {pass_equiv}")
    print(f"  - NEEDS_HUMAN_JUDGMENT:       {needs_human}")
    print(f"  - REJECTED_NO_GROUNDING:      {no_grounding}")
    print("=" * 60 + "\n")

def _classify_review_priority(entry: dict, terms_checked: int, terms_confirmed: int) -> tuple[int, str]:
    """
    Deterministic review-order rule:
    1. FIRST_QUICK_APPROVAL: ALL accepted terms UMLS-confirmed AND governing_rule_check == PASS_EQUIVALENCE.
    2. SECOND_PARTIAL_CONFIRMATION: Partial UMLS confirmation (0 < confirmed < checked) and not NEEDS_HUMAN_JUDGMENT.
    3. THIRD_CAREFUL_REVIEW: NO UMLS confirmation OR governing_rule_check == NEEDS_HUMAN_JUDGMENT.
    """
    gov = entry.get("governing_rule_check")
    if gov == "NEEDS_HUMAN_JUDGMENT" or terms_confirmed == 0:
        return 3, "THIRD_CAREFUL_REVIEW"
    if terms_checked > 0 and terms_confirmed == terms_checked and gov == "PASS_EQUIVALENCE":
        return 1, "FIRST_QUICK_APPROVAL"
    return 2, "SECOND_PARTIAL_CONFIRMATION"


def enrich_queue() -> None:
    """
    Enriches every PENDING_HUMAN_REVIEW draft entry with UMLS CUI evidence and a deterministic
    review_priority group. Adds evidence fields only; never modifies status or reviewer decisions.
    """
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))
    from app.services.umls_client import get_umls_client

    client = get_umls_client()
    if not client.is_configured:
        print("ERROR: UMLS_API_KEY is not configured (UMLSClient.is_configured is False). Stopping without modifying queue.")
        sys.exit(1)

    items = load_queue()
    terms_checked_total = 0
    distinct_cuis: set[str] = set()
    api_errors = 0
    group_counts = {
        "FIRST_QUICK_APPROVAL": 0,
        "SECOND_PARTIAL_CONFIRMATION": 0,
        "THIRD_CAREFUL_REVIEW": 0,
    }

    pending_with_rank: list[tuple[int, int, dict]] = []
    non_pending: list[dict] = []

    try:
        for idx, item in enumerate(items):
            if item.get("status") != "PENDING_HUMAN_REVIEW":
                non_pending.append(item)
                continue

            canonical = str(item.get("canonical_name") or "")
            accepted_terms = list(item.get("accepted_terms") or [])
            per_term: list[dict] = []
            confirmed_count = 0

            for term in accepted_terms:
                terms_checked_total += 1
                try:
                    eq, cui = client.are_equivalent(canonical, str(term))
                    confirmed = bool(eq and cui is not None)
                    if confirmed:
                        confirmed_count += 1
                        distinct_cuis.add(cui)
                    per_term.append({
                        "term": term,
                        "confirmed": confirmed,
                        "cui": cui if confirmed else None,
                    })
                except (OSError, ValueError, RuntimeError) as exc:
                    api_errors += 1
                    per_term.append({
                        "term": term,
                        "confirmed": False,
                        "cui": None,
                        "error": str(exc),
                    })

            checked_count = len(accepted_terms)
            rank, priority_label = _classify_review_priority(item, checked_count, confirmed_count)
            group_counts[priority_label] += 1

            item["umls_evidence"] = {
                "terms": per_term,
                "summary": {
                    "terms_checked": checked_count,
                    "terms_confirmed": confirmed_count,
                    "terms_unconfirmed": checked_count - confirmed_count,
                },
            }
            item["review_priority"] = priority_label
            pending_with_rank.append((rank, idx, item))
    finally:
        client.close()

    # Stable sort within each priority group preserving existing queue order
    pending_with_rank.sort(key=lambda t: t[0])
    sorted_items = [t[2] for t in pending_with_rank] + non_pending
    save_queue(sorted_items)

    tel = client.telemetry
    print("\n" + "=" * 72)
    print("UMLS DRAFT QUEUE ENRICHMENT COMPLETE (EVIDENCE ONLY — NO DECISIONS SET)")
    print("=" * 72)
    print("Ordering rule:")
    print("  1. FIRST_QUICK_APPROVAL: all accepted_terms UMLS-confirmed AND PASS_EQUIVALENCE")
    print("  2. SECOND_PARTIAL_CONFIRMATION: partial UMLS confirmation (not NEEDS_HUMAN_JUDGMENT)")
    print("  3. THIRD_CAREFUL_REVIEW: no UMLS confirmation OR NEEDS_HUMAN_JUDGMENT")
    print("  (Stable sort within each group preserves existing queue order.)")
    print(f"\nPending entries enriched:       {len(pending_with_rank)}")
    print(f"  - FIRST_QUICK_APPROVAL:       {group_counts['FIRST_QUICK_APPROVAL']}")
    print(f"  - SECOND_PARTIAL_CONFIRMATION:{group_counts['SECOND_PARTIAL_CONFIRMATION']}")
    print(f"  - THIRD_CAREFUL_REVIEW:       {group_counts['THIRD_CAREFUL_REVIEW']}")
    print("\nUMLS API usage:")
    print(f"  - Terms checked:              {terms_checked_total}")
    print(f"  - Distinct CUIs resolved:     {len(distinct_cuis)}")
    print(f"  - Cache hits:                 {tel.get('cache_hits', 0)}")
    print(f"  - Live API calls made:        {tel.get('api_calls', 0)}")
    print(f"  - Term errors recorded:       {api_errors}")
    print("=" * 72 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Human Review Mechanism for ConceptMap Candidate Entries")
    parser.add_argument("--list", action="store_true", help="List entries in review queue")
    parser.add_argument("--summary", action="store_true", help="Print queue summary metrics")
    parser.add_argument("--enrich", action="store_true", help="Enrich pending entries with UMLS CUI evidence and review_priority")
    parser.add_argument("--policy", type=str, help="Filter by Policy ID")
    parser.add_argument("--status", type=str, help="Filter by status (PENDING_HUMAN_REVIEW, ACCEPTED, REJECTED)")
    parser.add_argument("--flag", type=str, help="Filter by governing rule flag (PASS_EQUIVALENCE, NEEDS_HUMAN_JUDGMENT)")
    parser.add_argument("--review", type=str, help="Entry ID to review")
    parser.add_argument("--decision", type=str, choices=["ACCEPT", "REJECT", "accept", "reject"], help="Decision: ACCEPT or REJECT")
    parser.add_argument("--reviewer", type=str, help="Name or clinician ID of human reviewer (agents forbidden)")
    parser.add_argument("--notes", type=str, default="", help="Auditable clinical rationale for decision")
    parser.add_argument("--overwrite", action="store_true", help="Allow updating an existing review decision")

    args = parser.parse_args()

    if args.enrich:
        enrich_queue()
    elif args.review:
        if not args.decision or not args.reviewer:
            print("Error: --review requires both --decision and --reviewer")
            sys.exit(1)
        record_review(args.review, args.decision, args.reviewer, args.notes, overwrite=args.overwrite)
    elif args.list:
        list_entries(policy_id=args.policy, status_filter=args.status, show_flag=args.flag)
    elif args.summary:
        print_summary()
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
