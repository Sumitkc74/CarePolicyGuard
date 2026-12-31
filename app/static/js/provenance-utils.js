// Pure legacy-provenance badge helpers extracted from app.js (loaded before app.js).
// Labels come from the backend (app/core/legacy_provenance.py); the UI only
// presents them, it never reclassifies stored values.
(function (global) {
    "use strict";
    var INFO = {
        legacy_default_suspect: {
            text: "Legacy default?",
            className: "badge-status insufficient",
            title: "Stored value equals an old invented default and differs from the catalog record, so it may not be a recorded value. It is labelled, not rewritten."
        },
        indistinguishable_legacy_or_recorded: {
            text: "Legacy or recorded",
            className: "badge-status insufficient",
            title: "Stored value equals both an old invented default and the catalog record, so the two cannot be told apart."
        },
        stored_differs_from_catalog: {
            text: "Differs from catalog",
            className: "badge-status insufficient",
            title: "Stored value differs from the value recorded in the current catalog."
        },
        stored_unverified_no_catalog: {
            text: "Unverified (no catalog)",
            className: "badge-status insufficient",
            title: "No catalog record exists to verify this stored value against."
        },
        not_recorded: {
            text: "Not recorded",
            className: "badge-status insufficient",
            title: "No value was recorded; nothing is substituted."
        }
    };
    function provenanceBadgeInfo(label) {
        // recorded_matches_catalog and unknown/absent labels need no badge:
        // the value is verified, or provenance was not supplied by the server.
        return INFO[label] || null;
    }
    function provenanceBadgeHtml(label, kind, escapeHtml) {
        var info = provenanceBadgeInfo(label);
        if (!info) return "";
        var esc = typeof escapeHtml === "function" ? escapeHtml : function (v) { return String(v); };
        var prefix = kind ? esc(kind) + ": " : "";
        return ' <span class="' + info.className + '" style="font-size: 0.72rem; padding: 2px 6px;" tabindex="0" role="note" aria-label="' +
            esc(prefix + info.text + ". " + info.title) + '" title="' +
            esc(info.title) + '">' + prefix + esc(info.text) + "</span>";
    }
    var api = { provenanceBadgeInfo: provenanceBadgeInfo, provenanceBadgeHtml: provenanceBadgeHtml };
    global.CarePolicyGuardProvenance = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
