// Pure workflow/hash helpers extracted from app.js (loaded before app.js).
(function (global) {
    "use strict";
    function parseHashRoute(hash) {
        return (hash || "").replace(/^#\/?/, "").split(/[/?]/)[0].toLowerCase();
    }
    function isStepCompletedFromState(stepNumber, state) {
        state = state || {};
        if (stepNumber === 1) return (state.noteLength || 0) >= 20;
        if (stepNumber === 2) return !!state.hasResult;
        if (stepNumber === 3) return !!state.hasResult && state.decision !== "DENIED";
        if (stepNumber === 4) return state.packetStatus === "RECORDED_NOT_SENT_TO_PAYER";
        return false;
    }
    function maxUnlockedStepFromState(state, previousMax) {
        let unlocked = 1;
        if (isStepCompletedFromState(1, state)) {
            unlocked = 2;
            if (isStepCompletedFromState(2, state)) {
                unlocked = 4;
                if (isStepCompletedFromState(4, state)) unlocked = 5;
            }
        }
        return Math.max(unlocked, previousMax || 1);
    }
    var api = { parseHashRoute: parseHashRoute, isStepCompletedFromState: isStepCompletedFromState, maxUnlockedStepFromState: maxUnlockedStepFromState };
    global.CarePolicyGuardWorkflow = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
