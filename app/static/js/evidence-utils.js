// Pure evidence/clause helpers extracted from app.js (loaded before app.js).
// No DOM, network, or app state here: callers pass the original note text and
// the clause-kind info table in.
(function (global) {
    "use strict";

    const CLAUSE_KIND_INFO = {
        definition: { kind: "definition", label: "Definition clause",
            note: "Defines terms only. A definition does not by itself prove the coverage requirement or any threshold was met — check the note passage against the requirement." },
        threshold: { kind: "threshold", label: "Threshold clause",
            note: "Sets a numeric threshold. The note passage must show a value meeting this threshold; mentioning the condition or its definition alone is insufficient evidence." },
        requirement: { kind: "requirement", label: "Coverage requirement clause",
            note: "States a coverage requirement (not a definition). The note passage must document this requirement itself." },
    };

    function classifyPolicyClause(clause, crit) {
        const backendKind = (clause && clause.clause_type) || (crit && crit.clause_type) || null;
        if (backendKind && CLAUSE_KIND_INFO[backendKind]) {
            return CLAUSE_KIND_INFO[backendKind];
        }
        const section = String((clause && clause.source_section) || (crit && crit.source_section) || "");
        const text = [
            section,
            (clause && clause.source_text_excerpt) || (crit && crit.source_text_excerpt) || "",
            (clause && clause.description) || (crit && crit.description) || "",
            (clause && clause.clinical_intent) || "",
        ].join(" ");
        const thresholdValue = clause && clause.threshold != null ? clause.threshold
            : crit && crit.threshold != null ? crit.threshold : null;
        if (/definition|glossary/i.test(section) || /\b(is defined as|defined as|definition of|means)\b/i.test(text)) {
            return CLAUSE_KIND_INFO.definition;
        }
        if (thresholdValue != null || /\b(threshold|at least|no more than|greater than|less than|exceeds?|minimum of|maximum of)\b[^.]{0,40}\d/i.test(text)
            || /(?:>=|<=|≥|≤|>|<)\s*\d/.test(text)) {
            return CLAUSE_KIND_INFO.threshold;
        }
        return CLAUSE_KIND_INFO.requirement;
    }

    // Evidence provenance: normalized structured-JSON lines must not be shown
    // as verbatim original quotations. Backend spans carry an authoritative
    // provenance field ("original" | "normalized_json") and it wins; the
    // flattened-line pattern and offset checks below are only a fallback for
    // older stored records without the field.
    function evidenceProvenance(span, originalNote) {
        const s = span || {};
        const text = String(s.source_text || s.text || s.quote || s.exact_quote || s.span_text || "");
        const explicit = String(s.provenance || s.source_kind || "").toLowerCase();
        if (s.is_normalized === true || /normali[sz]ed|structured/.test(explicit)) {
            return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
        }
        if (/original|verbatim/.test(explicit)) {
            return { kind: "original", label: "Original note quotation" };
        }
        if (/structured value:/i.test(text)
            || /^-\s+.+:\s+.+\s\([A-Za-z0-9]+(?:[._][A-Za-z0-9]+)+\)$/.test(text.trim())) {
            return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
        }
        const orig = String(originalNote || "").trim();
        if (orig && text && orig.includes(text)) {
            return { kind: "original", label: "Original note quotation" };
        }
        const looksStructured = /^\s*[\[{]/.test(orig) || /doc_facts/.test(orig);
        if (orig && looksStructured && typeof s.start_char === "number" && s.start_char >= orig.length) {
            return { kind: "normalized", label: "Normalized from structured JSON (not a verbatim original quotation)" };
        }
        return { kind: "unknown", label: "Note evidence (provenance not recorded)" };
    }

    function insufficientEvidenceText(crit) {
        return "Insufficient evidence: no verified note passage was found for this criterion. "
            + "That does not prove the requirement is unmet — add the missing documentation or send the case to human review.";
    }

    const api = { CLAUSE_KIND_INFO, classifyPolicyClause, evidenceProvenance, insufficientEvidenceText };
    global.CarePolicyGuardEvidence = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
