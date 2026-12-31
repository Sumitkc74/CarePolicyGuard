// Pure determination-lifecycle helpers extracted from app.js (loaded
// before app.js; both defer, so document order is preserved). No DOM,
// network, or app state here.
//
// Lifecycle truth comes from the server response, never from the click:
// a simulated demo sign-off returns PROVISIONAL / SIMULATED_DEMO_SIGN_OFF
// / is_releasable=false and must stay that way in the UI. Only a verified
// clinician sign-off returns FINAL / SIGNED_OFF / true.
(function (global) {
    "use strict";

    function isDeterminationReleased(data) {
        return !!data &&
            data.determination_stage === "FINAL" &&
            data.is_releasable === true &&
            ["SIGNED_OFF", "OVERRIDDEN_FINAL"].includes(data.human_sign_off_status);
    }

    // Copy the lifecycle fields from a sign-off response onto the local
    // determination object. Missing fields leave the local values alone
    // rather than upgrading them to FINAL/releasable.
    function applySignOffResponse(determination, response) {
        if (!determination || !response) return determination;
        if (response.determination_stage) {
            determination.determination_stage = response.determination_stage;
        }
        if (response.human_sign_off_status) {
            determination.human_sign_off_status = response.human_sign_off_status;
        }
        if (typeof response.is_releasable === "boolean") {
            determination.is_releasable = response.is_releasable;
        }
        determination.signed_off_by = response.signed_off_by;
        determination.signed_off_at = response.signed_off_at;
        return determination;
    }

    // One plain-English case status (Dec 31 review): the four lifecycle
    // states a reader actually needs, derived only from server fields.
    // Deferred (needs a person) outranks draft; a simulated demo
    // sign-off is "reviewed" but never "final".
    function caseStatus(data) {
        if (!data) return { key: "unknown", label: "Status not recorded",
                            detail: "No evaluation result is loaded." };
        if (isDeterminationReleased(data)) {
            return data.human_sign_off_status === "OVERRIDDEN_FINAL"
                ? { key: "final", label: "Final \u2014 clinician override",
                    detail: "A verified clinician overrode the result. This is not a Medicare decision." }
                : { key: "final", label: "Final \u2014 signed off",
                    detail: "A verified clinician signed off. This is not a Medicare decision." };
        }
        if (data.human_sign_off_status === "SIMULATED_DEMO_SIGN_OFF") {
            return { key: "reviewed", label: "Reviewed (simulated demo)",
                     detail: "Demo sign-off only \u2014 not final and not releasable." };
        }
        if (data.adjudication_decision === "DEFERRED_TO_HUMAN") {
            return { key: "deferred", label: "Needs clinician review",
                     detail: "The system could not decide from the note. A person must review it." };
        }
        return { key: "draft", label: "Draft \u2014 waiting for sign-off",
                 detail: "Advisory result only. A verified clinician must sign off before release." };
    }

    // Historical metadata line: what was true at evaluation time, kept
    // separate from whatever the current catalog/hosted model says now.
    function historicalMetadataLine(data) {
        if (!data) return "";
        var version = data.policy_version || "not recorded";
        var model = data.engine_version || "not recorded";
        return "At evaluation: policy version " + version + ", model " + model +
               ". The current catalog or hosted model may differ.";
    }

    var api = {
        isDeterminationReleased: isDeterminationReleased,
        applySignOffResponse: applySignOffResponse,
        caseStatus: caseStatus,
        historicalMetadataLine: historicalMetadataLine
    };
    global.CarePolicyGuardDetermination = api;
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})(typeof window !== "undefined" ? window : globalThis);
