// Small pure helpers extracted from app.js (loaded before app.js; both defer,
// so document order is preserved). No DOM, network, or app state here: callers
// pass the cached /api/v1/policies list and any explicit backend metadata in.
(function (global) {
    "use strict";

    // Official CMS id comes only from backend metadata (official_cms_id on the
    // policy object, or an explicit value a caller already received). When the
    // backend has no official id for a policy, show the internal id labelled
    // as such instead of inventing an official-looking one.
    function officialPolicyIdFrom(policyId, policies, explicitOfficialId) {
        if (explicitOfficialId) return String(explicitOfficialId);
        if (!policyId) return "";
        const list = Array.isArray(policies) ? policies : [];
        const match = list.find(p => p && p.policy_id === policyId);
        if (match && match.official_cms_id) return String(match.official_cms_id);
        return `Internal ID: ${policyId}`;
    }

    // Official policy link only when backend metadata carries a URL; never
    // construct a CMS URL from an id. Only http(s) URLs are accepted.
    function policyOfficialUrl(policy) {
        if (!policy) return null;
        const raw = policy.official_source_url || policy.official_url || policy.cms_url || policy.source_url
            || policy.policy_url || policy.url || null;
        if (!raw) return null;
        try {
            const parsed = new URL(String(raw));
            return (parsed.protocol === "https:" || parsed.protocol === "http:")
                ? parsed.href : null;
        } catch (e) {
            return null;
        }
    }

    // Score margin = top candidate score minus runner-up score, computed from
    // the candidates themselves. Returns null (not measured) when fewer than
    // two candidates carry a finite score; never substitutes a constant.
    function computeScoreMargin(candidates) {
        const scores = (Array.isArray(candidates) ? candidates : [])
            .map(c => {
                if (!c) return null;
                const v = c.reranked_score ?? c.unified_score
                    ?? c.calibrated_confidence ?? c.sufficiency_score ?? null;
                return (typeof v === "number" && Number.isFinite(v)) ? v : null;
            })
            .filter(v => v !== null)
            .sort((a, b) => b - a);
        if (scores.length < 2) return null;
        return scores[0] - scores[1];
    }

    // One display label per decision value, used across batch, case history,
    // and toasts so the same outcome is not named three different ways.
    function decisionLabel(decision) {
        const d = String(decision || "").toUpperCase();
        if (d === "APPROVED") return "Criteria satisfied";
        if (d === "DENIED" || d === "NOT_COVERED") return "Criteria unmet";
        if (d === "DEFERRED_TO_HUMAN" || d === "DEFERRED") return "Clinician deferral";
        if (d === "PENDING") return "Pending";
        return decision ? String(decision) : "Not measured";
    }

    function policyType(p) {
        const id = String((p && (p.official_cms_id || p.policy_id)) || "").toUpperCase();
        if (id.startsWith("NCD")) return "NCD";
        if (id.startsWith("LCD")) return "LCD";
        return "";
    }

    const api = { officialPolicyIdFrom, policyOfficialUrl, computeScoreMargin, decisionLabel, policyType };
    global.CarePolicyGuardPolicyIds = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
