// Pure batch roster builders extracted from app.js (loaded before app.js;
// both defer, so document order is preserved). Callers pass helpers in and
// assign the returned rows/CSV to the DOM or a download. No DOM, network,
// or app state here; row HTML is byte-identical to the previous inline code.
(function (global) {
    "use strict";

    function buildBatchRosterCsv(roster, results, helpers) {
    const headers = ["Index", "Patient ID", "Patient Name", "Demographics", "Policy ID", "CPT/HCPCS", "Procedure Description", "Coverage Evaluation Outcome", "Evidence Sufficiency", "Safety Gate", "Clinical Summary"];

    const rows = roster.map((item, idx) => {
        let decision = "PENDING";
        let conf = "--";
        let gate = "--";

        if (results && results[idx]) {
            const res = results[idx];
            decision = (res.decision || "PENDING").toUpperCase();
            conf = `${Math.round((res.sufficiency_score ?? res.raw_confidence ?? 0) * 100)}%`;
            gate = res.abstention_status ? "Triggered (tau < 0.858)" : "Passed (tau >= 0.858)";
        }

        const cleanSummary = (item.clinical_narrative || "").replace(/\s+/g, " ").replace(/"/g, '""');
        const pName = (item.patient_name || "").replace(/"/g, '""');
        const demo = (item.demographics || "").replace(/"/g, '""');
        const procName = (item.procedure_name || helpers.getProcedureDescription(item.requested_procedure_code)).replace(/"/g, '""');

        return [
            idx + 1,
            `"${item.patient_id}"`,
            `"${pName}"`,
            `"${demo}"`,
            `"${helpers.officialPolicyId(item.policy_id)}"`,
            `"${item.requested_procedure_code || ''}"`,
            `"${procName}"`,
            `"${decision}"`,
            `"${conf}"`,
            `"${gate}"`,
            `"${cleanSummary}"`
        ].join(",");
    });

    const csvContent = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows].join("\n");
        return csvContent;
    }

    function buildBatchPendingRows(roster, helpers) {
        const rows = [];
    roster.forEach((item, idx) => {

        const snippet = item.clinical_narrative.length > 95
            ? item.clinical_narrative.substring(0, 95) + "..."
            : item.clinical_narrative;
        const specialty = helpers.getPolicySpecialty(item.policy_id);
        const procName = item.procedure_name || helpers.getProcedureDescription(item.requested_procedure_code);

        rows.push({ decision: "PENDING", html: `
            <td><strong style="color:var(--text-muted);">#${idx + 1}</strong></td>
            <td>
                <div class="patient-chip" style="gap:10px;">
                    <span class="patient-avatar-mini">PT</span>
                    <div style="display:flex; flex-direction:column; line-height:1.2;">
                        <span style="font-weight:600; color:var(--text-primary); font-size:0.85rem;">${helpers.escapeHtml(item.patient_id)}</span>
                        ${item.patient_name ? `<span style="font-size:0.75rem; color:var(--text-muted);">${helpers.escapeHtml(item.patient_name)}${item.demographics ? ` &bull; ${helpers.escapeHtml(item.demographics)}` : ''}</span>` : ''}
                    </div>
                </div>
            </td>
            <td>
                <div class="policy-tag-badge">
                    <span class="policy-code-pill">${helpers.escapeHtml(helpers.officialPolicyId(item.policy_id))}</span>
                    <span class="policy-specialty-sub">${helpers.escapeHtml(specialty)}</span>
                </div>
            </td>
            <td>
                <div style="display:flex; flex-direction:column; line-height:1.2; gap:3px;">
                    <span class="procedure-cpt-pill">${helpers.escapeHtml(item.requested_procedure_code || 'N/A')}</span>
                    <span style="font-size:0.72rem; color:var(--text-muted); max-width:160px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${helpers.escapeHtml(procName)}</span>
                </div>
            </td>
            <td><div class="clinical-snippet-box">${helpers.escapeHtml(snippet)}</div></td>
            <td>
                <span class="decision-pill pending">
                    <span class="decision-dot"></span>
                    Pending Run
                </span>
            </td>
            <td><span style="color:var(--text-muted);font-size:0.75rem;">--</span></td>
            <td><span style="color:var(--text-muted);font-size:0.75rem;">--</span></td>
            <td class="batch-action-col" style="text-align: right;">
                <button type="button" class="btn-batch-action" onclick="inspectBatchItemNote(${idx})">
                    <span>Inspect Note</span>
                    <span style="font-size:0.8rem;">&rarr;</span>
                </button>
            </td>
        ` });
    });
        return rows;
    }

    function buildBatchResultRows(results, roster, helpers) {
        const rows = [];
    let approvedCount = 0;
    let deniedCount = 0;
    let deferredCount = 0;

    results.forEach((item) => {
        const decisionNorm = (item.decision || "PENDING").toUpperCase();

        if (decisionNorm === "APPROVED") approvedCount++;
        else if (decisionNorm === "DENIED") deniedCount++;
        else deferredCount++;

        const snippet = item.adjudication.sanitized_ehr_text.length > 95
            ? item.adjudication.sanitized_ehr_text.substring(0, 95) + "..."
            : item.adjudication.sanitized_ehr_text;

        const specialty = helpers.getPolicySpecialty(item.policy_id);
        const cptCode = item.adjudication.cpt_codes && item.adjudication.cpt_codes.length > 0
            ? item.adjudication.cpt_codes[0]
            : (item.requested_procedure_code || 'N/A');

        let decisionBadge = "";
        if (decisionNorm === "APPROVED") {
            decisionBadge = `
                <span class="decision-pill approved">
                    <span class="decision-dot"></span>
                    ${helpers.decisionLabel("APPROVED")}
                </span>
            `;
        } else if (decisionNorm === "DENIED") {
            decisionBadge = `
                <span class="decision-pill denied">
                    <span class="decision-dot"></span>
                    ${helpers.decisionLabel("DENIED")}
                </span>
            `;
        } else {
            decisionBadge = `
                <span class="decision-pill deferred">
                    <span class="decision-dot"></span>
                    ${helpers.decisionLabel("DEFERRED_TO_HUMAN")}
                </span>
            `;
        }

        let gateBadge = "";
        if (item.abstention_status) {
            gateBadge = `
                <span class="safety-gate-pill gate-triggered">
                    <span class="decision-dot"></span>
                    Triggered (&tau; &lt; 0.858)
                </span>
            `;
        } else {
            gateBadge = `
                <span class="safety-gate-pill gate-pass">
                    <span class="decision-dot"></span>
                    Passed (&ge; 0.858)
                </span>
            `;
        }

        const confPct = Math.round((item.sufficiency_score ?? item.raw_confidence ?? 0) * 100);
        const confClass = confPct >= 85 ? "high" : (confPct >= 65 ? "medium" : "low");
        const patientName = (roster[item.index - 1] && roster[item.index - 1].patient_name) || "";
        const demographics = (roster[item.index - 1] && roster[item.index - 1].demographics) || "";
        const procName = (roster[item.index - 1] && roster[item.index - 1].procedure_name) || helpers.getProcedureDescription(cptCode);

        rows.push({ decision: decisionNorm, html: `
            <td><strong style="color:var(--text-muted);">#${item.index}</strong></td>
            <td>
                <div class="patient-chip" style="gap:10px;">
                    <span class="patient-avatar-mini">PT</span>
                    <div style="display:flex; flex-direction:column; line-height:1.2;">
                        <span style="font-weight:600; color:var(--text-primary); font-size:0.85rem;">${helpers.escapeHtml(item.patient_id_masked)}</span>
                        ${patientName ? `<span style="font-size:0.75rem; color:var(--text-muted);">${helpers.escapeHtml(patientName)}${demographics ? ` &bull; ${helpers.escapeHtml(demographics)}` : ''}</span>` : ''}
                    </div>
                </div>
            </td>
            <td>
                <div class="policy-tag-badge">
                    <span class="policy-code-pill">${helpers.escapeHtml(helpers.officialPolicyId(item.policy_id))}</span>
                    <span class="policy-specialty-sub">${helpers.escapeHtml(specialty)}</span>
                </div>
            </td>
            <td>
                <div style="display:flex; flex-direction:column; line-height:1.2; gap:3px;">
                    <span class="procedure-cpt-pill">${helpers.escapeHtml(cptCode)}</span>
                    <span style="font-size:0.72rem; color:var(--text-muted); max-width:160px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${helpers.escapeHtml(procName)}</span>
                </div>
            </td>
            <td><div class="clinical-snippet-box">${helpers.escapeHtml(snippet)}</div></td>
            <td>${decisionBadge}</td>
            <td>
                <div class="conf-meter-wrapper">
                    <div class="conf-meter-label">
                        <span>Confidence</span>
                        <span>${confPct}%</span>
                    </div>
                    <div class="conf-bar-bg">
                        <div class="conf-bar-fill ${confClass}" style="width: ${confPct}%;"></div>
                    </div>
                </div>
            </td>
            <td>${gateBadge}</td>
            <td class="batch-action-col" style="text-align: right;">
                <button type="button" class="btn-batch-action" onclick="viewBatchItemInWizard(${item.index - 1})">
                    <span>Open Case</span>
                    <span style="font-size:0.8rem;">&rarr;</span>
                </button>
            </td>
        ` });
    });
        return { rows: rows, counts: { approved: approvedCount, denied: deniedCount, deferred: deferredCount } };
    }

    const api = { buildBatchRosterCsv, buildBatchPendingRows, buildBatchResultRows };
    global.CarePolicyGuardBatch = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
