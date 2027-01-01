// Pure policy-shortlist card HTML builders extracted from app.js
// (loaded before app.js; both defer, so document order is preserved).
// Callers pass escapeHtml/officialPolicyId in and assign the returned
// HTML to DOM elements. No DOM, network, or app state here.
(function (global) {
    "use strict";

    function buildNoGoverningPolicyHtml(data, escapeHtml) {
        return `
                <div class="featured-hero-card" style="border: 1px solid rgba(239, 68, 68, 0.4); background: rgba(239, 68, 68, 0.08); padding: 24px;">
                    <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 10px;">
                        <span class="med-icon icon-lg icon-red"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg></span>
                        <div>
                            <div style="font-weight: 700; color: #fca5a5; font-size: 1.1rem;">No Governing Medicare Policy Matches Note</div>
                            <div style="color: #94a3b8; font-size: 0.85rem;">No policy was returned on the shortlist.</div>
                        </div>
                    </div>
                    <p style="color: #cbd5e1; font-size: 0.88rem; line-height: 1.5; margin-bottom: 12px;">
                        ${escapeHtml(data.message || "Review the clinical note and try the policy search again.")}
                    </p>
                </div>
            `;
    }

    function buildFeaturedPolicyCardHtml(state, helpers) {
        const featuredCand = state.featuredCand;
        const activeId = state.activeId;
        const margin = state.margin;
        const escapeHtml = helpers.escapeHtml;
        const officialPolicyId = helpers.officialPolicyId;

        const isPreselected = (featuredCand.policy_id === state.preselectedPolicyId);
        const scorePct = (featuredCand.unified_score != null) ? Math.round(featuredCand.unified_score * 100) : null;
        const covPct = Math.round((featuredCand.coverage_ratio || 0) * 100);

        const preselectBadge = isPreselected
            ? `<span class="badge-best-featured" style="background: rgba(16, 185, 129, 0.2); border: 1px solid #10b981; color: #34d399;"><svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg> PRE-SELECTED (${margin != null ? `MARGIN ${margin.toFixed(2)} &ge; 0.08` : "MARGIN NOT MEASURED"})</span>`
            : (state.status === "SELECTION_REQUIRED" && !state.userSelectedPolicyId)
                ? `<span class="badge-featured-status deferred" style="background: rgba(245, 158, 11, 0.2); border: 1px solid #f59e0b; color: #fbbf24;">SELECTION REQUIRED</span>`
                : `<span class="badge-custom-selected"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> CLINICIAN SELECTED</span>`;

        const activePill = (activeId === featuredCand.policy_id)
            ? `<span class="featured-active-pill"><svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> ACTIVE POLICY</span>`
            : `<button type="button" class="btn-subtle-doc" style="background: #0284c7; color: white;" onclick="selectPolicyFromShortlist('${featuredCand.policy_id}')">Select policy</button>`;

        const phraseChips = (featuredCand.matching_phrases && featuredCand.matching_phrases.length > 0)
            ? `<div style="display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0;">
            ${featuredCand.matching_phrases.slice(0, 4).map(p => `<span style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 4px; padding: 2px 8px; font-size: 0.75rem; color: #38bdf8;">&ldquo;${escapeHtml(p)}&rdquo;</span>`).join("")}
          </div>`
            : "";

        return `
            <div class="featured-hero-card ${activeId === featuredCand.policy_id ? 'selected-active' : ''}">
                <div class="featured-top-row">
                    <div class="featured-meta-group">
                        <span class="featured-code">#${featuredCand.rank} ${officialPolicyId(featuredCand.policy_id)}</span>
                        <span class="featured-dot">&bull;</span>
                        <span class="featured-category">${featuredCand.category || 'Medicare Part B'}</span>
                    </div>
                    <div class="featured-badges">
                        ${preselectBadge}
                        <span class="badge-featured-status approved">Score: ${scorePct != null ? scorePct + "%" : "Not measured"}</span>
                    </div>
                </div>
                <div class="featured-title">${featuredCand.policy_title}</div>
                ${phraseChips}
                <div class="featured-bottom-row">
                    <div class="featured-criteria-count">
                        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
                        <span>${featuredCand.supported_criteria_count ?? featuredCand.met_criteria}/${featuredCand.total_criteria_count ?? featuredCand.total_criteria} Criteria Supported (${covPct}%)</span>
                    </div>
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <button type="button" class="btn-subtle-doc" onclick="openPolicyDocumentModal('${featuredCand.policy_id}')">Read Policy Document</button>
                        ${activePill}
                    </div>
                </div>
            </div>
        `;
    }

    function buildMiniPolicyCardHtml(cand, isCandActive, helpers) {
        const escapeHtml = helpers.escapeHtml;
        const officialPolicyId = helpers.officialPolicyId;
        const cPct = (cand.unified_score != null) ? Math.round(cand.unified_score * 100) : null;
        const cov = Math.round((cand.coverage_ratio || 0) * 100);

        const phrases = (cand.matching_phrases && cand.matching_phrases.length > 0)
            ? `<div style="display: flex; flex-wrap: wrap; gap: 4px; margin: 6px 0;">
                    ${cand.matching_phrases.slice(0, 2).map(p => `<span style="font-size: 0.7rem; background: rgba(148, 163, 184, 0.1); border: 1px solid rgba(148, 163, 184, 0.2); border-radius: 3px; padding: 1px 5px; color: #94a3b8;">&ldquo;${escapeHtml(p)}&rdquo;</span>`).join("")}
                  </div>`
            : "";

        return `
                <div class="mini-top-row">
                    <div style="display: flex; align-items: center; gap: 6px;">
                        <span class="mini-rank-pill">#${cand.rank}</span>
                        <span class="mini-code">${officialPolicyId(cand.policy_id)}</span>
                    </div>
                    <span class="mini-status approved">${cPct != null ? cPct + "%" : "Not measured"}</span>
                </div>
                <div class="mini-title" title="${cand.policy_title}">${cand.policy_title}</div>
                ${phrases}
                <div class="mini-footer">
                    <span class="mini-crit-count">${cand.supported_criteria_count ?? cand.met_criteria}/${cand.total_criteria_count ?? cand.total_criteria} Supported (${cov}%)</span>
                    <span class="mini-select-btn">${isCandActive ? "Selected" : "Select policy &uarr;"}</span>
                </div>
            `;
    }

    const api = { buildNoGoverningPolicyHtml, buildFeaturedPolicyCardHtml, buildMiniPolicyCardHtml };
    global.CarePolicyGuardShortlist = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
