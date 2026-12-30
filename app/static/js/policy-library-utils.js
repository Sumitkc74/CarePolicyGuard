// Pure Policy Library filter/sort helpers extracted from app.js (loaded before app.js).
(function (global) {
    "use strict";
    function filterPolicies(all, opts, helpers) {
        opts = opts || {}; helpers = helpers || {};
        var needle = String(opts.needle || "").trim().toLowerCase();
        var officialId = helpers.officialPolicyId || function (id) { return id || ""; };
        var policyType = helpers.policyType || function () { return ""; };
        return (Array.isArray(all) ? all : []).filter(function (p) {
            return (!needle || [p.policy_id, p.official_cms_id, officialId(p.policy_id), p.title, p.category, p.jurisdiction].join(" ").toLowerCase().includes(needle)) &&
                (!opts.type || policyType(p) === opts.type) &&
                (!opts.category || p.category === opts.category) &&
                (!opts.jurisdiction || p.jurisdiction === opts.jurisdiction);
        });
    }
    function sortPolicies(rows, sort, helpers) {
        helpers = helpers || {};
        var officialId = helpers.officialPolicyId || function (id) { return id || ""; };
        return rows.sort(function (a, b) {
            return sort === "official"
                ? String(officialId(a.policy_id)).localeCompare(String(officialId(b.policy_id)))
                : sort === "effective"
                    ? String(b.effective_date || "").localeCompare(String(a.effective_date || ""))
                    : String(a.title || "").localeCompare(String(b.title || ""));
        });
    }
    var api = { filterPolicies: filterPolicies, sortPolicies: sortPolicies };
    global.CarePolicyGuardPolicyLibrary = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
