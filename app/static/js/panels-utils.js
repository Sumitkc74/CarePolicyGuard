// Pure billing-compliance / timeline panel section builders extracted from
// app.js (loaded before app.js; both defer, so document order is preserved).
// Callers pass their text-escaping function in and assign the returned
// sections to DOM elements. No DOM, network, or app state here. A null
// return means the panel stays hidden, exactly as before.
(function (global) {
    "use strict";

    function buildBillingPanelSections(data, escapeHtml) {
        const billing = data.billing_validation;
        if (!billing) return null;

        const codeListHtml = (codes, emptyText) => {
            if (codes && codes.length > 0) {
                return codes.map(c => `
                <div class="code-entry ${c.status === 'COVERED' ? 'code-covered' : (c.status ? 'code-uncovered' : '')}">
                    <strong>${escapeHtml(c.code)}</strong> &ndash; ${escapeHtml(c.description)}
                    <span class="code-status-tag ${c.status === 'COVERED' ? 'tag-covered' : 'tag-uncovered'}">${escapeHtml(c.status || 'Unknown')}</span>
                </div>
            `).join("");
            }
            return `<span class="text-muted">${emptyText}</span>`;
        };

        let carcHtml = "";
        const allCodes = [...(data.carc_codes || billing.carc_codes || []), ...(data.rarc_codes || billing.rarc_codes || [])];
        if (allCodes.length > 0) {
            carcHtml = allCodes.map(c => `
                <span class="carc-badge ${c.code.includes('CARC 0') || c.code.includes('MA01') ? 'carc-ok' : 'carc-warn'}" title="${escapeHtml(c.description)}">
                    ${escapeHtml(c.code)}
                </span>
            `).join("");
        }

        return {
            badgeClass: billing.is_billing_compliant === true
                ? "billing-status-badge badge-green"
                : (billing.is_billing_compliant === false ? "billing-status-badge badge-red" : "billing-status-badge"),
            badgeText: billing.is_billing_compliant === true
                ? "Codes Compliant (ANSI X12 PAS)"
                : (billing.is_billing_compliant === false ? "Billing Code Warning" : "Billing status unknown - not checked"),
            cptHtml: codeListHtml(billing.detected_cpt_codes, "No procedure code detected"),
            icdHtml: codeListHtml(billing.detected_icd10_codes, "No diagnosis code detected"),
            advisory: billing.billing_advisory || "",
            carcHtml: carcHtml
        };
    }

    function buildTimelinePanelSections(data, escapeHtml) {
        const timeline = data.timeline_analysis;
        if (!timeline || !timeline.milestones || timeline.milestones.length === 0) {
            return null;
        }

        const milestonesHtml = timeline.milestones.map(m => {
            const isOk = m.status === "SATISFIED";
            const isUnknown = !m.status || m.status === "UNKNOWN";
            return `
                <div class="timeline-milestone-card ${isOk ? 'milestone-ok' : (isUnknown ? '' : 'milestone-unmet')}">
                    <div class="milestone-top-row">
                        <span class="milestone-label">${escapeHtml(m.event_label)}</span>
                        <span class="milestone-badge ${isOk ? 'badge-met' : 'badge-unmet'}">
                            ${isOk ? 'Satisfied (' + m.elapsed_days + 'd &ge; ' + m.required_days + 'd)' : (isUnknown ? 'Unknown - date not recorded' : 'Deficit: ' + m.deficit_days + ' days remaining')}
                        </span>
                    </div>
                    <div class="milestone-calc-row">
                        <span>Event Date: <strong>${escapeHtml(m.event_date)}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Evaluation Date: <strong>${escapeHtml(m.evaluation_date)}</strong></span>
                        <span class="meta-sep">&bull;</span>
                        <span>Elapsed: <strong>${m.elapsed_days} days</strong> (Medicare Mandate: &ge; ${m.required_days} days)</span>
                    </div>
                    <div class="milestone-advisory">${escapeHtml(m.advisory)}</div>
                    <div class="milestone-citation">${escapeHtml(m.citation)}</div>
                </div>
            `;
        }).join("");

        return {
            badgeClass: timeline.all_waiting_periods_satisfied
                ? "timeline-status-badge badge-green"
                : "timeline-status-badge badge-red",
            badgeText: timeline.all_waiting_periods_satisfied === true
                ? "All Waiting Periods Satisfied"
                : (timeline.all_waiting_periods_satisfied === false ? "Statutory Waiting Period Deficit" : "Waiting periods unknown - not checked"),
            milestonesHtml: milestonesHtml
        };
    }

    const api = { buildBillingPanelSections, buildTimelinePanelSections };
    global.CarePolicyGuardPanels = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
