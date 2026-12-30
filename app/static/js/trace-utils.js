// Pure evidence/trace HTML builders extracted from app.js (loaded before
// app.js; both defer, so document order is preserved). No DOM, network, or
// app state here: callers pass escapeHtml / classifyPolicyClause /
// evidenceProvenance in, so the markup is byte-identical to the inline
// versions it replaced.
(function (global) {
    "use strict";

    function evidenceProvenanceHtml(span, evidenceProvenance) {
        const prov = evidenceProvenance(span);
        const color = prov.kind === "normalized" ? "#fbbf24" : prov.kind === "original" ? "#34d399" : "#94a3b8";
        return `<span style="color: ${color}; font-weight: 600;">${prov.label}</span>`;
    }

    function renderPolicyClauseHtml(clause, crit, escapeHtml, classifyPolicyClause) {
        const excerpt = (clause && clause.source_text_excerpt) || (crit && crit.source_text_excerpt) || null;
        const section = (clause && clause.source_section) || (crit && crit.source_section) || "Policy Criteria";
        const traceStatus = (clause && clause.source_traceability_status) || (crit && crit.source_traceability_status) || null;
        const isVerified = traceStatus === "VERIFIED_FROM_MCD";
        const statusBadge = isVerified
            ? `<span style="color: #34d399; font-weight: 600;">VERIFIED_FROM_MCD</span>`
            : `<span style="color: #fbbf24; font-weight: 600;">Clause not independently verified${traceStatus ? ` (${escapeHtml(traceStatus)})` : ""}</span>`;
        const excerptHtml = excerpt
            ? `&ldquo;${escapeHtml(excerpt)}&rdquo;`
            : `<span style="color: #94a3b8;">No verbatim policy excerpt available.</span>`;
        const clauseKind = classifyPolicyClause(clause, crit);
        const kindColor = clauseKind.kind === "definition" ? "#fbbf24" : clauseKind.kind === "threshold" ? "#38bdf8" : "#93c5fd";
        return `
            <div class="policy-clause-box" style="margin-top: 8px; padding: 8px 10px; background: rgba(30, 41, 59, 0.65); border: 1px solid rgba(148, 163, 184, 0.25); border-radius: 6px; font-size: 0.78rem; line-height: 1.4;">
                <div style="display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 4px;">
                    <strong style="color: #93c5fd;">Policy Clause (${escapeHtml(section)}):</strong>
                    <span style="color: ${kindColor}; font-weight: 600;">${clauseKind.label}</span>
                    <span>${statusBadge}</span>
                </div>
                <div style="color: #e2e8f0;">${excerptHtml}</div>
                <div style="color: #94a3b8; margin-top: 4px;">${clauseKind.note}</div>
            </div>
        `;
    }

    function renderCriterionTraceHtml(tr, fallbackStatus, escapeHtml) {
        if (!tr) return "";
        const ep = tr.evaluator_proposal || {};
        const vf = tr.verifier_finding || {};
        const res = tr.resolution || {};
        const coords = Array.isArray(ep.span_coordinates) && ep.span_coordinates.length > 0
            ? ep.span_coordinates.map(sc => Array.isArray(sc) ? `${sc[0]}\u2013${sc[1]}` : `${sc.start_char}\u2013${sc.end_char}`).join(", ")
            : "None";
        const quoteText = ep.proposed_evidence_quote || "No supporting evidence documented in EHR narrative.";
        const concededBadge = res.resolution_type === "CONCEDED"
            ? `<span style="color: #f43f5e; margin-left: 6px;">[Conceded: ${escapeHtml(tr.criterion_code || "")}]</span>`
            : "";
        return `
            <div class="agent-trace-box" style="margin-top: 10px; padding: 10px; background: rgba(15, 23, 42, 0.8); border: 1px solid rgba(56, 189, 248, 0.2); border-radius: 6px; font-size: 0.78rem;">
                <details style="cursor: pointer;">
                    <summary style="font-weight: 600; color: #38bdf8; outline: none;">
                        Agent Trace &bull; Evaluator &rarr; Verifier &rarr; Resolution
                    </summary>
                    <div style="margin-top: 8px; display: flex; flex-direction: column; gap: 6px; line-height: 1.4;">
                        <div>
                            <strong style="color: #6ee7b7;">1. Evaluator Proposal:</strong>
                            <span style="color: #cbd5e1;">Quote: &ldquo;${escapeHtml(quoteText)}&rdquo;</span>
                            <span style="color: #94a3b8; font-size: 0.72rem;">(Chars ${escapeHtml(coords)} &bull; Gate A: ${escapeHtml(ep.gate_a_status || "NOT_CHECKED")})</span>
                        </div>
                        <div>
                            <strong style="color: #f59e0b;">2. Verifier Audit:</strong>
                            <span style="color: #cbd5e1;">Action: ${escapeHtml(vf.action || "NONE")} &bull; Objection: ${escapeHtml(vf.objection_type || "NONE")}</span>
                            ${vf.counter_evidence_quote ? `<div style="color: #cbd5e1;">Counter: &ldquo;${escapeHtml(vf.counter_evidence_quote)}&rdquo;</div>` : ""}
                            <span style="color: #94a3b8; font-size: 0.72rem;">(Gate C: ${escapeHtml(vf.gate_c_concept_scope || "NOT_CHECKED")} &bull; Judge Verdict: ${escapeHtml(vf.judge_in_loop_verdict || "SKIPPED")})</span>
                        </div>
                        <div>
                            <strong style="color: #38bdf8;">3. Resolution:</strong>
                            <span style="color: #cbd5e1;">Final: ${escapeHtml(res.final_status || fallbackStatus || "")} (${escapeHtml(res.resolution_type || "UNCONTESTED")})</span>
                            ${concededBadge}
                            ${res.defense_quote ? `<div style="color: #cbd5e1;">Defense: &ldquo;${escapeHtml(res.defense_quote)}&rdquo;</div>` : ""}
                        </div>
                    </div>
                </details>
            </div>
        `;
    }

    var api = { evidenceProvenanceHtml: evidenceProvenanceHtml,
        renderPolicyClauseHtml: renderPolicyClauseHtml,
        renderCriterionTraceHtml: renderCriterionTraceHtml };
    global.CarePolicyGuardTrace = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
