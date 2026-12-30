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

    var api = {
        isDeterminationReleased: isDeterminationReleased,
        applySignOffResponse: applySignOffResponse
    };
    global.CarePolicyGuardDetermination = api;
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})(typeof window !== "undefined" ? window : globalThis);
