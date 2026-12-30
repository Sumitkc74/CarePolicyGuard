// Pure benchmark-report render helpers extracted from app.js (loaded before
// app.js; both defer, so document order is preserved). Callers pass their
// text-escaping function in. No DOM, network, or app state here.
(function (global) {
    "use strict";

    function benchmarkStats(items, text) {
        return '<div class="bench-stat-grid">' + items.map(([label, value, detail]) =>
            '<div class="bench-surface bench-stat"><span>' + text(label) + '</span><strong>' +
            text(value) + '</strong>' + (detail ? '<small>' + text(detail) + '</small>' : '') + '</div>'
        ).join("") + '</div>';
    }

    function benchmarkFields(items, text) {
        return '<dl class="bench-fields">' + items.map(([label, value]) =>
            '<div><dt>' + text(label) + '</dt><dd>' + text(value) + '</dd></div>'
        ).join("") + '</dl>';
    }

    function benchmarkDecisionBadge(decision, text) {
        const badges = {
            APPROVED: ["met", "Approved"],
            DENIED: ["not-met", "Denied"],
            DEFERRED_TO_HUMAN: ["insufficient", "Deferred"]
        };
        if (!badges[decision]) return text(decision);
        const [style, label] = badges[decision];
        return '<span class="badge-status ' + style + '">' + label + '</span>';
    }

    const api = { benchmarkStats, benchmarkFields, benchmarkDecisionBadge };
    global.CarePolicyGuardBenchmark = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
